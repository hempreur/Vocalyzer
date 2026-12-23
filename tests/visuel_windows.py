"""Mesure la transparence réelle de la fenêtre à l'écran (Windows, session graphique requise).

Place un fond rouge puis bleu derrière la fenêtre et compare les pixels affichés.
Lancé par l'intégration continue ; ce n'est pas un test pytest.
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["VOCALYZER_HOME"] = tempfile.mkdtemp()
sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from test_app import FakeClient, status

from vocalyzer.ui.app import Window
from vocalyzer.ui.style import QSS

app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(QSS)
back = QWidget(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
back.setGeometry(app.primaryScreen().geometry())
w = Window(FakeClient())
w.setWindowFlag(Qt.WindowStaysOnTopHint)


def mesure() -> tuple[float, list, list]:
    vals = []
    for col in ("#ff0000", "#0000ff"):
        back.setStyleSheet(f"background:{col}")
        back.show()
        back.raise_()
        w.show()
        w.raise_()
        w.activateWindow()
        w.pages[0].on_status(status())
        QTest.qWait(1200)
        img = app.primaryScreen().grabWindow(0).toImage()
        k = img.width() / app.primaryScreen().geometry().width()
        o = w.geometry().topLeft()
        c = [img.pixelColor(int((o.x() + w.width() // 2 + dx) * k), int((o.y() + 40) * k)) for dx in range(-60, 61, 12)]
        vals.append([round(sum(v) / len(c)) for v in zip(*((q.red(), q.green(), q.blue()) for q in c))])
    r, b = vals
    return max(r[0] - b[0], b[2] - r[2]) / 255 * 100, r, b


def accent(state: int, color: int) -> None:
    """Autres effets Windows, pour comparaison."""
    import ctypes

    class A(ctypes.Structure):
        _fields_ = [("s", ctypes.c_int), ("f", ctypes.c_int), ("c", ctypes.c_uint), ("a", ctypes.c_int)]

    class D(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int), ("d", ctypes.c_void_p), ("n", ctypes.c_size_t)]
    acc = A(state, 0, color, 0)
    ctypes.WinDLL("user32").SetWindowCompositionAttribute(
        ctypes.c_void_p(int(w.winId())), ctypes.byref(D(19, ctypes.cast(ctypes.pointer(acc), ctypes.c_void_p), 16)))


try:
    t, r, b = mesure()
    print(f"::notice::Verre={w.glass} transparence={t:.0f}% rouge={r} bleu={b}", flush=True)
    if sys.platform == "win32":
        for nom, etat in (("aucun effet", 0), ("teinte transparente", 2), ("flou simple", 3), ("acrylique", 4)):
            accent(etat, 0x30080A0C)
            v, r, b = mesure()
            t = max(t, v)
            print(f"::notice::{nom} : transparence={v:.0f}% rouge={r} bleu={b}", flush=True)
except Exception as e:
    print(f"::error::{type(e).__name__} {e}", flush=True)
    os._exit(2)
# le flou devient une teinte pleine sans carte graphique : on exige que la fenêtre sache être transparente
os._exit(0 if t > 5 or not w.glass else 1)
