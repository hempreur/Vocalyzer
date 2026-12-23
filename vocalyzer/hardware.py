"""Détection du matériel et mesures d'utilisation (valeurs réelles ou None)."""
from __future__ import annotations

import os
import platform

import psutil

try:
    import pynvml
    pynvml.nvmlInit()
    _gpu = pynvml.nvmlDeviceGetHandleByIndex(0)
except Exception:   # pas de pilote NVIDIA
    pynvml = _gpu = None


def describe() -> dict:
    d = {"os": f"{platform.system()} {platform.release()} ({platform.version()})",
         "cpu": platform.processor() or platform.machine(), "threads": os.cpu_count(),
         "ram_go": round(psutil.virtual_memory().total / 2**30, 1),
         "gpu": None, "vram_go": None, "pilote": None}
    if _gpu:
        try:
            name = pynvml.nvmlDeviceGetName(_gpu)
            drv = pynvml.nvmlSystemGetDriverVersion()
            d["gpu"] = name.decode() if isinstance(name, bytes) else name
            d["pilote"] = drv.decode() if isinstance(drv, bytes) else drv
            d["vram_go"] = round(pynvml.nvmlDeviceGetMemoryInfo(_gpu).total / 2**30, 1)
        except pynvml.NVMLError:
            pass
    return d


def usage() -> dict:
    vm = psutil.virtual_memory()
    u = {"cpu": psutil.cpu_percent(None), "ram": (vm.total - vm.available) / 2**30,
         "ram_total": vm.total / 2**30, "gpu": None, "vram": None, "vram_total": None}
    if _gpu:
        try:
            m = pynvml.nvmlDeviceGetMemoryInfo(_gpu)
            u.update(gpu=pynvml.nvmlDeviceGetUtilizationRates(_gpu).gpu,
                     vram=m.used / 2**30, vram_total=m.total / 2**30)
        except pynvml.NVMLError:
            pass
    return u
