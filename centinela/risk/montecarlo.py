"""Simulación por bloques: ¿cuántas veces llega antes al objetivo, al stop o a ninguno?

Cada camino se arma con trozos consecutivos de velas reales recientes del propio activo, escaladas
al precio. No es una predicción: resume cómo se ha movido últimamente.
"""

import math
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from centinela.data.bars import Bars

Pool = npt.NDArray[np.float64]  # n × (apertura, máximo, mínimo, cierre) / cierre anterior
TOLERANCE = 1e-12


@dataclass(frozen=True)
class Simulation:
    p_target: float
    p_stop: float
    p_neither: float
    price_low: float  # percentil 5 del precio al final del horizonte
    price_median: float
    price_high: float  # percentil 95
    paths: int
    horizon: int


def pool_from_bars(bars: Bars, lookback: int = 250) -> Pool:
    frame = bars.frame.tail(lookback + 1)
    previous = frame["close"].to_numpy()[:-1]
    values = frame[["open", "high", "low", "close"]].to_numpy()[1:]
    return np.asarray(values / previous[:, None], dtype=np.float64)


def simulate(
    pool: Pool, *, entry: float, stop: float, target: float | None, horizon: int,
    paths: int = 10_000, block: int = 5, seed: int = 19,
) -> Simulation:
    if not (0 < stop < entry) or (target is not None and target <= entry) or horizon < 1 or len(pool) < 2:
        raise ValueError("plan no válido para simular")
    block = max(1, min(block, len(pool)))
    rng = np.random.default_rng(seed)
    pieces = math.ceil(horizon / block)
    starts = rng.integers(0, len(pool) - block + 1, size=(paths, pieces))
    index = (starts[:, :, None] + np.arange(block)).reshape(paths, -1)[:, :horizon]
    ratios = pool[index]  # caminos × velas × 4

    closes = entry * np.cumprod(ratios[:, :, 3], axis=1)
    previous = np.concatenate([np.full((paths, 1), entry), closes[:, :-1]], axis=1)
    lows = previous * ratios[:, :, 2]
    highs = previous * ratios[:, :, 1]

    def first(hit: npt.NDArray[np.bool_]) -> npt.NDArray[np.int64]:
        return np.where(hit.any(axis=1), hit.argmax(axis=1), horizon)

    stopped_at = first(lows <= stop * (1 + TOLERANCE))
    reached_at = first(highs >= target * (1 - TOLERANCE)) if target is not None else np.full(paths, horizon)
    stopped = (stopped_at < horizon) & (stopped_at <= reached_at)  # empate: cuenta el stop
    reached = (reached_at < horizon) & (reached_at < stopped_at)

    final = closes[:, -1]
    final = np.where(stopped, stop, final)
    if target is not None:
        final = np.where(reached, target, final)
    low, median, high = np.percentile(final, [5, 50, 95])
    p_target, p_stop = float(reached.mean()), float(stopped.mean())
    return Simulation(p_target, p_stop, 1 - p_target - p_stop, float(low), float(median), float(high), paths, horizon)
