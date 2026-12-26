import json
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from centinela.cli import app
from centinela.data import cache
from centinela.portfolio import revolutx
from centinela.state import crypto, quotes
from tests.helpers import make_bars
from tests.helpers_v1 import v1

KEY = "CLAVE-SINTETICA-0001"
CSV = ("Date,Ticker,Type,Quantity,Price per share,Total Amount,Currency,FX Rate\n"
       "2026-03-02T14:30:00.000Z,AAA,BUY - MARKET,4,USD 100,USD 400,USD,1.1\n")


def test_import_build_and_keep_private(tmp_path: Path) -> None:
    runner = CliRunner()
    (tmp_path / "x.csv").write_text(CSV)
    state, out, data = tmp_path / "state.enc.json", tmp_path / "pub" / "data.enc.json", tmp_path / "cache"
    cache.write(make_bars([120, 125], symbol="AAA"), data)
    cache.write(make_bars([1.25, 1.25], symbol="EURUSD=X", currency="USD"), data)
    env = {"CENTINELA_KEY": KEY}
    done = runner.invoke(app, ["portfolio", "--statement", str(tmp_path / "x.csv"), "--state", str(state)], env=env)
    assert done.exit_code == 0, done.output
    assert "estado guardado" in done.output and "400" not in done.output
    args = ["build-state", "--input", str(state), "--output", str(out), "--data", str(data),
            "--signals", str(tmp_path / "none.json")]
    for _ in range(2):
        built = runner.invoke(app, args, env=env)
        assert built.exit_code == 0, built.output
    opened = crypto.decrypt(json.loads(out.read_text()), KEY)
    assert opened["portfolio"]["total_eur"] == 4 * 125 / 1.25
    assert "AAA" not in out.read_text() and "AAA" not in state.read_text()
    before = out.read_bytes()
    wrong = runner.invoke(app, args, env={"CENTINELA_KEY": "OTRA-0000"})
    assert wrong.exit_code == 2 and out.read_bytes() == before


def test_v1_envelope_is_migrated_by_build_state(tmp_path: Path) -> None:
    old = {"at": "2026-12-01", "ledger": {"rows": [
        {"d": "2026-03-02T12:00:00.000Z", "t": "AAA", "k": "buy", "q": 1, "p": 10, "tot": 10, "cur": "EUR", "fx": None}]},
        "watch": []}
    source = tmp_path / "v1.enc.json"
    source.write_text(json.dumps(v1("encrypt", old, key=KEY)["ok"]))
    out = tmp_path / "v2.enc.json"
    done = CliRunner().invoke(app, ["build-state", "--input", str(source), "--output", str(out), "--data",
                                    str(tmp_path / "vacia"), "--signals", str(tmp_path / "none.json")],
                              env={"CENTINELA_KEY": KEY})
    assert done.exit_code == 0, done.output
    new = crypto.decrypt(json.loads(out.read_text()), KEY)
    assert new["v"] == 2 and len(new["ledger"]["rows"]) == 1
    assert new["portfolio"]["unpriced"] == ["AAA"]


def test_portfolio_can_sync_revolut_x_read_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    answers = {
        "balances": [{"currency": "BTC", "total": "0.01"}],
        "list": [{"created_date": 1_750_000_000_000, "type": "buy", "status": "completed",
                  "source": {"currency": "USD", "amount": "500"}, "destination": {"currency": "BTC", "amount": "0.01"}}],
        "tickers": [{"symbol": "BTC/EUR", "mid": "60000"}],
    }
    called: list[list[str]] = []

    def fake(command: list[str]) -> str:
        called.append(command)
        return json.dumps(answers[command[2]])

    monkeypatch.setattr(revolutx, "_subprocess_runner", fake)
    data = tmp_path / "cache"
    cache.write(make_bars([1.25, 1.25], symbol="EURUSD=X", start="2025-06-02"), data)
    state = tmp_path / "state.enc.json"
    done = CliRunner().invoke(app, ["portfolio", "--revx", "--state", str(state), "--data", str(data)],
                              env={"CENTINELA_KEY": KEY})
    assert done.exit_code == 0, done.output
    saved = crypto.decrypt(json.loads(state.read_text()), KEY)
    assert saved["crypto"]["assets"][0]["avgEur"] == 500 / 1.25 / 0.01
    assert [c[1:3] for c in called] == [["account", "balances"], ["transaction", "list"], ["market", "tickers"]]
    assert "0.01" not in done.output and "60000" not in done.output


def test_eur_rate_uses_the_last_close_on_or_before_the_day(tmp_path: Path) -> None:
    cache.write(make_bars([1.0, 1.25, 1.5], symbol="EURUSD=X", dates=["2026-03-02", "2026-03-03", "2026-03-06"]), tmp_path)
    rate = quotes.eur_rates(tmp_path, client=None)
    day = (date(2026, 3, 5) - date(1970, 1, 1)).days
    assert rate("EUR", day) == 1.0
    assert rate("USD", day) == rate("USDC", day) == 1 / 1.25
    assert rate("GBP", day) is None
