"""Resultados del laboratorio en JSON. Solo datos públicos de mercado: nada personal."""

from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd
import yaml

from centinela.backtest import metrics
from centinela.backtest.types import Trade
from centinela.indicators.core import Array
from centinela.lab.gates import LABELS
from centinela.lab.run import ORDER, Lab, Result, net
from centinela.paths import IDEAS
from centinela.strategy.compile import base_params

BIAS_NOTE = (
    "El universo son empresas que existen hoy, así que estos resultados salen mejores de lo que habrían "
    "sido en la realidad. Rentabilidades pasadas simuladas: no prometen nada."
)


def stats(trades: Sequence[Trade]) -> dict[str, float]:
    returns = net(trades)
    return {
        "trades": len(returns),
        "expectancy": round(metrics.expectancy(returns), 6),
        "gross_expectancy": round(metrics.expectancy([t.gross_return for t in trades]), 6),
        "profit_factor": round(metrics.profit_factor(returns), 3),
        "win_rate": round(metrics.win_rate(returns), 4),
        "avg_bars": round(float(np.mean([t.bars_held for t in trades])), 1) if trades else 0.0,
        "avg_r": round(float(np.mean([t.r_multiple for t in trades])), 3) if trades else 0.0,
    }


def weekly(dates: Sequence[str], values: Array) -> list[list[Any]]:
    series = pd.Series(values, index=pd.DatetimeIndex(list(dates))).resample("W-FRI").last().dropna()
    return [[f"{day:%Y-%m-%d}", round(float(v), 5)] for day, v in series.items()]


def monthly(dates: Sequence[str], values: Array) -> dict[str, float]:
    series = pd.Series(values, index=pd.DatetimeIndex(list(dates))).resample("ME").last().dropna()
    change = series / series.shift(1, fill_value=1.0) - 1
    return {f"{day:%Y-%m}": round(float(v), 5) for day, v in change.items()}


def strategy_report(lab: Lab, result: Result) -> dict[str, Any]:
    recipe = result.recipe
    plans = lab.plans(recipe)
    train = lab.run_partition(plans, "train", lab.costs)
    validation = lab.run_partition(plans, "validation", lab.costs)
    since, until = lab.span("train")[0], lab.span("validation")[1]
    curve = lab.curve(train + validation, since, until)
    bench_dates, bench = lab.buy_and_hold(lab.symbols(recipe), since, until)
    core = [t for t in train + validation if t.symbol in lab.core]
    out: dict[str, Any] = {
        "id": recipe.id,
        "name": recipe.name,
        "description": recipe.description,
        "params": base_params(recipe),
        "died_at": result.died_at,
        "gates": [asdict(g) for g in result.gates],
        "stats": {"train": stats(train), "validation": stats(validation)},
        "core_only": stats(core),
        "drawdown": round(metrics.max_drawdown(curve.equity), 4),
        "total_return": round(float(curve.equity[-1] - 1), 4),
        "benchmark": {"drawdown": round(metrics.max_drawdown(bench), 4),
                      "total_return": round(float(bench[-1] / bench[0] - 1), 4)},
        "equity": weekly(curve.dates, curve.equity),
        "benchmark_equity": weekly(bench_dates, bench),
        "monthly": monthly(curve.dates, curve.equity),
        "trades_sample": [
            {"symbol": t.symbol, "entry_date": t.entry_date, "exit_date": t.exit_date, "entry": round(t.entry_price, 6),
             "exit": round(t.exit_price, 6), "stop": round(t.stop_price, 6), "reason": t.reason,
             "return": round(t.net_return, 5), "r": round(t.r_multiple, 2)}
            for t in validation[-30:]
        ],
    }
    return out


def ideas() -> list[dict[str, str]]:
    return [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(IDEAS.glob("*.yaml"))]


def build(lab: Lab, results: Sequence[Result], data: dict[str, Any]) -> dict[str, Any]:
    funnel = []
    for gate in ORDER:
        entered = [r for r in results if any(g.id == gate for g in r.gates)]
        funnel.append({"id": gate, "label": LABELS[gate], "entered": len(entered),
                       "passed": sum(r.gate(gate).passed for r in entered)})
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": lab.commit,
        "data": data,
        "partitions": asdict(lab.partitions),
        "costs": {k: asdict(v) for k, v in lab.costs.items()},
        "bias_note": BIAS_NOTE,
        "trials": len(lab.registry.trial_sharpes()),
        "ideas": ideas(),
        "funnel": funnel,
        "survivors": [r.id for r in results if r.died_at is None],
        "strategies": [strategy_report(lab, r) for r in results],
    }


def summary(report: dict[str, Any]) -> str:
    """Resumen legible, también en el móvil desde GitHub."""
    data = report["data"]
    lines = [
        "# Laboratorio: última ejecución", "",
        f"- Generado: {report['generated_at']} · commit `{report['commit'][:7]}`",
        f"- Datos: {len(data['symbols'])} símbolos, {data['first_date']} → {data['last_date']}",
        f"- Excluidos: {', '.join(e['symbol'] + ' (' + e['reason'] + ')' for e in data['excluded']) or 'ninguno'}",
        f"- Pruebas en el registro: {report['trials']}",
        "", "## Embudo", "", "| Filtro | Entran | Pasan |", "|---|---|---|",
        *[f"| {f['id']} {f['label']} | {f['entered']} | {f['passed']} |" for f in report["funnel"]],
        "", "## Estrategias", "",
    ]
    for s in report["strategies"]:
        last = s["gates"][-1]
        verdict = "superviviente" if s["died_at"] is None else f"descartada en {s['died_at']}"
        lines.append(f"- **{s['name']}** — {verdict}: {last['detail']}")
    survivors = report["survivors"]
    lines += ["", f"Supervivientes: {', '.join(survivors) if survivors else 'ninguna (es un resultado válido)'}.", "",
              report["bias_note"], ""]
    return "\n".join(lines)
