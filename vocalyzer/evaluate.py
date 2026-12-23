"""Mesures objectives de conservation du jeu vocal (source comparée à la conversion)."""
from __future__ import annotations

import numpy as np
import torch

from .ai.resample import Resampler
from .config import FRAME, SR


def _env(x: np.ndarray) -> np.ndarray:
    n = len(x) // FRAME
    e = 20 * np.log10(np.sqrt(np.mean(x[: n * FRAME].reshape(n, FRAME) ** 2, 1)) + 1e-4)
    return np.convolve(e, np.ones(5) / 5, "same")


def align(src: np.ndarray, out: np.ndarray, max_ms: int = 100) -> int:
    """Décalage résiduel (trames de 10 ms) maximisant la corrélation des enveloppes."""
    a, b = _env(src), _env(out)
    n = min(len(a), len(b))
    best = max(range(-max_ms // 10, max_ms // 10 + 1),
               key=lambda k: np.corrcoef(a[max(0, -k): n - max(0, k)], b[max(0, k): n - max(0, -k)])[0, 1])
    return best


def compare(src: np.ndarray, out: np.ndarray, pitch, content=None, device=torch.device("cpu")) -> dict:
    k = align(src, out) * FRAME
    src, out = (src[: len(src) - k], out[k:]) if k >= 0 else (src[-k:], out[: len(out) + k])
    n = min(len(src), len(out)) // FRAME * FRAME
    src, out = src[:n], out[:n]
    dn = Resampler(SR, 16000, device)
    a, b = (dn(torch.from_numpy(np.ascontiguousarray(z)).to(device)) for z in (src, out))
    fa, fb = pitch(a).cpu().numpy(), pitch(b).cpu().numpy()
    v = (fa > 0) & (fb > 0)
    r = {"decalage_ms": k / 48, "volume_correlation": round(float(np.corrcoef(_env(src), _env(out))[0, 1]), 3),
         "voisement_accord": round(float(np.mean((fa > 0) == (fb > 0))), 3),
         "intonation_correlation": None, "transposition_demi_tons": None, "intonation_ecart_demi_tons": None}
    if v.sum() > 20:
        x, y = 12 * np.log2(fa[v]), 12 * np.log2(fb[v])
        shift = float(np.median(y - x))
        r["transposition_demi_tons"] = round(shift, 2)
        r["intonation_ecart_demi_tons"] = round(float(np.median(np.abs(y - x - shift))), 2)
        if x.std() > 0.1:
            r["intonation_correlation"] = round(float(np.corrcoef(x, y)[0, 1]), 3)
    if content is not None:
        p, q = content(a).float(), content(b).float()
        r["contenu_similarite"] = round(float(torch.nn.functional.cosine_similarity(p, q, dim=1).mean()), 3)
    return r
