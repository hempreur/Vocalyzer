"""Tous les appels PortAudio doivent venir du fil qui l'a initialisé (exigence COM/WASAPI)."""
import importlib
import sys
import threading
import types

import numpy as np
import pytest


@pytest.fixture
def backend(monkeypatch, tmp_path):
    (tmp_path / "sounddevice.py").write_text('''
import threading
owner = threading.get_ident()
def check():
    if threading.get_ident() != owner:
        raise RuntimeError("Unanticipated host error [PaErrorCode -9999]")
refuse = False
opened = []
class _S:
    latency, active = 0.01, True
    def __init__(self, **kw): check(); self.kw = kw; self.closed = False; opened.append(self)
    def start(self):
        check()
        if refuse: raise RuntimeError("refus")
    def abort(self): check()
    def close(self): check(); self.closed = True
class InputStream(_S): pass
class OutputStream(_S): pass
class WasapiSettings:
    def __init__(self, **kw): pass
def _terminate(): check()
def _initialize(): check()
def query_hostapis(): check(); return [{"name": "Windows WASAPI", "default_input_device": 0, "default_output_device": 1}]
_D = [{"name": "Mic", "hostapi": 0, "max_input_channels": 1, "max_output_channels": 0, "default_samplerate": 48000},
      {"name": "CABLE Input", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000}]
def query_devices(i=None): check(); return _D if i is None else _D[i]
''')
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "sounddevice", raising=False)
    from vocalyzer.audio.devices import SoundDeviceBackend
    yield SoundDeviceBackend()
    sys.modules.pop("sounddevice", None)
    importlib.invalidate_caches()


def test_flux_ouvrables_depuis_nimporte_quel_fil(backend):
    errs = []

    def use():
        try:
            assert backend.devices()["cable"].endswith("CABLE Input")
            a = backend.open_input("", lambda x, t: None)
            b = backend.open_output("Windows WASAPI|CABLE Input", lambda n, t: np.zeros(n, np.float32))
            assert a.alive() and b.alive()
            a.close(), b.close()
            backend.refresh()
        except Exception as e:
            errs.append(e)
    for _ in range(3):
        t = threading.Thread(target=use)
        t.start()
        t.join(5)
        assert not t.is_alive()
    assert not errs


def test_refus_nomme_le_peripherique_et_ferme_le_flux(backend):
    backend.sd.refuse = True
    with pytest.raises(RuntimeError, match="Entrée « Mic »"):
        backend.open_input("", lambda x, t: None)
    assert backend.sd.opened[-1].closed
    assert isinstance(backend.sd, types.ModuleType)
