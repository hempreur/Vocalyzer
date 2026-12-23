"""Périphériques Windows via PortAudio (WASAPI en priorité)."""
from __future__ import annotations

import functools
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

import numpy as np

from ..config import SR

log = logging.getLogger("audio")

VIRTUAL_HINTS = ("cable input", "cable-a input", "cable-b input", "voicemeeter", "vb-audio")
APIS = ("Windows WASAPI", "Core Audio", "ALSA", "MME")


def on_audio_thread(fn):
    """Exécute la méthode dans l'unique fil PortAudio du moteur.

    WASAPI repose sur COM : un flux ne démarre que depuis un fil où COM est initialisé.
    PortAudio le fait dans le fil qui l'initialise ; tous les appels doivent donc y passer.
    """
    @functools.wraps(fn)
    def wrap(self, *a, **kw):
        pool = self.pool
        if threading.current_thread() in pool._threads:
            return fn(self, *a, **kw)
        return pool.submit(fn, self, *a, **kw).result()
    return wrap


class Stream(Protocol):
    latency: float
    def alive(self) -> bool: ...
    def close(self) -> None: ...


class SoundDeviceBackend:
    """Flux réels. Les noms sont stockés sous la forme « API|nom »."""

    def __init__(self):
        self.pool = ThreadPoolExecutor(1, "portaudio")
        self._load()

    @on_audio_thread
    def _load(self) -> None:
        import sounddevice          # initialise PortAudio et COM dans CE fil
        self.sd = sounddevice

    @on_audio_thread
    def refresh(self) -> None:
        """PortAudio ne voit les nouveaux périphériques qu'après réinitialisation
        (à n'appeler que lorsque tous les flux sont fermés)."""
        self.sd._terminate()
        self.sd._initialize()

    @on_audio_thread
    def devices(self) -> dict:
        apis = self.sd.query_hostapis()
        present = [a["name"] for a in apis]
        keep = next((a for a in APIS if a in present), present[0] if present else "")
        ins, outs = [], []
        for d in self.sd.query_devices():
            if apis[d["hostapi"]]["name"] != keep:
                continue
            item = {"id": f"{keep}|{d['name']}", "name": d["name"], "rate": int(d["default_samplerate"])}
            item["virtual"] = any(h in d["name"].lower() for h in VIRTUAL_HINTS)
            if d["max_input_channels"]:
                ins.append(item)
            if d["max_output_channels"]:
                outs.append(item)
        return {"inputs": ins, "outputs": outs, "api": keep,
                "cable": next((o["id"] for o in outs if o["virtual"]), "")}

    def _find(self, dev: str, kind: str) -> tuple[int | None, bool]:
        apis = self.sd.query_hostapis()
        chan = f"max_{kind}_channels"
        if not dev:
            api = next((a for a in apis if a["name"] == "Windows WASAPI"), None)
            i = api[f"default_{kind}_device"] if api else self.sd.default.device[0 if kind == "input" else 1]
            if i is None or i < 0:
                raise RuntimeError("Aucun microphone détecté." if kind == "input" else "Aucune sortie audio détectée.")
        else:
            api_name, _, name = dev.partition("|")
            i = next((k for k, d in enumerate(self.sd.query_devices()) if d["name"] == name and d[chan]
                      and apis[d["hostapi"]]["name"] == api_name), None)
            if i is None:
                raise RuntimeError(f"Périphérique absent : {name}")
        return i, apis[self.sd.query_devices(i)["hostapi"]]["name"] == "Windows WASAPI"

    def _open(self, cls, dev, kind, exclusive, callback, channels):
        idx, wasapi = self._find(dev, kind)
        info = self.sd.query_devices(idx)
        kw = dict(device=idx, samplerate=SR, dtype="float32", latency="low", blocksize=0, callback=callback)
        native = info[f"max_{kind}_channels"]
        if wasapi and exclusive:
            kw.update(channels=min(native, 2), extra_settings=self.sd.WasapiSettings(exclusive=True))
        elif wasapi:   # Windows convertit fréquence et canaux si besoin
            kw.update(channels=min(native, channels), extra_settings=self.sd.WasapiSettings(auto_convert=True))
        else:
            kw.update(channels=min(native, channels))
        log.info("Ouverture %s : %s (%s), WASAPI=%s, exclusif=%s", kind, info["name"], native, wasapi, exclusive)
        return _SdStream(cls(**kw), self.pool, f"{'Entrée' if kind == 'input' else 'Sortie'} « {info['name']} »")

    @on_audio_thread
    def open_input(self, dev: str, cb: Callable[[np.ndarray, float], None], exclusive=False) -> Stream:
        def callback(data, frames, t, status):
            s.beat = time.monotonic()
            cb(data[:, 0].copy(), t.inputBufferAdcTime)
        s = self._open(self.sd.InputStream, dev, "input", exclusive, callback, 1)
        s.start()
        return s

    @on_audio_thread
    def open_output(self, dev: str, cb: Callable[[int, float], np.ndarray], exclusive=False) -> Stream:
        def callback(data, frames, t, status):
            s.beat = time.monotonic()
            data[:] = cb(frames, t.outputBufferDacTime)[:, None]
        s = self._open(self.sd.OutputStream, dev, "output", exclusive, callback, 2)
        s.start()
        return s


class _SdStream:
    def __init__(self, st, pool, name):
        self.st, self.pool, self.name, self.beat = st, pool, name, time.monotonic()

    @on_audio_thread
    def start(self):
        self.beat = time.monotonic() + 1.0
        try:
            self.st.start()
        except Exception as e:
            log.exception("Démarrage refusé : %s", self.name)
            self.close()
            raise RuntimeError(f"{self.name} : démarrage refusé par Windows ({e})") from e

    @property
    def latency(self) -> float:
        v = self.st.latency
        return float(v if np.isscalar(v) else sum(v))

    def alive(self) -> bool:
        # un micro USB débranché cesse d'appeler le callback sans erreur explicite
        return self.st.active and time.monotonic() - self.beat < 1.5

    @on_audio_thread
    def close(self):
        try:
            self.st.abort()
        finally:
            self.st.close()
