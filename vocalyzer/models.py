"""Modèles pré-entraînés : téléchargement officiel, reprise et contrôle SHA-256."""
from __future__ import annotations

import hashlib
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import paths

BASE = "https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/"


@dataclass(frozen=True)
class ModelFile:
    dest: str
    remote: str
    size: int
    sha256: str = ""   # vide : petit fichier JSON, contrôlé par la taille
    training: bool = False


FILES = (
    ModelFile("contentvec/config.json", "hubert_base/config.json", 1492),
    ModelFile("contentvec/preprocessor_config.json", "hubert_base/preprocessor_config.json", 225),
    ModelFile("contentvec/pytorch_model.bin", "hubert_base/pytorch_model.bin", 189_206_711,
              "cc8c20f4b90a520757260197a3ff2505705a7adbd20ad9eeaa4e1a9b38442ef5"),
    ModelFile("rmvpe.pt", "rmvpe.pt", 181_184_272,
              "6d62215f4306e3ca278246188607209f09af3dc77ed4232efdd069798c4ec193"),
    ModelFile("f0G48k.pth", "pretrained_v2/f0G48k.pth", 75_465_569,
              "b5d51f589cc3632d4eae36a315b4179397695042edc01d15312e1bddc2b764a4", True),
    ModelFile("f0D48k.pth", "pretrained_v2/f0D48k.pth", 142_875_703,
              "2269b73c7a4cf34da09aea99274dabf99b2ddb8a42cbfb065fb3c0aa9a2fc748", True),
)


def path(dest: str) -> Path:
    return paths.models_dir() / dest


def missing(training: bool = True) -> list[ModelFile]:
    return [f for f in FILES if (training or not f.training)
            and (not path(f.dest).exists() or path(f.dest).stat().st_size != f.size)]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def verify() -> dict[str, bool]:
    """Contrôle complet (relit et hache chaque fichier)."""
    out = {}
    for f in FILES:
        p = path(f.dest)
        out[f.dest] = p.exists() and p.stat().st_size == f.size and (not f.sha256 or sha256(p) == f.sha256)
    return out


def download(progress: Callable[[str, int, int], None] | None = None, training: bool = True) -> None:
    for f in missing(training):
        dst = path(f.dest)
        dst.parent.mkdir(parents=True, exist_ok=True)
        part = dst.with_name(dst.name + ".part")
        for attempt in range(4):
            try:
                _fetch(f, part, progress)
                break
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == 3:
                    raise RuntimeError(f"Téléchargement impossible : {f.dest} ({e})") from e
        if part.stat().st_size != f.size or (f.sha256 and sha256(part) != f.sha256):
            part.unlink()
            raise RuntimeError(f"{f.dest} : fichier altéré ou modifié à la source, téléchargement refusé.")
        part.replace(dst)


def _fetch(f: ModelFile, part: Path, progress) -> None:
    done = part.stat().st_size if part.exists() else 0
    if done >= f.size:
        if done == f.size:
            return
        part.unlink()
        done = 0
    req = urllib.request.Request(BASE + f.remote, headers={"User-Agent": "NeuralVoiceStudio"})
    if done:
        req.add_header("Range", f"bytes={done}-")
    with urllib.request.urlopen(req, timeout=30) as r:
        if done and r.status != 206:
            done = 0
        with open(part, "ab" if done else "wb") as fh:
            while chunk := r.read(1 << 18):
                fh.write(chunk)
                done += len(chunk)
                if progress:
                    progress(f.dest, done, f.size)
    if done < f.size:
        raise ConnectionError("connexion interrompue")
