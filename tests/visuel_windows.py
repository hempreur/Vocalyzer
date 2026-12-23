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
back = QWidget(None, Qt.FramelessWindowHint)
back.setGeometry(app.primaryScreen().geometry())
w = Window(FakeClient())
vals = {}
for col in ("#ff0000", "#0000ff"):
    back.setStyleSheet(f"background:{col}")
    back.show()
    back.lower()
    w.show()
    w.raise_()
    w.activateWindow()
    w.pages[0].on_status(status())
    QTest.qWait(1500)
    img = app.primaryScreen().grabWindow(0).toImage()
    k = img.width() / app.primaryScreen().geometry().width()
    o = w.geometry().topLeft()
    pts = [(w.width() // 2 + dx, 40) for dx in range(-60, 61, 12)]
    c = [img.pixelColor(int((o.x() + x) * k), int((o.y() + y) * k)) for x, y in pts]
    vals[col] = [round(sum(f(q) for q in c) / len(c)) for f in (lambda q: q.red(), lambda q: q.green(), lambda q: q.blue())]
r, b = vals["#ff0000"], vals["#0000ff"]
through = max(r[0] - b[0], b[2] - r[2]) / 255 * 100
print(f"::notice::Verre={w.glass} fond rouge={r} fond bleu={b} transparence={through:.0f}% ecran={img.width()}x{img.height()}")
logo = img.pixelColor(int((o.x() + 120) * k), int((o.y() + 40) * k))
ok = through > 5 if w.glass else True
os._exit(0 if ok and logo.isValid() else 1)
