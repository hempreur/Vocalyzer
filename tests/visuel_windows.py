"""Photographie la vraie fenêtre sur un vrai bureau Windows et vérifie que le fond flouté s'y voit.

Lancé par l'intégration continue (session graphique requise) ; ce n'est pas un test pytest.
"""
import base64
import ctypes
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["VOCALYZER_HOME"] = tempfile.mkdtemp()
sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_app import FakeClient, status

from vocalyzer.ui import verre
from vocalyzer.ui.app import Window
from vocalyzer.ui.style import QSS

app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(QSS)
try:
    # fond d'écran : bleu à gauche, orange à droite, grands disques clairs
    fond = QImage(1920, 1080, QImage.Format_RGB32)
    p = QPainter(fond)
    g = QLinearGradient(0, 0, 1920, 0)
    g.setColorAt(0, QColor("#0a4bff"))
    g.setColorAt(1, QColor("#ff7a00"))
    p.fillRect(fond.rect(), g)
    p.setBrush(QColor("#f4f8ff"))
    p.setPen(Qt.NoPen)
    for x in range(200, 1900, 420):
        p.drawEllipse(x, 380, 260, 260)
    p.end()
    f = str(Path(os.environ["VOCALYZER_HOME"]) / "fond.bmp")
    fond.save(f)
    ctypes.windll.user32.SystemParametersInfoW(20, 0, f, 3)
    QTest.qWait(2500)
    t = time.perf_counter()
    direct = verre._capture()
    ms = (time.perf_counter() - t) * 1000
    info = "aucune" if direct is None else f"{direct[0].shape} contraste {direct[0].std():.0f}"
    w = Window(FakeClient())
    w.setWindowFlag(Qt.WindowStaysOnTopHint)
    w.resize(min(1180, w.screen().availableGeometry().width() - 40), min(700, w.screen().availableGeometry().height() - 40))
    w.show()
    w.activateWindow()
    end = time.time() + 15
    while not w.desk and time.time() < end:
        w.refresh_desk()
        QTest.qWait(200)
    st = status()
    w.pages[0].on_status(st)
    w._pill(st)
    QTest.qWait(500)
    ecran = app.primaryScreen().grabWindow(0).toImage()
    k = ecran.width() / app.primaryScreen().geometry().width()
    o = w.geometry()

    def zone(fx):       # bande vide de la barre de titre
        c = [ecran.pixelColor(int((o.x() + o.width() * fx + d) * k), int((o.y() + 14) * k)) for d in range(0, 40, 4)]
        return [round(sum(v) / len(c)) for v in zip(*((q.red(), q.green(), q.blue()) for q in c))]
    a, b = zone(0.3), zone(0.72)
    print(f"::notice::Windows {sys.getwindowsversion().build} capture={info} en {ms:.0f} ms ; bureau actif={bool(w.desk)} ; "
          f"gauche={a} droite={b}", flush=True)
    for wd, q in ((760, 60), (640, 50), (520, 45), (420, 40)):
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        ecran.scaledToWidth(wd, Qt.SmoothTransformation).save(buf, "JPG", q)
        s = base64.b64encode(bytes(buf.data())).decode()
        if len(s) < 27_000:
            break
    for i in range(0, len(s), 3900):          # une annotation ne dépasse pas 4 Ko
        print(f"::notice title=PHOTO {i // 3900}::{s[i: i + 3900]}", flush=True)
    ok = w.desk and a[2] - a[0] > b[2] - b[0] + 15          # plus bleu à gauche qu'à droite
except Exception as e:
    import traceback
    print("::error::" + traceback.format_exc()[-1500:].replace("\n", "%0A"), flush=True)
    os._exit(2)
os._exit(0 if ok else 1)
