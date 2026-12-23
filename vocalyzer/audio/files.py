"""Lecture (WAV, MP3, FLAC, OGG, M4A…) et enregistrement de fichiers audio."""
from __future__ import annotations

import queue
import threading
import time
from pathlib import Path

import numpy as np

from .. import paths
from ..config import SR

EXTENSIONS = (".wav", ".mp3", ".flac", ".ogg", ".m4a")
FILTER = "Audio (*.wav *.mp3 *.flac *.ogg *.m4a)"


def load(path: str | Path, sr: int = SR, max_seconds: float | None = None) -> np.ndarray:
    """Décode en mono float32 à `sr` Hz."""
    import av
    chunks, total = [], 0
    try:
        with av.open(str(path)) as c:
            if not c.streams.audio:
                raise ValueError("aucune piste audio")
            rs = av.AudioResampler(format="flt", layout="mono", rate=sr)
            for frame in c.decode(audio=0):
                for f in rs.resample(frame):
                    chunks.append(f.to_ndarray()[0].copy())
                    total += len(chunks[-1])
                if max_seconds and total > max_seconds * sr:
                    break
            for f in rs.resample(None):
                chunks.append(f.to_ndarray()[0].copy())
    except (av.error.FFmpegError, OSError) as e:
        raise ValueError(f"Fichier audio illisible : {Path(path).name}") from e
    if not chunks:
        raise ValueError(f"Fichier audio vide : {Path(path).name}")
    return np.nan_to_num(np.concatenate(chunks)).astype(np.float32)


def native_rate(path: str | Path) -> int:
    import av
    with av.open(str(path)) as c:
        return c.streams.audio[0].rate


def save(path: str | Path, x: np.ndarray, sr: int = SR) -> None:
    import soundfile as sf
    sf.write(str(path), x, sr, subtype="PCM_24")


class Recorder:
    """Écrit sur disque dans son propre fil : le disque ne ralentit jamais l'audio."""

    def __init__(self, fmt: str = "wav"):
        import soundfile as sf
        fmt = "flac" if fmt == "flac" else "wav"
        self.path = paths.recordings_dir() / f"{time.strftime('%Y-%m-%d_%H-%M-%S')}.{fmt}"
        self.file = sf.SoundFile(str(self.path), "w", SR, 1, "PCM_24")
        self.q: queue.Queue = queue.Queue(maxsize=2000)
        self.lost, self.error = 0, ""
        self.thread = threading.Thread(target=self._run, name="enregistreur", daemon=True)
        self.thread.start()

    def write(self, x: np.ndarray) -> None:
        try:
            self.q.put_nowait(x)
        except queue.Full:
            self.lost += 1

    def _run(self):
        try:
            while (x := self.q.get()) is not None:
                if not self.error:
                    try:
                        self.file.write(x)
                    except Exception as e:      # disque plein
                        self.error = f"Enregistrement interrompu : {e}"
        finally:
            self.file.close()

    def close(self) -> Path:
        self.q.put(None)
        self.thread.join(10)
        return self.path


class Mixer:
    """Lecture simultanée des sons du soundboard."""

    def __init__(self):
        self.cache: dict[str, np.ndarray] = {}
        self.active: list[list] = []
        self.lock = threading.Lock()

    def play(self, path: str, gain_db: float) -> None:
        x = self.cache.get(path)
        if x is None:
            if len(self.cache) >= 24:
                self.cache.pop(next(iter(self.cache)))
            x = self.cache[path] = load(path, max_seconds=600)
        with self.lock:
            self.active = [a for a in self.active if a[0] != path]     # relance depuis le début
            self.active.append([path, x, 0, np.float32(10 ** (gain_db / 20))])

    def stop(self) -> None:
        with self.lock:
            self.active.clear()

    def mix(self, n: int) -> np.ndarray | None:
        with self.lock:
            if not self.active:
                return None
            out = np.zeros(n, np.float32)
            for a in self.active:
                seg = a[1][a[2]: a[2] + n]
                out[: len(seg)] += seg * a[3]
                a[2] += n
            self.active = [a for a in self.active if a[2] < len(a[1])]
            return out
