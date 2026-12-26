"""Revisión: ¿cada señal cerrada siguió las reglas? y filtro F8 de seguimiento."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from centinela.backtest import engine
from centinela.data.bars import Bars
from centinela.lab.gates import F8
from centinela.strategy import schema
from centinela.strategy.compile import compile_recipe
from centinela.text import day, num, price
from centinela.tracking.signals_log import Signal

TOLERANCE = 1e-6


@dataclass(frozen=True)
class Check:
    rule: str
    passed: bool
    detail: str


def review(signal: Signal, bars: Bars, recipe: schema.Recipe) -> list[Check]:
    days = [f"{d:%Y-%m-%d}" for d in bars.frame.index]
    if signal.signal_date not in days or signal.entry_date not in days:
        return [Check("Datos", False, "ya no hay velas de esas fechas")]
    i, j = days.index(signal.signal_date), days.index(signal.entry_date)
    plan = compile_recipe(recipe, bars)
    opening = float(bars.frame["open"].iloc[j])
    scale = opening / signal.entry if signal.entry else 1.0
    checks = [
        Check("Había señal al cierre", bool(plan.entry[i]), day(signal.signal_date)),
        Check("Entrada en la apertura siguiente", j == i + 1 and abs(signal.entry / opening - 1) < TOLERANCE,
              f"apertura {price(opening)}, registrada {price(signal.entry)}"),
        Check("Stop fijado antes de entrar", 0 < signal.stop < signal.entry, price(signal.stop)),
    ]
    expected = engine.open_position(opening, plan, i)
    checks.append(Check(
        "Stop según la receta",
        expected is not None and abs(expected.initial_stop / (signal.stop * scale) - 1) < TOLERANCE,
        "coincide con el cálculo" if expected else "no había stop válido",
    ))
    if signal.reason == "stop" and signal.exit is not None and signal.exit_date in days:
        low = float(bars.frame["low"].iloc[days.index(signal.exit_date)])
        checks.append(Check("Salida respetando el stop", low <= signal.exit * scale * (1 + TOLERANCE),
                            f"salida a {price(signal.exit)}"))
    return checks


def f8(live_r: Sequence[float], *, since: date, today: date, lab_r: Sequence[float], config: F8) -> Check:
    """Media en R de las señales en vivo, dentro del rango que da remuestrear las del laboratorio."""
    weeks = (today - since).days / 7
    if weeks < config.min_weeks:
        return Check("F8", False, f"{num(weeks, 1)} de {config.min_weeks} semanas de seguimiento")
    if len(live_r) < config.min_trades:
        return Check("F8", False, f"{len(live_r)} de {config.min_trades} señales cerradas")
    if not lab_r:
        return Check("F8", False, "sin operaciones de laboratorio con las que comparar")
    rng = np.random.default_rng(19)
    samples = rng.choice(np.asarray(lab_r, dtype=float), size=(10_000, len(live_r))).mean(axis=1)
    low, high = np.percentile(samples, [config.low_percentile, config.high_percentile])
    mean = float(np.mean(live_r))
    return Check("F8", bool(low <= mean <= high), f"media {num(mean)} R; rango esperado {num(float(low))} a {num(float(high))} R")
