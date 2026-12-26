"""Límites de riesgo desde `config/limits.toml`."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from centinela.paths import CONFIG


@dataclass(frozen=True)
class Limits:
    risk_per_trade: float
    max_daily_loss: float
    max_position: float
    max_crypto: float
    max_open_positions: int
    drawdown_brake: float


def load(path: Path = CONFIG / "limits.toml") -> Limits:
    return Limits(**tomllib.loads(path.read_text(encoding="utf-8")))
