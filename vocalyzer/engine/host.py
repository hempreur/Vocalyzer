"""Processus du moteur : reçoit des commandes, publie l'état ~25 fois par seconde."""
from __future__ import annotations

import multiprocessing as mp
import sys
import threading
import time
import traceback

from .. import config, logs, paths


def _boost() -> None:
    """Priorité haute + minuterie 1 ms (Windows). Sans droits administrateur."""
    sys.setswitchinterval(0.0005)
    if sys.platform == "win32":
        import ctypes

        import psutil
        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
        ctypes.windll.winmm.timeBeginPeriod(1)


class Host:
    def __init__(self, conn, backend=None, manager=None):
        self.conn, self.send_lock = conn, threading.Lock()
        self.log = logs.setup("moteur")
        from .core import AudioEngine
        self.settings = config.Settings()
        self.backend_error = ""
        if backend is None:
            from ..audio.devices import SoundDeviceBackend
            backend = SoundDeviceBackend()
        self.engine = AudioEngine(backend, self.settings)
        self.manager = manager
        self.profile: dict | None = None
        self.loading = ""
        self.loaded_key, self.loaded_name = None, ""
        self.model_lock = threading.Lock()
        self.wake = threading.Event()
        self.capture = None
        self.alive = True
        self.retry_at = 0.0

    def emit(self, *msg) -> None:
        with self.send_lock:
            try:
                self.conn.send(msg)
            except (BrokenPipeError, OSError, EOFError):
                self.alive = False

    def run(self) -> None:
        threading.Thread(target=self._loader, name="chargeur", daemon=True).start()
        threading.Thread(target=self._publish, name="etat", daemon=True).start()
        while self.alive:
            try:
                rid, name, args = self.conn.recv()
            except (EOFError, OSError):
                break                 # interface fermée : le moteur ne doit pas survivre
            if name == "quit":
                break
            if name in ("benchmark", "preview", "loopback", "start", "refresh"):
                threading.Thread(target=self._answer, args=(rid, name, args), daemon=True).start()
            else:
                self._answer(rid, name, args)
        self.alive = False
        self.engine.stop()
        self._capture_stop()

    def _answer(self, rid, name, args) -> None:
        try:
            self.emit("reply", rid, True, getattr(self, "cmd_" + name)(**args))
        except Exception as e:
            self.log.error("Commande %s : %s", name, traceback.format_exc())
            self.emit("reply", rid, False, str(e) or type(e).__name__)

    def _publish(self) -> None:
        while self.alive:
            st = self.engine.status()
            st["loading"] = self.loading
            st["voice"] = self.loaded_name if self.engine.converter else ""
            st["device"] = self.manager.label if self.manager else ""
            self.emit("status", st)
            time.sleep(0.04)

    # -- modèles ------------------------------------------------------------
    def _mgr(self):
        if self.manager is None:
            from .manager import ModelManager
            self.manager = ModelManager()
        return self.manager

    def _want(self):
        p = self.profile
        return (p["model"], p["idx"], config.to_dict(self.settings.engine()).__repr__()) if p and p["model"] else None

    def _loader(self) -> None:
        """Charge les voix en arrière-plan ; le son continue avec la voix précédente."""
        while self.alive:
            self.wake.wait(0.5)
            self.wake.clear()
            want = self._want()
            crashed = want and want == self.loaded_key and self.engine.converter is None
            if (want == self.loaded_key and not crashed) or time.monotonic() < self.retry_at:
                continue
            if want is None:
                self.engine.converter, self.loaded_key = None, None
                continue
            name = self.profile["name"]
            self.loading = f"Chargement de « {name} »…"
            try:
                with self.model_lock:
                    c = self._mgr().converter(want[0], want[1], self.settings.engine(), self.settings.voice)
                if want == self._want():
                    self.engine.set_converter(c)
                    self.loaded_key, self.loaded_name = want, name
                    self.engine.error = ""
                else:
                    self.wake.set()
            except Exception as e:
                self.log.exception("Chargement de la voix")
                self.engine.error = f"Voix indisponible : {e}"
                self.retry_at = time.monotonic() + 5
            finally:
                self.loading = ""

    # -- commandes ----------------------------------------------------------
    def cmd_configure(self, settings: dict, profile: dict | None):
        new = config.from_dict(config.Settings, settings)
        restart = self.engine.running and (
            new.engine().block != self.settings.engine().block
            or new.engine().safety_ms != self.settings.engine().safety_ms
            or self._route(new) != self._route(self.settings))
        self.settings = self.engine.s = new
        if self.engine.converter:
            self.engine.converter.params = new.voice
        self.profile = profile
        self.engine.expect_voice = bool(profile)   # profil sans modèle : silence, jamais la voix réelle
        self.retry_at = 0.0
        self.wake.set()
        if restart:
            self.engine.stop()
            self.engine.start()

    @staticmethod
    def _route(s):
        r = config.to_dict(s.routing)
        r.pop("monitor_gain"), r.pop("aux_gain")
        return r

    def cmd_start(self): self.engine.start()
    def cmd_stop(self): self.engine.stop()

    def cmd_bypass(self, on: bool): self.engine.bypass = on
    def cmd_mute(self, on: bool): self.engine.muted = on
    def cmd_play(self, path: str, gain: float): self.engine.mixer.play(path, gain)
    def cmd_stop_sounds(self): self.engine.mixer.stop()

    def cmd_record(self, on: bool):
        if on:
            if not self.engine.running:
                raise RuntimeError("Démarrez d'abord l'audio.")
            self.engine.start_recording()
            return ""
        return str(self.engine.stop_recording() or "")

    def cmd_devices(self):
        return self.engine.backend.devices()

    def cmd_refresh(self):
        if not self.engine.running and not self.capture:
            self.engine.backend.refresh()
        return self.engine.backend.devices()

    def cmd_capture_start(self):
        """Enregistre le micro brut pour créer un échantillon."""
        from ..audio.files import Recorder
        self._capture_stop()
        rec = Recorder("wav")
        try:
            st = self.engine.backend.open_input(self.settings.routing.input, lambda x, t: rec.write(x))
        except Exception:
            rec.close().unlink(missing_ok=True)
            raise
        self.capture = (rec, st)

    def _capture_stop(self) -> str:
        if not self.capture:
            return ""
        (rec, st), self.capture = self.capture, None
        st.close()
        return str(rec.close())

    def cmd_capture_stop(self): return self._capture_stop()

    def cmd_preview(self, profile: dict, source: str, voice: dict):
        """Convertit 12 s d'un fichier avec le vrai moteur, sans toucher au direct."""
        from ..ai.converter import convert_array
        from ..audio import files
        with self.model_lock:
            c = self._mgr().converter(profile["model"], profile["idx"], config.MODES["ULTRA QUALITY"],
                                      config.from_dict(config.Voice, voice), warm=False)
        y = convert_array(c, files.load(source, max_seconds=12)[: 12 * config.SR])
        import soundfile as sf
        out = paths.sub("temp") / "preecoute.wav"
        sf.write(str(out), y, config.SR, subtype="PCM_16")
        return str(out)

    def cmd_benchmark(self, profile: dict | None):
        if self.engine.running:
            raise RuntimeError("Arrêtez l'audio avant le test pour ne pas fausser la mesure.")
        if not profile or not profile["model"]:
            raise RuntimeError("Sélectionnez une voix entraînée : le test chronomètre la vraie conversion.")
        with self.model_lock:
            return self._mgr().benchmark(profile["model"], profile["idx"], lambda t: self.emit("progress", t))

    def cmd_loopback(self):
        from .loopback import measure
        if self.engine.running:
            raise RuntimeError("Arrêtez l'audio avant de mesurer le câble.")
        return measure(self.engine.backend, self.settings.routing.output)


def main(conn) -> None:
    _boost()
    try:
        Host(conn).run()
    except Exception as e:
        logs.logging.getLogger("moteur").exception("Arrêt du moteur")
        try:
            conn.send(("fatal", str(e)))
        except OSError:
            pass


class Client:
    """Côté interface. `poll()` est appelé par une minuterie Qt et ne bloque jamais."""

    def __init__(self, target=main):
        self.target = target
        self.callbacks: dict[int, tuple] = {}
        self.rid = 0
        self.spawn()

    def spawn(self) -> None:
        ctx = mp.get_context("spawn")
        self.conn, child = ctx.Pipe()
        self.proc = ctx.Process(target=self.target, args=(child,), name="moteur-audio", daemon=True)
        self.proc.start()
        child.close()

    def call(self, name: str, ok=None, fail=None, **args) -> None:
        self.rid += 1
        self.callbacks[self.rid] = (ok, fail)
        try:
            self.conn.send((self.rid, name, args))
        except OSError:
            self.callbacks.pop(self.rid)

    def poll(self) -> list[tuple]:
        out = []
        try:
            while self.conn.poll():
                m = self.conn.recv()
                if m[0] == "reply":
                    cb = self.callbacks.pop(m[1], (None, None))[0 if m[2] else 1]
                    if cb:
                        cb(m[3])
                    elif not m[2]:
                        out.append(("error", m[3]))
                else:
                    out.append(m)
        except (EOFError, OSError):
            pass
        return out

    def dead(self) -> bool:
        return not self.proc.is_alive()

    def close(self) -> None:
        try:
            self.conn.send((0, "quit", {}))
        except OSError:
            pass
        self.proc.join(6)
        if self.proc.is_alive():
            self.proc.terminate()
