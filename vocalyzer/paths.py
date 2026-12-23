"""Emplacements des données. Rien n'est écrit dans le dossier du programme,
sauf en mode portable (fichier « portable.txt » à la racine)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    if env := os.environ.get("VOCALYZER_HOME"):
        base = Path(env)
    elif (ROOT / "portable.txt").exists():
        base = ROOT / "donnees"
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "NeuralVoiceStudio"
    else:
        base = Path.home() / ".local" / "share" / "neural-voice-studio"
    base.mkdir(parents=True, exist_ok=True)
    return base


def sub(name: str) -> Path:
    p = data_dir() / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def models_dir() -> Path: return sub("modeles")
def profiles_dir() -> Path: return sub("profils")
def recordings_dir() -> Path: return sub("enregistrements")
def sounds_dir() -> Path: return sub("sons")
def logs_dir() -> Path: return sub("journaux")
def db_path() -> Path: return data_dir() / "studio.db"
