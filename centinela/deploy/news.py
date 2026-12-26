"""Petición para la rutina de noticias: solo símbolos del escáner público, nunca la cartera."""

from typing import Any


def build(market: dict[str, Any], crypto_regime: dict[str, Any], *, at: str) -> dict[str, Any]:
    return {
        "at": at,
        "symbols": [
            {"symbol": c["symbol"], "kind": c["kind"], "price": c["close"], "currency": c["currency"]}
            for c in market.get("candidates", [])
        ],
        "cryptoRegime": crypto_regime,
    }
