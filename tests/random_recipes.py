"""Recetas al azar para las pruebas."""

import random
from typing import Any

from centinela.strategy import schema


def random_block(rng: random.Random) -> dict[str, Any]:
    n = rng.randint(3, 40)
    return rng.choice([
        {"block": "close_above_sma", "n": n},
        {"block": "close_below_sma", "n": n},
        {"block": "sma_cross_up", "fast": rng.randint(2, 10), "slow": rng.randint(12, 60)},
        {"block": "breakout_high", "n": n},
        {"block": "rsi_below", "n": rng.randint(2, 14), "level": rng.randint(15, 45)},
        {"block": "momentum_above", "lookback": rng.randint(30, 120), "skip": rng.randint(1, 20)},
        {"block": "pullback", "n": n},
        {"block": "consecutive_down", "n": rng.randint(1, 4)},
        {"block": "volume_above", "n": n, "ratio": rng.uniform(0.8, 1.6)},
    ])


def random_recipe(rng: random.Random, identifier: str = "rand") -> schema.Recipe:
    def level() -> dict[str, Any]:
        if rng.random() < 0.5:
            return {"type": "atr", "n": rng.randint(5, 20), "mult": rng.uniform(0.8, 4)}
        return {"type": "percent", "pct": rng.uniform(0.02, 0.15)}

    exits: dict[str, Any] = {"stop": level()}
    if rng.random() < 0.5:
        exits["target"] = ({"type": "r_multiple", "r": rng.uniform(0.5, 4)} if rng.random() < 0.7
                           else {"type": "percent", "pct": rng.uniform(0.03, 0.2)})
    if rng.random() < 0.5:
        exits["trailing"] = level()
    if rng.random() < 0.6:
        exits["max_bars"] = rng.randint(1, 30)
    filters = [random_block(rng)] if rng.random() < 0.3 else []
    return schema.parse({"id": identifier, "name": identifier, "description": "azar",
                         "entry": [random_block(rng)], "filters": filters, "exit": exits})
