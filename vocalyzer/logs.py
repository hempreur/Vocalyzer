from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler

from . import paths


def setup(name: str) -> logging.Logger:
    """Journal tournant par processus (ui, moteur, entrainement)."""
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    fh = RotatingFileHandler(paths.logs_dir() / f"{name}.log", maxBytes=2_000_000,
                             backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    if sys.stderr is not None:  # absent sous pythonw.exe
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)
    log = logging.getLogger(name)
    sys.excepthook = lambda t, v, tb: log.critical("Exception non gérée", exc_info=(t, v, tb))
    threading.excepthook = lambda a: log.critical(
        "Exception dans le fil %s", a.thread.name if a.thread else "?",
        exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    return log
