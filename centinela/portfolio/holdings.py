"""Posiciones a partir de los movimientos. Port de `holdingsFromLedger` y del Robo-Advisor de la v1."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from centinela.portfolio.revolut_csv import LedgerRow


@dataclass
class Holding:
    symbol: str  # ticker de Revolut
    quote: str  # símbolo de cotización
    qty: float
    cost: float
    cost_eur_hist: float | None
    cur: str
    realized: float = 0.0
    dividends: float = 0.0
    source: str = "Revolut Invest"

    @property
    def avg(self) -> float:
        return self.cost / self.qty


def holdings_from_ledger(rows: Sequence[LedgerRow], ticker_map: dict[str, str] | None = None) -> list[Holding]:
    found: dict[str, Holding] = {}
    for r in rows:
        if not r.t or r.k not in ("buy", "sell", "split"):
            continue
        x = found.get(r.t)
        if x is None:
            x = found[r.t] = Holding(r.t, (ticker_map or {}).get(r.t) or r.t.replace(".", "-", 1), 0.0, 0.0, 0.0, r.cur)
        qty = r.q if r.q is not None else (abs(r.tot or 0) / r.p if r.p else 0.0)
        if r.k == "buy":
            amount = qty * r.p if r.p is not None else abs(r.tot or 0)
            x.qty += qty
            x.cost += amount
            # Coste en euros al cambio del día de compra, si el extracto lo trae
            euros = amount if r.cur == "EUR" else (amount / r.fx if r.fx else None)
            x.cost_eur_hist = None if x.cost_eur_hist is None or euros is None else x.cost_eur_hist + euros
        elif r.k == "sell":
            average = x.cost / x.qty if x.qty else 0.0
            sold = min(qty, x.qty)
            share = sold / x.qty if x.qty else 0.0
            x.realized += sold * ((r.p if r.p is not None else average) - average)
            if x.cost_eur_hist is not None:
                x.cost_eur_hist -= x.cost_eur_hist * share
            x.qty -= sold
            x.cost -= sold * average
        else:
            x.qty += qty
    for r in rows:
        if r.k == "div" and r.t in found:
            found[r.t].dividends += abs(r.tot or 0)
    return [h for h in found.values() if h.qty > 1e-9]


def classify(name: str) -> tuple[str, str]:
    """Clase de activo y región a partir del nombre del fondo."""
    n = name.replace("S Plus P", "S&P")

    def has(pattern: str) -> bool:
        return re.search(pattern, n, re.I) is not None

    if has(r"Commodit"):
        kind = "Materias primas"
    elif has(r"Bond|Treasury|Gilt|Government|Govt|Corporate|High Yield|Aggregate|TIPS|Obligation"):
        kind = "Bonos"
    else:
        kind = "Acciones"
    regions = (
        (r"Emerging", "Emergentes"), (r"Korea", "Corea"), (r"Japan", "Japón"), (r"UK |Gilt", "Reino Unido"),
        (r"S&P 500|Nasdaq|\bUS\b|USA|Treasury", "EE. UU."), (r"Europe|Stoxx|\bEUR\b|\bEuro\b", "Europa"),
    )
    return kind, next((label for pattern, label in regions if has(pattern)), "Mundo")


def robot_summary(rows: Sequence[LedgerRow], prices: dict[str, float], names: dict[str, str]) -> dict[str, Any]:
    """Robo-Advisor: valor, dinero aportado, resultado y reparto. Precios en EUR; sin precio, coste medio."""
    positions: list[dict[str, Any]] = []
    for h in holdings_from_ledger(rows):
        price = prices.get(h.symbol, h.avg)
        name = names.get(h.symbol, h.symbol)
        kind, region = classify(name)
        positions.append({"symbol": h.symbol, "name": name, "qty": h.qty, "avg": h.avg, "price": price,
                          "value": h.qty * price, "priced": h.symbol in prices, "class": kind, "region": region})
    cash = invested = fees = 0.0
    for r in rows:
        amount = abs(r.tot or 0)
        if r.k == "cash":
            cash += amount
            invested += amount
        elif r.k == "out":
            cash -= amount
            invested -= amount
        elif r.k == "buy":
            cash -= amount
        elif r.k in ("sell", "div"):
            cash += amount
        elif r.k == "fee":
            cash -= amount
            fees += amount
    cash = max(0.0, round(cash, 2))
    value = sum(p["value"] for p in positions) + cash
    for p in positions:
        p["weight"] = p["value"] / value if value else 0.0

    def group(key: str) -> list[dict[str, Any]]:
        totals: dict[str, float] = {}
        for p in positions:
            totals[p[key]] = totals.get(p[key], 0.0) + p["value"]
        return sorted(({"name": k, "weight": v / value if value else 0.0} for k, v in totals.items()),
                      key=lambda g: -float(str(g["weight"])))

    return {
        "positions": sorted(positions, key=lambda p: -p["value"]), "value": value, "invested": invested,
        "cash": cash, "fees": fees, "pnl": value - invested,
        "pnl_pct": value / invested - 1 if invested else None,
        "by_class": group("class"), "by_region": group("region"),
        "unpriced": [p["symbol"] for p in positions if not p["priced"]],
    }
