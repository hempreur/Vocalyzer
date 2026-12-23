"""Les dix pages de l'application."""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QInputDialog, QKeySequenceEdit, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPlainTextEdit, QProgressBar, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from .. import __version__, hardware, models, paths
from ..audio import files, quality
from ..config import CUSTOM, MODES, Engine
from .style import BLUE, OFF, OK, ON, TEXT, VIOLET, WARN, icon
from .widgets import (Avatar, Bind, Card, Gauge, Meter, ModeCard, Orb, Page, Param, Pill, Stat, Toggle, Waveform, button,
                      label, pix, row, titled)

CABLE_URL = "https://vb-audio.com/Cable/"


def play_wav(path: str) -> str:
    """Lecture simple d'un WAV 16 bits (module winsound de Windows)."""
    if sys.platform != "win32":
        return "La préécoute sonore n'est disponible que sous Windows."
    import winsound
    winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
    return ""


def folder(p: Path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))


class Consent(QDialog):
    TYPES = ("C'est ma propre voix", "Voix synthétique dont j'ai le droit d'usage",
             "J'ai l'autorisation explicite de la personne")

    def __init__(self, parent, name="", ask_name=True):
        super().__init__(parent)
        self.setWindowTitle("Droit d'utilisation de la voix")
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        self.name = QLineEdit(name)
        self.name.setPlaceholderText("Nom de la voix")
        if ask_name:
            v.addWidget(self.name)
        v.addWidget(label("Imiter la voix d'une personne sans son accord peut être illégal. "
                          "Indiquez l'origine de cette voix :", "", True))
        self.kind = QComboBox()
        self.kind.addItems(self.TYPES)
        v.addWidget(self.kind)
        self.ok = QCheckBox("Je confirme avoir le droit d'utiliser cette voix")
        v.addWidget(self.ok)
        b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        b.button(QDialogButtonBox.Ok).setText("Continuer")
        b.button(QDialogButtonBox.Cancel).setText("Annuler")
        b.button(QDialogButtonBox.Ok).setEnabled(False)
        self.ok.toggled.connect(b.button(QDialogButtonBox.Ok).setEnabled)
        b.accepted.connect(self.accept)
        b.rejected.connect(self.reject)
        v.addWidget(b)

    def text(self):
        return f"{self.kind.currentText()} – confirmé le {time.strftime('%d/%m/%Y %H:%M')}"


class VoicePicker(QComboBox):
    """Sélecteur synchronisé avec le profil actif."""
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setMinimumWidth(220)
        self.setAccessibleName("Voix active")
        self.activated.connect(lambda: ctx.select_profile(self.currentData()))

    def reload(self):
        self.clear()
        self.addItem("Aucune (effets seuls, voix réelle)", 0)
        for p in self.ctx.store.profiles():
            if p["model"]:
                self.addItem(p["name"], p["id"])
        self.setCurrentIndex(max(0, self.findData(self.ctx.s.profile_id)))


def attente(eng) -> int:
    """Son attendu par le moteur, hors calcul et pilotes (ms)."""
    return (eng.block + eng.crossfade + 1 + eng.lookahead) * 10 + round(eng.safety_ms)


class Dashboard(Page):
    title = "Accueil"
    icon = "accueil"
    header = False
    CARDS = (("ULTRA LOW LATENCY", "Ultra Rapide", "eclair", "ULTRA LOW LATENCY : priorité à la rapidité"),
             ("BALANCED", "Équilibré", "reglages", "BALANCED : compromis entre qualité et rapidité"),
             ("ULTRA QUALITY", "Haute Qualité", "diamant", "ULTRA QUALITY : priorité au naturel de la voix"),
             (CUSTOM, "Personnalisé", "perso", "CUSTOM : réglages de la page Performances"))

    def build(self):
        self.v.setContentsMargins(14, 12, 14, 14)
        self.v.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(16)
        self.v.addLayout(top, 1)
        mid = QVBoxLayout()
        mid.setSpacing(10)
        mid.addStretch(1)
        top.addLayout(mid, 1)
        sep = QFrame()
        sep.setObjectName("sep")
        sep.setFixedWidth(1)
        top.addWidget(sep)
        side = QVBoxLayout()
        side.setSpacing(12)
        top.addLayout(side)

        self.pill = Pill(big=True)
        mid.addWidget(self.pill, 0, Qt.AlignHCenter)
        self.orb = Orb()
        self.orb.clicked.connect(self.ctx.toggle)
        mid.addWidget(self.orb)
        t = label("Conversion vocale en direct", "title")
        self.sw = Toggle("Conversion vocale en direct")
        self.sw.setToolTip("Démarrer ou arrêter")
        self.sw.clicked.connect(self._switch)
        h = QHBoxLayout()
        h.setSpacing(20)
        h.addStretch()
        h.addWidget(t)
        h.addWidget(self.sw)
        h.addStretch()
        mid.addLayout(h)
        self.hint = label("", "dim", True)
        self.hint.setAlignment(Qt.AlignCenter)
        mid.addWidget(self.hint)
        mid.addStretch(1)

        c = Card()
        self.face, self.voice = Avatar(), VoicePicker(self.ctx)
        self.voice.setObjectName("voix")
        self.sub = label("", "dim")
        self.pre = button("  Préécoute", self.ctx.preview_active, tip="Convertit un fichier parlé avec la voix active")
        self.pre.setObjectName("neon")
        self.pre.setIcon(icon("onde"))
        vv = QVBoxLayout()
        vv.setSpacing(3)
        vv.addWidget(label("Voix active", "cardtitle"))
        vv.addWidget(self.voice)
        vv.addWidget(self.sub)
        h = QHBoxLayout()
        h.setSpacing(16)
        h.addWidget(self.face)
        h.addLayout(vv, 1)
        h.addWidget(self.pre)
        c.add(h)
        c.v.setContentsMargins(14, 10, 16, 10)
        mid.addWidget(c)

        h = QHBoxLayout()
        h.setSpacing(12)
        self.modes = {}
        for mode, name, ic, tip in self.CARDS:
            b = self.modes[mode] = ModeCard(name, ic, tip)
            b.clicked.connect(lambda _=False, m=mode: (self.ctx.set_mode(m), self._modes()))
            h.addWidget(b)
        mid.addLayout(h)
        mid.addStretch(1)

        c = titled(Card(), "micro", "Niveaux audio")
        self.mi, self.mo = Meter(), Meter()
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        for i, (ic, n, m) in enumerate((("micro", "Entrée Micro", self.mi), ("haut-parleur", "Sortie (Voix modifiée)", self.mo))):
            g.addWidget(pix(ic, TEXT, 28), i * 2, 0, 2, 1)
            g.addWidget(label(n), i * 2, 1)
            g.addWidget(m, i * 2 + 1, 1)
        g.setColumnStretch(1, 1)
        c.add(g)
        self.side = [c]
        side.addWidget(c)

        c = titled(Card(), "ecran", "Performances", "(en direct)")
        self.side.append(c)
        self.ga = {"gpu": Gauge("GPU", ON), "cpu": Gauge("CPU", OFF), "vram": Gauge("VRAM", VIOLET), "ram": Gauge("RAM", BLUE)}
        h = QHBoxLayout()
        h.setSpacing(4)
        for w in self.ga.values():
            h.addWidget(w)
        c.add(h)
        box = Card()
        self.lat = label("–", "value")
        h = QHBoxLayout()
        h.addStretch()
        h.addWidget(pix("chrono", ON, 34))
        h.addSpacing(8)
        lv = QVBoxLayout()
        lv.setSpacing(0)
        lv.addWidget(label("Latence mesurée"), 0, Qt.AlignHCenter)
        lv.addWidget(self.lat, 0, Qt.AlignHCenter)
        h.addLayout(lv)
        h.addStretch()
        box.add(h)
        box.v.setContentsMargins(10, 7, 10, 7)
        box.setToolTip("Du son capté par le micro à sa sortie vers le câble virtuel, d'après les horodatages du pilote audio.")
        c.add(box)
        self.st = {"inf": Stat("Calcul IA", "Durée médiane de calcul par bloc."), "lost": Stat("Blocs perdus", "Blocs jetés car le calcul était en retard."),
                   "cut": Stat("Coupures", "Coupures de sortie : la réserve de son s'est vidée.")}
        h = QHBoxLayout()
        for w in self.st.values():
            h.addWidget(w)
        self.model = label("", "dim", True)
        c.add(h, self.model)
        side.addWidget(c)
        side.addStretch()

        c = Card()
        c.v.setContentsMargins(18, 9, 18, 11)
        h = QHBoxLayout()
        h.setSpacing(14)
        self.dev = {}
        for k, ic, n in (("input", "micro", "Microphone (Entrée)"), ("output", "haut-parleur", "Sortie (Micro virtuel)")):
            if k == "output":
                h.addWidget(pix("echange", TEXT, 34))
            h.addWidget(pix(ic, TEXT, 34))
            vv = QVBoxLayout()
            vv.setSpacing(4)
            w = self.dev[k] = QComboBox()
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumWidth(170)
            w.setAccessibleName(n)
            w.activated.connect(lambda _=0, k=k: self.ctx.pick_device(k, self.dev[k].currentData()))
            vv.addWidget(label(n))
            vv.addWidget(w)
            h.addLayout(vv, 1)
        h.addSpacing(8)
        self.link_ic, self.mic = pix("valide", OK, 26), label("")
        h.addWidget(self.link_ic)
        h.addWidget(self.mic)
        c.add(h)
        self.v.addWidget(c)
        self.p50 = None

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = 396 if self.width() >= 1050 else 340
        for c in self.side:
            c.setFixedWidth(w)
        self.voice.setMinimumWidth(220 if self.width() >= 1050 else 140)

    def _switch(self):
        self.sw.setChecked(not self.sw.isChecked())      # l'état affiché vient toujours du moteur
        self.ctx.toggle()

    def _modes(self):
        for m, b in self.modes.items():
            e = self.ctx.s.custom if m == CUSTOM else MODES[m]
            b.setChecked(m == self.ctx.s.mode)
            b.set(f"≈ {round((attente(e) + self.p50) / 10) * 10} ms" if self.p50 else f"{attente(e)} ms + calcul")

    def refresh(self):
        self.voice.reload()
        p = self.ctx.profile()
        self.face.set(p["name"] if p else "")
        self.sub.setText("Modèle : RVC" if p else "Votre voix réelle, avec les effets du Studio")
        self.pre.setEnabled(bool(p and p["model"]))
        miss = models.missing(False)
        self.hint.setText("Modèles IA non téléchargés : ouvrez Paramètres." if miss else
                          "" if self.voice.count() > 1 else "Aucune voix prête : créez-en une dans « Création de voix ».")
        self.hint.setVisible(bool(self.hint.text()))
        for k, w in self.dev.items():
            fill_devices(self.ctx, w, k)
        t, col, ic = {"ok": ("Connecté", OK, "valide"), "autre": ("Sortie sans\nmicro virtuel", WARN, "diagnostic"),
                      "absent": ("Micro virtuel\nnon installé", WARN, "diagnostic")}[cable_state(self.ctx)]
        self.mic.setText(t)
        self.mic.setStyleSheet(f"color:{col};font-size:14px;font-weight:700")
        self.link_ic.setPixmap(icon(ic, col, 26).pixmap(26, 26))
        self._modes()

    def on_status(self, st):
        run = st["running"]
        self.sw.setChecked(run)
        self.orb.set(run, st["wave_in"], st["wave_out"])
        self.mi.set(st["in_db"] if run else -60)
        self.mo.set(st["out_db"] if run else -60)
        lat = st["latency_ms"]
        self.lat.setText(f"{lat:.0f} ms" if lat else "–")
        self.lat.setStyleSheet(f"color:{ON if lat else TEXT};font-size:24px;font-weight:700")
        self.st["inf"].set(f"{st['infer_p50']:.0f} ms" if st["infer_p50"] else "–")
        self.st["lost"].set(st["dropped"], WARN if st["dropped"] > 6 else TEXT)
        self.st["cut"].set(st["underruns"], WARN if st["underruns"] > 2 else TEXT)
        self.model.setText(f"Modèle actif : {st['voice'] or 'aucun'}   ·   {st['device'] or 'IA non chargée'}")
        if st["infer_p50"] and (self.p50 is None or abs(self.p50 - st["infer_p50"]) > 8):
            self.p50 = st["infer_p50"]
            self._modes()

    def on_usage(self, u):
        def g(k, frac, txt):
            self.ga[k].set(frac, txt)
        g("gpu", None if u["gpu"] is None else u["gpu"] / 100, "–" if u["gpu"] is None else f"{u['gpu']}%")
        g("cpu", u["cpu"] / 100, f"{u['cpu']:.0f}%")
        g("vram", None if u["vram"] is None else u["vram"] / u["vram_total"],
          "–" if u["vram"] is None else f"{u['vram']:.1f} / {u['vram_total']:.0f} Go")
        r = u["ram"] / u["ram_total"]
        self.ga["ram"].set(r, f"{u['ram']:.1f} / {u['ram_total']:.0f} Go")


def fill_devices(ctx, w, k):
    w.clear()
    w.addItem("Périphérique par défaut", "")
    for x in ctx.devices.get("inputs" if k in ("input", "aux") else "outputs", []):
        w.addItem(x["name"], x["id"])
    cur = getattr(ctx.s.routing, k)
    if cur and w.findData(cur) < 0:
        w.addItem(cur.partition("|")[2] + " (absent)", cur)
    w.setCurrentIndex(max(0, w.findData(cur)))


def cable_state(ctx) -> str:
    d = ctx.devices
    if not d.get("cable"):
        return "absent"
    out = ctx.s.routing.output
    return "ok" if any(x["id"] == out and x["virtual"] for x in d.get("outputs", [])) else "autre"


class Live(Page):
    title = "Conversion en direct"
    icon = "onde"

    def build(self):
        c = Card()
        self.voice = VoicePicker(self.ctx)
        self.go = button("Démarrer", self.ctx.toggle, True)
        self.byp = button("Couper la conversion", self.ctx.toggle_bypass,
                          tip="Votre voix réelle passe immédiatement, sans IA.")
        self.byp.setCheckable(True)
        self.mute = button("Couper le micro", self.ctx.toggle_mute)
        self.mute.setCheckable(True)
        self.rec = button("Enregistrer", self.record)
        c.add(row(label("Voix"), self.voice, self.go), row(self.byp, self.mute, self.rec))
        self.info = label("", "dim", True)
        c.add(self.info)
        self.v.addWidget(c)
        c = Card()
        self.wo, self.mo = Waveform(ON, 110), Meter()
        c.add(self.wo, self.mo)
        self.v.addWidget(c)
        self.b = Bind(self.ctx, lambda: self.ctx.s.voice)
        a = Card("Voix")
        a.add(self.b.param("pitch", "Transposition", -24, 24, 1, "demi-tons",
                           "Homme vers femme : environ +12. Femme vers homme : environ -12."),
              self.b.param("formant", "Formants", -6, 6, 0.5, "demi-tons", "Taille apparente du conduit vocal."),
              self.b.param("envelope", "Suivi du volume", 0, 1, 0.05, "",
                           "1 : reproduit fidèlement vos variations de volume."),
              self.b.check("idle_skip", "Mettre l'IA au repos pendant les silences",
                           "Économise le GPU. Peut couper des chuchotements ou des débuts de mots."))
        m = Card("Mode de performances")
        self.mode = QComboBox()
        self.mode.addItems([*MODES, CUSTOM])
        self.mode.activated.connect(lambda: self.ctx.set_mode(self.mode.currentText()))
        self.desc = label("", "dim", True)
        m.add(self.mode, self.desc)
        self.columns(a, m)

    def refresh(self):
        self.voice.reload()
        self.b.load()
        self.mode.setCurrentText(self.ctx.s.mode)
        e = self.ctx.s.engine()
        self.desc.setText(f"Blocs de {e.block * 10} ms, contexte {e.context / 100:.1f} s, fondu {e.crossfade * 10} ms."
                          .replace(".", ",", 1) + "\nLes réglages CUSTOM se trouvent dans Performances.")

    def record(self):
        def done(p):
            if p:
                self.ctx.toast(f"Enregistré : {Path(p).name}")
        self.ctx.call("record", done, on=self.rec.text() == "Enregistrer")

    def on_status(self, st):
        self.go.setText("Arrêter" if st["running"] else "Démarrer")
        if self.go.property("arret") != st["running"]:          # vert pour démarrer, rouge pour arrêter
            self.go.setProperty("arret", st["running"])
            self.go.style().polish(self.go)
        self.byp.setChecked(st["bypass"])
        self.mute.setChecked(st["muted"])
        self.rec.setText("Arrêter l'enregistrement" if st["recording"] else "Enregistrer")
        self.wo.push(st["wave_out"])
        self.mo.set(st["out_db"] if st["running"] else -60)
        self.info.setText(st["record_error"] or st["error"] or st["loading"] or
                          (f"Latence mesurée : {st['latency_ms']:.0f} ms   ·   parole {'détectée' if st['speech'] else 'absente'}"
                           if st["latency_ms"] else st["state"].capitalize()))


class Library(Page):
    title = "Bibliothèque de voix"
    icon = "voix"

    def build(self):
        self.list = QListWidget()
        self.list.setMinimumHeight(260)
        self.list.currentItemChanged.connect(lambda *_: self.show_one())
        self.v.addWidget(self.list)
        self.v.addLayout(row(button("Activer", self.activate, True), button("Préécouter…", self.preview),
                             button("Renommer", self.rename), button("Exporter…", self.export),
                             button("Supprimer", self.delete)))
        self.v.addLayout(row(button("Importer un profil…", self.imp),
                             button("Importer une voix RVC (.pth)…", self.imp_rvc)))
        c = Card("Réglages propres à cette voix", "Appliqués à chaque activation.")
        self.p = Param("Transposition", -24, 24, 1, "demi-tons")
        self.f = Param("Formants", -6, 6, 0.5, "demi-tons")
        self.p.changed.connect(lambda v: self.save(pitch=v))
        self.f.changed.connect(lambda v: self.save(formant=v))
        self.detail = label("", "dim", True)
        c.add(self.p, self.f, self.detail)
        self.v.addWidget(c)

    def refresh(self):
        keep = self.current() or self.ctx.s.profile_id
        self.list.clear()
        for p in self.ctx.store.profiles():
            on = "   ● active" if p["id"] == self.ctx.s.profile_id else ""
            it = QListWidgetItem(p["name"] + ("" if p["model"] else "   (à entraîner)") + on)
            it.setData(Qt.UserRole, p["id"])
            self.list.addItem(it)
            if p["id"] == keep:
                self.list.setCurrentItem(it)
        self.show_one()

    def current(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else 0

    def one(self):
        p = self.ctx.store.profile(self.current())
        if not p:
            self.ctx.toast("Sélectionnez d'abord une voix.")
        return p

    def show_one(self):
        p = self.ctx.store.profile(self.current())
        self.p.setEnabled(bool(p))
        self.f.setEnabled(bool(p))
        if p:
            self.p.set(p["pitch"])
            self.f.set(p["formant"])
            self.detail.setText(f"Droit d'usage : {p['consent']}")

    def save(self, **kw):
        if pid := self.current():
            self.ctx.store.update_profile(pid, **kw)
            if pid == self.ctx.s.profile_id:
                for k, v in kw.items():
                    setattr(self.ctx.s.voice, k, v)
                self.ctx.push()

    def activate(self):
        if p := self.one():
            if not p["model"]:
                return self.ctx.toast("Cette voix n'est pas encore entraînée.")
            self.ctx.select_profile(p["id"])

    def preview(self, p=None):
        p = p or self.one()
        if not p or not p["model"]:
            return
        src, _ = QFileDialog.getOpenFileName(self, "Fichier parlé à convertir", "", files.FILTER)
        if src:
            self.ctx.toast("Conversion en cours…")
            v = {"pitch": p["pitch"], "formant": p["formant"]}
            self.ctx.call("preview", lambda out: self.ctx.toast(play_wav(out) or "Lecture de la préécoute"),
                          profile=p, source=src, voice=v)

    def rename(self):
        if p := self.one():
            n, ok = QInputDialog.getText(self, "Renommer", "Nouveau nom", text=p["name"])
            if ok and n.strip():
                self.ctx.store.update_profile(p["id"], name=n.strip())
                self.ctx.reload()

    def export(self):
        p = self.one()
        if not p:
            return
        dst, _ = QFileDialog.getSaveFileName(self, "Exporter", p["name"] + ".nvsvoice", "Profil vocal (*.nvsvoice)")
        if dst:
            self.ctx.guard(lambda: (self.ctx.store.export_profile(p["id"], Path(dst)), self.ctx.toast("Profil exporté.")))

    def imp(self):
        src, _ = QFileDialog.getOpenFileName(self, "Importer", "", "Profil vocal (*.nvsvoice)")
        d = Consent(self, ask_name=False)
        if src and d.exec():
            self.ctx.guard(lambda: self.ctx.store.import_profile(Path(src), d.text()))
            self.ctx.reload()

    def imp_rvc(self):
        src, _ = QFileDialog.getOpenFileName(self, "Voix RVC", "", "Modèle RVC (*.pth)")
        d = Consent(self, Path(src).stem)
        if src and d.exec():
            pid = self.ctx.store.add_profile(d.name.text(), d.text())
            self.ctx.store.attach_model(pid, Path(src))
            self.ctx.toast("Voix importée. Les fichiers .index de FAISS ne sont pas pris en charge.")
            self.ctx.reload()

    def delete(self):
        p = self.one()
        if p and QMessageBox.question(self, "Supprimer", f"Supprimer définitivement « {p['name']} », "
                                      "son modèle et ses échantillons ?") == QMessageBox.Yes:
            if p["id"] == self.ctx.s.profile_id:
                self.ctx.select_profile(0)
            self.ctx.store.delete_profile(p["id"])
            self.ctx.reload()


class Create(Page):
    title = "Création de voix"
    icon = "creer"

    def build(self):
        self.proc, self.buf, self.training_pid = None, b"", 0
        c = Card("1. Profil")
        self.sel = QComboBox()
        self.sel.setMinimumWidth(260)
        self.sel.activated.connect(lambda: self.show_samples())
        c.add(row(self.sel, button("Nouvelle voix…", self.new, True)))
        self.v.addWidget(c)
        c = Card("2. Échantillons", "10 minutes de parole claire et variée donnent les meilleurs résultats "
                                    "(1 minute minimum). Une seule personne, sans musique ni écho.")
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Fichier", "Parole", "Bruit (SNR)", "Aigus", "Note", "Conseil"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(190)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.sum = label("", "", True)
        self.mic = button("Enregistrer au micro", self.capture)
        c.add(self.table, self.sum, row(button("Ajouter des fichiers…", self.add), self.mic,
                                        button("Retirer la sélection", self.remove)))
        self.v.addWidget(c)
        c = Card("3. Entraînement local")
        self.epochs = QSpinBox()
        self.epochs.setRange(10, 2000)
        self.epochs.setValue(200)
        self.den = QCheckBox("Réduire le bruit des échantillons")
        self.run = button("Lancer l'entraînement", self.train, True)
        self.halt = button("Arrêter et sauvegarder", self.stop)
        self.halt.setEnabled(False)
        self.prog, self.log = QProgressBar(), label("", "dim", True)
        self.prog.setValue(0)
        c.add(row(label("Époques"), self.epochs, self.den), row(self.run, self.halt), self.prog, self.log,
              label("Le direct est arrêté pendant l'entraînement pour libérer la mémoire vidéo. "
                    "Un entraînement interrompu reprend où il s'était arrêté.", "dim", True))
        self.v.addWidget(c)
        self.recording = False

    def pid(self): return self.sel.currentData() or 0

    def refresh(self):
        keep = self.pid()
        self.sel.clear()
        for p in self.ctx.store.profiles():
            self.sel.addItem(p["name"], p["id"])
        self.sel.setCurrentIndex(max(0, self.sel.findData(keep)))
        self.show_samples()

    def show_samples(self):
        ss = self.ctx.store.samples(self.pid())
        self.table.setRowCount(len(ss))
        for i, s in enumerate(ss):
            r = s["report"]
            vals = (r["fichier"], f"{r['parole']:.0f} s", f"{r['snr']:.0f} dB", f"{r['bande'] / 1000:.0f} kHz",
                    f"{r['note']}/100", " ".join(r["conseils"]))
            for j, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setToolTip(v)
                it.setData(Qt.UserRole, s["id"])
                if j == 4:
                    it.setForeground(Qt.GlobalColor.green if r["note"] >= 75 else
                                     Qt.GlobalColor.yellow if r["note"] >= 40 else Qt.GlobalColor.red)
                self.table.setItem(i, j, it)
        self.sum.setText(quality.summary([s["report"] for s in ss]) if ss else "Aucun échantillon.")

    def new(self):
        d = Consent(self)
        if d.exec():
            pid = self.ctx.store.add_profile(d.name.text(), d.text())
            self.ctx.reload()
            self.sel.setCurrentIndex(self.sel.findData(pid))
            self.show_samples()

    def add(self):
        if not self.pid():
            return self.ctx.toast("Créez d'abord une voix.")
        fs, _ = QFileDialog.getOpenFileNames(self, "Échantillons", "", files.FILTER)
        self.ingest([(Path(f), Path(f).name) for f in fs])

    def ingest(self, sources, temporary=False):
        pid = self.pid()

        def work():
            out, errs = [], []
            for f, name in sources:
                try:
                    r = quality.analyse(files.load(f), files.native_rate(f))
                    dst = self.ctx.folder(pid) / "echantillons"
                    dst.mkdir(exist_ok=True)
                    dst = dst / f"{time.time_ns()}{f.suffix.lower()}"
                    (shutil.move if temporary else shutil.copy2)(str(f), str(dst))
                    out.append((dst, {**r, "fichier": name}))
                except (ValueError, OSError) as e:
                    errs.append(str(e))
            return out, errs

        def done(res):
            for p, r in res[0]:
                self.ctx.store.add_sample(pid, p, r)
            if res[1]:
                self.ctx.toast(" ".join(res[1]))
            self.show_samples()
        if sources:
            self.sum.setText("Analyse des fichiers…")
            self.ctx.background(work, done)

    def remove(self):
        for sid in {i.data(Qt.UserRole) for i in self.table.selectedItems()}:
            self.ctx.store.delete_sample(sid)
        self.show_samples()

    def capture(self):
        if not self.pid():
            return self.ctx.toast("Créez d'abord une voix.")
        if not self.recording:
            def ok(_):
                self.recording = True
                self.mic.setText("Terminer l'enregistrement")
            self.ctx.call("capture_start", ok)
        else:
            self.recording = False
            self.mic.setText("Enregistrer au micro")
            self.ctx.call("capture_stop", lambda p: self.ingest(
                [(Path(p), f"Micro {time.strftime('%H:%M:%S')}")], True) if p else None)

    def train(self):
        pid = self.pid()
        fs = [s["path"] for s in self.ctx.store.samples(pid) if s["report"]["parole"] >= 1]
        if not fs:
            return self.ctx.toast("Ajoutez des échantillons contenant de la parole.")
        if models.missing():
            return self.ctx.toast("Téléchargez d'abord les modèles dans Paramètres.")
        out = self.ctx.folder(pid) / "entrainement"
        self.training_pid = pid
        self.ctx.call("stop")
        a = ["-m", "vocalyzer.training.train", "--out", str(out), "--epochs", str(self.epochs.value())]
        if self.den.isChecked():
            a.append("--denoise")
        last = 0
        ck = out / "fait.json"
        if ck.exists():
            last = json.loads(ck.read_text()).get("epoch", 0)
        if last >= self.epochs.value():
            if QMessageBox.question(self, "Entraînement", f"Cette voix a déjà {last} époques. "
                                    "Recommencer depuis zéro ?") != QMessageBox.Yes:
                return
            a.append("--restart")
        self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8", "1")
        env.insert("PYTHONPATH", str(paths.ROOT))
        self.proc.setProcessEnvironment(env)
        self.proc.readyReadStandardOutput.connect(self.read)
        self.proc.readyReadStandardError.connect(lambda: self.proc.readAllStandardError())
        self.proc.finished.connect(self.finished)
        self.failed = ""
        self.proc.start(sys.executable, a + ["--", *fs])
        self.run.setEnabled(False)
        self.halt.setEnabled(True)
        self.prog.setRange(0, 0)
        self.log.setText("Préparation…")

    def read(self):
        self.buf += bytes(self.proc.readAllStandardOutput())
        *lines, self.buf = self.buf.split(b"\n")
        for ln in lines:
            try:
                e = json.loads(ln)
            except ValueError:
                continue
            k = e.get("etape")
            if k == "entrainement":
                self.prog.setRange(0, e["total"])
                self.prog.setValue(e["epoch"])
                h, m = divmod(e["reste_s"] // 60, 60)
                self.log.setText(f"Époque {e['epoch']}/{e['total']}   ·   erreur spectrale {e['mel']}   ·   "
                                 f"reste environ {h} h {m:02d}")
            elif k in ("nettoyage", "analyse"):
                self.prog.setRange(0, e["total"])
                self.prog.setValue(e["fait"])
                self.log.setText("Nettoyage des fichiers…" if k == "nettoyage" else "Analyse de la voix…")
            elif k == "sauvegarde":
                (self.ctx.folder(self.training_pid) / "entrainement" / "fait.json").write_text(
                    json.dumps({"epoch": e["epoch"]}))
            elif k == "erreur":
                self.failed = e["texte"]
            elif k == "avertissement":
                self.ctx.toast(e["texte"])

    def stop(self):
        (self.ctx.folder(self.training_pid) / "entrainement" / "stop").touch()
        self.halt.setEnabled(False)
        self.log.setText("Arrêt à la fin de l'époque en cours…")

    def finished(self, code, _):
        out = self.ctx.folder(self.training_pid) / "entrainement"
        self.run.setEnabled(True)
        self.halt.setEnabled(False)
        self.prog.setRange(0, 1)
        if code == 0 and (out / "voix.pth").exists():
            self.prog.setValue(1)
            self.ctx.store.attach_model(self.training_pid, out / "voix.pth", out / "index.safetensors")
            self.log.setText("Terminé : la voix est prête dans la bibliothèque.")
            self.ctx.reload()
        else:
            self.prog.setValue(0)
            self.log.setText("Échec : " + (self.failed or "processus interrompu (voir Diagnostics)."))
        self.proc = None

    def on_status(self, st):
        pass


class Studio(Page):
    title = "Studio audio"
    icon = "reglages"

    def build(self):
        self.b = b = Bind(self.ctx, lambda: self.ctx.s.effects)
        a = Card("Entrée")
        a.add(b.param("input_gain", "Gain du micro", -24, 24, 0.5, "dB"),
              b.check("denoise_on", "Suppression du bruit de fond (+10 ms)"),
              b.param("denoise_strength", "Intensité", 0, 1, 0.05),
              b.check("dereverb_on", "Réduction d'écho de la pièce (+10 ms, partagés)",
                      "Atténue la réverbération. N'annule pas le son de vos haut-parleurs : utilisez un casque."),
              b.param("dereverb_strength", "Intensité", 0, 1, 0.05),
              b.check("gate_on", "Noise Gate"), b.param("gate_db", "Seuil", -80, -20, 1, "dB"))
        d = Card("Dynamique")
        d.add(b.check("comp_on", "Compresseur"), b.param("comp_threshold", "Seuil", -60, 0, 1, "dB"),
              b.param("comp_ratio", "Ratio", 1, 20, 0.5, ": 1"), b.param("comp_attack", "Attaque", 1, 100, 1, "ms"),
              b.param("comp_release", "Relâchement", 10, 500, 10, "ms"),
              b.param("comp_makeup", "Gain de compensation", 0, 24, 0.5, "dB"),
              b.check("norm_on", "Normalisation du volume"), b.param("norm_target", "Volume cible", -30, -10, 1, "dB"))
        self.columns(a, d)
        e = Card("Égaliseur paramétrique")
        e.add(b.check("eq_on", "Activer l'égaliseur"))
        self.bands = []
        for i in range(5):
            bb = Bind(self.ctx, lambda i=i: self.ctx.s.effects.eq[i])
            g = QGridLayout()
            g.addWidget(bb.check("on", f"Bande {i + 1}"), 0, 0)
            for j, w in enumerate((bb.param("freq", "Fréquence", 20, 20000, 1, "Hz", width=66, log=True),
                                   bb.param("gain", "Gain", -18, 18, 0.5, "dB", width=40),
                                   bb.param("q", "Q", 0.1, 10, 0.1, width=20))):
                g.addWidget(w, 0, j + 1)
                g.setColumnStretch(j + 1, 1)
            self.bands.append(bb)
            e.add(g)
        self.v.addWidget(e)
        t = Card("Graves et aigus")
        t.add(b.check("tone_on", "Activer"), b.param("bass_db", "Graves", -12, 12, 0.5, "dB"),
              b.param("treble_db", "Aigus", -12, 12, 0.5, "dB"))
        s = Card("Pitch Shifter")
        s.add(b.check("shift_on", "Activer (+20 ms)", "Utile sans IA. Avec une voix IA, préférez la transposition "
                                                       "de la page Conversion : sans retard et plus naturelle."),
              b.param("shift_semitones", "Décalage", -12, 12, 1, "demi-tons"))
        o = Card("Sortie")
        o.add(b.param("output_gain", "Gain de sortie", -24, 24, 0.5, "dB"),
              b.check("limiter_on", "Limiteur (+1 ms)"), b.param("limiter_ceiling", "Plafond", -12, 0, 0.5, "dB"))
        self.columns(t, s, o)
        r = Card("Enregistrement")
        self.fmt = QComboBox()
        self.fmt.addItems(["wav", "flac"])
        self.fmt.activated.connect(self._fmt)
        r.add(row(label("Format"), self.fmt, button("Ouvrir le dossier", lambda: folder(paths.recordings_dir()))))
        self.v.addWidget(r)

    def _fmt(self):
        self.ctx.s.record_format = self.fmt.currentText()
        self.ctx.push()

    def refresh(self):
        self.b.load()
        for b in self.bands:
            b.load()
        self.fmt.setCurrentText(self.ctx.s.record_format)


class Sounds(Page):
    title = "Soundboard"
    icon = "grille"

    def build(self):
        self.v.addLayout(row(button("Ajouter des sons…", self.add, True), button("Tout arrêter", lambda: self.ctx.call("stop_sounds"))))
        self.g = Param("Volume général", -40, 6, 1, "dB")
        self.g.changed.connect(self._gain)
        self.v.addWidget(self.g)
        self.list = QListWidget()
        self.list.setMinimumHeight(280)
        self.list.itemDoubleClicked.connect(lambda _: self.play())
        self.list.currentItemChanged.connect(lambda *_: self.show_one())
        self.v.addWidget(self.list)
        c = Card("Son sélectionné")
        self.vol = Param("Volume", -40, 12, 1, "dB")
        self.vol.changed.connect(lambda v: self.save(gain=v))
        self.key = QKeySequenceEdit()
        self.key.setMaximumSequenceLength(1)
        self.key.editingFinished.connect(lambda: self.save(hotkey=self.key.keySequence().toString()))
        c.add(self.vol, row(label("Raccourci"), self.key), row(button("Jouer", self.play, True),
                                                               button("Supprimer", self.delete)))
        self.v.addWidget(c)

    def _gain(self, v):
        self.ctx.s.soundboard_gain = v
        self.ctx.push()

    def cur(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def refresh(self):
        self.g.set(self.ctx.s.soundboard_gain)
        i = self.list.currentRow()
        self.list.clear()
        for s in self.ctx.store.sounds():
            it = QListWidgetItem(s["name"] + (f"   [{s['hotkey']}]" if s["hotkey"] else ""))
            it.setData(Qt.UserRole, s)
            self.list.addItem(it)
        self.list.setCurrentRow(min(max(i, 0), self.list.count() - 1))

    def show_one(self):
        if s := self.cur():
            self.vol.set(s["gain"])
            self.key.setKeySequence(QKeySequence(s["hotkey"]))

    def save(self, **kw):
        if s := self.cur():
            self.ctx.store.update_sound(s["id"], **kw)
            s.update(kw)
            self.list.currentItem().setData(Qt.UserRole, s)
            if "hotkey" in kw:
                self.ctx.bind_hotkeys()
                self.refresh()

    def add(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Sons", "", files.FILTER)
        for f in fs:
            self.ctx.guard(lambda f=f: self.ctx.store.add_sound(Path(f).stem, Path(f)))
        self.refresh()

    def play(self):
        if s := self.cur():
            self.ctx.play(s)

    def delete(self):
        if s := self.cur():
            self.ctx.call("stop_sounds")
            self.ctx.store.delete_sound(s["id"])
            self.ctx.bind_hotkeys()
            self.refresh()


class RoutingPage(Page):
    title = "Routage audio"
    icon = "haut-parleur"

    def build(self):
        self.combo = {}
        c = Card("Périphériques")
        g = QGridLayout()
        for i, (k, n) in enumerate((("input", "Microphone"), ("output", "Sortie vers les applications"))):
            g.addWidget(label(n), i, 0)
            g.addWidget(self._combo(k), i, 1)
        g.setColumnStretch(1, 1)
        self.b = Bind(self.ctx, lambda: self.ctx.s.routing)
        c.add(g, self.b.check("exclusive", "Mode WASAPI exclusif",
                              "Réduit la latence si le matériel accepte 48 kHz, mais réserve le périphérique : "
                              "les autres applications ne peuvent plus s'en servir."),
              row(button("Actualiser la liste", lambda: self.ctx.load_devices(True))))
        self.v.addWidget(c)
        c = Card("Micro virtuel")
        self.state = label("", "", True)
        c.add(self.state, row(button("Page officielle VB-CABLE", lambda: QDesktopServices.openUrl(QUrl(CABLE_URL))),
                              button("Mesurer la latence du câble", self.measure)),
              label("Dans Discord, OBS, Bigo Live, TikTok Live Studio, FiveM, Zoom, WhatsApp… choisissez "
                    "« CABLE Output (VB-Audio Virtual Cable) » comme microphone, et désactivez leur propre "
                    "réduction de bruit si la voix est dégradée. Neural Voice Studio n'intervient jamais dans "
                    "ces applications.", "dim", True))
        self.v.addWidget(c)
        m = Card("Retour casque")
        m.add(self.b.check("monitor_on", "M'entendre"), self._combo("monitor"),
              self.b.param("monitor_gain", "Volume", -40, 6, 1, "dB"))
        a = Card("Seconde source (musique, autre micro…)")
        a.add(self.b.check("aux_on", "Mélanger à la sortie"), self._combo("aux"),
              self.b.param("aux_gain", "Volume", -40, 6, 1, "dB"))
        self.columns(m, a)

    def _combo(self, k):
        w = self.combo[k] = QComboBox()
        w.setMinimumWidth(120)
        w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        w.activated.connect(lambda: self._pick(k))
        return w

    def _pick(self, k):
        self.ctx.pick_device(k, self.combo[k].currentData())

    def refresh(self):
        self.b.load()
        for k, w in self.combo.items():
            fill_devices(self.ctx, w, k)
        t, col = {"absent": ("Aucun micro virtuel détecté. Installez VB-CABLE (gratuit, donationware) depuis sa page "
                             "officielle, redémarrez Windows, puis actualisez.", WARN),
                  "ok": ("Prêt : la voix est envoyée au micro virtuel.", OK),
                  "autre": ("Micro virtuel détecté, mais la sortie choisie n'y mène pas : sélectionnez « CABLE Input ».",
                            WARN)}[cable_state(self.ctx)]
        self.state.setText(t)
        self.state.setStyleSheet(f"color:{col}")

    def measure(self):
        self.ctx.toast("Mesure en cours…")
        self.ctx.call("loopback", lambda r: self.ctx.toast(
            f"Trajet du câble : {r['median_ms']} ms (max {r['max_ms']} ms, {r['essais']} essais)"))


class Perf(Page):
    title = "Performances"
    icon = "courbe"

    def build(self):
        c = Card("Mode")
        self.mode = QComboBox()
        self.mode.addItems([*MODES, CUSTOM])
        self.mode.activated.connect(lambda: self.ctx.set_mode(self.mode.currentText()))
        c.add(row(self.mode))
        self.b = b = Bind(self.ctx, lambda: self.ctx.s.custom)
        self.custom = [b.param("block", "Taille des blocs", 4, 50, 1, "×10 ms", "Principal facteur de latence."),
                       b.param("context", "Contexte", 50, 400, 10, "×10 ms", "Plus long : plus fidèle, plus de calcul."),
                       b.param("crossfade", "Fondu", 1, 6, 1, "×10 ms", "Masque les raccords, ajoute du retard."),
                       b.param("index_rate", "Fidélité au timbre", 0, 1, 0.05, "",
                               "Rapproche le timbre de la voix cible ; trop haut, l'articulation se dégrade."),
                       b.param("safety_ms", "Réserve anti-saccades", 2, 60, 1, "ms")]
        c.add(*self.custom)
        self.v.addWidget(c)
        c = Card("Test de performances", "Chronomètre la vraie conversion sur votre matériel avec la voix active, "
                                         "puis propose un réglage. Durée : environ 2 minutes.")
        self.go = button("Lancer le test", self.bench, True)
        self.apply = button("Appliquer le réglage conseillé", self.use)
        self.apply.setEnabled(False)
        self.res = label("", "", True)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Bloc", "Contexte", "Médiane", "95 %", "Pire", "Latence estimée*"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setMinimumHeight(230)
        self.table.verticalHeader().hide()
        c.add(row(self.go, self.apply), self.res, self.table,
              label("* Hors tampons du micro et de la sortie. La latence réelle s'affiche pendant le direct.", "dim", True))
        self.v.addWidget(c)
        self.best = None

    def refresh(self):
        self.mode.setCurrentText(self.ctx.s.mode)
        self.b.load()
        for w in self.custom:
            w.setEnabled(self.ctx.s.mode == CUSTOM)

    def bench(self):
        self.go.setEnabled(False)

        def ok(r):
            self.go.setEnabled(True)
            self.table.setRowCount(len(r["lignes"]))
            for i, x in enumerate(r["lignes"]):
                for j, v in enumerate((f"{x['bloc'] * 10} ms", f"{x['contexte'] / 100:.0f} s", f"{x['p50']} ms",
                                       f"{x['p95']} ms", f"{x['max']} ms", f"{x['latence_estimee']} ms")):
                    it = QTableWidgetItem(v)
                    if not x["stable"]:
                        it.setForeground(Qt.GlobalColor.darkGray)
                    self.table.setItem(i, j, it)
            self.best = r["conseil"]
            self.apply.setEnabled(bool(self.best))
            self.res.setText(r["materiel"] + "\n" + (
                f"Conseil : blocs de {self.best['bloc'] * 10} ms, contexte {self.best['contexte'] / 100:.0f} s, "
                f"environ {self.best['latence_estimee']} ms." if self.best else
                "Aucun réglage n'est assez rapide pour le temps réel sur ce matériel."))

        def bad(e):
            self.go.setEnabled(True)
            self.res.setText(e)
        self.ctx.call("benchmark", ok, bad, profile=self.ctx.profile())

    def use(self):
        b = self.best
        self.ctx.s.custom = Engine(b["bloc"], b["contexte"], b["fondu"], 0.3, self.ctx.s.custom.safety_ms)
        self.ctx.set_mode(CUSTOM)

    def on_progress(self, t): self.res.setText(t + "…")


class SettingsPage(Page):
    title = "Paramètres"
    icon = "engrenage"
    NAMES = {"bypass": "Couper/rétablir la conversion", "mute": "Couper/rétablir le micro",
             "start_stop": "Démarrer/arrêter", "next_profile": "Voix suivante", "stop_sounds": "Arrêter les sons"}

    def build(self):
        c = Card("Modèles IA", "Environ 590 Mo depuis Hugging Face (projet RVC, licence MIT). "
                               "Chaque fichier est contrôlé avant utilisation.")
        self.mstate, self.mprog = label("", "", True), QProgressBar()
        self.mprog.setVisible(False)
        self.dl = button("Télécharger", self.download, True)
        c.add(self.mstate, self.mprog, row(self.dl, button("Vérifier l'intégrité", self.verify)))
        self.v.addWidget(c)
        c = Card("Raccourcis clavier globaux", "Actifs même en jeu.")
        g = QGridLayout()
        self.keys = {}
        for i, (k, n) in enumerate(self.NAMES.items()):
            w = self.keys[k] = QKeySequenceEdit()
            w.setMaximumSequenceLength(1)
            w.setClearButtonEnabled(True)
            w.editingFinished.connect(lambda k=k: self._key(k))
            g.addWidget(label(n), i, 0)
            g.addWidget(w, i, 1)
        c.add(g)
        self.v.addWidget(c)
        c = Card("Confidentialité et données", "Tout reste sur cet ordinateur : aucune télémétrie, aucun envoi. "
                                               "Internet ne sert qu'au téléchargement des modèles.")
        c.add(row(button("Ouvrir le dossier des données", lambda: folder(paths.data_dir())),
                  button("Assistant de configuration", self.ctx.wizard)),
              label(f"Neural Voice Studio AI {__version__}", "dim"))
        self.v.addWidget(c)

    def _key(self, k):
        self.ctx.s.hotkeys[k] = self.keys[k].keySequence().toString()
        self.ctx.push()
        self.ctx.bind_hotkeys()

    def refresh(self):
        for k, w in self.keys.items():
            w.setKeySequence(QKeySequence(self.ctx.s.hotkeys.get(k, "")))
        m = models.missing()
        self.mstate.setText("Tous les modèles sont présents." if not m else
                            f"À télécharger : {len(m)} fichier(s), {sum(f.size for f in m) / 1e6:.0f} Mo.")
        self.dl.setEnabled(bool(m))

    def download(self):
        self.dl.setEnabled(False)
        self.mprog.setVisible(True)
        total = sum(f.size for f in models.FILES)
        sizes = {f.dest: (f.size if f not in models.missing() else 0) for f in models.FILES}

        def progress(name, done, _):
            sizes[name] = done
            self.ctx.ui(lambda: self.mprog.setValue(int(sum(sizes.values()) * 100 / total)))

        def done(_):
            self.mprog.setVisible(False)
            self.ctx.toast("Modèles installés.")
            self.ctx.reload()

        def fail(e):
            self.mprog.setVisible(False)
            self.dl.setEnabled(True)
            self.mstate.setText(e)
        self.ctx.background(lambda: models.download(progress), done, fail)

    def verify(self):
        self.mstate.setText("Vérification…")

        def done(r):
            bad = [k for k, v in r.items() if not v]
            self.mstate.setText("Tous les fichiers sont intacts." if not bad else "Absents ou altérés : " + ", ".join(bad))
        self.ctx.background(models.verify, done)


class Diagnostics(Page):
    title = "Diagnostics"
    icon = "diagnostic"

    def build(self):
        c = Card("Matériel")
        self.hw = label("", "", True)
        c.add(self.hw)
        d = Card("Flux audio")
        self.fl = label("", "", True)
        d.add(self.fl)
        self.columns(c, d)
        c = Card("Journal")
        self.sel = QComboBox()
        self.sel.addItems(["moteur", "interface", "entrainement"])
        self.sel.activated.connect(lambda: self.read())
        self.txt = QPlainTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setMinimumHeight(260)
        c.add(row(self.sel, button("Actualiser", self.read), button("Ouvrir le dossier", lambda: folder(paths.logs_dir())),
                  button("Exporter un rapport…", self.report)), self.txt)
        self.v.addWidget(c)
        self.last = {}

    def refresh(self):
        h = hardware.describe()
        self.hw.setText(f"{h['os']}\n{h['cpu']} ({h['threads']} fils)\nRAM : {h['ram_go']} Go\n"
                        + (f"{h['gpu']} – {h['vram_go']} Go – pilote {h['pilote']}" if h["gpu"] else "Aucun GPU NVIDIA détecté"))
        self.read()

    def read(self):
        p = paths.logs_dir() / (self.sel.currentText() + ".log")
        self.txt.setPlainText("\n".join(p.read_text("utf-8", "replace").splitlines()[-200:]) if p.exists() else "Journal vide.")
        self.txt.verticalScrollBar().setValue(self.txt.verticalScrollBar().maximum())

    def on_status(self, st):
        self.last = st
        if self.isVisible():
            dev = "  ".join(f"{k} {v} ms" for k, v in st["device_ms"].items()) or "–"
            self.fl.setText(f"État : {st['state']}\nDurée : {st['uptime']} s\nTampons déclarés : {dev}\n"
                            f"Calcul IA : {st['infer_p50'] or '–'} / {st['infer_p95'] or '–'} ms (médiane / 95 %) pour des blocs de {st['block_ms']} ms\n"
                            f"Blocs perdus : {st['dropped']}   Coupures : {st['underruns']}   Rattrapages : {st['skips']}\n"
                            f"Dérive d'horloge corrigée : {st['drift_ppm']} ppm   Erreurs IA : {st['ai_errors']}")

    def report(self):
        dst, _ = QFileDialog.getSaveFileName(self, "Rapport", "rapport_nvs.json", "JSON (*.json)")
        if dst:
            st = {k: v for k, v in self.last.items() if not k.startswith("wave")}
            log = paths.logs_dir() / "moteur.log"
            data = {"version": __version__, "materiel": hardware.describe(), "etat": st, "peripheriques": self.ctx.devices,
                    "modeles_manquants": [m.dest for m in models.missing()],
                    "journal": log.read_text("utf-8", "replace").splitlines()[-300:] if log.exists() else []}
            Path(dst).write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
            self.ctx.toast("Rapport enregistré. Relisez-le avant de le partager : il contient des chemins de fichiers.")


PAGES = (Dashboard, Live, Library, Create, Studio, Sounds, RoutingPage, Perf, SettingsPage, Diagnostics)
