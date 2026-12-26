"""Envío a los dispositivos, sin repetir avisos y olvidando los que ya no existen."""

import copy
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx

from centinela.notify import webpush
from centinela.notify.messages import Message
from centinela.state.schema import State

MAX_PER_RUN = 3
REMEMBER_DAYS = 14
TAG = "centinela"
WELCOME = Message("welcome", "Avisos de Centinela activados", "A partir de ahora los avisos llegan aquí.", "normal")


@dataclass
class Outcome:
    delivered: int = 0  # avisos que llegaron a algún dispositivo
    failed: int = 0
    devices: int = 0


def _payload(message: Message) -> dict[str, str]:
    return {"title": message.title, "body": message.body, "tag": message.key or TAG, "url": "./"}


def deliver(
    state: State, items: Sequence[Message], jwk: dict[str, str], *, client: httpx.Client, include_v1: bool,
    now: datetime,
) -> tuple[State, Outcome]:
    """`include_v1` es falso durante la semana en paralelo: a esos móviles ya les avisa la v1."""
    push: dict[str, Any] = copy.deepcopy(state.push or {})
    extra = copy.deepcopy(state.v1_extra)
    mine: list[dict[str, Any]] = push.setdefault("subs", [])
    theirs: list[dict[str, Any]] = (extra.get("push") or {}).get("subs") or []
    limit = (now - timedelta(days=REMEMBER_DAYS)).isoformat()
    sent: dict[str, str] = {k: v for k, v in (push.get("sent") or {}).items() if v >= limit}
    targets = [*mine, *(theirs if include_v1 else [])]
    outcome = Outcome(devices=len(targets))
    dead: set[str] = set()

    def post(subscription: dict[str, Any], message: Message) -> bool:
        result = webpush.send(subscription, _payload(message), jwk, client=client, urgency=message.urgency)
        if result.gone:
            dead.add(str(subscription.get("endpoint")))
        elif not result.ok:
            outcome.failed += 1
        return result.ok

    for subscription in mine:
        if subscription.get("welcome") and post(subscription, WELCOME):
            del subscription["welcome"]
            outcome.delivered += 1

    pending = [m for m in items if m.key not in sent][:MAX_PER_RUN]
    for message in pending:
        arrived = [post(s, message) for s in targets if str(s.get("endpoint")) not in dead]
        if any(arrived):
            sent[message.key] = now.isoformat()
            outcome.delivered += 1

    push["subs"] = [s for s in mine if str(s.get("endpoint")) not in dead]
    push["sent"] = sent
    push["key"] = webpush.public_key(jwk)  # la app la necesita para dar de alta un dispositivo
    if extra.get("push"):
        extra["push"]["subs"] = [s for s in theirs if str(s.get("endpoint")) not in dead]
    return state.model_copy(update={"push": push, "v1_extra": extra}), outcome
