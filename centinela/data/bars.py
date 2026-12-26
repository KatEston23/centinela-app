"""Velas: el tipo común de datos de mercado."""

from dataclasses import dataclass
from typing import Literal

import pandas as pd

Kind = Literal["equity", "crypto"]
COLUMNS = ("open", "high", "low", "close", "volume")


class DataError(Exception):
    """Datos ausentes, rotos o no fiables. Nunca se devuelven datos a medias en silencio."""


@dataclass(frozen=True)
class Bars:
    """Velas de un símbolo. El índice es la fecha de la sesión en la zona del mercado (sin zona)."""

    symbol: str
    currency: str
    kind: Kind
    frame: pd.DataFrame
    dropped_rows: int = 0

    def __len__(self) -> int:
        return len(self.frame)


def periods_per_year(kind: Kind) -> int:
    return 365 if kind == "crypto" else 252
