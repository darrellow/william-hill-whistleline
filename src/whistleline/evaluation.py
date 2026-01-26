"""Score probability forecasts and value settled paper positions."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from math import fsum, log

from .market import SIDES


@dataclass
class Scores:
    matches: int = 0
    log_loss: float = 0
    brier: float = 0

    def add(self, probs: tuple[float, ...], result: str):
        index = SIDES.index(result)
        self.matches += 1
        self.log_loss -= log(probs[index])
        self.brier += fsum((p - int(i == index)) ** 2 for i, p in enumerate(probs))

    def summary(self):
        return {
            "matches": self.matches,
            "log_loss": self.log_loss / self.matches if self.matches else None,
            "brier": self.brier / self.matches if self.matches else None,
        }


def winning_payout_cents(stake_cents: int, odds: float) -> int:
    return int((Decimal(stake_cents) * Decimal(str(odds))).to_integral_value(rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class Ticket:
    day: date
    home: str
    away: str
    side: str
    odds: float
    probability: float
    market_probability: float
    stake_cents: int
    result: str

    @property
    def gross_cents(self) -> int:
        if self.result != self.side:
            return 0
        return winning_payout_cents(self.stake_cents, self.odds)

    @property
    def profit_cents(self) -> int:
        return self.gross_cents - self.stake_cents
