"""Thème et composants graphiques."""
from __future__ import annotations

import collections
import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QColor, QConicalGradient, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QRadialGradient)
from PySide6.QtWidgets import (QAbstractButton, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QSlider, QVBoxLayout, QWidget)

from .style import BAD, DIM, OFF, OFF_HI, OFF_LO, ON, ON_HI, ON_LO, TEXT, pixmap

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
    icon = ""
    header = True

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
        if self.header:
            self.v.addWidget(label(self.title, "title"))
        self.setWidget(inner)
        self.build()
        if self.header:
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
    """Vumètre segmenté, -60…0 dB."""
    N = 11

    def __init__(self):
        super().__init__()
        self.setFixedHeight(16)
        self.db = -60.0

    def set(self, v):
        v = max(-60.0, min(0.0, v))
        if v != self.db:
            self.db = v
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        w = (self.width() - 1) / self.N
        lit = (self.db + 60) / 60 * self.N
        for i in range(self.N):
            r = QRectF(i * w + 0.5, 0.5, w - 2, self.height() - 1)
            p.setPen(QPen(QColor(255, 255, 255, 46), 1))
            p.setBrush(QColor(0, 0, 0, 120))
            p.drawRect(r)
            part = min(1.0, lit - i)
            if part > 0:
                c = BAD if i == self.N - 1 else "#FFC83D" if i == self.N - 2 else ON
                p.fillRect(QRectF(r.x() + 1, r.y() + 1, (r.width() - 1) * part, r.height() - 1), QColor(c))


class Waveform(QWidget):
    """Crêtes mesurées par trame de 10 ms, sur 4 secondes."""
    def __init__(self, color=ON, h=84):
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
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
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


class Pill(QWidget):
    """Bandeau d'état : toujours fidèle à ce que les autres entendent."""

    def __init__(self, big=False):
        super().__init__()
        self.big, self.head, self.body, self.color = big, "", "", DIM
        self.setFixedHeight(46 if big else 30)

    def text(self):
        return f"{self.head} {self.body}".strip()

    def set(self, head, body, color):
        if (head, body, color) != (self.head, self.body, self.color):
            self.head, self.body, self.color = head, body, color
            self.setAccessibleName(self.text())
            self.updateGeometry()
            self.update()

    def _fonts(self):
        a, b = QFont(self.font()), QFont(self.font())
        a.setPixelSize(18 if self.big else 12)
        b.setPixelSize(17 if self.big else 12)
        a.setBold(True)
        return a, b

    def sizeHint(self):
        from PySide6.QtGui import QFontMetrics
        a, b = self._fonts()
        w = QFontMetrics(a).horizontalAdvance(self.head) + QFontMetrics(b).horizontalAdvance(self.body)
        return QSize(w + (104 if self.big else 64), self.height())

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _):
        from PySide6.QtGui import QFontMetrics
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        c = QColor(self.color)
        fill = QColor(c)
        fill.setAlpha(38)
        p.setPen(QPen(c, 1.6))
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), h / 2 - 2, h / 2 - 2)
        d = 14 if self.big else 9
        x = 28 if self.big else 15
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(QRectF(x, (h - d) / 2, d, d))
        a, b = self._fonts()
        x += d + (14 if self.big else 8)
        p.setFont(a)
        p.setPen(c)
        p.drawText(QRectF(x, 0, self.width(), h), Qt.AlignVCenter | Qt.AlignLeft, self.head)
        x += QFontMetrics(a).horizontalAdvance(self.head) + (18 if self.big else 7)
        p.setFont(b)
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(x, 0, self.width(), h), Qt.AlignVCenter | Qt.AlignLeft, self.body)


class Orb(QAbstractButton):
    """Grand bouton Démarrer/Arrêter. Onde du micro à gauche, onde de sortie à droite (niveaux réels)."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(206)
        self.setMinimumWidth(420)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.on = False
        self.a, self.b = (collections.deque([0.0] * 120, maxlen=120) for _ in range(2))
        self._ring: dict = {}

    def set(self, on, wave_in, wave_out):
        if on != self.on:
            self.on = on
            self.setAccessibleName("Arrêter" if on else "Démarrer")
            self.setToolTip("Arrêter" if on else "Démarrer")
            self.update()
        self.a.extend(wave_in)
        self.b.extend(wave_out)
        if wave_in or wave_out:
            self.update()

    def hitButton(self, pos):
        return (QPointF(pos) - QPointF(self.width() / 2, self.height() / 2)).manhattanLength() < 135

    def _disc(self, on, hover) -> QPixmap:
        key = (on, hover, self.devicePixelRatioF())
        if key in self._ring:
            return self._ring[key]
        n, k = 206, key[2]
        pm = QPixmap(int(n * k), int(n * k))
        pm.setDevicePixelRatio(k)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        c, r = QPointF(n / 2, n / 2), 82.0
        base, hi, lo = (ON, ON_HI, ON_LO) if on else (OFF, OFF_HI, OFF_LO)      # vert : actif, rouge : arrêté
        sw = QConicalGradient(c, 45)
        for t, col in ((0, hi), (0.3, "#FFFFFF"), (0.45, hi), (0.65, lo), (0.85, base), (1, hi)):
            sw.setColorAt(t, QColor(col).lighter(112) if hover else QColor(col))
        p.setBrush(Qt.NoBrush)
        for w, o in ((38, 0.05), (28, 0.08), (20, 0.12), (13, 0.2)):       # halo
            p.setOpacity(o * (1.15 if on else 0.8))
            p.setPen(QPen(sw, w))
            p.drawEllipse(c, r, r)
        p.setOpacity(1)
        g = QRadialGradient(c, r)
        g.setColorAt(0, QColor(14, 74, 36) if on else QColor(84, 18, 18))
        g.setColorAt(1, QColor(5, 6, 7))
        p.setBrush(g)
        p.setPen(QPen(sw, 6))
        p.drawEllipse(c, r, r)
        p.setPen(QPen(QColor(255, 255, 255, 170 if on else 60), 1.4))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c, r + 1, r + 1)
        ic = pixmap("micro", "#E9FFF1" if on else "#FFE6E6", 92, k, 1.35)
        p.drawPixmap(QPointF(n / 2 - 46, n / 2 - 46), ic)
        p.end()
        self._ring[key] = pm
        return pm

    def _wave(self, p, x0, x1, vals, col, col2):
        """Onde fuselée ; la valeur la plus récente est contre le bouton."""
        n, mid, w = 30, self.height() / 2, x1 - x0
        if w == 0:
            return
        chunk = list(vals)
        pts = [max(chunk[i * 4: i * 4 + 4]) for i in range(n)]
        line = QPainterPath(QPointF(x0, mid))
        line.cubicTo(x0 + w * 0.25, mid - 22, x0 + w * 0.3, mid + 14, x0 + w * 0.5, mid)
        line.lineTo(x1, mid)
        g = QLinearGradient(x0, 0, x1, 0)
        g.setColorAt(0, QColor(0, 0, 0, 0))
        g.setColorAt(0.45, QColor(col))
        g.setColorAt(1, QColor(col2))
        p.setPen(QPen(g, 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawPath(line)
        for i, v in enumerate(pts):
            f = (i + 0.5) / n
            x = x0 + w * (0.28 + 0.68 * f)
            shape = math.sin(math.pi * f) ** 0.7
            h = 2 + 62 * shape * min(1.0, v * 1.6) ** 0.6
            p.setPen(QPen(g, 2.4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x, mid - h), QPointF(x, mid + h))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.width() / 2
        span = min(c - 10, 360)
        cols = (ON_LO, ON_HI) if self.on else (OFF_LO, OFF)
        self._wave(p, c - span, c - 90, self.a, *cols)
        self._wave(p, c + span, c + 90, self.b, *cols)
        p.drawPixmap(QPointF(c - 103, self.height() / 2 - 103), self._disc(self.on, self.underMouse() or self.hasFocus()))

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()


class Toggle(QAbstractButton):
    def __init__(self, name):
        super().__init__()
        self.setCheckable(True)
        self.setAccessibleName(name)
        self.setFixedSize(70, 36)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        g = QLinearGradient(0, 0, r.width(), 0)
        on = self.isChecked()
        g.setColorAt(0, QColor(ON_LO if on else OFF_LO))
        g.setColorAt(1, QColor(ON if on else OFF))
        p.setPen(QPen(QColor("white") if self.hasFocus() else QColor(ON_HI if on else OFF_HI), 1.2))
        p.setBrush(g)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("white"))
        d = r.height() - 7
        p.drawEllipse(QRectF(r.right() - d - 4 if on else r.x() + 4, r.y() + 3.5, d, d))


class Gauge(QWidget):
    """Jauge en arc ; vide si la mesure n'est pas disponible."""

    def __init__(self, name, color=ON):
        super().__init__()
        self.name, self.color, self.frac, self.txt = name, color, None, "–"
        self.setMinimumSize(74, 98)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(name)

    def set(self, frac, txt, color=None):
        color = color or self.color
        if (frac, txt, color) != (self.frac, self.txt, self.color):
            self.frac, self.txt, self.color = frac, txt, color
            self.setToolTip(f"{self.name} : {txt}")
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        d = min(self.width(), self.height()) - 10
        r = QRectF((self.width() - d) / 2, 5, d, d)
        p.setPen(QPen(QColor(255, 255, 255, 34), 7, Qt.SolidLine, Qt.FlatCap))
        p.drawArc(r, 225 * 16, -270 * 16)
        if self.frac is not None:
            p.setPen(QPen(QColor(self.color), 7, Qt.SolidLine, Qt.FlatCap))
            p.drawArc(r, 225 * 16, -int(270 * 16 * max(0.0, min(1.0, self.frac))))
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(QColor(TEXT))
        p.drawText(r.adjusted(0, -16, 0, -16), Qt.AlignCenter, self.name)
        f.setPixelSize(15 if len(self.txt) < 6 else 10)
        f.setBold(True)
        p.setFont(f)
        p.drawText(r.adjusted(-6, 9, 6, 9), Qt.AlignCenter, self.txt)


class Avatar(QWidget):
    """Vignette de la voix : initiale sur dégradé (aucune photo n'est demandée ni stockée)."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(84, 84)
        self.name = ""

    def set(self, name):
        self.name = name
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor("#3A3D44" if self.name else "#24262A"))
        g.setColorAt(1, QColor("#121316"))
        p.setBrush(g)
        p.setPen(QPen(QColor("#8A8E97" if self.name else "#55585F"), 1.4))
        p.drawRoundedRect(r, 12, 12)
        if self.name:
            f = QFont(self.font())
            f.setPixelSize(40)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("white"))
            p.drawText(r, Qt.AlignCenter, self.name[0].upper())
        else:
            p.drawPixmap(QPointF(22, 22), pixmap("micro", DIM, 40, self.devicePixelRatioF()))


class ModeCard(QAbstractButton):
    def __init__(self, name, icon, tip):
        super().__init__()
        self.name, self.ic, self.sub = name, icon, ""
        self.setCheckable(True)
        self.setFixedHeight(74)
        self.setMinimumWidth(112)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name)
        self.setToolTip(tip)

    def set(self, sub):
        if sub != self.sub:
            self.sub = sub
            self.update()

    def paintEvent(self, _):
        from PySide6.QtGui import QFontMetrics
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on = self.isChecked()
        if on:
            g = QLinearGradient(0, 0, 0, r.height())
            g.setColorAt(0, QColor("#27C565"))
            g.setColorAt(1, QColor("#0F6F33"))
            p.setBrush(g)
        else:
            p.setBrush(QColor(90, 24, 24, 130) if self.underMouse() else QColor(40, 10, 11, 120))
        p.setPen(QPen(QColor("white") if self.hasFocus() else QColor(ON_HI) if on else QColor(239, 68, 68, 130), 1.3))
        p.drawRoundedRect(r, 11, 11)
        f = QFont(self.font())
        f.setPixelSize(15 if self.width() > 148 else 12)
        f.setBold(True)
        w = QFontMetrics(f).horizontalAdvance(self.name)
        while w + 42 > self.width() and f.pixelSize() > 10:       # fenêtre étroite
            f.setPixelSize(f.pixelSize() - 1)
            w = QFontMetrics(f).horizontalAdvance(self.name)
        x = (self.width() - w - 30) / 2
        p.drawPixmap(QPointF(x, 14), pixmap(self.ic, TEXT if on else OFF_HI, 22, self.devicePixelRatioF()))
        p.setFont(f)
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(x + 30, 12, w + 8, 26), Qt.AlignVCenter, self.name)
        f.setPixelSize(12)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor("#E4FFED" if on else DIM))
        p.drawText(QRectF(0, 42, self.width(), 20), Qt.AlignCenter, self.sub)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()


def pix(name, color=TEXT, size=22) -> QLabel:
    w = QLabel()
    w.setPixmap(pixmap(name, color, size))
    return w


def titled(card: Card, icon: str, text: str, extra="") -> Card:
    h = row(pix(icon), label(text, "cardtitle"), label(extra, "dim"))
    line = QFrame()
    line.setObjectName("sep")
    line.setFixedHeight(1)
    card.add(h, line)
    return card

