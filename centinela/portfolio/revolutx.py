"""Revolut X con la CLI oficial, **solo lectura**. Port de `engine/revx.mjs`.

La única puerta a la CLI es `run_revx`, y solo deja pasar tres órdenes de consulta.
"""

import json
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from centinela.portfolio.revolut_csv import iso

ALLOWED = frozenset({("account", "balances"), ("market", "tickers"), ("transaction", "list")})
FIAT = frozenset({"EUR", "USD", "GBP"})

Runner = Callable[[list[str]], str]
EurRate = Callable[[str, int], float | None]  # euros por 1 unidad, en un día (días desde 1970)


class ForbiddenCommandError(Exception):
    pass


def _subprocess_runner(command: list[str]) -> str:
    return subprocess.run(command, capture_output=True, text=True, timeout=90, check=True).stdout


def run_revx(args: Sequence[str], *, runner: Runner | None = None) -> str:
    runner = runner or _subprocess_runner
    if len(args) < 2 or (args[0], args[1]) not in ALLOWED:
        raise ForbiddenCommandError(f"orden no permitida: {' '.join(args[:2]) or '(vacía)'}")
    return runner(["revx", *args])


def _number(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _millis(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp() * 1000


@dataclass
class CostBasis:
    qty: float = 0.0
    cost: float = 0.0
    estimated: bool = False
    reward_qty: float = 0.0
    reward_eur: float = 0.0
    buys: int = 0
    lots: list[tuple[str, float]] = field(default_factory=list)


def cost_basis(asset: str, transactions: Sequence[dict[str, Any]], *, eur_rate: EurRate) -> CostBasis:
    """Coste medio en EUR de un activo a partir de su historial completo."""
    out = CostBasis()
    rows = sorted((t for t in transactions if t.get("status") == "completed"), key=lambda t: _millis(t["created_date"]))
    for t in rows:
        millis = _millis(t["created_date"])
        day, stamp = int(millis // 86_400_000), iso(datetime.fromtimestamp(millis / 1000, tz=UTC))
        source, destination, kind = t.get("source") or {}, t.get("destination") or {}, t.get("type")
        incoming = str(destination.get("currency", "")).upper() == asset
        outgoing = str(source.get("currency", "")).upper() == asset
        if kind in ("stake", "un_stake"):
            continue  # sigue siendo suyo: el saldo lo incluye
        if incoming and kind in ("buy", "sell"):
            qty, paid = _number(destination.get("amount")), _number(source.get("amount"))
            rate = eur_rate(str(source.get("currency", "")).upper(), day) if source else None
            cost = None if rate is None else paid * rate
            if cost is None:
                price = eur_rate(asset, day)
                cost, out.estimated = (0.0 if price is None else qty * price), True
            out.qty += qty
            out.cost += cost
            out.buys += 1
            out.lots.append((stamp, qty))
        elif incoming and kind == "receive":
            qty, price = _number(destination.get("amount")), eur_rate(asset, day)
            out.qty += qty
            out.cost += 0.0 if price is None else qty * price
            out.estimated = True
            out.lots.append((stamp, qty))
        elif incoming and kind == "reward":
            qty, price = _number(destination.get("amount")), eur_rate(asset, day)
            out.qty += qty
            out.reward_qty += qty
            out.reward_eur += 0.0 if price is None else qty * price
            out.lots.append((stamp, qty))
        elif outgoing and kind in ("sell", "buy", "send") and out.qty > 0:
            removed = min(out.qty, _number(source.get("amount")))
            out.cost -= out.cost * (removed / out.qty)
            out.qty -= removed
            out.lots.append((stamp, -removed))
    return out


def _rows(payload: Any, key: str) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return payload
    return list(payload.get(key) or payload.get("data") or [])


def sync(
    previous: dict[str, Any] | None, *, eur_rate: EurRate, now_iso: str, runner: Runner | None = None
) -> dict[str, Any]:
    """Bloque `crypto` del estado. Si la CLI falla se conserva el anterior, marcado como desfasado."""
    try:
        balances = _rows(json.loads(run_revx(["account", "balances", "--json"], runner=runner)), "balances")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        message = " ".join(str(error).split())[:300]
        if previous and previous.get("assets") is not None:
            return {**previous, "stale": True, "last_error": message, "failed_at": now_iso,
                    "failures": int(previous.get("failures", 0)) + 1}
        return {"configured": False, "at": now_iso, "error": message}

    assets: list[dict[str, Any]] = []
    for b in balances:
        total = _number(b.get("total", _number(b.get("available")) + _number(b.get("reserved"))))
        qty = total + _number(b.get("staked"))
        name = str(b.get("currency") or b.get("asset") or "").upper()
        if name and qty > 0:
            assets.append({"asset": name, "qty": qty})

    errors: list[str] = []
    for a in assets:
        if a["asset"] in FIAT:
            continue
        try:
            text = run_revx(["transaction", "list", "--currencies", a["asset"], "--start-date", "1825d",
                             "--limit", "5000", "--json"], runner=runner)
            basis = cost_basis(a["asset"], _rows(json.loads(text), "data"), eur_rate=eur_rate)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            errors.append(f"{a['asset']}: {' '.join(str(error).split())[:120]}")
            continue
        a["lots"] = [{"d": d, "q": q} for d, q in basis.lots]
        if basis.qty > 0 and basis.cost > 0:
            average = basis.cost / basis.qty
            a["avgEur"] = round(average, 2)
            a["costEur"] = round(average * a["qty"], 2)
            a["costEstimated"] = basis.estimated
        gap = (a["qty"] - basis.qty) / a["qty"]
        if abs(gap) > 0.005:
            a["qtyGap"] = round(gap, 3)

    try:
        tickers = _rows(json.loads(run_revx(["market", "tickers", "--json"], runner=runner)), "data")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        tickers = []
        errors.append(f"precios: {' '.join(str(error).split())[:120]}")
    live: dict[str, float] = {}
    for t in tickers:
        symbol = str(t.get("symbol", "")).upper().replace("/", "-").replace("_", "-")
        bid, ask = _number(t.get("bid")), _number(t.get("ask"))
        mid = _number(t.get("mid")) or ((bid + ask) / 2 if bid and ask else _number(t.get("last_price")))
        if mid:
            live[symbol] = mid
    for a in assets:
        if price := live.get(f"{a['asset']}-EUR"):
            a["live"] = {"priceEur": price, "pair": f"{a['asset']}-EUR", "at": now_iso}
    return {"configured": True, "at": now_iso, "assets": assets, "errors": errors}
