"""Convert a locally supplied Football-Data season to the replay schema."""

import csv
import json
from datetime import date, datetime
from pathlib import Path
from typing import TextIO

FIELDS = ("date", "home", "away", "result", "wh_home", "wh_draw", "wh_away")


def convert(path: Path, output: TextIO):
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        odds = ("WHH", "WHD", "WHA")
        required = {"Div", "Date", "HomeTeam", "AwayTeam", "FTR", *odds}
        if missing := required - set(reader.fieldnames or ()):
            raise ValueError(f"{path}: missing columns {sorted(missing)}")
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(FIELDS)
        for row in reader:
            if row["Div"] != "E0" or not row["FTR"]:
                continue
            stamp = row["Date"].strip()
            fmt = "%d/%m/%Y" if len(stamp.split("/")[-1]) == 4 else "%d/%m/%y"
            try:
                day = datetime.strptime(stamp, fmt).date()
                if row["FTR"] not in ("H", "D", "A"):
                    raise ValueError("unrecognized full-time result")
                writer.writerow((day, row["HomeTeam"], row["AwayTeam"], row["FTR"],
                                 *(row[key] for key in odds)))
            except (TypeError, ValueError) as error:
                raise ValueError(f"{path}:{reader.line_num}: {error}") from error


def convert_openfootball(path: Path, output: TextIO):
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict) or not str(payload.get("name", "")).startswith(("English Premier League ", "Premier League ")):
        raise ValueError(f"{path}: expected an OpenFootball English Premier League season")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(FIELDS)
    if not isinstance(payload.get("matches"), list):
        raise ValueError(f"{path}: expected a matches array")
    for index, row in enumerate(payload["matches"], 1):
        try:
            score = row.get("score")
            full_time = score.get("ft") if isinstance(score, dict) else score
            if full_time is None:
                continue
            home_goals, away_goals = full_time
            if any(type(n) is not int or n < 0 for n in (home_goals, away_goals)):
                raise ValueError("invalid full-time score")
            home, away = (row[key].strip().removesuffix(" FC").replace(" & ", " and ") for key in ("team1", "team2"))
            result = "H" if home_goals > away_goals else "A" if home_goals < away_goals else "D"
            writer.writerow((date.fromisoformat(row["date"]), home, away, result, "", "", ""))
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise ValueError(f"{path}: fixture {index}: {error}") from error
