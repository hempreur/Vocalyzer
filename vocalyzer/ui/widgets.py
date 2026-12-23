"""Thème et composants graphiques."""
from __future__ import annotations

import collections
import math
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QSlider, QVBoxLayout, QWidget)

VIOLET, BLUE, CYAN = "#8B5CF6", "#3B82F6", "#22D3EE"
OK, WARN, BAD, DIM, TEXT = "#34D399", "#FBBF24", "#F87171", "#9A9CB8", "#ECECF6"

_UI = Path(__file__).parent.as_posix()
QSS = f"""
* {{ font-family: 'Segoe UI Variable','Segoe UI','Noto Sans','DejaVu Sans'; font-size: 13px; color: {TEXT}; }}
QMainWindow, QDialog, #page, QScrollArea, QScrollArea > QWidget > QWidget {{ background: #0D0E17; border: none; }}
#side {{ background: #11121E; border-right: 1px solid #20223A; }}
#brand {{ font-size: 15px; font-weight: 700; }}
#title {{ font-size: 24px; font-weight: 700; }}
#dim {{ color: {DIM}; }}
#value {{ font-size: 21px; font-weight: 600; }}
#card {{ background: #151726; border: 1px solid #23263F; border-radius: 12px; }}
#cardtitle {{ font-size: 14px; font-weight: 600; }}
#bar {{ background: #11121E; border-bottom: 1px solid #20223A; }}
QListWidget {{ background: #10111C; border: 1px solid #23263F; border-radius: 10px; padding: 4px; outline: 0; }}
QListWidget::item {{ padding: 9px 10px; border-radius: 7px; }}
QListWidget::item:selected {{ background: #2A2558; color: white; }}
QListWidget::item:hover:!selected {{ background: #1A1C2E; }}
#nav {{ background: transparent; border: none; }}
#nav::item {{ padding: 10px 12px; margin: 1px 0; color: {DIM}; }}
#nav::item:selected {{ color: white; background: #2A2558; border-left: 3px solid {VIOLET}; }}
QPushButton {{ background: #1F2238; border: 1px solid #30345A; border-radius: 8px; padding: 8px 14px; }}
QPushButton:hover {{ background: #292D4A; border-color: {VIOLET}; }}
QPushButton:focus, QComboBox:focus, QLineEdit:focus, QSpinBox:focus {{ border: 1px solid {BLUE}; }}
QPushButton:disabled {{ color: #5C5F7C; background: #171928; border-color: #22243A; }}
QPushButton:checked {{ background: #7C2D3A; border-color: {BAD}; }}
QPushButton#primary {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #7C4DEE,stop:1 #2F6FE8); border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #8F64FF,stop:1 #4482FA); }}
QPushButton#primary:disabled {{ background: #22243A; }}
QComboBox, QLineEdit, QSpinBox, QKeySequenceEdit, QPlainTextEdit {{ background: #10111C; border: 1px solid #30345A; border-radius: 8px; padding: 7px 9px; selection-background-color: {VIOLET}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{_UI}/fleche.svg"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: #151726; border: 1px solid #30345A; selection-background-color: #2A2558; }}
QSlider::groove:horizontal {{ height: 4px; background: #2A2D48; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {VIOLET}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
QSlider::sub-page:horizontal:disabled {{ background: #3A3D5C; }} QSlider::handle:horizontal:disabled {{ background: #6A6D8C; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid #454A75; background: #10111C; }}
QCheckBox::indicator:checked {{ background: {VIOLET}; border-color: {VIOLET}; image: url("{_UI}/coche.svg"); }}
QTableCornerButton::section {{ background: #151726; border: none; }}
QProgressBar {{ background: #10111C; border: 1px solid #23263F; border-radius: 7px; height: 14px; text-align: center; font-size: 11px; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {VIOLET},stop:1 {BLUE}); border-radius: 6px; }}
QTableWidget {{ background: #10111C; border: 1px solid #23263F; border-radius: 8px; gridline-color: #20223A; }}
QHeaderView::section {{ background: #151726; border: none; padding: 7px; color: {DIM}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #30345A; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QToolTip {{ background: #1F2238; color: white; border: 1px solid {VIOLET}; padding: 5px; }}
"""


def label(text="", name="", wrap=False) -> QLabel:
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text, fn, primary=False, tip="") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("primary" if primary else "")
    b.clicked.connect(lambda *_: fn())
    b.setToolTip(tip)
    return b


def row(*items, stretch=True) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(8)
    for i in items:
        h.addLayout(i) if isinstance(i, (QHBoxLayout, QVBoxLayout)) else h.addWidget(i)
    if stretch:
        h.addStretch()
    return h


class Card(QFrame):
    def __init__(self, title="", hint=""):
        super().__init__()
        self.setObjectName("card")
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(16, 14, 16, 14)
        self.v.setSpacing(10)
        if title:
            self.v.addWidget(label(title, "cardtitle"))
        if hint:
            self.v.addWidget(label(hint, "dim", True))

    def add(self, *items):
        for i in items:
            self.v.addLayout(i) if isinstance(i, (QHBoxLayout, QVBoxLayout, QGridLayout)) else self.v.addWidget(i)
        return self


class Page(QScrollArea):
    title = ""

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("page")
        self.v = QVBoxLayout(inner)
        self.v.setContentsMargins(26, 22, 26, 22)
        self.v.setSpacing(14)
        self.v.addWidget(label(self.title, "title"))
        self.setWidget(inner)
        self.build()
        self.v.addStretch()

    def build(self): ...
    def refresh(self): ...
    def on_status(self, st: dict): ...

    def columns(self, *cards):
        h = QHBoxLayout()
        h.setSpacing(14)
        for c in cards:
            c.v.addStretch()
            h.addWidget(c, 1)
        self.v.addLayout(h)


class Stat(QWidget):
    def __init__(self, name, tip=""):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        self.val = label("–", "value")
        v.addWidget(label(name, "dim"))
        v.addWidget(self.val)
        self.setToolTip(tip)

    def set(self, text, color=TEXT):
        if self.val.text() != str(text):
            self.val.setText(str(text))
        css = f"color:{color}"
        if self.val.styleSheet() != css:
            self.val.setStyleSheet(css)


class Meter(QWidget):
    """Vumètre -60…0 dB."""
    def __init__(self):
        super().__init__()
        self.setFixedHeight(12)
        self.db, self.hold = -60.0, -60.0

    def set(self, v):
        self.db = max(-60.0, min(0.0, v))
        self.hold = max(self.db, self.hold - 0.6)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#10111C"))
        p.drawRoundedRect(r, 6, 6)
        g = QLinearGradient(0, 0, r.width(), 0)
        for a, c in ((0, VIOLET), (0.6, BLUE), (0.85, CYAN), (0.95, WARN), (1, BAD)):
            g.setColorAt(a, QColor(c))
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        p.setClipPath(path)
        p.fillRect(QRectF(0, 0, r.width() * (self.db + 60) / 60, r.height()), g)
        if self.hold > -59:
            p.fillRect(QRectF(r.width() * (self.hold + 60) / 60 - 2, 0, 2, r.height()), QColor("white"))


class Waveform(QWidget):
    """Crêtes mesurées par trame de 10 ms, sur 4 secondes."""
    def __init__(self, color=VIOLET, h=84):
        super().__init__()
        self.setMinimumHeight(h)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.color = QColor(color)
        self.d = collections.deque([0.0] * 400, maxlen=400)

    def push(self, vals):
        if vals:
            self.d.extend(vals)
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor("#23263F"), 1))
        p.drawLine(0, h // 2, w, h // 2)
        path = QPainterPath()
        n = len(self.d)
        ys = [min(1.0, v) ** 0.6 * (h / 2 - 3) for v in self.d]
        path.moveTo(0, h / 2)
        for i, y in enumerate(ys):
            path.lineTo(i * w / (n - 1), h / 2 - y)
        for i in range(n - 1, -1, -1):
            path.lineTo(i * w / (n - 1), h / 2 + ys[i])
        c = QColor(self.color)
        c.setAlpha(150)
        p.setBrush(c)
        p.setPen(QPen(self.color, 1))
        p.drawPath(path)


class Param(QWidget):
    """Curseur avec valeur. `changed` est émis avec la valeur réelle."""
    changed = Signal(float)

    def __init__(self, name, lo, hi, step, unit="", tip="", width=130, log=False):
        super().__init__()
        self.step, self.unit, self.lo, self.hi, self.log = step, unit, lo, hi, log
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        n = label(name)
        n.setMinimumWidth(width)
        self.s = QSlider(Qt.Horizontal)
        self.s.setRange(0, 400 if log else round((hi - lo) / step))
        self.s.setAccessibleName(name)
        self.s.wheelEvent = lambda e: e.ignore()       # la molette fait défiler la page
        self.t = label("", "dim")
        self.t.setMinimumWidth(96 if unit == "demi-tons" else 66)
        self.t.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(n)
        h.addWidget(self.s, 1)
        h.addWidget(self.t)
        self.setToolTip(tip)
        self.s.valueChanged.connect(self._moved)
        self._show()

    def value(self):
        if self.log:
            v = self.lo * (self.hi / self.lo) ** (self.s.value() / 400)
            return float(round(v / self.step) * self.step)
        return round(self.lo + self.s.value() * self.step, 4)

    def _show(self):
        d = 0 if self.step >= 1 else 1 if self.step >= 0.1 else 2
        self.t.setText(f"{self.value():.{d}f} {self.unit}".replace(".", ","))

    def _moved(self):
        self._show()
        self.changed.emit(self.value())

    def set(self, v):
        self.s.blockSignals(True)
        self.s.setValue(round(400 * math.log(max(v, self.lo) / self.lo) / math.log(self.hi / self.lo)) if self.log
                        else round((v - self.lo) / self.step))
        self.s.blockSignals(False)
        self._show()


class Bind:
    """Relie des composants aux champs d'un objet de paramètres."""

    def __init__(self, ctx, get):
        self.ctx, self.get, self.items = ctx, get, []

    def param(self, field, *a, **kw) -> Param:
        w = Param(*a, **kw)
        w.changed.connect(lambda v: self._set(field, int(v) if isinstance(getattr(self.get(), field), int) else v))
        self.items.append((field, w.set))
        return w

    def check(self, field, text, tip="") -> QCheckBox:
        w = QCheckBox(text)
        w.setToolTip(tip)
        w.clicked.connect(lambda v: self._set(field, bool(v)))
        self.items.append((field, w.setChecked))
        return w

    def _set(self, field, v):
        setattr(self.get(), field, v)
        self.ctx.push()

    def load(self):
        o = self.get()
        for f, s in self.items:
            s(getattr(o, f))
