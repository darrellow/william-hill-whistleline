"""Convert a locally supplied Football-Data season to the replay schema."""

import csv
from datetime import datetime
from pathlib import Path
from typing import TextIO

LEAGUES = {
    "epl": ("soccer_epl", "E0", "Europe/London"),
    "serie-a": ("soccer_italy_serie_a", "I1", "Europe/Rome"),
    "bundesliga": ("soccer_germany_bundesliga", "D1", "Europe/Berlin"),
}
FIELDS = ("date", "home", "away", "result", "wh_home", "wh_draw", "wh_away")


def convert(path: Path, output: TextIO, league: str):
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        odds = ("WHH", "WHD", "WHA")
        required = {"Div", "Date", "HomeTeam", "AwayTeam", "FTR", *odds}
        if missing := required - set(reader.fieldnames or ()):
            raise ValueError(f"{path}: missing columns {sorted(missing)}")
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(FIELDS)
        for row in reader:
            if row["Div"] != LEAGUES[league][1] or not row["FTR"]:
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
