
import numpy as np
import pytest

from vocalyzer.audio import effects as fx
from vocalyzer.audio import files, quality
from vocalyzer.audio.ring import DriftReader, Ring
from vocalyzer.config import SR, Effects, EqBand

T = np.arange(SR * 2) / SR


def tone(f, a=0.3, sec=2):
    return (a * np.sin(2 * np.pi * f * np.arange(int(SR * sec)) / SR)).astype(np.float32)


def run(f, x, n=2880):
    return np.concatenate([f(x[i: i + n]) for i in range(0, len(x) // n * n, n)])


def rms(x): return float(np.sqrt(np.mean(np.square(x))))


def test_ring_ordre_et_debordement():
    r = Ring(1000)
    src, got, k = np.arange(9000, dtype=np.float32), [], 0
    while k < 9000:
        k += r.write(src[k: k + 370])
        got.append(r.read(min(len(r), 333)))
    got.append(r.read(len(r)))
    assert np.array_equal(np.concatenate(got), src)
    assert r.write(np.ones(1200, np.float32)) == 1000 and r.lost >= 200


@pytest.mark.parametrize("ppm", [300, -300])
def test_derive_horloge_compensee_sans_coupure(ppm):
    """10 min simulées : le consommateur va 300 ppm plus vite ou plus lentement."""
    ring = Ring(SR)
    rd = DriftReader(ring, margin=480)
    B, n, produced, t = 2880, 480, 0, 0.0
    fills = []
    x = np.zeros(B, np.float32)
    for k in range(60_000):
        t = (k + 1) * n * (1 + ppm * 1e-6)
        while produced + B <= t:
            ring.write(x)
            produced += B
        rd.read(n)
        if k % 100 == 0:
            fills.append(len(ring))
    assert rd.underruns <= 1 and rd.skips == 0
    assert max(fills[100:]) < B + 480 * 4


def test_retard_accumule_est_elimine():
    ring = Ring(SR * 2)
    rd = DriftReader(ring, margin=480)
    ring.write(np.zeros(SR, np.float32))
    for _ in range(4):          # 3 lectures d'attente (réserve), puis la première vraie lecture
        rd.read(480)
    assert rd.skips == 1 and len(ring) < 480 * 3


def test_vitesse_variable_reste_propre():
    ring = Ring(SR * 3)
    x = tone(1000)
    ring.write(x)
    rd = DriftReader(ring, 480, max_extra_ms=1e5)
    rd.playing, rd.ratio = True, 1.003
    y = np.concatenate([rd.read(480) for _ in range(90)])
    t = np.arange(len(y))
    A = np.stack([np.sin(2 * np.pi * 1003 * t / SR), np.cos(2 * np.pi * 1003 * t / SR)], 1)
    res = y - A @ np.linalg.lstsq(A, y, rcond=None)[0]
    assert rms(res) / rms(y) < 0.002


def test_limiteur_ne_depasse_jamais():
    rng = np.random.default_rng(0)
    x = (rng.standard_normal(SR * 2) * np.repeat(rng.uniform(0, 3, 200), 480)).astype(np.float32)
    lim = fx.Limiter()
    assert np.abs(run(lambda b: lim(b, -1.0), x)).max() <= fx.db(-1.0) + 1e-6


def test_limiteur_transparent_sous_le_plafond():
    x, lim = tone(440), fx.Limiter()
    y = run(lambda b: lim(b, -1.0), x)
    assert np.allclose(y[48:], x[: len(y) - 48], atol=1e-5)


def test_compresseur_respecte_le_ratio():
    out = []
    for a in (0.1, 0.5):
        c = fx.Compressor()
        out.append(rms(run(lambda b: c(b, -30, 4, 5, 80, 0), tone(500, a))[SR:]))
    assert abs(20 * np.log10(out[1] / out[0]) - 20 * np.log10(5) / 4) < 0.3


def test_gate_ferme_le_bruit_et_ouvre_la_voix():
    g = fx.Gate()
    quiet = run(lambda b: g(b, -40), tone(300, 0.001))
    assert rms(quiet[SR:]) < 1e-5
    loud = run(lambda b: g(b, -40), tone(300, 0.3))
    assert rms(loud[2880:]) > 0.2


@pytest.mark.parametrize("f,g", [(120, 6), (1200, -9), (9000, 4)])
def test_egaliseur_gain_exact(f, g):
    ch, e = fx.Chain(), Effects(eq_on=True, eq=[EqBand(freq=f, gain=g, q=1.0)])
    y = run(lambda b: ch.post(b, e), tone(f, 0.1))
    assert abs(20 * np.log10(rms(y[SR:]) / rms(tone(f, 0.1))) - g) < 0.1


def test_graves_aigus():
    ch, e = fx.Chain(), Effects(tone_on=True, bass_db=6, treble_db=-6)
    for f, g in ((40, 6), (15000, -6), (1000, 0)):
        y = run(lambda b: ch.post(b, e), tone(f, 0.1))
        assert abs(20 * np.log10(rms(y[SR:]) / rms(tone(f, 0.1))) - g) < 0.6


def test_reduction_de_bruit(speechlike):
    rng = np.random.default_rng(1)
    v = speechlike(8)
    n = (rng.standard_normal(len(v)) * 0.01).astype(np.float32)
    c = fx.SpectralCleaner()
    y = run(lambda b: c(b, 0.8, 0), v + n)
    v = v[: len(y) - 480]
    y = y[480:]
    err_in, err_out = rms(n[4 * SR: len(v)]), rms((y - v)[4 * SR:])
    assert err_out < err_in * 0.9                       # moins d'erreur qu'avant traitement
    quiet = np.abs(np.convolve(np.abs(v), np.ones(960) / 960, "same")) < 5e-4
    quiet[: 4 * SR] = False
    assert rms(y[quiet]) < rms(n) * 0.25                # au moins -12 dB dans les silences


def test_nettoyeur_transparent_a_zero(speechlike):
    x, c = speechlike(1), fx.SpectralCleaner()
    y = run(lambda b: c(b, 0, 0), x)
    assert rms(y[2400:] - x[1920: len(y) - 480]) < 0.02 * rms(x)


@pytest.mark.parametrize("st", [-5, 4, 12])
def test_transposition(st):
    p = fx.PitchShifter()
    y = run(lambda b: p(b, st), tone(300))[SR // 2: SR // 2 + 32768]
    peak = np.argmax(np.abs(np.fft.rfft(y * np.hanning(len(y))))) * SR / len(y)
    assert abs(peak / (300 * 2 ** (st / 12)) - 1) < 0.1


def test_normalisation_atteint_la_cible():
    lv = fx.Leveler()
    y = run(lambda b: lv(b, -20), tone(300, 0.05, 6))
    assert abs(20 * np.log10(rms(y[-SR:])) + 20) < 0.7


def test_detection_parole(speechlike):
    d = fx.SpeechDetector()
    rng = np.random.default_rng(0)
    noise = (rng.standard_normal(SR * 3) * 5e-4).astype(np.float32)
    s = [d(noise[i: i + 4800]) for i in range(0, len(noise), 4800)]
    assert not any(s[10:])
    v = speechlike(2) + noise[: SR * 2]
    assert np.mean([d(v[i: i + 4800]) for i in range(0, len(v), 4800)]) > 0.9


@pytest.mark.parametrize("ext", ["wav", "mp3", "flac", "ogg", "m4a"])
def test_import_des_formats(tmp_path, ext):
    import av
    p = tmp_path / f"a.{ext}"
    codec = {"wav": "pcm_s16le", "mp3": "libmp3lame", "flac": "flac", "ogg": "libopus", "m4a": "aac"}[ext]
    x = tone(440, 0.3, 1.5)
    with av.open(str(p), "w") as c:
        st = c.add_stream(codec, rate=SR)
        st.layout = "mono"
        rs = av.AudioResampler(st.format, "mono", SR, st.frame_size or 1024)
        f = av.AudioFrame.from_ndarray(x[None], "flt", "mono")
        f.sample_rate = SR
        for fr in (*rs.resample(f), *rs.resample(None)):
            for pk in st.encode(fr):
                c.mux(pk)
        for pk in st.encode(None):
            c.mux(pk)
    y = files.load(p)
    assert abs(len(y) - len(x)) < 4000 and abs(rms(y[9600:48000]) / rms(x) - 1) < 0.1


def test_fichier_corrompu(tmp_path):
    p = tmp_path / "x.wav"
    p.write_bytes(b"pas du son" * 50)
    with pytest.raises(ValueError):
        files.load(p)


@pytest.mark.parametrize("fmt", ["wav", "flac"])
def test_enregistreur(fmt):
    r = files.Recorder(fmt)
    x = tone(440, 0.3, 1)
    for i in range(0, len(x), 480):
        r.write(x[i: i + 480])
    y = files.load(r.close())
    assert len(y) == len(x) and np.abs(y - x).max() < 1e-4


def test_qualite_distingue_bon_et_mauvais(speechlike):
    good = speechlike(20)
    rng = np.random.default_rng(0)
    noisy = good + (rng.standard_normal(len(good)) * 0.03).astype(np.float32)
    clipped = np.clip(good * 12, -1, 1)
    a, b, c = (quality.analyse(z) for z in (good, noisy, clipped))
    assert b["snr"] < a["snr"] - 10 and b["note"] < a["note"]
    assert c["saturation"] > 1 and any("Saturation" in t for t in c["conseils"])


def test_nettoyage_retire_les_silences(speechlike):
    v = speechlike(4)
    x = np.concatenate((np.zeros(SR * 3), v, np.zeros(SR * 5), v)).astype(np.float32)
    y = quality.clean(x)
    assert 7 * SR < len(y) < 9.5 * SR and np.abs(y).max() <= 0.9
    assert all(SR <= len(s) <= 3.7 * SR for s in quality.slices(y))


@pytest.mark.parametrize("block", [2880, 5760, 12000])
@pytest.mark.parametrize("n", [441, 480, 1056])
def test_aucun_echantillon_perdu_avec_des_blocs_irreguliers(block, n):
    """Blocs livrés avec 0 à 15 ms de retard, tampons de pilote quelconques, 60 s simulées."""
    ring, rng = Ring(SR * 3), np.random.default_rng(0)
    rd = DriftReader(ring, margin=864, max_extra_ms=block / 48 + 60)
    due, k = [block + rng.integers(0, 720)], 0
    for t in range(0, SR * 60, n):
        while due[-1] <= t:
            ring.write(np.ones(block, np.float32))
            k += 1
            due.append((k + 1) * block + rng.integers(0, 720))
        rd.read(n)
    assert rd.skips == 0 and rd.underruns <= 2 and len(ring) < block + 5000
