"""Motor A. Señal al cierre de `i`, entrada en la apertura de `i+1`, solo largos.

`open_position` y `advance` son la única definición de la mecánica: las usa el laboratorio y
también el seguimiento en vivo, así que ambos no pueden divergir.
"""

import math
from dataclasses import dataclass, replace

import numpy as np

from centinela.backtest.costs import CostModel
from centinela.backtest.types import Reason, Trade
from centinela.data.bars import Bars
from centinela.strategy.compile import SignalPlan

__all__ = ["Exit", "Position", "Trade", "advance", "close_trade", "open_position", "run"]


@dataclass(frozen=True)
class Position:
    entry_price: float
    initial_stop: float
    stop: float
    target: float | None
    highest_close: float
    bars_held: int  # velas completas en cartera; 0 en la vela de entrada


@dataclass(frozen=True)
class Exit:
    price: float
    reason: Reason
    bars_held: int


def open_position(price: float, plan: SignalPlan, i: int) -> Position | None:
    """Posición abierta a `price` por la señal de la vela `i`; None si no hay stop válido."""
    if plan.stop_pct is not None:
        distance = price * plan.stop_pct
    else:
        assert plan.stop_dist is not None
        distance = float(plan.stop_dist[i])
    if not (math.isfinite(distance) and 0 < distance < price):
        return None
    target = None
    if plan.target_r is not None:
        target = price + plan.target_r * distance
    elif plan.target_pct is not None:
        target = price * (1 + plan.target_pct)
    return Position(price, price - distance, price - distance, target, -math.inf, 0)


def advance(
    position: Position, o: float, h: float, low: float, c: float, plan: SignalPlan, j: int
) -> tuple[Position, Exit | None]:
    """Procesa una vela para una posición abierta. Si toca stop y objetivo, cuenta el stop."""
    held = position.bars_held
    timed_out = plan.max_bars is not None and held >= plan.max_bars
    stop, target = position.stop, position.target
    out: Exit | None = None
    if held > 0 and o <= stop:
        out = Exit(o, "stop", held)
    elif held > 0 and target is not None and o >= target:
        out = Exit(o, "target", held)
    elif timed_out:
        out = Exit(o, "time", held)
    elif low <= stop:
        out = Exit(stop, "stop", held)
    elif target is not None and h >= target:
        out = Exit(target, "target", held)
    if out is not None:
        return position, out

    highest = max(position.highest_close, c)
    if plan.trail_pct is not None:
        stop = max(stop, highest * (1 - plan.trail_pct))
    elif plan.trail_dist is not None and math.isfinite(plan.trail_dist[j]):
        stop = max(stop, highest - float(plan.trail_dist[j]))
    return replace(position, stop=stop, highest_close=highest, bars_held=held + 1), None


def close_trade(
    bars: Bars, position: Position, out: Exit, costs: CostModel, signal: int, entry: int, exit_: int
) -> Trade:
    days = bars.frame.index
    entry_day, exit_day = days[entry], days[exit_]
    buy = position.entry_price * (1 + costs.price_penalty)
    sell = out.price * (1 - costs.price_penalty)
    paid = buy * (1 + costs.fee_rate(np.datetime64(entry_day, "D")))
    received = sell * (1 - costs.fee_rate(np.datetime64(exit_day, "D")))
    net = received / paid - 1
    risk = (position.entry_price - position.initial_stop) / position.entry_price
    return Trade(
        symbol=bars.symbol, kind=bars.kind, signal_index=signal, entry_index=entry, exit_index=exit_,
        entry_date=f"{entry_day:%Y-%m-%d}", exit_date=f"{exit_day:%Y-%m-%d}",
        entry_price=position.entry_price, exit_price=out.price, stop_price=position.initial_stop,
        target_price=position.target, reason=out.reason, bars_held=out.bars_held,
        gross_return=out.price / position.entry_price - 1, net_return=net, r_multiple=net / risk,
    )


def run(bars: Bars, plan: SignalPlan, costs: CostModel, *, start: int = 0, end: int | None = None) -> list[Trade]:
    """Operaciones de un símbolo con señales en [start, end) y sin ver datos desde `end`."""
    end = len(bars) if end is None else min(end, len(bars))
    o, h, low, c = (bars.frame[x].to_numpy().tolist() for x in ("open", "high", "low", "close"))
    signals = plan.entry.tolist()
    trades: list[Trade] = []
    position: Position | None = None
    signal = entry = 0
    for j in range(max(start, 0), end):
        if position is None:
            if j - 1 < start or j < 1 or not signals[j - 1]:
                continue
            position = open_position(o[j], plan, j - 1)
            if position is None:
                continue
            signal, entry = j - 1, j
        position, out = advance(position, o[j], h[j], low[j], c[j], plan, j)
        if out is not None:
            trades.append(close_trade(bars, position, out, costs, signal, entry, j))
            position = None
    if position is not None:
        last = Exit(c[end - 1], "end", end - 1 - entry)
        trades.append(close_trade(bars, position, last, costs, signal, entry, end - 1))
    return trades
