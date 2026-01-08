"""Read completed league scores that can settle regulation-time 1X2 selections."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal, TypedDict

from .feed import FeedError, _check_sport, _event_identity, _iso, _name, _request_json, _timestamp, _utcnow


class ScoreRow(TypedDict):
    fixture_id: str
    kickoff: str
    home: str
    away: str
    result: Literal["H", "D", "A"]


def _goals(scores: object, home: str, away: str) -> dict[str, int] | None:
    if not isinstance(scores, list) or len(scores) != 2:
        return None
    goals = {}
    for entry in scores:
        if not isinstance(entry, dict):
            return None
        name, score = _name(entry.get("name")), entry.get("score")
        if name not in (home, away) or name in goals:
            return None
        if type(score) is int and score >= 0:
            goals[name] = score
        elif isinstance(score, str) and re.fullmatch(r"[0-9]+", score):
            try:
                goals[name] = int(score)
            except ValueError:
                return None
        else:
            return None
    return goals


def parse_scores(
    payload: object, sport: str = "soccer_epl", *, now: datetime | None = None
) -> list[ScoreRow]:
    """Accept final scores only, with both teams identified by name."""
    _check_sport(sport)
    cutoff = _utcnow(now)
    if not isinstance(payload, list):
        raise FeedError("Expected an array of scores from The Odds API.")
    rows: list[ScoreRow] = []
    ids: set[str] = set()
    for event in payload:
        identity = _event_identity(event, sport)
        if identity is None or event.get("completed") is not True:
            continue
        fixture_id, kickoff, home, away = identity
        published = _timestamp(event.get("last_update"))
        if kickoff >= cutoff or published is None or not kickoff < published <= cutoff:
            continue
        goals = _goals(event.get("scores"), home, away)
        if goals is None:
            continue
        if fixture_id in ids:
            raise FeedError("Duplicate fixture ID in The Odds API scores.")
        ids.add(fixture_id)
        result: Literal["H", "D", "A"] = "D"
        if goals[home] > goals[away]:
            result = "H"
        elif goals[away] > goals[home]:
            result = "A"
        rows.append(ScoreRow(
            fixture_id=fixture_id, kickoff=_iso(kickoff), home=home, away=away, result=result
        ))
    return sorted(rows, key=lambda row: (datetime.fromisoformat(row["kickoff"]), row["fixture_id"]))


def fetch_scores(sport: str = "soccer_epl") -> list[ScoreRow]:
    """Read the three-day completed-scores window using the odds feed's credential."""
    payload = _request_json(sport, "scores", {"daysFrom": "3", "dateFormat": "iso"})
    return parse_scores(payload, sport)
