"""Fixed-basket, independent-outcome scenarios for repeat bets at the same prices."""

from __future__ import annotations

import math
from collections.abc import Iterable
from random import Random

from .evaluation import Ticket, winning_payout_cents


def _summarize(profits: list[int], expected: float, turnover: int) -> dict:
    if turnover == 0:
        return dict.fromkeys((
            "expected_profit_cents", "expected_roi", "profit_p05_cents", "profit_p95_cents",
            "roi_p05", "roi_p95", "loss_probability",
        ))
    profits.sort()
    size = len(profits)
    # Nearest-rank empirical percentiles preserve the granularity of settled payouts.
    p05 = profits[(5 * size + 99) // 100 - 1]
    p95 = profits[(95 * size + 99) // 100 - 1]
    return {
        "expected_profit_cents": expected,
        "expected_roi": expected / turnover,
        "profit_p05_cents": p05,
        "profit_p95_cents": p95,
        "roi_p05": p05 / turnover,
        "roi_p95": p95 / turnover,
        "loss_probability": sum(profit < 0 for profit in profits) / size,
    }


def project(tickets: Iterable[Ticket], *, draws: int = 10000, seed: int = 2026) -> dict:
    """Repeat the stake/odds basket under the quoted-market and blended forecasts.

    Each scenario assumes independent match results. Paired scenarios share a
    random draw for each match, so their differences reflect only their probabilities.
    Stakes are held fixed across repetitions. ROI is profit divided by turnover.
    """
    if type(draws) is not int or draws <= 0:
        raise ValueError("draws must be a positive integer")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")

    basket = []
    turnover = 0
    for ticket in tickets:
        if type(ticket.stake_cents) is not int or ticket.stake_cents <= 0:
            raise ValueError("ticket stakes must be positive integer cents")
        if not math.isfinite(ticket.odds) or ticket.odds <= 1:
            raise ValueError("ticket decimal odds must be finite and greater than 1")
        market, blend = ticket.market_probability, ticket.probability
        if not (0 <= market <= 1 and 0 <= blend <= 1):
            raise ValueError("ticket probabilities must be in [0, 1]")
        payout = winning_payout_cents(ticket.stake_cents, ticket.odds)
        basket.append((payout, market, blend))
        turnover += ticket.stake_cents

    sample_size = draws if basket else 0
    market_profits = [-turnover] * sample_size
    blend_profits = [-turnover] * sample_size
    uniform = Random(seed).random
    for payout, market, blend in basket:
        for i in range(sample_size):
            u = uniform()
            if u < market:
                market_profits[i] += payout
            if u < blend:
                blend_profits[i] += payout

    market_ev = math.fsum(payout * market for payout, market, _ in basket) - turnover
    blend_ev = math.fsum(payout * blend for payout, _, blend in basket) - turnover
    return {
        "ticket_count": len(basket),
        "turnover_cents": turnover,
        "draws": draws,
        "seed": seed,
        "market": _summarize(market_profits, market_ev, turnover),
        "blend": _summarize(blend_profits, blend_ev, turnover),
    }
