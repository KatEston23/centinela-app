"""Fondos del Robo-Advisor de Revolut y su símbolo en Yahoo (port de `engine/robot.mjs`)."""

from collections.abc import Sequence

from centinela.portfolio.revolut_csv import LedgerRow

ROBO_MAP = {
    "LYTR": "LYTR.DE", "LYP6": "LYP6.DE", "EMBH": "EMBHI.MI", "XDWI": "XDWI.DE", "LKOR": "LKOR.DE",
    "QDV7": "QDV7.MU", "UBUD": "UBUD.DE", "LYMS": "LYMS.DE", "AEHY": "AEHY.DE", "TRDE": "TRDE.DE",
    "PRAR": "PRAR.DE", "PRAJ": "PRAJ.DE", "79U0": "79U0.DU", "PRAC": "PRAC.DE", "LEMA": "LEMA.DE",
    "CEMM": "CEMM.DE", "WELK": "WELK.DE", "LYP5": "LYP5.DE", "EMXC": "EMXC.DE",
}


def is_robot(rows: Sequence[LedgerRow]) -> bool:
    """¿Es un extracto del Robo-Advisor? La mayoría de sus tickers son fondos del robot."""
    tickers = {r.t for r in rows if r.t}
    return bool(tickers) and sum(t in ROBO_MAP for t in tickers) / len(tickers) >= 0.5
