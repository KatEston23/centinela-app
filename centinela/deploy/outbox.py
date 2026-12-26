"""La única salida del repositorio privado al público: estado cifrado y ficheros de mercado.

Es una lista de lo permitido. Cualquier otra cosa (un fichero de más, un campo de más, un estado sin
cifrar o un símbolo que no sea del universo público) aborta la publicación entera.
"""

import base64
import binascii
import json
import shutil
from pathlib import Path
from typing import Any

from centinela.data import universe
from centinela.deploy import news, site
from centinela.signals.market import read_optional

BRANCH = "v2-datos"
WEB_BRANCH = "v2-web"  # lo que sirve GitHub Pages: la app compilada y los mismos datos ya comprobados
WEB_TOP = frozenset({"assets", "data", "demo", "icons", "index.html", "manifest.webmanifest", "sw.js"})
STATE = "data.enc.json"
PUBLIC_KEYS: dict[str, frozenset[str]] = {
    "market.json": frozenset({"generated_at", "data_date", "regime", "candidates", "scanned", "alerts", "agenda",
                              "news", "data_warnings"}),
    "tracking.json": frozenset({"since", "strategies", "open", "closed", "pending", "checks", "charts"}),
    "signals.json": frozenset({"version", "since", "cursors", "pending", "open", "closed"}),
    "ai-request.json": frozenset({"at", "symbols", "cryptoRegime"}),
}
# Nombres de campos que solo existen en datos privados
PRIVATE_FIELDS = frozenset({
    "qty", "quantity", "avg", "avgEur", "costEur", "value_eur", "cost_eur", "pnl_eur", "total_eur", "weight",
    "portfolio", "positions", "ledger", "rows", "endpoint", "subs", "matches", "followed", "equity_history",
})


class OutboxError(Exception):
    """Los mensajes no repiten contenido: pueden acabar en un registro."""


def collect(folder: Path, *, state: Path, lab: Path, now: str) -> None:
    folder.mkdir(parents=True)
    shutil.copyfile(state, folder / STATE)
    for name, source in (("market.json", lab / "results" / "market.json"),
                         ("tracking.json", lab / "results" / "tracking.json"),
                         ("signals.json", lab / "signals.json")):
        if source.exists():
            shutil.copyfile(source, folder / name)
    market = read_optional(lab / "results" / "market.json")
    regime = read_optional(lab.parent / "ai" / "crypto-regime.json")
    request = news.build(market, regime, at=now)
    (folder / "ai-request.json").write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")


def _load(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise OutboxError(f"{path.name} no se puede leer") from error
    if not isinstance(value, dict):
        raise OutboxError(f"{path.name} no tiene la forma esperada")
    return value


def _check_encrypted(path: Path) -> None:
    envelope = _load(path)
    if set(envelope) != {"v", "kdf", "iter", "salt", "iv", "ct"} or envelope["kdf"] != "PBKDF2-SHA256":
        raise OutboxError("el estado no está cifrado")
    try:
        sizes = {k: len(base64.b64decode(envelope[k], validate=True)) for k in ("salt", "iv", "ct")}
        numbers_ok = isinstance(envelope["v"], int) and isinstance(envelope["iter"], int)
    except (TypeError, ValueError, binascii.Error) as error:
        raise OutboxError("el estado no está cifrado") from error
    if not numbers_ok or sizes["salt"] != 16 or sizes["iv"] != 12 or sizes["ct"] < 16:
        raise OutboxError("el estado no está cifrado")


def _walk(value: Any, known: frozenset[str], name: str) -> None:
    if isinstance(value, dict):
        if PRIVATE_FIELDS & set(value):
            raise OutboxError(f"{name} lleva campos privados")
        symbol = value.get("symbol")
        if symbol and symbol not in known:
            raise OutboxError(f"{name} menciona un símbolo fuera del universo público")
        for item in value.values():
            _walk(item, known, name)
    elif isinstance(value, list):
        for item in value:
            _walk(item, known, name)


def check(folder: Path) -> None:
    entries = sorted(folder.iterdir())
    if not (folder / STATE).is_file():
        raise OutboxError("falta el estado cifrado")
    known = frozenset(i.symbol for i in universe.load())
    for path in entries:
        if path.is_dir() or path.is_symlink() or path.name not in {STATE, *PUBLIC_KEYS}:
            raise OutboxError("hay un fichero que no está en la lista permitida")
        if path.name == STATE:
            _check_encrypted(path)
            continue
        document = _load(path)
        if not set(document) <= PUBLIC_KEYS[path.name]:
            raise OutboxError(f"{path.name} lleva campos que no están permitidos")
        _walk(document, known, path.name)


def web(folder: Path, *, app: Path, lab: Path, out: Path) -> None:
    """Monta la web con los ficheros de `folder`, que se vuelven a comprobar aquí."""
    check(folder)
    if any(p.name not in WEB_TOP or p.is_symlink() for p in app.iterdir()):
        raise OutboxError("la app compilada lleva algo que no está en la lista permitida")
    try:
        site.assemble("production", app, folder / STATE, out)
    except site.SiteError as error:
        raise OutboxError(str(error)) from error
    # Los datos van al día aunque la app se haya compilado antes
    shutil.rmtree(out / "data", ignore_errors=True)
    (out / "data").mkdir()
    for name in ("market.json", "tracking.json"):
        if (folder / name).exists():
            shutil.copyfile(folder / name, out / "data" / name)
    if (lab / "results" / "latest.json").exists():
        shutil.copyfile(lab / "results" / "latest.json", out / "data" / "lab.json")
