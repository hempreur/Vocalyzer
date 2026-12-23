"""Raccourcis globaux par RegisterHotKey : API Windows officielle, sans espionner
le clavier (pas de « hook »), donc sans conflit avec les anti-triche."""
from __future__ import annotations

import logging
import sys
import threading

from PySide6.QtCore import QObject, Signal

log = logging.getLogger("raccourcis")
MODS = {"alt": 1, "ctrl": 2, "shift": 4, "meta": 8}
KEYS = {"space": 0x20, "pgup": 0x21, "pgdown": 0x22, "end": 0x23, "home": 0x24, "left": 0x25, "up": 0x26,
        "right": 0x27, "down": 0x28, "ins": 0x2D, "del": 0x2E, "pause": 0x13}


def parse(seq: str) -> tuple[int, int] | None:
    parts = [p.strip().lower() for p in seq.split("+") if p.strip()]
    if not parts:
        return None
    mod = 0
    for p in parts[:-1]:
        if p not in MODS:
            return None
        mod |= MODS[p]
    k = parts[-1]
    if len(k) == 1 and k.isascii() and k.isalnum():
        return mod, ord(k.upper())
    if k[:1] == "f" and k[1:].isdigit() and 1 <= int(k[1:]) <= 24:
        return mod, 0x6F + int(k[1:])
    return (mod, KEYS[k]) if k in KEYS else None


class Hotkeys(QObject):
    fired = Signal(str)
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self.thread, self.tid = None, 0

    def set(self, mapping: dict[str, str]) -> None:
        self.stop()
        if sys.platform != "win32":
            return
        ready = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(dict(mapping), ready), daemon=True, name="raccourcis")
        self.thread.start()
        ready.wait(2)

    def _run(self, mapping, ready):
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        msg = wintypes.MSG()
        u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)     # crée la file de messages
        self.tid = ctypes.windll.kernel32.GetCurrentThreadId()
        ids = {}
        for i, (action, seq) in enumerate(mapping.items(), 1):
            if not (k := parse(seq)):
                continue
            if u.RegisterHotKey(None, i, k[0] | 0x4000, k[1]):       # 0x4000 : sans répétition
                ids[i] = action
            else:
                self.failed.emit(f"Raccourci {seq} déjà utilisé par un autre logiciel.")
        ready.set()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312 and msg.wParam in ids:
                self.fired.emit(ids[msg.wParam])
        for i in ids:
            u.UnregisterHotKey(None, i)

    def stop(self) -> None:
        if self.thread and self.thread.is_alive() and self.tid:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.tid, 0x0012, 0, 0)
            self.thread.join(2)
        self.thread, self.tid = None, 0
