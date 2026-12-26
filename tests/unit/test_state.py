import ast
import json
from pathlib import Path
from typing import Any

import pytest

from centinela.paths import ROOT
from centinela.portfolio import holdings, revolutx
from centinela.portfolio.revolut_csv import LedgerRow
from centinela.state import build, crypto, migrate_v1, publish, schema

KEY = "CLAVE-SINTETICA-0001"


def row(k: str, t: str = "AAA", q: float | None = 1, p: float | None = 100, tot: float | None = 100,
        cur: str = "EUR", d: str = "2026-03-02T12:00:00.000Z") -> dict[str, Any]:
    return {"d": d, "t": t, "k": k, "q": q, "p": p, "tot": tot, "cur": cur, "fx": None}


def v1_state() -> dict[str, Any]:
    return {
        "at": "2026-12-01T00:00:00.000Z",
        "ledger": {"rows": [row("buy"), row("buy", "BBB", 2, 50)], "fileName": "x.csv", "importedAt": "2026-11-01"},
        "robot": {"ledger": {"rows": [row("cash", "", None, None, 500), row("buy", "WRLD", 3, 90, 270)]}},
        "crypto": {"configured": True, "assets": [{"asset": "BTC", "qty": 0.01, "avgEur": 40000, "costEur": 400}]},
        "watch": [{"symbol": "NVDA"}], "positions": {"manual": [{"symbol": "ETH-EUR", "qty": 1, "avg": 2000, "cur": "EUR"}],
                                                    "cryptoCost": {}},
        "settings": {"map": {"BBB": "BBB.DE"}}, "signals": [{"at": "x"}], "push": {"subs": []},
        "logos": {"AAA": "data:..."},
    }


def test_migration_keeps_every_movement_and_is_repeatable() -> None:
    old = v1_state()
    new = migrate_v1.migrate(old)
    assert migrate_v1.movement_count(old) == 4 == new.movement_count()
    assert migrate_v1.migrate(old).model_dump() == new.model_dump()
    assert migrate_v1.migrate(new.model_dump()).model_dump() == new.model_dump()
    assert new.ticker_map == {"BBB": "BBB.DE"}
    assert new.v1_extra["signals"] == old["signals"] and "logos" not in new.v1_extra
    assert old == v1_state()  # no se modifica la entrada


@pytest.mark.parametrize("bad", [{"ledger": {"rows": "x"}}, {"v": 3}, {}, [], None])
def test_migration_refuses_what_it_does_not_understand(bad: Any) -> None:
    with pytest.raises(migrate_v1.MigrationError):
        migrate_v1.migrate(bad)


def publish_first(path: Path) -> schema.State:
    state = migrate_v1.migrate(v1_state())
    publish.publish(state, path, KEY, allow_empty=True)
    return state


@pytest.mark.parametrize("damage", ["key", "tamper", "garbage"])
def test_unreadable_state_is_never_overwritten(tmp_path: Path, damage: str) -> None:
    path = tmp_path / "data.enc.json"
    state = publish_first(path)
    if damage == "tamper":
        envelope = json.loads(path.read_text())
        envelope["ct"] = envelope["ct"][:-8] + "AAAAAAA="
        path.write_text(json.dumps(envelope))
    elif damage == "garbage":
        path.write_text("<html>502</html>")
    before = path.read_bytes()
    with pytest.raises(publish.PublishError):
        publish.publish(state, path, "OTRA-CLAVE" if damage == "key" else KEY, allow_empty=True)
    assert path.read_bytes() == before


def test_missing_state_needs_explicit_permission(tmp_path: Path) -> None:
    state = migrate_v1.migrate(v1_state())
    with pytest.raises(publish.PublishError):
        publish.publish(state, tmp_path / "data.enc.json", KEY)
    assert not (tmp_path / "data.enc.json").exists()


def test_losing_movements_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "data.enc.json"
    state = publish_first(path)
    smaller = state.model_copy(update={"ledger": None})
    with pytest.raises(publish.PublishError, match="movimientos"):
        publish.publish(smaller, path, KEY)
    assert publish.read(path, KEY).movement_count() == 4


def test_published_file_has_nothing_in_the_clear(tmp_path: Path) -> None:
    path = tmp_path / "data.enc.json"
    publish_first(path)
    text = path.read_text()
    assert "NVDA" not in text and "BBB" not in text
    assert set(json.loads(text)) == {"v", "kdf", "iter", "salt", "iv", "ct"}
    with pytest.raises(crypto.DecryptError):
        crypto.decrypt({**json.loads(text), "iter": 10}, KEY)


def test_robot_summary_by_hand() -> None:
    rows = [
        LedgerRow(**row("cash", "", None, None, 1000)), LedgerRow(**row("buy", "WRLD", 5, 100, 500)),
        LedgerRow(**row("buy", "GOVB", 4, 50, 200)), LedgerRow(**row("fee", "", None, None, -2)),
    ]
    summary = holdings.robot_summary(rows, {"WRLD": 120.0, "GOVB": 50.0}, {"WRLD": "Core MSCI World", "GOVB": "Euro Government Bond"})
    assert (summary["invested"], summary["cash"], summary["fees"]) == (1000, 298, 2)
    assert summary["value"] == pytest.approx(600 + 200 + 298)
    assert summary["pnl"] == pytest.approx(98)
    assert {g["name"] for g in summary["by_class"]} == {"Acciones", "Bonos"}


def test_portfolio_valuation_concentration_and_drawdown() -> None:
    state = migrate_v1.migrate(v1_state())
    quotes = {"AAA": build.Quote(200, "EUR", "equity"), "BBB.DE": build.Quote(50, "EUR", "equity"),
              "BTC-EUR": build.Quote(50000, "EUR", "crypto"), "ETH-EUR": build.Quote(2000, "EUR", "crypto"),
              "WRLD": build.Quote(100, "EUR", "equity")}
    valued = build.value(state, quotes, {}, limits=None, today="2026-12-26")
    total = 200 + 100 + 500 + 2000 + 300 + 230  # posiciones + robot (fondo + efectivo)
    assert valued["total_eur"] == pytest.approx(total)
    assert sum(p["weight"] for p in valued["positions"]) + valued["robot"]["value"] / total == pytest.approx(1)
    # 500 de 3330 ya es un 15,02 %, por encima del máximo del 15 %
    assert valued["over_limit"] == ["BTC-EUR", "ETH-EUR"]
    assert valued["crypto_eur"] == pytest.approx(2500)
    assert valued["unpriced"] == []
    lower = build.value(state, {**quotes, "ETH-EUR": build.Quote(100, "EUR", "crypto")}, {}, limits=None,
                        today="2026-12-27", history=valued["equity_history"])
    assert lower["drawdown"] == pytest.approx(1900 / total)
    assert lower["braked"] is True
    missing = build.value(state, {}, {}, limits=None, today="2026-12-26")
    assert "AAA" in missing["unpriced"]
    assert missing["equity_history"] == {}  # sin precios no se anota un patrimonio falso


def recorder(called: list[list[str]], answer: str) -> revolutx.Runner:
    def run(command: list[str]) -> str:
        called.append(command)
        return answer

    return run


# ── Revolut X: solo lectura ─────────────────────────────────────────────────
@pytest.mark.parametrize("args", [
    ["order", "place"], ["order", "market", "BTC-EUR"], ["trade", "create"], ["account", "transfer"],
    ["market", "tickers;rm"], [], ["account"],
])
def test_only_read_commands_reach_the_cli(args: list[str]) -> None:
    called: list[list[str]] = []
    with pytest.raises(revolutx.ForbiddenCommandError):
        revolutx.run_revx(args, runner=recorder(called, ""))
    assert called == []


def test_read_commands_are_allowed() -> None:
    called: list[list[str]] = []
    for args in (["account", "balances", "--json"], ["market", "tickers", "--json"],
                 ["transaction", "list", "--currencies", "BTC", "--json"]):
        revolutx.run_revx(args, runner=recorder(called, "[]"))
    assert all(cmd[0] == "revx" for cmd in called) and len(called) == 3
    assert {("account", "balances"), ("market", "tickers"), ("transaction", "list")} == revolutx.ALLOWED


def test_no_other_module_starts_the_revolut_cli() -> None:
    offenders = []
    for path in (ROOT / "centinela").rglob("*.py"):
        literals = [n.value for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.Constant)]
        if "revx" in literals and path.name != "revolutx.py":
            offenders.append(path.name)
    assert offenders == []


def test_sync_keeps_old_balances_when_the_cli_fails() -> None:
    def failing(cmd: list[str]) -> str:
        raise OSError("sin conexión")

    previous = {"configured": True, "at": "2026-12-01", "assets": [{"asset": "BTC", "qty": 1}]}
    kept = revolutx.sync(previous, runner=failing, eur_rate=lambda c, d: 1.0, now_iso="2026-12-26T00:00:00Z")
    assert kept["stale"] and kept["assets"] == previous["assets"] and "sin conexión" in kept["last_error"]
    nothing = revolutx.sync(None, runner=failing, eur_rate=lambda c, d: 1.0, now_iso="2026-12-26T00:00:00Z")
    assert nothing["configured"] is False


def test_sync_reads_balances_and_cost() -> None:
    answers = {
        "balances": [{"currency": "BTC", "total": "0.01", "staked": "0.002"}, {"currency": "EUR", "total": "5"}],
        "list": [{"created_date": 1_750_000_000_000, "type": "buy", "status": "completed",
                  "source": {"currency": "EUR", "amount": "480"}, "destination": {"currency": "BTC", "amount": "0.012"}}],
        "tickers": [{"symbol": "BTC/EUR", "bid": "49000", "ask": "51000"}],
    }
    out = revolutx.sync(None, runner=lambda cmd: json.dumps(answers[cmd[2]]), eur_rate=lambda c, d: 1.0,
                        now_iso="2026-12-26T00:00:00Z")
    btc = next(a for a in out["assets"] if a["asset"] == "BTC")
    assert btc["qty"] == pytest.approx(0.012) and btc["avgEur"] == 40000 and btc["live"]["priceEur"] == 50000
