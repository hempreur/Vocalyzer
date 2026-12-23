"""Conversion vocale en flux continu, par blocs, sur fenêtre glissante.

À chaque bloc : fenêtre 48 kHz -> 16 kHz -> ContentVec + RMVPE -> synthèse RVC
-> 48 kHz -> alignement de phase (SOLA) et fondu avec le bloc précédent.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import numpy as np
import torch
from torch.nn import functional as F

from ..config import FRAME, SR, Engine, Voice
from .features import ContentVec, Rmvpe, TimbreIndex, coarse
from .resample import Resampler
from .voice import VoiceModel

SEARCH = 1   # trames (10 ms) explorées par SOLA


@dataclass
class Timing:
    total: float = 0.0
    parts: dict[str, float] = field(default_factory=dict)


class Converter:
    def __init__(self, voice: VoiceModel, content: ContentVec, pitch: Rmvpe | None,
                 index: TimbreIndex | None, engine: Engine, params: Voice,
                 device: torch.device, seed: int | None = None):
        if voice.has_f0 and pitch is None:
            raise ValueError("Ce modèle nécessite RMVPE.")
        self.voice, self.content, self.pitch, self.index = voice, content, pitch, index
        self.cfg, self.params, self.device = engine, params, device
        self.block, self.fade = engine.block, engine.crossfade
        self.ret = self.block + self.fade + SEARCH
        # nombre total de trames pair : ContentVec avance de 20 ms
        self.head = max(engine.context, 30)
        self.head += (self.head + self.ret) % 2
        self.frames = self.head + self.ret
        self.down = Resampler(SR, 16000, device)
        self.up = Resampler(voice.sr, SR, device)
        self._formant: dict[int, Resampler] = {}
        t = torch.linspace(0, 1, self.fade * FRAME, device=device)
        self.fade_in = torch.sin(0.5 * math.pi * t) ** 2
        self.reset()

    @property
    def delay(self) -> int:
        """Retard algorithmique maximal (échantillons), hors durée du bloc et calcul."""
        return (self.fade + SEARCH) * FRAME

    @torch.inference_mode()
    def reset(self) -> None:
        self.win = torch.zeros(self.frames * FRAME, device=self.device)
        self.f0 = torch.zeros(self.frames, device=self.device)
        self.tail = torch.zeros(self.fade * FRAME, device=self.device)
        self.timing = Timing()

    @torch.inference_mode()
    def push(self, x: np.ndarray) -> None:
        """Fait avancer le contexte sans lancer l'IA (silence, conversion coupée)."""
        b = torch.from_numpy(np.ascontiguousarray(x, np.float32)).to(self.device, non_blocking=True)
        self.win = torch.cat((self.win[len(b):], b))
        self.f0 = torch.cat((self.f0[self.block:], self.f0.new_zeros(self.block)))

    @torch.inference_mode()
    def silence(self, x: np.ndarray) -> np.ndarray:
        """Bloc silencieux : termine proprement le fondu du bloc précédent."""
        self.push(x)
        out = np.zeros(len(x), np.float32)
        n = min(len(self.tail), len(out))
        out[:n] = (self.tail[:n] * (1 - self.fade_in[:n])).cpu().numpy()
        self.tail.zero_()
        return out

    def _mark(self, name: str, t0: float, detail: bool) -> float:
        if detail and self.device.type == "cuda":
            torch.cuda.synchronize()
        t = time.perf_counter()
        self.timing.parts[name] = (t - t0) * 1000
        return t

    @torch.inference_mode()
    def process(self, x: np.ndarray, detail: bool = False) -> np.ndarray:
        """x : block*480 échantillons mono 48 kHz -> même longueur."""
        assert len(x) == self.block * FRAME
        start = t = time.perf_counter()
        self.push(x)
        wav = self.down(self.win)
        feats = self.content(wav, self.voice.version)
        feats = torch.cat((feats, feats[-1:].expand(self.frames // 2 - len(feats), -1)))
        t = self._mark("contenu", t, detail)

        if self.index is not None and self.cfg.index_rate > 0:
            h = self.head // 2
            feats = torch.cat((feats[:h], self.index.blend(feats[h:], self.cfg.index_rate)))
            t = self._mark("index", t, detail)

        factor = 2 ** (self.params.formant / 12)
        ret2 = math.ceil(self.ret * factor)
        args = [feats.to(self.voice.dtype).repeat_interleave(2, 0)[None],
                torch.tensor([self.frames], device=self.device)]
        if self.voice.has_f0:
            # RMVPE travaille par multiples de 32 trames ; seule la fin est utile
            need = min(32 * math.ceil((self.block + 6) / 32), 32 * (self.frames // 32))
            f0 = self.pitch(wav[-(need * 160 - 160):])[:-1]
            self.f0[-(len(f0) - 3):] = f0[3:]      # 3 trames de bord peu fiables
            f = self.f0 * 2 ** ((self.params.pitch - self.params.formant) / 12)
            args += [coarse(f)[None], (f * ret2 / self.ret)[None].to(self.voice.dtype)]
            t = self._mark("hauteur", t, detail)
        args.append(torch.zeros(1, dtype=torch.long, device=self.device))
        y = self.voice.net.infer(*args, self.head, self.ret, ret2)[0][0, 0].float()

        up = int(factor * self.voice.sr // 100)
        if up != self.voice.sr // 100:
            rs = self._formant.get(up)
            if rs is None:
                if len(self._formant) > 16:
                    self._formant.clear()
                rs = self._formant[up] = Resampler(up, self.voice.sr // 100, self.device)
            y = rs(y[: self.ret * up])
        y = self.up(y)
        y = F.pad(y, (0, max(0, self.ret * FRAME - len(y))))
        y = self._match_envelope(y)
        t = self._mark("synthèse", t, detail)
        out = self._sola(y).clamp(-1, 1).cpu().numpy()
        self._mark("raccord", t, detail)
        self.timing.total = (time.perf_counter() - start) * 1000
        if not np.isfinite(out).all():
            raise FloatingPointError("Sortie IA non finie")
        return out

    def _match_envelope(self, y: torch.Tensor) -> torch.Tensor:
        """Reporte les variations de volume du micro sur la voix produite."""
        a = self.params.envelope
        if a <= 0:
            return y
        n = self.ret * FRAME

        def rms(s):
            p = F.avg_pool1d(s[None, None].pow(2), 4 * FRAME, FRAME, 2 * FRAME)[0, 0].sqrt()
            return F.interpolate(p[None, None], size=n, mode="linear", align_corners=True)[0, 0]
        src, dst = rms(self.win[-n:]), rms(y[:n]).clamp_min(1e-3)
        return y[:n] * (src / dst).clamp(0, 8) ** a

    def _sola(self, y: torch.Tensor) -> torch.Tensor:
        nf, ns, nb = self.fade * FRAME, SEARCH * FRAME, self.block * FRAME
        seg = y[None, None, : nf + ns]
        num = F.conv1d(seg, self.tail[None, None])[0, 0]
        den = torch.sqrt(F.conv1d(seg.pow(2), torch.ones_like(self.tail)[None, None])[0, 0].clamp_min(0) + 1e-8)
        off = int(torch.argmax(num / den))
        y = y[off:].clone()
        y[:nf] = y[:nf] * self.fade_in + self.tail * (1 - self.fade_in)
        self.tail = y[nb: nb + nf].clone()
        return y[:nb]

    def warmup(self, blocks: int = 6) -> None:
        """Prépare noyaux CUDA et allocations avant le premier son."""
        rng = np.random.default_rng(0)
        for _ in range(blocks):
            self.process((rng.standard_normal(self.block * FRAME) * 0.05).astype(np.float32))
        self.reset()


def convert_array(conv: Converter, x: np.ndarray) -> np.ndarray:
    """Conversion hors ligne d'un signal 48 kHz avec le moteur temps réel (préécoute, tests)."""
    n = conv.block * FRAME
    lat = conv.delay
    x = np.concatenate((x, np.zeros(lat + (-(len(x) + lat)) % n, np.float32)))
    y = np.concatenate([conv.process(x[i: i + n]) for i in range(0, len(x), n)])
    return y[lat:]
