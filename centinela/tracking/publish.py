"""Seguimiento de las estrategias supervivientes y su documento público para la app."""

from dataclasses import asdict
from datetime import date
from typing import Any

from centinela.data.bars import Bars
from centinela.lab.gates import Gates
from centinela.signals import market
from centinela.strategy import schema
from centinela.tracking import review, signals_log

REVIEW_LIMIT = 40


def document(
    book: signals_log.Book, recipes: list[schema.Recipe], universe: dict[str, Bars], gates: Gates,
    lab_report: dict[str, Any], *, today: date,
) -> dict[str, Any]:
    by_id = {r.id: r for r in recipes}
    recent = [*book.open, *book.closed[-REVIEW_LIMIT:]]
    checks = {
        s.id: [asdict(c) for c in review.review(s, universe[s.symbol], by_id[s.strategy])]
        for s in recent if s.symbol in universe and s.strategy in by_id
    }
    strategies = []
    for strategy in lab_report.get("survivors", []):
        live = [s.r for s in book.closed if s.strategy == strategy and s.r is not None]
        sample: dict[str, Any] = next((x for x in lab_report["strategies"] if x["id"] == strategy), {})
        verdict = review.f8(
            live, since=date.fromisoformat(book.since), today=today,
            lab_r=[t["r"] for t in sample.get("trades_sample", [])], config=gates.f8,
        )
        strategies.append({"id": strategy, "name": sample.get("name", strategy), "f8": asdict(verdict)})
    return {
        "since": book.since,
        "strategies": strategies,
        "open": [asdict(s) for s in book.open],
        "closed": [asdict(s) for s in book.closed[::-1]],
        "pending": book.pending,
        "checks": checks,
        "charts": market.review_charts(universe, recent),
    }
