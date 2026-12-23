"""Fenêtre principale et contexte partagé entre les pages."""
from __future__ import annotations

import logging
import sys
import threading
import time

from PySide6.QtCore import QEasingCurve, QObject, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import APP_NAME, __version__, config, hardware, logs, models, paths
from ..engine.host import Client
from ..store import Store
from . import pages
from .hotkeys import Hotkeys
from .style import BAD, DIM, IMAGES, OK, QSS, WARN, icon
from .widgets import Pill, label, row

log = logging.getLogger("interface")


class Bridge(QObject):
    run = Signal(object)

    def __init__(self):
        super().__init__()
        self.run.connect(lambda f: f(), Qt.QueuedConnection)


def acrylic(hwnd: int) -> bool:
    """Flou acrylique de Windows derrière la fenêtre, et coins arrondis de Windows 11."""
    import ctypes
    from ctypes import wintypes

    class Accent(ctypes.Structure):
        _fields_ = [("state", ctypes.c_int), ("flags", ctypes.c_int), ("color", ctypes.c_uint), ("anim", ctypes.c_int)]

    class Data(ctypes.Structure):
        _fields_ = [("attr", ctypes.c_int), ("data", ctypes.c_void_p), ("size", ctypes.c_size_t)]
    try:
        corner = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(corner), 4)
        fn = ctypes.windll.user32.SetWindowCompositionAttribute
        fn.argtypes, fn.restype = (wintypes.HWND, ctypes.POINTER(Data)), wintypes.BOOL
        acc = Accent(4, 0, 0x30080A0C, 0)          # flou acrylique, légère teinte noire (AABBGGRR)
        return bool(fn(hwnd, ctypes.byref(Data(19, ctypes.cast(ctypes.pointer(acc), ctypes.c_void_p), ctypes.sizeof(acc)))))
    except (AttributeError, OSError):
        return False


class Shell(QWidget):
    """Fond « verre » de la fenêtre, peint une seule fois par taille, et bords de redimensionnement."""
    EDGE = 6
    OPACITY = 200        # sur 255 ; réglage unique de la transparence

    def __init__(self, win):
        super().__init__()
        self.win, self.cache = win, None
        self.setMouseTracking(True)

    def _background(self) -> QPixmap:
        k = self.devicePixelRatioF()
        w, h = self.width(), self.height()
        pm = QPixmap(int(w * k), int(h * k))
        pm.setDevicePixelRatio(k)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        rad = 0 if self.win.full else 8
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, w, h), rad, rad)
        p.setClipPath(clip)
        # sur verre dépoli le fond laisse passer le bureau flouté ; sinon il reste opaque
        a = self.OPACITY if self.win.glass else 255
        g = QLinearGradient(0, 0, w, h)
        for t, c in ((0, (22, 18, 10)), (0.4, (9, 8, 6)), (0.75, (14, 12, 8)), (1, (34, 26, 10))):
            g.setColorAt(t, QColor(*c, a))
        p.fillRect(0, 0, w, h, g)
        for x, y, r, c in ((0.97, 0.0, 0.45, (230, 170, 50, 42)), (0.08, 0.98, 0.3, (220, 160, 40, 38)),
                           (0.46, 0.3, 0.26, (240, 190, 80, 26))):
            q = QRadialGradient(QPointF(w * x, h * y), max(w, h) * r)
            q.setColorAt(0, QColor(*c))
            q.setColorAt(1, QColor(c[0], c[1], c[2], 0))
            p.fillRect(0, 0, w, h, q)
        for i in range(5):              # rubans discrets
            path = QPainterPath(QPointF(w * (0.42 + i * 0.05), 0))
            path.cubicTo(w * (0.62 + i * 0.06), h * 0.22, w * (0.52 + i * 0.05), h * 0.55, w * (0.9 + i * 0.05), h)
            p.setPen(QPen(QColor(230, 180, 70, 13 - i * 2), 46 - i * 6))
            p.drawPath(path)
        for i in range(9):              # onde décorative au bas du menu
            y = h - 120
            path = QPainterPath(QPointF(8, y + 22 - i * 1.5))
            path.cubicTo(80, y - 30 + i * 7, 120, y + 62 - i * 5, 236, y - 34 + i * 4)
            lg = QLinearGradient(8, 0, 236, 0)
            lg.setColorAt(0, QColor(200, 140, 30, 0))
            lg.setColorAt(0.5, QColor(255, 220, 130, 160 if i == 4 else 60))
            lg.setColorAt(1, QColor(200, 140, 30, 20))
            p.setPen(QPen(lg, 2.2 if i == 4 else 1))
            p.drawPath(path)
        lg = QLinearGradient(0, 0, w, 0)
        for t, al in ((0, 50), (0.5, 240), (1, 50)):
            lg.setColorAt(t, QColor(240, 195, 95, al))
        p.setPen(QPen(lg, 1.6))
        p.drawLine(QPointF(0, 70), QPointF(w, 70))
        p.setPen(QPen(QColor(217, 175, 80, 60), 1))
        p.drawLine(QPointF(246, 70), QPointF(246, h))
        p.setClipping(False)
        p.setPen(QPen(QColor(225, 185, 95, 170), 1.4))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(0.7, 0.7, w - 1.4, h - 1.4), rad, rad)
        p.end()
        return pm

    def paintEvent(self, e):
        key = (self.size(), self.devicePixelRatioF(), self.win.full, self.win.glass)
        if self.cache is None or self.cache[0] != key:
            self.cache = (key, self._background())
        p = QPainter(self)
        p.setClipRect(e.rect())
        p.drawPixmap(0, 0, self.cache[1])

    def _edges(self, pos):
        e = Qt.Edges()
        if self.win.full:
            return e
        if pos.x() < self.EDGE:
            e |= Qt.LeftEdge
        if pos.x() > self.width() - self.EDGE:
            e |= Qt.RightEdge
        if pos.y() < self.EDGE:
            e |= Qt.TopEdge
        if pos.y() > self.height() - self.EDGE:
            e |= Qt.BottomEdge
        return e

    def mouseMoveEvent(self, ev):
        e = self._edges(ev.position())
        diag = {Qt.LeftEdge | Qt.TopEdge: Qt.SizeFDiagCursor, Qt.RightEdge | Qt.BottomEdge: Qt.SizeFDiagCursor,
                Qt.RightEdge | Qt.TopEdge: Qt.SizeBDiagCursor, Qt.LeftEdge | Qt.BottomEdge: Qt.SizeBDiagCursor}
        cur = next((c for k, c in diag.items() if k == e), None)
        if cur is None:
            cur = (Qt.SizeHorCursor if e & (Qt.LeftEdge | Qt.RightEdge) else
                   Qt.SizeVerCursor if e & (Qt.TopEdge | Qt.BottomEdge) else Qt.ArrowCursor)
        self.setCursor(cur)

    def mousePressEvent(self, ev):
        e = self._edges(ev.position())
        if ev.button() == Qt.LeftButton and e:
            self.window().windowHandle().startSystemResize(e)


class TitleBar(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setFixedHeight(64)
        h = QHBoxLayout(self)
        h.setContentsMargins(34, 0, 12, 0)
        h.setSpacing(6)
        logo = QLabel()
        pm = QPixmap(str(IMAGES / "logo.png"))
        k = max(1.0, win.devicePixelRatioF()) * 2
        pm = pm.scaledToHeight(int(56 * k), Qt.SmoothTransformation)
        pm.setDevicePixelRatio(k)
        logo.setPixmap(pm)
        logo.setAccessibleName(APP_NAME)
        logo.setAttribute(Qt.WA_TransparentForMouseEvents)
        h.addWidget(logo)
        h.addSpacing(34)
        win.pill = Pill()
        h.addWidget(win.pill)
        h.addSpacing(12)
        win.msg = label("", "dim")
        h.addWidget(win.msg, 1)
        for name, ic, fn in (("Paramètres", "engrenage", win.open_settings), ("Réduire", "reduire", win.showMinimized),
                             ("Agrandir", "agrandir", win.toggle_full), ("Fermer", "fermer", win.close)):
            b = QPushButton()
            b.setObjectName("winclose" if ic == "fermer" else "winbtn")
            b.setIcon(icon(ic))
            b.setIconSize(QSize(21, 21))
            b.setToolTip(name)
            b.setAccessibleName(name)
            b.clicked.connect(lambda _=False, f=fn: f())
            h.addWidget(b)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and not self.win.full:
            self.window().windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, e):
        self.win.toggle_full()


class Window(QMainWindow):
    def __init__(self, client=None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(str(IMAGES / "icone.ico")))
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowSystemMenuHint | Qt.WindowMinMaxButtonsHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.full, self.normal, self.glass = False, None, False
        area = self.screen().availableGeometry()
        self.setMinimumSize(min(1180, area.width()), min(620, area.height()))
        self.resize(min(1440, int(area.width() * 0.95)), min(830, int(area.height() * 0.95)))
        self.move(area.center() - self.rect().center())
        self.store = Store()
        self.s = self.store.load()
        if self.s.profile_id and not self.store.profile(self.s.profile_id):
            self.s.profile_id = 0
        self.devices: dict = {}
        self.missing = False
        self.st: dict = {}
        self.restarts: list[float] = []
        self.bridge = Bridge()
        self.client = client or Client()
        self.hot = Hotkeys()
        self.hot.fired.connect(self.on_hotkey)
        self.hot.failed.connect(self.toast)
        self._build()
        self.push_timer = QTimer(self, singleShot=True, interval=60, timeout=self._push)
        self.save_timer = QTimer(self, singleShot=True, interval=600, timeout=lambda: self.store.save(self.s))
        self.poll_timer = QTimer(self, interval=33, timeout=self.poll)
        self.poll_timer.start()
        self.use_timer = QTimer(self, interval=1000, timeout=self.usage)
        self.use_timer.start()
        self._push()
        self.load_devices()
        self.reload()
        self.bind_hotkeys()

    def _build(self):
        root = Shell(self)
        v = QVBoxLayout(root)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(6)
        v.addWidget(TitleBar(self))
        h = QHBoxLayout()
        h.setSpacing(6)
        v.addLayout(h, 1)
        side = QVBoxLayout()
        side.setContentsMargins(10, 8, 10, 10)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setAccessibleName("Navigation")
        self.nav.setFixedWidth(214)
        self.nav.setIconSize(QSize(23, 23))
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for P in pages.PAGES:
            it = QListWidgetItem(icon(P.icon), "  " + P.title)
            it.setSizeHint(QSize(200, 44))
            self.nav.addItem(it)
        side.addWidget(self.nav, 1)
        self.ready_dot, self.ready = label("●"), label("")
        self.ready.setStyleSheet("font-size:14px")
        ready = row(self.ready_dot, self.ready)
        ready.setContentsMargins(16, 0, 0, 8)
        side.addLayout(ready)
        h.addLayout(side)
        self.stack = QStackedWidget()
        self.pages = [P(self) for P in pages.PAGES]
        for p in self.pages:
            self.stack.addWidget(p)
        h.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.nav.currentRowChanged.connect(self.show_page)
        self.nav.setCurrentRow(0)

    # -- fenêtre sans bordure -------------------------------------------------
    def toggle_full(self):
        """Agrandit à la zone de travail : la barre des tâches reste visible."""
        if self.full:
            self.full = False
            self.setGeometry(self.normal)
        else:
            self.normal, self.full = self.geometry(), True
            self.setGeometry(self.screen().availableGeometry())

    def open_settings(self):
        self.nav.setCurrentRow(next(i for i, p in enumerate(self.pages) if isinstance(p, pages.SettingsPage)))

    def showEvent(self, e):
        super().showEvent(e)
        if sys.platform == "win32":
            self.glass = acrylic(int(self.winId()))
            log.info("Verre dépoli : %s", "actif" if self.glass else "indisponible, fond opaque")
            self.centralWidget().update()

    def show_page(self, i):
        p = self.pages[i]
        p.refresh()
        self.stack.setCurrentIndex(i)
        self.pill.setVisible(i != 0)          # l'accueil a son propre bandeau
        fx = QGraphicsOpacityEffect(p)
        p.setGraphicsEffect(fx)
        a = QPropertyAnimation(fx, b"opacity", p, duration=130, startValue=0.3, endValue=1.0)
        a.setEasingCurve(QEasingCurve.OutCubic)
        a.finished.connect(lambda: p.setGraphicsEffect(None))      # aucun coût hors transition
        a.start(QPropertyAnimation.DeleteWhenStopped)

    # -- services pour les pages --------------------------------------------
    def call(self, name, ok=None, fail=None, **kw):
        self.client.call(name, ok, fail, **kw)

    def ui(self, fn): self.bridge.run.emit(fn)

    def background(self, work, done=None, fail=None):
        """Exécute `work` hors du fil graphique puis `done(résultat)` dans l'interface."""
        def run():
            try:
                r = work()
            except Exception as e:
                log.exception("Tâche de fond")
                msg = str(e)
                self.ui(lambda: (fail or self.toast)(msg))
            else:
                if done:
                    self.ui(lambda: done(r))
        threading.Thread(target=run, daemon=True).start()

    def guard(self, fn):
        try:
            return fn()
        except Exception as e:
            log.exception("Action refusée")
            QMessageBox.warning(self, APP_NAME, str(e))

    def toast(self, text):
        self.msg.setText(text)
        QTimer.singleShot(6000, lambda: self.msg.text() == text and self.msg.setText(""))

    def folder(self, pid): return self.store.folder(pid)
    def profile(self): return self.store.profile(self.s.profile_id) if self.s.profile_id else None

    def push(self):
        """Applique et sauvegarde les réglages, en regroupant les mouvements de curseur."""
        if not self.push_timer.isActive():
            self.push_timer.start()
        self.save_timer.start()

    def _push(self):
        self.call("configure", settings=config.to_dict(self.s), profile=self.profile())

    def reload(self):
        self.missing = bool(models.missing(False))
        for p in self.pages:
            p.refresh()
        self._push()

    def select_profile(self, pid):
        self.s.profile_id = pid or 0
        if p := self.profile():
            self.s.voice.pitch, self.s.voice.formant = p["pitch"], p["formant"]
        self.store.save(self.s)
        self.reload()

    def set_mode(self, mode):
        self.s.mode = mode
        self.push()
        for p in self.pages:
            if isinstance(p, (pages.Dashboard, pages.Live, pages.Perf)):
                p.refresh()

    def pick_device(self, kind, dev):
        setattr(self.s.routing, kind, dev)
        self.push()
        for p in self.pages:
            if isinstance(p, (pages.Dashboard, pages.RoutingPage)):
                p.refresh()

    def preview_active(self):
        if p := self.profile():
            next(x for x in self.pages if isinstance(x, pages.Library)).preview(p)

    def toggle(self):
        if self.st.get("running"):
            return self.call("stop")
        create = next(p for p in self.pages if isinstance(p, pages.Create))
        if create.proc:
            return self.toast("Un entraînement est en cours : arrêtez-le d'abord.")
        self._push()
        self.call("start")

    def toggle_bypass(self): self.call("bypass", on=not self.st.get("bypass"))
    def toggle_mute(self): self.call("mute", on=not self.st.get("muted"))
    def play(self, s):
        if not self.st.get("running"):
            return self.toast("Démarrez d'abord l'audio.")
        self.call("play", path=s["path"], gain=s["gain"])

    def load_devices(self, rescan=False):
        def ok(d):
            self.devices = d
            r = self.s.routing
            if not r.output and d.get("cable"):
                r.output = d["cable"]          # premier démarrage : câble virtuel choisi d'office
                self.push()
            for p in self.pages:
                if isinstance(p, (pages.Dashboard, pages.RoutingPage)):
                    p.refresh()
        self.call("refresh" if rescan else "devices", ok)

    # -- raccourcis ---------------------------------------------------------
    def bind_hotkeys(self):
        m = {k: v for k, v in self.s.hotkeys.items() if v}
        m.update({f"son:{s['id']}": s["hotkey"] for s in self.store.sounds() if s["hotkey"]})
        self.hot.set(m)

    def on_hotkey(self, a):
        if a.startswith("son:"):
            s = next((x for x in self.store.sounds() if x["id"] == int(a[4:])), None)
            if s:
                self.play(s)
        elif a == "next_profile":
            ids = [p["id"] for p in self.store.profiles() if p["model"]]
            if ids:
                i = ids.index(self.s.profile_id) + 1 if self.s.profile_id in ids else 0
                self.select_profile(ids[i % len(ids)])
        else:
            {"bypass": self.toggle_bypass, "mute": self.toggle_mute, "start_stop": self.toggle,
             "stop_sounds": lambda: self.call("stop_sounds")}[a]()

    # -- état ---------------------------------------------------------------
    def poll(self):
        for m in self.client.poll():
            if m[0] == "status":
                self.st = m[1]
                for i, p in enumerate(self.pages):
                    if i == self.stack.currentIndex() or isinstance(p, pages.Diagnostics):
                        p.on_status(m[1])
                self._pill(m[1])
            elif m[0] == "progress":
                next(p for p in self.pages if isinstance(p, pages.Perf)).on_progress(m[1])
            elif m[0] in ("error", "fatal"):
                self.toast(m[1])
        if self.client.dead():
            self._revive()

    def _revive(self):
        """Le moteur s'est arrêté brutalement (pilote, CUDA) : relance, 3 fois par minute au plus."""
        now = time.monotonic()
        self.restarts = [t for t in self.restarts if now - t < 60]
        if len(self.restarts) >= 3:
            self.poll_timer.stop()
            QMessageBox.critical(self, APP_NAME, "Le moteur audio s'arrête de façon répétée. "
                                 "Consultez Diagnostics, puis relancez l'application.")
            return
        self.restarts.append(now)
        log.error("Moteur arrêté (code %s), relance", self.client.proc.exitcode)
        was = self.st.get("running")
        self.st = {}
        self.client.callbacks.clear()
        self.client.spawn()
        self._push()
        self.load_devices()
        if was:
            self.call("start")
        self.toast("Le moteur audio a été relancé.")

    def _pill(self, st):
        if not st["running"]:
            t = "ARRÊTÉ", "Conversion inactive", DIM
        elif "perdu" in st["state"]:
            t = "ERREUR", st["state"].capitalize(), BAD
        elif st["muted"]:
            t = "MUET", "Micro coupé", WARN
        elif st["converting"]:
            t = "LIVE", "Conversion active", OK
        elif st["bypass"] or not self.s.profile_id:
            t = "DIRECT", "Voix réelle transmise", WARN
        else:
            t = "ATTENTE", "Voix en chargement, sortie muette", WARN
        self.pill.set(*t)
        self.pages[0].pill.set(*t)
        # état général, bas du menu
        if st["error"]:
            r = "Voir Diagnostics", BAD
        elif st["loading"]:
            r = "Chargement de la voix…", WARN
        elif self.missing:
            r = "Modèles à télécharger", WARN
        elif not self.devices.get("inputs"):
            r = "Aucun microphone", WARN
        else:
            r = "Système prêt", OK
        if self.ready.text() != r[0]:
            self.ready.setText(r[0])
            self.ready_dot.setStyleSheet(f"color:{r[1]};font-size:17px")

    def usage(self):
        if self.stack.currentIndex() == 0 and not self.isMinimized():
            self.background(hardware.usage, self.pages[0].on_usage)

    def update_shortcuts(self):
        """Après une mise à jour, donne le logo aux raccourcis déjà présents (une fois par version)."""
        script = paths.ROOT / "scripts" / "raccourci.ps1"
        mark = paths.data_dir() / "raccourcis.txt"
        if sys.platform != "win32" or not script.exists() or not (paths.ROOT / "NeuralVoiceStudio.exe").exists():
            return
        if mark.exists() and mark.read_text("utf-8") == __version__:
            return

        def work():
            import subprocess
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                            "-MajSeulement"], check=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
            mark.write_text(__version__, "utf-8")
        self.background(work, None, lambda e: None)

    # -- assistant ----------------------------------------------------------
    def wizard(self):
        d = QDialog(self)
        d.setWindowTitle("Configuration initiale")
        d.setMinimumWidth(560)
        v = QVBoxLayout(d)
        v.setSpacing(12)
        h = hardware.describe()
        cable = self.devices.get("cable")
        miss = models.missing()
        steps = (
            (bool(h["gpu"]), f"Carte graphique : {h['gpu']} ({h['vram_go']} Go)" if h["gpu"] else
             "Aucune carte NVIDIA détectée : la conversion en temps réel ne sera pas possible."),
            (not miss, "Modèles IA installés" if not miss else "Modèles IA à télécharger : Paramètres > Télécharger"),
            (bool(self.devices.get("inputs")), "Microphone détecté" if self.devices.get("inputs") else "Aucun microphone détecté"),
            (bool(cable), "Micro virtuel prêt" if cable else "Micro virtuel absent : Routage audio > Page officielle VB-CABLE"),
            (any(p["model"] for p in self.store.profiles()), "Créez ou importez une voix, puis Démarrer"))
        for ok, t in steps:
            mark = label("✓" if ok else "○")
            mark.setStyleSheet(f"color:{OK if ok else WARN};font-size:18px")
            v.addLayout(row(mark, label(t)))
        b = QDialogButtonBox(QDialogButtonBox.Close)
        b.button(QDialogButtonBox.Close).setText("Fermer")
        b.rejected.connect(d.reject)
        v.addWidget(b)
        d.exec()
        self.s.wizard_done = True
        self.push()

    def closeEvent(self, e):
        create = next(p for p in self.pages if isinstance(p, pages.Create))
        if create.proc:
            if QMessageBox.question(self, APP_NAME, "Un entraînement est en cours. Quitter l'interrompt ; il reprendra "
                                    "à la dernière sauvegarde. Quitter ?") != QMessageBox.Yes:
                return e.ignore()
            create.proc.finished.disconnect()
            create.proc.kill()
            create.proc.waitForFinished(3000)
        self.poll_timer.stop()
        self.use_timer.stop()
        self.store.save(self.s)
        self.hot.stop()
        self.client.close()
        e.accept()


def main() -> int:
    logs.setup("interface")
    if sys.platform == "win32":          # icône propre dans la barre des tâches
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("NeuralVoiceStudio.AI")
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(str(IMAGES / "icone.ico")))
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    w = Window()
    w.show()
    w.update_shortcuts()
    if not w.s.wizard_done:
        QTimer.singleShot(2500, w.wizard)
    return app.exec()
