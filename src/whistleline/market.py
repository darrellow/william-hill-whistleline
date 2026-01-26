"""William Hill full-time home/draw/away prices in decimal format."""

from dataclasses import dataclass
from math import fsum, isfinite

SIDES = ("H", "D", "A")


@dataclass(frozen=True)
class Prices:
    home: float
    draw: float
    away: float

    def __post_init__(self):
        if any(not isfinite(p) or p <= 1 for p in self.values):
            raise ValueError("all three decimal prices must be finite and greater than 1")

    @property
    def values(self) -> tuple[float, float, float]:
        return self.home, self.draw, self.away

    @property
    def book(self) -> float:
        return fsum(1 / p for p in self.values)

    def probabilities(self) -> tuple[float, ...]:
        total = self.book
        return tuple(1 / price / total for price in self.values)
