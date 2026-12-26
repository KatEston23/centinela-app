"""Escáner diario: detectada → tendencia → liquidez → noticias → riesgo → lista.

Los patrones (ruptura de 20 días, bandera, recuperar la media de 20 y rebote de sobreventa) son un
port de `trader-scanner` (Jakeschincariol/day-trader-skill, MIT). Una detección no es una estrategia
validada: solo dice que el gráfico cumple una regla.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from centinela.backtest.costs import NO_COSTS, CostModel
from centinela.data.bars import Bars
from centinela.indicators import core as ind
from centinela.risk import montecarlo, sizing
from centinela.risk.limits import AccountState, Limits, entry_blocks
from centinela.text import num

State = Literal["pass", "block", "skipped"]
STAGES = (("detected", "Detectada"), ("trend", "Tendencia"), ("liquidity", "Liquidez"),
          ("news", "Noticias"), ("risk", "Riesgo"), ("ready", "Pasa filtros"))
MIN_TURNOVER = {"equity": 5_000_000.0, "crypto": 1_000_000.0}  # media de 20 velas, en la divisa del símbolo
STOP_ATR = 2.0
TARGET_R = 2.0
MAX_STOP = 0.20
HORIZON = 15


@dataclass(frozen=True)
class Stage:
    id: str
    label: str
    state: State
    reason: str


@dataclass(frozen=True)
class Candidate:
    symbol: str
    kind: str
    currency: str
    date: str
    close: float
    setups: list[str]
    stages: list[Stage]
    status: Literal["ready", "blocked"]
    entry: float | None  # orientativa: el último cierre; la real sería la próxima apertura
    stop: float | None
    target: float | None
    size_fraction: float
    size_note: str
    simulation: montecarlo.Simulation | None


def setups(bars: Bars) -> list[str]:
    close = bars.frame["close"].to_numpy()
    if len(close) < 30:
        return []
    found: list[str] = []
    if close[-1] > close[-21:-1].max():
        found.append("Ruptura del máximo de 20 cierres")
    pole, flag = close[-6] / close[-16] - 1, close[-5:]
    if pole > 0.10 and (flag.max() - flag.min()) / flag.min() <= 0.05:
        found.append("Bandera alcista")
    sma20 = ind.sma(close, 20)
    if close[-2] < sma20[-2] and close[-1] > sma20[-1]:
        found.append("Recupera la media de 20")
    rsi = ind.rsi(close, 14)
    if rsi[-2] < 30 and close[-1] > close[-2]:
        found.append("Rebote desde sobreventa")
    return found


def _news_block(note: dict[str, Any] | None) -> tuple[State, str]:
    if note is None:
        return "skipped", "sin noticias analizadas: míralas tú antes"
    title = str(note.get("title") or "noticia desfavorable")
    if note.get("entry") == "evitar" or note.get("verdict") == "vender":
        return "block", title
    return "pass", title


def evaluate(
    bars: Bars, found: list[str], *, limits: Limits, account: AccountState | None = None,
    note: dict[str, Any] | None = None, costs: CostModel = NO_COSTS,
) -> Candidate:
    frame = bars.frame
    high, low, close, volume = (frame[x].to_numpy() for x in ("high", "low", "close", "volume"))
    last = float(close[-1])
    atr = float(ind.atr(high, low, close, 14)[-1])
    stop = last - STOP_ATR * atr
    valid = bool(np.isfinite(stop) and 0 < stop < last)
    target = last + TARGET_R * (last - stop) if valid else None
    size = sizing.size_fraction(entry=last, stop=stop, kind=bars.kind, limits=limits) if valid else None

    def trend() -> tuple[State, str]:
        average = ind.sma(close, 200)[-1]
        if not np.isfinite(average):
            return "block", "menos de 200 velas de historia"
        if last > average:
            return "pass", "por encima de su media de 200"
        return "block", "por debajo de su media de 200"

    def liquidity() -> tuple[State, str]:
        # Yahoo da el volumen de la cripto ya en la divisa del par; el de acciones, en títulos
        turnover = volume[-20:] if bars.kind == "crypto" else volume[-20:] * close[-20:]
        average = float(np.mean(turnover))
        text = f"{num(average / 1e6, 1)} M {bars.currency} negociados de media"
        return ("pass" if average >= MIN_TURNOVER[bars.kind] else "block"), text

    def risk() -> tuple[State, str]:
        if not valid:
            return "block", "no hay un stop válido con su volatilidad"
        if (last - stop) / last > MAX_STOP:
            return "block", f"stop a más del {MAX_STOP * 100:.0f} %: demasiado volátil"
        if account is not None and (reasons := entry_blocks(account, bars.kind, limits)):
            return "block", "; ".join(reasons)
        return "pass", f"stop a un {num((last - stop) / last * 100, 1)} % ({num(STOP_ATR, 0)} ATR)"

    def news() -> tuple[State, str]:
        return _news_block(note)

    stages = [Stage("detected", "Detectada", "pass", ", ".join(found))]
    blocked = False
    checks: tuple[Callable[[], tuple[State, str]], ...] = (trend, liquidity, news, risk)
    for (stage_id, label), check in zip(STAGES[1:-1], checks, strict=True):
        if blocked:
            stages.append(Stage(stage_id, label, "skipped", "no se evalúa"))
            continue
        state, reason = check()
        blocked = state == "block"
        stages.append(Stage(stage_id, label, state, reason))
    stages.append(Stage("ready", "Pasa filtros", "skipped" if blocked else "pass",
                        "no se evalúa" if blocked else "sin estrategia validada detrás"))

    simulation = None
    if valid and target is not None and len(bars) > 60:
        simulation = montecarlo.simulate(
            montecarlo.pool_from_bars(bars), entry=last, stop=stop, target=target, horizon=HORIZON
        )
    note_text = ""
    if size is not None:
        note_text = f"limita: {size.binding}"
        if costs.min_commission:
            note_text += f"; en órdenes de menos de {costs.reference_notional:.0f} € pesa la comisión mínima"
    return Candidate(
        symbol=bars.symbol, kind=bars.kind, currency=bars.currency, date=f"{frame.index[-1]:%Y-%m-%d}",
        close=last, setups=found, stages=stages, status="blocked" if blocked else "ready",
        entry=last if valid else None, stop=stop if valid else None, target=target,
        size_fraction=size.notional if size else 0.0, size_note=note_text, simulation=simulation,
    )


def scan(
    universe: dict[str, Bars], *, limits: Limits, account: AccountState | None = None,
    notes: dict[str, Any] | None = None, costs: dict[str, CostModel] | None = None,
) -> list[Candidate]:
    out = []
    for symbol in sorted(universe):
        bars = universe[symbol]
        if found := setups(bars):
            out.append(evaluate(
                bars, found, limits=limits, account=account, note=(notes or {}).get(symbol),
                costs=(costs or {}).get(bars.kind, NO_COSTS),
            ))
    return sorted(out, key=lambda c: (c.status != "ready", c.symbol))
