"""Chargement d'une voix RVC (.pth) : v1/v2, avec ou sans guidage de hauteur."""
from __future__ import annotations

from pathlib import Path

import torch

from .rvc import models as M


class VoiceModel:
    def __init__(self, path: Path, device: torch.device, half: bool):
        # weights_only : un .pth téléchargé ne peut pas exécuter de code
        try:
            ck = torch.load(path, map_location="cpu", weights_only=True)
        except Exception as e:
            raise ValueError(f"Modèle illisible ou non sûr : {Path(path).name}") from e
        if not isinstance(ck, dict) or not {"weight", "config"} <= set(ck):
            raise ValueError("Ce fichier .pth n'est pas une voix RVC exportée "
                             "(un point de reprise G_*.pth ne convient pas).")
        cfg = list(ck["config"])
        cfg[-3] = ck["weight"]["emb_g.weight"].shape[0]
        self.version = ck.get("version", "v1")
        self.has_f0 = bool(ck.get("f0", 1))
        self.sr = {"32k": 32000, "40k": 40000, "48k": 48000}.get(cfg[-1], cfg[-1])
        cls = {("v1", True): M.SynthesizerTrnMs256NSFsid, ("v1", False): M.SynthesizerTrnMs256NSFsid_nono,
               ("v2", True): M.SynthesizerTrnMs768NSFsid, ("v2", False): M.SynthesizerTrnMs768NSFsid_nono}[
                   (self.version, self.has_f0)]
        net = cls(*cfg, is_half=half)
        del net.enc_q
        lost = net.load_state_dict(ck["weight"], strict=False)
        if lost.missing_keys:
            raise ValueError(f"Modèle incomplet ({len(lost.missing_keys)} poids manquants).")
        net.eval().remove_weight_norm()
        self.net = net.to(device, torch.float16 if half else torch.float32)
        self.dtype = torch.float16 if half else torch.float32
