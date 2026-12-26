"""Motor B: contraste del motor A. Bucle deliberadamente simple, escrito aparte.

No importa nada del motor A ni del modelo de costes; solo comparte los tipos de datos.
"""

from typing import Any

from centinela.backtest.types import Trade
from centinela.data.bars import Bars
from centinela.strategy.compile import SignalPlan


def run(bars: Bars, plan: SignalPlan, costs: Any, *, start: int = 0, end: int | None = None) -> list[Trade]:
    rows = bars.frame.to_dict("records")
    dates = list(bars.frame.index)
    last = len(rows) if end is None else min(end, len(rows))
    result: list[Trade] = []
    free_from = 0  # primera vela cuyo cierre nos encuentra sin posición

    for signal in range(max(start, 0), last - 1):
        if signal < free_from or not plan.entry[signal]:
            continue
        entry = signal + 1
        price = rows[entry]["open"]

        if plan.stop_pct is None:
            assert plan.stop_dist is not None
            distance = plan.stop_dist[signal]
        else:
            distance = price * plan.stop_pct
        if not (distance > 0 and distance < price):  # NaN también cae aquí
            continue
        initial = price - distance

        target = None
        if plan.target_r is not None:
            target = price + distance * plan.target_r
        elif plan.target_pct is not None:
            target = price + price * plan.target_pct

        stop = initial
        best_close = None
        exit_index, exit_price, reason = last - 1, rows[last - 1]["close"], "end"
        for j in range(entry, last):
            bar = rows[j]
            after_entry = j > entry
            if after_entry and bar["open"] <= stop:
                exit_index, exit_price, reason = j, bar["open"], "stop"
                break
            if after_entry and target is not None and bar["open"] >= target:
                exit_index, exit_price, reason = j, bar["open"], "target"
                break
            if plan.max_bars is not None and j - entry >= plan.max_bars:
                exit_index, exit_price, reason = j, bar["open"], "time"
                break
            if bar["low"] <= stop:
                exit_index, exit_price, reason = j, stop, "stop"
                break
            if target is not None and bar["high"] >= target:
                exit_index, exit_price, reason = j, target, "target"
                break
            if best_close is None or bar["close"] > best_close:
                best_close = bar["close"]
            if plan.trail_pct is not None:
                candidate = best_close - best_close * plan.trail_pct
            elif plan.trail_dist is not None:
                candidate = best_close - plan.trail_dist[j]
            else:
                continue
            if candidate > stop:  # falso si es NaN
                stop = float(candidate)

        def fee(day: Any) -> float:
            weekend = costs.fx_weekend_pct if day.weekday() >= 5 else 0.0
            return float(max(costs.commission_pct, costs.min_commission / costs.reference_notional) + weekend)

        slip = costs.half_spread_pct + costs.slippage_pct
        spent = price * (1 + slip) + price * (1 + slip) * fee(dates[entry])
        got = exit_price * (1 - slip) - exit_price * (1 - slip) * fee(dates[exit_index])
        net = (got - spent) / spent
        result.append(Trade(
            symbol=bars.symbol, kind=bars.kind, signal_index=signal, entry_index=entry, exit_index=exit_index,
            entry_date=dates[entry].strftime("%Y-%m-%d"), exit_date=dates[exit_index].strftime("%Y-%m-%d"),
            entry_price=float(price), exit_price=float(exit_price), stop_price=float(initial),
            target_price=None if target is None else float(target), reason=reason,  # type: ignore[arg-type]
            bars_held=exit_index - entry, gross_return=float(exit_price / price - 1),
            net_return=float(net), r_multiple=float(net * price / distance),
        ))
        if reason == "end":
            break
        free_from = exit_index
    return result
