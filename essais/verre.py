"""Compare les façons d'obtenir un vrai flou derrière une fenêtre Qt sans barre de titre."""
import base64
import ctypes
import os
import sys
from ctypes import wintypes as W

from PySide6.QtCore import QBuffer, QIODevice, QRect, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

u, d = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")


class Accent(ctypes.Structure):
    _fields_ = [("s", ctypes.c_int), ("f", ctypes.c_int), ("c", ctypes.c_uint), ("a", ctypes.c_int)]


class Data(ctypes.Structure):
    _fields_ = [("a", ctypes.c_int), ("d", ctypes.c_void_p), ("n", ctypes.c_size_t)]


def accent(h, state, color, flags=0):
    a = Accent(state, flags, color, 0)
    return u.SetWindowCompositionAttribute(W.HWND(h), ctypes.byref(Data(19, ctypes.cast(ctypes.pointer(a), ctypes.c_void_p), 16)))


def attr(h, k, v):
    x = ctypes.c_int(v)
    return d.DwmSetWindowAttribute(W.HWND(h), k, ctypes.byref(x), 4)


def extend(h, m=-1):
    x = (ctypes.c_int * 4)(m, m, m, m)
    return d.DwmExtendFrameIntoClientArea(W.HWND(h), ctypes.byref(x))


class Back(QWidget):
    def paintEvent(self, _):
        p = QPainter(self)
        for i in range(0, self.width(), 40):
            p.fillRect(i, 0, 20, self.height(), QColor("#ff2020" if i // 40 % 2 else "#ffffff"))
            p.fillRect(i + 20, 0, 20, self.height(), QColor("#2040ff"))


class Fen(QWidget):
    def __init__(self, frameless, nc):
        super().__init__()
        self.nc = nc
        f = Qt.Window | Qt.WindowStaysOnTopHint
        self.setWindowFlags(f | Qt.FramelessWindowHint if frameless else f)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setGeometry(QRect(200, 150, 500, 300))

    def paintEvent(self, _):
        QPainter(self).fillRect(self.rect(), QColor(0, 0, 0, 110))

    def nativeEvent(self, t, m):
        if self.nc and t == b"windows_generic_MSG":
            msg = W.MSG.from_address(int(m))
            if msg.message == 0x83 and msg.wParam:
                return True, 0
        return super().nativeEvent(t, m)


app = QApplication([])
scr = app.primaryScreen()
back = Back(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
back.setGeometry(scr.geometry())
print(f"::notice::Windows {sys.getwindowsversion().build} dpr {scr.devicePixelRatio()}", flush=True)
T = []
CAS = {
    "couches + accent4": (True, False, lambda h: accent(h, 4, 0x20000000)),
    "couches + accent3": (True, False, lambda h: accent(h, 3, 0)),
    "cadre + accent4": (False, True, lambda h: (extend(h, 0), accent(h, 4, 0x20000000))),
    "cadre + accent3": (False, True, lambda h: (extend(h, 0), accent(h, 3, 0))),
    "cadre + acrylique DWM": (False, True, lambda h: (attr(h, 20, 1), extend(h), attr(h, 38, 3))),
    "cadre + mica alt DWM": (False, True, lambda h: (attr(h, 20, 1), extend(h), attr(h, 38, 4))),
}
for nom, (fl, nc, fn) in CAS.items():
    try:
        w = Fen(fl, nc)
        back.show()
        back.raise_()
        w.show()
        h = int(w.winId())
        r = fn(h)
        u.SetWindowPos(W.HWND(h), None, 0, 0, 0, 0, 0x27)
        w.raise_()
        w.activateWindow()
        for actif in (True, False):
            if not actif:
                back.activateWindow()
                w.raise_()
            QTest.qWait(1200)
            g = w.geometry()
            im = scr.grabWindow(0).toImage()
            px = [im.pixelColor(int(x * scr.devicePixelRatio()), int((g.y() + 150) * scr.devicePixelRatio())) for x in range(g.x() + 60, g.x() + 440, 5)]
            ecart = max(q.red() for q in px) - min(q.red() for q in px)
            moy = [sum(v) // len(px) for v in zip(*((q.red(), q.green(), q.blue()) for q in px))]
            lay = u.GetWindowLongW(W.HWND(h), -20) & 0x80000 != 0
            T.append(f"{nom} actif={actif} layered={lay} ret={r} moyenne={moy} rayures={ecart}")
            if actif:
                for wd, q in ((260, 50), (220, 40), (180, 35), (140, 30)):
                    b = QBuffer()
                    b.open(QIODevice.WriteOnly)
                    im.copy(QRect(150, 100, 600, 400)).scaledToWidth(wd, Qt.SmoothTransformation).save(b, "JPG", q)
                    t = base64.b64encode(bytes(b.data())).decode()
                    if len(t) < 3900:
                        break
                print(f"::notice title=IMG {nom}::" + t, flush=True)
        w.close()
    except Exception as e:
        print(f"::error::{nom} {type(e).__name__} {e}", flush=True)
print("::notice::" + "%0A".join(T), flush=True)
os._exit(0)
