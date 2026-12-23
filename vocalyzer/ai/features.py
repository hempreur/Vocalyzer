"""Extraction du contenu (ContentVec), de la hauteur (RMVPE) et index de timbre."""
from __future__ import annotations

from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F

from .resample import mel_filters
from .rvc.rmvpe_net import E2E

F0_MIN, F0_MAX = 50.0, 1100.0


def pick_device() -> tuple[torch.device, bool]:
    """(périphérique, FP16). FP16 uniquement sur les GPU où il est fiable (RTX)."""
    if torch.cuda.is_available():
        major, minor = torch.cuda.get_device_capability(0)
        return torch.device("cuda:0"), (major, minor) >= (7, 0) and " 16" not in torch.cuda.get_device_name(0)
    return torch.device("cpu"), False


class ContentVec:
    def __init__(self, folder: Path, device: torch.device, half: bool, model: nn.Module | None = None):
        if model is None:
            from transformers import HubertModel

            class HubertProj(HubertModel):
                def __init__(self, config):
                    super().__init__(config)
                    self.final_proj = nn.Linear(config.hidden_size, config.classifier_proj_size)

            model = HubertProj.from_pretrained(str(folder), local_files_only=True)
        self.model = model.to(device, torch.float16 if half else torch.float32).eval()
        self.dtype = torch.float16 if half else torch.float32

    @torch.inference_mode()
    def __call__(self, wav16: torch.Tensor, version: str = "v2") -> torch.Tensor:
        """[n] à 16 kHz -> [frames de 20 ms, 768 (v2) ou 256 (v1)]"""
        x = wav16.to(self.dtype)[None]
        if version == "v1":
            h = self.model(x, output_hidden_states=True).hidden_states[9]
            return self.model.final_proj(h)[0]
        return self.model(x).last_hidden_state[0]


class Rmvpe:
    def __init__(self, path: Path, device: torch.device, half: bool):
        net = E2E(4, 1, (2, 2))
        ck = torch.load(path, map_location="cpu", weights_only=True)
        net.load_state_dict(ck.get("model", ck))
        self.net = net.to(device, torch.float16 if half else torch.float32).eval()
        self.device, self.half = device, half
        self.mel = mel_filters(16000, 1024, 128, 30, 8000, True).to(device)
        self.win = torch.hann_window(1024, device=device)
        self.cents = F.pad(20 * torch.arange(360, device=device) + 1997.3794084376191, (4, 4)).float()

    @torch.inference_mode()
    def __call__(self, wav16: torch.Tensor, threshold: float = 0.03) -> torch.Tensor:
        """[n] à 16 kHz -> F0 en Hz par trame de 10 ms (0 = non voisé), centré."""
        spec = torch.stft(wav16.float()[None], 1024, 160, 1024, self.win, center=True,
                          pad_mode="reflect", return_complex=True).abs()
        mel = torch.log(torch.clamp(self.mel @ spec, min=1e-5))
        n = mel.shape[-1]
        mel = F.pad(mel, (0, -n % 32))
        s = self.net(mel.half() if self.half else mel)[0, :n].float()
        # moyenne pondérée des cents autour du maximum
        c = s.argmax(1)
        idx = c[:, None] + torch.arange(9, device=s.device)
        w = F.pad(s, (4, 4)).gather(1, idx)
        cents = (w * self.cents[idx]).sum(1) / w.sum(1).clamp_min(1e-9)
        f0 = 10 * 2 ** (cents / 1200)
        return torch.where(s.amax(1) > threshold, f0, torch.zeros_like(f0))


def coarse(f0: torch.Tensor) -> torch.Tensor:
    """Quantification mel sur 1..255 attendue par RVC."""
    lo, hi = (1127 * torch.log1p(torch.tensor(v / 700)).item() for v in (F0_MIN, F0_MAX))
    m = 1127 * torch.log1p(f0 / 700)
    m = torch.where(m > 0, (m - lo) * 254 / (hi - lo) + 1, m)
    return m.clamp(1, 255).round().long()


class TimbreIndex:
    """Recherche exacte des plus proches voisins sur le GPU (remplace FAISS)."""

    def __init__(self, vectors: torch.Tensor, device: torch.device, half: bool):
        self.v = vectors.to(device, torch.float16 if half else torch.float32)
        self.sq = self.v.float().pow(2).sum(1)

    @classmethod
    def load(cls, path: Path, device, half) -> "TimbreIndex":
        from safetensors.torch import load_file
        return cls(load_file(str(path))["vectors"], device, half)

    @torch.inference_mode()
    def blend(self, feats: torch.Tensor, rate: float, k: int = 8) -> torch.Tensor:
        k = min(k, len(self.v))
        q = feats.float()
        d = self.sq[None] - 2 * (feats.to(self.v.dtype) @ self.v.T).float() + q.pow(2).sum(1, keepdim=True)
        val, idx = d.topk(k, largest=False)
        w = val.clamp_min(1e-6).pow(-2)
        w = w / w.sum(1, keepdim=True)
        near = (self.v[idx].float() * w[..., None]).sum(1)
        return (near * rate + q * (1 - rate)).to(feats.dtype)
