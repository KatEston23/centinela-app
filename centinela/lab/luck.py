"""¿Ventaja o suerte? Entradas al azar y Sharpe deflactado (Bailey y López de Prado, 2014)."""

import math
from collections.abc import Sequence
from statistics import NormalDist

import numpy as np

from centinela.backtest import metrics
from centinela.backtest.costs import Costs
from centinela.backtest.types import Trade
from centinela.data.bars import Bars

EULER = 0.5772156649015329
NORMAL = NormalDist()


def random_entry_p_value(
    groups: Sequence[tuple[Bars, tuple[int, int], Sequence[Trade]]], costs: Costs, *, simulations: int, seed: int
) -> float:
    """Probabilidad de igualar la media real entrando al azar.

    Cada operación real se sustituye por otra del mismo símbolo y periodo, con la misma duración y
    los mismos costes, empezando en una vela al azar.
    """
    rng = np.random.default_rng(seed)
    totals = np.zeros(simulations)
    real: list[float] = []
    for bars, (start, end), trades in groups:
        if not trades:
            continue
        model = costs[bars.kind]
        o = bars.frame["open"].to_numpy()
        c = bars.frame["close"].to_numpy()
        days = bars.frame.index.to_numpy().astype("datetime64[D]")
        fees = np.array([model.fee_rate(d) for d in days])
        held = np.array([t.bars_held for t in trades])
        room = np.maximum(end - start - held, 1)
        entry = start + (rng.random((simulations, len(trades))) * room).astype(int)
        exit_ = np.minimum(entry + held, end - 1)
        sell_price = np.where(held > 0, o[exit_], c[exit_])
        paid = o[entry] * (1 + model.price_penalty) * (1 + fees[entry])
        received = sell_price * (1 - model.price_penalty) * (1 - fees[exit_])
        totals += (received / paid - 1).sum(axis=1)
        real.extend(t.net_return for t in trades)
    if not real:
        return 1.0
    means = totals / len(real)
    return float((1 + np.sum(means >= np.mean(real))) / (1 + simulations))


def expected_maximum_sharpe(trials: Sequence[float]) -> float:
    """Sharpe que cabría esperar del mejor de N intentos sin ninguna ventaja."""
    n = len(trials)
    if n < 2:
        return 0.0
    spread = float(np.std(trials, ddof=1))
    return spread * ((1 - EULER) * NORMAL.inv_cdf(1 - 1 / n) + EULER * NORMAL.inv_cdf(1 - 1 / (n * math.e)))


def deflated_sharpe(returns: Sequence[float], trials: Sequence[float]) -> float:
    """Probabilidad de que el Sharpe supere al que daría la suerte con ese número de pruebas."""
    n = len(returns)
    if n < 2:
        return 0.0
    sharpe = metrics.trade_sharpe(returns)
    values = np.asarray(returns, dtype=float)
    deviation = float(values.std())
    if deviation <= 1e-12:
        return 0.0
    z = (values - values.mean()) / deviation
    skew, kurtosis = float(np.mean(z**3)), float(np.mean(z**4))
    variance = 1 - skew * sharpe + (kurtosis - 1) / 4 * sharpe**2
    if variance <= 0:
        return 0.0
    return NORMAL.cdf((sharpe - expected_maximum_sharpe(trials)) * math.sqrt(n - 1) / math.sqrt(variance))
