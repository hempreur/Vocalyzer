"""Données et interface (Qt hors écran, moteur simulé)."""
import json
import zipfile

import numpy as np
import pytest

from vocalyzer import config, models
from vocalyzer.store import Store
from vocalyzer.ui.hotkeys import parse


def test_parametres_aller_retour_et_tolerance():
    s = config.Settings()
    s.effects.eq[2].gain, s.voice.pitch, s.routing.input = 3.5, -4.0, "x"
    d = json.loads(json.dumps(config.to_dict(s)))
    assert config.from_dict(config.Settings, d) == s
    d["voice"]["pitch"], d["inconnu"], d["mode"], d["effects"]["gate_on"] = "abc", 1, None, 3
    r = config.from_dict(config.Settings, d)
    assert r.voice.pitch == 0 and r.mode == "BALANCED" and r.effects.gate_on is False


def test_profils_export_import(tmp_path):
    st = Store(tmp_path / "a.db")
    with pytest.raises(ValueError):
        st.add_profile("x", " ")
    pid = st.add_profile("Ma voix", "ma voix")
    f = tmp_path / "m.pth"
    f.write_bytes(b"modele")
    st.attach_model(pid, f)
    st.update_profile(pid, pitch=5)
    z = tmp_path / "p.nvsvoice"
    st.export_profile(pid, z)
    n = st.profile(st.import_profile(z, "autorisé"))
    assert n["name"] == "Ma voix" and n["pitch"] == 5 and open(n["model"], "rb").read() == b"modele"
    st.delete_profile(pid)
    assert st.profile(pid) is None
    with zipfile.ZipFile(tmp_path / "bad.zip", "w") as b:
        b.writestr("../../x", "x")
    with pytest.raises(ValueError):
        st.import_profile(tmp_path / "bad.zip", "ok")


def test_telechargement_reprise_et_refus_si_altere(tmp_path, monkeypatch):
    import functools
    import hashlib
    import http.server
    import threading
    data = np.random.default_rng(0).bytes(700_000)
    (tmp_path / "f.bin").write_bytes(data)

    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): ...
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(tmp_path)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(models, "BASE", f"http://127.0.0.1:{srv.server_port}/")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    good = models.ModelFile("t/f.bin", "f.bin", len(data), hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(models, "FILES", (good,))
    part = models.path("t/f.bin.part")
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(data[:1000])                       # téléchargement interrompu
    models.download()
    assert models.path("t/f.bin").read_bytes() == data and models.verify() == {"t/f.bin": True}
    monkeypatch.setattr(models, "FILES", (models.ModelFile("t/g.bin", "f.bin", len(data), "0" * 64),))
    with pytest.raises(RuntimeError, match="altéré"):
        models.download()
    assert not models.path("t/g.bin").exists()
    srv.shutdown()


def test_raccourcis():
    assert parse("Ctrl+Alt+B") == (3, ord("B")) and parse("F9") == (0, 0x78)
    assert parse("Shift+Space") == (4, 0x20) and parse("") is None and parse("Ctrl+É") is None


class FakeClient:
    def __init__(self): self.sent, self.cbs = [], []

    def call(self, name, ok=None, fail=None, **kw):
        self.sent.append((name, kw))
        if name in ("devices", "refresh") and ok:
            ok({"inputs": [{"id": "W|Mic", "name": "Mic", "virtual": False}],
                "outputs": [{"id": "W|CABLE Input", "name": "CABLE Input", "virtual": True}], "cable": "W|CABLE Input"})

    def poll(self): return []
    def dead(self): return False
    def close(self): ...


@pytest.fixture
def win():
    from PySide6.QtWidgets import QApplication
    from vocalyzer.ui.app import Window
    from vocalyzer.ui.style import QSS
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(QSS)
    w = Window(FakeClient())
    w.show()
    app.processEvents()
    yield w
    w.close()


def status(**kw):
    from vocalyzer.engine.core import AudioEngine
    st = AudioEngine(None, config.Settings()).status()
    st.update(loading="", voice="", device="", **kw)
    return st


def test_toutes_les_pages_souvrent(win):
    from vocalyzer.ui.pages import PAGES
    for i in range(len(PAGES)):
        win.nav.setCurrentRow(i)
        win.pages[i].on_status(status())
    assert win.s.routing.output == "W|CABLE Input"       # câble choisi au premier démarrage


def test_chaque_reglage_est_transmis_au_moteur(win):
    from vocalyzer.ui.pages import Studio
    p = next(x for x in win.pages if isinstance(x, Studio))
    before = config.to_dict(win.s.effects)
    from PySide6.QtWidgets import QCheckBox
    from vocalyzer.ui.widgets import Param
    for w in p.findChildren(Param):
        w.s.setValue(w.s.maximum() if w.s.value() != w.s.maximum() else 0)
    for w in p.findChildren(QCheckBox):
        w.click()
    after = config.to_dict(win.s.effects)
    same = [k for k in before if before[k] == after[k]]
    assert not same, f"réglages sans effet : {same}"
    win._push()
    assert win.client.sent[-1][1]["settings"]["effects"] == after


def test_indicateur_de_conversion(win):
    win.s.profile_id = 1
    for kw, t in (({"running": False}, "ARRÊTÉ"), ({"running": True, "converting": True}, "Conversion active"),
                  ({"running": True, "bypass": True}, "Voix réelle"), ({"running": True}, "muette"),
                  ({"running": True, "muted": True}, "Micro coupé")):
        win._pill(status(**kw))
        assert t in win.pill.text() and win.pages[0].pill.text() == win.pill.text()
    win.s.profile_id = 0


def test_accueil_pilote_les_vrais_reglages(win):
    from vocalyzer.config import MODES
    d = win.pages[0]
    assert len(win.pages) == 10 and win.nav.count() == 10
    d.modes["ULTRA QUALITY"].click()
    assert win.s.mode == "ULTRA QUALITY" and win.s.engine() is MODES["ULTRA QUALITY"]
    d.dev["input"].setCurrentIndex(1)
    d.dev["input"].activated.emit(1)
    assert win.s.routing.input == "W|Mic"
    n = len(win.client.sent)
    d.sw.click()
    assert not d.sw.isChecked() and win.client.sent[n:][-1][0] == "start"     # l'état vient du moteur
    win.st = {"running": True}
    d.orb.click()
    assert win.client.sent[-1][0] == "stop"


def test_agrandir_et_restaurer(win):
    g = win.geometry()
    win.toggle_full()
    assert win.full and win.geometry() == win.screen().availableGeometry()
    win.toggle_full()
    assert win.geometry() == g


def test_images_presentes():
    from vocalyzer.ui.style import _P, IMAGES, pixmap
    assert all((IMAGES / n).stat().st_size > 1000 for n in ("logo.png", "icone.ico", "icone.png"))
    assert _P and pixmap


def test_verre_floute_et_suit_la_fenetre(win):
    """Un bureau moitié bleu, moitié rouge doit se deviner sous la fenêtre, adouci et assombri."""
    from vocalyzer.ui.verre import flouter
    im = np.zeros((1080, 1920, 3), np.uint8)
    im[:, :960, 2] = im[:, 960:, 0] = 255
    f = flouter(im)
    assert f.shape == (135, 240, 3) and np.abs(np.diff(f[60].astype(int), axis=0)).max() < 90
    win.resize(1200, 700)
    win.move(300, 100)
    win.set_desk(f, (0, 0))
    g = win.grab().toImage()
    a, b = g.pixelColor(360, 20), g.pixelColor(900, 20)
    assert a.blue() > a.red() + 40 and b.red() > b.blue() + 40 and max(a.blue(), b.red()) < 170
