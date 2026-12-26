"""Cartera sobre las operaciones de varios símbolos: caja + posiciones = patrimonio en cada vela."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np
import pandas as pd

from centinela.backtest.costs import Costs
from centinela.backtest.types import Trade
from centinela.data.bars import Bars, Kind
from centinela.indicators.core import Array


@dataclass
class OpenLot:
    trade: Trade
    units: float
    value: float


class Allocator(Protocol):
    def notional(self, trade: Trade, equity: float, cash: float, open_lots: Sequence[OpenLot]) -> float:
        """Importe a comprar (0 = no se abre)."""
        ...


@dataclass(frozen=True)
class FixedFraction:
    fraction: float
    max_positions: int

    def notional(self, trade: Trade, equity: float, cash: float, open_lots: Sequence[OpenLot]) -> float:
        if len(open_lots) >= self.max_positions:
            return 0.0
        return self.fraction * equity


@dataclass(frozen=True)
class Curve:
    dates: list[str]
    cash: Array
    positions: Array
    equity: Array
    taken: list[Trade]
    max_open: int

    @property
    def kinds(self) -> set[Kind]:
        return {t.kind for t in self.taken}


def simulate(
    trades: Sequence[Trade], bars: dict[str, Bars], costs: Costs, allocator: Allocator,
    *, start: str | None = None, end: str | None = None,
) -> Curve:
    """Patrimonio diario empezando en 1. Ignora las divisas: trabaja en rentabilidades."""
    calendar = pd.DatetimeIndex(sorted(set().union(*(b.frame.index for b in bars.values()))))
    if start is not None:
        calendar = calendar[calendar >= pd.Timestamp(start)]
    if end is not None:
        calendar = calendar[calendar <= pd.Timestamp(end)]
    days = [f"{d:%Y-%m-%d}" for d in calendar]
    closes = {s: b.frame["close"].reindex(calendar).ffill().to_numpy() for s, b in bars.items()}

    entries: dict[str, list[Trade]] = {}
    for trade in sorted(trades, key=lambda t: (t.entry_date, t.symbol)):
        entries.setdefault(trade.entry_date, []).append(trade)

    cash = 1.0
    lots: list[OpenLot] = []
    cash_line, position_line, equity_line = (np.zeros(len(days)) for _ in range(3))
    taken: list[Trade] = []
    max_open = 0
    last_equity = 1.0
    for i, day in enumerate(days):
        for trade in entries.get(day, []):
            model = costs[trade.kind]
            fee = model.fee_rate(np.datetime64(day))
            wanted = allocator.notional(trade, last_equity, cash, lots)
            amount = min(wanted, cash / (1 + fee))
            if amount <= 1e-12:
                continue
            units = amount / (trade.entry_price * (1 + model.price_penalty))
            cash -= amount * (1 + fee)
            lots.append(OpenLot(trade, units, amount))
            taken.append(trade)
        max_open = max(max_open, len(lots))
        for lot in [x for x in lots if x.trade.exit_date == day]:
            model = costs[lot.trade.kind]
            price = lot.trade.exit_price * (1 - model.price_penalty)
            cash += lot.units * price * (1 - model.fee_rate(np.datetime64(day)))
            lots.remove(lot)
        for lot in lots:
            lot.value = lot.units * float(closes[lot.trade.symbol][i])
        held = sum(lot.value for lot in lots)
        cash_line[i], position_line[i], equity_line[i] = cash, held, cash + held
        last_equity = cash + held
    return Curve(days, cash_line, position_line, equity_line, taken, max_open)
