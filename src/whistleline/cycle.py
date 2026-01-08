"""One observation of a William Hill UK football market."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .feed import FixtureRow
from .history import Match, team_key
from .ledger import Ledger
from .market import Prices
from .ratings import Timeline
from .strategy import probabilities, select

LONDON = ZoneInfo("Europe/London")


def scan(ledger: Ledger, history: list[Match], rows: list[FixtureRow], now: datetime,
         aliases: dict[str, str] | None = None) -> list[dict]:
    """Freeze form and prices at observation. Each queued reservation consumes capacity."""
    if now.utcoffset() is None:
        raise ValueError("the observation time requires a timezone")
    aliases = aliases or {}
    day = now.astimezone(LONDON).date()
    ratings = Timeline(history).before(day)
    decisions = []
    for row in sorted(rows, key=lambda x: (datetime.fromisoformat(x["kickoff"]), x["fixture_id"])):
        entry = {"fixture_id": row["fixture_id"], "home": row["home"], "away": row["away"]}
        decisions.append(entry)
        if datetime.fromisoformat(row["kickoff"]) <= now:
            entry["status"] = "started"
            continue
        age = now - datetime.fromisoformat(row["quoted_at"])
        if not timedelta(0) <= age <= timedelta(minutes=30):
            entry["status"] = "stale_or_future_quote"
            continue
        home, away = (aliases.get(team_key(row[key]), row[key]) for key in ("home", "away"))
        if team_key(home) == team_key(away):
            raise ValueError("aliases map opponents to the same team")
        if not ratings.ready(home, away, day):
            entry["status"] = "insufficient_history"
            continue
        prices = Prices(row["home_odds"], row["draw_odds"], row["away_odds"])
        probs = probabilities(ratings.forecast(home, away), prices)
        entry.update(probabilities=probs, market_probabilities=prices.probabilities())
        pick = select(probs, prices)
        if pick is None:
            entry["status"] = "below_threshold"
            continue
        stake = ledger.place(row["fixture_id"], row["home"], row["away"], row["kickoff"],
                             row["quoted_at"], pick.side, pick.odds, pick.probability, pick.fraction, now)
        entry.update(status="reserved" if stake else "already_held_or_capped",
                     side=pick.side, odds=pick.odds, edge=pick.edge, stake_cents=stake)
    return decisions


def reconcile(ledger: Ledger, scores: list[dict], now: datetime) -> dict:
    open_tickets = {row["fixture_id"]: row for row in ledger.tickets() if row["result"] is None}
    settled = 0
    review = []
    for score in scores:
        key = score["fixture_id"]
        if not ledger.record_final(key, score["home"], score["away"], score["kickoff"], score["result"]):
            review.append(key)
            continue
        ticket = open_tickets.get(key)
        if ticket is None:
            continue
        if (score["home"] != ticket["home"] or score["away"] != ticket["away"]
                or datetime.fromisoformat(score["kickoff"]) != datetime.fromisoformat(ticket["kickoff"])):
            review.append(key)
            continue
        settled += ledger.settle(key, score["result"], now)
    return {"settled": settled, "review_fixture_ids": review}


def cached_history(ledger: Ledger, aliases: dict[str, str]) -> list[Match]:
    return [
        Match(datetime.fromisoformat(kickoff).astimezone(LONDON).date(),
              aliases.get(team_key(home), home), aliases.get(team_key(away), away), result)
        for kickoff, home, away, result in ledger.finals()
    ]
