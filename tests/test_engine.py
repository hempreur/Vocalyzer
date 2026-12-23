"""Moteur complet sur des périphériques simulés qui tournent en temps réel."""
import threading
import time

import numpy as np
import pytest
import torch

from vocalyzer.ai.converter import Converter
from vocalyzer.ai.voice import VoiceModel
from vocalyzer.config import FRAME, SR, Engine, Routing, Settings, Voice, to_dict
from vocalyzer.engine.core import AudioEngine

CPU = torch.device("cpu")


class FakeStream:
    latency = 0.01

    def __init__(self, tick, period, ppm=0):
        self.stop, self.dead = threading.Event(), False
        self.period = period * (1 + ppm * 1e-6)
        self.t = threading.Thread(target=self._run, args=(tick,), daemon=True)
        self.t.start()

    def _run(self, tick):
        nxt = time.perf_counter()
        while not self.stop.is_set() and not self.dead:
            tick(nxt)
            nxt += self.period
            time.sleep(max(0, nxt - time.perf_counter()))

    def alive(self): return not self.dead
    def close(self): self.stop.set()


class FakeBackend:
    """Micro alimenté par `signal` ; la sortie est enregistrée dans `out`."""
    def __init__(self, signal, ppm=0):
        self.x, self.pos, self.ppm, self.out, self.refreshes = signal, 0, ppm, [], 0
        self.unplugged = False

    def refresh(self): self.refreshes += 1

    def open_input(self, dev, cb, exclusive=False):
        if self.unplugged:
            raise RuntimeError("Périphérique absent")

        def tick(t):
            b = np.take(self.x, np.arange(self.pos, self.pos + 480), mode="wrap")
            self.pos += 480
            cb(b.astype(np.float32), t - 0.01)
        self.inp = FakeStream(tick, 0.01, self.ppm)
        return self.inp

    def open_output(self, dev, cb, exclusive=False):
        return FakeStream(lambda t: self.out.append(cb(480, t + 0.01)), 0.01)

    def devices(self): return {"inputs": [], "outputs": [], "api": "test", "cable": ""}


class DelayConv:
    """Convertisseur témoin : retarde le signal de `delay` et le marque (x0,5)."""
    def __init__(self, block=6):
        self.block, self.delay, self.fail, self.sleep = block, 3 * FRAME, 0, 0
        self.h = np.zeros(self.delay, np.float32)
        self.params = Voice()
        from vocalyzer.ai.converter import Timing
        self.timing = Timing()

    def push(self, x): self.process(x)
    def silence(self, x): return self.process(x)
    def reset(self): self.h[:] = 0

    def process(self, x):
        if self.fail:
            self.fail -= 1
            raise RuntimeError("panne simulée")
        time.sleep(self.sleep)
        b = np.concatenate((self.h, x))
        self.h = b[-self.delay:].copy()
        return b[: len(x)] * 0.5


def settings(block=6, **kw):
    s = Settings(mode="CUSTOM", custom=Engine(block=block, context=60, crossfade=2, safety_ms=10))
    s.voice.idle_skip = False
    s.routing = Routing(**kw)
    return s


@pytest.fixture
def noise():
    return (np.random.default_rng(0).standard_normal(SR * 20) * 0.1).astype(np.float32)


def true_delay(be):
    """Retard réel sortie/entrée par corrélation croisée (indépendant des horodatages)."""
    y = np.concatenate(be.out)
    y = y[-SR:]
    x = be.x[: be.pos]
    n = len(np.concatenate(be.out)) - SR
    x = x[max(0, n - SR): n + SR]
    c = np.fft.irfft(np.fft.rfft(y, 1 << 18) * np.conj(np.fft.rfft(x, 1 << 18)))
    k = int(np.argmax(np.abs(c)))
    k = k - (1 << 18) if k > 1 << 17 else k
    return (k + n - max(0, n - SR)) / SR + 0.02       # + latences déclarées des deux périphériques


def test_latence_affichee_egale_latence_reelle(noise):
    # bruit grave : sa corrélation résiste à la légère variation de vitesse de lecture
    from scipy.signal import butter, sosfilt
    low = sosfilt(butter(4, [80, 400], "band", fs=SR, output="sos"), noise).astype(np.float32)
    be = FakeBackend(low * 3)
    e = AudioEngine(be, settings())
    e.converter, e.expect_voice = DelayConv(), True
    e.start()
    time.sleep(4)
    shown = e.status()["latency_ms"]
    e.stop()
    real = true_delay(be) * 1000
    print("affichée", shown, "réelle", real)
    assert abs(shown - real) < 12
    assert e.dropped == 0


def test_erreur_ia_donne_du_silence_puis_reprend(noise):
    be = FakeBackend(noise)
    e = AudioEngine(be, settings())
    e.converter, e.expect_voice = DelayConv(), True
    e.start()
    time.sleep(0.6)
    e.converter.fail = 3
    time.sleep(0.8)
    st = e.status()
    e.stop()
    y = np.concatenate(be.out)
    assert st["ai_errors"] == 3 and st["running"]
    assert np.abs(y[-4800:]).max() > 0.05                # reprise
    assert np.abs(y).max() < 0.3                          # la voix brute (x1) n'est jamais sortie


def test_voix_selectionnee_mais_absente_reste_muette(noise):
    be = FakeBackend(noise)
    e = AudioEngine(be, settings())
    e.expect_voice = True
    e.start()
    time.sleep(0.5)
    assert np.abs(np.concatenate(be.out)).max() == 0
    e.bypass = True
    time.sleep(0.5)
    e.stop()
    assert np.abs(np.concatenate(be.out)[-4800:]).max() > 0.05


def test_calcul_trop_lent_jette_des_blocs_sans_accumuler(noise):
    be = FakeBackend(noise)
    e = AudioEngine(be, settings())
    c = DelayConv()
    c.sleep = 0.09                                       # 90 ms de calcul pour 60 ms d'audio
    e.converter, e.expect_voice = c, True
    e.start()
    time.sleep(3)
    st = e.status()
    e.stop()
    assert st["dropped"] > 3 and st["latency_ms"] < 500


def test_debranchement_et_retour_du_micro(noise):
    be = FakeBackend(noise)
    e = AudioEngine(be, settings())
    e.start()
    time.sleep(0.4)
    be.unplugged = True
    be.inp.dead = True
    time.sleep(1.2)
    assert "perdu" in e.status()["state"]
    be.unplugged = False
    time.sleep(2.0)
    st = e.status()
    n = len(be.out)
    time.sleep(0.3)
    e.stop()
    assert st["state"] == "en marche" and be.refreshes >= 1 and len(be.out) > n


def test_soundboard_mute_et_enregistrement(noise, tmp_path):
    from vocalyzer.audio import files
    p = tmp_path / "s.wav"
    files.save(p, (0.4 * np.sin(np.arange(SR) * 0.05)).astype(np.float32))
    be = FakeBackend(noise * 0)
    e = AudioEngine(be, settings())
    e.start()
    e.muted = True
    e.start_recording()
    e.mixer.play(str(p), 0)
    time.sleep(0.8)
    out = e.stop_recording()
    e.stop()
    y = files.load(out)
    assert 0.15 < np.abs(y).max() < 0.25                 # 0,4 à -6 dB, malgré le micro coupé


def test_sources_multiples(noise):
    be = FakeBackend(noise)
    e = AudioEngine(be, settings(aux_on=True, monitor_on=True))
    e.start()
    time.sleep(0.7)
    st = e.status()
    e.stop()
    assert set(st["device_ms"]) == {"input", "output", "monitor", "aux"}


def test_vrai_convertisseur_dans_le_moteur(random_voice, tiny_content, pitch_model, speechlike):
    """Vraie chaîne RVC (poids aléatoires), blocs larges car ce test tourne sur processeur."""
    s = settings(block=50)
    c = Converter(VoiceModel(random_voice, CPU, False), tiny_content, pitch_model, None, s.engine(), s.voice, CPU)
    c.warmup(2)
    be = FakeBackend(speechlike(5))
    e = AudioEngine(be, s)
    e.converter, e.expect_voice = c, True
    e.start()
    time.sleep(4)
    st = e.status()
    e.stop()
    assert st["ai_errors"] == 0 and st["infer_p50"] > 0
    assert np.abs(np.concatenate(be.out)).max() > 0


class FakeManager:
    label = "test"

    def converter(self, model, idx, eng, voice, warm=True):
        if "casse" in model:
            raise ValueError("modèle cassé")
        c = DelayConv(eng.block)
        c.name = model
        return c


def test_hote_commandes_et_changement_de_voix(noise):
    import multiprocessing as mp
    from vocalyzer.engine.host import Host
    a, b = mp.Pipe()
    h = Host(b, backend=FakeBackend(noise), manager=FakeManager())
    th = threading.Thread(target=h.run, daemon=True)
    th.start()
    rid = 0

    def call(name, **kw):
        nonlocal rid
        rid += 1
        a.send((rid, name, kw))
        end = time.time() + 5
        while time.time() < end:
            m = a.recv()
            if m[0] == "reply" and m[1] == rid:
                assert m[2], m[3]
                return m[3]
        raise TimeoutError

    def prof(m): return {"name": m, "model": m, "idx": ""}
    s = settings()
    call("configure", settings=to_dict(s), profile=prof("a"))
    call("start")
    time.sleep(0.4)
    assert h.engine.converter.name == "a"
    call("configure", settings=to_dict(s), profile=prof("b"))
    time.sleep(0.3)
    assert h.engine.converter.name == "b" and h.engine.running
    s.custom.block = 10                                   # changement de mode en marche
    call("configure", settings=to_dict(s), profile=prof("b"))
    time.sleep(0.5)
    assert h.engine.block == 4800 and h.engine.converter.block == 10 and h.engine.running
    call("configure", settings=to_dict(s), profile=prof("casse"))
    time.sleep(0.3)
    assert "cassé" in h.engine.status()["error"]
    h.engine.converter = None                             # panne IA définitive : rechargement
    call("configure", settings=to_dict(s), profile=prof("b"))
    time.sleep(0.4)
    assert h.engine.converter.name == "b"
    call("stop")
    a.close()                                             # interface fermée -> moteur arrêté
    th.join(3)
    assert not th.is_alive()


def test_mesure_du_cable(noise):
    from vocalyzer.engine.loopback import measure

    class Cable(FakeBackend):
        def __init__(self):
            super().__init__(np.zeros(480))
            self.fifo = [np.zeros(480, np.float32)] * 4      # câble simulé : 40 ms

        def devices(self):
            return {"inputs": [{"id": "W|CABLE Output (VB-Audio Virtual Cable)",
                                "name": "CABLE Output (VB-Audio Virtual Cable)"}], "outputs": []}

        def open_input(self, dev, cb, exclusive=False):
            assert "Output" in dev
            return FakeStream(lambda t: cb(self.fifo.pop(0) if self.fifo else np.zeros(480, np.float32), t), 0.01)

        def open_output(self, dev, cb, exclusive=False):
            return FakeStream(lambda t: self.fifo.append(cb(480, t)), 0.01)
    r = measure(Cable(), "W|CABLE Input (VB-Audio Virtual Cable)")
    assert r["essais"] >= 4 and 5 < r["median_ms"] < 150


def _host_isole(conn):
    from vocalyzer.engine.host import Host
    Host(conn, backend=FakeBackend(np.ones(4800, np.float32) * 0.1), manager=FakeManager()).run()


def test_moteur_dans_un_vrai_processus_separe():
    """Lancement « spawn » (celui de Windows), commandes, puis arrêt propre."""
    from vocalyzer.engine.host import Client
    c, got = Client(target=_host_isole), {}
    try:
        c.call("configure", settings=to_dict(settings()), profile=None)
        c.call("start", lambda _: got.update(start=1))
        end = time.time() + 40
        while time.time() < end and not (got.get("run") and got.get("start")):
            got["run"] = got.get("run") or any(m[0] == "status" and m[1]["running"] for m in c.poll())
            time.sleep(0.05)
        assert got.get("run") and got.get("start")
        c.call("play", None, lambda e: got.update(err=e), path="absent.wav", gain=0.0)
        while time.time() < end and "err" not in got:
            c.poll()
            time.sleep(0.05)
        assert "absent.wav" in got["err"]
    finally:
        c.close()
    assert c.dead()


class GpuConv(DelayConv):
    """Temps de calcul irrégulier d'un GPU de portable ; quasi nul pendant les silences."""
    def __init__(self, block=12):
        super().__init__(block)
        self.rng = np.random.default_rng(0)

    def process(self, x):
        self.sleep = self.rng.uniform(0.020, 0.032)
        y = super().process(x)
        self.timing.total = self.sleep * 1000
        return y

    def push(self, x): ...
    def silence(self, x): return np.zeros_like(x)
    def reset(self): ...


@pytest.mark.parametrize("skip", [False, True])
def test_pas_de_micro_coupures_avec_calcul_irregulier(noise, skip):
    s = settings(block=12)
    s.voice.idle_skip = skip
    talk = (np.arange(len(noise)) // (SR * 3 // 4)) % 2          # alterne parole et silence
    e = AudioEngine(FakeBackend(noise * talk), s)
    e.converter, e.expect_voice = GpuConv(), True
    e.start()
    time.sleep(12)
    st = e.status()
    e.stop()
    print("coupures", st["underruns"], "perdus", st["dropped"], "latence", st["latency_ms"])
    assert st["underruns"] <= 1 and st["dropped"] == 0 and st["skips"] == 0
    assert len(e.rout) < SR


def test_longue_phrase_jamais_prise_pour_du_silence():
    """10 s de voix faible sans pause au-dessus d'un léger souffle."""
    from vocalyzer.audio.effects import SpeechDetector
    d, rng = SpeechDetector(), np.random.default_rng(0)
    d((rng.standard_normal(SR) * 3e-4).astype(np.float32))
    v = (rng.standard_normal(SR * 10) * 0.006).astype(np.float32)
    assert all(d(v[i: i + 5760]) for i in range(0, len(v) // 5760 * 5760, 5760))
