"""Frozen value and stake rules shared by replay and the paper runner."""

from dataclasses import dataclass

from .market import Prices, SIDES


@dataclass(frozen=True)
class Pick:
    side: str
    odds: float
    probability: float
    edge: float
    fraction: float


def probabilities(ratings: tuple[float, ...], prices: Prices) -> tuple[float, ...]:
    return tuple(0.5 * model + 0.5 * book for model, book in zip(ratings, prices.probabilities()))


def select(probs: tuple[float, ...], prices: Prices) -> Pick | None:
    edges = [p * odds - 1 for p, odds in zip(probs, prices.values)]
    index = max(range(3), key=edges.__getitem__)
    edge, odds = edges[index], prices.values[index]
    if edge < 0.03:
        return None
    fraction = min(0.01, 0.25 * edge / (odds - 1))
    return Pick(SIDES[index], odds, probs[index], edge, fraction)
