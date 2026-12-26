"""Extracto de ganancias y pérdidas de Revolut: un CSV con dos tablas.

Las tablas se reconocen por su forma (cabecera con «ISIN» y número de columnas), no por el texto de los
títulos, así que sirve igual en inglés y en español.
"""

from dataclasses import asdict, dataclass
from typing import Any

from centinela.portfolio.revolut_csv import StatementError, parse_date, parse_number, split_csv

SELL_COLUMNS = 11
INCOME_COLUMNS = 9


@dataclass(frozen=True)
class Sell:
    acquired: str
    sold: str
    symbol: str
    name: str
    isin: str
    country: str
    qty: float
    cost_basis: float
    proceeds: float
    gross_pnl: float
    currency: str


@dataclass(frozen=True)
class Income:
    date: str
    symbol: str
    name: str
    isin: str
    country: str
    gross: float
    withholding: float
    net: float
    currency: str


@dataclass(frozen=True)
class Report:
    sells: list[Sell]
    income: list[Income]

    def to_dict(self) -> dict[str, Any]:
        return {"sells": [asdict(s) for s in self.sells], "income": [asdict(i) for i in self.income]}


def _day(value: str) -> str | None:
    found = parse_date(value)
    return found[:10] if found else None


def parse(text: str) -> Report:
    rows = [[c.strip() for c in row] for row in split_csv(text.removeprefix("\ufeff"))]
    sells: list[Sell] = []
    income: list[Income] = []
    table = 0
    tables = 0
    for row in rows:
        while row and not row[-1]:
            row.pop()
        if "ISIN" in row and len(row) in (SELL_COLUMNS, INCOME_COLUMNS):
            table = len(row)
            tables += 1
            continue
        if table == 0 or len(row) != table:
            continue
        if table == SELL_COLUMNS:
            acquired, sold = _day(row[0]), _day(row[1])
            numbers = [parse_number(x) for x in row[6:10]]
            if acquired and sold and all(n is not None for n in numbers):
                qty, cost, proceeds, result = (float(n or 0) for n in numbers)
                sells.append(Sell(acquired, sold, row[2].upper(), row[3], row[4], row[5], qty, cost, proceeds,
                                  result, row[10].upper()))
        else:
            when = _day(row[0])
            numbers = [parse_number(x) for x in row[5:8]]
            if when and all(n is not None for n in numbers):
                gross, tax, net = (float(n or 0) for n in numbers)
                income.append(Income(when, row[1].upper(), row[2], row[3], row[4], gross, tax, net, row[8].upper()))
    if tables == 0:
        raise StatementError("no es un extracto de ganancias y pérdidas")
    return Report(sells, income)
