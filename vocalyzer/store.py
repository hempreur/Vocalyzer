"""Base SQLite : paramètres, profils vocaux, échantillons, soundboard."""
from __future__ import annotations

import json
import shutil
import sqlite3
import time
import zipfile
from pathlib import Path

from . import config, paths

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS profiles(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created REAL NOT NULL,
  model TEXT NOT NULL DEFAULT '', idx TEXT NOT NULL DEFAULT '',
  pitch REAL NOT NULL DEFAULT 0, formant REAL NOT NULL DEFAULT 0,
  consent TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS samples(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  path TEXT NOT NULL, report TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sounds(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, path TEXT NOT NULL,
  gain REAL NOT NULL DEFAULT 0, hotkey TEXT NOT NULL DEFAULT '');
"""
PROFILE_COLS = {"name", "model", "idx", "pitch", "formant", "consent", "notes"}
SOUND_COLS = {"name", "gain", "hotkey"}


class Store:
    def __init__(self, path: Path | None = None):
        self.db = sqlite3.connect(path or paths.db_path())
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    # -- paramètres ---------------------------------------------------------
    def load(self) -> config.Settings:
        row = self.db.execute("SELECT v FROM kv WHERE k='settings'").fetchone()
        try:
            return config.from_dict(config.Settings, json.loads(row["v"])) if row else config.Settings()
        except (ValueError, TypeError):
            return config.Settings()

    def save(self, s: config.Settings) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO kv VALUES('settings',?)",
                            (json.dumps(config.to_dict(s)),))

    # -- profils ------------------------------------------------------------
    def profiles(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM profiles ORDER BY name COLLATE NOCASE")]

    def profile(self, pid: int) -> dict | None:
        r = self.db.execute("SELECT * FROM profiles WHERE id=?", (pid,)).fetchone()
        return dict(r) if r else None

    def add_profile(self, name: str, consent: str) -> int:
        if not consent.strip():
            raise ValueError("Le droit d'utilisation de la voix doit être confirmé.")
        with self.db:
            return self.db.execute("INSERT INTO profiles(name,created,consent) VALUES(?,?,?)",
                                   (name.strip() or "Sans nom", time.time(), consent)).lastrowid

    def update_profile(self, pid: int, **kw) -> None:
        self._update("profiles", PROFILE_COLS, pid, kw)

    def _update(self, table: str, allowed: set, rid: int, kw: dict) -> None:
        if bad := set(kw) - allowed:
            raise KeyError(bad)
        with self.db:
            self.db.execute(f"UPDATE {table} SET {','.join(k + '=?' for k in kw)} WHERE id=?",
                            (*kw.values(), rid))

    def folder(self, pid: int) -> Path:
        p = paths.profiles_dir() / str(pid)
        p.mkdir(parents=True, exist_ok=True)
        return p

    def delete_profile(self, pid: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM profiles WHERE id=?", (pid,))
        shutil.rmtree(paths.profiles_dir() / str(pid), ignore_errors=True)

    def attach_model(self, pid: int, model: Path, idx: Path | None = None) -> None:
        folder = self.folder(pid)
        dst = folder / "voix.pth"
        if Path(model).resolve() != dst.resolve():
            shutil.copy2(model, dst)
        kw = {"model": str(dst)}
        if idx:
            di = folder / "index.safetensors"
            if Path(idx).resolve() != di.resolve():
                shutil.copy2(idx, di)
            kw["idx"] = str(di)
        self.update_profile(pid, **kw)

    def export_profile(self, pid: int, dest: Path) -> None:
        p = self.profile(pid)
        if not p or not p["model"]:
            raise ValueError("Ce profil n'a pas encore de modèle entraîné.")
        meta = {k: p[k] for k in ("name", "pitch", "formant", "consent", "notes")}
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_STORED) as z:
            z.writestr("profil.json", json.dumps(meta, ensure_ascii=False))
            z.write(p["model"], "voix.pth")
            if p["idx"] and Path(p["idx"]).exists():
                z.write(p["idx"], "index.safetensors")

    def import_profile(self, src: Path, consent: str) -> int:
        with zipfile.ZipFile(src) as z:
            names = set(z.namelist())
            if not {"profil.json", "voix.pth"} <= names:
                raise ValueError("Ce fichier n'est pas un profil Neural Voice Studio.")
            meta = json.loads(z.read("profil.json"))
            pid = self.add_profile(str(meta.get("name", "Importé")), consent)
            try:
                folder = self.folder(pid)
                for n in ("voix.pth", "index.safetensors"):   # noms fixes : pas de « zip slip »
                    if n in names:
                        with z.open(n) as a, open(folder / n, "wb") as b:
                            shutil.copyfileobj(a, b)
                self.update_profile(
                    pid, model=str(folder / "voix.pth"),
                    idx=str(folder / "index.safetensors") if "index.safetensors" in names else "",
                    pitch=float(meta.get("pitch", 0)), formant=float(meta.get("formant", 0)),
                    notes=str(meta.get("notes", "")))
            except Exception:
                self.delete_profile(pid)
                raise
        return pid

    # -- échantillons -------------------------------------------------------
    def samples(self, pid: int) -> list[dict]:
        return [{**dict(r), "report": json.loads(r["report"])}
                for r in self.db.execute("SELECT * FROM samples WHERE profile_id=? ORDER BY id", (pid,))]

    def add_sample(self, pid: int, path: Path, report: dict) -> int:
        with self.db:
            return self.db.execute("INSERT INTO samples(profile_id,path,report) VALUES(?,?,?)",
                                   (pid, str(path), json.dumps(report))).lastrowid

    def delete_sample(self, sid: int) -> None:
        r = self.db.execute("SELECT path FROM samples WHERE id=?", (sid,)).fetchone()
        with self.db:
            self.db.execute("DELETE FROM samples WHERE id=?", (sid,))
        if r:
            Path(r["path"]).unlink(missing_ok=True)

    # -- soundboard ---------------------------------------------------------
    def sounds(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM sounds ORDER BY id")]

    def add_sound(self, name: str, src: Path) -> int:
        with self.db:
            sid = self.db.execute("INSERT INTO sounds(name,path) VALUES(?,?)", (name, "")).lastrowid
            dst = paths.sounds_dir() / f"{sid}{Path(src).suffix.lower()}"
            shutil.copy2(src, dst)
            self.db.execute("UPDATE sounds SET path=? WHERE id=?", (str(dst), sid))
        return sid

    def update_sound(self, sid: int, **kw) -> None:
        self._update("sounds", SOUND_COLS, sid, kw)

    def delete_sound(self, sid: int) -> None:
        r = self.db.execute("SELECT path FROM sounds WHERE id=?", (sid,)).fetchone()
        with self.db:
            self.db.execute("DELETE FROM sounds WHERE id=?", (sid,))
        if r:
            Path(r["path"]).unlink(missing_ok=True)
