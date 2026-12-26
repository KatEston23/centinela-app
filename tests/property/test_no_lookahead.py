"""Prueba de futuro: cambiar las velas posteriores a `i` no altera nada hasta `i`."""

from typing import Any, get_args

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from centinela.data.bars import Bars
from centinela.strategy import schema
from centinela.strategy.blocks import evaluate
from centinela.strategy.compile import compile_recipe
from tests.helpers import random_bars

SAMPLES: dict[str, dict[str, Any]] = {
    "close_above_sma": {"n": 20},
    "close_below_sma": {"n": 20},
    "sma_cross_up": {"fast": 5, "slow": 20},
    "sma_rising": {"n": 20, "bars": 5},
    "breakout_high": {"n": 20},
    "rsi_below": {"n": 2, "level": 20},
    "momentum_above": {"lookback": 60, "skip": 10},
    "month_start": {},
    "pullback": {"n": 10},
    "consecutive_down": {"n": 3},
    "volume_above": {"n": 10, "ratio": 1.2},
    "bb_squeeze_breakout": {"n": 20, "k": 2.0, "lookback": 40, "pct": 0.5},
}
N = 260


def test_every_block_is_covered() -> None:
    declared = {get_args(m.model_fields["block"].annotation)[0] for m in schema.BLOCK_MODELS}
    assert declared == set(SAMPLES)


def mutate_future(bars: Bars, i: int, seed: int) -> Bars:
    other = random_bars(seed + 10_000, len(bars), vol=0.08)
    frame = bars.frame.copy()
    frame.iloc[i + 1 :] = other.frame.iloc[i + 1 :].to_numpy()
    return Bars(bars.symbol, bars.currency, bars.kind, frame)


def block(name: str) -> schema.Block:
    spec = schema.parse({
        "id": "t", "name": "t", "description": "t",
        "entry": [{"block": name, **SAMPLES[name]}],
        "exit": {"stop": {"type": "percent", "pct": 0.1}},
    })
    return spec.entry[0]


@pytest.mark.parametrize("name", sorted(SAMPLES))
@settings(max_examples=25, deadline=None)
@given(i=st.integers(min_value=0, max_value=N - 2), seed=st.integers(min_value=0, max_value=1000))
def test_block_ignores_the_future(name: str, i: int, seed: int) -> None:
    bars = random_bars(seed, N)
    base = evaluate(block(name), bars, {})
    changed = evaluate(block(name), mutate_future(bars, i, seed), {})
    truncated = evaluate(block(name), Bars(bars.symbol, bars.currency, bars.kind, bars.frame.iloc[: i + 1]), {})
    np.testing.assert_array_equal(base[: i + 1], changed[: i + 1])
    np.testing.assert_array_equal(base[: i + 1], truncated)


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_block_fires_at_least_once(name: str) -> None:
    """Un bloque que nunca da señal pasaría la prueba de futuro sin probar nada."""
    assert any(evaluate(block(name), random_bars(seed, 600), {}).any() for seed in range(5))


@settings(max_examples=25, deadline=None)
@given(i=st.integers(min_value=30, max_value=N - 2), seed=st.integers(min_value=0, max_value=1000))
def test_exit_levels_ignore_the_future(i: int, seed: int) -> None:
    spec = schema.parse({
        "id": "t", "name": "t", "description": "t",
        "entry": [{"block": "breakout_high", "n": 10}],
        "exit": {"stop": {"type": "atr", "n": 14, "mult": 2}, "trailing": {"type": "atr", "n": 14, "mult": 3}},
    })
    bars = random_bars(seed, N)
    a, b = compile_recipe(spec, bars), compile_recipe(spec, mutate_future(bars, i, seed))
    assert a.stop_dist is not None and b.stop_dist is not None
    assert a.trail_dist is not None and b.trail_dist is not None
    np.testing.assert_array_equal(a.entry[: i + 1], b.entry[: i + 1])
    np.testing.assert_array_equal(a.stop_dist[: i + 1], b.stop_dist[: i + 1])
    np.testing.assert_array_equal(a.trail_dist[: i + 1], b.trail_dist[: i + 1])
