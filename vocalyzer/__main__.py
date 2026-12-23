"""python -m vocalyzer [commande]"""
from __future__ import annotations

import argparse
import json
import multiprocessing
import sys


def main() -> int:
    a = argparse.ArgumentParser(prog="vocalyzer", description="Neural Voice Studio AI")
    s = a.add_subparsers(dest="cmd")
    s.add_parser("ui", help="interface graphique (par défaut)")
    s.add_parser("diagnostic", help="matériel, modèles et périphériques")
    p = s.add_parser("modeles", help="télécharge et vérifie les modèles")
    p.add_argument("--verifier", action="store_true")
    for n, h in (("convertir", "convertit un fichier"), ("evaluer", "mesure la conservation du jeu vocal"),
                 ("benchmark", "mesure la vitesse de conversion")):
        p = s.add_parser(n, help=h)
        p.add_argument("voix", help="modèle .pth")
        p.add_argument("--index", default="")
        if n != "benchmark":
            p.add_argument("source")
            p.add_argument("--sortie", default="conversion.wav")
            p.add_argument("--pitch", type=float, default=0)
            p.add_argument("--mode", default="ULTRA QUALITY")
    o = a.parse_args()
    if o.cmd in (None, "ui"):
        from .ui.app import main as ui
        return ui()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    def show(x): print(json.dumps(x, ensure_ascii=False, indent=1))
    if o.cmd == "diagnostic":
        from . import hardware, models
        r = {"materiel": hardware.describe(), "modeles_manquants": [m.dest for m in models.missing()]}
        try:
            import torch
            r["torch"], r["cuda"] = torch.__version__, torch.cuda.is_available()
        except Exception as e:
            r["torch"] = f"erreur : {e}"
        try:
            from .audio.devices import SoundDeviceBackend
            r["audio"] = SoundDeviceBackend().devices()
        except Exception as e:
            r["audio"] = f"erreur : {e}"
        show(r)
    elif o.cmd == "modeles":
        from . import models
        if not o.verifier:
            last = [""]

            def progress(n, d, t):
                k = f"{n} {d * 100 // t} %"
                if k != last[0] and (d * 100 // t) % 5 == 0:
                    last[0] = k
                    print(k, flush=True)
            models.download(progress)
        r = models.verify()
        show(r)
        return 0 if all(r.values()) else 1
    else:
        from .config import MODES, Voice
        from .engine.manager import ModelManager
        m = ModelManager()
        if o.cmd == "benchmark":
            show(m.benchmark(o.voix, o.index, lambda t: print(t, file=sys.stderr)))
            return 0
        from .ai.converter import convert_array
        from .audio import files
        c = m.converter(o.voix, o.index, MODES[o.mode], Voice(pitch=o.pitch), warm=False)
        x = files.load(o.source)
        y = convert_array(c, x)
        files.save(o.sortie, y)
        if o.cmd == "evaluer":
            from .evaluate import compare
            show(compare(x, y, m.pitch, m.content, m.device))
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
