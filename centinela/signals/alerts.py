"""Avisos que se muestran en la app. Aquí no se envía nada."""

from dataclasses import dataclass
from datetime import date

import numpy as np

from centinela.data.bars import Bars
from centinela.text import num

BIG_MOVE = 0.05
STALE_BUSINESS_DAYS = 2


@dataclass(frozen=True)
class Alert:
    code: str  # stop | move | brake | stale
    symbol: str
    text: str


def price_alerts(universe: dict[str, Bars], stops: dict[str, float]) -> list[Alert]:
    out: list[Alert] = []
    for symbol in sorted(universe):
        close = universe[symbol].frame["close"].to_numpy()
        stop = stops.get(symbol)
        if stop is not None and close[-1] <= stop:
            out.append(Alert("stop", symbol, f"{symbol} cerró en o bajo su stop"))
        if len(close) > 1 and abs(change := close[-1] / close[-2] - 1) >= BIG_MOVE:
            word = "subió" if change > 0 else "cayó"
            out.append(Alert("move", symbol, f"{symbol} {word} un {num(abs(change) * 100, 1)} % en la última vela"))
    return out


def stale_alert(last_data: str, *, today: str) -> Alert | None:
    missing = int(np.busday_count(date.fromisoformat(last_data), date.fromisoformat(today)))
    if missing <= STALE_BUSINESS_DAYS:
        return None
    return Alert("stale", "", f"Los datos son del {last_data}: hace {missing} días hábiles")
