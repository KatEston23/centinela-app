import json
from pathlib import Path

from typer.testing import CliRunner

from centinela.cli import app
from centinela.data import cache, universe
from centinela.lab.registry import Registry
from tests.helpers import random_bars


def test_lab_command_writes_public_results(tmp_path: Path) -> None:
    data = tmp_path / "cache"
    for n, item in enumerate(universe.load()[:6]):
        cache.write(random_bars(n, 900, symbol=item.symbol, kind=item.kind), data)
    result = CliRunner().invoke(app, ["lab", "--output", str(tmp_path / "lab"), "--data", str(data)])
    assert result.exit_code == 0, result.output
    report = json.loads((tmp_path / "lab" / "results" / "latest.json").read_text())
    assert len(report["strategies"]) == 6 and report["funnel"][0]["entered"] == 6
    assert report["bias_note"] and report["partitions"]["train_end"] < report["partitions"]["validation_end"]
    assert len(report["data"]["excluded"]) == len(universe.load()) - 6
    assert "Embudo" in (tmp_path / "lab" / "results" / "run-summary.md").read_text()
    assert Registry(tmp_path / "lab" / "registry.jsonl").entries()
    common = ["--output", str(tmp_path / "lab"), "--data", str(data)]
    for command in ("scan", "track", "track"):
        ran = CliRunner().invoke(app, [command, *common])
        assert ran.exit_code == 0, ran.output
    scanned = json.loads((tmp_path / "lab" / "results" / "market.json").read_text())
    assert scanned["scanned"] == 6 and scanned["data_date"]
    tracked = json.loads((tmp_path / "lab" / "results" / "tracking.json").read_text())
    assert tracked["since"] and isinstance(tracked["open"], list)


def test_lab_failure_leaves_the_reason_on_disk(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["lab", "--output", str(tmp_path), "--data", str(tmp_path / "vacia")])
    assert result.exit_code != 0
    assert "no hay datos" in (tmp_path / "results" / "run-summary.md").read_text()
