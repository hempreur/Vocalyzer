"""Effets temps réel (mono, 48 kHz). Chaque effet conserve son état entre les blocs.

Un effet coupé n'est pas calculé. Les longueurs de bloc sont multiples de 480.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.signal import sosfilt

from ..config import FRAME, SR, Effects

SUB = 48   # sous-bloc de 1 ms pour les enveloppes


def db(x: float) -> float:
    return 10 ** (x / 20)


def _sub_peak(x):
    return np.abs(x.reshape(-1, SUB)).max(1)


def _sub_rms(x):
    return np.sqrt(np.mean(x.reshape(-1, SUB) ** 2, 1))


class SmoothGain:
    """Gain sans clic : rampe sur le bloc entre l'ancienne et la nouvelle valeur."""
    def __init__(self): self.g = 1.0

    def __call__(self, x, target):
        if target == self.g:
            return x if target == 1.0 else x * np.float32(target)
        r = np.linspace(self.g, target, len(x), dtype=np.float32)
        self.g = target
        return x * r


class _Env:
    """Interpole des gains calculés toutes les 1 ms à la résolution de l'échantillon."""
    def __init__(self): self.prev = 1.0

    def apply(self, x, gains):
        pts = np.concatenate(([self.prev], gains))
        self.prev = float(gains[-1])
        ramp = pts[:-1, None] + (pts[1:] - pts[:-1])[:, None] * (np.arange(1, SUB + 1) / SUB)
        return (x * ramp.reshape(-1)).astype(np.float32)


class Gate:
    def __init__(self):
        self.env, self.g, self.hold = _Env(), 1.0, 0

    def __call__(self, x, thr_db):
        lvl, op, cl = _sub_rms(x), db(thr_db), db(thr_db - 6)
        out = np.empty(len(lvl))
        for i, v in enumerate(lvl):
            if v > op:
                self.hold = 120           # ms de maintien
            elif v < cl and self.hold:
                self.hold -= 1
            t = 1.0 if self.hold else 0.0
            self.g += (t - self.g) * (0.6 if t > self.g else 0.03)
            out[i] = self.g
        return self.env.apply(x, out)


class Compressor:
    def __init__(self):
        self.env, self.red = _Env(), 0.0

    def __call__(self, x, thr, ratio, att_ms, rel_ms, makeup):
        lvl = 20 * np.log10(np.maximum(_sub_rms(x), 1e-7))
        a, r = 1 - math.exp(-1 / max(att_ms, 0.1)), 1 - math.exp(-1 / max(rel_ms, 1))
        knee, slope = 6.0, 1 - 1 / max(ratio, 1)
        o = lvl - thr
        want = slope * np.where(o <= -knee / 2, 0, np.where(o >= knee / 2, o, (o + knee / 2) ** 2 / (2 * knee)))
        g = np.empty(len(lvl))
        for i, w in enumerate(want):
            self.red += (w - self.red) * (a if w > self.red else r)
            g[i] = self.red
        return self.env.apply(x, 10 ** ((makeup - g) / 20))


class Leveler:
    """Normalisation continue du volume (RMS de la parole), lente et bornée à ±15 dB."""
    def __init__(self):
        self.env, self.pw, self.g = _Env(), None, 0.0

    def __call__(self, x, target_db):
        out = np.empty(len(x) // SUB)
        for i, v in enumerate(_sub_rms(x)):
            if v > 0.003:     # n'amplifie pas le silence
                p = v * v
                self.pw = p if self.pw is None else self.pw + (p - self.pw) * 0.002
                want = np.clip(target_db - 10 * math.log10(self.pw), -15, 15)
                self.g += (want - self.g) * 0.005
            out[i] = 10 ** (self.g / 20)
        return self.env.apply(x, out)


class Limiter:
    """Limiteur à anticipation de 1 ms : la sortie ne dépasse jamais le plafond."""
    def __init__(self):
        self.held = np.zeros(SUB, np.float32)
        self.g, self.prev = 1.0, 1.0

    def __call__(self, x, ceiling_db):
        c = db(ceiling_db)
        y = np.concatenate((self.held, x))
        self.held = y[-SUB:].copy()
        need = np.minimum(1.0, c / np.maximum(_sub_peak(y), 1e-9))
        # gain à la frontière entre deux sous-blocs = le plus strict des deux
        edge = np.minimum(need[:-1], need[1:])
        g = np.empty(len(edge))
        for i, e in enumerate(edge):
            self.g = min(e, self.g + (1 - self.g) * 0.012)
            g[i] = self.g
        pts = np.concatenate(([self.prev], g))
        self.prev = g[-1]
        t = np.arange(1, SUB + 1) / SUB
        ramp = (pts[:-1, None] + np.diff(pts)[:, None] * t).reshape(-1)
        return np.clip(y[:-SUB] * ramp, -c, c).astype(np.float32)


def _biquad(kind: str, f: float, gain: float, q: float) -> np.ndarray:
    """Formules RBJ (Audio EQ Cookbook)."""
    a = 10 ** (gain / 40)
    w = 2 * math.pi * min(max(f, 10), SR * 0.49) / SR
    c, al = math.cos(w), math.sin(w) / (2 * max(q, 0.05))
    if kind == "peak":
        n, d = (1 + al * a, -2 * c, 1 - al * a), (1 + al / a, -2 * c, 1 - al / a)
    else:
        s = 2 * math.sqrt(a) * al
        k = 1 if kind == "low" else -1
        n = (a * (a + 1 - k * (a - 1) * c + s), k * 2 * a * (a - 1 - k * (a + 1) * c),
             a * (a + 1 - k * (a - 1) * c - s))
        d = (a + 1 + k * (a - 1) * c + s, -k * 2 * (a - 1 + k * (a + 1) * c), a + 1 + k * (a - 1) * c - s)
    return np.array([*(v / d[0] for v in n), 1.0, d[1] / d[0], d[2] / d[0]])


class Filters:
    """Cascade de biquads recalculée seulement quand un réglage change."""
    def __init__(self):
        self.key, self.sos, self.zi = None, None, None

    def __call__(self, x, specs: tuple):
        if specs != self.key:
            sos = np.array([_biquad(*s) for s in specs])
            if self.zi is None or len(self.zi) != len(sos):
                self.zi = np.zeros((len(sos), 2))
            self.key, self.sos = specs, sos
        y, self.zi = sosfilt(self.sos, x, zi=self.zi)
        return y.astype(np.float32)


class SpectralCleaner:
    """Réduction de bruit (Wiener, plancher suivi par minimum glissant) et de
    réverbération tardive de la pièce. Retard : 10 ms.

    Ce n'est pas un annuleur d'écho acoustique : l'écho d'un correspondant sorti
    par des haut-parleurs n'est pas supprimé (utiliser un casque).
    """
    N, H = 2 * FRAME, FRAME

    def __init__(self):
        self.w = np.sqrt(np.hanning(self.N + 1)[:-1]).astype(np.float32)
        bins = self.N // 2 + 1
        self.inp, self.out = np.zeros(self.H, np.float32), np.zeros(self.H, np.float32)
        self.noise = np.full(bins, 1e-7)
        self.sm = np.full(bins, 1e-7)
        self.mins = np.full((8, bins), np.inf)
        self.k = 0
        self.snr = np.ones(bins)
        self.hist = np.zeros((6, bins))
        self.g = np.ones(bins)

    def __call__(self, x, noise_amt: float, rev_amt: float):
        out = np.empty_like(x)
        for i in range(0, len(x), self.H):
            blk = x[i: i + self.H]
            s = np.fft.rfft(np.concatenate((self.inp, blk)) * self.w)
            self.inp = blk.copy()
            y = np.fft.irfft(s * self._gain(np.abs(s) ** 2 + 1e-12, noise_amt, rev_amt)) * self.w
            out[i: i + self.H] = self.out + y[: self.H]
            self.out = y[self.H:].astype(np.float32)
        return out

    def _gain(self, p, na, ra):
        self.sm = 0.8 * self.sm + 0.2 * p
        slot = (self.k // 16) % 8              # minimum sur ~1,3 s
        if self.k % 16 == 0:
            self.mins[slot] = self.sm
        self.mins[slot] = np.minimum(self.mins[slot], self.sm)
        self.noise = 0.9 * self.noise + 0.1 * np.min(self.mins, 0) * 2.0
        # réverbération tardive : fraction décroissante de l'énergie d'il y a 60 ms
        late = self.hist[self.k % 6] * 0.35 * ra
        self.hist[self.k % 6] = self.sm
        self.k += 1
        unwanted = self.noise * na * 1.5 + late + 1e-12
        post = p / unwanted
        prio = 0.96 * self.snr + 0.04 * np.maximum(post - 1, 0)
        g = np.maximum(prio / (1 + prio), db(-24 * max(na, ra)))
        self.snr = np.minimum(g * g * post, 1e6)
        self.g = np.where(g > self.g, 0.3 * self.g + 0.7 * g, 0.6 * self.g + 0.4 * g)
        return self.g


class PitchShifter:
    """Transposition temporelle à deux têtes de lecture (~20 ms de retard moyen).
    Sert surtout quand l'IA est coupée ; avec une voix IA, préférer sa propre transposition."""
    W = 1920

    def __init__(self):
        self.hist = np.zeros(self.W + 4, np.float32)
        self.ph = 0.0

    def __call__(self, x, semitones):
        rate = 1 - 2 ** (semitones / 12)          # variation du retard par échantillon
        buf = np.concatenate((self.hist, x))
        self.hist = buf[-len(self.hist):].copy()
        n = np.arange(len(x))
        ph = (self.ph + n * rate / self.W) % 1.0
        self.ph = (self.ph + len(x) * rate / self.W) % 1.0
        out = np.zeros(len(x))
        for k in (0.0, 0.5):
            p = (ph + k) % 1.0
            pos = n + len(self.hist) - p * self.W - 1
            i = pos.astype(np.int64)
            f = pos - i
            out += (buf[i] * (1 - f) + buf[np.minimum(i + 1, len(buf) - 1)] * f) * np.sin(np.pi * p) ** 2
        return out.astype(np.float32)


class SpeechDetector:
    """Détection de parole : énergie au-dessus du bruit de fond, avec maintien de 300 ms."""
    def __init__(self):
        self.floor, self.hold, self.active = 1e-3, 0, False

    def __call__(self, x) -> bool:
        for f in x.reshape(-1, FRAME):
            e = float(np.sqrt(np.mean(f * f))) + 1e-7
            self.floor = min(max(self.floor * 1.0003, 3e-5), 0.02) if e > self.floor else 0.7 * self.floor + 0.3 * e
            if e > max(3.0 * self.floor, 2e-4):
                self.hold = 30
            elif self.hold:
                self.hold -= 1
        self.active = self.hold > 0
        return self.active


class Chain:
    """Chaîne complète : `pre` avant l'IA, `post` après, `limit` en tout dernier."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.gin, self.gout = SmoothGain(), SmoothGain()
        self.gate, self.comp, self.lev, self.lim = Gate(), Compressor(), Leveler(), Limiter()
        self.clean, self.shift = SpectralCleaner(), PitchShifter()
        self.eq, self.tone = Filters(), Filters()

    def pre(self, x: np.ndarray, e: Effects) -> np.ndarray:
        x = self.gin(x, db(e.input_gain))
        if e.denoise_on or e.dereverb_on:
            x = self.clean(x, e.denoise_strength if e.denoise_on else 0.0,
                           e.dereverb_strength if e.dereverb_on else 0.0)
        if e.gate_on:
            x = self.gate(x, e.gate_db)
        return x

    def post(self, x: np.ndarray, e: Effects) -> np.ndarray:
        if e.shift_on and e.shift_semitones:
            x = self.shift(x, e.shift_semitones)
        if e.eq_on:
            bands = tuple(("peak", b.freq, b.gain, b.q) for b in e.eq if b.on and b.gain)
            if bands:
                x = self.eq(x, bands)
        if e.tone_on:
            x = self.tone(x, (("low", 200.0, e.bass_db, 0.707), ("high", 5000.0, e.treble_db, 0.707)))
        if e.comp_on:
            x = self.comp(x, e.comp_threshold, e.comp_ratio, e.comp_attack, e.comp_release, e.comp_makeup)
        if e.norm_on:
            x = self.lev(x, e.norm_target)
        return self.gout(x, db(e.output_gain))

    def limit(self, x: np.ndarray, e: Effects) -> np.ndarray:
        # même limiteur coupé, la sortie reste bornée : pas de saturation numérique
        return self.lim(x, e.limiter_ceiling) if e.limiter_on else np.clip(x, -1, 1)

    @staticmethod
    def delay(e: Effects) -> int:
        """Retard ajouté par les effets actifs, en échantillons."""
        return ((FRAME if e.denoise_on or e.dereverb_on else 0) + (SUB if e.limiter_on else 0)
                + (PitchShifter.W // 2 if e.shift_on and e.shift_semitones else 0))
