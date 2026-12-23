"""Analyse, nettoyage et découpage des échantillons d'entraînement."""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, sosfiltfilt, stft

from ..config import SR


def _frames(x: np.ndarray, size: int = 960) -> np.ndarray:
    n = len(x) // size
    return np.sqrt(np.mean(x[: n * size].reshape(n, size) ** 2, 1) + 1e-12)


def speech_mask(x: np.ndarray) -> np.ndarray:
    """Masque de parole par trame de 20 ms, élargi de 100 ms."""
    e = 20 * np.log10(_frames(x))
    if not len(e):
        return np.zeros(0, bool)
    lo, hi = np.percentile(e, 5), np.percentile(e, 95)
    m = e > (max(lo + 0.3 * (hi - lo), -60) if hi - lo > 8 else -60)
    return np.convolve(m, np.ones(11), "same") > 0


def analyse(x: np.ndarray, rate: int = SR) -> dict:
    """Rapport chiffré, note sur 100 et conseils. Toutes les valeurs sont mesurées."""
    dur = len(x) / SR
    m = speech_mask(x)
    e = _frames(x)
    speech = float(m.sum() * 0.02)
    # bruit = trames les plus faibles ; élimine le silence numérique pur
    quiet = e[e > 2e-6]
    noise = float(np.percentile(quiet, 5)) if len(quiet) else 1e-6
    level = float(np.sqrt(np.mean(e[m] ** 2))) if m.any() else 1e-6
    snr = float(np.clip(20 * np.log10(level / max(noise, 1e-6)), 0, 90))
    clip = float(np.mean(np.abs(x) > 0.995) * 100) if len(x) else 0.0
    bw = 0.0
    if speech > 0.5:
        f, _, z = stft(x[: SR * 60], SR, nperseg=2048)
        p = np.mean(np.abs(z) ** 2, 1)
        p = 10 * np.log10(p + 1e-14)
        above = np.nonzero(p > max(p.max() - 75, -115))[0]
        bw = float(f[above[-1]]) if len(above) else 0.0
    r = {"duree": round(dur, 2), "parole": round(speech, 2), "snr": round(snr, 1),
         "saturation": round(clip, 3), "bande": round(bw), "niveau": round(20 * np.log10(level), 1), "taux": rate}
    note, tips = 100.0, []
    if speech < 3:
        note -= 50
        tips.append("Trop peu de parole : visez au moins 10 secondes par fichier.")
    if snr < 40:
        note -= (40 - snr) * 1.6
        if snr < 30:
            tips.append("Bruit de fond marqué : enregistrez dans une pièce calme, micro à 15 cm.")
    if clip > 0.01:
        note -= min(35, 10 + clip * 20)
        tips.append("Saturation détectée : baissez le gain du micro et réenregistrez.")
    if bw and bw < 10000:
        note -= 15 if bw > 7000 else 30
        tips.append("Son étouffé (aigus absents) : évitez les appels téléphoniques et MP3 très compressés.")
    if r["niveau"] < -38 and speech > 0:
        note -= 10
        tips.append("Niveau très faible : rapprochez-vous du micro.")
    if not tips:
        tips.append("Bon échantillon.")
    r["note"], r["conseils"] = int(np.clip(note, 0, 100)), tips
    return r


def summary(reports: list[dict]) -> str:
    """Conseil global selon la durée totale de parole exploitable."""
    ok = sum(r["parole"] for r in reports if r["note"] >= 40)
    if ok < 60:
        return f"{ok:.0f} s de parole exploitable : insuffisant pour un entraînement fiable (minimum 1 min)."
    if ok < 600:
        return f"{ok / 60:.1f} min exploitables : entraînement possible, 10 min ou plus recommandées."
    return f"{ok / 60:.1f} min exploitables : quantité recommandée atteinte."


def clean(x: np.ndarray, denoise: bool = False) -> np.ndarray:
    """Coupe-bas 48 Hz, réduction de bruit facultative, retrait des silences, niveau -1 dBFS max."""
    if len(x) < 4800:
        return x
    x = sosfiltfilt(butter(5, 48, "high", fs=SR, output="sos"), x).astype(np.float32)
    if denoise:
        from .effects import SpectralCleaner
        pad = np.concatenate((x, np.zeros(480 + (-len(x)) % 480, np.float32)))
        c = SpectralCleaner()
        c(pad[: SR * 3 // 480 * 480], 0.6, 0)        # apprentissage du bruit
        x = c(pad, 0.6, 0)[480: 480 + len(x)]
    parts = [x[a:b] for a, b in regions(x)]
    if not parts:
        return x[:0]
    k = 240
    r = np.linspace(0, 1, k, dtype=np.float32)
    out = []
    for p in parts:
        p = p.copy()
        p[:k] *= r
        p[-k:] *= r[::-1]
        out.append(p)
    y = np.concatenate(out)
    peak = float(np.percentile(np.abs(y), 99.95)) + 1e-9
    return np.clip(y * min(0.7 / peak, 30), -0.89, 0.89).astype(np.float32)


def regions(x: np.ndarray, min_gap: float = 0.4) -> list[tuple[int, int]]:
    """Zones de parole ; les pauses plus courtes que min_gap sont conservées."""
    m = speech_mask(x).astype(np.int8)
    d = np.diff(np.concatenate(([0], m, [0])))
    a, b = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
    out: list[list[int]] = []
    for s, e in zip(a, b):
        if out and (s - out[-1][1]) * 0.02 < min_gap:
            out[-1][1] = e
        else:
            out.append([s, e])
    return [(s * 960, min(e * 960, len(x))) for s, e in out if e - s >= 15]


def slices(x: np.ndarray, sec: float = 3.7, overlap: float = 0.3) -> list[np.ndarray]:
    """Extraits d'entraînement de 1 à 3,7 s."""
    out, n, h = [], int(sec * SR), int((sec - overlap) * SR)
    for i in range(0, max(1, len(x)), h):
        s = x[i: i + n]
        if len(s) >= SR and np.abs(s).max() > 0.01:
            out.append(s)
        if i + n >= len(x):
            break
    return out
