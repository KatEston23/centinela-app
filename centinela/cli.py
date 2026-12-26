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

from centinela import demo as demo_data
from centinela.backtest import costs as cost_config
from centinela.data import cache, download, universe
from centinela.data.bars import Bars, DataError
from centinela.deploy.cli import app as deploy_app
from centinela.lab import gates, report, run
from centinela.lab.registry import Registry
from centinela.notify import collect, deliver, messages, subscriptions
from centinela.paths import CACHE, LAB, OUT, ROOT, STRATEGIES
from centinela.portfolio import drive as drive_sync
from centinela.portfolio import revolut_csv, revolut_pnl, revolutx
from centinela.private import KeyOption, NewKeyOption, fail, keys, quiet
from centinela.risk import limits as risk_limits
from centinela.signals import market
from centinela.state import build as state_build
from centinela.state import publish, quotes
from centinela.state import schema as state_schema
from centinela.strategy import schema
from centinela.tracking import publish as tracking_publish
from centinela.tracking import signals_log

app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False)
app.add_typer(deploy_app, name="deploy")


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


STATE_FILE = OUT / "state.enc.json"


@app.command()
def portfolio(
    key: KeyOption,
    statement: Annotated[Path | None, typer.Option(help="Extracto de cuenta de Invest (CSV)")] = None,
    robot: Annotated[Path | None, typer.Option(help="Extracto del Robo-Advisor (CSV)")] = None,
    state: Annotated[Path, typer.Option(help="Estado cifrado local")] = STATE_FILE,
    revx: Annotated[bool, typer.Option(help="Leer saldos de Revolut X con su CLI (solo lectura)")] = False,
    fetch: Annotated[bool, typer.Option(help="Descargar cambios de divisa de Yahoo")] = False,
    data: Annotated[Path, typer.Option(help="Caché de velas")] = CACHE,
    new_key: NewKeyOption = "",
) -> None:
    """Importa extractos al estado cifrado. Por pantalla solo salen recuentos, nunca importes."""
    with quiet():
        try:
            current = publish.read(state, keys(key, new_key)) if state.exists() else state_schema.State()
            update: dict[str, Any] = {"at": datetime.now(UTC).isoformat(timespec="seconds")}
            for path, field in ((statement, "ledger"), (robot, "robot_ledger")):
                if path is None:
                    continue
                text = path.read_text(encoding="utf-8-sig")
                if drive_sync.classify(text) == "pnl":
                    update["pnl"] = revolut_pnl.parse(text).to_dict()
                    continue
                rows = revolut_csv.import_statement(text)
                update[field] = state_schema.Ledger(
                    rows=[state_schema.Row(**r.to_dict()) for r in rows], file_name=path.name,
                    imported_at=update["at"],
                )
            if revx:
                with httpx.Client(timeout=30) as client:
                    update["crypto"] = revolutx.sync(
                        current.crypto, eur_rate=quotes.eur_rates(data, client=client if fetch else None),
                        now_iso=update["at"],
                    )
            new = current.model_copy(update=update)
            publish.publish(new, state, keys(key, new_key), allow_empty=True)
        except (publish.PublishError, revolut_csv.StatementError, OSError) as error:
            raise fail(str(error)) from error
        typer.echo(f"estado guardado: {new.movement_count()} movimientos")



@app.command(name="build-state")
def build_state(
    key: KeyOption,
    source: Annotated[Path, typer.Option("--input", help="Estado cifrado de partida (v1 o v2)")] = STATE_FILE,
    output: Annotated[Path, typer.Option(help="Destino cifrado")] = OUT / "publish" / "data.enc.json",
    fetch: Annotated[bool, typer.Option(help="Descargar precios y cambios de Yahoo")] = False,
    data: Annotated[Path, typer.Option(help="Caché de velas")] = CACHE,
    signals: Annotated[Path, typer.Option(help="Registro público de señales")] = LAB / "signals.json",
    allow_empty: Annotated[bool, typer.Option(help="Permitir crear el primer estado")] = False,
    new_key: NewKeyOption = "",
) -> None:
    """Valora la cartera y escribe el estado cifrado que lee la app. No publica en ningún sitio."""
    with quiet():
        try:
            if source.exists():
                state = publish.read(source, keys(key, new_key))
            elif allow_empty:
                state = state_schema.State()
            else:
                raise publish.PublishError("no hay estado de partida")
            prices, per_eur = quotes.collect(state, data, fetch=fetch)
            book = signals_log.load(signals) if signals.exists() else None
            today = datetime.now(UTC).date().isoformat()
            valued = state_build.value(
                state, prices, per_eur, limits=risk_limits.load(), today=today,
                signals=[*book.open, *book.closed] if book else None,
            )
            new = state.model_copy(update={
                "at": datetime.now(UTC).isoformat(timespec="seconds"), "portfolio": valued,
                "equity_history": valued["equity_history"],
            })
            publish.publish(new, output, keys(key, new_key), allow_empty=True, previous=source if source.exists() else None)
        except publish.PublishError as error:
            raise fail(str(error)) from error
        typer.echo(f"{output}: estado escrito" + ("; hay valores sin precio" if valued["unpriced"] else ""))



@app.command()
def demo(
    public: Annotated[Path, typer.Option(help="Datos de demostración de la app")] = ROOT / "app" / "public" / "demo",
    fixtures: Annotated[Path, typer.Option(help="Ficheros para las pruebas")] = ROOT / "app" / "tests" / "fixtures",
) -> None:
    """Regenera los datos inventados de la demostración."""
    demo_data.write(public, fixtures)
    typer.echo("datos de demostración regenerados")


@app.command()
def drive(
    key: KeyOption,
    state: Annotated[Path, typer.Option(help="Estado cifrado local")] = STATE_FILE,
    new_key: NewKeyOption = "",
) -> None:
    """Trae de Drive los extractos nuevos (solo lectura). Necesita DRIVE_BRIDGE_URL y DRIVE_BRIDGE_KEY."""
    with quiet():
        url, bridge_key = os.environ.get("DRIVE_BRIDGE_URL"), os.environ.get("DRIVE_BRIDGE_KEY")
        if not url or not bridge_key:
            typer.echo("Drive sin configurar: no se hace nada")
            return
        try:
            current = publish.read(state, keys(key, new_key)) if state.exists() else state_schema.State()
            with httpx.Client(timeout=60) as client:
                new, found = drive_sync.sync(
                    current, url=url, key=bridge_key, client=client, now=datetime.now(UTC).isoformat(timespec="seconds"))
            publish.publish(new, state, keys(key, new_key), allow_empty=True)
        except publish.PublishError as error:
            raise fail(str(error)) from error
        if found.error:
            raise fail(found.error)
        typer.echo(f"Drive: extracto {'nuevo' if found.statement else 'sin cambios'}, robot "
                   f"{'nuevo' if found.robot else 'sin cambios'}, P&L {'nuevo' if found.pnl else 'sin cambios'}")


@app.command(name="push-add")
def push_add(
    key: KeyOption,
    code: Annotated[str, typer.Option(envvar="PUSH_CODE", help="Código que genera la app", show_default=False)],
    state: Annotated[Path, typer.Option(help="Estado cifrado")] = STATE_FILE,
    new_key: NewKeyOption = "",
) -> None:
    """Da de alta o de baja un dispositivo para los avisos."""
    with quiet():
        secret = keys(key, new_key)
        try:
            updated = subscriptions.apply(publish.read(state, secret), code, secret)
        except subscriptions.CodeError as error:
            raise fail(str(error)) from None
        publish.publish(updated, state, secret)
        typer.echo("dispositivo actualizado")


@app.command()
def notify(
    key: KeyOption,
    state: Annotated[Path, typer.Option(help="Estado cifrado")] = STATE_FILE,
    data: Annotated[Path, typer.Option(help="Caché de velas")] = CACHE,
    signals: Annotated[Path, typer.Option(help="Registro público de señales")] = LAB / "signals.json",
    fetch: Annotated[bool, typer.Option(help="Precios del momento desde Yahoo")] = False,
    include_v1: Annotated[bool, typer.Option(help="Avisar también a los móviles dados de alta en la v1")] = False,
    new_key: NewKeyOption = "",
) -> None:
    """Envía los avisos pendientes (máximo 3 por pasada). Necesita VAPID_JWK."""
    with quiet():
        raw = os.environ.get("VAPID_JWK")
        if not raw:
            typer.echo("avisos sin configurar (falta VAPID_JWK): no se envía nada")
            return
        secret = keys(key, new_key)
        current = publish.read(state, secret)
        now = datetime.now(UTC)
        with httpx.Client(timeout=30) as client:
            online = client if fetch else None
            held = collect.holdings(current, data, collect.notes(ROOT / "ai"), client=online)
            names = {r.id: r.name for r in schema.load_all(STRATEGIES)}
            items = messages.build(
                held, now=now, braked=bool((current.portfolio or {}).get("braked")),
                signals=collect.new_signals(signals, None, names),
            )
            updated, outcome = deliver.deliver(
                current, items, json.loads(raw), client=client, include_v1=include_v1, now=now)
        publish.publish(updated, state, secret)
        if not outcome.devices:
            typer.echo("no hay dispositivos dados de alta")
        else:
            typer.echo("avisos enviados" if outcome.delivered else "sin avisos nuevos")
        if outcome.failed:
            typer.echo("algún envío ha fallado; se reintentará")
