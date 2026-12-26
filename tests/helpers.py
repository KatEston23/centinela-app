"""Datos sintéticos para las pruebas."""

from typing import Any

import numpy as np
import pandas as pd

from centinela.data.bars import Bars, Kind


def make_bars(
    closes: list[float],
    *,
    opens: list[float] | None = None,
    highs: list[float] | None = None,
    lows: list[float] | None = None,
    volumes: list[float] | None = None,
    dates: list[str] | None = None,
    symbol: str = "TEST",
    kind: Kind = "equity",
    currency: str = "USD",
    start: str = "2020-01-06",
) -> Bars:
    n = len(closes)
    o = opens if opens is not None else [closes[0], *closes[:-1]]
    hi = highs if highs is not None else [max(a, b) for a, b in zip(o, closes, strict=True)]
    lo = lows if lows is not None else [min(a, b) for a, b in zip(o, closes, strict=True)]
    if dates is not None:
        index = pd.DatetimeIndex(pd.to_datetime(dates))
    else:
        index = pd.date_range(start, periods=n, freq="D" if kind == "crypto" else "B")
    frame = pd.DataFrame(
        {"open": o, "high": hi, "low": lo, "close": closes, "volume": volumes or [1e6] * n},
        index=index, dtype="float64",
    )
    frame.index.name = "date"
    return Bars(symbol=symbol, currency=currency, kind=kind, frame=frame)


def random_bars(
    seed: int, n: int = 600, *, drift: float = 0.0, vol: float = 0.02, symbol: str | None = None,
    kind: Kind = "equity", start: str = "2015-01-05",
) -> Bars:
    """Paseo aleatorio lognormal con velas coherentes."""
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(drift, vol, n)))
    prev = np.concatenate(([100.0], close[:-1]))
    opens = prev * np.exp(rng.normal(0, vol / 4, n))
    high = np.maximum(opens, close) * np.exp(np.abs(rng.normal(0, vol / 2, n)))
    low = np.minimum(opens, close) * np.exp(-np.abs(rng.normal(0, vol / 2, n)))
    volume = np.exp(rng.normal(14, 0.4, n))
    return make_bars(
        list(close), opens=list(opens), highs=list(high), lows=list(low), volumes=list(volume),
        symbol=symbol or f"RW{seed}", kind=kind, start=start,
    )


def chart_payload(
    stamps: list[int],
    closes: list[float | None],
    *,
    tz: str,
    symbol: str = "AAA",
    instrument: str = "EQUITY",
    adjclose: list[float] | None = None,
    splits: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Respuesta mínima del endpoint v8/chart de Yahoo."""
    quote = {
        "open": list(closes),
        "high": [None if c is None else c * 1.01 for c in closes],
        "low": [None if c is None else c * 0.99 for c in closes],
        "close": list(closes),
        "volume": [None if c is None else 1000 for c in closes],
    }
    result: dict[str, Any] = {
        "meta": {
            "symbol": symbol, "currency": "USD", "instrumentType": instrument,
            "exchangeTimezoneName": tz, "dataGranularity": "1d",
        },
        "timestamp": stamps,
        "indicators": {"quote": [quote]},
    }
    if adjclose is not None:
        result["indicators"]["adjclose"] = [{"adjclose": adjclose}]
    if splits is not None:
        result["events"] = {"splits": splits}
    return {"chart": {"result": [result], "error": None}}
