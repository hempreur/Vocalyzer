"""Moteur temps réel : micro -> effets -> IA -> effets -> micro virtuel + retour casque."""
from __future__ import annotations

import collections
import gc
import logging
import threading
import time
from pathlib import Path

import numpy as np

from ..audio.effects import Chain, SpeechDetector, db
from ..audio.files import Mixer, Recorder
from ..audio.ring import DriftReader, Ring
from ..config import FRAME, SR, Settings

log = logging.getLogger("moteur")


def dbfs(x: float) -> float:
    return round(20 * float(np.log10(max(x, 1e-6))), 1)


class AudioEngine:
    """`converter` est fourni par le ModelManager ; None = voix brute avec effets.

    Règle de confidentialité : si une voix IA est sélectionnée mais indisponible
    (chargement, erreur), la sortie est muette. La voix réelle ne sort que si
    l'utilisateur coupe lui-même la conversion.
    """

    def __init__(self, backend, settings: Settings):
        self.backend, self.s = backend, settings
        self.converter = None
        self.expect_voice = False
        self.bypass = self.muted = False
        self.mixer, self.recorder = Mixer(), None
        self.running, self.state, self.error = False, "arrêté", ""
        self.streams: dict[str, object] = {}
        self.ops = threading.RLock()
        self.wave_in, self.wave_out = collections.deque(maxlen=400), collections.deque(maxlen=400)
        self.raw_tap = None
        self._reset_stats()

    def _reset_stats(self):
        self.dropped = self.ai_errors = self.streak = self.block_errors = 0
        self.infer = collections.deque(maxlen=200)
        self.levels = {"in": 0.0, "out": 0.0}
        self.lat = None
        self.speech = False
        self.started = 0.0

    # -- cycle de vie -------------------------------------------------------
    def start(self) -> None:
        with self.ops:
            if self.running:
                return
            self._reset_stats()
            self.error = ""
            self._open()
            self.running, self.state, self.started = True, "en marche", time.monotonic()
            self.worker = threading.Thread(target=self._loop, name="traitement", daemon=True)
            self.worker.start()
            self.watch = threading.Thread(target=self._watchdog, name="surveillance", daemon=True)
            self.watch.start()

    def stop(self) -> None:
        with self.ops:
            was, self.running = self.running, False
            self._close()
            if was:
                self.rin.ready.set()
                self.worker.join(5)
            self.state = "arrêté"
            self.stop_recording()
            self.mixer.stop()

    def _open(self) -> None:
        r, eng = self.s.routing, self.s.engine()
        self.block = eng.block * FRAME
        self.rin = Ring(SR * 2)
        self.chain, self.vad = Chain(), SpeechDetector()
        self.ref = None        # (index, heure) du dernier tampon capté
        self.offset = None     # index de sortie -> index d'entrée
        self.fade_prev = None
        margin = int(eng.safety_ms * SR / 1000)
        self.rout = Ring(SR * 3)
        burst = eng.block * 10 + 60       # un bloc entier peut être en attente : ce n'est pas un retard
        self.out = DriftReader(self.rout, margin, max_extra_ms=burst)
        self.mon = self.aux = None
        try:
            if r.aux_on:
                aux = Ring(SR * 2)
                self.aux = DriftReader(aux, self.block + 960)
                self.streams["aux"] = self.backend.open_input(r.aux, lambda x, t: aux.write(x))
            self.streams["output"] = self.backend.open_output(r.output, self._play, r.exclusive)
            if r.monitor_on:
                self.rmon = Ring(SR * 3)
                self.mon = DriftReader(self.rmon, margin + 480, max_extra_ms=burst)
                self.streams["monitor"] = self.backend.open_output(r.monitor, lambda n, t: self.mon.read(n))
            self.streams["input"] = self.backend.open_input(r.input, self._capture, r.exclusive)
        except Exception:
            self._close()
            raise

    def _close(self) -> None:
        for s in self.streams.values():
            try:
                s.close()
            except Exception:
                log.exception("Fermeture d'un flux")
        self.streams.clear()

    def _watchdog(self) -> None:
        """Détecte un périphérique débranché et relance l'audio à son retour."""
        tick = 0
        while self.running:
            time.sleep(0.5)
            tick += 1
            if tick % 20 == 0:          # relevé toutes les 10 s, pour le diagnostic
                st = {k: v for k, v in self.status(peek=True).items() if not k.startswith("wave")}
                log.info("Relevé %s mode=%s marge=%.0f ms", st, self.s.mode, self.out.margin / 48)
            if not self.running or all(s.alive() for s in list(self.streams.values())):
                continue
            with self.ops:
                if not self.running:
                    return
                dead = [k for k, s in self.streams.items() if not s.alive()]
                log.warning("Flux perdu : %s", dead)
                names = {"input": "microphone", "output": "sortie", "monitor": "retour casque", "aux": "source 2"}
                self.state = "périphérique perdu : " + ", ".join(names[d] for d in dead)
                self._close()
            while self.running:
                time.sleep(1.0)
                with self.ops:
                    if not self.running:
                        return
                    try:
                        self.backend.refresh()
                        self._open()
                        if self.converter:
                            self.converter.reset()
                        self.state = "en marche"
                        log.info("Audio rétabli")
                        break
                    except Exception as e:
                        log.info("Nouvel essai (%s)", e)

    # -- callbacks audio (très courts) --------------------------------------
    def _capture(self, x: np.ndarray, adc: float) -> None:
        if adc > 0:
            self.ref = (self.rin.w, adc)
        self.rin.write(x)
        if (tap := self.raw_tap) is not None:
            tap(x)

    def _play(self, n: int, dac: float) -> np.ndarray:
        ref, off = self.ref, self.offset
        if dac > 0 and ref and off is not None and self.out.playing:
            v = dac - (ref[1] + (self.rout.r + off - ref[0]) / SR)
            if 0 < v < 5:
                self.lat = v if self.lat is None else self.lat + (v - self.lat) * 0.02
        return self.out.read(n)

    # -- traitement ---------------------------------------------------------
    def _loop(self) -> None:
        gc.collect()
        gc.freeze()        # évite les longues passes du ramasse-miettes pendant le direct
        while self.running:
            rin, B = self.rin, self.block
            if len(rin) < B:
                rin.ready.clear()
                if len(rin) < B:
                    rin.ready.wait(0.1)
                continue
            if len(rin) >= 3 * B:      # calcul en retard : on jette l'ancien, sans accumuler
                n = len(rin) // B - 1
                rin.r += n * B
                self.dropped += n
            x = rin.read(B)
            in_end = rin.r
            try:
                y = self._process(x)
            except Exception as e:
                self.block_errors += 1
                if self.block_errors <= 5 or self.block_errors % 500 == 0:
                    log.exception("Bloc perdu n°%d", self.block_errors)
                self.error = f"{type(e).__name__} : {e}"
                y = np.zeros(B, np.float32)
            conv = self.converter
            delay = Chain.delay(self.s.effects) + (conv.delay if conv and not self.bypass else 0)
            self.offset = in_end - delay - (self.rout.w + B)
            self.rout.write(y)
            if self.mon:
                self.rmon.write(y * np.float32(db(self.s.routing.monitor_gain)))
            if rec := self.recorder:
                rec.write(y)

    def _voice(self, x: np.ndarray) -> np.ndarray:
        """Voix produite : IA, voix brute ou silence."""
        conv = self.converter
        if self.bypass or not self.expect_voice:
            if conv and conv.block * FRAME == len(x):
                conv.push(x)
            return x
        if conv is None or conv.block * FRAME != len(x):
            return np.zeros_like(x)
        try:
            if self.s.voice.idle_skip and not self.speech:
                y = conv.silence(x)
                # même durée qu'un calcul : sinon la sortie prend de l'avance puis se coupe
                # à la reprise de la parole
                if self.infer:
                    time.sleep(min(float(np.median(self.infer)) / 1000, len(x) / SR / 2))
                return y
            y = conv.process(x)
            self.infer.append(conv.timing.total)
            self.streak = 0
            return y
        except Exception as e:
            self.ai_errors += 1
            self.streak += 1
            log.exception("Erreur IA n°%d", self.ai_errors)
            self.error = f"Moteur IA : {e}"
            self._recover(conv)
            return np.zeros_like(x)

    def _recover(self, conv) -> None:
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            conv.reset()
        except Exception:
            log.exception("Réinitialisation du moteur IA impossible")
        if self.streak >= 5:
            self.converter = None       # l'hôte recharge le modèle
            self.error = "Moteur IA arrêté après 5 erreurs, rechargement en cours."

    def _process(self, raw: np.ndarray) -> np.ndarray:
        e = self.s.effects
        x = self.chain.pre(raw, e)
        self.speech = self.vad(x)
        source = "brut" if self.bypass or not self.expect_voice else "ia"
        y = self._voice(x)
        if self.fade_prev not in (None, source):     # bascule IA <-> brut sans clic
            y = y.copy()
            y[:FRAME] *= np.linspace(0, 1, FRAME, dtype=np.float32)
        self.fade_prev = source
        y = self.chain.post(y, e)
        if self.muted:
            y = np.zeros_like(y)
        if (m := self.mixer.mix(len(y))) is not None:
            y = y + m * np.float32(db(self.s.soundboard_gain))
        if self.aux:
            y = y + self.aux.read(len(y)) * np.float32(db(self.s.routing.aux_gain))
        y = self.chain.limit(y.astype(np.float32), e)
        for name, sig, wave in (("in", raw, self.wave_in), ("out", y, self.wave_out)):
            pk = np.abs(sig.reshape(-1, FRAME)).max(1)
            self.levels[name] = max(float(pk.max()), self.levels[name] * 0.7)
            wave.extend(pk.tolist())
        return y

    # -- divers -------------------------------------------------------------
    def set_converter(self, conv) -> None:
        if self.running and conv and conv.block * FRAME != self.block:
            self.stop()                 # la taille de bloc a changé : réouverture propre
            self.converter = conv
            self.start()
        else:
            self.converter = conv
        self.streak = 0

    def start_recording(self) -> None:
        self.recorder = self.recorder or Recorder(self.s.record_format)

    def stop_recording(self) -> Path | None:
        rec, self.recorder = self.recorder, None
        return rec.close() if rec else None

    def status(self, peek: bool = False) -> dict:
        inf = np.array(self.infer) if self.infer else None
        wi, wo = list(self.wave_in), list(self.wave_out)
        if not peek:
            self.wave_in.clear()
            self.wave_out.clear()
        active = bool(self.running and self.converter and self.expect_voice and not self.bypass and not self.muted)
        return {
            "running": self.running, "state": self.state, "error": self.error,
            "bypass": self.bypass, "muted": self.muted, "converting": active,
            "speech": self.speech, "in_db": dbfs(self.levels["in"]), "out_db": dbfs(self.levels["out"]),
            "wave_in": wi, "wave_out": wo,
            "latency_ms": round(self.lat * 1000, 1) if self.running and self.lat else None,
            "infer_p50": round(float(np.percentile(inf, 50)), 1) if inf is not None else None,
            "infer_p95": round(float(np.percentile(inf, 95)), 1) if inf is not None else None,
            "block_ms": self.s.engine().block * 10,
            "dropped": self.dropped, "ai_errors": self.ai_errors + self.block_errors,
            "underruns": self.out.underruns if self.running else 0,
            "skips": self.out.skips if self.running else 0,
            "drift_ppm": round((self.out.ratio - 1) * 1e6) if self.running else 0,
            "device_ms": {k: round(s.latency * 1000, 1) for k, s in dict(self.streams).items()},
            "recording": str(self.recorder.path) if self.recorder else "",
            "record_error": self.recorder.error if self.recorder else "",
            "uptime": round(time.monotonic() - self.started) if self.running else 0,
        }
