import itertools
import json
from pathlib import Path

import numpy as np
import pytest

from centinela.lab import gates, luck, partitions
from centinela.lab.registry import Registry, RegistryError
from centinela.paths import LAB
from tests.helpers import random_bars


def test_thresholds_match_the_plan() -> None:
    c = gates.load()
    assert (c.partitions.train, c.partitions.validation, c.partitions.holdout) == (0.60, 0.25, 0.15)
    assert (c.f1.min_trades, c.f1.min_profit_factor) == (100, 1.15)
    assert (c.f2.min_trades, c.f2.min_positive_windows) == (40, 0.60)
    assert (c.f3.cost_factor, c.f4.min_positive_variants) == (2.0, 0.70)
    assert (c.f5.simulations, c.f5.max_p, c.f5.min_dsr) == (1000, 0.01, 0.95)
    assert c.f6.max_drawdown_ratio == 1.5
    assert (c.f8.min_weeks, c.f8.min_trades) == (8, 30)


def test_partitions_do_not_overlap_and_cover_everything() -> None:
    universe = {"A": random_bars(1, 1000), "B": random_bars(2, 700, start="2016-01-04")}
    p = partitions.build(universe, gates.load().partitions)
    for bars in universe.values():
        ranges = [p.indices(bars, name) for name in ("train", "validation", "holdout")]
        assert ranges[0][0] == 0 and ranges[-1][1] == len(bars)
        assert all(a[1] == b[0] for a, b in itertools.pairwise(ranges))
    dates = sorted(set(universe["A"].frame.index) | set(universe["B"].frame.index))
    share = sum(d <= np.datetime64(p.train_end) for d in dates) / len(dates)
    assert share == pytest.approx(0.60, abs=0.01)


def test_partitions_are_pinned_once_written(tmp_path: Path) -> None:
    config = gates.load().partitions
    first = partitions.load_or_create(tmp_path / "p.json", {"A": random_bars(1, 500)}, config)
    again = partitions.load_or_create(tmp_path / "p.json", {"A": random_bars(1, 900)}, config)
    assert first == again


def test_registry_only_grows(tmp_path: Path) -> None:
    path = tmp_path / "r.jsonl"
    registry = Registry(path)
    registry.append({"type": "trial", "strategy": "a"})
    before = path.read_text()
    registry.append({"type": "trial", "strategy": "b"})
    assert path.read_text().startswith(before)
    assert [e["strategy"] for e in registry.entries()] == ["a", "b"]
    assert not any(hasattr(registry, name) for name in ("delete", "remove", "update", "write", "clear"))


@pytest.mark.parametrize("tamper", ["edit", "delete", "reorder"])
def test_registry_detects_rewrites(tmp_path: Path, tamper: str) -> None:
    path = tmp_path / "r.jsonl"
    registry = Registry(path)
    for name in "abc":
        registry.append({"type": "trial", "strategy": name, "sharpe": 0.1})
    lines = path.read_text().splitlines()
    if tamper == "edit":
        entry = json.loads(lines[1])
        entry["sharpe"] = 9.9
        lines[1] = json.dumps(entry)
    elif tamper == "delete":
        del lines[1]
    else:
        lines[0], lines[1] = lines[1], lines[0]
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(RegistryError):
        Registry(path).entries()
    with pytest.raises(RegistryError):
        Registry(path).append({"type": "trial"})


def test_trials_are_counted_once_per_configuration(tmp_path: Path) -> None:
    registry = Registry(tmp_path / "r.jsonl")
    for sharpe in (0.1, 0.2):
        registry.append({"type": "trial", "config": "aaa", "sharpe": sharpe})
    registry.append({"type": "trial", "config": "bbb", "sharpe": -0.3})
    assert registry.trial_sharpes() == [0.2, -0.3]


def test_published_registry_is_intact() -> None:
    Registry(LAB / "registry.jsonl").entries()


def test_deflated_sharpe_falls_with_more_trials() -> None:
    rng = np.random.default_rng(1)
    returns = list(rng.normal(0.004, 0.02, 200))
    few = luck.deflated_sharpe(returns, [0.0, 0.05])
    many = luck.deflated_sharpe(returns, list(rng.normal(0, 0.1, 500)))
    assert 0 <= many < few <= 1
    assert luck.deflated_sharpe(returns, []) == pytest.approx(few, abs=0.2)
    assert luck.deflated_sharpe([0.1], []) == 0
