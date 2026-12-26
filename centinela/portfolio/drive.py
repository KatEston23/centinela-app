"""Extractos que el usuario deja en Google Drive, a través del puente de la v1. **Solo lectura.**

La URL y la clave del puente son secretos: ningún mensaje de error ni resultado las incluye.
"""

from collections import Counter
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from centinela.portfolio import revolut_csv, revolut_pnl
from centinela.portfolio.robo import is_robot
from centinela.state.schema import Ledger, Row, State

Kind = Literal["statement", "pnl", "other"]
FIRST_SINCE = "2026-01-01T00:00:00Z"
FILE_KEYS = ("id", "modified", "text")


class DriveError(Exception):
    pass


@dataclass(frozen=True)
class Report:
    statement: bool = False
    robot: bool = False
    pnl: bool = False
    ignored: int = 0
    error: str | None = None


def classify(text: str) -> Kind:
    """Los nombres de fichero son UUID: se decide por el contenido."""
    try:
        revolut_pnl.parse(text)
        return "pnl"
    except revolut_csv.StatementError:
        pass
    try:
        return "statement" if revolut_csv.import_statement(text) else "other"
    except revolut_csv.StatementError:
        return "other"


def fetch(url: str, key: str, since: str, *, client: httpx.Client) -> tuple[list[dict[str, str]], str | None]:
    # `from None`: las excepciones de httpx llevan la URL con la clave
    try:
        response = client.get(url, params={"k": key, "since": since}, follow_redirects=True)
    except httpx.HTTPError as error:
        raise DriveError(f"el puente de Drive no responde ({type(error).__name__})") from None
    if response.status_code != 200:
        raise DriveError(f"el puente de Drive respondió HTTP {response.status_code}")
    try:
        payload = response.json()
        if payload.get("ok") is not True:
            raise DriveError("el puente de Drive rechazó la petición")
        files = payload["files"]
        if not all(isinstance(f, dict) and all(isinstance(f.get(k), str) for k in FILE_KEYS) for f in files):
            raise DriveError("respuesta del puente de Drive con ficheros incompletos")
        at = payload.get("at")
    except (ValueError, KeyError, TypeError, AttributeError):
        raise DriveError("respuesta no válida del puente de Drive") from None
    return list(files), at if isinstance(at, str) else None


def _newer(current: Ledger | None, rows: list[revolut_csv.LedgerRow], modified: str) -> bool:
    """Los extractos son acumulados: uno con menos movimientos o más antiguo no sustituye al actual."""
    if current is None:
        return True
    if modified <= (current.modified_at or "") or len(rows) < len(current.rows):
        return False
    return rows[-1].d >= max((r.d for r in current.rows), default="")


def _merge_pnl(current: dict[str, Any] | None, new: dict[str, Any]) -> dict[str, Any]:
    """Une líneas de varios ficheros sin contar dos veces las repetidas."""
    merged: dict[str, Any] = {}
    for table in ("sells", "income"):
        old_lines = [tuple(sorted(x.items())) for x in (current or {}).get(table, [])]
        union = Counter(old_lines) | Counter(tuple(sorted(x.items())) for x in new[table])
        merged[table] = [dict(line) for line in sorted(union.elements(), key=repr)]
    return merged


def sync(state: State, *, url: str, key: str, client: httpx.Client, now: str) -> tuple[State, Report]:
    drive = dict(state.drive or {})
    seen: dict[str, str] = dict(drive.get("seen") or {})
    try:
        files, at = fetch(url, key, drive.get("since") or FIRST_SINCE, client=client)
    except DriveError as error:
        drive |= {"error": str(error), "failed_at": now}
        return state.model_copy(update={"drive": drive}), Report(error=str(error))

    update: dict[str, Any] = {}
    done = {"statement": False, "robot": False, "pnl": False}
    ignored = 0
    for file in sorted(files, key=lambda f: f["modified"]):
        if seen.get(file["id"]) == file["modified"]:
            continue
        seen[file["id"]] = file["modified"]
        kind = classify(file["text"])
        if kind == "pnl":
            current = update.get("pnl", state.pnl)
            merged = _merge_pnl(current, revolut_pnl.parse(file["text"]).to_dict())
            if merged != current:
                update["pnl"] = merged
                done["pnl"] = True
        elif kind == "statement":
            rows = revolut_csv.import_statement(file["text"])
            robot = is_robot(rows)
            field = "robot_ledger" if robot else "ledger"
            if _newer(update.get(field, getattr(state, field)), rows, file["modified"]):
                update[field] = Ledger(rows=[Row(**r.to_dict()) for r in rows], file_name="Drive", imported_at=now,
                                       modified_at=file["modified"])
                done["robot" if robot else "statement"] = True
                if not robot:
                    drive["statement_at"] = file["modified"]
        else:
            ignored += 1
    drive |= {"seen": seen, "since": at or now, "at": now}
    drive.pop("error", None)
    drive.pop("failed_at", None)
    report = Report(statement=done["statement"], robot=done["robot"], pnl=done["pnl"], ignored=ignored)
    return state.model_copy(update={**update, "drive": drive}), report
