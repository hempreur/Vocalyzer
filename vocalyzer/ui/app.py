"""Fenêtre principale et contexte partagé entre les pages."""
from __future__ import annotations

import logging
import sys
import threading
import time

from PySide6.QtCore import QEasingCurve, QObject, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFrame, QGraphicsOpacityEffect, QHBoxLayout,
                               QListWidget, QMainWindow, QMessageBox, QStackedWidget, QVBoxLayout, QWidget)

from .. import APP_NAME, config, hardware, logs, models
from ..engine.host import Client
from ..store import Store
from . import pages
from .hotkeys import Hotkeys
from .widgets import BAD, DIM, OK, QSS, VIOLET, WARN, label, row

log = logging.getLogger("interface")


class Bridge(QObject):
    run = Signal(object)

    def __init__(self):
        super().__init__()
        self.run.connect(lambda f: f(), Qt.QueuedConnection)


class Window(QMainWindow):
    def __init__(self, client=None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1180, 800)
        self.setMinimumSize(900, 600)
        self.store = Store()
        self.s = self.store.load()
        if self.s.profile_id and not self.store.profile(self.s.profile_id):
            self.s.profile_id = 0
        self.devices: dict = {}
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
        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(222)
        v = QVBoxLayout(side)
        v.setContentsMargins(12, 18, 12, 12)
        v.addWidget(label("Neural Voice Studio", "brand"))
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setAccessibleName("Navigation")
        self.nav.addItems([p.title for p in pages.PAGES])
        v.addWidget(self.nav)
        h.addWidget(side)
        right = QVBoxLayout()
        right.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("bar")
        b = QHBoxLayout(bar)
        b.setContentsMargins(26, 10, 26, 10)
        self.pill, self.msg = label(""), label("", "dim")
        b.addWidget(self.pill)
        b.addStretch()
        b.addWidget(self.msg)
        right.addWidget(bar)
        self.stack = QStackedWidget()
        self.pages = [P(self) for P in pages.PAGES]
        for p in self.pages:
            self.stack.addWidget(p)
        right.addWidget(self.stack)
        h.addLayout(right, 1)
        self.setCentralWidget(root)
        self.nav.currentRowChanged.connect(self.show_page)
        self.nav.setCurrentRow(0)

    def show_page(self, i):
        p = self.pages[i]
        p.refresh()
        self.stack.setCurrentIndex(i)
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
            if isinstance(p, (pages.Live, pages.Perf)):
                p.refresh()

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
                if isinstance(p, pages.RoutingPage):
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
            t, c = "ARRÊTÉ", DIM
        elif "perdu" in st["state"]:
            t, c = st["state"].upper(), BAD
        elif st["muted"]:
            t, c = "MICRO COUPÉ", WARN
        elif st["converting"]:
            t, c = f"CONVERSION ACTIVE · {st['voice']}", VIOLET
        elif st["bypass"] or not self.s.profile_id:
            t, c = "VOIX RÉELLE", OK
        else:
            t, c = "VOIX EN ATTENTE (sortie muette)", WARN
        if self.pill.text() != t:
            self.pill.setText(t)
            r, g, b = (int(c[i: i + 2], 16) for i in (1, 3, 5))
            self.pill.setStyleSheet(f"color:white;background:rgba({r},{g},{b},70);border:1px solid {c};border-radius:11px;"
                                    "padding:4px 12px;font-weight:600;")

    def usage(self):
        if self.stack.currentIndex() == 0 and not self.isMinimized():
            self.background(hardware.usage, self.pages[0].on_usage)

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
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    w = Window()
    w.show()
    if not w.s.wizard_done:
        QTimer.singleShot(2500, w.wizard)
    return app.exec()
