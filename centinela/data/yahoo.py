"""Descarga y lectura de Yahoo Finance (no oficial: puede fallar o cambiar)."""

import gzip
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
import numpy as np
import pandas as pd

from centinela.data.bars import COLUMNS, Bars, DataError, Kind

HOSTS = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")
ATTEMPTS = 4
BASE_WAIT = 1.0
MAX_NULL_SHARE = 0.05
SPLIT_TOLERANCE = 0.15
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; centinela/2.0)"}


def fetch_daily(
    symbol: str,
    *,
    client: httpx.Client,
    span: str = "10y",
    sleep: Callable[[float], None] = time.sleep,
    now: datetime | None = None,
) -> Bars:
    """Velas diarias ajustadas. Reintenta 429 y 5xx con espera creciente."""
    last = ""
    for attempt in range(ATTEMPTS):
        url = f"https://{HOSTS[attempt % len(HOSTS)]}/v8/finance/chart/{quote(symbol)}"
        try:
            response = client.get(
                url, params={"range": span, "interval": "1d", "events": "div,splits"}, headers=HEADERS
            )
        except httpx.HTTPError as error:
            last = f"error de red ({type(error).__name__})"
        else:
            if response.status_code == 200:
                try:
                    payload = response.json()
                except ValueError:
                    last = "JSON roto"
                else:
                    return parse_chart(payload, now=now, symbol=symbol)
            elif response.status_code == 429 or response.status_code >= 500:
                last = f"HTTP {response.status_code}"
            else:
                raise DataError(f"{symbol}: Yahoo respondió HTTP {response.status_code}")
        if attempt < ATTEMPTS - 1:
            sleep(BASE_WAIT * 2**attempt)
    raise DataError(f"{symbol}: sin datos tras {ATTEMPTS} intentos; último fallo: {last}")


def fetch_last_price(symbol: str, *, client: httpx.Client) -> tuple[float, float] | None:
    """(último precio, cierre anterior) para los avisos. None si no se puede saber."""
    url = f"https://{HOSTS[0]}/v8/finance/chart/{quote(symbol)}"
    try:
        response = client.get(url, params={"range": "1d", "interval": "5m"}, headers=HEADERS)
        meta = response.raise_for_status().json()["chart"]["result"][0]["meta"]
        price, previous = float(meta["regularMarketPrice"]), float(meta["chartPreviousClose"])
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return None
    return (price, previous) if price > 0 and previous > 0 else None


def load_chart_file(path: Path, *, now: datetime | None = None) -> Bars:
    raw = path.read_bytes()
    if path.suffix == ".gz":
        raw = gzip.decompress(raw)
    return parse_chart(json.loads(raw), now=now)


def _result(payload: Any, symbol: str) -> dict[str, Any]:
    try:
        result = payload["chart"]["result"][0]
        result["meta"]["currency"]
        result["timestamp"]
        result["indicators"]["quote"][0]
    except (KeyError, IndexError, TypeError) as error:
        raise DataError(f"{symbol}: respuesta de Yahoo sin datos utilizables") from error
    return dict(result)


def parse_chart(payload: Any, *, now: datetime | None = None, symbol: str = "?") -> Bars:
    """Convierte una respuesta v8/chart en velas ajustadas, sin la vela aún sin cerrar."""
    result = _result(payload, symbol)
    meta = result["meta"]
    name = str(meta.get("symbol", symbol))
    stamps = result["timestamp"]
    q = result["indicators"]["quote"][0]
    if any(len(q.get(c) or []) != len(stamps) for c in COLUMNS):
        raise DataError(f"{name}: columnas de distinta longitud que las fechas")

    zone = ZoneInfo(meta.get("exchangeTimezoneName", "UTC"))
    daily = str(meta.get("dataGranularity", "1d")).endswith("d")
    local = [datetime.fromtimestamp(t, tz=zone) for t in stamps]
    index = pd.DatetimeIndex(
        [pd.Timestamp(d.date()) if daily else pd.Timestamp(d.replace(tzinfo=None)) for d in local],
        name="date",
    )
    frame = pd.DataFrame({c: np.array(q[c], dtype="float64") for c in COLUMNS}, index=index)

    adjusted = result["indicators"].get("adjclose")
    if adjusted:
        adj = np.array(adjusted[0]["adjclose"], dtype="float64")
        if len(adj) != len(stamps):
            raise DataError(f"{name}: cierre ajustado de distinta longitud")
    else:
        adj = None

    kind: Kind = "crypto" if meta.get("instrumentType") == "CRYPTOCURRENCY" else "equity"
    frame = _apply_pending_splits(frame, result.get("events", {}).get("splits", {}), zone)
    if adj is not None:
        # Factor de dividendos: el mismo para toda la vela
        factor = adj / np.array(q["close"], dtype="float64")
        factor = np.where(np.isfinite(factor), factor, 1.0)
        for column in ("open", "high", "low", "close"):
            frame[column] = frame[column] * factor

    if daily:
        frame = _drop_unfinished(frame, kind, zone, now or datetime.now(UTC))

    prices = frame[["open", "high", "low", "close"]]
    empty = prices.isna().any(axis=1)
    dropped = int(empty.sum())
    if len(frame) and dropped / len(frame) > MAX_NULL_SHARE:
        raise DataError(f"{name}: {dropped} de {len(frame)} velas vacías")
    frame = frame[~empty].copy()
    frame["volume"] = frame["volume"].fillna(0.0)
    if frame.empty:
        raise DataError(f"{name}: sin velas cerradas")
    return Bars(symbol=name, currency=str(meta["currency"]), kind=kind, frame=frame, dropped_rows=dropped)


def _apply_pending_splits(frame: pd.DataFrame, splits: dict[str, Any], zone: ZoneInfo) -> pd.DataFrame:
    """Yahoo ya entrega los precios ajustados por split; solo se corrige si el salto sigue ahí."""
    for event in sorted(splits.values(), key=lambda e: e["date"]):
        day = pd.Timestamp(datetime.fromtimestamp(event["date"], tz=zone).date())
        ratio = event["numerator"] / event["denominator"]
        before = frame[frame.index < day]["close"].dropna()
        after = frame[frame.index >= day]["open"].dropna()
        if before.empty or after.empty or ratio <= 0 or ratio == 1:
            continue
        jump = before.iloc[-1] / after.iloc[0]
        if abs(jump / ratio - 1) < SPLIT_TOLERANCE:
            mask = frame.index < day
            frame.loc[mask, ["open", "high", "low", "close"]] /= ratio
            frame.loc[mask, "volume"] *= ratio
    return frame


def _drop_unfinished(frame: pd.DataFrame, kind: Kind, zone: ZoneInfo, now: datetime) -> pd.DataFrame:
    """Quita la vela del día en curso: su cierre todavía no existe."""
    local = now.astimezone(UTC if kind == "crypto" else zone)
    closed_hour = 24 if kind == "crypto" else 17  # margen tras el cierre regular
    last_closed = local.date() if local.hour >= closed_hour else local.date() - timedelta(days=1)
    return frame[frame.index <= pd.Timestamp(last_closed)]


def parse_spark(payload: Any) -> dict[str, pd.Series]:
    """Cierres diarios de una respuesta `spark` (solo cierres; no sirve para probar estrategias)."""
    out: dict[str, pd.Series] = {}
    try:
        results = payload["spark"]["result"]
        for item in results:
            response = item["response"][0]
            zone = ZoneInfo(response["meta"].get("exchangeTimezoneName", "UTC"))
            days = [pd.Timestamp(datetime.fromtimestamp(t, tz=zone).date()) for t in response["timestamp"]]
            closes = response["indicators"]["quote"][0]["close"]
            series = pd.Series(np.array(closes, dtype="float64"), index=pd.DatetimeIndex(days, name="date"))
            out[item["symbol"]] = series.dropna()
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise DataError("respuesta spark sin datos utilizables") from error
    return out
