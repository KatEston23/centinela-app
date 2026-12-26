"""Valores de referencia calculados a mano."""

import numpy as np
import pytest

from centinela.indicators import core as ind

NAN = np.nan


def close(a: np.ndarray, b: list[float]) -> None:
    np.testing.assert_allclose(a, np.array(b, dtype=float), rtol=1e-12, equal_nan=True)


def arr(*values: float) -> np.ndarray:
    return np.array(values, dtype=float)


def test_sma() -> None:
    close(ind.sma(arr(1, 2, 3, 4, 5), 3), [NAN, NAN, 2, 3, 4])


def test_ema_is_seeded_with_sma() -> None:
    # alfa = 2/(3+1) = 0.5; semilla = 2; 4*0.5+2*0.5 = 3; 8*0.5+3*0.5 = 5.5
    close(ind.ema(arr(1, 2, 3, 4, 8), 3), [NAN, NAN, 2, 3, 5.5])


def test_rsi_wilder() -> None:
    # cambios: +1, -1, +2, -1 con n=2
    # i=2: ganancia 0.5, pérdida 0.5 → 50
    # i=3: ganancia (0.5+2)/2=1.25, pérdida 0.25 → 100-100/6
    # i=4: ganancia 0.625, pérdida (0.25+1)/2=0.625 → 50
    close(ind.rsi(arr(10, 11, 10, 12, 11), 2), [NAN, NAN, 50, 100 - 100 / 6, 50])


def test_rsi_edges() -> None:
    assert ind.rsi(arr(1, 2, 3, 4), 2)[-1] == 100
    assert ind.rsi(arr(4, 3, 2, 1), 2)[-1] == 0
    assert ind.rsi(arr(5, 5, 5, 5), 2)[-1] == 50


def test_atr_wilder() -> None:
    high, low, c = arr(10, 12, 13), arr(8, 9, 12), arr(9, 11, 12.5)
    # rangos verdaderos: 2, max(3, 3, 0)=3, max(1, 2, 1)=2
    close(ind.true_range(high, low, c), [2, 3, 2])
    close(ind.atr(high, low, c, 2), [NAN, 2.5, 2.25])


def test_prior_high_and_low_exclude_the_current_bar() -> None:
    x = arr(1, 5, 3, 4, 9)
    close(ind.prior_high(x, 2), [NAN, NAN, 5, 5, 4])
    close(ind.prior_low(x, 2), [NAN, NAN, 1, 3, 3])


def test_bollinger_uses_population_deviation() -> None:
    mid, up, down = ind.bollinger(arr(2, 4, 4, 6), 4, 2)
    assert mid[-1] == 4
    assert up[-1] == pytest.approx(4 + 2 * np.sqrt(2))
    assert down[-1] == pytest.approx(4 - 2 * np.sqrt(2))


def test_volume_ratio_compares_with_previous_bars() -> None:
    close(ind.volume_ratio(arr(10, 20, 30, 60), 3), [NAN, NAN, NAN, 3])


def test_momentum_skips_recent_bars() -> None:
    # x[i-1]/x[i-3]-1
    close(ind.momentum(arr(10, 20, 30, 40, 50), 3, 1), [NAN, NAN, NAN, 2.0, 1.0])


def test_percentile_rank() -> None:
    close(ind.percentile_rank(arr(1, 2, 3, 0), 3), [NAN, NAN, 1.0, 1 / 3])


def test_short_series_is_all_nan() -> None:
    for out in (ind.sma(arr(1, 2), 5), ind.ema(arr(1, 2), 5), ind.rsi(arr(1, 2), 5), ind.atr(arr(1), arr(1), arr(1), 5)):
        assert np.isnan(out).all()
