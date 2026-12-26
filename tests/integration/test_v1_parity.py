"""Python y la v1 deben dar lo mismo. Todos los datos son inventados."""

import base64
import random
from datetime import datetime, timedelta

import pytest

from centinela.portfolio import revolut_csv, revolutx
from centinela.portfolio.holdings import holdings_from_ledger
from centinela.state import crypto
from tests.helpers_v1 import v1

HEADER = "Date,Ticker,Type,Quantity,Price per share,Total Amount,Currency,FX Rate"


def statement(seed: int) -> str:
    rng = random.Random(seed)
    day = datetime(2025, 1, 6, 14, 30)
    held: dict[str, float] = {}
    lines = [HEADER]
    for _ in range(60):
        day += timedelta(days=rng.randint(1, 6))
        stamp = day.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        ticker, cur = rng.choice([("AAA", "USD"), ("BBB", "USD"), ("TPG0", "EUR"), ("CC.D", "GBP")])
        price = round(rng.uniform(5, 500), 2)
        fx = round(rng.uniform(0.8, 1.2), 4)
        roll = rng.random()
        if roll < 0.45 or ticker not in held:
            qty = round(rng.uniform(0.1, 20), 8)
            held[ticker] = held.get(ticker, 0) + qty
            lines.append(f"{stamp},{ticker},BUY - MARKET,{qty},{cur} {price},\"{cur} {qty * price:,.2f}\",{cur},{fx}")
        elif roll < 0.70:
            qty = round(held[ticker] * rng.choice([0.25, 0.5, 1.0]), 8)
            held[ticker] -= qty
            lines.append(f"{stamp},{ticker},SELL - MARKET,{qty},{cur} {price},{cur} {qty * price:.2f},{cur},{fx}")
        elif roll < 0.78:
            lines.append(f"{stamp},{ticker},STOCK SPLIT,{round(held[ticker], 8)},,{cur} 0,{cur},{fx}")
            held[ticker] *= 2
        elif roll < 0.86:
            lines.append(f"{stamp},{ticker},DIVIDEND,,,{cur} {rng.uniform(0.1, 9):.2f},{cur},{fx}")
        elif roll < 0.92:
            lines.append(f"{stamp},,CUSTODY FEE,,,-{cur} {rng.uniform(0.1, 2):.2f},{cur},{fx}")
        else:
            lines.append(f"{stamp},,CASH TOP-UP,,,{cur} {rng.randint(10, 900)},{cur},{fx}")
    return "\n".join(lines)


SPANISH = (
    "Fecha;Símbolo;Tipo;Cantidad;Precio por acción;Importe total;Divisa;Tipo de cambio\n"
    "02/03/2026 10:15:00;AAA;Compra - mercado;1,5;€ 1.234,50;€ 1.851,75;EUR;1,0000\n"
    "05.03.2026;AAA;Venta;0,5;€ 1.300,00;€ 650,00;EUR;1,0000\n"
    "06/03/2026;BBB;Suscripción;;;€ 100,00;EUR;\n"
    "07/03/2026;BBB;Adjudicación;3;$ 10,00;$ 30,00;;1,1\n"
)


def test_same_rows_and_positions_as_parser_mjs() -> None:
    texts = [statement(s) for s in range(12)] + [SPANISH, "\ufeff" + statement(99).replace(",", ";", 0)]
    for text, theirs in zip(texts, v1("parse", texts), strict=True):
        rows = revolut_csv.import_statement(text)
        assert [r.to_dict() for r in rows] == theirs["rows"]
        mine = {h.symbol: h for h in holdings_from_ledger(rows)}
        assert set(mine) == {h["symbol"] for h in theirs["holdings"]}
        for h in theirs["holdings"]:
            got = mine[h["symbol"]]
            assert got.quote == h["quote"] and got.cur == h["cur"]
            assert got.qty == pytest.approx(h["qty"], rel=1e-12)
            assert got.avg == pytest.approx(h["avg"], rel=1e-12)
            assert got.cost_eur_hist == (None if h["costEurHist"] is None else pytest.approx(h["costEurHist"], rel=1e-12))


@pytest.mark.parametrize("text", ["Date,Income from sells\n1,2", HEADER, "a,b,c\n1,2,3"])
def test_same_files_are_rejected(text: str) -> None:
    assert "error" in v1("parse", [text])[0]
    with pytest.raises(revolut_csv.StatementError):
        revolut_csv.import_statement(text)


def transactions() -> list[dict[str, object]]:
    def tx(day: int, kind: str, src: tuple[str, float] | None, dst: tuple[str, float] | None) -> dict[str, object]:
        return {
            "created_date": 1_750_000_000_000 + day * 86_400_000, "type": kind, "status": "completed",
            "source": None if src is None else {"currency": src[0], "amount": str(src[1])},
            "destination": None if dst is None else {"currency": dst[0], "amount": str(dst[1])},
        }

    return [
        tx(1, "buy", ("EUR", 100), ("BTC", 0.002)),
        tx(2, "stake", ("BTC", 0.001), ("BTC", 0.001)),
        tx(3, "buy", ("EUR", 300), ("BTC", 0.004)),
        tx(4, "sell", ("BTC", 0.003), ("EUR", 210)),
        tx(5, "send", ("BTC", 0.001), None),
        {**tx(6, "buy", ("EUR", 999), ("BTC", 1)), "status": "failed"},
    ]


def test_same_cost_basis_as_revx_mjs() -> None:
    theirs = v1("costbasis", {"asset": "BTC", "txs": transactions()})
    mine = revolutx.cost_basis("BTC", transactions(), eur_rate=lambda cur, day: 1.0 if cur == "EUR" else None)
    assert mine.qty == pytest.approx(theirs["qty"])
    assert mine.cost == pytest.approx(theirs["cost"])
    assert (mine.buys, mine.estimated) == (theirs["buys"], theirs["estimated"])
    assert [d for d, _ in mine.lots] == [x["d"] for x in theirs["lots"]]
    assert [q for _, q in mine.lots] == pytest.approx([x["q"] for x in theirs["lots"]])


KEY = "ABCD-EFGH-1234-5678"  # sintética, solo para pruebas
SAMPLE = {"texto": "acción €", "numeros": [1, 2.5, -3], "nulo": None}


def test_python_reads_what_state_mjs_encrypts_and_back() -> None:
    envelope = v1("encrypt", SAMPLE, key=KEY)["ok"]
    assert crypto.decrypt(envelope, KEY) == SAMPLE
    assert crypto.decrypt(envelope, "abcd efgh 1234 5678") == SAMPLE  # misma normalización
    assert v1("decrypt", crypto.encrypt(SAMPLE, KEY), key=KEY) == {"ok": SAMPLE}


def test_wrong_key_or_tampering_is_an_error_on_both_sides() -> None:
    envelope = crypto.encrypt(SAMPLE, KEY)
    with pytest.raises(crypto.DecryptError):
        crypto.decrypt(envelope, "OTRA-CLAVE-0000")
    raw = bytearray(base64.b64decode(envelope["ct"]))
    raw[3] ^= 1
    broken = {**envelope, "ct": base64.b64encode(bytes(raw)).decode()}
    with pytest.raises(crypto.DecryptError):
        crypto.decrypt(broken, KEY)
    assert "error" in v1("decrypt", broken, key=KEY)
