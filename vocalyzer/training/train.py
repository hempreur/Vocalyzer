"""Entraînement local d'une voix RVC v2 48 kHz (processus séparé, reprise automatique).

Usage : python -m vocalyzer.training.train --out DOSSIER --epochs 200 fichier1.wav ...
Écrit une ligne JSON par événement sur la sortie standard.
Arrêt propre : créer DOSSIER/stop.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch.nn import functional as F

from .. import logs, models
from ..ai.features import ContentVec, Rmvpe, coarse, pick_device
from ..ai.resample import Resampler, mel_filters
from ..ai.rvc import commons
from ..ai.rvc.losses import discriminator_loss, feature_loss, generator_loss, kl_loss
from ..ai.rvc.models import MultiPeriodDiscriminatorV2, SynthesizerTrnMs768NSFsid
from ..audio import files, quality
from .rvc_config import C_KL, C_MEL, HOP, N_FFT, N_MELS, SEGMENT, SR, model_config


def emit(**kw) -> None:
    print(json.dumps(kw, ensure_ascii=False), flush=True)


class Spectral:
    def __init__(self, device):
        self.win = torch.hann_window(N_FFT, device=device)
        self.mel_basis = mel_filters(SR, N_FFT, N_MELS, 0, None, False).to(device)

    def spec(self, y: torch.Tensor) -> torch.Tensor:
        p = (N_FFT - HOP) // 2
        y = F.pad(y[:, None].float(), (p, p), mode="reflect")[:, 0]
        s = torch.stft(y, N_FFT, HOP, N_FFT, self.win, center=False, return_complex=True)
        return torch.sqrt(s.real.pow(2) + s.imag.pow(2) + 2e-7)

    def mel(self, spec: torch.Tensor) -> torch.Tensor:
        return torch.log(torch.clamp(self.mel_basis @ spec, min=2e-6))


def prepare(paths: list[Path], content, pitch, device, denoise: bool = False) -> list[dict]:
    """Nettoie, découpe et extrait contenu + hauteur de chaque extrait."""
    down, items, waves = Resampler(SR, 16000, device), [], []
    for i, p in enumerate(paths):
        emit(etape="nettoyage", fait=i, total=len(paths), fichier=Path(p).name)
        waves += quality.slices(quality.clean(files.load(p), denoise))
    if not waves:
        raise RuntimeError("Aucune parole exploitable dans ces échantillons.")
    waves += [np.zeros(3 * SR, np.float32)] * max(1, len(waves) // 50)      # apprend aussi le silence
    for i, w in enumerate(waves):
        if i % 10 == 0:
            emit(etape="analyse", fait=i, total=len(waves))
        pk = np.abs(w).max()
        if pk > 0:
            w = w / pk * 0.675 + 0.25 * w
        w = torch.from_numpy(w[: len(w) // HOP * HOP].astype(np.float32))
        w16 = down(w.to(device))
        ph = content(w16).float().cpu()
        f0 = pitch(w16).float().cpu()
        n = min(len(ph) * 2, len(f0), len(w) // HOP)
        if n > SEGMENT // HOP + 1:
            items.append({"wave": w[: n * HOP], "phone": ph.half(), "f0": f0[:n], "n": n})
    return items


def batch(items: list[dict], device) -> tuple:
    n = max(it["n"] for it in items)
    phone = torch.zeros(len(items), n, 768)
    f0, wave = torch.zeros(len(items), n), torch.zeros(len(items), n * HOP)
    for i, it in enumerate(items):
        phone[i, : it["n"]] = it["phone"].float().repeat_interleave(2, 0)[: it["n"]]
        f0[i, : it["n"]] = it["f0"]
        wave[i, : it["n"] * HOP] = it["wave"]
    lens = torch.tensor([it["n"] for it in items])
    return tuple(t.to(device, non_blocking=True) for t in (phone, lens, coarse(f0), f0, wave))


def export(net, out: Path, epoch: int) -> None:
    w = {k: v.detach().half().cpu() for k, v in net.state_dict().items() if "enc_q" not in k}
    atomic(out, {"weight": w, "config": model_config(), "info": f"{epoch}epoch",
                 "sr": "48k", "f0": 1, "version": "v2"})


def atomic(path: Path, obj) -> None:
    tmp = path.with_suffix(".tmp")
    torch.save(obj, tmp)
    tmp.replace(path)


def build_index(items: list[dict], out: Path, limit: int = 60_000) -> None:
    from safetensors.torch import save_file
    v = torch.cat([it["phone"] for it in items if it["wave"].abs().max() > 0])
    if len(v) > limit:
        v = v[torch.randperm(len(v))[:limit]]
    save_file({"vectors": v.half().contiguous()}, str(out))


def train(items, out: Path, epochs: int, batch_size: int, device, half: bool,
          pre_g: Path | None, pre_d: Path | None, save_every: int = 10) -> Path:
    torch.manual_seed(1234)
    random.seed(1234)
    g = SynthesizerTrnMs768NSFsid(N_FFT // 2 + 1, SEGMENT // HOP, *model_config()[2:], is_half=half).to(device)
    d = MultiPeriodDiscriminatorV2(False).to(device)
    og, od = (torch.optim.AdamW(m.parameters(), 1e-4, betas=(0.8, 0.99), eps=1e-9) for m in (g, d))
    ck, first = out / "reprise.ckpt", 1
    if ck.exists():
        st = torch.load(ck, map_location=device, weights_only=True)
        for m, k in ((g, "g"), (d, "d"), (og, "og"), (od, "od")):
            m.load_state_dict(st[k])
        first = st["epoch"] + 1
        emit(etape="reprise", epoch=st["epoch"])
    else:
        for m, p in ((g, pre_g), (d, pre_d)):
            if p:
                m.load_state_dict(torch.load(p, map_location="cpu", weights_only=True)["model"])
    amp = torch.amp.GradScaler("cuda", enabled=half)
    sp, stop = Spectral(device), out / "stop"
    stop.unlink(missing_ok=True)
    t0, bad = time.time(), 0
    epoch = first - 1
    for epoch in range(first, epochs + 1):
        for o in (og, od):
            for gr in o.param_groups:
                gr["lr"] = 1e-4 * 0.999875 ** (epoch - 1)
        order = random.sample(items, len(items))
        sums, steps = np.zeros(4), 0
        i = 0
        while i < len(order):
            try:
                sums += _step(order[i: i + batch_size], g, d, og, od, amp, sp, device, half)
                steps += 1
                i += batch_size
            except torch.cuda.OutOfMemoryError:
                if batch_size == 1:
                    raise RuntimeError("Mémoire vidéo insuffisante : fermez les jeux et logiciels 3D.") from None
                batch_size = max(1, batch_size // 2)
                og.zero_grad()
                od.zero_grad()
                torch.cuda.empty_cache()
                emit(etape="memoire", lot=batch_size)
        m = sums / max(steps, 1)
        bad = bad + 1 if not np.isfinite(m).all() else 0
        if bad >= 3:
            raise RuntimeError("L'entraînement diverge (pertes non finies). Vérifiez les échantillons.")
        eta = (time.time() - t0) / (epoch - first + 1) * (epochs - epoch)
        emit(etape="entrainement", epoch=epoch, total=epochs, mel=round(m[0], 2), kl=round(m[1], 3),
             gen=round(m[2], 3), disc=round(m[3], 3), reste_s=round(eta))
        halt = stop.exists()
        if epoch % save_every == 0 or epoch == epochs or halt:
            atomic(ck, {"g": g.state_dict(), "d": d.state_dict(), "og": og.state_dict(),
                        "od": od.state_dict(), "epoch": epoch})
            export(g, out / "voix.pth", epoch)
            emit(etape="sauvegarde", epoch=epoch)
        if halt:
            stop.unlink(missing_ok=True)
            break
    if not (out / "voix.pth").exists():
        export(g, out / "voix.pth", epoch)
    return out / "voix.pth"


def _step(items, g, d, og, od, amp, sp, device, half) -> np.ndarray:
    phone, lens, pc, pf, wave = batch(items, device)
    spec = sp.spec(wave)
    seg = SEGMENT // HOP
    with torch.autocast(device.type, torch.float16, enabled=half):
        y_hat, ids, _, z_mask, (_, z_p, m_p, logs_p, _, logs_q) = g(
            phone, lens, pc, pf, spec, lens, torch.zeros(len(items), dtype=torch.long, device=device))
        y = commons.slice_segments(wave[:, None], ids * HOP, SEGMENT)
        dr, dg, _, _ = d(y, y_hat.detach())
    loss_d, _, _ = discriminator_loss(dr, dg)
    od.zero_grad()
    amp.scale(loss_d).backward()
    amp.step(od)
    with torch.autocast(device.type, torch.float16, enabled=half):
        _, dg, fr, fg = d(y, y_hat)
    mel = commons.slice_segments(sp.mel(spec), ids, seg)
    l_mel = F.l1_loss(mel, sp.mel(sp.spec(y_hat[:, 0]))) * C_MEL
    l_kl = kl_loss(z_p, logs_q, m_p, logs_p, z_mask) * C_KL
    l_gen, _ = generator_loss(dg)
    og.zero_grad()
    amp.scale(l_gen + feature_loss(fr, fg) + l_mel + l_kl).backward()
    amp.step(og)
    amp.update()
    return np.array([float(l_mel), float(l_kl), float(l_gen), float(loss_d)])


def auto_batch() -> int:
    if not torch.cuda.is_available():
        return 2
    free = torch.cuda.mem_get_info()[0] / 2**30
    return int(np.clip(free // 1.6, 1, 8))


def main(argv=None) -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--epochs", type=int, default=200)
    a.add_argument("--batch", type=int, default=0)
    a.add_argument("--denoise", action="store_true")
    a.add_argument("--restart", action="store_true", help="ignore le point de reprise")
    a.add_argument("files", nargs="+", type=Path)
    o = a.parse_args(argv)
    log = logs.setup("entrainement")
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        if miss := models.missing():
            raise RuntimeError("Modèles manquants : " + ", ".join(m.dest for m in miss))
        o.out.mkdir(parents=True, exist_ok=True)
        if o.restart:
            (o.out / "reprise.ckpt").unlink(missing_ok=True)
        device, half = pick_device()
        if device.type == "cpu":
            emit(etape="avertissement", texte="Aucun GPU CUDA : l'entraînement prendra des jours.")
        content = ContentVec(models.path("contentvec"), device, half)
        pitch = Rmvpe(models.path("rmvpe.pt"), device, half)
        items = prepare(o.files, content, pitch, device, o.denoise)
        del content, pitch
        if device.type == "cuda":
            torch.cuda.empty_cache()
        build_index(items, o.out / "index.safetensors")
        bs = o.batch or auto_batch()
        emit(etape="pret", extraits=len(items), lot=bs)
        train(items, o.out, o.epochs, bs, device, half, models.path("f0G48k.pth"), models.path("f0D48k.pth"))
        emit(etape="fini")
        return 0
    except Exception as e:
        log.exception("Entraînement")
        emit(etape="erreur", texte=str(e) or type(e).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
