"""Enlaza las compras reales del usuario con las señales. Esto solo vive en el estado cifrado."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from centinela.portfolio.revolut_csv import LedgerRow
from centinela.tracking.signals_log import Signal

WINDOW_BUSINESS_DAYS = 2  # margen entre la entrada teórica y la compra real


@dataclass(frozen=True)
class Link:
    signal_id: str
    symbol: str
    entry_date: str
    entry_price: float
    pct: float | None  # None mientras siga abierta
    r: float | None
    stop: float | None = None  # solo mientras la posición siga abierta


@dataclass(frozen=True)
class Ambiguity:
    key: str  # "símbolo|fecha de la compra"
    symbol: str
    signal_ids: list[str]


@dataclass(frozen=True)
class Matches:
    linked: list[Link]
    ambiguous: list[Ambiguity]


def _within(entry: str, bought: str) -> bool:
    start, end = date.fromisoformat(entry), date.fromisoformat(bought)
    if end < start:
        return False
    return int(np.busday_count(start, end)) <= WINDOW_BUSINESS_DAYS


def link(
    signals: Sequence[Signal], rows: Sequence[LedgerRow], ticker_map: dict[str, str],
    *, choices: dict[str, str] | None = None,
) -> Matches:
    """`choices` guarda lo que el usuario contestó a una ambigüedad: clave → id de señal."""
    choices = choices or {}

    def symbol_of(row: LedgerRow) -> str:
        return ticker_map.get(row.t, row.t.replace(".", "-"))

    buys: dict[tuple[str, str], list[LedgerRow]] = {}
    for r in rows:
        if r.k == "buy" and r.q and r.p:
            buys.setdefault((symbol_of(r), r.d[:10]), []).append(r)

    candidates = {
        key: sorted(s.id for s in signals if s.symbol == key[0] and _within(s.entry_date, key[1]))
        for key in buys
    }
    claims: dict[str, list[tuple[str, str]]] = {}
    for key, ids in candidates.items():
        for sid in ids:
            claims.setdefault(sid, []).append(key)

    by_id = {s.id: s for s in signals}
    linked: list[Link] = []
    ambiguous: list[Ambiguity] = []
    for key, ids in sorted(candidates.items()):
        if not ids:
            continue
        name = f"{key[0]}|{key[1]}"
        chosen = choices.get(name)
        if chosen not in ids:
            chosen = ids[0] if len(ids) == 1 and len(claims[ids[0]]) == 1 else None
        if chosen is None:
            ambiguous.append(Ambiguity(name, key[0], ids))
        else:
            later = [r for r in rows if symbol_of(r) == key[0] and r.k == "sell"]
            linked.append(_result(by_id[chosen], buys[key], later))
    return Matches(linked, ambiguous)


def _result(signal: Signal, buys: Sequence[LedgerRow], sells: Sequence[LedgerRow]) -> Link:
    qty = sum(b.q or 0 for b in buys)
    price = sum((b.q or 0) * (b.p or 0) for b in buys) / qty
    first = buys[0].d
    left, proceeds = qty, 0.0
    for r in sells:  # ventas posteriores del mismo valor, en orden
        if r.q and r.p and r.d > first and left > 1e-9:
            sold = min(left, r.q)
            proceeds += sold * r.p
            left -= sold
    pct = r_multiple = None
    if left <= 1e-9:
        pct = proceeds / (qty * price) - 1
        risk = (signal.entry - signal.stop) / signal.entry
        r_multiple = pct / risk if risk > 0 else None
    stop = (signal.current_stop or signal.stop) if pct is None and signal.status == "open" else None
    return Link(signal.id, signal.symbol, first[:10], price, pct, r_multiple, stop)
