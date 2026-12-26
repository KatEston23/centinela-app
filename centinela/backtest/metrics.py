"""Métricas sobre rentabilidades netas por operación y sobre la curva de patrimonio."""

import math
from collections.abc import Sequence

import numpy as np

from centinela.indicators.core import Array

NO_LOSSES = 999.0  # factor de beneficio cuando no hay ninguna pérdida (JSON no admite infinito)


def expectancy(returns: Sequence[float]) -> float:
    return float(np.mean(returns)) if len(returns) else 0.0


def profit_factor(returns: Sequence[float]) -> float:
    gains = sum(r for r in returns if r > 0)
    losses = -sum(r for r in returns if r < 0)
    if losses == 0:
        return NO_LOSSES if gains > 0 else 0.0
    return float(min(NO_LOSSES, gains / losses))


def win_rate(returns: Sequence[float]) -> float:
    return sum(r > 0 for r in returns) / len(returns) if len(returns) else 0.0


def trade_sharpe(returns: Sequence[float]) -> float:
    """Media / desviación por operación, sin anualizar."""
    if len(returns) < 2:
        return 0.0
    deviation = float(np.std(returns, ddof=1))
    return float(np.mean(returns)) / deviation if deviation > 1e-12 else 0.0


def max_drawdown(equity: Array) -> float:
    if len(equity) == 0:
        return 0.0
    peak = np.maximum.accumulate(equity)
    return float(np.max(1 - equity / peak))


def cagr(equity: Array, years: float) -> float:
    if len(equity) < 2 or years <= 0 or equity[-1] <= 0:
        return 0.0
    return float(math.pow(equity[-1] / equity[0], 1 / years) - 1)


def return_over_drawdown(equity: Array) -> float:
    """Rentabilidad total dividida por la caída máxima; 0 si no hay datos."""
    if len(equity) < 2:
        return 0.0
    gain = float(equity[-1] / equity[0] - 1)
    drawdown = max_drawdown(equity)
    if drawdown == 0:
        return NO_LOSSES if gain > 0 else 0.0
    return gain / drawdown
