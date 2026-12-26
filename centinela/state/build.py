"""Valora la cartera real con precios públicos. El resultado solo se guarda cifrado."""

from dataclasses import asdict, dataclass
from typing import Any

from centinela.portfolio import holdings, realized
from centinela.portfolio.revolut_csv import rows_from_dicts
from centinela.portfolio.revolut_pnl import Sell
from centinela.portfolio.robo import ROBO_MAP
from centinela.risk import limits as risk_limits
from centinela.risk.money import Money, Rates
from centinela.state.schema import State
from centinela.tracking import match_real
from centinela.tracking.signals_log import Signal

HISTORY_DAYS = 800


def symbol_map(state: State) -> dict[str, str]:
    """Ticker de Revolut → símbolo de cotización."""
    saved = (state.v1_extra.get("robot") or {}).get("map") or {}
    return {**ROBO_MAP, **saved, **state.ticker_map}


@dataclass(frozen=True)
class Quote:
    price: float
    currency: str
    kind: str  # equity | crypto


def value(
    state: State, quotes: dict[str, Quote], per_eur: dict[str, float], *, limits: risk_limits.Limits | None,
    today: str, history: dict[str, float] | None = None, signals: list[Signal] | None = None,
) -> dict[str, Any]:
    limits = limits or risk_limits.load()
    rates = Rates(per_eur)
    unpriced: list[str] = []
    positions: list[dict[str, Any]] = []

    def euros(amount: float, currency: str) -> float | None:
        try:
            return rates.convert(Money(amount, currency), "EUR").amount
        except KeyError:
            return None

    def add(symbol: str, quote_symbol: str, qty: float, avg: float | None, currency: str, source: str,
            kind: str, live_eur: float | None = None, cost_eur: float | None = None,
            fees: float | None = None) -> None:
        quote = quotes.get(quote_symbol)
        price_eur: float | None = live_eur
        if price_eur is None and quote is not None:
            price_eur = euros(quote.price, quote.currency)
        if price_eur is None:
            unpriced.append(symbol)
        if cost_eur is None and avg is not None:
            cost_eur = euros(qty * avg, currency)
        worth = None if price_eur is None else qty * price_eur
        fees_eur = None if fees is None else euros(fees, currency)
        pnl = None if worth is None or cost_eur is None else worth - cost_eur
        positions.append({
            "symbol": quote_symbol, "label": symbol, "qty": qty, "avg": avg, "currency": currency, "source": source,
            "kind": kind, "price_eur": price_eur, "value_eur": worth, "cost_eur": cost_eur,
            "pnl_eur": pnl, "fees_eur": fees_eur,
            "pnl_net_eur": None if pnl is None or fees_eur is None else pnl - fees_eur,
        })

    if state.ledger:
        rows = rows_from_dicts(r.model_dump() for r in state.ledger.rows)
        paid = realized.open_fees(rows)
        for h in holdings.holdings_from_ledger(rows, state.ticker_map):
            quote = quotes.get(h.quote)
            add(h.symbol, h.quote, h.qty, h.avg, h.cur, h.source, quote.kind if quote else "equity",
                fees=paid.get(h.symbol, 0.0))
    for a in (state.crypto or {}).get("assets") or []:
        if a.get("asset") not in ("EUR", "USD", "GBP"):
            add(a["asset"], f"{a['asset']}-EUR", a["qty"], a.get("avgEur"), "EUR", "Revolut X", "crypto",
                (a.get("live") or {}).get("priceEur"), a.get("costEur"))
    for m in state.manual:
        symbol = str(m["symbol"])
        add(symbol, symbol, float(m["qty"]), m.get("avg"), m.get("cur") or "EUR", "Manual",
            "crypto" if symbol.endswith("-EUR") else "equity")

    robot: dict[str, Any] | None = None
    if state.robot_ledger:
        rows = rows_from_dicts(r.model_dump() for r in state.robot_ledger.rows)
        prices: dict[str, float] = {}
        for h in holdings.holdings_from_ledger(rows, symbol_map(state)):
            quote = quotes.get(h.quote)
            if quote and (eur := euros(quote.price, quote.currency)) is not None:
                prices[h.symbol] = eur
        robot = holdings.robot_summary(rows, prices, {})
        unpriced += robot["unpriced"]

    total = sum(p["value_eur"] or 0 for p in positions) + (robot["value"] if robot else 0)
    for p in positions:
        p["weight"] = (p["value_eur"] or 0) / total if total else 0
    crypto_eur = sum(p["value_eur"] or 0 for p in positions if p["kind"] == "crypto")

    record = dict(history if history is not None else state.equity_history)
    # Con algún valor sin precio el total sería falso: no se anota
    if total > 0 and not unpriced:
        record[today] = round(total, 2)
    record = dict(sorted(record.items())[-HISTORY_DAYS:])
    peak = max([total, *record.values()], default=0)
    drawdown = 1 - total / peak if peak and not unpriced else 0.0

    matches = None
    if signals and state.ledger:
        rows = rows_from_dicts(r.model_dump() for r in state.ledger.rows)
        matches = asdict(match_real.link(signals, rows, state.ticker_map, choices=state.signal_choices))

    results: list[dict[str, Any]] = []
    warnings: list[str] = []
    withheld: dict[str, float] = {}
    if state.ledger:
        rows = rows_from_dicts(r.model_dump() for r in state.ledger.rows)
        results = [asdict(x) for x in realized.results(rows)]
        if state.pnl:
            warnings = realized.contrast(rows, [Sell(**x) for x in state.pnl["sells"]])
    for line in (state.pnl or {}).get("income", []):
        withheld[line["currency"]] = withheld.get(line["currency"], 0.0) + line["withholding"]
    imported = state.ledger and (state.ledger.modified_at or state.ledger.imported_at)

    return {
        "realized": results, "warnings": warnings, "statement_date": imported[:10] if imported else None,
        "withholding": [{"currency": k, "amount": round(v, 2)} for k, v in sorted(withheld.items())],
        "drive_error": (state.drive or {}).get("error"),
        "at": today, "total_eur": total, "crypto_eur": crypto_eur, "positions": positions, "robot": robot,
        "unpriced": unpriced, "peak_eur": peak, "drawdown": drawdown,
        "braked": drawdown >= limits.drawdown_brake - 1e-9,
        "over_limit": [p["symbol"] for p in positions if p["weight"] > limits.max_position],
        "crypto_over_limit": bool(total and crypto_eur / total > limits.max_crypto),
        "equity_history": record, "matches": matches,
    }
