import math
import random
from dataclasses import replace

import numpy as np
import pytest

from centinela.backtest import costs as c
from centinela.backtest import engine, metrics, portfolio
from centinela.strategy.compile import compile_recipe
from tests.helpers import random_bars
from tests.random_recipes import random_recipe


def test_minimum_commission_weighs_on_small_orders() -> None:
    model = c.CostModel(commission_pct=0.0025, min_commission=1.0, reference_notional=100.0)
    assert model.commission_rate == pytest.approx(0.01)
    assert replace(model, reference_notional=1000.0).commission_rate == pytest.approx(0.0025)


def test_weekend_exchange_fee_depends_on_the_day() -> None:
    model = c.CostModel(commission_pct=0.001, fx_weekend_pct=0.01)
    saturday, monday = np.datetime64("2026-12-26"), np.datetime64("2026-12-28")
    assert model.fee_rate(saturday) == pytest.approx(0.011)
    assert model.fee_rate(monday) == pytest.approx(0.001)


def test_config_has_revolut_metal_values() -> None:
    models = c.load()
    equity, crypto = models["equity"], models["crypto"]
    assert (equity.commission_pct, equity.min_commission, equity.free_orders_per_month) == (0.0025, 1.0, 10)
    assert (crypto.commission_pct, crypto.min_commission, crypto.free_orders_per_month) == (0.0009, 0.0, 0)
    assert equity.fx_weekend_pct == 0.01 and crypto.fx_weekend_pct == 0.0
    assert equity.half_spread_pct > 0 and crypto.slippage_pct > 0


def test_stressed_costs_double_and_remove_free_orders() -> None:
    base = c.load()["equity"]
    hard = base.stressed()
    assert hard.commission_pct == 2 * base.commission_pct and hard.min_commission == 2 * base.min_commission
    assert hard.half_spread_pct == 2 * base.half_spread_pct and hard.slippage_pct == 2 * base.slippage_pct
    assert hard.free_orders_per_month == 0


def sample_trades(seed: int, model: c.CostModel) -> list[engine.Trade]:
    rng = random.Random(seed)
    bars = random_bars(seed, 300)
    return engine.run(bars, compile_recipe(random_recipe(rng), bars), model)


def test_more_costs_never_improve_the_same_trades() -> None:
    cheap = c.CostModel(commission_pct=0.001, half_spread_pct=0.0002, slippage_pct=0.0002)
    for seed in range(40):
        a, b = sample_trades(seed, cheap), sample_trades(seed, cheap.stressed())
        assert [(t.entry_index, t.exit_index) for t in a] == [(t.entry_index, t.exit_index) for t in b]
        assert all(y.net_return < x.net_return for x, y in zip(a, b, strict=True))


def test_free_orders_go_to_the_first_ten_of_each_month() -> None:
    model = c.load()["equity"]
    trades: list[engine.Trade] = []
    for seed in range(8):
        trades += sample_trades(seed, model)
    adjusted = c.apply_free_orders(trades, {"equity": model})
    assert len(adjusted) == len(trades)
    used: dict[str, int] = {}
    for t in trades:
        for day in (t.entry_date, t.exit_date):
            used[day[:7]] = used.get(day[:7], 0) + 1
    free_orders = sum(min(10, n) for n in used.values())
    paid = {id(a): b for a, b in zip(trades, sorted_like(trades, adjusted), strict=True)}
    improved = sum(paid[id(t)].net_return > t.net_return for t in trades)
    assert 0 < improved <= free_orders
    assert all(paid[id(t)].net_return >= t.net_return for t in trades)


def sorted_like(original: list[engine.Trade], adjusted: list[engine.Trade]) -> list[engine.Trade]:
    lookup = {(t.symbol, t.signal_index): t for t in adjusted}
    return [lookup[(t.symbol, t.signal_index)] for t in original]


def test_cash_plus_positions_equals_equity_every_day() -> None:
    model = c.load()["equity"]
    universe = [random_bars(s, 400, symbol=f"S{s}") for s in range(6)]
    trades = []
    for b in universe:
        trades += engine.run(b, compile_recipe(random_recipe(random.Random(7)), b), model)
    curve = portfolio.simulate(trades, {b.symbol: b for b in universe}, {"equity": model},
                               portfolio.FixedFraction(0.25, max_positions=3))
    assert len(curve.equity) == 400
    np.testing.assert_allclose(curve.cash + curve.positions, curve.equity, rtol=0, atol=1e-9)
    assert (curve.cash >= -1e-9).all()
    assert curve.max_open <= 3
    assert curve.equity[0] == 1.0


def test_single_position_portfolio_matches_trade_return() -> None:
    model = c.CostModel(commission_pct=0.01, half_spread_pct=0.001)
    bars = random_bars(2, 200)
    trades = sample = engine.run(bars, compile_recipe(random_recipe(random.Random(1)), bars), model)[:1]
    assert sample
    curve = portfolio.simulate(trades, {bars.symbol: bars}, {"equity": model},
                               portfolio.FixedFraction(0.5, max_positions=1))
    fee = model.fee_rate(np.datetime64(trades[0].entry_date))
    assert curve.equity[-1] == pytest.approx(1 + 0.5 * (1 + fee) * trades[0].net_return)


def test_metrics_by_hand() -> None:
    returns = [0.10, -0.05, 0.20, -0.05]
    assert metrics.expectancy(returns) == pytest.approx(0.05)
    assert metrics.profit_factor(returns) == pytest.approx(3.0)
    assert metrics.win_rate(returns) == 0.5
    assert metrics.max_drawdown(np.array([1.0, 1.2, 0.9, 1.1, 0.6, 1.5])) == pytest.approx(0.5)
    deviation = math.sqrt((0.05**2 + 0.10**2 + 0.15**2 + 0.10**2) / 3)
    assert metrics.trade_sharpe(returns) == pytest.approx(0.05 / deviation)
    assert metrics.cagr(np.array([1.0, 1.21]), years=2) == pytest.approx(0.1)
    assert metrics.return_over_drawdown(np.array([1.0, 2.0, 1.0, 3.0])) == pytest.approx(2.0 / 0.5)


def test_metrics_of_nothing() -> None:
    assert metrics.expectancy([]) == 0
    assert metrics.profit_factor([]) == 0
    assert metrics.profit_factor([0.1]) == metrics.NO_LOSSES
    assert metrics.trade_sharpe([0.1]) == 0
    assert metrics.max_drawdown(np.array([1.0, 1.1])) == 0
