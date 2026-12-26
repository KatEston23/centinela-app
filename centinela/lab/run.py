"""El embudo F0-F7. El código juzga; ninguna decisión depende de un modelo de lenguaje."""

import hashlib
import itertools
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np

from centinela.backtest import engine, metrics, portfolio, reference
from centinela.backtest.costs import Costs, apply_free_orders
from centinela.backtest.types import Trade
from centinela.data.bars import Bars
from centinela.indicators.core import Array
from centinela.lab import luck
from centinela.lab import partitions as parts
from centinela.lab.gates import LABELS, Gates
from centinela.lab.registry import Registry, digest
from centinela.risk import limits as risk_limits
from centinela.risk.sizing import RiskAllocator
from centinela.strategy import schema
from centinela.strategy.blocks import Params
from centinela.strategy.compile import SignalPlan, base_params, compile_recipe, variants
from centinela.text import num

GateId = Literal["F0", "F1", "F2", "F3", "F4", "F5", "F6", "F7"]
ORDER: tuple[GateId, ...] = ("F0", "F1", "F2", "F3", "F4", "F5", "F6", "F7")
FUTURE_CUTS = (0.5, 0.8)


@dataclass(frozen=True)
class GateResult:
    id: str
    label: str
    passed: bool
    detail: str
    metrics: dict[str, float]


@dataclass
class Result:
    id: str
    recipe: schema.Recipe
    gates: list[GateResult] = field(default_factory=list)

    @property
    def died_at(self) -> str | None:
        return next((g.id for g in self.gates if not g.passed), None)

    def gate(self, gate_id: str) -> GateResult:
        return next(g for g in self.gates if g.id == gate_id)

    def add(self, gate_id: GateId, passed: bool, detail: str, **values: float) -> bool:
        clean = {k: round(float(v), 6) for k, v in values.items()}
        self.gates.append(GateResult(gate_id, LABELS[gate_id], bool(passed), detail, clean))
        return bool(passed)


def data_hash(universe: dict[str, Bars]) -> str:
    total = hashlib.sha256()
    for symbol in sorted(universe):
        frame = universe[symbol].frame
        total.update(symbol.encode())
        total.update(frame.index.to_numpy().astype("datetime64[D]").tobytes())
        total.update(np.ascontiguousarray(frame.to_numpy()).tobytes())
    return total.hexdigest()


def pct(value: float) -> str:
    return f"{value * 100:.2f} %".replace(".", ",")


def net(trades: Sequence[Trade]) -> list[float]:
    return [t.net_return for t in trades]


class Lab:
    def __init__(
        self, universe: dict[str, Bars], gates: Gates, costs: Costs, registry: Registry, *,
        limits: risk_limits.Limits | None = None, partitions: Path | None = None, commit: str = "",
        core: frozenset[str] = frozenset(),
    ) -> None:
        self.universe = universe
        self.config = gates
        self.costs = costs
        self.stressed: Costs = {k: v.stressed(gates.f3.cost_factor) for k, v in costs.items()}
        self.registry = registry
        self.limits = limits or risk_limits.load()
        self.commit = commit
        self.core = core
        self.partitions = (
            parts.build(universe, gates.partitions) if partitions is None
            else parts.load_or_create(partitions, universe, gates.partitions)
        )
        self.data_hash = data_hash(universe)
        self.config_hash = digest({"gates": asdict(gates), "costs": {k: asdict(v) for k, v in costs.items()},
                                   "limits": asdict(self.limits)})

    # ── Operaciones ─────────────────────────────────────────────────────────
    def symbols(self, recipe: schema.Recipe) -> list[str]:
        return [s for s in sorted(self.universe) if self.universe[s].kind in recipe.markets]

    def plans(self, recipe: schema.Recipe, params: Params | None = None) -> dict[str, SignalPlan]:
        return {s: compile_recipe(recipe, self.universe[s], params) for s in self.symbols(recipe)}

    def run_partition(
        self, plans: dict[str, SignalPlan], name: parts.Name, costs: Costs, *, free: bool = True
    ) -> list[Trade]:
        trades: list[Trade] = []
        for symbol, plan in plans.items():
            bars = self.universe[symbol]
            start, end = self.partitions.indices(bars, name)
            trades += engine.run(bars, plan, costs[bars.kind], start=start, end=end)
        return apply_free_orders(trades, costs) if free else trades

    def trades(self, recipe: schema.Recipe, name: parts.Name) -> list[Trade]:
        return self.run_partition(self.plans(recipe), name, self.costs)

    def seen(self, plans: dict[str, SignalPlan], costs: Costs | None = None) -> list[Trade]:
        """Entrenamiento + validación."""
        model = costs or self.costs
        return self.run_partition(plans, "train", model) + self.run_partition(plans, "validation", model)

    def curve(self, trades: Sequence[Trade], start: str | None = None, end: str | None = None) -> portfolio.Curve:
        return portfolio.simulate(trades, self.universe, self.costs, RiskAllocator(self.limits), start=start, end=end)

    def fingerprint(self, recipe: schema.Recipe) -> dict[str, str]:
        return {"recipe": digest(recipe.model_dump(mode="json")), "data": self.data_hash,
                "config": self.config_hash, "commit": self.commit}

    def record_trial(self, recipe: schema.Recipe, params: Params, trades: Sequence[Trade]) -> None:
        logic = recipe.model_dump(mode="json", exclude={"id", "name", "description", "params"})
        self.registry.append({
            "type": "trial", "strategy": recipe.id, "config": digest({"logic": logic, "params": params}),
            "params": params, "sharpe": metrics.trade_sharpe(net(trades)), "trades": len(trades),
            "expectancy": metrics.expectancy(net(trades)), "fingerprint": self.fingerprint(recipe),
        })

    # ── Embudo ──────────────────────────────────────────────────────────────
    def run(self, recipes: Sequence[schema.Recipe]) -> list[Result]:
        # Primero se prueban todas hasta F4: F5 deflacta con el total de intentos registrados
        results = [Result(r.id, r) for r in recipes]
        plans: dict[str, dict[str, SignalPlan]] = {}
        for result in results:
            plans[result.id] = self.plans(result.recipe)
            self._early_gates(result, plans[result.id])
        for result in results:
            if result.died_at is None:
                self._late_gates(result, plans[result.id])
        for result in results:
            self.registry.append({
                "type": "result", "strategy": result.id, "died_at": result.died_at,
                "gates": {g.id: g.passed for g in result.gates}, "fingerprint": self.fingerprint(result.recipe),
            })
        return results

    def _early_gates(self, result: Result, plans: dict[str, SignalPlan]) -> None:
        recipe, config = result.recipe, self.config
        train = self.run_partition(plans, "train", self.costs)
        validation = self.run_partition(plans, "validation", self.costs)
        seen = train + validation
        self.record_trial(recipe, base_params(recipe), seen)

        problems = self.validity(recipe, plans)
        if not result.add("F0", not problems, problems or "Receta válida, sin mirar al futuro y motores iguales",
                          params=len(recipe.params)):
            return

        r = net(train)
        expectancy, factor = metrics.expectancy(r), metrics.profit_factor(r)
        ok = len(r) >= config.f1.min_trades and expectancy > 0 and factor >= config.f1.min_profit_factor
        if not result.add(
            "F1", ok, f"{len(r)} operaciones, esperanza {pct(expectancy)}, factor de beneficio {num(factor)}",
            trades=len(r), expectancy=expectancy, profit_factor=factor,
            gross_expectancy=metrics.expectancy([t.gross_return for t in train]),
        ):
            return

        r = net(validation)
        positive = self.positive_windows(validation)
        ok = (metrics.expectancy(r) > 0 and positive >= config.f2.min_positive_windows
              and len(r) >= config.f2.min_trades)
        if not result.add(
            "F2", ok, f"{len(r)} operaciones, esperanza {pct(metrics.expectancy(r))}, "
                      f"{positive * 100:.0f} % de ventanas positivas",
            trades=len(r), expectancy=metrics.expectancy(r), positive_windows=positive,
        ):
            return

        r = net(self.seen(plans, self.stressed))
        if not result.add("F3", metrics.expectancy(r) > 0,
                          f"Con costes x{num(config.f3.cost_factor, 0)} y sin gratuitas: esperanza {pct(metrics.expectancy(r))}",
                          expectancy=metrics.expectancy(r)):
            return

        outcomes = []
        for params in variants(recipe):
            trades = self.seen(self.plans(recipe, params))
            self.record_trial(recipe, base_params(recipe) | params, trades)
            outcomes.append(metrics.expectancy(net(trades)) > 0)
        share = float(np.mean(outcomes)) if outcomes else 1.0
        result.add("F4", share >= config.f4.min_positive_variants,
                   f"{sum(outcomes)} de {len(outcomes)} variantes ±20 % positivas", positive_variants=share,
                   variants=len(outcomes))

    def _late_gates(self, result: Result, plans: dict[str, SignalPlan]) -> None:
        recipe, config = result.recipe, self.config
        groups: list[tuple[Bars, tuple[int, int], list[Trade]]] = []
        for symbol, plan in plans.items():
            bars = self.universe[symbol]
            for name in ("train", "validation"):
                start, end = self.partitions.indices(bars, name)
                groups.append((bars, (start, end), engine.run(bars, plan, self.costs[bars.kind], start=start, end=end)))
        p = luck.random_entry_p_value(groups, self.costs, simulations=config.f5.simulations, seed=config.f5.seed)
        trials = self.registry.trial_sharpes()
        dsr = luck.deflated_sharpe(net([t for g in groups for t in g[2]]), trials)
        if not result.add("F5", p < config.f5.max_p and dsr >= config.f5.min_dsr,
                          f"p = {num(p, 3)} frente al azar; Sharpe deflactado {num(dsr)} con {len(trials)} pruebas",
                          p_value=p, deflated_sharpe=dsr, trials=len(trials)):
            return

        previous = self.registry.holdout_result(recipe.id)
        if previous is None:
            if self.registry.holdout_claimed(recipe.id):
                result.add("F6", False, "La reserva final ya se gastó sin dejar resultado")
                return
            self.registry.claim_holdout(recipe.id, self.fingerprint(recipe))
            validation = self.run_partition(plans, "validation", self.costs)
            holdout = self.run_partition(plans, "holdout", self.costs)
            val_dd = metrics.max_drawdown(self.curve(validation, *self.span("validation")).equity)
            hold_dd = metrics.max_drawdown(self.curve(holdout, *self.span("holdout")).equity)
            expectancy = metrics.expectancy(net(holdout))
            previous = {
                "passed": bool(expectancy > 0 and hold_dd <= config.f6.max_drawdown_ratio * val_dd),
                "trades": len(holdout), "expectancy": expectancy, "drawdown": hold_dd, "validation_drawdown": val_dd,
            }
            self.registry.append({"type": "holdout_result", "strategy": recipe.id, "result": previous})
        detail = (f"{previous['trades']} operaciones, esperanza {pct(previous['expectancy'])}, caída "
                  f"{pct(previous['drawdown'])} (validación {pct(previous['validation_drawdown'])})")
        if not result.add("F6", previous["passed"], detail,
                          **{k: v for k, v in previous.items() if k != "passed"}):
            return

        since = self.span("validation")[0]
        unseen = self.run_partition(plans, "validation", self.costs) + self.run_partition(plans, "holdout", self.costs)
        mine = metrics.return_over_drawdown(self.curve(unseen, since).equity)
        theirs = metrics.return_over_drawdown(self.buy_and_hold(self.symbols(recipe), since)[1])
        result.add("F7", mine > theirs, f"Rentabilidad/caída {num(mine)} frente a {num(theirs)} de comprar y mantener",
                   strategy=mine, benchmark=theirs)

    # ── Apoyo ───────────────────────────────────────────────────────────────
    def span(self, name: parts.Name) -> tuple[str, str]:
        days: list[str] = []
        for bars in self.universe.values():
            start, end = self.partitions.indices(bars, name)
            if end > start:
                days += [f"{bars.frame.index[start]:%Y-%m-%d}", f"{bars.frame.index[end - 1]:%Y-%m-%d}"]
        return min(days), max(days)

    def positive_windows(self, trades: Sequence[Trade]) -> float:
        first, last = (np.datetime64(d) for d in self.span("validation"))
        edges = first + (np.arange(self.config.partitions.windows + 1)
                         * ((last - first).astype(int) + 1) // self.config.partitions.windows)
        good = 0
        for low, high in itertools.pairwise(edges):
            window = [t.net_return for t in trades if low <= np.datetime64(t.entry_date) < high]
            good += bool(window) and metrics.expectancy(window) > 0
        return good / self.config.partitions.windows

    def buy_and_hold(self, symbols: Sequence[str], start: str, end: str | None = None) -> tuple[list[str], Array]:
        """Mismo dinero en cada símbolo desde el primer día; el que aún no cotiza espera en efectivo."""
        import pandas as pd

        frame = pd.DataFrame({s: self.universe[s].frame["close"] for s in symbols}).sort_index()
        frame = frame[frame.index >= pd.Timestamp(start)]
        if end is not None:
            frame = frame[frame.index <= pd.Timestamp(end)]
        filled = frame.ffill()
        base = filled.apply(lambda column: column.dropna().iloc[0] if column.notna().any() else np.nan)
        equity = (filled / base).fillna(1.0).mean(axis=1)
        return [f"{d:%Y-%m-%d}" for d in filled.index], equity.to_numpy()

    def validity(self, recipe: schema.Recipe, plans: dict[str, SignalPlan]) -> str:
        """Cadena vacía si la receta pasa; si no, el motivo."""
        if len(recipe.params) > schema.MAX_PARAMS:
            return "Demasiados parámetros"
        for symbol, plan in plans.items():
            bars = self.universe[symbol]
            for share in FUTURE_CUTS:
                cut = int(len(bars) * share)
                short = compile_recipe(recipe, Bars(symbol, bars.currency, bars.kind, bars.frame.iloc[:cut]))
                if not np.array_equal(short.entry, plan.entry[:cut]):
                    return f"Mira al futuro en {symbol}"
            costs = self.costs[bars.kind]
            a, b = engine.run(bars, plan, costs), reference.run(bars, plan, costs)
            same = len(a) == len(b) and all(
                (x.entry_index, x.exit_index, x.reason) == (y.entry_index, y.exit_index, y.reason)
                and abs(x.net_return - y.net_return) < 1e-9
                for x, y in zip(a, b, strict=True)
            )
            if not same:
                return f"Los motores A y B no coinciden en {symbol}"
        return ""
