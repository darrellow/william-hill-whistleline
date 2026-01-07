"""Rebuild the October 2021 EPL sample from three local, pinned JSON files."""
import argparse
import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


SOURCES = {
    "sample.json": "3154e5e1500263ae15af55c0f802e9fdb1127eea6d5829a7091289653b62b4dc",
    "before.json": "21ddf26b48469da530c51ccc4857bf1a534bda3aed08766b55185efb142e9a20",
    "season.json": "fbdfd426fa18fa2f8630b77de87c082734da495ac4668d6d72f29f76b73b9564",
}
COLUMNS = ["date", "home", "away", "result", "wh_home", "wh_draw", "wh_away"]


def load_source(folder, name):
    payload = (folder / name).read_bytes()
    if hashlib.sha256(payload).hexdigest() != SOURCES[name]:
        raise ValueError(f"{name} does not match the published study input hash")
    return json.loads(payload)


def team_name(name):
    return name.removesuffix(" FC").replace(" & ", " and ")


def export(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda row: (row["date"], row["home"], row["away"])))


def prepare(inputs, output):
    archive = load_source(inputs, "sample.json")
    snapshot = datetime.fromisoformat(archive["timestamp"].replace("Z", "+00:00"))
    matches = load_source(inputs, "before.json")["matches"] + load_source(inputs, "season.json")["matches"]
    results = {}
    history = []
    for match in matches:
        home, away = team_name(match["team1"]), team_name(match["team2"])
        home_goals, away_goals = match["score"]["ft"]
        result = "H" if home_goals > away_goals else "A" if home_goals < away_goals else "D"
        row = dict(date=match["date"], home=home, away=away, result=result)
        key = (match["date"], home, away)
        if key in results:
            raise ValueError(f"duplicate result for {key}")
        results[key] = (row, match.get("time"))
        # Restrict training to completed calendar days before the UTC capture date.
        if match["date"] < snapshot.date().isoformat():
            history.append(row)

    cohort = []
    for event in archive["data"]:
        kickoff = datetime.fromisoformat(event["commence_time"].replace("Z", "+00:00"))
        local_time = kickoff.astimezone(ZoneInfo("Europe/London"))
        home, away = event["home_team"], event["away_team"]
        key = (local_time.date().isoformat(), home, away)
        row, expected_time = results[key]
        if expected_time != local_time.strftime("%H:%M"):
            raise ValueError(f"kickoff mismatch for {key}")

        book, = (entry for entry in event["bookmakers"] if entry["key"] == "williamhill")
        updated = datetime.fromisoformat(book["last_update"].replace("Z", "+00:00"))
        if not updated <= snapshot < kickoff:
            raise ValueError(f"quote outside the observation window for {key}")
        market, = (entry for entry in book["markets"] if entry["key"] == "h2h")
        odds = {outcome["name"]: outcome["price"] for outcome in market["outcomes"]}
        if odds.keys() != {home, "Draw", away}:
            raise ValueError(f"incomplete 1X2 market for {key}")
        cohort.append(dict(row, wh_home=odds[home], wh_draw=odds["Draw"], wh_away=odds[away]))

    output.mkdir(parents=True, exist_ok=True)
    export(output / "history.csv", history)
    export(output / "cohort.csv", cohort)
    print(f"{len(history)} prior results, {len(cohort)} quoted fixtures at {archive['timestamp']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, help="directory with before.json, season.json and sample.json")
    parser.add_argument("output", type=Path, help="directory for history.csv and cohort.csv")
    args = parser.parse_args()
    prepare(args.inputs, args.output)


if __name__ == "__main__":
    main()
