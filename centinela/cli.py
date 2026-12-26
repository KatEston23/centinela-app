"""Línea de órdenes `centinela`. Ninguna orden compra ni vende nada."""

import json
import os
import subprocess
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import httpx
import typer

from centinela.backtest import costs as cost_config
from centinela.data import cache, download, universe
from centinela.data.bars import Bars, DataError
from centinela.lab import gates, report, run
from centinela.lab.registry import Registry
from centinela.paths import CACHE, LAB, ROOT, STRATEGIES
from centinela.risk import limits as risk_limits
from centinela.signals import market
from centinela.strategy import schema
from centinela.tracking import publish as tracking_publish
from centinela.tracking import signals_log

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def main() -> None:
    """Laboratorio de trading personal. Nunca envía órdenes."""


def current_commit() -> str:
    if sha := os.environ.get("GITHUB_SHA"):
        return sha
    found = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False)
    return found.stdout.strip()


def load_universe(fetch: bool, folder: Path) -> tuple[dict[str, Bars], dict[str, Any]]:
    instruments = universe.load()
    if fetch:
        with httpx.Client(timeout=30) as client:
            bars, excluded, warnings = download.download(instruments, client=client, folder=folder)
    else:
        found = {i.symbol: cache.read(i.symbol, folder) for i in instruments}
        bars = {s: b for s, b in found.items() if b is not None}
        excluded = [{"symbol": s, "reason": "sin caché"} for s, b in found.items() if b is None]
        warnings = {}
    if not bars:
        raise DataError("no hay datos: ejecuta con --fetch")
    dates = [(b.frame.index[0], b.frame.index[-1]) for b in bars.values()]
    info = {
        "symbols": sorted(bars), "excluded": excluded, "warnings": warnings,
        "first_date": f"{min(d[0] for d in dates):%Y-%m-%d}", "last_date": f"{max(d[1] for d in dates):%Y-%m-%d}",
        "source": "Yahoo Finance (no oficial)",
    }
    return bars, info


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    path.write_text(text + "\n", encoding="utf-8")


@app.command()
def lab(
    fetch: Annotated[bool, typer.Option(help="Descargar datos de Yahoo")] = False,
    output: Annotated[Path, typer.Option(help="Carpeta del laboratorio")] = LAB,
    data: Annotated[Path, typer.Option(help="Caché de velas")] = CACHE,
) -> None:
    """Pasa las recetas por el embudo y escribe los resultados públicos."""
    results_dir = output / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    try:
        bars, info = load_universe(fetch, data)
        core = frozenset(i.symbol for i in universe.load() if i.core)
        laboratory = run.Lab(
            bars, gates.load(), cost_config.load(), Registry(output / "registry.jsonl"),
            partitions=output / "partitions.json", commit=current_commit(), core=core,
        )
        results = laboratory.run(schema.load_all(STRATEGIES))
        document = report.build(laboratory, results, info)
        write_json(results_dir / "latest.json", document)
        (results_dir / "run-summary.md").write_text(report.summary(document), encoding="utf-8")
    except Exception:
        # Los registros de Actions pueden no estar a mano: el motivo queda en la rama
        (results_dir / "run-summary.md").write_text(
            "# Laboratorio: la última ejecución falló\n\n```\n" + traceback.format_exc()[-4000:] + "```\n",
            encoding="utf-8",
        )
        raise
    typer.echo((results_dir / "run-summary.md").read_text(encoding="utf-8"))


@app.command()
def scan(
    output: Annotated[Path, typer.Option(help="Carpeta del laboratorio")] = LAB,
    data: Annotated[Path, typer.Option(help="Caché de velas")] = CACHE,
    fetch: Annotated[bool, typer.Option(help="Descargar datos de Yahoo")] = False,
) -> None:
    """Escáner diario: candidatas con su tubería, régimen y agenda."""
    bars, info = load_universe(fetch, data)
    document = market.build(
        bars, limits=risk_limits.load(), costs=cost_config.load(), ai_folder=ROOT / "ai",
        warnings=info["warnings"], today=datetime.now(UTC).date().isoformat(),
    )
    write_json(output / "results" / "market.json", document)
    ready = [c["symbol"] for c in document["candidates"] if c["status"] == "ready"]
    typer.echo(f"{len(document['candidates'])} candidatas, listas: {', '.join(ready) or 'ninguna'}")


@app.command()
def track(
    output: Annotated[Path, typer.Option(help="Carpeta del laboratorio")] = LAB,
    data: Annotated[Path, typer.Option(help="Caché de velas")] = CACHE,
) -> None:
    """Sigue en vivo las señales de las estrategias supervivientes (en % y R)."""
    results = output / "results"
    lab_report = json.loads((results / "latest.json").read_text(encoding="utf-8"))
    bars, _ = load_universe(False, data)
    recipes = schema.load_all(STRATEGIES)
    followed = [r for r in recipes if r.id in lab_report["survivors"]]
    path = output / "signals.json"
    last = max(f"{b.frame.index[-1]:%Y-%m-%d}" for b in bars.values())
    book = signals_log.load(path) if path.exists() else signals_log.Book(since=last)
    events = signals_log.update(book, followed, bars, cost_config.load())
    signals_log.save(book, path)
    write_json(results / "tracking.json", tracking_publish.document(
        book, recipes, bars, gates.load(), lab_report, today=datetime.now(UTC).date()))
    typer.echo(f"{len(followed)} estrategias en seguimiento; {len(events)} novedades")
