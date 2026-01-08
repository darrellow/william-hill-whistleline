"""Replay a single historical snapshot through the paper trader, then reveal results."""

import argparse
import json
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from whistleline.cycle import LONDON, scan
from whistleline.evaluation import Scores, Ticket
from whistleline.feed import parse_fixtures
from whistleline.history import read_history, team_key
from whistleline.ledger import Ledger
from whistleline.market import SIDES
from whistleline.projection import project

from import_study import load_source, prepare


def evaluate(inputs: Path, study: Path) -> dict:
    prepare(inputs, study)
    archive = load_source(inputs, "sample.json")
    now = datetime.fromisoformat(archive["timestamp"])
    rows = parse_fixtures(archive["data"], now=now)
    by_id = {row["fixture_id"]: row for row in rows}
    initial = 100_000
    with Ledger(":memory:", initial) as ledger:
        decisions = scan(ledger, read_history([study / "history.csv"]), rows, now)
        reserved = ledger.status()["reserved_cents"]
        # Outcome lookup only starts after all reservations have been committed.
        outcomes = {m.key: m for m in read_history([study / "cohort.csv"])}
        model, market = Scores(), Scores()
        tickets = []
        peak, drawdown = initial, 0
        # The archive has kickoff times and final scores but no settlement timestamps.
        # Mark equity once per match date, without intra-day settlement ordering.
        daily_profit = {}
        # Score the slate after the last fixture date. No positions are reopened.
        last_day = max(datetime.fromisoformat(r["kickoff"]).date() for r in rows)
        marked_at = datetime.combine(last_day + timedelta(days=1), time.min, timezone.utc)
        for entry in decisions:
            row = by_id[entry["fixture_id"]]
            kickoff = datetime.fromisoformat(row["kickoff"])
            day = kickoff.astimezone(LONDON).date()
            match = outcomes[day, team_key(row["home"]), team_key(row["away"])]
            if "probabilities" in entry:
                model.add(entry["probabilities"], match.result)
                market.add(entry["market_probabilities"], match.result)
            if entry["status"] != "reserved":
                continue
            index = SIDES.index(entry["side"])
            ticket = Ticket(day, match.home, match.away, entry["side"], entry["odds"],
                            entry["probabilities"][index], entry["market_probabilities"][index],
                            entry["stake_cents"], match.result)
            tickets.append(ticket)
            daily_profit[day] = daily_profit.get(day, 0) + ticket.profit_cents
            ledger.settle(row["fixture_id"], match.result, marked_at)
        equity = initial
        for day in sorted(daily_profit):
            equity += daily_profit[day]
            peak = max(peak, equity)
            drawdown = max(drawdown, 1 - equity / peak)
        final = ledger.status()["cash_cents"]
        assert final == equity and ledger.status()["open_bets"] == 0
        return {
            "observation_utc": now.isoformat(), "quoted": len(rows),
            "model_scores": model.summary(), "market_scores": market.summary(),
            "decisions": {status: sum(d["status"] == status for d in decisions)
                          for status in sorted({d["status"] for d in decisions})},
            "bets": len(tickets), "wins": sum(t.side == t.result for t in tickets),
            "initial_cents": initial, "staked_cents": reserved, "final_cents": final,
            "profit_cents": final - initial, "roi": (final - initial) / reserved if reserved else None,
            "bankroll_return": final / initial - 1, "max_close_drawdown": drawdown,
            "projection": project(tickets),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("study", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.inputs, args.study), indent=2, allow_nan=False))
