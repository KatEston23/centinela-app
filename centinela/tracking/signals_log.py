"""Registro público e idempotente de señales en vivo, en % y en R.

Usa la misma mecánica que el laboratorio (`engine.open_position` / `engine.advance`). Cada ejecución
procesa solo las velas nuevas; si faltó un día, se recupera al siguiente con las velas reales.
"""

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from centinela.backtest import engine
from centinela.backtest.costs import Costs
from centinela.data.bars import Bars
from centinela.strategy import schema
from centinela.strategy.compile import compile_recipe


@dataclass(frozen=True)
class Signal:
    id: str
    strategy: str
    symbol: str
    signal_date: str
    entry_date: str
    entry: float
    stop: float  # stop inicial
    target: float | None
    status: str  # open | closed
    current_stop: float | None = None
    highest_close: float | None = None
    bars_held: int = 0
    last_price: float | None = None
    exit_date: str | None = None
    exit: float | None = None
    reason: str | None = None
    pct: float | None = None
    r: float | None = None

    def replace(self, **changes: Any) -> "Signal":
        return replace(self, **changes)


@dataclass
class Book:
    since: str  # solo cuentan señales a partir de esta fecha
    cursors: dict[str, dict[str, Any]] = field(default_factory=dict)  # "estrategia|símbolo" → fecha y cierre
    open: list[Signal] = field(default_factory=list)
    closed: list[Signal] = field(default_factory=list)  # solo crece
    pending: list[dict[str, str]] = field(default_factory=list)  # señal al último cierre: entra mañana

    def to_json(self) -> str:
        return json.dumps({
            "version": 1, "since": self.since, "cursors": self.cursors, "pending": self.pending,
            "open": [asdict(s) for s in self.open], "closed": [asdict(s) for s in self.closed],
        }, sort_keys=True, indent=1, allow_nan=False)


def save(book: Book, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(book.to_json() + "\n", encoding="utf-8")


def load(path: Path) -> Book:
    d = json.loads(path.read_text(encoding="utf-8"))
    return Book(
        since=d["since"], cursors=d["cursors"], pending=d["pending"],
        open=[Signal(**s) for s in d["open"]], closed=[Signal(**s) for s in d["closed"]],
    )


def update(book: Book, recipes: Sequence[schema.Recipe], universe: dict[str, Bars], costs: Costs) -> list[str]:
    """Procesa las velas nuevas. Devuelve lo que ha pasado, en texto."""
    events: list[str] = []
    for recipe in recipes:
        for symbol in sorted(universe):
            bars = universe[symbol]
            if bars.kind in recipe.markets:
                _update_one(book, recipe, bars, costs, events)
    return events


def _update_one(book: Book, recipe: schema.Recipe, bars: Bars, costs: Costs, events: list[str]) -> None:
    key = f"{recipe.id}|{bars.symbol}"
    days = bars.frame.index.to_numpy().astype("datetime64[D]")
    cursor = book.cursors.get(key)
    since = int(np.searchsorted(days, np.datetime64(book.since)))
    first_new = since + 1 if cursor is None else int(np.searchsorted(days, np.datetime64(cursor["date"]), side="right"))
    if first_new >= len(days):
        if cursor is None:
            _remember_pending(book, recipe, bars, since, compile_recipe(recipe, bars).entry)
        return

    plan = compile_recipe(recipe, bars)
    o, h, low, c = (bars.frame[x].to_numpy().tolist() for x in ("open", "high", "low", "close"))
    current = next((s for s in book.open if s.strategy == recipe.id and s.symbol == bars.symbol), None)
    if current is not None and cursor is not None:
        current = _rescale(current, cursor, days, c)

    for j in range(max(first_new, 1), len(days)):
        if current is None:
            if j - 1 < since or not plan.entry[j - 1]:
                continue
            position = engine.open_position(o[j], plan, j - 1)
            if position is None:
                continue
            current = Signal(
                id=f"{recipe.id}:{bars.symbol}:{days[j - 1]}", strategy=recipe.id, symbol=bars.symbol,
                signal_date=str(days[j - 1]), entry_date=str(days[j]), entry=position.entry_price,
                stop=position.initial_stop, target=position.target, status="open",
                current_stop=position.stop,
            )
            events.append(f"entrada {current.id}")
        position = engine.Position(
            current.entry, current.stop, float(current.current_stop or current.stop), current.target,
            -np.inf if current.highest_close is None else current.highest_close, current.bars_held,
        )
        position, out = engine.advance(position, o[j], h[j], low[j], c[j], plan, j)
        if out is None:
            current = current.replace(
                current_stop=position.stop, highest_close=position.highest_close,
                bars_held=position.bars_held, last_price=c[j],
            )
        else:
            entry_index = int(np.searchsorted(days, np.datetime64(current.entry_date)))
            trade = engine.close_trade(bars, position, out, costs[bars.kind], j - 1, entry_index, j)
            book.closed.append(current.replace(
                status="closed", exit_date=str(days[j]), exit=out.price, reason=out.reason,
                bars_held=out.bars_held, pct=trade.net_return, r=trade.r_multiple, last_price=out.price,
                current_stop=None, highest_close=None,
            ))
            events.append(f"salida {current.id} ({out.reason})")
            current = None

    book.open = [s for s in book.open if not (s.strategy == recipe.id and s.symbol == bars.symbol)]
    if current is not None:
        book.open.append(current)
        book.open.sort(key=lambda s: s.id)
    book.cursors[key] = {"date": str(days[-1]), "close": c[-1]}
    _remember_pending(book, recipe, bars, since, plan.entry)


def _remember_pending(book: Book, recipe: schema.Recipe, bars: Bars, since: int, entry: Any) -> None:
    book.pending = [p for p in book.pending if not (p["strategy"] == recipe.id and p["symbol"] == bars.symbol)]
    last = len(bars) - 1
    held = any(s.strategy == recipe.id and s.symbol == bars.symbol for s in book.open)
    if last >= since and not held and bool(entry[last]):
        book.pending.append({"strategy": recipe.id, "symbol": bars.symbol,
                             "signal_date": f"{bars.frame.index[last]:%Y-%m-%d}"})
        book.pending.sort(key=lambda p: (p["strategy"], p["symbol"]))


def _rescale(signal: Signal, cursor: dict[str, Any], days: Any, closes: list[float]) -> Signal:
    """Yahoo reajusta la historia tras cada dividendo: los niveles guardados se pasan a la nueva escala."""
    at = int(np.searchsorted(days, np.datetime64(cursor["date"])))
    if at >= len(days) or str(days[at]) != cursor["date"] or cursor["close"] <= 0:
        return signal
    factor = closes[at] / cursor["close"]
    if abs(factor - 1) < 1e-9:
        return signal

    def scaled(value: float | None) -> float | None:
        return None if value is None else value * factor

    return signal.replace(
        entry=signal.entry * factor, stop=signal.stop * factor, target=scaled(signal.target),
        current_stop=scaled(signal.current_stop), highest_close=scaled(signal.highest_close),
    )
