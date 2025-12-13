"""Chronological, day-batched paper backtest."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from itertools import groupby

from .evaluation import Scores, Ticket
from .history import Match
from .ratings import Timeline
from .strategy import probabilities, select


@dataclass
class Replay:
    initial_cents: int
    final_cents: int
    fixtures: int = 0
    quoted: int = 0
    risk_skips: int = 0
    max_drawdown: float = 0
    tickets: list[Ticket] = field(default_factory=list)
    model: Scores = field(default_factory=Scores)
    market: Scores = field(default_factory=Scores)
    days: list[date] = field(default_factory=list)

    def summary(self) -> dict:
        turnover = sum(t.stake_cents for t in self.tickets)
        profit = self.final_cents - self.initial_cents
        return {
            "fixtures": self.fixtures, "three_way_quotes": self.quoted,
            "model_scores": self.model.summary(), "market_scores": self.market.summary(),
            "initial_cents": self.initial_cents, "final_cents": self.final_cents,
            "bets": len(self.tickets), "wins": sum(t.result == t.side for t in self.tickets),
            "exposure_skips": self.risk_skips, "staked_cents": turnover, "profit_cents": profit,
            "turnover_roi": profit / turnover if turnover else None,
            "bankroll_return": profit / self.initial_cents, "max_close_drawdown": self.max_drawdown,
        }


def backtest(history: list[Match], start: date, end: date, initial_cents: int = 100_000) -> Replay:
    if start > end or initial_cents <= 0:
        raise ValueError("check date range and positive starting balance")
    report = Replay(initial_cents, initial_cents)
    peak = initial_cents
    timeline = Timeline(history)
    sample = sorted((m for m in history if start <= m.day <= end), key=lambda m: m.key)
    for day, group in groupby(sample, key=lambda match: match.day):
        report.days.append(day)
        ratings = timeline.before(day)
        equity = report.final_cents
        remaining = equity * 5 // 100
        positions = []
        for match in group:
            report.fixtures += 1
            if match.prices is None:
                continue
            report.quoted += 1
            if not ratings.ready(match.home, match.away, day):
                continue
            base = match.prices.probabilities()
            forecast = probabilities(ratings.forecast(match.home, match.away), match.prices)
            report.model.add(forecast, match.result)
            report.market.add(base, match.result)
            pick = select(forecast, match.prices)
            if pick is None:
                continue
            stake = min(remaining, int(equity * Decimal(str(pick.fraction))))
            if stake == 0:
                report.risk_skips += 1
                continue
            remaining -= stake
            positions.append(Ticket(day, match.home, match.away, pick.side, pick.odds, pick.probability,
                                    1 / pick.odds / match.prices.book, stake, match.result))
        report.tickets.extend(positions)
        report.final_cents += sum(t.profit_cents for t in positions)
        peak = max(peak, report.final_cents)
        report.max_drawdown = max(report.max_drawdown, 1 - report.final_cents / peak)
    return report
