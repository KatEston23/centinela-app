"""Fase 9 preparada, sin activar: todo se prueba contra repositorios locales y datos inventados."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml
from typer.main import get_command
from typer.testing import CliRunner

from centinela.cli import app
from centinela.deploy import branch, compose, news, site
from centinela.paths import ROOT
from centinela.state import build as state_build
from centinela.state import crypto, migrate_v1, publish
from tests.helpers_v1 import v1

KEY, NEW_KEY = "CLAVE-SINTETICA-0001", "CLAVE-SINTETICA-0002"
TEMPLATES = ROOT / "docs-v2" / "fase9" / "workflows"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Un clon con su «origin» local que ya tiene main y gh-pages."""
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(work))
    (work / "a.txt").write_text("x")
    for command in (["add", "-A"], ["commit", "-qm", "inicio"], ["push", "-q", "origin", "HEAD:main"],
                    ["push", "-q", "origin", "HEAD:gh-pages"]):
        git(work, "-c", "user.name=t", "-c", "user.email=t@example.com", *command)
    return work


def folder(tmp_path: Path, name: str, files: dict[str, str]) -> Path:
    base = tmp_path / name
    for path, text in files.items():
        (base / path).parent.mkdir(parents=True, exist_ok=True)
        (base / path).write_text(text)
    return base


# ── Ramas de datos ──────────────────────────────────────────────────────────
def test_data_branch_round_trip_keeps_a_single_commit(repo: Path, tmp_path: Path) -> None:
    assert branch.fetch(repo, "v2-estado", tmp_path / "none") is None
    for n in (1, 2):
        seen = branch.fetch(repo, "v2-estado", tmp_path / f"read{n}")
        branch.save(repo, "v2-estado", folder(tmp_path, f"w{n}", {"data.enc.json": str(n)}), expected=seen)
    branch.fetch(repo, "v2-estado", tmp_path / "last")
    assert (tmp_path / "last" / "data.enc.json").read_text() == "2"
    assert git(repo, "rev-list", "--count", "FETCH_HEAD") == "1"
    assert git(repo, "status", "--porcelain") == ""  # no toca el árbol de trabajo


def test_concurrent_writer_is_not_overwritten(repo: Path, tmp_path: Path) -> None:
    branch.save(repo, "v2-estado", folder(tmp_path, "a", {"data.enc.json": "a"}), expected=None)
    stale = None  # quien cree que la rama no existe
    with pytest.raises(branch.BranchError):
        branch.save(repo, "v2-estado", folder(tmp_path, "b", {"data.enc.json": "b"}), expected=stale)


@pytest.mark.parametrize("name", ["main", "gh-pages", "claude/x", "release"])
def test_protected_branches_are_never_written(repo: Path, tmp_path: Path, name: str) -> None:
    with pytest.raises(branch.BranchError, match="protegida"):
        branch.save(repo, name, folder(tmp_path, "x", {"f": "1"}), expected=None)


def test_a_failed_read_is_not_an_empty_branch(repo: Path, tmp_path: Path) -> None:
    git(repo, "remote", "set-url", "origin", str(tmp_path / "no-existe.git"))
    with pytest.raises(branch.BranchError):
        branch.fetch(repo, "v2-estado", tmp_path / "out")


def test_backup_is_created_once_and_never_overwritten(repo: Path, tmp_path: Path) -> None:
    first = folder(tmp_path, "v1", {"data.enc.json": "original"})
    assert branch.backup(repo, "backup/v1-estado-previo", first / "data.enc.json") is True
    (first / "data.enc.json").write_text("posterior")
    assert branch.backup(repo, "backup/v1-estado-previo", first / "data.enc.json") is False
    branch.fetch(repo, "backup/v1-estado-previo", tmp_path / "copy")
    assert (tmp_path / "copy" / "data.enc.json").read_text() == "original"


# ── Estado en paralelo ──────────────────────────────────────────────────────
def row(day: str, ticker: str = "AAA") -> dict[str, Any]:
    return {"d": f"{day}T12:00:00.000Z", "t": ticker, "k": "buy", "q": 1, "p": 10, "tot": 10, "cur": "EUR", "fx": None}


def old_state(*days: str) -> dict[str, Any]:
    return {"at": "2026-12-01", "ledger": {"rows": [row(d) for d in days]}, "watch": [{"symbol": "NVDA"}]}


def test_compose_takes_v1_and_keeps_what_only_v2_knows() -> None:
    first = migrate_v1.migrate(old_state("2026-01-05"))
    previous = first.model_copy(update={
        "equity_history": {"2026-12-01": 10.0}, "pnl": {"sells": [], "income": []}, "signal_choices": {"k": "s"},
    })
    merged = compose.compose(migrate_v1.migrate(old_state("2026-01-05", "2026-02-05")), previous)
    assert merged.movement_count() == 2 and merged.equity_history == {"2026-12-01": 10.0}
    assert merged.signal_choices == {"k": "s"} and merged.pnl is not None
    # v2 importó de Drive un extracto más completo que el de v1: se conserva
    ahead = migrate_v1.migrate(old_state("2026-01-05", "2026-02-05", "2026-03-05"))
    assert compose.compose(first, ahead).movement_count() == 3
    assert compose.compose(first, None).model_dump() == first.model_dump()


def test_comparison_says_only_whether_they_match() -> None:
    a = migrate_v1.migrate(old_state("2026-01-05"))
    assert compose.compare(a, a) == []
    b = migrate_v1.migrate(old_state("2026-01-05", "2026-02-05"))
    differences = compose.compare(a, b)
    assert differences and not any(ch.isdigit() for text in differences for ch in text.replace("v1", "").replace("v2", ""))


def v1_file(tmp_path: Path, key: str = KEY) -> Path:
    path = tmp_path / "v1.enc.json"
    path.write_text(json.dumps(v1("encrypt", old_state("2026-01-05"), key=key)["ok"]))
    return path


def test_rehearsal_writes_nothing_and_logs_no_figures(tmp_path: Path) -> None:
    source = v1_file(tmp_path)
    before = sorted(tmp_path.iterdir())
    done = CliRunner().invoke(app, ["deploy", "rehearse", "--input", str(source)], env={"CENTINELA_KEY": KEY})
    assert done.exit_code == 0, done.output
    assert sorted(tmp_path.iterdir()) == before
    assert "AAA" not in done.output and "NVDA" not in done.output
    assert not any(c.isdigit() for c in done.output.replace("v1", "").replace("v2", ""))


def test_key_rotation_reads_either_key_and_writes_the_new_one(tmp_path: Path) -> None:
    source, out = v1_file(tmp_path), tmp_path / "new.enc.json"
    env = {"CENTINELA_KEY": KEY, "CENTINELA_KEY_NEW": NEW_KEY}
    args = ["deploy", "compose", "--v1", str(source), "--output", str(out)]
    done = CliRunner().invoke(app, args, env=env)
    assert done.exit_code == 0, done.output
    assert crypto.decrypt(json.loads(out.read_text()), NEW_KEY)["v"] == 2
    with pytest.raises(publish.PublishError):
        publish.read(out, KEY)


@pytest.mark.parametrize("command", [
    ["build-state", "--input", "{src}", "--output", "{out}", "--data", "{tmp}/c", "--signals", "{tmp}/s.json"],
])
def test_unexpected_errors_do_not_leak_data_into_public_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: list[str]
) -> None:
    def boom(*args: Any, **kwargs: Any) -> None:
        raise KeyError("VALOR-SECRETO-1234")

    monkeypatch.setattr(state_build, "value", boom)
    args = [a.format(src=v1_file(tmp_path), out=tmp_path / "o.json", tmp=tmp_path) for a in command]
    done = CliRunner().invoke(app, args, env={"CENTINELA_KEY": KEY})
    assert done.exit_code == 3
    assert "KeyError" in done.output
    assert "SECRETO" not in done.output and KEY not in done.output


# ── Sitio y petición de noticias ────────────────────────────────────────────
ENVELOPE = json.dumps({"v": 1, "kdf": "PBKDF2-SHA256", "iter": 210000, "salt": "a", "iv": "b", "ct": "c"})


def v2_app(tmp_path: Path, base: str) -> Path:
    return folder(tmp_path, "dist", {"index.html": f'<script src="{base}assets/a.js"></script>', "sw.js": "//"})


def test_parallel_site_keeps_v1_at_the_root(tmp_path: Path) -> None:
    old = folder(tmp_path, "v1", {"index.html": "v1", "sw.js": "v1", "data.enc.json": ENVELOPE, "ai-request.json": "{}"})
    state = folder(tmp_path, "st", {"data.enc.json": ENVELOPE}) / "data.enc.json"
    out = tmp_path / "site"
    site.assemble("parallel", v2_app(tmp_path, "/centinela-app/v2/"), state, out, v1_site=old)
    assert (out / "index.html").read_text() == "v1" and (out / "sw.js").read_text() == "v1"
    assert (out / "v2" / "index.html").exists() and (out / "v2" / "data.enc.json").exists()


def test_production_site_has_v2_at_the_root(tmp_path: Path) -> None:
    state = folder(tmp_path, "st", {"data.enc.json": ENVELOPE}) / "data.enc.json"
    out = tmp_path / "site"
    site.assemble("production", v2_app(tmp_path, "/centinela-app/"), state, out)
    assert (out / "data.enc.json").exists() and (out / ".nojekyll").exists() and not (out / "v2").exists()


@pytest.mark.parametrize(("mode", "base", "state_text", "extra"), [
    ("parallel", "/centinela-app/", ENVELOPE, {}),  # compilada para la raíz
    ("production", "/centinela-app/v2/", ENVELOPE, {}),
    ("production", "/centinela-app/", '{"v":2,"ledger":{}}', {}),  # estado sin cifrar
    ("production", "/centinela-app/", ENVELOPE, {"extracto.csv": "x"}),
])
def test_unsafe_or_wrong_sites_are_refused(
    tmp_path: Path, mode: site.Mode, base: str, state_text: str, extra: dict[str, str]
) -> None:
    dist = v2_app(tmp_path, base)
    for name, text in extra.items():
        (dist / name).write_text(text)
    state = folder(tmp_path, "st", {"data.enc.json": state_text}) / "data.enc.json"
    old = folder(tmp_path, "v1", {"index.html": "v1", "data.enc.json": ENVELOPE})
    with pytest.raises(site.SiteError):
        site.assemble(mode, dist, state, tmp_path / "site", v1_site=old)


def test_news_request_holds_only_public_market_symbols() -> None:
    market = {"candidates": [{"symbol": "AAA", "kind": "equity", "close": 10.0, "currency": "USD", "status": "ready"}]}
    request = news.build(market, {"score": 13.5}, at="2026-12-26T00:00:00Z")
    assert request["symbols"] == [{"symbol": "AAA", "kind": "equity", "price": 10.0, "currency": "USD"}]
    assert set(request) == {"at", "symbols", "cryptoRegime"}


# ── Plantillas de workflows ─────────────────────────────────────────────────
def load(name: str) -> dict[Any, Any]:
    return dict(yaml.safe_load((TEMPLATES / name).read_text()))


ACTIVE = ROOT / ".github" / "workflows"
PRIVATE = ROOT / "docs-v2" / "fase9" / "privado" / "v2-privado.yml"


def test_only_the_read_only_rehearsal_is_installed_in_the_public_repo() -> None:
    assert {p.name for p in TEMPLATES.glob("*.yml")} == {"v2-ensayo.yml"}
    assert {p.name for p in ACTIVE.glob("v2-*.yml")} == {"v2-ci.yml", "v2-ensayo.yml", "v2-lab.yml"}
    assert yaml.safe_load((ACTIVE / "v2-ensayo.yml").read_text()) == load("v2-ensayo.yml")


def test_no_public_workflow_holds_private_secrets_beyond_the_rehearsal() -> None:
    for name in ("v2-ci.yml", "v2-lab.yml"):
        assert "secrets." not in (ACTIVE / name).read_text()


def test_rehearsal_key_is_only_visible_to_the_step_that_needs_it() -> None:
    job = load("v2-ensayo.yml")["jobs"]["ensayo"]
    assert "env" not in job
    with_key = [s for s in job["steps"] if "secrets." in str(s)]
    assert len(with_key) == 1 and "rehearse" in with_key[0]["run"]


def test_rehearsal_is_manual_and_read_only() -> None:
    doc = load("v2-ensayo.yml")
    assert list(doc[True]) == ["workflow_dispatch"]  # YAML 1.1 lee «on» como verdadero
    assert doc["permissions"] == {"contents": "read"}


# ── Plantilla del repositorio privado ───────────────────────────────────────
def private() -> dict[Any, Any]:
    return dict(yaml.safe_load(PRIVATE.read_text()))


def steps() -> list[dict[str, Any]]:
    return list(private()["jobs"]["run"]["steps"])


def test_private_workflow_runs_every_two_hours_with_minimal_permissions() -> None:
    doc = private()
    assert doc[True]["schedule"] == [{"cron": "17 */2 * * *"}]
    assert set(doc[True]) == {"schedule", "workflow_dispatch"}
    assert doc["permissions"] == {"contents": "write"}
    assert doc["jobs"]["run"]["timeout-minutes"] <= 5


def test_private_workflow_runs_public_code_from_a_fixed_commit() -> None:
    checkouts = [s.get("with", {}) for s in steps() if str(s.get("uses", "")).startswith("actions/checkout")]
    code = [c for c in checkouts if c.get("path") == "app"]
    assert code == [{"repository": "KatEston23/centinela-app", "ref": "__COMMIT__", "path": "app",
                     "persist-credentials": False}]
    data = next(c for c in checkouts if c.get("path") == "datos")
    assert data["sparse-checkout"].split() == ["ai", "lab"]  # de main solo se traen datos
    text = PRIVATE.read_text()
    assert "cp -r ../datos/ai/. ai/" in text and "../datos/centinela" not in text


def test_secrets_are_given_only_to_the_steps_that_use_them() -> None:
    job = private()["jobs"]["run"]
    assert "env" not in job and "secrets." not in str(private().get("env", ""))
    where: dict[str, set[str]] = {}
    for step in steps():
        for name in str(step.get("env", {})).split("secrets.")[1:]:
            where.setdefault(name.split(" ")[0], set()).add(step["name"])
    assert where["REVX_PRIVATE_KEY"] == {"Llaves de Revolut X"}
    assert where["DRIVE_BRIDGE_KEY"] == {"Drive (solo lectura)"}
    assert where["VAPID_JWK"] == {"Avisos"}
    assert where["APP_DEPLOY_KEY"] == {"Publicar cifrado en el repositorio público"}
    assert not any("secrets." in str(s.get("run", "")) or "inputs." in str(s.get("run", "")) for s in steps())


def test_private_workflow_pins_the_revolut_cli_and_cannot_touch_v1() -> None:
    text = PRIVATE.read_text()
    assert "@revolut/revolut-x-cli@1.0.54" in text
    assert "git push" not in text and "deploy-pages" not in text and "upload-pages" not in text
    assert "--branch gh-pages --into" in text and "save --repo ../privado --branch v2-estado" in text
    assert "save --branch gh-pages" not in text


def test_v1_phones_are_only_notified_after_the_explicit_switch() -> None:
    (step,) = [s for s in steps() if s.get("name") == "Avisos"]
    assert step["run"].count("--include-v1") == 1 and '= "true" ]; then extra="--include-v1"' in step["run"]


def declared_options(path: list[str]) -> set[str] | None:
    """Opciones que admite una orden; None si no existe. Sobre su definición, no sobre el texto de ayuda."""
    command: Any = get_command(app)
    for name in path:
        command = getattr(command, "commands", {}).get(name)
        if command is None:
            return None
    return {option for parameter in command.params for option in (*parameter.opts, *parameter.secondary_opts)}


def test_template_commands_exist_in_the_cli() -> None:
    import re

    seen = 0
    pattern = r"centinela ((?:deploy )?[a-z][a-z-]*)((?: --[a-z0-9-]+(?: [^\s|\\-][^\s|]*)?)*)"
    for path in [PRIVATE, *TEMPLATES.glob("*.yml")]:
        for name, options in re.findall(pattern, path.read_text().replace(" $extra", "")):
            known = declared_options(name.split())
            assert known is not None, f"{path.name}: {name}"
            used = set(re.findall(r"--[a-z0-9-]+", options))
            assert used <= known, f"{path.name}: {name} no admite {used - known}"
            seen += len(used)
    assert seen > 20


def test_the_app_is_built_before_any_secret_or_private_checkout() -> None:
    names = [str(s) for s in steps()]
    build = next(i for i, s in enumerate(names) if "npm run build" in s)
    assert "--ignore-scripts" in names[build]
    assert all("secrets." not in s and "'path': 'privado'" not in s for s in names[: build + 1])
