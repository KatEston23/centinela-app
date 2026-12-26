"""Comisiones y resultado realizado (también de posiciones ya cerradas), y contraste con el P&L."""

from collections.abc import Sequence
from dataclasses import dataclass

from centinela.portfolio.revolut_csv import LedgerRow
from centinela.portfolio.revolut_pnl import Sell
from centinela.text import day, num

PRICE_ROUNDING = 0.005  # el extracto redondea el precio a 2 decimales
LINE_TOLERANCE = 0.02


def fee_of(row: LedgerRow) -> float:
    """Comisión incluida en el total. Una diferencia explicable por el redondeo del precio no lo es."""
    if row.k not in ("buy", "sell") or not row.q or row.p is None or row.tot is None:
        return 0.0
    difference = abs(row.tot) - row.q * row.p if row.k == "buy" else row.q * row.p - abs(row.tot)
    return difference if difference > row.q * PRICE_ROUNDING + 1e-9 else 0.0


def gross_of(row: LedgerRow) -> float:
    """Importe sin comisión. Si no hay comisión, el total es más preciso que cantidad × precio."""
    quantity, price = row.q or 0.0, row.p or 0.0
    if row.tot is not None and fee_of(row) == 0:
        return abs(row.tot)
    return quantity * price


@dataclass
class Lot:
    qty: float
    gross: float  # coste sin comisión
    fee: float


@dataclass(frozen=True)
class Sale:
    symbol: str
    date: str
    currency: str
    qty: float
    gross: float
    fees: float


@dataclass(frozen=True)
class Result:
    symbol: str
    currency: str
    gross: float
    fees: float
    net: float
    closed: bool


def _replay(rows: Sequence[LedgerRow]) -> tuple[list[Sale], dict[str, list[Lot]]]:
    """Primero en entrar, primero en salir (así detalla los lotes el extracto de pérdidas y ganancias)."""
    lots: dict[str, list[Lot]] = {}
    sales: list[Sale] = []
    for row in rows:
        if not row.t or row.k not in ("buy", "sell", "split"):
            continue
        queue = lots.setdefault(row.t, [])
        quantity = row.q if row.q is not None else 0.0
        if row.k == "buy":
            queue.append(Lot(quantity, gross_of(row), fee_of(row)))
        elif row.k == "split":
            held = sum(x.qty for x in queue)
            if held > 0:
                for lot in queue:
                    lot.qty *= (held + quantity) / held
        else:
            left, cost, cost_fee = quantity, 0.0, 0.0
            while left > 1e-9 and queue:
                lot = queue[0]
                share = min(1.0, left / lot.qty)
                cost += lot.gross * share
                cost_fee += lot.fee * share
                left -= lot.qty * share
                lot.qty -= lot.qty * share
                lot.gross -= lot.gross * share
                lot.fee -= lot.fee * share
                if lot.qty <= 1e-9:
                    queue.pop(0)
            sold = quantity - max(left, 0.0)
            if sold > 0:
                part = sold / quantity
                sales.append(Sale(row.t, row.d[:10], row.cur, sold, gross_of(row) * part - cost,
                                  cost_fee + fee_of(row) * part))
    return sales, lots


def results(rows: Sequence[LedgerRow]) -> list[Result]:
    sales, lots = _replay(rows)
    held = {symbol: sum(x.qty for x in queue) for symbol, queue in lots.items()}
    out: list[Result] = []
    for symbol, currency in sorted({(s.symbol, s.currency) for s in sales}):
        mine = [s for s in sales if (s.symbol, s.currency) == (symbol, currency)]
        gross, fees = sum(s.gross for s in mine), sum(s.fees for s in mine)
        out.append(Result(symbol, currency, gross, fees, gross - fees, held.get(symbol, 0.0) <= 1e-9))
    return out


def open_fees(rows: Sequence[LedgerRow]) -> dict[str, float]:
    """Comisiones de compra de lo que sigue en cartera, en la divisa de cada valor."""
    _, lots = _replay(rows)
    return {symbol: sum(x.fee for x in queue) for symbol, queue in lots.items() if queue}


def contrast(rows: Sequence[LedgerRow], pnl: Sequence[Sell]) -> list[str]:
    """Resultado bruto del extracto frente al del P&L, por valor y día de venta."""
    sales, _ = _replay(rows)
    groups: dict[tuple[str, str], list[Sell]] = {}
    for line in pnl:
        groups.setdefault((line.symbol, line.sold), []).append(line)
    warnings: list[str] = []
    for (symbol, sold), lines in sorted(groups.items()):
        mine = [s for s in sales if (s.symbol, s.date) == (symbol, sold)]
        if not mine:
            warnings.append(f"{symbol}, venta del {day(sold)}: no está en el extracto de cuenta")
            continue
        ours, theirs = sum(s.gross for s in mine), sum(x.gross_pnl for x in lines)
        if abs(ours - theirs) > LINE_TOLERANCE * len(lines) + 1e-9:
            warnings.append(f"{symbol}, venta del {day(sold)}: el resultado no cuadra con el P&L "
                            f"(diferencia de {num(abs(ours - theirs))} {lines[0].currency})")
    return warnings
