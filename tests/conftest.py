import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["VOCALYZER_HOME"] = tempfile.mkdtemp(prefix="nvs_test_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest

SR = 48000


@pytest.fixture(scope="session")
def speechlike():
    """Signal voisé synthétique (glissando, formants, syllabes). Ce n'est pas de la vraie parole."""
    def make(sec=3.0, f0=140.0, sr=SR, seed=0):
        rng = np.random.default_rng(seed)
        t = np.arange(int(sec * sr)) / sr
        f = f0 * 2 ** (0.25 * np.sin(2 * np.pi * 0.7 * t))
        ph = 2 * np.pi * np.cumsum(f) / sr
        x = sum(np.sin(k * ph) / k * np.exp(-((k * f0 - 600) / 900) ** 2) for k in range(1, 25))
        env = np.clip(np.sin(2 * np.pi * 2.5 * t) + 0.4, 0, 1)
        return (0.25 * x / np.abs(x).max() * env + 1e-4 * rng.standard_normal(len(t))).astype(np.float32)
    return make


@pytest.fixture(scope="session")
def random_voice(tmp_path_factory):
    """Voix RVC v2 48 kHz de vraie architecture mais aux poids ALÉATOIRES :
    vérifie la mécanique, pas la qualité vocale."""
    import torch
    from vocalyzer.training.rvc_config import model_config
    from vocalyzer.ai.rvc.models import SynthesizerTrnMs768NSFsid
    torch.manual_seed(0)
    cfg = model_config(n_speakers=1)
    net = SynthesizerTrnMs768NSFsid(*cfg, is_half=False)
    w = {k: v.half() for k, v in net.state_dict().items() if "enc_q" not in k}
    p = tmp_path_factory.mktemp("voix") / "alea.pth"
    torch.save({"weight": w, "config": cfg, "version": "v2", "f0": 1, "sr": "48k"}, p)
    return p


@pytest.fixture(scope="session")
def tiny_content():
    import torch
    from transformers import HubertConfig, HubertModel
    from vocalyzer.ai.features import ContentVec
    torch.manual_seed(0)
    m = HubertModel(HubertConfig(num_hidden_layers=1, intermediate_size=256))
    return ContentVec(None, torch.device("cpu"), False, model=m)


class SinePitch:
    """Remplace RMVPE quand ses poids ne sont pas présents."""
    def __call__(self, wav16, threshold=0.03):
        import torch
        return torch.full((len(wav16) // 160 + 1,), 150.0)


@pytest.fixture(scope="session")
def pitch_model():
    import torch
    from vocalyzer.ai.features import Rmvpe
    p = os.environ.get("RMVPE_PATH")
    return Rmvpe(p, torch.device("cpu"), False) if p else SinePitch()
