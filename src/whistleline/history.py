"""Read completed fixtures from one domestic league."""

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable

from .market import Prices, SIDES


def team_key(name: str) -> str:
    return " ".join(name.casefold().split())


@dataclass(frozen=True)
class Match:
    day: date
    home: str
    away: str
    result: str
    prices: Prices | None = None

    @property
    def key(self):
        return self.day, team_key(self.home), team_key(self.away)


def merge(matches: Iterable[Match]) -> list[Match]:
    by_key: dict[tuple, Match] = {}
    for match in matches:
        previous = by_key.get(match.key)
        if previous:
            if previous.result != match.result or (
                previous.prices and match.prices and previous.prices != match.prices
            ):
                raise ValueError(f"conflicting history for {match.key}")
            if previous.prices:
                continue
        by_key[match.key] = match
    return [by_key[key] for key in sorted(by_key)]


def read_history(paths: Iterable[Path], aliases: dict[str, str] | None = None) -> list[Match]:
    aliases = aliases or {}
    matches = []
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            required = {"date", "home", "away", "result"}
            if not required.issubset(reader.fieldnames or ()):
                raise ValueError(f"{path}: missing one of {sorted(required)}")
            for row in reader:
                try:
                    home, away = (row[k].strip() for k in ("home", "away"))
                    home = aliases.get(team_key(home), home)
                    away = aliases.get(team_key(away), away)
                    result = row["result"].strip()
                    if not home or not away or team_key(home) == team_key(away) or result not in SIDES:
                        raise ValueError("expected two distinct teams and result H, D or A")
                    fields = [row.get(k) for k in ("wh_home", "wh_draw", "wh_away")]
                    # Official archives sometimes omit just one leg. Keep the result for Elo.
                    prices = Prices(*(float(x) for x in fields)) if all(fields) else None
                    matches.append(Match(date.fromisoformat(row["date"]), home, away, result, prices))
                except (ValueError, KeyError, TypeError, AttributeError) as error:
                    raise ValueError(f"{path}:{reader.line_num}: {error}") from error
    return merge(matches)


def read_aliases(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not {"source", "canonical"}.issubset(reader.fieldnames or ()):
            raise ValueError("alias file requires source and canonical columns")
        aliases = {}
        for row in reader:
            source_name = team_key(row.get("source") or "")
            target = (row.get("canonical") or "").strip()
            if not source_name or not target or source_name in aliases:
                raise ValueError(f"{path}:{reader.line_num}: invalid or duplicate alias")
            aliases[source_name] = target
        if any(team_key(target) in aliases and team_key(aliases[team_key(target)]) != team_key(target)
               for target in aliases.values()):
            raise ValueError("alias chains are ambiguous; map each source directly to its final name")
        return aliases
