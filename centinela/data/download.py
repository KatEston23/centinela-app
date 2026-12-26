"""Descarga del universo completo. Si fallan demasiados símbolos, no se calcula nada."""

import time
from collections.abc import Callable, Sequence
from pathlib import Path

import httpx

from centinela.data import cache, quality, yahoo
from centinela.data.bars import Bars, DataError
from centinela.data.universe import Instrument

MAX_FAILED_SHARE = 0.2
PAUSE = 0.5


def download(
    instruments: Sequence[Instrument], *, client: httpx.Client, folder: Path | None = None, span: str = "10y",
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[dict[str, Bars], list[dict[str, str]], dict[str, list[str]]]:
    """Devuelve (velas utilizables, excluidos con motivo, avisos por símbolo)."""
    good: dict[str, Bars] = {}
    excluded: list[dict[str, str]] = []
    warnings: dict[str, list[str]] = {}
    for item in instruments:
        try:
            bars = yahoo.fetch_daily(item.symbol, client=client, span=span, sleep=sleep)
            issues = quality.require_usable(bars)
        except DataError as error:
            excluded.append({"symbol": item.symbol, "reason": str(error).removeprefix(f"{item.symbol}: ")})
        else:
            good[item.symbol] = bars
            if issues:
                warnings[item.symbol] = [f"{i.code}: {i.detail}" for i in issues]
            if folder is not None:
                cache.write(bars, folder)
        sleep(PAUSE)
    if len(excluded) > MAX_FAILED_SHARE * len(instruments):
        first = "; ".join(f"{e['symbol']}: {e['reason']}" for e in excluded[:5])
        raise DataError(f"fallaron {len(excluded)} de {len(instruments)} símbolos ({first})")
    return good, excluded, warnings
