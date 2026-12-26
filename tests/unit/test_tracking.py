import json
import random
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from centinela.backtest import costs as cost_config
from centinela.backtest import engine
from centinela.data.bars import Bars
from centinela.lab import gates
from centinela.portfolio.revolut_csv import LedgerRow
from centinela.strategy import schema
from centinela.strategy.compile import compile_recipe
from centinela.tracking import match_real, review, signals_log
from tests.helpers import random_bars
from tests.random_recipes import random_recipe

COSTS = cost_config.load()
RECIPE = schema.parse({
    "id": "track", "name": "Seguimiento", "description": "t",
    "entry": [{"block": "breakout_high", "n": 10}],
    "exit": {"stop": {"type": "atr", "n": 14, "mult": 2}, "trailing": {"type": "atr", "n": 14, "mult": 3},
             "max_bars": 25},
})


def cut(bars: Bars, n: int) -> Bars:
    return Bars(bars.symbol, bars.currency, bars.kind, bars.frame.iloc[:n])


def follow(bars: Bars, recipe: schema.Recipe, since_index: int, days: list[int]) -> signals_log.Book:
    book = signals_log.Book(since=f"{bars.frame.index[since_index]:%Y-%m-%d}")
    for n in days:
        signals_log.update(book, [recipe], {bars.symbol: cut(bars, n)}, COSTS)
    return book


@pytest.mark.parametrize("seed", range(15))
def test_tracking_matches_engine_a_in_r(seed: int) -> None:
    bars = random_bars(seed, 400)
    recipe = random_recipe(random.Random(seed))
    book = follow(bars, recipe, 100, list(range(101, 401)))
    expected = [t for t in engine.run(bars, compile_recipe(recipe, bars), COSTS["equity"], start=100)
                if t.reason != "end"]
    got = [s for s in book.closed]
    assert [(s.entry_date, s.exit_date, s.reason) for s in got] == [(t.entry_date, t.exit_date, t.reason) for t in expected]
    for signal, trade in zip(got, expected, strict=True):
        assert signal.r == pytest.approx(trade.r_multiple, abs=1e-9)
        assert signal.pct == pytest.approx(trade.net_return, abs=1e-9)


def test_running_twice_the_same_day_changes_nothing() -> None:
    bars = random_bars(4, 300)
    book = follow(bars, RECIPE, 100, [250])
    before = book.to_json()
    events = signals_log.update(book, [RECIPE], {bars.symbol: cut(bars, 250)}, COSTS)
    assert events == [] and book.to_json() == before


def test_missing_days_are_recovered_without_inventing_prices() -> None:
    bars = random_bars(5, 400)
    daily = follow(bars, RECIPE, 100, list(range(101, 401)))
    sparse = follow(bars, RECIPE, 100, [101, 130, 131, 260, 400])
    assert sparse.to_json() == daily.to_json()
    real_days = {f"{d:%Y-%m-%d}" for d in bars.frame.index}
    assert all(s.entry_date in real_days and s.exit_date in real_days for s in sparse.closed)


def test_a_symbol_without_data_is_left_as_it_was() -> None:
    bars = random_bars(6, 300)
    book = follow(bars, RECIPE, 50, [200])
    before = book.to_json()
    signals_log.update(book, [RECIPE], {}, COSTS)
    assert book.to_json() == before


def test_dividend_readjustment_rescales_open_levels() -> None:
    bars = random_bars(8, 400)
    scaled = Bars(bars.symbol, bars.currency, bars.kind,
                  bars.frame.assign(**{c: bars.frame[c] * 0.97 for c in ("open", "high", "low", "close")}))
    plain = follow(bars, RECIPE, 100, list(range(101, 401)))
    mixed = signals_log.Book(since=plain.since)
    for n in range(101, 401):
        source = bars if n < 250 else scaled
        signals_log.update(mixed, [RECIPE], {bars.symbol: cut(source, n)}, COSTS)
    assert [(s.entry_date, s.exit_date, s.reason) for s in mixed.closed] == [
        (s.entry_date, s.exit_date, s.reason) for s in plain.closed]
    for a, b in zip(mixed.closed, plain.closed, strict=True):
        assert a.r == pytest.approx(b.r, abs=1e-6)


def test_public_book_holds_no_personal_data(tmp_path: Path) -> None:
    bars = random_bars(9, 300)
    book = follow(bars, RECIPE, 50, [300])
    path = tmp_path / "signals.json"
    signals_log.save(book, path)
    data = json.loads(path.read_text())
    keys = {k for group in (data["open"], data["closed"]) for row in group for k in row}
    forbidden = {"followed", "real", "quantity", "qty", "amount", "notional", "eur", "equity", "user"}
    assert not keys & forbidden
    assert signals_log.load(path).to_json() == book.to_json()


def signal(sid: str, symbol: str, entry: str, strategy: str = "a") -> signals_log.Signal:
    return signals_log.Signal(id=sid, strategy=strategy, symbol=symbol, signal_date=entry, entry_date=entry,
                              entry=100.0, stop=90.0, target=None, status="open")


def row(day: str, ticker: str, kind: str = "buy", qty: float = 1, price: float = 100) -> LedgerRow:
    return LedgerRow(d=f"{day}T12:00:00.000Z", t=ticker, k=kind, q=qty, p=price, tot=qty * price, cur="USD", fx=None)


def test_real_trade_links_by_symbol_direction_and_date() -> None:
    signals = [signal("s1", "AAA", "2026-03-02")]
    links = match_real.link(signals, [row("2026-03-03", "AAA")], {})
    assert [(x.signal_id, x.entry_price) for x in links.linked] == [("s1", 100)]
    assert links.ambiguous == []
    for miss in (row("2026-03-03", "BBB"), row("2026-03-03", "AAA", kind="sell"), row("2026-03-20", "AAA"),
                 row("2026-02-27", "AAA")):
        assert match_real.link(signals, [miss], {}).linked == []


def test_real_result_in_percent_and_r() -> None:
    signals = [signal("s1", "AAA", "2026-03-02")]
    rows = [row("2026-03-02", "AAA", qty=2), row("2026-03-10", "AAA", kind="sell", qty=2, price=110)]
    (link,) = match_real.link(signals, rows, {}).linked
    assert link.pct == pytest.approx(0.10)
    assert link.r == pytest.approx(1.0)


def test_ambiguous_trades_are_left_unlinked_and_asked() -> None:
    two_signals = [signal("s1", "AAA", "2026-03-02", "a"), signal("s2", "AAA", "2026-03-03", "b")]
    result = match_real.link(two_signals, [row("2026-03-03", "AAA")], {})
    assert result.linked == []
    assert result.ambiguous[0].signal_ids == ["s1", "s2"]
    two_days = match_real.link([signal("s1", "AAA", "2026-03-02")],
                               [row("2026-03-02", "AAA"), row("2026-03-04", "AAA")], {})
    assert two_days.linked == [] and two_days.ambiguous
    chosen = match_real.link(two_signals, [row("2026-03-03", "AAA")], {}, choices={"AAA|2026-03-03": "s2"})
    assert [x.signal_id for x in chosen.linked] == ["s2"]


def test_ticker_map_is_used() -> None:
    result = match_real.link([signal("s1", "TPG0.DE", "2026-03-02")], [row("2026-03-02", "TPG0")], {"TPG0": "TPG0.DE"})
    assert result.linked


def test_f8_never_passes_before_eight_weeks_even_if_winning() -> None:
    config = gates.load().f8
    lab_r = list(pd.Series(range(-10, 20)) / 10)
    winners = [1.0] * 40
    early = review.f8(winners[:40], since=date(2026, 1, 1), today=date(2026, 2, 20), lab_r=lab_r, config=config)
    assert not early.passed and "semanas" in early.detail
    few = review.f8([0.3] * 10, since=date(2026, 1, 1), today=date(2026, 6, 1), lab_r=lab_r, config=config)
    assert not few.passed and "señales" in few.detail
    good = review.f8([0.5] * 40, since=date(2026, 1, 1), today=date(2026, 6, 1), lab_r=lab_r, config=config)
    assert good.passed, good.detail
    bad = review.f8([-1.0] * 40, since=date(2026, 1, 1), today=date(2026, 6, 1), lab_r=lab_r, config=config)
    assert not bad.passed


def test_review_checks_each_closed_signal() -> None:
    bars = random_bars(11, 400)
    book = follow(bars, RECIPE, 100, [400])
    assert book.closed
    checks = review.review(book.closed[0], bars, RECIPE)
    assert checks and all(c.passed for c in checks), [(c.rule, c.detail) for c in checks]
    cheated = book.closed[0].replace(entry=book.closed[0].entry * 0.9)
    assert not all(c.passed for c in review.review(cheated, bars, RECIPE))
