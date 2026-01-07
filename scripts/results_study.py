"""Score EPL match outcomes against a fixed home/draw/away baseline using local OpenFootball files."""

import argparse
import hashlib
import json
from collections import Counter
from datetime import date
from pathlib import Path

from whistleline.evaluation import Scores
from whistleline.history import Match
from whistleline.market import SIDES
from whistleline.ratings import Timeline


# openfootball/football.json, commit 268e8237611c5fbc5854bda16c3206af49701beb.
# Each file is <season>/en.1.json saved locally as <season>.json.
DIGESTS = {
    "2020-21": "21ddf26b48469da530c51ccc4857bf1a534bda3aed08766b55185efb142e9a20",
    "2021-22": "fbdfd426fa18fa2f8630b77de87c082734da495ac4668d6d72f29f76b73b9564",
    "2022-23": "8d09f0f9846981626cdfec48903e1f21e7c79aabe6f92535c9e092e8e79b808b",
    "2023-24": "03e13eafbf78dfe00d7e89dd3bf6643986eb6e8fd86c7664aeb8c5bc0bed88d0",
    "2024-25": "c3d18f552d83382cd4b6b21127adbbfe38e7f8618ddc979fb5404f2df07d0a75",
}
WARMUP = ("2020-21", "2021-22")
EVALUATION = ("2022-23", "2023-24", "2024-25")


def load_season(folder: Path, season: str) -> list[Match]:
    path = folder / f"{season}.json"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGESTS[season]:
        raise ValueError(f"{path} does not match the pinned OpenFootball file")
    matches = []
    for row in json.loads(raw)["matches"]:
        home_goals, away_goals = row["score"]["ft"]
        result = "H" if home_goals > away_goals else "A" if home_goals < away_goals else "D"
        matches.append(Match(date.fromisoformat(row["date"]), row["team1"], row["team2"], result))
    return sorted(matches, key=lambda match: match.key)


def evaluate(folder: Path) -> dict:
    seasons = {season: load_season(folder, season) for season in DIGESTS}
    warmup = [match for season in WARMUP for match in seasons[season]]
    frequencies = Counter(match.result for match in warmup)
    baseline = tuple(frequencies[side] / len(warmup) for side in SIDES)
    timeline = Timeline([match for season in DIGESTS for match in seasons[season]])

    overall_elo, overall_frequency = Scores(), Scores()
    by_season = {}
    for season in EVALUATION:
        elo, frequency = Scores(), Scores()
        for match in seasons[season]:
            ratings = timeline.before(match.day)
            if not ratings.ready(match.home, match.away, match.day):
                continue
            forecast = ratings.forecast(match.home, match.away)
            elo.add(forecast, match.result)
            frequency.add(baseline, match.result)
            overall_elo.add(forecast, match.result)
            overall_frequency.add(baseline, match.result)
        by_season[season] = {
            "fixtures": len(seasons[season]),
            "elo_davidson": elo.summary(),
            "fixed_frequency": frequency.summary(),
        }

    return {
        "study": "Match outcomes only. No bookmaker quotes or wagers.",
        "warmup_matches": len(warmup),
        "warmup_outcomes": {side: frequencies[side] for side in SIDES},
        "fixed_probabilities": dict(zip(SIDES, baseline)),
        "seasons": by_season,
        "overall": {
            "fixtures": sum(len(seasons[season]) for season in EVALUATION),
            "elo_davidson": overall_elo.summary(),
            "fixed_frequency": overall_frequency.summary(),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="directory with the five season JSON files")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.folder), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
