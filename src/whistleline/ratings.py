"""Sequential Elo ratings with a Davidson three-outcome forecast."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import groupby
from math import sqrt

from .history import Match, team_key


class Ratings:
    def __init__(self):
        self.rating: dict[str, float] = {}
        self.played: Counter = Counter()
        self.latest: dict[str, date] = {}

    def forecast(self, home: str, away: str) -> tuple[float, float, float]:
        difference = self.rating.get(team_key(home), 1500) - self.rating.get(team_key(away), 1500)
        strength = 10 ** ((difference + 60) / 400)
        draw = 0.70 * sqrt(strength)
        total = strength + draw + 1
        return strength / total, draw / total, 1 / total

    def ready(self, home: str, away: str, day: date) -> bool:
        return all(
            self.played[key] >= 8 and self.latest[key] >= day - timedelta(days=120)
            for key in (team_key(home), team_key(away))
        )

    def observe_day(self, matches: list[Match]):
        changes: dict[str, float] = defaultdict(float)
        for match in matches:
            home, away = team_key(match.home), team_key(match.away)
            win, draw, _ = self.forecast(home, away)
            actual = {"H": 1.0, "D": 0.5, "A": 0.0}[match.result]
            change = 20 * (actual - (win + 0.5 * draw))
            changes[home] += change
            changes[away] -= change
            self.played.update([home, away])
            self.latest[home] = self.latest[away] = match.day
        for key, change in changes.items():
            self.rating[key] = self.rating.get(key, 1500) + change


class Timeline:
    """A monotone rating cursor. Hide the seven dates immediately preceding kickoff."""

    def __init__(self, history: list[Match]):
        self.days = [(day, list(group)) for day, group in groupby(sorted(history, key=lambda m: m.key),
                                                                  key=lambda m: m.day)]
        self.index = 0
        self.last_query = date.min
        self.ratings = Ratings()

    def before(self, day: date) -> Ratings:
        if day < self.last_query:
            raise ValueError("forecasts must be requested in chronological order")
        self.last_query = day
        cutoff = day - timedelta(days=7)
        while self.index < len(self.days) and self.days[self.index][0] < cutoff:
            self.ratings.observe_day(self.days[self.index][1])
            self.index += 1
        return self.ratings
