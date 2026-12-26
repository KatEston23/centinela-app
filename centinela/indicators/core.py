"""Indicadores causales: el valor en `i` solo usa datos hasta `i`. NaN mientras falta historia."""

import numpy as np
import numpy.typing as npt
from numpy.lib.stride_tricks import sliding_window_view

Array = npt.NDArray[np.float64]


def _empty(n: int) -> Array:
    return np.full(n, np.nan)


def _windows(x: Array, n: int) -> Array:
    return sliding_window_view(x, n)


def sma(x: Array, n: int) -> Array:
    out = _empty(len(x))
    if len(x) >= n:
        out[n - 1 :] = _windows(x, n).mean(axis=1)
    return out


def _smoothed(x: Array, n: int, alpha: float) -> Array:
    """Media exponencial sembrada con la media simple de los primeros `n` valores."""
    out = _empty(len(x))
    if len(x) < n:
        return out
    value = float(x[:n].mean())
    out[n - 1] = value
    for i in range(n, len(x)):
        value += alpha * (float(x[i]) - value)
        out[i] = value
    return out


def ema(x: Array, n: int) -> Array:
    return _smoothed(x, n, 2.0 / (n + 1))


def rsi(x: Array, n: int) -> Array:
    out = _empty(len(x))
    change = np.diff(x)
    gain = _smoothed(np.maximum(change, 0.0), n, 1.0 / n)
    loss = _smoothed(np.maximum(-change, 0.0), n, 1.0 / n)
    with np.errstate(invalid="ignore", divide="ignore"):
        value = np.where(gain + loss == 0, 50.0, 100.0 * gain / (gain + loss))
    out[1:] = np.where(np.isnan(gain), np.nan, value)
    return out


def true_range(high: Array, low: Array, close: Array) -> Array:
    previous = np.concatenate((close[:1], close[:-1]))
    return np.asarray(np.maximum.reduce([high - low, np.abs(high - previous), np.abs(low - previous)]))


def atr(high: Array, low: Array, close: Array, n: int) -> Array:
    return _smoothed(true_range(high, low, close), n, 1.0 / n)


def prior_high(x: Array, n: int) -> Array:
    """Máximo de las `n` velas anteriores, sin contar la actual."""
    out = _empty(len(x))
    if len(x) > n:
        out[n:] = _windows(x[:-1], n).max(axis=1)
    return out


def prior_low(x: Array, n: int) -> Array:
    out = _empty(len(x))
    if len(x) > n:
        out[n:] = _windows(x[:-1], n).min(axis=1)
    return out


def rolling_std(x: Array, n: int) -> Array:
    out = _empty(len(x))
    if len(x) >= n:
        out[n - 1 :] = _windows(x, n).std(axis=1)
    return out


def bollinger(x: Array, n: int, k: float) -> tuple[Array, Array, Array]:
    mid, dev = sma(x, n), rolling_std(x, n)
    return mid, mid + k * dev, mid - k * dev


def volume_ratio(volume: Array, n: int) -> Array:
    """Volumen actual frente a la media de las `n` velas anteriores."""
    out = _empty(len(volume))
    if len(volume) > n:
        average = _windows(volume[:-1], n).mean(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            out[n:] = np.where(average > 0, volume[n:] / average, np.nan)
    return out


def momentum(x: Array, lookback: int, skip: int) -> Array:
    """Rentabilidad de `i-lookback` a `i-skip` (momento 12-1 con lookback=252, skip=21)."""
    out = _empty(len(x))
    if len(x) > lookback:
        end = x[lookback - skip : len(x) - skip]
        out[lookback:] = end / x[: len(x) - lookback] - 1.0
    return out


def percentile_rank(x: Array, window: int) -> Array:
    """Fracción de los últimos `window` valores (incluido el actual) que no superan al actual."""
    out = _empty(len(x))
    if len(x) >= window:
        view = _windows(x, window)
        rank = (view <= view[:, -1:]).mean(axis=1)
        out[window - 1 :] = np.where(np.isnan(view).any(axis=1), np.nan, rank)
    return out
