"""Gestionnaire de modèles : chargement unique des réseaux communs, cache des voix."""
from __future__ import annotations

import collections
import time
from pathlib import Path

import numpy as np

from .. import models
from ..config import FRAME, MODES, Engine, Voice


class ModelManager:
    def __init__(self, max_voices: int = 3):
        import torch
        from ..ai.features import pick_device
        self.torch = torch
        if torch.cuda.is_available():
            torch.backends.cudnn.benchmark = True      # tailles d'entrée fixes
        self.device, self.half = pick_device()
        self.content = self.pitch = None
        self.voices: collections.OrderedDict = collections.OrderedDict()
        self.max_voices = max_voices

    @property
    def label(self) -> str:
        if self.device.type == "cuda":
            return f"{self.torch.cuda.get_device_name(0)} ({'FP16' if self.half else 'FP32'})"
        return "Processeur (aucun GPU CUDA détecté) : temps réel improbable"

    def _shared(self):
        if self.content is None:
            from ..ai.features import ContentVec, Rmvpe
            if miss := models.missing(training=False):
                raise RuntimeError("Modèles IA manquants : " + ", ".join(m.dest for m in miss)
                                   + ". Téléchargez-les depuis Paramètres.")
            self.content = ContentVec(models.path("contentvec"), self.device, self.half)
            self.pitch = Rmvpe(models.path("rmvpe.pt"), self.device, self.half)
        return self.content, self.pitch

    def _voice(self, model: str, idx: str):
        key = (model, idx, Path(model).stat().st_mtime)
        if key not in self.voices:
            from ..ai.features import TimbreIndex
            from ..ai.voice import VoiceModel
            v = VoiceModel(Path(model), self.device, self.half)
            i = TimbreIndex.load(Path(idx), self.device, self.half) if idx and Path(idx).exists() else None
            self.voices[key] = (v, i)
            while len(self.voices) > self.max_voices:
                self.voices.popitem(last=False)
                if self.device.type == "cuda":
                    self.torch.cuda.empty_cache()
        self.voices.move_to_end(key)
        return self.voices[key]

    def converter(self, model: str, idx: str, eng: Engine, voice: Voice, warm: bool = True):
        from ..ai.converter import Converter
        content, pitch = self._shared()
        v, i = self._voice(model, idx)
        c = Converter(v, content, pitch, i, eng, voice, self.device)
        if warm:
            c.warmup()
        return c

    def benchmark(self, model: str, idx: str, progress=lambda t: None, blocks: int = 40) -> dict:
        """Chronomètre le vrai moteur sur ce matériel et propose un réglage."""
        rows, best = [], None
        rng = np.random.default_rng(0)
        for name, ctx, fade in (("court", 100, 2), ("moyen", 200, 4), ("long", 300, 4)):
            for block in (4, 6, 8, 12, 16, 25):
                progress(f"Contexte {name}, bloc {block * 10} ms")
                eng = Engine(block, ctx, fade, 0.3 if idx else 0.0, MODES["BALANCED"].safety_ms)
                c = self.converter(model, idx, eng, Voice())
                x = (rng.standard_normal(block * FRAME) * 0.05).astype(np.float32)
                ts = []
                for _ in range(blocks):
                    t = time.perf_counter()
                    c.process(x)
                    ts.append((time.perf_counter() - t) * 1000)
                    # cadence réelle : le GPU redescend en fréquence entre deux blocs
                    time.sleep(max(0, block / 100 - ts[-1] / 1000))
                p50, p95, mx = np.percentile(ts, 50), np.percentile(ts, 95), max(ts)
                ok = bool(p95 < 0.6 * block * 10 and mx < block * 10)
                row = {"contexte": ctx, "bloc": block, "fondu": fade, "p50": round(p50, 1), "p95": round(p95, 1),
                       "max": round(mx, 1), "stable": ok,
                       "latence_estimee": round(block * 10 + c.delay / 48 + p95 + eng.safety_ms)}
                rows.append(row)
        # contexte moyen d'abord : bien plus fidèle que le court pour quelques ms de calcul
        for ctx in (200, 100, 300):
            best = next((r for r in rows if r["contexte"] == ctx and r["stable"]), None)
            if best:
                break
        return {"materiel": self.label, "lignes": rows, "conseil": best}
