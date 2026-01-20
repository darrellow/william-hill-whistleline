import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from whistleline.import_csv import convert_openfootball


class ImportTests(unittest.TestCase):
    def test_completed_score_encodings_and_unplayed_matches(self):
        fixture = {"team1": "North FC", "team2": "Town & Vale FC", "date": "2025-01-03"}
        matches = [fixture, {**fixture, "score": {"ht": [1, 0]}},
                   {**fixture, "score": [0, 0]}, {**fixture, "score": {"ft": [1, 0]}}]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "season.json"
            path.write_text(json.dumps({"name": "English Premier League 2024/25", "matches": matches}))
            output = io.StringIO()
            convert_openfootball(path, output)
            reader = csv.DictReader(io.StringIO(output.getvalue()))
            self.assertEqual([(r["home"], r["away"], r["result"]) for r in reader],
                             [("North", "Town and Vale", "D"), ("North", "Town and Vale", "H")])
