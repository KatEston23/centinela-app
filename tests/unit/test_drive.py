# mypy: disable-error-code="comparison-overlap"
"""Fase 7b. Extractos inventados y puente simulado: nada de red ni datos reales."""

from typing import Any

import httpx
import pytest

from centinela.portfolio import drive, realized, revolut_csv, revolut_pnl
from centinela.state import build
from centinela.state.schema import Ledger, Row, State

HEADER = "Date,Ticker,Type,Quantity,Price per share,Total Amount,Currency,FX Rate"


def statement(*lines: tuple[str, str, str, float, float, float]) -> str:
    """(fecha, ticker, tipo, cantidad, precio, total)"""
    body = [f"{d}T15:00:00.000Z,{t},{k},{q},USD {p:.2f},USD {total:.2f},USD,1.1" for d, t, k, q, p, total in lines]
    return "\n".join([HEADER, *body]) + "\n\n"


BUY = ("2026-03-02", "AAA", "BUY - MARKET", 10.0, 20.0, 201.0)  # 1 de comisión
SELL = ("2026-04-02", "AAA", "SELL - MARKET", 10.0, 25.0, 249.0)  # 1 de comisión


def pnl_text(lines: list[str], income: list[str] | None = None, *, spanish: bool = False) -> str:
    sells = ("Fecha de adquisición,Fecha de venta,Símbolo,Nombre del valor,ISIN,País,Cantidad,Base de coste,"
             "Ingresos brutos,PyG brutas,Divisa" if spanish else
             "Date acquired,Date sold,Symbol,Security name,ISIN,Country,Quantity,Cost basis,Gross proceeds,Gross PnL,Currency")
    other = ("Fecha,Símbolo,Nombre del valor,ISIN,País,Importe bruto,Retención,Importe neto,Divisa" if spanish else
             "Date,Symbol,Security name,ISIN,Country,Gross amount,Withholding tax,Net Amount,Currency")
    title_a, title_b = ("Ingresos por ventas  ", "Otros ingresos y comisiones ") if spanish else (
        "Income from Sells ", "Other income & fees  ")
    return "\n".join([title_a, sells + "  ", *lines, "", "", title_b, other, *(income or []), "", ""])


SOLD = "2026-03-02,2026-04-02,AAA,Alfa Inc,US0000000001,US,10,200.00,250.00,50.00,USD"
DIVIDEND = "2026-03-15,AAA,Alfa Inc,US0000000001,US,€1.00,$0.15,€0.85,USD"


def client(*responses: httpx.Response | Exception) -> httpx.Client:
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return item

    return httpx.Client(transport=httpx.MockTransport(handler))


def reply(*files: tuple[str, str, str]) -> httpx.Response:
    """(id, modificado, texto)"""
    return httpx.Response(200, json={"ok": True, "at": "2026-12-20T00:00:00Z", "files": [
        {"id": i, "name": f"{i}.csv", "modified": m, "kind": "invest", "text": t} for i, m, t in files]})


URL, KEY = "https://puente.example.com/exec", "clave-secreta-del-puente"


def run(state: State, c: httpx.Client, now: str = "2026-12-21T00:00:00Z") -> tuple[State, drive.Report]:
    return drive.sync(state, url=URL, key=KEY, client=c, now=now)


@pytest.mark.parametrize("spanish", [False, True])
def test_reads_both_files_in_english_and_spanish_with_noise(spanish: bool) -> None:
    report = revolut_pnl.parse(pnl_text([SOLD], [DIVIDEND], spanish=spanish))
    (sell,), (income,) = report.sells, report.income
    assert (sell.symbol, sell.isin, sell.qty, sell.gross_pnl, sell.sold) == ("AAA", "US0000000001", 10, 50, "2026-04-02")
    assert (income.gross, income.withholding, income.net, income.currency) == (1.0, 0.15, 0.85, "USD")
    assert drive.classify(pnl_text([SOLD], spanish=spanish)) == "pnl"
    assert drive.classify(statement(BUY) + "  \n\n") == "statement"
    assert drive.classify("a,b\n1,2") == "other"


def row(line: tuple[str, str, str, float, float, float]) -> revolut_csv.LedgerRow:
    return revolut_csv.import_statement(statement(line))[0]


def test_buy_sell_and_rounding_fees() -> None:
    assert realized.fee_of(row(BUY)) == pytest.approx(1.0)
    assert realized.fee_of(row(SELL)) == pytest.approx(1.0)
    # precio redondeado a 2 decimales: 1000 x 0,005 de margen no es comisión
    assert realized.fee_of(row(("2026-03-02", "B", "BUY - MARKET", 1000, 2.00, 2004.0))) == 0
    assert realized.fee_of(row(("2026-03-02", "B", "SELL - MARKET", 1000, 2.00, 1996.0))) == 0
    assert realized.fee_of(row(("2026-03-02", "B", "BUY - MARKET", 1000, 2.00, 2006.0))) == pytest.approx(6.0)


def test_a_closed_position_keeps_its_result_gross_and_net() -> None:
    (result,) = realized.results(revolut_csv.import_statement(statement(BUY, SELL)))
    assert result.symbol == "AAA" and result.closed
    assert (result.gross, result.fees, result.net) == (pytest.approx(50), pytest.approx(2), pytest.approx(48))


def test_several_lots_sold_at_once() -> None:
    rows = revolut_csv.import_statement(statement(
        ("2026-01-05", "AAA", "BUY - MARKET", 5, 10, 50), ("2026-02-05", "AAA", "BUY - MARKET", 5, 20, 100),
        ("2026-04-02", "AAA", "SELL - MARKET", 8, 30, 240),
    ))
    (result,) = realized.results(rows)
    assert result.gross == pytest.approx(5 * 20 + 3 * 10)  # primero entra, primero sale
    assert not result.closed
    lines = ["2026-01-05,2026-04-02,AAA,Alfa,US1,US,5,50,150,100,USD",
             "2026-02-05,2026-04-02,AAA,Alfa,US1,US,3,60,90,30,USD"]
    assert realized.contrast(rows, revolut_pnl.parse(pnl_text(lines)).sells) == []


def test_split_keeps_the_cost_of_the_lots() -> None:
    rows = revolut_csv.import_statement(statement(
        ("2026-01-05", "AAA", "BUY - MARKET", 5, 100, 500), ("2026-02-01", "AAA", "STOCK SPLIT", 5, 0, 0),
        ("2026-03-01", "AAA", "SELL - MARKET", 10, 60, 600),
    ))
    assert realized.results(rows)[0].gross == pytest.approx(100)


def test_gross_result_must_match_the_pnl_within_two_cents_per_line() -> None:
    rows = revolut_csv.import_statement(statement(BUY, SELL))
    close = SOLD.replace("50.00,USD", "50.02,USD")
    far = SOLD.replace("50.00,USD", "50.03,USD")
    assert realized.contrast(rows, revolut_pnl.parse(pnl_text([close])).sells) == []
    (warning,) = realized.contrast(rows, revolut_pnl.parse(pnl_text([far])).sells)
    assert "AAA" in warning and "02/04/2026" in warning
    (missing,) = realized.contrast([], revolut_pnl.parse(pnl_text([SOLD])).sells)
    assert "no está en el extracto" in missing


def test_drive_imports_and_two_runs_do_not_duplicate() -> None:
    files = (("s1", "2026-12-01T00:00:00Z", statement(BUY, SELL)), ("p1", "2026-12-01T00:00:00Z", pnl_text([SOLD], [DIVIDEND])))
    state, report = run(State(), client(reply(*files)))
    assert (report.statement, report.pnl) == (True, True)
    assert state.movement_count() == 2 and state.drive is not None and state.drive["statement_at"] == "2026-12-01T00:00:00Z"
    again, report = run(state, client(reply(*files)))
    assert (report.statement, report.pnl) == (False, False)
    assert again.movement_count() == 2 and again.pnl == state.pnl
    third, _ = run(state, client(reply(("p2", "2026-12-02T00:00:00Z", pnl_text([SOLD], [DIVIDEND])))))
    assert third.pnl == state.pnl  # la misma línea en otro fichero no se cuenta dos veces


@pytest.mark.parametrize(("modified", "text"), [
    ("2026-12-05T00:00:00Z", statement(BUY)),  # menos movimientos
    ("2026-11-01T00:00:00Z", statement(BUY, SELL, ("2026-05-01", "B", "BUY - MARKET", 1, 5, 5))),  # fichero más antiguo
    ("2026-12-05T00:00:00Z", statement(("2025-01-01", "B", "BUY - MARKET", 1, 5, 5),
                                       ("2025-01-02", "B", "BUY - MARKET", 1, 5, 5),
                                       ("2025-01-03", "B", "BUY - MARKET", 1, 5, 5))),  # movimientos anteriores
])
def test_a_smaller_or_older_statement_does_not_replace(modified: str, text: str) -> None:
    state, _ = run(State(), client(reply(("s1", "2026-12-01T00:00:00Z", statement(BUY, SELL)))))
    after, report = run(state, client(reply(("s2", modified, text))))
    assert not report.statement and after.ledger == state.ledger


@pytest.mark.parametrize("failure", [
    httpx.ConnectError(f"no route to {URL}?k={KEY}"),
    httpx.Response(500, text=f"error en {URL}?k={KEY}"),
    httpx.Response(200, text="<html>"),
    httpx.Response(200, json={"ok": False, "error": f"clave {KEY} mala"}),
    httpx.Response(200, json={"ok": True, "files": [{"id": "x"}]}),
    httpx.Response(200, json=[1]),
])
def test_bridge_failure_keeps_the_last_data_and_hides_the_secrets(failure: Any) -> None:
    good, _ = run(State(), client(reply(("s1", "2026-12-01T00:00:00Z", statement(BUY)))))
    after, report = run(good, client(failure), now="2026-12-25T00:00:00Z")
    assert after.ledger == good.ledger and after.drive is not None
    assert after.drive["failed_at"] == "2026-12-25T00:00:00Z" and after.drive["since"] == good.drive["since"]  # type: ignore[index]
    for text in (str(report.error), str(after.drive), str(report)):
        assert KEY not in text and "puente.example.com" not in text


def test_unrecognised_statement_is_ignored() -> None:
    state, report = run(State(), client(reply(("z", "2026-12-01T00:00:00Z", "a,b\n1,2"))))
    assert state.ledger is None and report.ignored == 1


def test_robot_funds_are_priced_through_their_yahoo_symbol() -> None:
    rows = [Row(d="2026-03-02T12:00:00.000Z", t="LYTR", k="buy", q=2, p=100, tot=200, cur="EUR")]
    state = State(robot_ledger=Ledger(rows=rows))
    valued = build.value(state, {"LYTR.DE": build.Quote(110, "EUR", "equity")}, {}, limits=None, today="2026-12-26")
    assert valued["unpriced"] == [] and valued["total_eur"] == pytest.approx(220)


def test_portfolio_shows_realized_results_statement_date_and_warnings() -> None:
    state, _ = run(State(), client(reply(
        ("s1", "2026-12-01T00:00:00Z", statement(BUY, SELL)),
        ("p1", "2026-12-01T00:00:00Z", pnl_text([SOLD.replace("50.00,USD", "55.00,USD")], [DIVIDEND])))))
    valued = build.value(state, {}, {"USD": 1.25}, limits=None, today="2026-12-26")
    assert valued["statement_date"] == "2026-12-01"
    assert valued["realized"][0]["net"] == pytest.approx(48) and valued["realized"][0]["closed"]
    assert valued["warnings"] and "AAA" in valued["warnings"][0]
    assert valued["withholding"] == [{"currency": "USD", "amount": 0.15}]


def test_open_positions_show_their_purchase_fees_apart_from_the_v1_cost() -> None:
    lines = statement(BUY, ("2026-03-09", "AAA", "BUY - MARKET", 10.0, 30.0, 301.0),
                      ("2026-04-02", "AAA", "SELL - MARKET", 5.0, 35.0, 174.0))
    state = State(ledger=Ledger(rows=[Row(**r.to_dict()) for r in revolut_csv.import_statement(lines)]))
    valued = build.value(state, {"AAA": build.Quote(40, "USD", "equity")}, {"USD": 1.25}, limits=None,
                         today="2026-12-26")
    (position,) = valued["positions"]
    # quedan medio primer lote (0,50 de comisión) y el segundo entero (1,00)
    assert position["fees_eur"] == pytest.approx(1.5 / 1.25)
    assert position["cost_eur"] == pytest.approx(15 * 25 / 1.25)  # coste medio bruto, como la v1
    assert position["pnl_net_eur"] == pytest.approx(position["pnl_eur"] - position["fees_eur"])
