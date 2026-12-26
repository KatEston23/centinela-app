"""Lector del extracto de cuenta de Revolut. Port de `importRevolut` (web/centinela.html de la v1)."""

import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any


class StatementError(Exception):
    pass


@dataclass(frozen=True)
class LedgerRow:
    d: str  # ISO en UTC
    t: str  # ticker de Revolut
    k: str  # buy, sell, div, split, fee, out, cash
    q: float | None
    p: float | None
    tot: float | None
    cur: str
    fx: float | None  # unidades de la divisa por 1 EUR el día del movimiento

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def split_csv(text: str) -> list[list[str]]:
    first = re.split(r"\r?\n", text, maxsplit=1)[0]
    delimiter = ";" if first.count(";") > first.count(",") else ","
    rows: list[list[str]] = []
    row: list[str] = []
    cell = ""
    quoted = False
    i = 0
    while i < len(text):
        c = text[i]
        if quoted:
            if c == '"':
                if text[i + 1 : i + 2] == '"':
                    cell += '"'
                    i += 1
                else:
                    quoted = False
            else:
                cell += c
        elif c == '"':
            quoted = True
        elif c == delimiter:
            row.append(cell)
            cell = ""
        elif c in "\r\n":
            if c == "\r" and text[i + 1 : i + 2] == "\n":
                i += 1
            row.append(cell)
            if any(x.strip() for x in row):
                rows.append(row)
            row, cell = [], ""
        else:
            cell += c
        i += 1
    row.append(cell)
    if any(x.strip() for x in row):
        rows.append(row)
    return rows


def parse_number(value: str | None) -> float | None:
    if value is None:
        return None
    text = re.sub(r"[^\d.,\-]", "", str(value), flags=re.ASCII)
    if not text or text == "-":
        return None
    comma, dot = text.rfind(","), text.rfind(".")
    if comma > -1 and dot > -1:
        text = text.replace(".", "").replace(",", ".", 1) if comma > dot else text.replace(",", "")
    elif comma > -1:
        text = text.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+", text) else text.replace(",", ".", 1)
    try:
        return float(text)
    except ValueError:
        return None


def iso(moment: datetime) -> str:
    """Mismo formato que `Date.toISOString()` de JavaScript."""
    utc = moment.astimezone(UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def parse_date(value: str) -> str | None:
    text = str(value or "").strip()
    found = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?", text)
    try:
        if found:
            day, month, year, hour, minute, second = found.groups()
            return iso(datetime(int(year), int(month), int(day), int(hour or 12), int(minute or 0),
                                int(second or 0), tzinfo=UTC))
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return iso(moment if moment.tzinfo else moment.replace(tzinfo=UTC))


def currency_of(value: str | None) -> str | None:
    found = re.search(r"\b(USD|EUR|GBP|CHF|DKK|SEK|PLN)\b|[$€£]", str(value or ""))
    if not found:
        return None
    return {"$": "USD", "€": "EUR", "£": "GBP"}.get(found[0], found[1])


KINDS = (
    (r"BUY|COMPRA|IPO|SUBSCRI|SUSCRIP|ALLOCAT|ADJUDIC", "buy"),
    (r"SELL|VENTA", "sell"),
    (r"DIVIDEND", "div"),
    (r"SPLIT|DESDOBL", "split"),
    (r"FEE|COMISI", "fee"),
    (r"WITHDRAW|RETIRAD", "out"),
    (r"TOP.?UP|INGRESO|DEP[OÓ]SITO|TRANSFER", "cash"),
)


def import_statement(text: str) -> list[LedgerRow]:
    rows = split_csv(text.removeprefix("\ufeff"))
    if rows and re.search(r"income from sells|other income|ganancias|p&l|profit", " ".join(rows[0]), re.I):
        raise StatementError(
            "Este es el extracto de ganancias y pérdidas (P&L). No hace falta: suba el extracto de cuenta "
            "(Account statement), que es el que tiene sus compras y ventas."
        )
    if len(rows) < 2:
        raise StatementError("El archivo está vacío o no tiene filas de datos.")
    header = [h.strip().lower() for h in rows[0]]

    def find(*patterns: str) -> int:
        for pattern in patterns:
            for i, name in enumerate(header):
                if re.search(pattern, name):
                    return i
        return -1

    col = {
        "date": find("^date", "^fecha"), "ticker": find("^ticker", "^s[ií]mbolo", "^symbol"),
        "type": find("^type$", "^tipo$", "^type", "^tipo(?! de cambio)"), "qty": find("^quantity", "^cantidad"),
        "price": find("^price", "^precio"), "total": find("^total", "^importe"),
        "cur": find("^currency", "^divisa", "^moneda"), "fx": find("^fx", "tipo de cambio"),
    }
    labels = {"date": "fecha", "ticker": "ticker", "type": "tipo"}
    missing = [es for key, es in labels.items() if col[key] < 0]
    if missing:
        raise StatementError(
            f"No encuentro las columnas {', '.join(missing)}. ¿Es el extracto de cuenta (Account statement) de Invest?"
        )

    def cell(row: list[str], key: str) -> str | None:
        i = col[key]
        return row[i] if 0 <= i < len(row) else None

    out: list[LedgerRow] = []
    for row in rows[1:]:
        raw = (cell(row, "type") or "").upper()
        kind = next((k for pattern, k in KINDS if re.search(pattern, raw)), None)
        if kind is None:
            continue
        date = parse_date(cell(row, "date") or "")
        qty = parse_number(cell(row, "qty"))
        price = parse_number(cell(row, "price"))
        total = parse_number(cell(row, "total"))
        currency = (
            (cell(row, "cur") or "").strip().upper()
            or currency_of(cell(row, "price")) or currency_of(cell(row, "total")) or "USD"
        )
        fx = parse_number(cell(row, "fx"))
        if not date or (kind == "buy" and not qty):  # reservas de una salida a bolsa: aún no son acciones
            continue
        out.append(LedgerRow(
            d=date, t=(cell(row, "ticker") or "").strip().upper(), k=kind,
            q=None if qty is None else abs(qty), p=None if price is None else abs(price),
            tot=total, cur=currency, fx=fx or None,
        ))
    out.sort(key=lambda r: r.d)
    return out


def rows_from_dicts(items: Iterable[dict[str, Any]]) -> list[LedgerRow]:
    return [
        LedgerRow(d=x["d"], t=x.get("t") or "", k=x["k"], q=x.get("q"), p=x.get("p"), tot=x.get("tot"),
                  cur=x.get("cur") or "USD", fx=x.get("fx"))
        for x in items
    ]
