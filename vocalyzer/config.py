"""Paramètres typés, modes de performance et conversion vers/depuis JSON."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, is_dataclass
from typing import Any

SR = 48_000          # fréquence interne de toute la chaîne audio
FRAME = 480          # trame de base : 10 ms à 48 kHz


@dataclass
class Engine:
    """Réglages du moteur IA. Les durées sont en trames de 10 ms."""
    block: int = 16
    context: int = 200
    crossfade: int = 4
    index_rate: float = 0.3
    safety_ms: float = 25.0   # réserve anti-saccades avant la sortie
    lookahead: int = 4        # trames futures entendues par l'IA avant de synthétiser


# Dimensionnés sur une RTX 4070 Laptop réelle : ~75 à 110 ms de calcul par bloc.
MODES: dict[str, Engine] = {
    "ULTRA LOW LATENCY": Engine(block=12, context=100, crossfade=2, index_rate=0.0, safety_ms=20, lookahead=2),
    "BALANCED": Engine(block=16, context=200, crossfade=4, index_rate=0.3, safety_ms=25, lookahead=4),
    "ULTRA QUALITY": Engine(block=20, context=300, crossfade=4, index_rate=0.5, safety_ms=30, lookahead=8),
}
CUSTOM = "CUSTOM"


@dataclass
class Voice:
    pitch: float = 0.0        # demi-tons
    formant: float = 0.0      # demi-tons
    envelope: float = 0.8     # 1 = suit exactement le volume du micro
    idle_skip: bool = False   # repos de l'IA pendant les silences (économie de GPU)


@dataclass
class EqBand:
    on: bool = True
    freq: float = 1000.0
    gain: float = 0.0
    q: float = 1.0


def _eq() -> list[EqBand]:
    return [EqBand(freq=f) for f in (120.0, 400.0, 1200.0, 3500.0, 9000.0)]


@dataclass
class Effects:
    input_gain: float = 0.0
    gate_on: bool = False
    gate_db: float = -50.0
    denoise_on: bool = False
    denoise_strength: float = 0.7
    dereverb_on: bool = False
    dereverb_strength: float = 0.5
    shift_on: bool = False
    shift_semitones: float = 0.0
    eq_on: bool = False
    eq: list[EqBand] = field(default_factory=_eq)
    tone_on: bool = False
    bass_db: float = 0.0
    treble_db: float = 0.0
    comp_on: bool = False
    comp_threshold: float = -20.0
    comp_ratio: float = 3.0
    comp_attack: float = 5.0
    comp_release: float = 80.0
    comp_makeup: float = 0.0
    norm_on: bool = False
    norm_target: float = -20.0
    output_gain: float = 0.0
    limiter_on: bool = True
    limiter_ceiling: float = -1.0


@dataclass
class Routing:
    """Périphériques, désignés par « API|nom » (stable entre deux démarrages)."""
    input: str = ""
    output: str = ""
    monitor: str = ""
    monitor_on: bool = False
    monitor_gain: float = -6.0
    aux: str = ""
    aux_on: bool = False
    aux_gain: float = -12.0
    exclusive: bool = False


@dataclass
class Settings:
    mode: str = "BALANCED"
    custom: Engine = field(default_factory=Engine)
    voice: Voice = field(default_factory=Voice)
    effects: Effects = field(default_factory=Effects)
    routing: Routing = field(default_factory=Routing)
    profile_id: int = 0
    record_format: str = "wav"
    soundboard_gain: float = -6.0
    hotkeys: dict[str, str] = field(default_factory=lambda: {
        "bypass": "Ctrl+Alt+B", "mute": "Ctrl+Alt+M", "start_stop": "Ctrl+Alt+S",
        "next_profile": "Ctrl+Alt+N", "stop_sounds": "Ctrl+Alt+X"})
    wizard_done: bool = False

    def engine(self) -> Engine:
        return self.custom if self.mode == CUSTOM else MODES.get(self.mode, MODES["BALANCED"])


def to_dict(obj: Any) -> dict:
    return asdict(obj)


def from_dict(cls, data: dict):
    """Reconstruction tolérante : clés inconnues ignorées, clés absentes par défaut,
    valeurs de mauvais type remplacées par la valeur par défaut."""
    obj = cls()
    for f in fields(cls):
        if f.name not in data:
            continue
        cur, val = getattr(obj, f.name), data[f.name]
        if is_dataclass(cur) and isinstance(val, dict):
            val = from_dict(type(cur), val)
        elif isinstance(cur, list) and cur and is_dataclass(cur[0]) and isinstance(val, list):
            val = [from_dict(type(cur[0]), v) for v in val if isinstance(v, dict)]
        elif isinstance(cur, dict) and isinstance(val, dict):
            val = {**cur, **val}
        elif isinstance(cur, bool) or isinstance(val, bool):
            if type(cur) is not type(val):
                continue
        elif isinstance(cur, float) and isinstance(val, (int, float)):
            val = float(val)
        elif type(cur) is not type(val):
            continue
        setattr(obj, f.name, val)
    return obj
