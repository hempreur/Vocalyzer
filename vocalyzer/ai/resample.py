"""Rééchantillonneur polyphase et banc de filtres mel, en PyTorch pur."""
from __future__ import annotations

import math

import numpy as np
import torch
from torch.nn import functional as F


class Resampler:
    """Sinus cardinal fenêtré (Hann). Exécuté sur le GPU dans la même passe que l'IA."""

    def __init__(self, orig: int, new: int, device="cpu", zeros: int = 12, rolloff: float = 0.95):
        g = math.gcd(orig, new)
        self.orig, self.new = orig // g, new // g
        if self.orig == self.new:
            return
        base = min(self.orig, self.new) * rolloff
        self.width = math.ceil(zeros * self.orig / base)
        idx = torch.arange(-self.width, self.width + self.orig, dtype=torch.float64) / self.orig
        t = torch.arange(0, -self.new, -1, dtype=torch.float64)[:, None] / self.new + idx[None]
        t = (t * base).clamp(-zeros, zeros)
        win = torch.cos(t * math.pi / zeros / 2) ** 2
        k = torch.sinc(t) * win * (base / self.orig)
        self.kernel = k[:, None].float().to(device)

    def __call__(self, x: torch.Tensor) -> torch.Tensor:
        """x : [n] -> [ceil(n*new/orig)]"""
        if self.orig == self.new:
            return x
        n = x.shape[-1]
        y = F.pad(x[None, None], (self.width, self.width + self.orig))
        y = F.conv1d(y, self.kernel, stride=self.orig)
        return y[0].T.reshape(-1)[: math.ceil(n * self.new / self.orig)]


def mel_filters(sr: int, n_fft: int, n_mels: int, fmin: float, fmax: float | None, htk: bool) -> torch.Tensor:
    """Équivalent de librosa.filters.mel (norme Slaney), sans dépendre de librosa/numba."""
    fmax = fmax or sr / 2
    if htk:
        to_mel = lambda f: 2595.0 * np.log10(1.0 + np.asarray(f, float) / 700.0)
        to_hz = lambda m: 700.0 * (10.0 ** (m / 2595.0) - 1.0)
    else:
        sp, step = 200.0 / 3, math.log(6.4) / 27.0

        def to_mel(f):
            f = np.asarray(f, float)
            return np.where(f >= 1000, 15 + np.log(np.maximum(f, 1e-9) / 1000) / step, f / sp)

        def to_hz(m):
            return np.where(m >= 15, 1000 * np.exp(step * (m - 15)), sp * m)
    freqs = np.linspace(0, sr / 2, n_fft // 2 + 1)
    pts = to_hz(np.linspace(to_mel(fmin), to_mel(fmax), n_mels + 2))
    d = np.diff(pts)
    r = pts[:, None] - freqs[None]
    w = np.maximum(0, np.minimum(-r[:-2] / d[:-1, None], r[2:] / d[1:, None]))
    w *= (2.0 / (pts[2:] - pts[:-2]))[:, None]
    return torch.from_numpy(w.astype(np.float32))
