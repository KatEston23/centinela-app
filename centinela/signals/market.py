"""Documento público del mercado: régimen, candidatas, agenda y avisos. Nada personal."""

import json
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from centinela.backtest.costs import Costs
from centinela.data.bars import Bars
from centinela.risk.limits import Limits
from centinela.signals import alerts, regime, scanner

CHART_BARS = 90


def read_optional(path: Path) -> dict[str, Any]:
    """Los ficheros de la v1 son opcionales: si faltan o están rotos se sigue sin ellos."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def chart(bars: Bars, count: int = CHART_BARS) -> list[dict[str, Any]]:
    frame = bars.frame.tail(count)
    values = frame[["open", "high", "low", "close"]].to_numpy()
    return [
        {"time": f"{day:%Y-%m-%d}", "open": round(float(o), 6), "high": round(float(h), 6),
         "low": round(float(low), 6), "close": round(float(c), 6)}
        for day, (o, h, low, c) in zip(frame.index, values, strict=True)
    ]


def build(
    universe: dict[str, Bars], *, limits: Limits, costs: Costs, ai_folder: Path, warnings: dict[str, list[str]],
    today: str,
) -> dict[str, Any]:
    notes_doc = read_optional(ai_folder / "notes.json")
    notes = notes_doc.get("notes") or {}
    market = notes_doc.get("market") or {}
    candidates = scanner.scan(
        universe, limits=limits, notes=notes, costs={str(k): v for k, v in costs.items()}
    )
    crypto = read_optional(ai_folder / "crypto-regime.json")
    regimes: dict[str, Any] = {}
    for key, symbol in (("equity", "SPY"), ("crypto", "BTC-EUR")):
        if symbol in universe:
            regimes[key] = asdict(regime.trend_regime(universe[symbol]))
    if crypto:
        regimes["crypto_health"] = {"score": crypto.get("score"), "zone": crypto.get("zone"), "at": crypto.get("at")}
    last = max(f"{b.frame.index[-1]:%Y-%m-%d}" for b in universe.values())
    found = alerts.price_alerts(universe, {})
    if stale := alerts.stale_alert(last, today=today):
        found.insert(0, stale)
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "data_date": last,
        "regime": regimes,
        "candidates": [asdict(c) | {"bars": chart(universe[c.symbol])} for c in candidates],
        "scanned": len(universe),
        "alerts": [asdict(a) for a in found],
        "agenda": sorted((e for e in market.get("catalysts") or [] if str(e.get("d", "")) >= today),
                         key=lambda e: str(e["d"])),
        "news": {"at": notes_doc.get("at"), "summary": market.get("summary")},
        "data_warnings": warnings,
    }


def review_charts(universe: dict[str, Bars], signals: Sequence[Any]) -> dict[str, list[dict[str, Any]]]:
    """Velas alrededor de cada señal reciente, para revisarla una a una."""
    out: dict[str, list[dict[str, Any]]] = {}
    for signal in signals:
        bars = universe.get(signal.symbol)
        if bars is None:
            continue
        days = [f"{d:%Y-%m-%d}" for d in bars.frame.index]
        if signal.entry_date not in days:
            continue
        start = max(days.index(signal.entry_date) - 20, 0)
        end = days.index(signal.exit_date) + 6 if signal.exit_date in days else len(days)
        window = Bars(bars.symbol, bars.currency, bars.kind, bars.frame.iloc[start:end])
        out[signal.id] = chart(window, len(window))
    return out
