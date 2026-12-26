"""Ninguna orden con datos privados enseña símbolos, cantidades ni importes, tampoco al fallar."""

import inspect
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from centinela import cli
from centinela.data import cache
from centinela.deploy import cli as deploy_cli
from centinela.notify import webpush
from centinela.portfolio import drive, revolutx
from centinela.state import build as state_build
from centinela.state import crypto, publish
from centinela.state.schema import State
from tests.helpers import make_bars
from tests.helpers_v1 import v1
from tests.unit.test_webpush import Device, vapid

KEY = "CLAVE-SINTETICA-0001"
SYMBOL, QTY, PRICE = "ZQXW", "4321.8765", "987.654"
FORBIDDEN = ("ZQXW", "4321", "987", "€", "US$", "push.example.com", KEY)
# Cuántos movimientos o posiciones tienes también es un dato tuyo
COUNTS = re.compile(r"\d+ (movimientos|posiciones|valores|activos|dispositivos)|\d+ frente a \d+")

CSV = ("Date,Ticker,Type,Quantity,Price per share,Total Amount,Currency,FX Rate\n"
       f"2026-03-02T14:30:00.000Z,{SYMBOL},BUY - MARKET,{QTY},USD {PRICE},USD 4267.00,USD,1.1\n")


class World:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.tmp, self.patch = tmp_path, monkeypatch
        self.statement = tmp_path / "x.csv"
        self.statement.write_text(CSV)
        self.state = tmp_path / "state.enc.json"
        rows = [{"d": "2026-03-02T12:00:00.000Z", "t": SYMBOL, "k": "buy", "q": float(QTY), "p": float(PRICE),
                 "tot": 4267.0, "cur": "EUR", "fx": None}]
        self.v1 = tmp_path / "v1.enc.json"
        self.v1.write_text(json.dumps(v1("encrypt", {"at": "x", "ledger": {"rows": rows}, "watch": []}, key=KEY)["ok"]))
        publish.publish(publish.read(self.v1, KEY), self.state, KEY, allow_empty=True)
        cache.write(make_bars([float(PRICE), float(PRICE) * 0.9], symbol=SYMBOL, currency="EUR"), tmp_path / "cache")
        monkeypatch.setenv("CENTINELA_KEY", KEY)
        monkeypatch.setenv("VAPID_JWK", json.dumps(vapid()))
        monkeypatch.setenv("PUSH_CODE", json.dumps(crypto.encrypt(
            {"op": "push-sub", "sub": Device().sub, "dev": SYMBOL, "at": "x"}, KEY)))
        monkeypatch.setenv("DRIVE_BRIDGE_URL", "https://puente.example.com/exec")
        monkeypatch.setenv("DRIVE_BRIDGE_KEY", "secreta-4321")
        monkeypatch.setattr(webpush, "send", lambda *a, **k: webpush.Result(False, error=f"{SYMBOL} {QTY}"))
        monkeypatch.setattr(revolutx, "_subprocess_runner", self.revx)

        def bridge(*args: Any, **kwargs: Any) -> Any:
            return [{"id": "a", "modified": "2026-12-01T00:00:00Z", "text": CSV}], None

        monkeypatch.setattr(drive, "fetch", bridge)

    def revx(self, command: list[str]) -> str:
        if command[2] == "balances":
            return json.dumps([{"currency": SYMBOL, "total": QTY}])
        raise OSError(f"fallo con {SYMBOL} {QTY}")


def args(world: World, name: str) -> list[str]:
    t = world.tmp
    state, data = str(world.state), str(t / "cache")
    return {
        "portfolio": ["portfolio", "--statement", str(world.statement), "--revx", "--state", state, "--data", data],
        "build-state": ["build-state", "--input", state, "--output", str(t / "out.json"), "--data", data,
                        "--signals", str(t / "none.json")],
        "drive": ["drive", "--state", state],
        "push-add": ["push-add", "--state", state],
        "notify": ["notify", "--state", state, "--data", data, "--signals", str(t / "none.json"), "--include-v1"],
        "rehearse": ["deploy", "rehearse", "--input", str(world.v1)],
        "compose": ["deploy", "compose", "--v1", str(world.v1), "--previous", state, "--output", str(t / "c.json")],
    }[name]


PRIVATE = ["portfolio", "build-state", "drive", "push-add", "notify", "rehearse", "compose"]


def boom(*args: Any, **kwargs: Any) -> Any:
    raise KeyError(f"{SYMBOL} {QTY} {PRICE} €")


def wrong_key(w: World) -> None:
    w.patch.setenv("CENTINELA_KEY", "OTRA-CLAVE-0000")


def corrupt(w: World) -> None:
    w.state.write_text(f"{SYMBOL} {QTY}")
    w.v1.write_text(f"{SYMBOL} {QTY}")


def crash(w: World) -> None:
    w.patch.setattr("centinela.state.migrate_v1.migrate", boom)


def fewer_movements(w: World) -> None:
    richer = publish.read(w.state, KEY)
    assert richer.ledger is not None
    richer.ledger.rows.extend(richer.ledger.rows * 3)
    publish.publish(richer, w.state, KEY)
    w.patch.setattr("centinela.portfolio.revolut_csv.import_statement", lambda text: [])


def bad_input(w: World) -> None:
    w.statement.write_text(f"{SYMBOL},{QTY}\n{PRICE},€\n")
    w.patch.setenv("PUSH_CODE", f"{SYMBOL} {QTY}")


FAILURES: dict[str, Callable[[World], None]] = {
    "ok": lambda w: None, "clave": wrong_key, "roto": corrupt, "imprevisto": crash,
    "menos": fewer_movements, "entrada": bad_input,
}


@pytest.mark.parametrize("failure", list(FAILURES))
@pytest.mark.parametrize("name", PRIVATE)
def test_output_never_shows_private_data(
    name: str, failure: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path, monkeypatch)
    FAILURES[failure](world)
    done = CliRunner().invoke(cli.app, args(world, name))
    found = [mark for mark in FORBIDDEN if mark in done.output]
    found += [m.group(0) for m in COUNTS.finditer(done.output)]
    assert found == [], done.output
    if failure == "ok":
        assert done.exit_code == 0, done.output


def test_every_command_that_takes_the_key_is_covered() -> None:
    def with_key(app: Any) -> set[str]:
        return {(c.name or c.callback.__name__).replace("_", "-") for c in app.registered_commands
                if "key" in inspect.signature(c.callback).parameters}

    assert with_key(cli.app) | with_key(deploy_cli.app) == set(PRIVATE)


def test_the_network_is_never_touched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("petición de red")

    monkeypatch.setattr(httpx.Client, "send", forbidden)
    world = World(tmp_path, monkeypatch)
    for name in PRIVATE:
        assert CliRunner().invoke(cli.app, args(world, name)).exit_code == 0, name
    assert State().v == 2 and state_build is not None
