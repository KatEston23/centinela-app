"""A y B, escritos por separado, deben dar exactamente las mismas operaciones."""

import ast
import random
from pathlib import Path
from typing import Any

import pytest

from centinela.backtest import engine, reference
from centinela.backtest.costs import CostModel
from centinela.strategy import schema
from centinela.strategy.compile import compile_recipe
from tests.helpers import random_bars
from tests.random_recipes import random_recipe

COSTS = CostModel(commission_pct=0.0025, min_commission=1.0, half_spread_pct=0.0005, slippage_pct=0.0005,
                  fx_weekend_pct=0.01, reference_notional=300.0)


def same(a: Any, b: Any) -> None:
    assert len(a) == len(b)
    for x, y in zip(a, b, strict=True):
        assert (x.symbol, x.signal_index, x.entry_index, x.exit_index, x.reason, x.bars_held) == (
            y.symbol, y.signal_index, y.entry_index, y.exit_index, y.reason, y.bars_held)
        for field in ("entry_price", "exit_price", "stop_price", "net_return", "gross_return", "r_multiple"):
            assert getattr(x, field) == pytest.approx(getattr(y, field), abs=1e-9, rel=1e-9), field


def test_500_random_series() -> None:
    total = 0
    for seed in range(500):
        rng = random.Random(seed)
        bars = random_bars(seed, 300, vol=rng.choice([0.01, 0.03, 0.08]), kind=rng.choice(["equity", "crypto"]))
        plan = compile_recipe(random_recipe(rng), bars)
        start = rng.randrange(0, 100)
        end = rng.randrange(200, 301)
        a = engine.run(bars, plan, COSTS, start=start, end=end)
        same(a, reference.run(bars, plan, COSTS, start=start, end=end))
        total += len(a)
    assert total > 3000  # la comparación no está vacía


def test_reference_engine_imports_nothing_from_engine_a() -> None:
    tree = ast.parse(Path(reference.__file__).read_text())
    imported = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    imported += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    from_engine = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
                   and n.module == "centinela.backtest" and any(a.name == "engine" for a in n.names)]
    assert "centinela.backtest.engine" not in imported and not from_engine
    assert "centinela.backtest.costs" not in imported  # los costes también se calculan aparte


def test_same_inputs_same_result() -> None:
    bars = random_bars(3)
    plan = compile_recipe(schema.parse({
        "id": "t", "name": "t", "description": "t", "entry": [{"block": "breakout_high", "n": 10}],
        "exit": {"stop": {"type": "atr", "n": 14, "mult": 2}, "max_bars": 10},
    }), bars)
    assert engine.run(bars, plan, COSTS) == engine.run(bars, plan, COSTS)
