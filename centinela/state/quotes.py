"""Precios y cambios para valorar la cartera: de la caché y, si se pide, de Yahoo."""

from pathlib import Path

import httpx

from centinela.data import cache, yahoo
from centinela.data.bars import Bars, DataError
from centinela.portfolio.holdings import holdings_from_ledger
from centinela.portfolio.revolut_csv import rows_from_dicts
from centinela.state.build import Quote, symbol_map
from centinela.state.schema import State


def wanted_symbols(state: State) -> set[str]:
    out: set[str] = set()
    if state.ledger:
        rows = rows_from_dicts(r.model_dump() for r in state.ledger.rows)
        out |= {h.quote for h in holdings_from_ledger(rows, state.ticker_map)}
    if state.robot_ledger:
        rows = rows_from_dicts(r.model_dump() for r in state.robot_ledger.rows)
        out |= {h.quote for h in holdings_from_ledger(rows, symbol_map(state))}
    for a in (state.crypto or {}).get("assets") or []:
        if a.get("asset") not in ("EUR", "USD", "GBP"):
            out.add(f"{a['asset']}-EUR")
    out |= {str(m["symbol"]) for m in state.manual}
    return out


def collect(
    state: State, folder: Path, *, fetch: bool, client: httpx.Client | None = None
) -> tuple[dict[str, Quote], dict[str, float]]:
    """(símbolo → último cierre, divisa → unidades por EUR). Lo que falle queda sin precio."""
    own = client is None and fetch
    session = httpx.Client(timeout=30) if own else client

    def load(symbol: str) -> Bars | None:
        if fetch and session is not None:
            try:
                return yahoo.fetch_daily(symbol, client=session, span="1mo")
            except DataError:
                pass
        return cache.read(symbol, folder)

    try:
        prices: dict[str, Quote] = {}
        for symbol in sorted(wanted_symbols(state)):
            if bars := load(symbol):
                prices[symbol] = Quote(float(bars.frame["close"].iloc[-1]), bars.currency, bars.kind)
        per_eur: dict[str, float] = {}
        for currency in sorted({q.currency for q in prices.values()} | {"USD", "GBP"}):
            if currency != "EUR" and (bars := load(f"EUR{currency}=X")):
                per_eur[currency] = float(bars.frame["close"].iloc[-1])
        return prices, per_eur
    finally:
        if own and session is not None:
            session.close()
