"""Read upcoming William Hill UK 1X2 prices from The Odds API v4."""

from __future__ import annotations

import json
import math
import os
import re
from datetime import datetime, timezone
from http.client import HTTPException
from typing import TypedDict
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class FeedError(ValueError):
    """The feed could not supply a usable response."""


class FixtureRow(TypedDict):
    fixture_id: str
    kickoff: str
    home: str
    away: str
    home_odds: float
    draw_odds: float
    away_odds: float
    quoted_at: str


def _check_sport(sport: str) -> None:
    if not isinstance(sport, str) or not re.fullmatch(r"soccer_[a-z0-9]+(?:_[a-z0-9]+)*", sport):
        raise FeedError("Use a soccer competition key such as soccer_epl.")


def _utcnow(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise FeedError("The selection time must include a time zone.")
    return now.astimezone(timezone.utc)


def _timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        timestamp = datetime.fromisoformat(value)
        if timestamp.utcoffset() is not None:
            return timestamp.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        pass
    return None


def _iso(instant: datetime) -> str:
    return instant.isoformat().replace("+00:00", "Z")


def _name(value: object) -> str:
    return value.strip() if isinstance(value, str) and value.isprintable() else ""


def _event_identity(event: object, sport: str) -> tuple[str, datetime, str, str] | None:
    if not isinstance(event, dict) or event.get("sport_key") != sport:
        return None
    fixture_id = event.get("id")
    kickoff = _timestamp(event.get("commence_time"))
    if not isinstance(fixture_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", fixture_id):
        return None
    home, away = _name(event.get("home_team")), _name(event.get("away_team"))
    if kickoff is None or not home or not away or len({home.casefold(), "draw", away.casefold()}) != 3:
        return None
    return fixture_id, kickoff, home, away


def _find_one(items: object, key: str) -> dict | None:
    if not isinstance(items, list):
        return None
    matches = [item for item in items if isinstance(item, dict) and item.get("key") == key]
    return matches[0] if len(matches) == 1 else None


def _prices(outcomes: object, home: str, away: str) -> dict[str, float] | None:
    expected = {home, "Draw", away}
    if not isinstance(outcomes, list) or len(outcomes) != 3:
        return None
    prices = {}
    for outcome in outcomes:
        if not isinstance(outcome, dict):
            return None
        name, price = _name(outcome.get("name")), outcome.get("price")
        if name not in expected or name in prices or type(price) not in (int, float):
            return None
        try:
            if price <= 1 or not math.isfinite(price):
                return None
            prices[name] = float(price)
        except OverflowError:
            return None
    return prices


def parse_fixtures(
    payload: object, sport: str = "soccer_epl", *, now: datetime | None = None
) -> list[FixtureRow]:
    """Select complete upcoming fixtures. The caller applies quote-age rules."""
    _check_sport(sport)
    cutoff = _utcnow(now)
    if not isinstance(payload, list):
        raise FeedError("Expected an array of events from The Odds API.")

    rows: list[FixtureRow] = []
    ids: set[str] = set()
    for event in payload:
        identity = _event_identity(event, sport)
        if identity is None:
            continue
        fixture_id, kickoff, home, away = identity
        if kickoff <= cutoff:
            continue
        book = _find_one(event.get("bookmakers"), "williamhill")
        if book is None:
            continue
        market = _find_one(book.get("markets"), "h2h")
        if market is None:
            continue
        quoted = _timestamp(market.get("last_update", book.get("last_update")))
        prices = _prices(market.get("outcomes"), home, away)
        if quoted is None or prices is None:
            continue
        if fixture_id in ids:
            raise FeedError("Duplicate fixture ID in The Odds API response.")
        ids.add(fixture_id)
        rows.append(FixtureRow(
            fixture_id=fixture_id, kickoff=_iso(kickoff), home=home, away=away,
            home_odds=prices[home], draw_odds=prices["Draw"], away_odds=prices[away],
            quoted_at=_iso(quoted),
        ))
    return sorted(rows, key=lambda row: (datetime.fromisoformat(row["kickoff"]), row["fixture_id"]))


def _request_json(sport: str, resource: str, params: dict[str, str]) -> object:
    _check_sport(sport)
    key = os.environ.get("WHISTLELINE_ODDS_API_KEY", "").strip()
    if not key:
        raise FeedError("Set WHISTLELINE_ODDS_API_KEY to use the live odds feed.")
    if not key.isascii() or not key.isprintable():
        raise FeedError("The odds feed credential contains invalid characters.")

    url = f"https://api.the-odds-api.com/v4/sports/{sport}/{resource}?{urlencode(params)}"
    request = Request(url)
    request.add_header("Accept", "application/json")
    request.add_unredirected_header("x-api-key", key)
    max_bytes = 4 * 1024 * 1024
    try:
        with urlopen(request, timeout=15) as response:
            data = response.read(max_bytes + 1)
    except HTTPError as exc:
        exc.close()
        raise FeedError(f"The Odds API returned HTTP {exc.code}.") from None
    except (OSError, HTTPException, ValueError):
        raise FeedError("Could not read the response from The Odds API.") from None
    if len(data) > max_bytes:
        raise FeedError("The Odds API response exceeded the size limit.")
    try:
        return json.loads(data)
    except (ValueError, RecursionError):
        raise FeedError("The Odds API returned invalid JSON.") from None


def fetch_fixtures(sport: str = "soccer_epl", *, now: datetime | None = None) -> list[FixtureRow]:
    """Fetch one competition using WHISTLELINE_ODDS_API_KEY for authentication."""
    cutoff = _utcnow(now)
    payload = _request_json(sport, "odds", {
        "bookmakers": "williamhill", "markets": "h2h", "oddsFormat": "decimal",
        "dateFormat": "iso", "commenceTimeFrom": _iso(cutoff.replace(microsecond=0)),
    })
    return parse_fixtures(payload, sport, now=now)
