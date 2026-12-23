"""Mesure réelle du trajet « écriture dans le câble virtuel -> lecture par une application »."""
from __future__ import annotations

import time

import numpy as np

from ..config import SR


def paired_input(devs: dict, output_id: str) -> str:
    name = output_id.partition("|")[2].lower()
    if "input" not in name:
        raise RuntimeError("Choisissez d'abord « CABLE Input » comme sortie.")
    want = name.split("(")[0].replace("input", "output").strip()
    for d in devs["inputs"]:
        if d["name"].lower().startswith(want):
            return d["id"]
    raise RuntimeError("L'entrée correspondante du câble (« CABLE Output ») est introuvable.")


def measure(backend, output_id: str, repeats: int = 5) -> dict:
    n = SR // 10
    t = np.arange(n) / SR
    chirp = (0.4 * np.sin(2 * np.pi * (500 * t + 25000 * t * t)) * np.hanning(n)).astype(np.float32)
    period = SR // 2
    track = np.zeros(period * repeats, np.float32)
    for k in range(repeats):
        track[k * period + 4800: k * period + 4800 + n] = chirp
    sent, got = [], []
    state = {"pos": 0}

    def play(count, _):
        p = state["pos"]
        sent.append((time.perf_counter(), p))
        out = np.zeros(count, np.float32)
        seg = track[p: p + count]
        out[: len(seg)] = seg
        state["pos"] = p + count
        return out

    inp = backend.open_input(paired_input(backend.devices(), output_id),
                             lambda x, _: got.append((time.perf_counter(), x)))
    out = None
    try:
        out = backend.open_output(output_id, play)
        end = time.time() + repeats * 0.5 + 5
        while state["pos"] < len(track) + SR // 2 and time.time() < end:
            time.sleep(0.05)
    finally:
        inp.close()
        if out:
            out.close()
    if not got or not sent:
        raise RuntimeError("Aucun son reçu depuis le câble virtuel.")
    rec = np.concatenate([x for _, x in got])
    ends = np.cumsum([len(x) for _, x in got])
    lats = []
    corr = np.abs(np.correlate(rec, chirp, "valid")) if len(rec) >= n else np.zeros(1)
    if corr.max() < 0.1 * float(chirp @ chirp):
        raise RuntimeError("Signal de test non retrouvé : vérifiez que le câble n'est pas en sourdine.")
    for k in range(repeats):
        s = k * period + 4800
        tx = next((a for (a, p), (_, q) in zip(sent, sent[1:]) if p <= s < q), None)
        cand = np.nonzero(corr > 0.6 * corr.max())[0]
        if tx is None or not len(cand):
            continue
        times = np.array([got[int(np.searchsorted(ends, c, "right"))][0] for c in cand])
        good = times[(times > tx) & (times < tx + 0.45)]
        if len(good):
            lats.append((good[0] - tx) * 1000)
    if not lats:
        raise RuntimeError("Mesure impossible : signal reçu hors délai.")
    return {"median_ms": round(float(np.median(lats)), 1), "max_ms": round(max(lats), 1), "essais": len(lats)}
