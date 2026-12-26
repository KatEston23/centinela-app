import json
from pathlib import Path

from centinela import demo
from centinela.paths import ROOT
from centinela.state import crypto


def test_demo_is_deterministic_and_matches_what_the_app_ships(tmp_path: Path) -> None:
    demo.write(tmp_path / "public", tmp_path / "fixtures")
    for name in ("state", "market", "tracking"):
        made = json.loads((tmp_path / "public" / f"{name}.json").read_text())
        shipped = json.loads((ROOT / "app" / "public" / "demo" / f"{name}.json").read_text())
        assert made == shipped, f"regenera con: uv run centinela demo ({name})"
    envelope = json.loads((tmp_path / "fixtures" / "data.enc.json").read_text())
    assert crypto.decrypt(envelope, demo.DEMO_KEY)["v"] == 2


def test_demo_exercises_every_screen(tmp_path: Path) -> None:
    documents = demo.generate()
    statuses = {c["status"] for c in documents["market"]["candidates"]}
    assert statuses == {"ready", "blocked"}
    tracking = documents["tracking"]
    assert tracking["closed"] and tracking["open"] and tracking["checks"]
    assert tracking["strategies"][0]["f8"]["passed"], tracking["strategies"][0]["f8"]["detail"]
    portfolio = documents["state"]["portfolio"]
    assert portfolio["positions"] and portfolio["robot"] and portfolio["unpriced"] == []
    assert portfolio["matches"]["linked"] and portfolio["matches"]["ambiguous"]
    assert portfolio["statement_date"] == "2026-12-20" and portfolio["realized"][0]["closed"]
