"""Tamaño por riesgo: se arriesga una fracción fija del patrimonio entre la entrada y el stop."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from centinela.backtest.portfolio import OpenLot
from centinela.backtest.types import Trade
from centinela.data.bars import Kind
from centinela.risk.limits import Limits


@dataclass(frozen=True)
class Size:
    notional: float  # en la divisa de la cuenta
    binding: str  # qué límite ha decidido


class SizingError(Exception):
    pass


def position_notional(
    *, equity: float, cash: float, entry: float, stop: float, kind: Kind, limits: Limits,
    crypto_value: float = 0.0,
) -> Size:
    """Importe máximo que respeta todos los límites. Entrada y stop en la misma divisa."""
    if not all(math.isfinite(x) for x in (equity, cash, entry, stop, crypto_value)):
        raise SizingError("datos no numéricos")
    if entry <= 0 or stop <= 0 or equity <= 0:
        raise SizingError("precio y patrimonio deben ser positivos")
    if stop >= entry:
        raise SizingError("el stop debe quedar por debajo de la entrada")
    stop_distance = (entry - stop) / entry
    candidates = {
        "riesgo por operación": equity * limits.risk_per_trade / stop_distance,
        "posición máxima": equity * limits.max_position,
        "efectivo disponible": cash,
    }
    if kind == "crypto":
        candidates["límite de cripto"] = equity * limits.max_crypto - crypto_value
    binding = min(candidates, key=lambda k: candidates[k])
    return Size(max(0.0, candidates[binding]), binding)


def size_fraction(*, entry: float, stop: float, kind: Kind, limits: Limits) -> Size:
    """Sin cartera cargada no se inventa un capital: el tamaño es una fracción del patrimonio."""
    return position_notional(equity=1.0, cash=1.0, entry=entry, stop=stop, kind=kind, limits=limits)


@dataclass(frozen=True)
class RiskAllocator:
    """El mismo tamaño que se recomienda en vivo, aplicado a la cartera del laboratorio."""

    limits: Limits

    def notional(self, trade: Trade, equity: float, cash: float, open_lots: Sequence[OpenLot]) -> float:
        if len(open_lots) >= self.limits.max_open_positions:
            return 0.0
        crypto = sum(lot.value for lot in open_lots if lot.trade.kind == "crypto")
        return position_notional(
            equity=equity, cash=max(cash, 0.0), entry=trade.entry_price, stop=trade.stop_price,
            kind=trade.kind, limits=self.limits, crypto_value=crypto,
        ).notional
