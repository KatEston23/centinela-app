"""Controles del laboratorio: que no apruebe ruido y que sí reconozca una ventaja real."""

import random
from pathlib import Path

import numpy as np
import pytest

from centinela.backtest.costs import NO_COSTS, Costs
from centinela.data.bars import Bars
from centinela.lab import gates, run
from centinela.lab.registry import Registry
from centinela.strategy import schema
from tests.helpers import make_bars, random_bars
from tests.random_recipes import random_recipe

FREE: Costs = {"equity": NO_COSTS, "crypto": NO_COSTS}
CONFIG = gates.load()
PASSED_F5 = ("F6", "F7", None)


def walks(count: int, n: int, base_seed: int) -> dict[str, Bars]:
    return {f"RW{i}": random_bars(base_seed + i, n, symbol=f"RW{i}") for i in range(count)}


def test_negative_control_random_strategies_on_random_walks(tmp_path: Path) -> None:
    universe = walks(8, 1500, 100)
    rng = random.Random(1)
    recipes = [random_recipe(rng, f"s{i}") for i in range(200)]
    registry = Registry(tmp_path / "r.jsonl")
    lab = run.Lab(universe, CONFIG, FREE, registry)
    results = lab.run(recipes)
    reached_f6 = [r.id for r in results if r.died_at in PASSED_F5]
    assert len(results) == 200
    assert len(reached_f6) <= 2
    assert sum(r.died_at == "F1" for r in results) > 0


def planted_edge(seed: int, n: int = 2500) -> Bars:
    """Tras tres cierres bajistas seguidos, los cinco siguientes tienen deriva positiva."""
    rng = np.random.default_rng(seed)
    closes = [100.0]
    boost = downs = 0
    for _ in range(n - 1):
        move = rng.normal(0.012 if boost else 0.0, 0.015)
        closes.append(closes[-1] * float(np.exp(move)))
        boost = max(0, boost - 1)
        downs = downs + 1 if move < 0 else 0
        if downs >= 3:
            boost, downs = 5, 0
    c = np.array(closes)
    o = np.concatenate(([100.0], c[:-1]))
    hi = np.maximum(o, c) * 1.004
    lo = np.minimum(o, c) * 0.996
    return make_bars(list(c), opens=list(o), highs=list(hi), lows=list(lo), symbol=f"E{seed}", start="2014-01-06")


def edge_recipe() -> schema.Recipe:
    return schema.parse({
        "id": "planted", "name": "Ventaja sembrada", "description": "control positivo",
        "params": {"hold": {"value": 5, "min": 2, "max": 10, "integer": True},
                   "pct": {"value": 0.08, "min": 0.04, "max": 0.2}},
        "entry": [{"block": "consecutive_down", "n": 3}],
        "exit": {"stop": {"type": "percent", "pct": "$pct"}, "max_bars": "$hold"},
    })


def test_positive_control_a_planted_edge_passes_f1_to_f5(tmp_path: Path) -> None:
    universe = {f"E{i}": planted_edge(i) for i in range(6)}
    lab = run.Lab(universe, CONFIG, FREE, Registry(tmp_path / "r.jsonl"))
    (result,) = lab.run([edge_recipe()])
    passed = {g.id for g in result.gates if g.passed}
    assert {"F0", "F1", "F2", "F3", "F4", "F5"} <= passed, [(g.id, g.passed, g.detail) for g in result.gates]


def vanishing_edge(seed: int, n: int = 2500, edge_until: int = 1500) -> Bars:
    """Ventaja que solo existe en el tramo de entrenamiento; después se invierte."""
    rng = np.random.default_rng(seed)
    closes = [100.0]
    boost = downs = 0
    for i in range(n - 1):
        drift = (0.012 if i < edge_until else -0.008) if boost else 0.0
        move = rng.normal(drift, 0.015)
        closes.append(closes[-1] * float(np.exp(move)))
        boost = max(0, boost - 1)
        downs = downs + 1 if move < 0 else 0
        if downs >= 3:
            boost, downs = 5, 0
    c = np.array(closes)
    o = np.concatenate(([100.0], c[:-1]))
    return make_bars(list(c), opens=list(o), highs=list(np.maximum(o, c) * 1.004), lows=list(np.minimum(o, c) * 0.996),
                     symbol=f"V{seed}", start="2014-01-06")


def test_deliberately_overfit_strategy_dies_on_unseen_data(tmp_path: Path) -> None:
    """Parámetros elegidos mirando solo el entrenamiento: fuera de él no aguanta."""
    universe = {f"V{i}": vanishing_edge(i) for i in range(6)}
    lab = run.Lab(universe, CONFIG, FREE, Registry(tmp_path / "r.jsonl"))
    base = edge_recipe()
    candidates = []
    for hold in (2, 3, 4, 5, 6, 8, 10):
        for stop in (0.04, 0.08, 0.12, 0.2):
            tuned = base.model_copy(update={"params": {
                "hold": base.params["hold"].model_copy(update={"value": hold}),
                "pct": base.params["pct"].model_copy(update={"value": stop}),
            }})
            returns = [t.net_return for t in lab.trades(tuned, "train")]
            if len(returns) >= CONFIG.f1.min_trades:
                candidates.append((float(np.mean(returns)), hold, stop, tuned))
    best = max(candidates, key=lambda c: c[:3])[3]
    (result,) = lab.run([best])
    assert result.gate("F1").passed  # en entrenamiento parece buena
    assert result.died_at in ("F2", "F4")


def test_holdout_can_only_be_used_once(tmp_path: Path) -> None:
    from centinela.lab.registry import HoldoutUsedError

    registry = Registry(tmp_path / "r.jsonl")
    registry.claim_holdout("alpha", {"recipe": "x"})
    with pytest.raises(HoldoutUsedError):
        registry.claim_holdout("alpha", {"recipe": "distinta"})
    # también tras volver a abrir el fichero
    with pytest.raises(HoldoutUsedError):
        Registry(tmp_path / "r.jsonl").claim_holdout("alpha", {})


def test_second_run_reuses_the_recorded_holdout(tmp_path: Path) -> None:
    universe = {f"E{i}": planted_edge(i) for i in range(6)}
    registry = Registry(tmp_path / "r.jsonl")
    (first,) = run.Lab(universe, CONFIG, FREE, registry).run([edge_recipe()])
    assert first.gate("F6").passed
    longer = {f"E{i}": planted_edge(i, 2600) for i in range(6)}
    (second,) = run.Lab(longer, CONFIG, FREE, registry, partitions=None).run([edge_recipe()])
    assert second.gate("F6").metrics == first.gate("F6").metrics
    assert sum(e["type"] == "holdout_claim" for e in registry.entries()) == 1
