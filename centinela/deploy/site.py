"""Monta la carpeta que se publicaría en GitHub Pages."""

import json
import shutil
from pathlib import Path
from typing import Literal

Mode = Literal["parallel", "production"]
ROOT_BASE = "/centinela-app/"
PARALLEL_BASE = "/centinela-app/v2/"
ENVELOPE_KEYS = {"v", "kdf", "iter", "salt", "iv", "ct"}
FORBIDDEN_SUFFIXES = (".csv", ".pem", ".parquet", ".xlsx")


class SiteError(Exception):
    pass


def _check_encrypted(path: Path) -> None:
    try:
        keys = set(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as error:
        raise SiteError("el estado a publicar no se puede leer") from error
    if keys != ENVELOPE_KEYS:
        raise SiteError("el estado a publicar no está cifrado")


def assemble(mode: Mode, app: Path, state: Path, out: Path, *, v1_site: Path | None = None) -> None:
    base = PARALLEL_BASE if mode == "parallel" else ROOT_BASE
    index = app / "index.html"
    if not index.exists() or f'"{base}assets/' not in index.read_text(encoding="utf-8"):
        raise SiteError(f"la app no está compilada para {base}")
    _check_encrypted(state)
    if out.exists():
        shutil.rmtree(out)
    target = out
    if mode == "parallel":
        if v1_site is None or not (v1_site / "index.html").exists() or not (v1_site / "data.enc.json").exists():
            raise SiteError("falta la v1 publicada: no se publica nada sin ella")
        shutil.copytree(v1_site, out)
        target = out / "v2"
    shutil.copytree(app, target, dirs_exist_ok=True)
    shutil.copyfile(state, target / "data.enc.json")
    (out / ".nojekyll").touch()
    for path in out.rglob("*"):
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            raise SiteError(f"fichero que no debe publicarse: {path.suffix}")
        if path.name == "data.enc.json":
            _check_encrypted(path)
