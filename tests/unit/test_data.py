import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import pytest

from centinela.data import cache, quality, universe, yahoo
from centinela.data.bars import Bars, DataError, periods_per_year
from tests.helpers import chart_payload, make_bars

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "market"
LATE = datetime(2030, 1, 1, tzinfo=UTC)


def ts(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, tzinfo=UTC).timestamp())


def test_reads_tsla_fixture() -> None:
    bars = yahoo.load_chart_file(FIX / "TSLA-60d5m.json.gz", now=LATE)
    assert bars.symbol == "TSLA"
    assert bars.currency == "USD"
    assert bars.kind == "equity"
    assert len(bars.frame) > 4000
    # 5 minutos: índice en hora local del mercado
    assert bars.frame.index[0].strftime("%H:%M") == "09:30"
    assert not [i for i in quality.check(bars) if i.code == "impossible_ohlc" and i.severity == "error"]


def test_reads_spark_fixture() -> None:
    closes = yahoo.parse_spark(json.loads((FIX / "daily-spark-2026-10-19.json").read_text()))
    assert len(closes) == 19
    assert closes["NVDA"].iloc[-1] > 0
    assert closes["NVDA"].index.is_monotonic_increasing


def client(responses: list[httpx.Response], calls: list[str]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return responses[min(len(calls), len(responses)) - 1]

    return httpx.Client(transport=httpx.MockTransport(handler))


def good_payload() -> dict[str, Any]:
    stamps = [ts(2026, 3, d, 14, 30) for d in (2, 3, 4)]
    return chart_payload(stamps, [10, 11, 12], tz="America/New_York")


@pytest.mark.parametrize("status", [429, 500, 503])
def test_retries_with_growing_wait_then_succeeds(status: int) -> None:
    calls: list[str] = []
    waits: list[float] = []
    c = client([httpx.Response(status), httpx.Response(status), httpx.Response(200, json=good_payload())], calls)
    bars = yahoo.fetch_daily("AAA", client=c, sleep=waits.append, now=LATE)
    assert len(bars.frame) == 3
    assert len(calls) == 3
    assert waits == sorted(waits) and waits[1] > waits[0]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429),
        httpx.Response(500),
        httpx.Response(404),
        httpx.Response(200, content=b"{rotten"),
        httpx.Response(200, json={"chart": {"result": None, "error": {"code": "Not Found"}}}),
        httpx.Response(200, json={"chart": {"result": [{"meta": {}}]}}),
    ],
)
def test_bad_responses_raise_clear_error(response: httpx.Response) -> None:
    with pytest.raises(DataError, match="AAA"):
        yahoo.fetch_daily("AAA", client=client([response], []), sleep=lambda _: None, now=LATE)


def test_truncated_arrays_are_rejected_not_trimmed() -> None:
    payload = good_payload()
    payload["chart"]["result"][0]["indicators"]["quote"][0]["close"] = [10, 11]
    with pytest.raises(DataError, match="longitud"):
        yahoo.parse_chart(payload, now=LATE)


def test_too_many_null_rows_is_an_error() -> None:
    stamps = [ts(2026, 3, d, 14, 30) for d in range(2, 7)]
    payload = chart_payload(stamps, [10, None, None, 12, 13], tz="America/New_York")
    with pytest.raises(DataError, match="vacías"):
        yahoo.parse_chart(payload, now=LATE)


def test_few_null_rows_are_dropped_and_reported() -> None:
    stamps = [ts(2026, 1, 1, 14, 30) + 86400 * i for i in range(100)]
    closes: list[float | None] = [10.0] * 100
    closes[50] = None
    bars = yahoo.parse_chart(chart_payload(stamps, closes, tz="America/New_York"), now=LATE)
    assert len(bars.frame) == 99
    assert bars.dropped_rows == 1
    assert any(i.code == "null_rows" for i in quality.check(bars))


def test_dividend_adjustment_scales_the_whole_bar() -> None:
    stamps = [ts(2026, 3, d, 14, 30) for d in (2, 3)]
    payload = chart_payload(stamps, [100, 100], tz="America/New_York", adjclose=[98, 100])
    bars = yahoo.parse_chart(payload, now=LATE)
    first = bars.frame.iloc[0]
    assert first["close"] == pytest.approx(98)
    assert first["open"] == pytest.approx(98)
    assert first["high"] == pytest.approx(100 * 1.01 * 0.98)


def test_unapplied_split_is_applied_and_applied_split_is_left_alone() -> None:
    stamps = [ts(2026, 3, d, 14, 30) for d in (2, 3, 4)]
    split = {str(stamps[2]): {"date": stamps[2], "numerator": 2, "denominator": 1}}
    raw = chart_payload(stamps, [100, 100, 50], tz="America/New_York", splits=split)
    assert list(yahoo.parse_chart(raw, now=LATE).frame["close"]) == [50, 50, 50]
    done = chart_payload(stamps, [50, 50, 50], tz="America/New_York", splits=split)
    assert list(yahoo.parse_chart(done, now=LATE).frame["close"]) == [50, 50, 50]


def test_dates_follow_the_exchange_timezone_across_dst() -> None:
    # Nueva York: apertura 14:30 UTC en invierno y 13:30 UTC en verano (cambio el 8 de marzo de 2026)
    ny = chart_payload([ts(2026, 3, 6, 14, 30), ts(2026, 3, 9, 13, 30)], [1, 2], tz="America/New_York")
    assert [d.strftime("%F") for d in yahoo.parse_chart(ny, now=LATE).frame.index] == ["2026-03-06", "2026-03-09"]
    # Londres en verano: la barra diaria empieza a las 23:00 UTC del día anterior
    lon = chart_payload([ts(2026, 6, 1, 23, 0)], [1], tz="Europe/London")
    assert yahoo.parse_chart(lon, now=LATE).frame.index[0].strftime("%F") == "2026-06-02"


def test_unfinished_bar_is_not_used() -> None:
    stamps = [ts(2026, 3, 9, 13, 30), ts(2026, 3, 10, 13, 30)]
    payload = chart_payload(stamps, [1, 2], tz="America/New_York")
    midsession = datetime(2026, 3, 10, 15, 0, tzinfo=UTC)
    after = datetime(2026, 3, 10, 22, 0, tzinfo=UTC)
    assert len(yahoo.parse_chart(payload, now=midsession).frame) == 1
    assert len(yahoo.parse_chart(payload, now=after).frame) == 2
    crypto = chart_payload([ts(2026, 3, 9), ts(2026, 3, 10)], [1, 2], tz="UTC", instrument="CRYPTOCURRENCY")
    assert len(yahoo.parse_chart(crypto, now=after).frame) == 1


def codes(bars: Bars, severity: str | None = None) -> set[str]:
    return {i.code for i in quality.check(bars) if severity is None or i.severity == severity}


def test_clean_series_has_no_issues() -> None:
    assert codes(make_bars([10, 11, 12, 13, 14])) == set()


def test_detects_duplicates() -> None:
    bars = make_bars([10, 11, 12], dates=["2026-03-02", "2026-03-03", "2026-03-03"])
    assert "duplicate" in codes(bars, "error")


def test_detects_gaps() -> None:
    short = make_bars([10, 11], dates=["2026-03-02", "2026-03-10"])
    long = make_bars([10, 11], dates=["2026-03-02", "2026-04-10"])
    weekend = make_bars([10, 11], dates=["2026-03-06", "2026-03-09"])
    assert "gap" in codes(short, "warning")
    assert "gap" in codes(long, "error")
    assert "gap" not in codes(weekend)
    crypto = make_bars([10, 11], dates=["2026-03-06", "2026-03-09"], kind="crypto")
    assert "gap" in codes(crypto, "warning")


@pytest.mark.parametrize(
    "bad", [{"high": 5.0}, {"low": 20.0}, {"close": -1.0}, {"open": float("nan")}]
)
def test_detects_impossible_ohlc(bad: dict[str, float]) -> None:
    bars = make_bars([10, 11, 12])
    for column, value in bad.items():
        bars.frame.loc[bars.frame.index[1], column] = value
    assert "impossible_ohlc" in codes(bars, "error")


@pytest.mark.parametrize("closes", [[100, 101, 50, 51], [10, 10, 100, 101]])
def test_detects_split_jumps(closes: list[float]) -> None:
    # Un split sin ajustar es un hueco entre el cierre anterior y la apertura
    assert "split_jump" in codes(make_bars(closes, opens=closes), "error")
    assert "split_jump" not in codes(make_bars(closes, opens=closes, kind="crypto"), "error")


def test_require_usable_raises_on_errors() -> None:
    with pytest.raises(DataError, match="split_jump"):
        quality.require_usable(make_bars([100, 101, 50, 51], opens=[100, 101, 50, 51]))


def test_crypto_has_365_periods_and_equity_252() -> None:
    assert periods_per_year("crypto") == 365
    assert periods_per_year("equity") == 252


def test_cache_round_trip(tmp_path: Path) -> None:
    bars = yahoo.load_chart_file(FIX / "TSLA-60d5m.json.gz", now=LATE)
    cache.write(bars, tmp_path)
    again = cache.read("TSLA", tmp_path)
    assert again is not None
    pd.testing.assert_frame_equal(again.frame, bars.frame)
    assert (again.symbol, again.currency, again.kind, again.dropped_rows) == ("TSLA", "USD", "equity", bars.dropped_rows)
    assert cache.read("NOPE", tmp_path) is None


def test_universe_config_loads() -> None:
    items = universe.load()
    symbols = [i.symbol for i in items]
    assert len(symbols) == len(set(symbols)) >= 25
    assert {"equity", "crypto"} == {i.kind for i in items}
    assert any(i.core for i in items)
