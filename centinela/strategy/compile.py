"""Receta + velas → señales y niveles que consumen los motores."""

import itertools
from dataclasses import dataclass

import numpy as np

from centinela.data.bars import Bars
from centinela.indicators import core as ind
from centinela.strategy import schema as s
from centinela.strategy.blocks import Flags, Params, count, evaluate, value

VARIATION = 0.2


@dataclass(frozen=True)
class SignalPlan:
    """Todo se conoce al cierre de `i`. Las distancias son en precio; los `pct`, fracciones."""

    entry: Flags
    stop_dist: ind.Array | None
    stop_pct: float | None
    target_r: float | None
    target_pct: float | None
    trail_dist: ind.Array | None
    trail_pct: float | None
    max_bars: int | None


def base_params(recipe: s.Recipe) -> Params:
    return {name: p.value for name, p in recipe.params.items()}


def compile_recipe(recipe: s.Recipe, bars: Bars, params: Params | None = None) -> SignalPlan:
    values = base_params(recipe) | (params or {})
    entry = np.ones(len(bars), dtype=bool)
    for block in (*recipe.entry, *recipe.filters):
        entry &= evaluate(block, bars, values)

    stop_dist, stop_pct = _level(recipe.exit.stop, bars, values)
    trail_dist, trail_pct = (None, None)
    if recipe.exit.trailing is not None:
        trail_dist, trail_pct = _level(recipe.exit.trailing, bars, values)

    target_r = target_pct = None
    match recipe.exit.target:
        case s.RTarget(r=r):
            target_r = value(r, values)
        case s.PercentLevel(pct=pct):
            target_pct = value(pct, values)

    max_bars = None if recipe.exit.max_bars is None else count(recipe.exit.max_bars, values)
    return SignalPlan(entry, stop_dist, stop_pct, target_r, target_pct, trail_dist, trail_pct, max_bars)


def _level(level: s.AtrLevel | s.PercentLevel, bars: Bars, params: Params) -> tuple[ind.Array | None, float | None]:
    if isinstance(level, s.PercentLevel):
        return None, value(level.pct, params)
    f = bars.frame
    atr = ind.atr(f["high"].to_numpy(), f["low"].to_numpy(), f["close"].to_numpy(), count(level.n, params))
    return atr * value(level.mult, params), None


def variants(recipe: s.Recipe) -> list[Params]:
    """Todas las combinaciones de cada parámetro al -20 %, 0 y +20 %, sin la base."""
    base = base_params(recipe)
    choices: list[list[float]] = []
    for name, param in recipe.params.items():
        options = []
        for factor in (1 - VARIATION, 1.0, 1 + VARIATION):
            number = base[name] * factor
            options.append(float(max(1, round(number))) if param.integer else number)
        choices.append(options)
    combos = [dict(zip(recipe.params, combo, strict=True)) for combo in itertools.product(*choices)]
    unique = {tuple(sorted(c.items())): c for c in combos if c != base}
    return list(unique.values())
