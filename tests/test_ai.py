import os

import numpy as np
import pytest
import torch

from vocalyzer.ai.converter import Converter, convert_array
from vocalyzer.ai.features import TimbreIndex
from vocalyzer.ai.resample import Resampler, mel_filters
from vocalyzer.ai.voice import VoiceModel
from vocalyzer.config import FRAME, MODES, SR, Engine, Voice

CPU = torch.device("cpu")


@pytest.mark.parametrize("a,b", [(48000, 16000), (40000, 48000), (32000, 48000), (480, 431)])
def test_resampler_preserve_un_sinus(a, b):
    t = torch.arange(a * 1 if a > 1000 else 9600) / a
    f = 440.0 if a > 1000 else a / 40
    y = Resampler(a, b)(torch.sin(2 * torch.pi * f * t))
    ref = torch.sin(2 * torch.pi * f * torch.arange(len(y)) / b)
    assert (y - ref)[200:-200].abs().max() < 2e-3


def test_resampler_supprime_le_repliement():
    t = torch.arange(SR) / SR
    y = Resampler(SR, 16000)(torch.sin(2 * torch.pi * 12000 * t))
    assert y[200:-200].abs().max() < 1e-2


@pytest.mark.parametrize("args", [(16000, 1024, 128, 30, 8000, True), (48000, 2048, 128, 0, None, False)])
def test_mel_identique_a_librosa(args):
    librosa = pytest.importorskip("librosa")
    sr, n, m, lo, hi, htk = args
    ref = librosa.filters.mel(sr=sr, n_fft=n, n_mels=m, fmin=lo, fmax=hi, htk=htk)
    assert np.allclose(mel_filters(*args).numpy(), ref, atol=1e-6)


@pytest.mark.skipif(not os.environ.get("RMVPE_PATH"), reason="poids RMVPE absents (RMVPE_PATH)")
def test_rmvpe_reel_suit_la_hauteur(pitch_model):
    t = np.arange(32000) / 16000
    f = np.linspace(120, 260, len(t))
    ph = 2 * np.pi * np.cumsum(f) / 16000
    x = sum(np.sin(k * ph) / k for k in range(1, 12)) * 0.1
    got = pitch_model(torch.tensor(x, dtype=torch.float32)).numpy()[10:-10]
    want = np.interp(np.arange(len(got)) + 10, np.arange(len(t)) / 160, f)
    assert (got > 0).mean() > 0.98
    assert np.median(np.abs(1200 * np.log2(got[got > 0] / want[got > 0]))) < 15  # centièmes de demi-ton


def test_index_retrouve_les_voisins():
    torch.manual_seed(0)
    v = torch.randn(500, 768)
    idx = TimbreIndex(v, CPU, False)
    q = v[:5] + 0.001 * torch.randn(5, 768)
    assert torch.allclose(idx.blend(q, 1.0, k=1), v[:5])
    assert torch.allclose(idx.blend(q, 0.0), q)


def make(voice, content, f0_model, eng, **kw):
    return Converter(VoiceModel(voice, CPU, False), content, f0_model, None, eng, Voice(**kw), CPU)


@pytest.mark.parametrize("mode", list(MODES))
@pytest.mark.parametrize("formant", [0.0, 2.0, -3.0])
def test_flux_longueur_et_valeurs(random_voice, tiny_content, pitch_model, speechlike, mode, formant):
    c = make(random_voice, tiny_content, pitch_model, MODES[mode], formant=formant, pitch=3)
    x = speechlike(1.0)
    n = c.block * FRAME
    for i in range(0, 3 * n, n):
        y = c.process(np.resize(x[i:], n))
        assert y.shape == (n,) and y.dtype == np.float32 and np.isfinite(y).all()


def test_convert_array_garde_la_duree(random_voice, tiny_content, pitch_model, speechlike):
    c = make(random_voice, tiny_content, pitch_model, Engine(block=10, context=60, crossfade=2))
    x = speechlike(0.95)
    assert 0 <= len(convert_array(c, x)) - len(x) < c.block * FRAME


def test_raccord_sans_clic(random_voice, tiny_content, pitch_model):
    """SOLA seul : un signal continu découpé en blocs doit ressortir continu."""
    c = make(random_voice, tiny_content, pitch_model, Engine(block=6, context=60, crossfade=2))
    f = 173.0
    out = []
    for k in range(30):
        # chaque bloc arrive avec un décalage de phase différent, comme en synthèse réelle
        t = (np.arange(c.ret * FRAME) + k * c.block * FRAME + 60 * (k % 3)) / SR
        out.append(c._sola(torch.tensor(np.sin(2 * np.pi * f * t), dtype=torch.float32)).numpy())
    y = np.concatenate(out[2:])
    assert np.abs(np.diff(y)).max() < 1.25 * 2 * np.pi * f / SR


def test_enveloppe_suit_le_micro(random_voice, tiny_content, pitch_model):
    c = make(random_voice, tiny_content, pitch_model, Engine(block=20, context=60, crossfade=2), envelope=1.0)
    n = c.ret * FRAME
    ramp = torch.linspace(0.01, 0.5, n)
    c.win = c.win.clone()
    c.win[-n:] = ramp * torch.randn(n)
    y = c._match_envelope(torch.randn(n) * 0.2)
    assert 0.8 < y[: n // 4].std() / c.win[-n: -3 * n // 4].std() < 1.25
    assert 0.8 < y[-n // 4:].std() / c.win[-n // 4:].std() < 1.25


def test_pth_piege_refuse(tmp_path):
    import pickle

    class Evil:
        def __reduce__(self):
            return (os.system, ("echo pirate > " + str(tmp_path / "x"),))
    p = tmp_path / "evil.pth"
    p.write_bytes(pickle.dumps(Evil()))
    with pytest.raises(ValueError):
        VoiceModel(p, CPU, False)
    assert not (tmp_path / "x").exists()


def test_silence_puis_parole_depuis_un_autre_fil(random_voice, tiny_content, pitch_model, speechlike):
    """Régression : modifier l'état hors du mode inférence faisait échouer chaque silence."""
    import threading
    c = make(random_voice, tiny_content, pitch_model, Engine(block=6, context=60, crossfade=2))
    x, errs = speechlike(0.06), []

    def run():
        try:
            for f in (c.process, c.silence, c.silence, c.process, c.push, c.process, lambda _: c.reset(), c.process):
                f(x)
        except Exception as e:
            errs.append(e)
    t = threading.Thread(target=run)
    t.start()
    t.join()
    assert not errs


def test_phase_continue_entre_blocs():
    """L'excitation de deux fenêtres décalées d'un bloc coïncide sur leur partie commune."""
    from vocalyzer.ai.converter import StreamState
    from vocalyzer.ai.rvc.models import SineGen
    f0 = torch.cat((torch.linspace(120, 180, 50), torch.zeros(6), torch.linspace(180, 140, 24)))
    g, st = SineGen(48000), StreamState(16, 0.33)
    a = g(f0[None, :60], 480, st)[0][0, :, 0]
    b = g(f0[None, 16:76], 480, st)[0][0, :, 0]
    assert (a[16 * 480:] - b[: 44 * 480]).abs().max() < 2e-3


def test_reglages_sans_decalage_de_parametres():
    from vocalyzer.config import from_dict, to_dict
    for e in MODES.values():
        assert from_dict(Engine, to_dict(e)) == e and 10 <= e.safety_ms <= 60 and e.lookahead <= 10
