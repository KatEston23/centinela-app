"""`centinela deploy …`: las órdenes que usarían los workflows de la fase 9."""

import json
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer

from centinela.deploy import branch, compose, news, outbox, site
from centinela.paths import LAB, ROOT
from centinela.private import KeyOption, NewKeyOption, fail, keys, quiet
from centinela.signals.market import read_optional
from centinela.state import publish

RepoOption = Annotated[Path, typer.Option("--repo", help="Repositorio git donde están las ramas de datos")]

app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False,
                  help="Cambio a producción. Ninguna orden escribe en main ni en gh-pages.")


@app.command()
def rehearse(
    key: KeyOption, source: Annotated[Path, typer.Option("--input", help="data.enc.json de la v1")],
    new_key: NewKeyOption = "",
) -> None:
    """Ensayo de migración en memoria. No escribe nada ni enseña cifras."""
    with quiet():
        secret = keys(key, new_key)
        original = publish.read_raw(source, secret)
        migrated = publish.read(source, secret)
        if not isinstance(original, dict):
            raise fail("el estado de v1 no tiene la forma esperada")
        lost = compose.lost_in_migration(original, migrated)
        if lost:
            raise fail("; ".join(lost))
        typer.echo("ensayo correcto: el estado de v1 se descifra y migra sin perder movimientos, activos, "
                   "vigilancia, posiciones manuales ni dispositivos con avisos")


@app.command(name="compose")
def compose_state(
    key: KeyOption,
    v1: Annotated[Path, typer.Option(help="data.enc.json de la v1")],
    output: Annotated[Path, typer.Option(help="Estado v2 cifrado")],
    previous: Annotated[Path | None, typer.Option(help="Estado v2 anterior")] = None,
    new_key: NewKeyOption = "",
) -> None:
    """Une el estado recién migrado de la v1 con lo que solo sabe la v2."""
    with quiet():
        secret = keys(key, new_key)
        current = publish.read(v1, secret)
        older = publish.read(previous, secret) if previous is not None and previous.exists() else None
        merged = compose.compose(current, older)
        publish.publish(merged, output, secret, allow_empty=True, previous=previous)
        for difference in compose.compare(current, merged):
            typer.echo(f"aviso: {difference}")
        typer.echo("estado compuesto")


@app.command()
def fetch(
    name: Annotated[str, typer.Option("--branch")],
    into: Annotated[Path, typer.Option(help="Carpeta destino")],
    require: Annotated[bool, typer.Option(help="Fallar si la rama no existe")] = False,
    repo: RepoOption = ROOT,
) -> None:
    """Copia una rama de datos; guarda su commit para detectar escrituras simultáneas."""
    try:
        commit = branch.fetch(repo, name, into)
    except branch.BranchError as error:
        raise fail(str(error)) from error
    if commit is None and require:
        raise fail(f"la rama {name} no existe")
    into.parent.mkdir(parents=True, exist_ok=True)
    (into.parent / f"{into.name}.commit").write_text(commit or "", encoding="utf-8")
    typer.echo(f"{name}: {'leída' if commit else 'todavía no existe'}")


@app.command()
def save(
    name: Annotated[str, typer.Option("--branch")],
    source: Annotated[Path, typer.Option("--from", help="Carpeta a guardar")],
    read_as: Annotated[Path, typer.Option(help="La carpeta que se usó en `fetch`")],
    repo: RepoOption = ROOT,
) -> None:
    """Guarda una carpeta como único commit de una rama de datos."""
    try:
        expected = (read_as.parent / f"{read_as.name}.commit").read_text(encoding="utf-8") or None
        branch.save(repo, name, source, expected=expected)
    except (OSError, branch.BranchError) as error:
        raise fail(str(error)) from error
    typer.echo(f"{name}: guardada")


@app.command()
def backup(
    name: Annotated[str, typer.Option("--branch")],
    file: Annotated[Path, typer.Option(help="Fichero cifrado a copiar")],
    repo: RepoOption = ROOT,
) -> None:
    """Copia previa del estado. Si ya existe, no se toca."""
    try:
        created = branch.backup(repo, name, file)
    except (OSError, branch.BranchError) as error:
        raise fail(str(error)) from error
    typer.echo(f"{name}: {'creada' if created else 'ya existía, no se toca'}")


@app.command(name="site")
def build_site(
    mode: Annotated[str, typer.Option(help="parallel o production")],
    app_folder: Annotated[Path, typer.Option("--app", help="app/dist")],
    state: Annotated[Path, typer.Option(help="Estado v2 cifrado")],
    out: Annotated[Path, typer.Option(help="Carpeta a publicar")],
    v1_site: Annotated[Path | None, typer.Option(help="Contenido de gh-pages")] = None,
) -> None:
    """Monta lo que se publicaría en GitHub Pages."""
    if mode not in ("parallel", "production"):
        raise fail("modo desconocido")
    try:
        site.assemble("parallel" if mode == "parallel" else "production", app_folder, state, out, v1_site=v1_site)
    except (OSError, site.SiteError) as error:
        raise fail(str(error)) from error
    typer.echo(f"sitio montado en {out}")


@app.command(name="news-request")
def news_request(
    out: Annotated[Path, typer.Option(help="ai-request.json")],
    market: Annotated[Path, typer.Option()] = LAB / "results" / "market.json",
) -> None:
    """Petición de noticias con los símbolos públicos del escáner."""
    document = news.build(
        read_optional(market), read_optional(ROOT / "ai" / "crypto-regime.json"),
        at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(document, ensure_ascii=False) + "\n", encoding="utf-8")
    typer.echo(f"{len(document['symbols'])} símbolos")


@app.command(name="publish")
def publish_outbox(
    state: Annotated[Path, typer.Option(help="Estado v2 cifrado")],
    url: Annotated[str, typer.Option(help="Repositorio público (dirección git)")],
    lab: Annotated[Path, typer.Option(help="Carpeta lab/ con los resultados públicos")] = LAB,
    app_folder: Annotated[Path | None, typer.Option("--app", help="app/dist: publica también la web")] = None,
) -> None:
    """Deja en el repositorio público el estado cifrado, los ficheros públicos y la web, y nada más."""
    try:
        with tempfile.TemporaryDirectory() as temporary:
            folder, repo = Path(temporary) / "salida", Path(temporary) / "repo"
            outbox.collect(folder, state=state, lab=lab, now=datetime.now(UTC).isoformat(timespec="seconds"))
            outbox.check(folder)
            targets = [(outbox.BRANCH, folder)]
            if app_folder is not None:
                outbox.web(folder, app=app_folder, lab=lab, out=Path(temporary) / "web")
                targets.append((outbox.WEB_BRANCH, Path(temporary) / "web"))
            for command in (["git", "init", "-q", str(repo)], ["git", "-C", str(repo), "remote", "add", "origin", url]):
                subprocess.run(command, check=True, capture_output=True)
            for name, content in targets:
                branch.save(repo, name, content, expected=branch.head(repo, name))
    except outbox.OutboxError as error:
        raise fail(f"no se publica nada: {error}") from error
    except (OSError, subprocess.SubprocessError, branch.BranchError) as error:
        raise fail(f"no se pudo publicar ({type(error).__name__})") from None
    typer.echo("publicado en " + " y ".join(name for name, _ in targets))
