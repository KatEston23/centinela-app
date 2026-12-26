from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from centinela.paths import IDEAS, STRATEGIES
from centinela.strategy import schema
from centinela.strategy.compile import compile_recipe, variants
from tests.helpers import make_bars, random_bars


def recipe(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "demo",
        "name": "Demo",
        "description": "Prueba",
        "params": {"n": {"value": 10, "min": 5, "max": 50, "integer": True}},
        "entry": [{"block": "breakout_high", "n": "$n"}],
        "exit": {"stop": {"type": "percent", "pct": 0.05}},
    }
    base.update(changes)
    return base


def test_minimal_recipe_is_valid() -> None:
    assert schema.parse(recipe()).id == "demo"


@pytest.mark.parametrize(
    "bad",
    [
        recipe(surprise=1),
        recipe(entry=[{"block": "breakout_high", "n": "$n", "extra": 2}]),
        recipe(entry=[{"block": "exec_python", "code": "1"}]),
        recipe(entry=[]),
        recipe(exit={}),
        recipe(exit={"target": {"type": "r_multiple", "r": 2}}),
        recipe(params={k: {"value": 10, "min": 1, "max": 20} for k in "abcde"},
               entry=[{"block": "breakout_high", "n": f"${k}"} for k in "abcde"]),
        recipe(entry=[{"block": "breakout_high", "n": "$missing"}]),
        recipe(params={"n": {"value": 10, "min": 5, "max": 50}, "unused": {"value": 1, "min": 0, "max": 2}}),
        recipe(params={"n": {"value": 100, "min": 5, "max": 50}}),
        recipe(entry=[{"block": "breakout_high", "n": "__import__('os')"}]),
        recipe(entry=[{"block": "breakout_high", "n": 0}]),
        recipe(exit={"stop": {"type": "percent", "pct": -0.1}}),
        recipe(exit={"stop": {"type": "percent", "pct": 1.5}}),
        recipe(params={"n": {"value": 10, "min": 5, "max": 50}, "s": {"value": 2, "min": -1, "max": 3}},
               exit={"stop": {"type": "atr", "n": 14, "mult": "$s"}, "max_bars": 0}),
    ],
)
def test_invalid_recipes_are_rejected(bad: dict[str, Any]) -> None:
    with pytest.raises(schema.RecipeError):
        schema.parse(bad)


def test_yaml_cannot_execute_code(tmp_path: Path) -> None:
    evil = tmp_path / "evil.yaml"
    marker = tmp_path / "pwned"
    evil.write_text(f"id: !!python/object/apply:pathlib.Path.touch [!!python/object/apply:pathlib.Path ['{marker}']]\n")
    with pytest.raises(schema.RecipeError):
        schema.load(evil)
    assert not marker.exists()


def test_the_six_initial_recipes_load() -> None:
    recipes = schema.load_all(STRATEGIES)
    assert {r.id for r in recipes} == {
        "trend_cross", "donchian_20", "pullback_trend", "rsi2_trend", "momentum_12_1", "vol_squeeze",
    }
    assert all(len(r.params) <= 4 for r in recipes)


def test_every_recipe_has_an_idea_with_source() -> None:
    ideas = [yaml.safe_load(p.read_text()) for p in sorted(IDEAS.glob("*.yaml"))]
    linked = {i["strategy"] for i in ideas}
    assert {r.id for r in schema.load_all(STRATEGIES)} <= linked
    assert all(i["source"] and i["rule"] and i["title"] for i in ideas)


def test_compile_breakout_signal() -> None:
    bars = make_bars([10, 11, 12, 11, 13], highs=[10, 11, 12, 11, 13], lows=[9, 10, 11, 10, 11])
    spec = schema.parse(recipe(params={}, entry=[{"block": "breakout_high", "n": 2}]))
    plan = compile_recipe(spec, bars)
    assert plan.entry.tolist() == [False, False, True, False, True]
    assert plan.stop_pct == 0.05
    assert plan.stop_dist is None


def test_compile_atr_stop_and_exits() -> None:
    bars = random_bars(1, 100)
    spec = schema.parse(recipe(exit={
        "stop": {"type": "atr", "n": 14, "mult": 2}, "target": {"type": "r_multiple", "r": 3},
        "trailing": {"type": "atr", "n": 14, "mult": 3}, "max_bars": 20,
    }))
    plan = compile_recipe(spec, bars)
    assert plan.stop_dist is not None and plan.trail_dist is not None
    assert np.isnan(plan.stop_dist[:13]).all() and (plan.stop_dist[13:] > 0).all()
    np.testing.assert_allclose(plan.trail_dist[13:], plan.stop_dist[13:] * 1.5)
    assert (plan.target_r, plan.max_bars) == (3, 20)


def test_variants_move_each_param_twenty_percent() -> None:
    spec = schema.parse(recipe(
        params={"n": {"value": 20, "min": 5, "max": 50, "integer": True}, "s": {"value": 2.0, "min": 1, "max": 4}},
        exit={"stop": {"type": "atr", "n": 14, "mult": "$s"}},
    ))
    found = variants(spec)
    assert len(found) == 8  # 3x3 menos la base
    assert {v["n"] for v in found} == {16, 20, 24}
    assert {round(v["s"], 2) for v in found} == {1.6, 2.0, 2.4}
    assert {"n": 20, "s": 2.0} not in found
