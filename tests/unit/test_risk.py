import subprocess
import sys

import numpy as np
import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from centinela.paths import ROOT
from centinela.risk import limits as lim
from centinela.risk import montecarlo, sizing
from centinela.risk.money import Money, Rates

LIMITS = lim.load()
positive = st.floats(min_value=0.01, max_value=1e7, allow_nan=False, allow_infinity=False)


def test_limits_match_the_plan() -> None:
    assert (LIMITS.risk_per_trade, LIMITS.max_daily_loss, LIMITS.max_position) == (0.005, 0.015, 0.15)
    assert (LIMITS.max_crypto, LIMITS.max_open_positions, LIMITS.drawdown_brake) == (0.30, 6, 0.10)


@given(equity=positive, cash=st.floats(0, 1e7), entry=positive, share=st.floats(0.0005, 0.9),
       kind=st.sampled_from(["equity", "crypto"]), crypto=st.floats(0, 1e7))
def test_size_never_exceeds_any_limit(
    equity: float, cash: float, entry: float, share: float, kind: str, crypto: float
) -> None:
    stop = entry * (1 - share)
    assume(0 < stop < entry)
    size = sizing.position_notional(
        equity=equity, cash=cash, entry=entry, stop=stop, kind=kind, limits=LIMITS, crypto_value=crypto,  # type: ignore[arg-type]
    )
    slack = 1 + 1e-9
    assert 0 <= size.notional <= equity * LIMITS.max_position * slack
    assert size.notional <= cash * slack
    assert size.notional * (entry - stop) / entry <= equity * LIMITS.risk_per_trade * slack
    if kind == "crypto":
        assert size.notional <= max(0.0, equity * LIMITS.max_crypto - crypto) * slack
    assert size.binding


@pytest.mark.parametrize("stop", [100.0, 101.0, 0.0, -1.0, float("nan")])
def test_stop_at_or_above_entry_is_refused(stop: float) -> None:
    with pytest.raises(sizing.SizingError):
        sizing.position_notional(equity=1000, cash=1000, entry=100, stop=stop, kind="equity", limits=LIMITS)
    with pytest.raises(sizing.SizingError):
        sizing.size_fraction(entry=100, stop=stop, kind="equity", limits=LIMITS)


def test_without_a_portfolio_the_size_is_a_percentage() -> None:
    assert sizing.size_fraction(entry=100, stop=90, kind="equity", limits=LIMITS).notional == pytest.approx(0.05)
    assert sizing.size_fraction(entry=100, stop=99, kind="equity", limits=LIMITS).notional == pytest.approx(0.15)


def state(**changes: float) -> lim.AccountState:
    base: dict[str, float] = {"equity": 1000, "peak_equity": 1000, "day_pnl": 0, "open_positions": 0,
                              "crypto_value": 0}
    return lim.AccountState(**(base | changes))  # type: ignore[arg-type]


def test_brake_blocks_entries_and_allows_exits() -> None:
    braked = state(equity=900, peak_equity=1000)
    assert any("freno" in reason for reason in lim.entry_blocks(braked, "equity", LIMITS))
    assert lim.exit_blocks(braked) == []
    assert lim.entry_blocks(state(equity=901), "equity", LIMITS) == []


@pytest.mark.parametrize(
    ("changes", "word", "kind"),
    [({"day_pnl": -15}, "diaria", "equity"), ({"open_positions": 6}, "abiertas", "equity"),
     ({"crypto_value": 300}, "cripto", "crypto")],
)
def test_each_limit_blocks_with_a_reason(changes: dict[str, float], word: str, kind: str) -> None:
    reasons = lim.entry_blocks(state(**changes), kind, LIMITS)  # type: ignore[arg-type]
    assert len(reasons) == 1 and word in reasons[0]
    assert lim.exit_blocks(state(**changes)) == []


def test_currency_conversion() -> None:
    rates = Rates({"USD": 1.25, "GBP": 0.8})  # unidades por 1 EUR
    assert rates.convert(Money(100, "EUR"), "USD") == Money(125, "USD")
    assert rates.convert(Money(125, "USD"), "EUR") == Money(100, "EUR")
    assert rates.convert(Money(100, "USD"), "GBP").amount == pytest.approx(64)
    assert rates.units(Money(100, "EUR"), price=Money(50, "USD")) == pytest.approx(2.5)
    with pytest.raises(KeyError):
        rates.convert(Money(1, "CHF"), "EUR")
    with pytest.raises(ValueError, match="divisas"):
        _ = Money(1, "EUR") + Money(1, "USD")


def test_units_round_down() -> None:
    rates = Rates({})
    assert rates.units(Money(100, "EUR"), price=Money(3, "EUR")) == 33.333333


def walk_pool(up: float, n: int = 200) -> np.ndarray:
    """Velas (apertura, máximo, mínimo, cierre) relativas al cierre anterior: mitad suben, mitad bajan."""
    closes = np.array([up, 1 / up] * (n // 2))
    return np.column_stack([np.ones(n), np.maximum(1, closes), np.minimum(1, closes), closes])


def test_simulation_matches_the_gamblers_ruin() -> None:
    # A 3 pasos del objetivo y 2 del stop, P(objetivo) = 2/5
    u = 1.02
    result = montecarlo.simulate(walk_pool(u), entry=100, stop=100 * u**-2, target=100 * u**3,
                                 horizon=400, paths=10_000, block=1, seed=19)
    assert result.p_target == pytest.approx(0.4, abs=0.015)
    assert result.p_stop == pytest.approx(0.6, abs=0.015)
    assert result.p_neither < 0.001


def test_simulation_is_reproducible_and_sums_to_one() -> None:
    rng = np.random.default_rng(0)
    closes = np.exp(rng.normal(0, 0.02, 300))
    pool = np.column_stack([np.ones(300), np.maximum(1, closes) * 1.01, np.minimum(1, closes) * 0.99, closes])
    a = montecarlo.simulate(pool, entry=50, stop=47, target=56, horizon=15, seed=3)
    assert a == montecarlo.simulate(pool, entry=50, stop=47, target=56, horizon=15, seed=3)
    assert a != montecarlo.simulate(pool, entry=50, stop=47, target=56, horizon=15, seed=4)
    assert a.p_target + a.p_stop + a.p_neither == pytest.approx(1)
    assert a.paths == 10_000 and a.price_low <= a.price_median <= a.price_high


def test_stop_counts_first_when_a_bar_touches_both() -> None:
    pool = np.tile(np.array([1.0, 1.5, 0.5, 1.0]), (50, 1))
    result = montecarlo.simulate(pool, entry=10, stop=9, target=11, horizon=3, seed=1)
    assert result.p_stop == 1


def test_pool_from_bars() -> None:
    from tests.helpers import random_bars

    bars = random_bars(1, 100)
    pool = montecarlo.pool_from_bars(bars, lookback=60)
    assert pool.shape == (60, 4)
    assert pool[-1, 3] == pytest.approx(bars.frame["close"].iloc[-1] / bars.frame["close"].iloc[-2])


def test_installed_timemachine_skill_still_gives_the_same_odds() -> None:
    out = subprocess.run(
        [sys.executable, str(ROOT / ".claude/skills/trader-timemachine/timemachine.py"), "run",
         "--offline", str(ROOT / "tests/fixtures/market/TSLA-60d5m.json.gz"), "--symbol", "TSLA",
         "--date", "2026-10-19", "--entry", "364.18", "--stop", "358.32", "--target", "370.04",
         "--entry-time", "10:15 AM", "--now", "2026-10-19 16:05", "--seed", "19"],
        capture_output=True, text=True, check=True, cwd=ROOT,
    ).stdout
    assert "target first   29.4 %" in out
    assert "stop first     25.5 %" in out
    assert "neither        45.1 %" in out
