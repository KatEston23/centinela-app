"""Reúne lo que hace falta para decidir los avisos: cartera, precios del momento y noticias."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from centinela.data import cache, yahoo
from centinela.data.bars import Bars, DataError
from centinela.notify.messages import Holding
from centinela.signals.market import read_optional
from centinela.state.schema import State
from centinela.tracking import signals_log

Live = Callable[[str], tuple[float, float] | None]  # símbolo → (precio, cierre anterior)


def holdings(state: State, folder: Path, notes: dict[str, Any], *, client: httpx.Client | None) -> list[Holding]:
    """Las posiciones valoradas en el último `build-state`, con el precio más reciente disponible."""
    positions = (state.portfolio or {}).get("positions") or []
    links = ((state.portfolio or {}).get("matches") or {}).get("linked") or []
    out: list[Holding] = []
    for p in positions:
        symbol = str(p["symbol"])
        bars = _bars(symbol, folder, client)
        if bars is None or len(bars) < 2:
            continue
        closes = bars.frame["close"].to_numpy()
        price, previous = float(closes[-1]), float(closes[-2])
        if client is not None and (live := yahoo.fetch_last_price(symbol, client=client)):
            price, previous = live
        sma200 = float(np.mean(closes[-200:])) if len(closes) >= 200 else None
        stop = next((x.get("stop") for x in links if x.get("symbol") == symbol and x.get("stop")), None)
        out.append(Holding(symbol, float(p.get("weight") or 0), price, previous, sma200, stop, notes.get(symbol)))
    return out


def _bars(symbol: str, folder: Path, client: httpx.Client | None) -> Bars | None:
    if client is not None:
        try:
            return yahoo.fetch_daily(symbol, client=client, span="2y")
        except DataError:
            pass
    return cache.read(symbol, folder)


def new_signals(path: Path, universe_day: str | None, names: dict[str, str]) -> list[dict[str, str]]:
    """Señales de estrategias en seguimiento que acaban de aparecer (entran en la próxima apertura)."""
    if not path.exists():
        return []
    try:
        book = signals_log.load(path)
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return []
    return [{"id": f"{p['strategy']}:{p['symbol']}:{p['signal_date']}", "symbol": p["symbol"],
             "name": names.get(p["strategy"], p["strategy"])} for p in book.pending]


def notes(folder: Path) -> dict[str, Any]:
    found = read_optional(folder / "notes.json").get("notes")
    return found if isinstance(found, dict) else {}
