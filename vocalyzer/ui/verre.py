"""Verre dépoli maison : le bureau, flouté par nos soins, sert de fond à la fenêtre.

Les effets natifs de Windows (acrylique, mica) deviennent une couleur pleine selon les réglages,
l'alimentation ou le pilote, sans le signaler. Ici le résultat ne dépend que de l'image du bureau.
Cette image reste en mémoire : elle n'est ni enregistrée ni transmise.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter

log = logging.getLogger("interface")
REDUCTION = 8          # l'image floutée est 8 fois plus petite que l'écran
FLOU = 26              # rayon, en pixels d'écran


def flouter(rgb: np.ndarray) -> np.ndarray:
    """uint8 [h, l, 3] à la taille de l'écran -> image réduite, floutée et ravivée."""
    k = REDUCTION
    h, w = rgb.shape[0] // k * k, rgb.shape[1] // k * k
    x = rgb[:h, :w].reshape(h // k, k, w // k, k, 3).mean((1, 3), dtype=np.float32)
    x = gaussian_filter(x, (FLOU / k, FLOU / k, 0), mode="nearest")
    gris = x.mean(2, keepdims=True)
    return np.clip(gris + (x - gris) * 1.35, 0, 255).astype(np.uint8)


def bureau() -> tuple[np.ndarray, tuple[int, int]] | None:
    """(image de tout le bureau, origine en pixels physiques), même s'il est caché."""
    if sys.platform != "win32":
        return None
    try:
        r = _capture()
    except Exception:
        log.exception("Capture du bureau")
        r = None
    if r is not None and r[0].std() > 1.5:
        return r
    return _fond_ecran() or r


def _capture():
    """Rend la fenêtre du bureau (fond et icônes) dans une image, sans l'afficher."""
    import ctypes
    from ctypes import wintypes as W
    u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    u.FindWindowW.restype = u.GetDC.restype = W.HANDLE
    for f in (g.CreateCompatibleDC, g.CreateCompatibleBitmap, g.SelectObject):
        f.restype = W.HANDLE
    g.CreateCompatibleDC.argtypes = [W.HANDLE]
    g.CreateCompatibleBitmap.argtypes = [W.HANDLE, ctypes.c_int, ctypes.c_int]
    g.SelectObject.argtypes = [W.HANDLE, W.HANDLE]
    g.DeleteObject.argtypes = g.DeleteDC.argtypes = [W.HANDLE]
    g.GetDIBits.argtypes = [W.HANDLE, W.HANDLE, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT]
    u.PrintWindow.argtypes = [W.HWND, W.HANDLE, W.UINT]
    u.GetWindowRect.argtypes = [W.HWND, ctypes.POINTER(W.RECT)]
    u.ReleaseDC.argtypes = [W.HWND, W.HANDLE]
    hwnd = u.FindWindowW("Progman", None)
    if not hwnd:
        return None
    r = W.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    if w < 200 or h < 200:
        return None

    class Entete(ctypes.Structure):
        _fields_ = [("n", W.DWORD), ("w", W.LONG), ("h", W.LONG), ("p", W.WORD), ("b", W.WORD), ("c", W.DWORD),
                    ("i", W.DWORD), ("x", W.LONG), ("y", W.LONG), ("u", W.DWORD), ("m", W.DWORD)]
    ecran = u.GetDC(None)
    dc = g.CreateCompatibleDC(ecran)
    bmp = g.CreateCompatibleBitmap(ecran, w, h)
    vieux = g.SelectObject(dc, bmp)
    try:
        if not u.PrintWindow(hwnd, dc, 2):          # 2 : contenu composé par le GPU inclus
            return None
        g.SelectObject(dc, vieux)
        buf = np.empty((h, w, 4), np.uint8)
        e = Entete(40, w, -h, 1, 32, 0)
        if not g.GetDIBits(dc, bmp, 0, h, buf.ctypes.data, ctypes.byref(e), 0):
            return None
        return buf[..., 2::-1], (r.left, r.top)
    finally:
        g.DeleteObject(bmp)
        g.DeleteDC(dc)
        u.ReleaseDC(None, ecran)


def _fond_ecran():
    """Secours : le fichier du fond d'écran, étendu comme en mode « Remplir », ou la couleur unie."""
    import ctypes

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    u = ctypes.WinDLL("user32")
    x, y, w, h = (u.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    buf = ctypes.create_unicode_buffer(600)
    u.SystemParametersInfoW(0x73, 600, buf, 0)
    for p in (buf.value, str(Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Themes/TranscodedWallpaper")):
        im = QImage(p) if p else QImage()
        if im.isNull():
            continue
        im = im.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        im = im.copy((im.width() - w) // 2, (im.height() - h) // 2, w, h).convertToFormat(QImage.Format_RGB888)
        a = np.frombuffer(im.constBits(), np.uint8).reshape(h, im.bytesPerLine())[:, : w * 3]
        return a.reshape(h, w, 3).copy(), (x, y)
    c = u.GetSysColor(1)
    return np.full((h, w, 3), (c & 255, c >> 8 & 255, c >> 16 & 255), np.uint8), (x, y)
