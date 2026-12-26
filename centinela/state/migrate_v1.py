"""Migra el estado de la v1 sin perder nada. Puro y repetible; no toca la entrada."""

import copy
from typing import Any

from pydantic import ValidationError

from centinela.state.schema import State


class MigrationError(Exception):
    pass


MAPPED = ("at", "ledger", "robot", "crypto", "watch", "positions", "settings")
REGENERABLE = ("logos", "logoMiss")  # imágenes que se vuelven a descargar solas


def movement_count(old: dict[str, Any]) -> int:
    ledgers = (old.get("ledger"), (old.get("robot") or {}).get("ledger"))
    return sum(len((x or {}).get("rows") or []) for x in ledgers)


def _ledger(value: Any) -> dict[str, Any] | None:
    if not value:
        return None
    return {"rows": value.get("rows") or [], "file_name": value.get("fileName"),
            "imported_at": value.get("importedAt"),
            "modified_at": value.get("driveModifiedTime")}


def migrate(state: Any) -> State:
    if not isinstance(state, dict) or not state:
        raise MigrationError("estado vacío o ilegible: no se migra")
    try:
        if state.get("v") == 2:
            return State.model_validate(copy.deepcopy(state))
        if "v" in state:
            raise MigrationError(f"versión de estado desconocida: {state['v']}")
        old = copy.deepcopy(state)
        positions = old.get("positions") or {}
        extra = {k: v for k, v in old.items() if k not in MAPPED and k not in REGENERABLE}
        if positions.get("cryptoCost"):
            extra["cryptoCost"] = positions["cryptoCost"]
        if (old.get("robot") or {}):
            extra["robot"] = {k: v for k, v in old["robot"].items() if k != "ledger"}
        new = State.model_validate({
            "at": old.get("at") or "",
            "ledger": _ledger(old.get("ledger")),
            "robot_ledger": _ledger((old.get("robot") or {}).get("ledger")),
            "crypto": old.get("crypto"),
            "watch": old.get("watch") or [],
            "manual": positions.get("manual") or [],
            "ticker_map": (old.get("settings") or {}).get("map") or {},
            "v1_extra": extra,
        })
    except (ValidationError, AttributeError, TypeError) as error:
        raise MigrationError(f"el estado no tiene la forma esperada: {type(error).__name__}") from error
    if new.movement_count() != movement_count(state):
        raise MigrationError("la migración perdería movimientos")
    return new
