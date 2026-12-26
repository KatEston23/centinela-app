"""Estado de la v2 mientras la v1 sigue siendo la fuente: v1 recién migrada más lo que solo sabe la v2."""

from centinela.portfolio.holdings import holdings_from_ledger
from centinela.portfolio.revolut_csv import rows_from_dicts
from centinela.state.schema import Ledger, State

ONLY_V2 = ("equity_history", "pnl", "drive", "signal_choices", "push")


def _size(ledger: Ledger | None) -> tuple[int, str]:
    if ledger is None:
        return 0, ""
    return len(ledger.rows), max((r.d for r in ledger.rows), default="")


def compose(current: State, previous: State | None) -> State:
    if previous is None:
        return current
    update = {name: getattr(previous, name) for name in ONLY_V2}
    for name in ("ledger", "robot_ledger"):
        ours, theirs = getattr(previous, name), getattr(current, name)
        # La v2 puede haber traído de Drive un extracto más completo que el de la v1
        if _size(ours) > _size(theirs):
            update[name] = ours
    return current.model_copy(update=update)


def _positions(state: State) -> dict[str, float]:
    if state.ledger is None:
        return {}
    rows = rows_from_dicts(r.model_dump() for r in state.ledger.rows)
    return {h.symbol: round(h.qty, 8) for h in holdings_from_ledger(rows, state.ticker_map)}


def compare(v1: State, v2: State) -> list[str]:
    """Diferencias en palabras, sin cifras ni símbolos: los registros de Actions son públicos."""
    differences: list[str] = []
    if v1.movement_count() != v2.movement_count():
        differences.append("el número de movimientos de v1 y v2 no coincide")
    if _positions(v1) != _positions(v2):
        differences.append("las posiciones de v1 y v2 no coinciden")
    if len((v1.crypto or {}).get("assets") or []) != len((v2.crypto or {}).get("assets") or []):
        differences.append("los activos de Revolut X de v1 y v2 no coinciden")
    return differences
