"""Dinero siempre con divisa, y conversión con tipos explícitos."""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Money:
    amount: float
    currency: str

    def __add__(self, other: "Money") -> "Money":
        if other.currency != self.currency:
            raise ValueError("no se suman divisas distintas")
        return Money(self.amount + other.amount, self.currency)


@dataclass(frozen=True)
class Rates:
    """Unidades de cada divisa por 1 EUR."""

    per_eur: dict[str, float]

    def rate(self, currency: str) -> float:
        return 1.0 if currency == "EUR" else self.per_eur[currency]

    def convert(self, money: Money, currency: str) -> Money:
        if money.currency == currency:
            return money
        return Money(money.amount / self.rate(money.currency) * self.rate(currency), currency)

    def units(self, budget: Money, *, price: Money, decimals: int = 6) -> float:
        """Cuántas unidades caben en el presupuesto, redondeando hacia abajo (Revolut admite fracciones)."""
        scale = float(10**decimals)
        return float(math.floor(self.convert(budget, price.currency).amount / price.amount * scale)) / scale
