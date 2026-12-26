"""Alta y baja de dispositivos con el código cifrado que genera la app (sin servicios de terceros)."""

import json
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

from centinela.state import crypto
from centinela.state.schema import State

MAX_DEVICES = 6


class CodeError(Exception):
    pass


def _open(code: str, keys: Sequence[str]) -> Any:
    try:
        envelope = json.loads(code)
    except ValueError as error:
        raise CodeError("el código no es válido") from error
    for key in keys:
        try:
            return crypto.decrypt(envelope, key)
        except crypto.DecryptError:
            continue
    raise CodeError("el código no es válido o se generó con otra clave")


def apply(state: State, code: str, keys: Sequence[str]) -> State:
    data = _open(code, keys)
    try:
        operation = data["op"]
        endpoint = str(data["sub"]["endpoint"])
        secrets = {k: str(data["sub"]["keys"][k]) for k in ("p256dh", "auth")}
    except (KeyError, TypeError) as error:
        raise CodeError("el código está incompleto") from error
    if operation not in ("push-sub", "push-unsub") or urlsplit(endpoint).scheme != "https":
        raise CodeError("el código no es un alta ni una baja de avisos")
    push = dict(state.push or {})
    subs = [s for s in push.get("subs", []) if s.get("endpoint") != endpoint]
    if operation == "push-sub":
        subs.append({"endpoint": endpoint, "keys": secrets, "dev": str(data.get("dev", ""))[:60],
                     "at": str(data.get("at", "")), "welcome": True})
    push["subs"] = subs[-MAX_DEVICES:]
    return state.model_copy(update={"push": push})
