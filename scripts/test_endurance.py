"""Endurance sur le vrai matériel : fait tourner le direct et relève latence, coupures et mémoire.

Usage : .venv\\Scripts\\python scripts\\test_endurance.py --minutes 120
Utilise la voix, le mode et les périphériques choisis dans l'application (à fermer avant).
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main():
    import psutil

    from vocalyzer import config, hardware, paths
    from vocalyzer.engine.host import Client
    from vocalyzer.store import Store
    a = argparse.ArgumentParser()
    a.add_argument("--minutes", type=float, default=60)
    o = a.parse_args()
    st = Store()
    s = st.load()
    s.voice.idle_skip = False                 # charge maximale, même en silence
    c, errors, last = Client(), [], {}
    c.call("configure", settings=config.to_dict(s), profile=st.profile(s.profile_id) if s.profile_id else None)
    c.call("start", None, errors.append)
    rows, t0, nxt = [], time.time(), time.time() + 30
    while time.time() - t0 < o.minutes * 60 and not errors and not c.dead():
        for m in c.poll():
            if m[0] == "status":
                last = m[1]
        if time.time() >= nxt and last:
            nxt += 30
            u = hardware.usage()
            rows.append({"t": round(time.time() - t0), "latence": last["latency_ms"], "p95": last["infer_p95"],
                         "perdus": last["dropped"], "coupures": last["underruns"], "erreurs": last["ai_errors"],
                         "ram_moteur_mo": round(psutil.Process(c.proc.pid).memory_info().rss / 1e6),
                         "vram_go": u["vram"] and round(u["vram"], 2), "gpu": u["gpu"], "cpu": u["cpu"]})
            print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
        time.sleep(0.05)
    dead = c.dead()
    c.close()
    if errors or dead or not rows:
        print("ÉCHEC :", errors or "moteur arrêté")
        return 1
    ref = rows[min(4, len(rows) - 1)]
    r = {"duree_min": o.minutes, "converti": last["converting"],
         "derive_ram_mo": rows[-1]["ram_moteur_mo"] - ref["ram_moteur_mo"],
         "derive_latence_ms": (rows[-1]["latence"] or 0) - (ref["latence"] or 0),
         "blocs_perdus": rows[-1]["perdus"], "coupures": rows[-1]["coupures"], "erreurs_ia": rows[-1]["erreurs"]}
    print(json.dumps(r, ensure_ascii=False, indent=1))
    (paths.logs_dir() / "endurance.json").write_text(json.dumps({"resume": r, "releves": rows}, indent=1), "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
