"""Tampon circulaire mono (un producteur, un consommateur) et lecteur à vitesse asservie."""
from __future__ import annotations

import threading

import numpy as np


class Ring:
    """Compteurs absolus croissants : sans verrou entre un producteur et un consommateur."""

    def __init__(self, capacity: int):
        self.n = capacity
        self.buf = np.zeros(capacity, np.float32)
        self.w = 0
        self.r = 0
        self.lost = 0            # échantillons refusés (tampon plein)
        self.ready = threading.Event()

    def __len__(self) -> int:
        return self.w - self.r

    def write(self, x: np.ndarray) -> int:
        k = min(len(x), self.n - (self.w - self.r))
        if k < len(x):
            self.lost += len(x) - k
        i = self.w % self.n
        a = min(k, self.n - i)
        self.buf[i: i + a] = x[:a]
        self.buf[: k - a] = x[a:k]
        self.w += k
        self.ready.set()
        return k

    def peek(self, start: int, count: int) -> np.ndarray:
        i = start % self.n
        a = min(count, self.n - i)
        return np.concatenate((self.buf[i: i + a], self.buf[: count - a]))

    def read(self, count: int) -> np.ndarray:
        out = self.peek(self.r, count)
        self.r += count
        return out


class DriftReader:
    """Lit un Ring en compensant la dérive d'horloge entre deux périphériques.

    La réserve minimale observée sur chaque seconde est ramenée vers `margin` en
    changeant très légèrement la vitesse de lecture (moins de 0,1 % en régime normal). Un
    excès important est éliminé d'un coup, avec fondu : le retard ne s'accumule pas.
    """
    GUARD = 4   # échantillons utilisés par l'interpolation cubique

    def __init__(self, ring: Ring, margin: int, sr: int = 48000, max_extra_ms: float = 60):
        self.ring, self.margin, self.base_margin = ring, margin, margin
        self.sr, self.max_extra = sr, int(max_extra_ms * sr / 1000)
        self.frac, self.ratio = 0.0, 1.0
        self.playing, self.wait = False, None
        self.underruns = self.skips = 0
        self._min, self._count, self._calm = 1 << 60, 0, 0
        self.last = 0.0
        self._err = self._drift = 0.0

    def read(self, n: int) -> np.ndarray:
        ring = self.ring
        if self.base_margin < n + 96:
            # l'arrivée d'un bloc peut glisser d'un tampon entier : la réserve doit le couvrir
            self.base_margin = n + 96
            self.margin = max(self.margin, self.base_margin)
        if not self.playing:
            if len(ring) < n + self.GUARD:
                self.wait = None
                return np.zeros(n, np.float32)
            # Les blocs arrivent d'un coup : attendre `margin` APRÈS l'arrivée laisse
            # exactement cette réserve quand le bloc suivant arrivera.
            if self.wait is None:
                self.wait = self.margin + n
            if self.wait > 0:
                self.wait -= n
                return np.zeros(n, np.float32)
            self.playing, self.wait = True, None
            fade_in = True
            self._min, self._count, self.ratio = 1 << 60, 0, 1.0
        else:
            fade_in = False
        need = int(self.frac + self.ratio * n) + self.GUARD
        if len(ring) < need:
            # coupure : court fondu vers le silence puis reconstitution de la réserve
            self.playing = False
            self.underruns += 1
            self._calm = 0
            self.margin = min(self.margin + self.sr // 100, self.base_margin + self.sr // 12)
            out = np.zeros(n, np.float32)
            k = min(n, 96)
            out[:k] = self.last * np.linspace(1, 0, k, dtype=np.float32)
            self.last = 0.0
            return out
        out, used = self._interp(ring.r, n)
        left = len(ring) - need
        if left > self.margin + self.max_extra + n:
            jump = left - self.margin
            alt, _ = self._interp(ring.r + jump, n)
            f = np.linspace(0, 1, n, dtype=np.float32)
            out = out * (1 - f) + alt * f
            used += jump
            self.skips += 1
            self._min, self._count = 1 << 60, 0
        ring.r += used
        self._adapt(len(ring), n)
        if fade_in:
            k = min(n, 240)
            out[:k] *= np.linspace(0, 1, k, dtype=np.float32)
        self.last = float(out[-1])
        return out

    def _interp(self, start: int, n: int) -> tuple[np.ndarray, int]:
        if self.ratio == 1.0 and self.frac == 0.0:
            return self.ring.peek(start + 1, n), n
        pos = self.frac + self.ratio * np.arange(n + 1)
        i = pos[:-1].astype(np.int64)
        t = (pos[:-1] - i).astype(np.float32)
        x = self.ring.peek(start, int(i[-1]) + 4)
        a, b, c, d = x[i], x[i + 1], x[i + 2], x[i + 3]
        y = b + 0.5 * t * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a)))
        used = int(pos[-1])
        self.frac = float(pos[-1] - used)
        return y, used

    def _adapt(self, fill: int, n: int) -> None:
        self._min = min(self._min, fill)
        self._count += n
        if self._count >= self.sr:
            err = (self._min - self.margin) / self.sr       # secondes d'écart
            # Une vraie dérive entre deux horloges est lente (< 0,05 %) ; le reste n'est que
            # l'irrégularité du calcul, qu'il ne faut pas suivre : cela ferait varier la voix.
            self._err += (err - self._err) * 0.15
            self._drift = float(np.clip(self._drift + self._err * 0.002, -0.0005, 0.0005))
            fix = self._err * 0.02
            if abs(self._err) > 0.05:                        # gros écart : rattrapage plus franc
                fix = self._err * 0.05
            self.ratio = 1.0 + float(np.clip(self._drift + fix, -0.004, 0.004))
            self._min, self._count = 1 << 60, 0
            self._calm += 1
            if self._calm >= 300 and self.margin > self.base_margin:   # 5 min sans coupure
                self.margin = max(self.base_margin, self.margin - self.sr // 1000)
                self._calm = 240
