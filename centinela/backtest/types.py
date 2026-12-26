"""Tipos compartidos por los dos motores (solo datos, sin lógica)."""

from dataclasses import dataclass
from typing import Literal

from centinela.data.bars import Kind

Reason = Literal["stop", "target", "time", "end"]


@dataclass(frozen=True)
class Trade:
    symbol: str
    kind: Kind
    signal_index: int
    entry_index: int
    exit_index: int
    entry_date: str  # ISO, fecha de la sesión
    exit_date: str
    entry_price: float  # precio de mercado, sin costes
    exit_price: float
    stop_price: float  # stop inicial
    target_price: float | None
    reason: Reason
    bars_held: int
    gross_return: float
    net_return: float  # tras comisión, horquilla, deslizamiento y cambio
    r_multiple: float  # rentabilidad neta / riesgo inicial
