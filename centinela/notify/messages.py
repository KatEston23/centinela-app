"""Qué merece un aviso. Solo porcentajes y símbolos: nunca importes ni cantidades."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from centinela.notify.webpush import Urgency
from centinela.text import num

BIG_MOVE = 0.05
HUGE_MOVE = 0.08
SUMMARY_HOURS = range(7, 11)
LOCAL = ZoneInfo("Europe/Dublin")
BAD_VERDICTS = ("vender", "reducir")


@dataclass(frozen=True)
class Holding:
    symbol: str
    weight: float
    price: float
    previous: float  # cierre anterior
    sma200: float | None
    stop: float | None
    verdict: dict[str, Any] | None  # nota de la rutina de noticias


@dataclass(frozen=True)
class Message:
    key: str  # para no repetirlo
    title: str
    body: str
    urgency: Urgency


def signed(value: float) -> str:
    return f"{'+' if value > 0 else ''}{num(value * 100, 1)} %"


def _holding(h: Holding, day: str) -> list[Message]:
    out: list[Message] = []
    name = h.symbol.removesuffix("-EUR")
    change = h.price / h.previous - 1 if h.previous > 0 else 0.0
    if h.stop is not None and h.price <= h.stop < h.previous:
        out.append(Message(f"stop:{h.symbol}:{day}", f"{name} ha tocado su stop", "Revisa la posición.", "high"))
    if abs(change) >= BIG_MOVE:
        word = "sube" if change > 0 else "cae"
        urgency: Urgency = "high" if change <= -HUGE_MOVE else "normal"
        out.append(Message(f"move:{h.symbol}:{day}", f"{name} {word} un {num(abs(change) * 100, 1)} % hoy",
                           "Frente al cierre anterior.", urgency))
    if h.sma200 is not None and (h.previous - h.sma200) * (h.price - h.sma200) < 0:
        text = "recupera su media de 200" if h.price > h.sma200 else "pierde su media de 200"
        out.append(Message(f"sma:{h.symbol}:{day}", f"{name} {text}", "Cambio de tendencia de fondo.", "normal"))
    note = h.verdict or {}
    if note.get("verdict") in BAD_VERDICTS:
        title = f"{name}: las noticias sugieren {note['verdict']}"
        out.append(Message(f"news:{h.symbol}:{day}", title, str(note.get("reason") or "")[:150], "normal"))
    return out


def summary(holdings: Sequence[Holding], day: str) -> Message:
    changes = [(h, h.price / h.previous - 1) for h in holdings if h.previous > 0]
    invested = sum(h.weight for h, _ in changes)
    total = sum(h.weight * c for h, c in changes) / invested if invested else 0.0
    parts = ", ".join(f"{h.symbol.removesuffix('-EUR')} {signed(c)}"
                      for h, c in sorted(changes, key=lambda x: -x[0].weight)[:8])
    return Message(f"summary:{day}", f"Buenos días · cartera {signed(total)}", f"{parts}.", "normal")


def build(
    holdings: Sequence[Holding], *, now: datetime, braked: bool = False,
    signals: Sequence[dict[str, str]] = (),
) -> list[Message]:
    """Ordenados por importancia: lo urgente primero y el resumen al final."""
    local = now.astimezone(LOCAL)
    day = local.date().isoformat()
    found: list[Message] = []
    if braked:
        found.append(Message("brake", "Freno activado",
                             "La cartera ha caído un 10 % desde su máximo. No abras posiciones nuevas.", "high"))
    for holding in holdings:
        found += _holding(holding, day)
    for s in signals:
        found.append(Message(f"signal:{s['id']}", f"Señal en prueba: {s['symbol']}",
                             f"{s['name']}. Míralo en Seguimiento.", "normal"))
    found.sort(key=lambda m: m.urgency != "high")
    if local.hour in SUMMARY_HOURS and holdings:
        found.insert(0, summary(holdings, day))
    return found
