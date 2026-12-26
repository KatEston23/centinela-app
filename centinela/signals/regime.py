"""Régimen del mercado: tendencia del índice (o de bitcoin) frente a sus medias."""

from dataclasses import dataclass

import numpy as np

from centinela.data.bars import Bars
from centinela.indicators import core as ind


@dataclass(frozen=True)
class Regime:
    state: str  # alcista | mixto | bajista | sin datos
    detail: str


def trend_regime(bars: Bars) -> Regime:
    close = bars.frame["close"].to_numpy()
    fast, slow = ind.sma(close, 50), ind.sma(close, 200)
    if len(close) < 200 or not np.isfinite(slow[-1]):
        return Regime("sin datos", "faltan 200 velas")
    above, stacked = close[-1] > slow[-1], fast[-1] > slow[-1]
    if above and stacked:
        return Regime("alcista", f"{bars.symbol} sobre sus medias de 50 y 200")
    if not above and not stacked:
        return Regime("bajista", f"{bars.symbol} bajo su media de 200")
    return Regime("mixto", f"{bars.symbol} entre sus medias")
