"""Modelo de costes por lado y asignación de las operaciones gratuitas del plan."""

import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from centinela.backtest.types import Trade
from centinela.data.bars import Kind
from centinela.paths import CONFIG


@dataclass(frozen=True)
class CostModel:
    commission_pct: float = 0.0
    min_commission: float = 0.0
    half_spread_pct: float = 0.0
    slippage_pct: float = 0.0
    fx_weekend_pct: float = 0.0
    reference_notional: float = 400.0
    free_orders_per_month: int = 0

    @property
    def price_penalty(self) -> float:
        """Cuánto empeora el precio de ejecución en cada lado."""
        return self.half_spread_pct + self.slippage_pct

    @property
    def commission_rate(self) -> float:
        return max(self.commission_pct, self.min_commission / self.reference_notional)

    def fx_rate(self, day: np.datetime64) -> float:
        # 1970-01-01 fue jueves: (días + 3) % 7 da 0 para el lunes
        weekday = (int(day.astype("datetime64[D]").astype(int)) + 3) % 7
        return self.fx_weekend_pct if weekday >= 5 else 0.0

    def fee_rate(self, day: np.datetime64) -> float:
        return self.commission_rate + self.fx_rate(day)

    def stressed(self, factor: float = 2.0) -> "CostModel":
        """Costes multiplicados y sin ninguna operación gratuita (filtro F3)."""
        return replace(
            self,
            commission_pct=self.commission_pct * factor, min_commission=self.min_commission * factor,
            half_spread_pct=self.half_spread_pct * factor, slippage_pct=self.slippage_pct * factor,
            fx_weekend_pct=self.fx_weekend_pct * factor, free_orders_per_month=0,
        )


NO_COSTS = CostModel()
Costs = dict[Kind, CostModel]


def load(path: Path = CONFIG / "costs.toml") -> Costs:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    notional = float(data["reference_notional"])
    return {
        "equity": CostModel(reference_notional=notional, **data["equity"]),
        "crypto": CostModel(reference_notional=notional, **data["crypto"]),
    }


def apply_free_orders(trades: list[Trade], costs: Costs) -> list[Trade]:
    """Quita la comisión a las primeras órdenes de cada mes (compra y venta cuentan una cada una).

    Devuelve las operaciones ordenadas por fecha de entrada.
    """
    orders = sorted(
        [(t.entry_date, t.symbol, i, 0) for i, t in enumerate(trades)]
        + [(t.exit_date, t.symbol, i, 1) for i, t in enumerate(trades)]
    )
    used: dict[tuple[str, str], int] = {}
    free: set[tuple[int, int]] = set()
    for day, _symbol, index, side in orders:
        kind = trades[index].kind
        limit = costs[kind].free_orders_per_month
        key = (kind, day[:7])
        if used.get(key, 0) < limit:
            free.add((index, side))
            used[key] = used.get(key, 0) + 1

    out: list[Trade] = []
    for index, trade in enumerate(trades):
        model = costs[trade.kind]
        value = 1.0 + trade.net_return
        if (index, 0) in free:
            fee = model.fee_rate(np.datetime64(trade.entry_date))
            fx = model.fx_rate(np.datetime64(trade.entry_date))
            value *= (1 + fee) / (1 + fx)
        if (index, 1) in free:
            fee = model.fee_rate(np.datetime64(trade.exit_date))
            fx = model.fx_rate(np.datetime64(trade.exit_date))
            value *= (1 - fx) / (1 - fee)
        net = value - 1.0
        risk = (trade.entry_price - trade.stop_price) / trade.entry_price
        out.append(replace(trade, net_return=net, r_multiple=net / risk))
    return sorted(out, key=lambda t: (t.entry_date, t.symbol))
