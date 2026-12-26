"""Datos de demostración: símbolos y precios inventados, pasados por el mismo código que los reales."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from centinela.backtest import costs as cost_config
from centinela.data.bars import Bars, Kind
from centinela.lab import gates
from centinela.risk import limits as risk_limits
from centinela.signals import market, regime
from centinela.state import build, crypto, migrate_v1
from centinela.strategy import schema
from centinela.tracking import publish as tracking_publish
from centinela.tracking import signals_log

END = "2026-12-24"
TODAY = date(2026, 12, 25)
STAMP = "2026-12-25T06:00:00+00:00"
DEMO_KEY = "DEMO-CLAVE-1234"  # solo protege datos inventados (pruebas automáticas)
STRATEGY = "donchian_20"
DEMO_PUSH_KEY = "BGsX0fLhLEJH-Lzm5WOkQPJ3A32BLeszoPShOUXYmMKWT-NC4v4af5uO5-tKfA-eFivOM1drMV7Oy7ZAaDe_UfU"
SPECS: tuple[tuple[str, Kind, str, float, float, int], ...] = (
    # símbolo, tipo, divisa, deriva diaria, volatilidad, semilla
    ("ACME", "equity", "USD", 0.0016, 0.015, 3), ("GLOBEX", "equity", "USD", 0.0012, 0.018, 11),
    ("INITECH", "equity", "EUR", 0.0009, 0.012, 5), ("UMBRA", "equity", "USD", -0.0008, 0.022, 9),
    ("HOOLI", "equity", "USD", 0.0014, 0.02, 21), ("VEHEMENT", "equity", "EUR", 0.0004, 0.016, 8),
    ("STARK", "equity", "USD", 0.0018, 0.024, 4), ("WONKA", "equity", "USD", 0.0007, 0.014, 17),
    ("CYBERDYNE", "equity", "USD", 0.0011, 0.019, 29), ("TYRELL", "equity", "USD", -0.0002, 0.021, 13),
    ("SOYLENT", "equity", "EUR", 0.001, 0.017, 31), ("OSCORP", "equity", "USD", 0.0013, 0.018, 37),
    ("KOINA-EUR", "crypto", "EUR", 0.0012, 0.035, 2), ("KOINB-EUR", "crypto", "EUR", -0.0005, 0.045, 6),
)


def series(symbol: str, kind: Kind, currency: str, drift: float, vol: float, seed: int, count: int = 520) -> Bars:
    rng = np.random.default_rng(seed)
    index = pd.date_range(end=END, periods=count, freq="D" if kind == "crypto" else "B", name="date")
    close = np.round(80 * np.exp(np.cumsum(rng.normal(drift, vol, count))), 4)
    opens = np.round(np.concatenate(([80.0], close[:-1])) * np.exp(rng.normal(0, vol / 4, count)), 4)
    high = np.round(np.maximum(opens, close) * np.exp(np.abs(rng.normal(0, vol / 2, count))), 4)
    low = np.round(np.minimum(opens, close) * np.exp(-np.abs(rng.normal(0, vol / 2, count))), 4)
    volume = np.round(np.exp(rng.normal(14, 0.3, count)))
    frame = pd.DataFrame({"open": opens, "high": high, "low": low, "close": close, "volume": volume}, index=index)
    return Bars(symbol, currency, kind, frame)


def universe() -> dict[str, Bars]:
    return {s[0]: series(*s) for s in SPECS}


def _ledger_row(day: str, ticker: str, kind: str, qty: float | None, price: float | None, total: float,
                currency: str) -> dict[str, Any]:
    return {"d": f"{day}T14:30:00.000Z", "t": ticker, "k": kind, "q": qty, "p": price, "tot": total,
            "cur": currency, "fx": 1.08 if currency == "USD" else 1.0}


def _state(book: signals_log.Book) -> dict[str, Any]:
    """Cartera inventada: una compra que encaja con una señal y otra que queda ambigua."""
    equity = [s for s in [*book.closed, *book.open] if not s.symbol.endswith("-EUR")]
    linked, doubtful = equity[-1], next(s for s in reversed(equity) if s.symbol != equity[-1].symbol)
    rows = [_ledger_row("2025-09-01", "ACME", "buy", 3, 92.5, 277.5, "USD"),
            _ledger_row("2025-10-14", "INITECH", "buy", 4, 88.0, 352.0, "EUR"),
            _ledger_row("2026-03-02", "UMBRA", "buy", 2, 61.0, 122.0, "USD"),
            _ledger_row("2026-04-07", "GLOBEX", "buy", 2, 80.0, 161.0, "USD"),
            _ledger_row("2026-06-09", "GLOBEX", "sell", 2, 91.0, 181.0, "USD"),
            _ledger_row(linked.entry_date, linked.symbol, "buy", 1.5, round(linked.entry * 1.002, 2),
                        round(1.5 * linked.entry, 2), "USD")]
    second = f"{pd.Timestamp(doubtful.entry_date) + pd.offsets.BDay(1):%Y-%m-%d}"
    for day in (doubtful.entry_date, second):
        rows.append(_ledger_row(day, doubtful.symbol, "buy", 0.5, round(doubtful.entry, 2),
                                round(0.5 * doubtful.entry, 2), "USD"))
    return {
        "at": STAMP,
        "ledger": {"rows": sorted(rows, key=lambda r: str(r["d"])), "importedAt": STAMP,
                   "driveModifiedTime": "2026-12-20T09:00:00Z"},
        "robot": {"ledger": {"rows": [
            _ledger_row("2025-06-02", "", "cash", None, None, 600, "EUR"),
            _ledger_row("2025-06-03", "WORLDX", "buy", 4, 100, 400, "EUR"),
            _ledger_row("2025-06-03", "BONDX", "buy", 3, 50, 150, "EUR"),
        ]}},
        "crypto": {"configured": True, "at": STAMP, "assets": [{"asset": "KOINA", "qty": 1.2, "avgEur": 110.0}]},
        "watch": [{"symbol": "HOOLI"}],
        # clave pública de ejemplo (un punto válido de la curva); no hay privada en ninguna parte
        "push": {"key": DEMO_PUSH_KEY, "subs": []},
    }


def generate() -> dict[str, Any]:
    bars = universe()
    limits, costs, config = risk_limits.load(), cost_config.load(), gates.load()
    recipes = schema.load_all(Path(__file__).resolve().parents[1] / "strategies")
    followed = [r for r in recipes if r.id == STRATEGY]

    book = signals_log.Book(since=f"{pd.Timestamp(END) - pd.offsets.BDay(240):%Y-%m-%d}")
    signals_log.update(book, followed, bars, costs)
    lab_report = {
        "survivors": [STRATEGY],
        "strategies": [{"id": STRATEGY, "name": "Ruptura de 20 días (demostración)",
                        "trades_sample": [{"r": s.r} for s in book.closed]}],
    }
    tracking = tracking_publish.document(book, recipes, bars, config, lab_report, today=TODAY)

    scanned = market.build(bars, limits=limits, costs=costs, ai_folder=Path("/nonexistent"), warnings={},
                           today=TODAY.isoformat())
    scanned["generated_at"] = STAMP
    scanned["regime"] = {"equity": regime.trend_regime(bars["ACME"]).__dict__ | {"detail": "índice de demostración"},
                         "crypto": regime.trend_regime(bars["KOINB-EUR"]).__dict__}
    scanned["agenda"] = [{"d": "2027-01-13", "e": "Dato de inflación (ejemplo)", "imp": "alto"},
                         {"d": "2027-01-27", "e": "Decisión de tipos (ejemplo)", "imp": "medio"}]

    state = migrate_v1.migrate(_state(book))
    prices = {s: build.Quote(float(b.frame["close"].iloc[-1]), b.currency, b.kind) for s, b in bars.items()}
    prices["WORLDX"] = build.Quote(112.0, "EUR", "equity")
    prices["BONDX"] = build.Quote(49.0, "EUR", "equity")
    signals = [*book.open, *book.closed]
    valued = build.value(state, prices, {"USD": 1.08}, limits=limits, today=END, signals=signals)
    state = state.model_copy(update={"portfolio": valued, "equity_history": valued["equity_history"], "at": STAMP})
    return {"state": state.model_dump(mode="json"), "market": scanned, "tracking": tracking}


def write(public: Path, fixtures: Path | None = None) -> None:
    documents = generate()
    public.mkdir(parents=True, exist_ok=True)
    for name, value in documents.items():
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        (public / f"{name}.json").write_text(text + "\n", encoding="utf-8")
    if fixtures is not None:
        fixtures.mkdir(parents=True, exist_ok=True)
        envelope = crypto.encrypt(documents["state"], DEMO_KEY)
        (fixtures / "data.enc.json").write_text(json.dumps(envelope) + "\n", encoding="utf-8")
