"""Control de calidad. Los errores excluyen el símbolo; los avisos se publican junto al resultado."""

from dataclasses import dataclass
from typing import Literal

import numpy as np

from centinela.data.bars import Bars, DataError

Severity = Literal["warning", "error"]
SPLIT_RATIOS = (2, 3, 4, 5, 8, 10, 20)
SPLIT_MATCH = 0.03
OHLC_MINOR = 0.01  # incoherencias menores de Yahoo: aviso, no error


@dataclass(frozen=True)
class Issue:
    code: str
    severity: Severity
    detail: str


def check(bars: Bars) -> list[Issue]:
    frame = bars.frame
    issues: list[Issue] = []
    if bars.dropped_rows:
        issues.append(Issue("null_rows", "warning", f"{bars.dropped_rows} velas vacías descartadas"))

    duplicated = frame.index.duplicated()
    if duplicated.any():
        issues.append(Issue("duplicate", "error", f"fecha repetida {frame.index[duplicated][0]:%F}"))
    if not frame.index.is_monotonic_increasing:
        issues.append(Issue("unsorted", "error", "fechas desordenadas"))

    o, h, low, c = (frame[x].to_numpy() for x in ("open", "high", "low", "close"))
    prices = np.column_stack([o, h, low, c])
    broken = ~np.isfinite(prices).all(axis=1) | (prices <= 0).any(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        excess = np.maximum.reduce([np.maximum(o, c) / h - 1, 1 - np.minimum(o, c) / low, low / h - 1])
    broken |= excess > OHLC_MINOR
    if broken.any():
        issues.append(Issue("impossible_ohlc", "error", f"vela imposible el {frame.index[broken][0]:%F}"))
    elif (excess > 1e-9).any():
        issues.append(Issue("impossible_ohlc", "warning", f"{int((excess > 1e-9).sum())} velas algo incoherentes"))

    issues.extend(_gaps(bars))
    issues.extend(_split_jumps(bars))
    return issues


def _gaps(bars: Bars) -> list[Issue]:
    days = bars.frame.index.to_numpy().astype("datetime64[D]")
    if len(days) < 2:
        return []
    if bars.kind == "crypto":
        missing = (days[1:] - days[:-1]).astype(int) - 1
        warn_from, error_from = 1, 8
    else:
        # Días hábiles que faltan; los festivos sueltos son normales
        missing = np.busday_count(days[:-1], days[1:]) - 1
        warn_from, error_from = 3, 11
    worst = int(missing.max())
    if worst < warn_from:
        return []
    where = days[int(missing.argmax())]
    severity: Severity = "error" if worst >= error_from else "warning"
    return [Issue("gap", severity, f"faltan {worst} días tras {where}")]


def _split_jumps(bars: Bars) -> list[Issue]:
    o = bars.frame["open"].to_numpy()
    c = bars.frame["close"].to_numpy()
    for i in range(1, len(c)):
        ratio = c[i - 1] / o[i] if o[i] > 0 else 1.0
        size = ratio if ratio >= 1 else 1 / ratio if ratio > 0 else 1.0
        if any(abs(size / r - 1) < SPLIT_MATCH for r in SPLIT_RATIOS):
            # La cripto no hace splits: un salto así es un aviso
            severity: Severity = "warning" if bars.kind == "crypto" else "error"
            return [Issue("split_jump", severity, f"salto x{size:.2f} el {bars.frame.index[i]:%F}")]
    return []


def require_usable(bars: Bars) -> list[Issue]:
    issues = check(bars)
    errors = [i for i in issues if i.severity == "error"]
    if errors:
        raise DataError(f"{bars.symbol}: " + "; ".join(f"{i.code} ({i.detail})" for i in errors))
    return issues
