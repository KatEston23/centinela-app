"""Escritura del estado cifrado. Si el anterior no se puede leer, no se escribe nada."""

import json
import os
from pathlib import Path

from centinela.state import crypto, migrate_v1
from centinela.state.schema import State


class PublishError(Exception):
    pass


def read(path: Path, passphrase: str) -> State:
    """Lee un estado v2 o v1 (que migra al vuelo). Cualquier fallo es un error, nunca un estado vacío."""
    try:
        envelope = json.loads(path.read_text(encoding="utf-8"))
        return migrate_v1.migrate(crypto.decrypt(envelope, passphrase))
    except (OSError, ValueError, crypto.DecryptError, migrate_v1.MigrationError) as error:
        raise PublishError(f"no puedo leer el estado anterior; no publico nada ({error})") from error


def publish(state: State, path: Path, passphrase: str, *, allow_empty: bool = False,
            previous: Path | None = None) -> None:
    """`previous` es el estado de partida (por defecto, el propio destino)."""
    source = previous or path
    if source.exists():
        old = read(source, passphrase)
        if state.movement_count() < old.movement_count():
            raise PublishError(f"el nuevo estado tiene menos movimientos ({state.movement_count()} frente a "
                               f"{old.movement_count()}); no publico")
    elif not allow_empty:
        raise PublishError("no hay estado anterior; empieza de cero solo con --allow-empty")
    envelope = crypto.encrypt(state.model_dump(mode="json"), passphrase)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(envelope), encoding="utf-8")
    os.replace(temporary, path)
