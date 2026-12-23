"""Vrais modèles officiels, sans poids aléatoires. Actif si MODELES_REELS pointe vers leur dossier."""
import os
from pathlib import Path

import numpy as np
import pytest
import torch

ROOT = os.environ.get("MODELES_REELS")
pytestmark = pytest.mark.skipif(not ROOT, reason="modèles officiels absents (MODELES_REELS)")


def test_conversion_avec_les_poids_officiels(tmp_path, speechlike):
    """ContentVec, RMVPE et générateur RVC pré-entraîné : la mélodie doit suivre la source."""
    from vocalyzer.ai.converter import Converter, convert_array
    from vocalyzer.ai.features import ContentVec, Rmvpe
    from vocalyzer.ai.voice import VoiceModel
    from vocalyzer.config import MODES, Voice
    from vocalyzer.evaluate import compare
    from vocalyzer.training.rvc_config import model_config
    cpu, root = torch.device("cpu"), Path(ROOT)
    sd = torch.load(root / "f0G48k.pth", map_location="cpu", weights_only=True)["model"]
    p = tmp_path / "base.pth"
    torch.save({"weight": {k: v for k, v in sd.items() if "enc_q" not in k}, "config": model_config(),
                "version": "v2", "f0": 1}, p)
    content, pitch = ContentVec(root / "contentvec", cpu, False), Rmvpe(root / "rmvpe.pt", cpu, False)
    c = Converter(VoiceModel(p, cpu, False), content, pitch, None, MODES["BALANCED"], Voice(pitch=3), cpu)
    x = speechlike(4)
    y = convert_array(c, x)
    r = compare(x, y, pitch, content)
    print(r)
    assert np.sqrt(np.mean(y**2)) > 0.01
    assert r["intonation_correlation"] > 0.9 and abs(r["transposition_demi_tons"] - 3) < 0.5
    assert r["volume_correlation"] > 0.8


def test_discriminateur_officiel_charge():
    from vocalyzer.ai.rvc.models import MultiPeriodDiscriminatorV2
    sd = torch.load(Path(ROOT) / "f0D48k.pth", map_location="cpu", weights_only=True)["model"]
    MultiPeriodDiscriminatorV2(False).load_state_dict(sd)
