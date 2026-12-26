"""Umbrales del laboratorio. Se leen de `config/gates.toml`; el código nunca los modifica."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from centinela.paths import CONFIG


@dataclass(frozen=True)
class PartitionConfig:
    train: float
    validation: float
    holdout: float
    windows: int


@dataclass(frozen=True)
class F1:
    min_trades: int
    min_profit_factor: float


@dataclass(frozen=True)
class F2:
    min_trades: int
    min_positive_windows: float


@dataclass(frozen=True)
class F3:
    cost_factor: float


@dataclass(frozen=True)
class F4:
    min_positive_variants: float


@dataclass(frozen=True)
class F5:
    simulations: int
    max_p: float
    min_dsr: float
    seed: int


@dataclass(frozen=True)
class F6:
    max_drawdown_ratio: float


@dataclass(frozen=True)
class F8:
    min_weeks: int
    min_trades: int
    low_percentile: float
    high_percentile: float


@dataclass(frozen=True)
class Gates:
    partitions: PartitionConfig
    f1: F1
    f2: F2
    f3: F3
    f4: F4
    f5: F5
    f6: F6
    f8: F8


LABELS = {
    "F0": "Validez", "F1": "Entrenamiento", "F2": "Datos no vistos", "F3": "Costes", "F4": "Estabilidad",
    "F5": "Azar", "F6": "Reserva final", "F7": "Comprar y mantener", "F8": "Seguimiento", "F9": "Tu decisión",
}


def load(path: Path = CONFIG / "gates.toml") -> Gates:
    d = tomllib.loads(path.read_text(encoding="utf-8"))
    return Gates(
        PartitionConfig(**d["partitions"]), F1(**d["f1"]), F2(**d["f2"]), F3(**d["f3"]), F4(**d["f4"]),
        F5(**d["f5"]), F6(**d["f6"]), F8(**d["f8"]),
    )
