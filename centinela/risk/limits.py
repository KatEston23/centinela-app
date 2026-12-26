"""Límites de riesgo desde `config/limits.toml`."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from centinela.data.bars import Kind
from centinela.paths import CONFIG
from centinela.text import num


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


@dataclass(frozen=True)
class AccountState:
    """Situación de la cartera real en la divisa de la cuenta."""

    equity: float
    peak_equity: float
    day_pnl: float
    open_positions: int
    crypto_value: float


def braked(state: AccountState, limits: Limits) -> bool:
    return state.peak_equity > 0 and state.equity <= state.peak_equity * (1 - limits.drawdown_brake) + 1e-9


def entry_blocks(state: AccountState, kind: Kind, limits: Limits) -> list[str]:
    """Motivos por los que no se debe abrir una posición nueva (vacío = se puede)."""
    reasons: list[str] = []
    if braked(state, limits):
        fall = 1 - state.equity / state.peak_equity
        reasons.append(f"freno total: la cartera ha caído un {num(fall * 100, 1)} % desde su máximo")
    if state.day_pnl <= -limits.max_daily_loss * state.equity:
        reasons.append(f"pérdida diaria en el límite del {num(limits.max_daily_loss * 100, 1)} %")
    if state.open_positions >= limits.max_open_positions:
        reasons.append(f"ya hay {state.open_positions} posiciones abiertas (máximo {limits.max_open_positions})")
    if kind == "crypto" and state.crypto_value >= limits.max_crypto * state.equity - 1e-9:
        reasons.append(f"cripto en el límite del {num(limits.max_crypto * 100, 0)} % de la cartera")
    return reasons


def exit_blocks(state: AccountState) -> list[str]:
    """Salir siempre está permitido."""
    return []
