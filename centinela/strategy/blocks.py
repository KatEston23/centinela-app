"""Evaluación de cada bloque: un vector booleano, verdadero donde se cumple al cierre de `i`."""

import numpy as np
import numpy.typing as npt

from centinela.data.bars import Bars
from centinela.indicators import core as ind
from centinela.strategy import schema as s

Flags = npt.NDArray[np.bool_]
Params = dict[str, float]


def value(x: float | int | str, params: Params) -> float:
    return params[x[1:]] if isinstance(x, str) else float(x)


def count(x: int | str, params: Params) -> int:
    return max(1, round(value(x, params)))


def _previous(flags: Flags) -> Flags:
    out = np.zeros_like(flags)
    out[1:] = flags[:-1]
    return out


def evaluate(block: s.Block, bars: Bars, params: Params) -> Flags:
    f = bars.frame
    close = f["close"].to_numpy()
    high = f["high"].to_numpy()
    # Toda comparación con NaN es falsa: sin historia suficiente no hay señal
    match block:
        case s.CloseAboveSma():
            return np.asarray(close > ind.sma(close, count(block.n, params)))
        case s.CloseBelowSma():
            return np.asarray(close < ind.sma(close, count(block.n, params)))
        case s.SmaCrossUp():
            fast = ind.sma(close, count(block.fast, params))
            slow = ind.sma(close, count(block.slow, params))
            below = np.asarray(fast <= slow)
            return np.asarray((fast > slow) & _previous(below))
        case s.SmaRising():
            average = ind.sma(close, count(block.n, params))
            back = count(block.bars, params)
            out = np.zeros(len(close), dtype=bool)
            out[back:] = average[back:] > average[:-back]
            return out
        case s.BreakoutHigh():
            return np.asarray(close > ind.prior_high(high, count(block.n, params)))
        case s.RsiBelow():
            return np.asarray(ind.rsi(close, count(block.n, params)) < value(block.level, params))
        case s.MomentumAbove():
            lookback = count(block.lookback, params)
            skip = min(count(block.skip, params), lookback - 1)
            return np.asarray(ind.momentum(close, lookback, skip) > value(block.minimum, params))
        case s.MonthStart():
            months = f.index.to_numpy().astype("datetime64[M]")
            out = np.zeros(len(close), dtype=bool)
            out[1:] = months[1:] != months[:-1]
            return out
        case s.Pullback():
            under = np.asarray(close < ind.sma(close, count(block.n, params)))
            out = np.zeros(len(close), dtype=bool)
            out[1:] = close[1:] > high[:-1]
            return np.asarray(out & _previous(under))
        case s.ConsecutiveDown():
            n = count(block.n, params)
            down = np.zeros(len(close), dtype=bool)
            down[1:] = close[1:] < close[:-1]
            out = down.copy()
            for k in range(1, n):
                shifted = np.zeros_like(down)
                shifted[k:] = down[:-k]
                out &= shifted
            return out
        case s.VolumeAbove():
            ratio = ind.volume_ratio(f["volume"].to_numpy(), count(block.n, params))
            return np.asarray(ratio > value(block.ratio, params))
        case s.BbSqueezeBreakout():
            mid, up, low = ind.bollinger(close, count(block.n, params), value(block.k, params))
            width = (up - low) / mid
            rank = ind.percentile_rank(width, count(block.lookback, params))
            squeezed = np.asarray(rank <= value(block.pct, params))
            return np.asarray((close > up) & _previous(squeezed))
    raise AssertionError(f"bloque sin implementar: {block}")
