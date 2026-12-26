from centinela.risk import limits as lim
from centinela.signals import alerts, regime, scanner
from tests.helpers import make_bars, random_bars

LIMITS = lim.load()


def breakout_bars(symbol: str = "UP", volume: float = 1e6) -> object:
    closes = [100 + i * 0.3 for i in range(260)] + [200.0]
    return make_bars(closes, volumes=[volume] * len(closes), symbol=symbol)


def candidate(**kwargs: object) -> scanner.Candidate:
    found = scanner.scan({"UP": kwargs.pop("bars", breakout_bars())}, limits=LIMITS, **kwargs)  # type: ignore[arg-type, dict-item]
    assert len(found) == 1
    return found[0]


def test_pipeline_has_the_stages_of_the_plan() -> None:
    c = candidate()
    assert [s.id for s in c.stages] == ["detected", "trend", "liquidity", "news", "risk", "ready"]
    assert c.status == "ready"
    assert c.entry is not None and c.stop is not None and c.target is not None
    assert c.stop < c.entry < c.target
    assert 0 < c.size_fraction <= LIMITS.max_position
    assert c.simulation is not None


def test_every_block_has_a_reason() -> None:
    illiquid = candidate(bars=breakout_bars(volume=10))
    news = candidate(notes={"UP": {"entry": "evitar", "title": "Fraude contable"}})
    state = lim.AccountState(equity=800, peak_equity=1000, day_pnl=0, open_positions=0, crypto_value=0)
    braked = candidate(account=state)
    falling = make_bars([float(300 - i) for i in range(250)] + [52.0, 53, 54, 55, 56, 57, 58, 59, 60, 75], symbol="UP")
    down = candidate(bars=falling)
    for c, stage in ((illiquid, "liquidity"), (news, "news"), (braked, "risk"), (down, "trend")):
        assert c.status == "blocked", stage
        blocked = [s for s in c.stages if s.state == "block"]
        assert [s.id for s in blocked] == [stage] and blocked[0].reason
        after = c.stages[c.stages.index(blocked[0]) + 1 :]
        assert all(s.state == "skipped" for s in after)


def test_quiet_series_is_not_detected() -> None:
    assert scanner.scan({"Q": make_bars([100.0] * 300, symbol="Q")}, limits=LIMITS) == []


def test_scan_is_deterministic() -> None:
    universe = {f"S{i}": random_bars(i, 400, symbol=f"S{i}", drift=0.001) for i in range(20)}
    assert scanner.scan(universe, limits=LIMITS) == scanner.scan(universe, limits=LIMITS)


def test_regime() -> None:
    up = make_bars([100 + i for i in range(260)], symbol="SPY")
    down = make_bars([400 - i for i in range(260)], symbol="SPY")
    assert regime.trend_regime(up).state == "alcista"
    assert regime.trend_regime(down).state == "bajista"
    assert regime.trend_regime(make_bars([1, 2, 3])).state == "sin datos"


def test_alerts() -> None:
    move = make_bars([100, 100, 90], symbol="AAA")
    found = alerts.price_alerts({"AAA": move}, {"AAA": 95.0})
    assert {a.code for a in found} == {"stop", "move"}
    assert alerts.price_alerts({"AAA": make_bars([100, 101])}, {}) == []
    stale = alerts.stale_alert("2026-03-01", today="2026-03-10")
    assert stale is not None and stale.code == "stale"
    assert alerts.stale_alert("2026-03-09", today="2026-03-10") is None


def test_news_not_analysed_is_never_shown_as_passed() -> None:
    from centinela.signals.scanner import _news_block

    assert _news_block(None)[0] == "skipped"
    assert _news_block({"title": "Buenos resultados"})[0] == "pass"
    assert _news_block({"title": "Fraude", "entry": "evitar"})[0] == "block"
