# mypy: disable-error-code="comparison-overlap"
"""Casos calculados a mano. Cada vela es (apertura, máximo, mínimo, cierre)."""

from collections.abc import Callable

import numpy as np
import pytest

from centinela.backtest import engine, reference
from centinela.backtest.costs import NO_COSTS, CostModel
from centinela.backtest.types import Trade
from centinela.data.bars import Bars
from centinela.strategy.compile import SignalPlan
from tests.helpers import make_bars

Runner = Callable[..., list[Trade]]
ENGINES: list[Runner] = [engine.run, reference.run]


def bars(*rows: tuple[float, float, float, float]) -> Bars:
    o, h, low, c = (list(x) for x in zip(*rows, strict=True))
    return make_bars(c, opens=o, highs=h, lows=low)


def plan(
    n: int, signals: tuple[int, ...] = (0,), *, stop_pct: float = 0.1, target_r: float | None = None,
    trail_pct: float | None = None, max_bars: int | None = None,
) -> SignalPlan:
    entry = np.zeros(n, dtype=bool)
    entry[list(signals)] = True
    return SignalPlan(entry, None, stop_pct, target_r, None, None, trail_pct, max_bars)


FLAT = (100.0, 101.0, 99.0, 100.0)


@pytest.fixture(params=ENGINES, ids=["A", "B"])
def run(request: pytest.FixtureRequest) -> Runner:
    runner: Runner = request.param
    return runner


def test_entry_is_next_open_and_stop_fills_at_stop(run: Runner) -> None:
    data = bars(FLAT, (102, 103, 101, 102), (101, 102, 90, 95))
    (t,) = run(data, plan(3), NO_COSTS)
    assert (t.signal_index, t.entry_index, t.exit_index, t.reason) == (0, 1, 2, "stop")
    assert t.entry_price == 102
    assert t.exit_price == pytest.approx(91.8)
    assert t.net_return == pytest.approx(-0.1)
    assert t.r_multiple == pytest.approx(-1)


def test_target(run: Runner) -> None:
    data = bars(FLAT, (100, 105, 99, 104), (104, 125, 103, 118))
    (t,) = run(data, plan(3, target_r=2), NO_COSTS)
    assert (t.reason, t.exit_price, t.r_multiple) == ("target", pytest.approx(120), pytest.approx(2))


def test_stop_wins_when_one_bar_touches_both(run: Runner) -> None:
    data = bars(FLAT, (100, 101, 99, 100), (100, 130, 80, 100))
    (t,) = run(data, plan(3, target_r=2), NO_COSTS)
    assert (t.reason, t.exit_price) == ("stop", pytest.approx(90))


def test_entry_bar_itself_can_stop(run: Runner) -> None:
    data = bars(FLAT, (100, 130, 80, 100), FLAT)
    (t,) = run(data, plan(3, target_r=2), NO_COSTS)
    assert (t.entry_index, t.exit_index, t.reason) == (1, 1, "stop")


def test_gap_below_stop_exits_at_the_open(run: Runner) -> None:
    data = bars(FLAT, (100, 101, 99, 100), (70, 75, 65, 72))
    (t,) = run(data, plan(3), NO_COSTS)
    assert (t.reason, t.exit_price, t.r_multiple) == ("stop", 70, pytest.approx(-3))


def test_gap_above_target_exits_at_the_open(run: Runner) -> None:
    data = bars(FLAT, (100, 101, 99, 100), (140, 141, 85, 90))
    (t,) = run(data, plan(3, target_r=2), NO_COSTS)
    assert (t.reason, t.exit_price) == ("target", 140)


def test_time_exit_is_at_the_open_after_max_bars(run: Runner) -> None:
    data = bars(FLAT, FLAT, (101, 102, 100, 101), (103, 104, 102, 103), FLAT)
    (t,) = run(data, plan(5, max_bars=2), NO_COSTS)
    assert (t.entry_index, t.exit_index, t.reason, t.exit_price, t.bars_held) == (1, 3, "time", 103, 2)


def test_trailing_stop_rises_with_closes_and_applies_next_bar(run: Runner) -> None:
    # entrada 100, stop inicial 90. Cierre 120 → stop 108 para la vela siguiente
    data = bars(FLAT, (100, 121, 99, 120), (119, 120, 110, 115), (112, 113, 105, 106))
    (t,) = run(data, plan(4, trail_pct=0.1), NO_COSTS)
    assert (t.exit_index, t.reason) == (3, "stop")
    assert t.exit_price == pytest.approx(108)
    assert t.stop_price == pytest.approx(90)  # se conserva el inicial para medir R


def test_open_position_closes_at_last_close(run: Runner) -> None:
    data = bars(FLAT, FLAT, (100, 106, 99, 105))
    (t,) = run(data, plan(3), NO_COSTS)
    assert (t.reason, t.exit_price, t.exit_index) == ("end", 105, 2)


def test_signal_on_last_bar_does_not_trade(run: Runner) -> None:
    assert run(bars(FLAT, FLAT), plan(2, (1,)), NO_COSTS) == []


def test_one_position_at_a_time_and_reentry_after_exit(run: Runner) -> None:
    data = bars(FLAT, FLAT, (100, 101, 80, 85), (85, 86, 84, 85), (85, 86, 84, 85))
    trades = run(data, plan(5, (0, 1, 2), stop_pct=0.1), NO_COSTS)
    # la señal de la vela 1 se ignora (ya hay posición al cierre); la de la 2 entra en la apertura de la 3
    assert [(t.entry_index, t.reason) for t in trades] == [(1, "stop"), (3, "end")]


def test_window_limits_signals_and_data(run: Runner) -> None:
    data = bars(FLAT, FLAT, FLAT, (100, 111, 99, 110), (110, 140, 109, 130))
    trades = run(data, plan(5, (0, 2)), NO_COSTS, start=2, end=4)
    assert [(t.signal_index, t.exit_index, t.reason) for t in trades] == [(2, 3, "end")]
    assert trades[0].exit_price == 110


def test_costs_on_both_sides(run: Runner) -> None:
    costs = CostModel(commission_pct=0.01, min_commission=0.0, half_spread_pct=0.002, slippage_pct=0.003)
    data = bars(FLAT, FLAT, (100, 111, 99, 110))
    (t,) = run(data, plan(3), costs)
    buy, sell = 100 * 1.005, 110 * 0.995
    assert t.net_return == pytest.approx(sell * 0.99 / (buy * 1.01) - 1)
    assert t.gross_return == pytest.approx(0.1)
