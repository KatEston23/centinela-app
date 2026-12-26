"""Registro de experimentos: JSONL que solo crece, con cadena de huellas para detectar reescrituras."""

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GENESIS = "0" * 64


class RegistryError(Exception):
    pass


class HoldoutUsedError(RegistryError):
    """La reserva final de una estrategia solo se puede usar una vez."""


def digest(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


class Registry:
    def __init__(self, path: Path) -> None:
        self.path = path

    def entries(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        out: list[dict[str, Any]] = []
        previous = GENESIS
        for number, line in enumerate(self.path.read_text(encoding="utf-8").splitlines()):
            try:
                entry = json.loads(line)
                stored = entry.pop("hash")
            except (ValueError, KeyError) as error:
                raise RegistryError(f"registro ilegible en la línea {number + 1}") from error
            if entry.get("prev") != previous or entry.get("seq") != number or digest(entry) != stored:
                raise RegistryError(f"el registro se ha reescrito (línea {number + 1})")
            previous = stored
            out.append(entry | {"hash": stored})
        return out

    def append(self, record: Mapping[str, Any]) -> dict[str, Any]:
        entries = self.entries()  # verifica la cadena antes de añadir
        entry: dict[str, Any] = {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            **record,
            "seq": len(entries),
            "prev": entries[-1]["hash"] if entries else GENESIS,
        }
        entry["hash"] = digest(entry)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")
        return entry

    def holdout_claimed(self, strategy: str) -> bool:
        return any(e["type"] == "holdout_claim" and e["strategy"] == strategy for e in self.entries())

    def claim_holdout(self, strategy: str, fingerprint: Mapping[str, Any]) -> None:
        if self.holdout_claimed(strategy):
            raise HoldoutUsedError(f"{strategy}: la reserva final ya se usó")
        self.append({"type": "holdout_claim", "strategy": strategy, "fingerprint": dict(fingerprint)})

    def holdout_result(self, strategy: str) -> dict[str, Any] | None:
        for entry in self.entries():
            if entry["type"] == "holdout_result" and entry["strategy"] == strategy:
                return dict(entry["result"])
        return None

    def trial_sharpes(self) -> list[float]:
        """Un valor por configuración probada (el último), en orden de primera aparición."""
        found: dict[str, float] = {}
        for entry in self.entries():
            if entry["type"] == "trial":
                found[entry["config"]] = float(entry["sharpe"])
        return list(found.values())
