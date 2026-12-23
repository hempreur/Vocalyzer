import json

import numpy as np
import torch

from vocalyzer.ai.converter import Converter, convert_array
from vocalyzer.ai.features import TimbreIndex
from vocalyzer.ai.voice import VoiceModel
from vocalyzer.audio import files
from vocalyzer.config import SR, Engine, Voice
from vocalyzer.training import train as T

CPU = torch.device("cpu")


def test_spectre_identique_a_la_reference_mel():
    """Trames alignées : un extrait de n*480 échantillons donne exactement n trames."""
    sp = T.Spectral(CPU)
    s = sp.spec(torch.randn(2, 480 * 50))
    assert s.shape == (2, 1025, 50) and sp.mel(s).shape == (2, 128, 50)


def test_cycle_complet_entrainement_reprise_conversion(tmp_path, speechlike, tiny_content, pitch_model, capsys):
    """Nettoyage -> extraction -> 2 époques -> reprise -> export -> conversion.
    Poids initiaux aléatoires : valide la chaîne, pas la qualité."""
    src = tmp_path / "s.wav"
    files.save(src, speechlike(8))
    items = T.prepare([src], tiny_content, pitch_model, CPU)
    assert len(items) >= 3 and all(i["wave"].shape[0] == i["n"] * 480 for i in items)
    T.build_index(items, tmp_path / "index.safetensors")
    items = [{'n': 60, 'wave': i['wave'][: 60 * 480], 'phone': i['phone'][:30], 'f0': i['f0'][:60]} for i in items[:2]]
    T.train(items, tmp_path, 1, 1, CPU, False, None, None)
    T.train(items, tmp_path, 2, 1, CPU, False, None, None)
    ev = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    ep = [e["epoch"] for e in ev if e["etape"] == "entrainement"]
    assert ep == [1, 2] and any(e["etape"] == "reprise" for e in ev)
    assert all(np.isfinite(e["mel"]) for e in ev if e["etape"] == "entrainement")
    v = VoiceModel(tmp_path / "voix.pth", CPU, False)
    idx = TimbreIndex.load(tmp_path / "index.safetensors", CPU, False)
    eng = Engine(block=20, context=60, crossfade=2, index_rate=0.5)
    c = Converter(v, tiny_content, pitch_model, idx, eng, Voice(), CPU)
    y = convert_array(c, speechlike(1))
    assert np.isfinite(y).all() and len(y) >= SR


def test_la_perte_diminue(speechlike, tiny_content, pitch_model):
    """Quelques pas sur un seul lot : le générateur doit réellement apprendre."""
    torch.manual_seed(0)
    g = T.SynthesizerTrnMs768NSFsid(1025, 36, *T.model_config()[2:], is_half=False)
    d = T.MultiPeriodDiscriminatorV2(False)
    og, od = (torch.optim.AdamW(m.parameters(), 2e-4, betas=(0.8, 0.99)) for m in (g, d))
    w = torch.from_numpy(speechlike(1.0))
    from vocalyzer.ai.resample import Resampler
    w16 = Resampler(SR, 16000)(w)
    it = {"wave": w[: 50 * 480], "phone": tiny_content(w16)[:25].half(), "f0": pitch_model(w16)[:50], "n": 50}
    amp, sp = torch.amp.GradScaler("cuda", enabled=False), T.Spectral(CPU)
    mel = [T._step([it], g, d, og, od, amp, sp, CPU, False)[0] for _ in range(14)]
    assert np.mean(mel[-3:]) < 0.8 * np.mean(mel[:3])


def test_evaluation_reconnait_une_transposition(speechlike, pitch_model):
    from vocalyzer.evaluate import compare
    a = speechlike(4, f0=140)
    b = np.concatenate((np.zeros(960, np.float32), speechlike(4, f0=140 * 2 ** (4 / 12))))
    r = compare(a, b, pitch_model)
    assert r["volume_correlation"] > 0.95 and abs(r["decalage_ms"] - 20) <= 10
    from vocalyzer.ai.features import Rmvpe
    if isinstance(pitch_model, Rmvpe):
        assert abs(r["transposition_demi_tons"] - 4) < 0.3 and r["intonation_correlation"] > 0.9
