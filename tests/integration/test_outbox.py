"""Lo único que sale del repositorio privado hacia el público: estado cifrado y ficheros públicos."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from centinela.cli import app
from centinela.deploy import branch, outbox
from centinela.paths import LAB
from centinela.state import crypto

KEY = "CLAVE-SINTETICA-0001"
MARKET = {"generated_at": "x", "data_date": "2026-12-24", "regime": {}, "scanned": 1, "alerts": [], "agenda": [],
          "news": {}, "data_warnings": {}, "candidates": [{"symbol": "AAPL", "kind": "equity", "currency": "USD",
                                                           "close": 10.0, "status": "ready"}]}
TRACKING = {"since": "2026-12-24", "strategies": [], "open": [], "closed": [], "pending": [], "checks": {}, "charts": {}}
SIGNALS = {"version": 1, "since": "2026-12-24", "cursors": {}, "pending": [], "open": [], "closed": []}


def folder(tmp_path: Path, **changes: Any) -> Path:
    files: dict[str, Any] = {
        "data.enc.json": crypto.encrypt({"portfolio": "secreto"}, KEY), "market.json": MARKET,
        "tracking.json": TRACKING, "signals.json": SIGNALS,
        "ai-request.json": {"at": "x", "symbols": [{"symbol": "AAPL"}], "cryptoRegime": {}},
    }
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    for name, value in (files | changes).items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_text(value if isinstance(value, str) else json.dumps(value))
    return out


def test_a_correct_folder_passes(tmp_path: Path) -> None:
    outbox.check(folder(tmp_path))


ENVELOPE = crypto.encrypt({}, KEY)


@pytest.mark.parametrize("changes", [
    {"state.json": "{}"},
    {"extracto.csv": "Date,Ticker"},
    {"sub/market.json": MARKET},
    {"data.enc.json": {"v": 2, "ledger": {}}},
    {"data.enc.json": "no es json"},
    {"data.enc.json": ENVELOPE | {"extra": "AAPL 3"}},
    {"data.enc.json": ENVELOPE | {"ct": "cartera en claro"}},
    {"data.enc.json": ENVELOPE | {"kdf": "ninguno"}},
    {"market.json": MARKET | {"portfolio": {}}},
    {"market.json": MARKET | {"news": {"qty": 3}}},
    {"market.json": MARKET | {"candidates": [{"symbol": "MIVALOR.DE"}]}},
    {"ai-request.json": {"at": "x", "symbols": [{"symbol": "MIVALOR.DE"}], "cryptoRegime": {}}},
    {"signals.json": SIGNALS | {"open": [{"symbol": "AAPL", "followed": True}]}},
    {"tracking.json": "[]"},
])
def test_anything_unencrypted_or_not_allowed_aborts(tmp_path: Path, changes: dict[str, Any]) -> None:
    with pytest.raises(outbox.OutboxError) as error:
        outbox.check(folder(tmp_path, **changes))
    assert "MIVALOR" not in str(error.value) and "secreto" not in str(error.value)


def test_missing_state_aborts(tmp_path: Path) -> None:
    out = folder(tmp_path)
    (out / "data.enc.json").unlink()
    with pytest.raises(outbox.OutboxError):
        outbox.check(out)


def test_the_real_public_results_of_the_repository_pass(tmp_path: Path) -> None:
    (tmp_path / "s.json").write_text(json.dumps(ENVELOPE))
    out = tmp_path / "real"
    outbox.collect(out, state=tmp_path / "s.json", lab=LAB, now="x")
    outbox.check(out)
    assert (out / "market.json").exists() and (out / "tracking.json").exists()


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    origin = tmp_path / "public.git"
    git(tmp_path, "init", "-q", "--bare", str(origin))
    return origin


def publish(tmp_path: Path, remote: Path, state: dict[str, Any]) -> Any:
    results = tmp_path / "lab" / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "market.json").write_text(json.dumps(MARKET))
    (results / "tracking.json").write_text(json.dumps(TRACKING))
    (results / "private.json").write_text('{"portfolio": 1}')  # lo que no está en la lista no viaja
    (tmp_path / "lab" / "signals.json").write_text(json.dumps(SIGNALS))
    (tmp_path / "data.enc.json").write_text(json.dumps(state))
    return CliRunner().invoke(app, ["deploy", "publish", "--state", str(tmp_path / "data.enc.json"),
                                    "--lab", str(tmp_path / "lab"), "--url", str(remote)])


def test_publish_writes_only_the_allowed_files_in_its_own_branch(tmp_path: Path, remote: Path) -> None:
    for _ in range(2):
        done = publish(tmp_path, remote, crypto.encrypt({"x": 1}, KEY))
        assert done.exit_code == 0, done.output
    names = git(remote, "ls-tree", "--name-only", outbox.BRANCH).split()
    assert sorted(names) == ["ai-request.json", "data.enc.json", "market.json", "signals.json", "tracking.json"]
    assert git(remote, "for-each-ref", "--format=%(refname:short)") == outbox.BRANCH
    assert git(remote, "rev-list", "--count", outbox.BRANCH) == "1"


def test_publish_aborts_without_pushing_if_the_state_is_clear(tmp_path: Path, remote: Path) -> None:
    done = publish(tmp_path, remote, {"v": 2, "portfolio": {"total_eur": 1}})
    assert done.exit_code != 0
    assert git(remote, "for-each-ref") == ""


def test_the_published_branch_is_a_data_branch() -> None:
    assert outbox.BRANCH.startswith(branch.WRITABLE_PREFIXES)


# ── La web (GitHub Pages) ───────────────────────────────────────────────────
def built_app(tmp_path: Path, **extra: str) -> Path:
    dist = tmp_path / "dist"
    files = {"index.html": '<script src="/centinela-app/assets/a.js">', "assets/a.js": "1", "sw.js": "1",
             "manifest.webmanifest": "{}", "data/market.json": '{"viejo": 1}'}
    for name, text in (files | extra).items():
        (dist / name).parent.mkdir(parents=True, exist_ok=True)
        (dist / name).write_text(text)
    return dist


def publish_web(tmp_path: Path, remote: Path, state: dict[str, Any], **extra: str) -> Any:
    publish(tmp_path, tmp_path / "no-existe.git", crypto.encrypt({}, KEY))  # prepara lab/
    (tmp_path / "lab" / "results" / "latest.json").write_text('{"funnel": []}')
    (tmp_path / "data.enc.json").write_text(json.dumps(state))
    return CliRunner().invoke(app, [
        "deploy", "publish", "--state", str(tmp_path / "data.enc.json"), "--lab", str(tmp_path / "lab"),
        "--app", str(built_app(tmp_path, **extra)), "--url", str(remote)])


def test_web_has_the_app_the_encrypted_state_and_fresh_public_data(tmp_path: Path, remote: Path) -> None:
    done = publish_web(tmp_path, remote, crypto.encrypt({"x": 1}, KEY))
    assert done.exit_code == 0, done.output
    names = git(remote, "ls-tree", "-r", "--name-only", outbox.WEB_BRANCH).split()
    assert sorted(names) == [".nojekyll", "assets/a.js", "data.enc.json", "data/lab.json", "data/market.json",
                             "data/tracking.json", "index.html", "manifest.webmanifest", "sw.js"]
    assert json.loads(git(remote, "show", f"{outbox.WEB_BRANCH}:data/market.json")) == MARKET
    assert outbox.WEB_BRANCH.startswith(branch.WRITABLE_PREFIXES)


@pytest.mark.parametrize(("state", "extra"), [
    ({"v": 2, "portfolio": {}}, {}),
    (crypto.encrypt({}, KEY), {"cartera.json": "{}"}),
    (crypto.encrypt({}, KEY), {"assets/extracto.csv": "x"}),
])
def test_web_problem_publishes_nothing_at_all(
    tmp_path: Path, remote: Path, state: dict[str, Any], extra: dict[str, str]
) -> None:
    assert publish_web(tmp_path, remote, state, **extra).exit_code != 0
    assert git(remote, "for-each-ref") == ""
