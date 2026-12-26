"""Qué se avisa, a quién y cuándo. Todo inventado; ningún aviso sale a la red."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from centinela.cli import app
from centinela.deploy import compose
from centinela.notify import deliver, messages, subscriptions, webpush
from centinela.state import crypto, migrate_v1, publish
from centinela.state.schema import State
from tests.helpers_v1 import v1
from tests.unit.test_webpush import Device, vapid

KEY = "CLAVE-SINTETICA-0001"
MORNING = datetime(2026, 12, 28, 8, 0, tzinfo=UTC)
EVENING = datetime(2026, 12, 28, 18, 0, tzinfo=UTC)


def market_view(**changes: Any) -> messages.Holding:
    base: dict[str, Any] = {"symbol": "AAA", "weight": 0.5, "price": 90.0, "previous": 100.0, "sma200": None,
                            "stop": None, "verdict": None}
    return messages.Holding(**(base | changes))


def build(holdings: list[messages.Holding], now: datetime = EVENING, **kwargs: Any) -> list[messages.Message]:
    return messages.build(holdings, now=now, **kwargs)


def titles(found: list[messages.Message]) -> str:
    return " | ".join(m.title for m in found)


def test_big_moves_of_what_you_hold() -> None:
    (fall,) = build([market_view()])
    assert "AAA" in fall.title and "10,0 %" in fall.title and fall.urgency == "high"
    (rise,) = build([market_view(price=106.0)])
    assert "sube" in rise.title and rise.urgency == "normal"
    assert build([market_view(price=96.0)]) == []


def test_average_stop_verdict_brake_and_signals() -> None:
    assert "media de 200" in titles(build([market_view(price=99.0, sma200=99.5)]))
    assert "recupera" in titles(build([market_view(price=101.0, sma200=100.5)])).lower()
    assert "stop" in titles(build([market_view(price=99.0, stop=99.5)]))
    assert "vender" in titles(build([market_view(price=100.0, verdict={"verdict": "vender", "reason": "x"})]))
    assert "Freno" in titles(build([], braked=True))
    found = build([], signals=[{"id": "s1", "symbol": "BBB", "name": "Ruptura"}])
    assert "BBB" in found[0].title and found[0].key == "signal:s1"


def test_morning_summary_once_in_dublin_hours_with_percentages_only() -> None:
    holdings = [market_view(price=101.0, weight=0.8), market_view(symbol="BBB", price=98.0, weight=0.2)]
    (summary,) = build(holdings, now=MORNING)
    assert summary.key == "summary:2026-12-28"
    assert summary.title == "Buenos días · cartera +0,4 %"  # 0,8·1 % - 0,2·2 %
    assert "AAA +1,0 %" in summary.body and "BBB -2,0 %" in summary.body
    for text in (summary.title, summary.body):
        assert "€" not in text and "US$" not in text
    assert build(holdings, now=EVENING) == []


def test_no_amounts_in_any_message() -> None:
    found = build([market_view(price=80.0, sma200=85.0, stop=82.0, verdict={"verdict": "reducir", "reason": "r"})],
                  now=MORNING, braked=True)
    text = " ".join(m.title + m.body for m in found)
    assert "€" not in text and "80" not in text.replace("-20,0 %", "")


def state(*subs: dict[str, Any], v1_subs: tuple[dict[str, Any], ...] = ()) -> State:
    return State(push={"subs": list(subs)}, v1_extra={"push": {"subs": list(v1_subs), "key": "K"}})


def run(current: State, items: list[messages.Message], *, include_v1: bool, status: dict[str, int] | None = None,
        now: datetime = EVENING) -> tuple[State, deliver.Outcome, list[str]]:
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(str(request.url))
        return httpx.Response((status or {}).get(str(request.url), 201))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        new, outcome = deliver.deliver(current, items, vapid(), client=client, include_v1=include_v1, now=now)
    return new, outcome, sent


def message(key: str) -> messages.Message:
    return messages.Message(key, "t", "b", "normal")


def test_parallel_week_only_writes_to_devices_added_in_v2() -> None:
    old, new = Device("https://push.example.com/v1"), Device("https://push.example.com/v2")
    current = state(new.sub, v1_subs=(old.sub,))
    _, _, sent = run(current, [message("a")], include_v1=False)
    assert sent == [new.sub["endpoint"]]
    _, _, sent = run(current, [message("a")], include_v1=True)
    assert sorted(sent) == [old.sub["endpoint"], new.sub["endpoint"]]


def test_each_alert_goes_out_once_and_at_most_three_per_run() -> None:
    device = Device()
    items = [message(k) for k in "abcde"]
    first, outcome, sent = run(state(device.sub), items, include_v1=False)
    assert len(sent) == 3 and outcome.delivered == 3
    second, _, sent = run(first, items, include_v1=False)
    assert len(sent) == 2
    _, outcome, sent = run(second, items, include_v1=False)
    assert sent == [] and outcome.delivered == 0


def test_nothing_is_marked_as_sent_if_nothing_arrived() -> None:
    device = Device()
    new, outcome, _ = run(state(device.sub), [message("a")], include_v1=False, status={str(device.sub["endpoint"]): 500})
    assert outcome.delivered == 0 and outcome.failed == 1 and "a" not in new.push["sent"]  # type: ignore[index]


def test_dead_devices_are_forgotten_in_both_lists() -> None:
    old, new = Device("https://push.example.com/v1"), Device("https://push.example.com/v2")
    current = state(new.sub, v1_subs=(old.sub,))
    after, _, _ = run(current, [message("a")], include_v1=True,
                      status={str(old.sub["endpoint"]): 410, str(new.sub["endpoint"]): 404})
    assert after.push is not None and after.push["subs"] == [] and after.v1_extra["push"]["subs"] == []
    assert current.v1_extra["push"]["subs"]  # la entrada no se modifica


def test_new_device_gets_one_welcome() -> None:
    device = Device()
    current = state({**device.sub, "welcome": True})
    after, outcome, sent = run(current, [], include_v1=False)
    assert len(sent) == 1 and outcome.delivered == 1
    assert "welcome" not in after.push["subs"][0]  # type: ignore[index]
    assert run(after, [], include_v1=False)[2] == []


def code(device: Device, op: str = "push-sub", key: str = KEY) -> str:
    return json.dumps(crypto.encrypt({"op": op, "sub": device.sub, "dev": "iPhone (app)",
                                      "at": "2026-12-26T00:00:00Z"}, key))


def test_registering_a_device_with_the_code_from_the_app() -> None:
    device = Device()
    added = subscriptions.apply(State(), code(device), [KEY])
    assert added.push is not None and added.push["subs"][0]["endpoint"] == device.sub["endpoint"]
    assert added.push["subs"][0]["welcome"] is True
    again = subscriptions.apply(added, code(device), [KEY])
    assert len(again.push["subs"]) == 1  # type: ignore[index]
    removed = subscriptions.apply(again, code(device, "push-unsub"), [KEY])
    assert removed.push["subs"] == []  # type: ignore[index]
    many = State()
    for n in range(8):
        many = subscriptions.apply(many, code(Device(f"https://push.example.com/{n}")), [KEY])
    assert len(many.push["subs"]) == 6  # type: ignore[index]


@pytest.mark.parametrize("bad", [
    code(Device(), key="OTRA-CLAVE-9999"), "no es json", "{}", code(Device("http://inseguro.example.com/x")),
    json.dumps(crypto.encrypt({"op": "borrar-todo"}, KEY)),
])
def test_bad_codes_are_rejected(bad: str) -> None:
    with pytest.raises(subscriptions.CodeError):
        subscriptions.apply(State(), bad, [KEY])


def test_compose_keeps_v2_devices_and_takes_v1_ones_fresh() -> None:
    old = {"at": "x", "ledger": {"rows": []}, "push": {"subs": [{"endpoint": "v1"}], "key": "K"}}
    previous = migrate_v1.migrate(old).model_copy(update={"push": {"subs": [{"endpoint": "v2"}], "sent": {"a": "d"}}})
    merged = compose.compose(migrate_v1.migrate(old), previous)
    assert merged.push == previous.push and merged.v1_extra["push"]["subs"] == [{"endpoint": "v1"}]


def test_cli_adds_a_device_and_notifies_without_printing_details(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path, device = tmp_path / "state.enc.json", Device()
    publish.publish(State(), path, KEY, allow_empty=True)
    runner = CliRunner()
    env = {"CENTINELA_KEY": KEY, "PUSH_CODE": code(device)}
    added = runner.invoke(app, ["push-add", "--state", str(path)], env=env)
    assert added.exit_code == 0, added.output
    delivered: list[dict[str, Any]] = []
    def fake_send(sub: dict[str, Any], message: dict[str, Any], jwk: dict[str, str], **kwargs: Any) -> webpush.Result:
        delivered.append(message)
        return webpush.Result(True)

    monkeypatch.setattr(webpush, "send", fake_send)
    args = ["notify", "--state", str(path), "--data", str(tmp_path), "--signals", str(tmp_path / "none.json")]
    done = runner.invoke(app, args, env={"CENTINELA_KEY": KEY, "VAPID_JWK": json.dumps(vapid())})
    assert done.exit_code == 0, done.output
    assert [m["title"] for m in delivered] == ["Avisos de Centinela activados"]
    for text in (added.output, done.output):
        assert "push.example.com" not in text and KEY not in text
    without = runner.invoke(app, args, env={"CENTINELA_KEY": KEY})
    assert without.exit_code == 0 and "sin configurar" in without.output


def test_the_code_the_app_generates_is_accepted_by_the_engine() -> None:
    device = Device()
    operation = {"op": "push-sub", "sub": device.sub, "dev": "iPhone", "at": "2026-12-26T00:00:00Z"}
    envelope = v1("appencrypt", operation, key=KEY)
    added = subscriptions.apply(State(), json.dumps(envelope), [KEY])
    assert added.push is not None and added.push["subs"][0]["endpoint"] == device.sub["endpoint"]
