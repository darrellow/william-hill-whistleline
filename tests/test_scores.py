import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from whistleline.feed import FeedError
from whistleline.scores import fetch_scores, parse_scores


def finished(sport="soccer_epl"):
    return {
        "id": "test_match", "sport_key": sport,
        "last_update": "2026-01-08T17:10:00Z",
        "commence_time": "2026-01-08T16:00:00+01:00", "completed": True,
        "home_team": "North Town", "away_team": "South City",
        "scores": [{"name": "South City", "score": "0"}, {"name": "North Town", "score": "2"}],
    }


NOW = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)


class ScoreTests(unittest.TestCase):
    def test_derives_each_result_by_team_name(self):
        for home_goals, away_goals, result in [(2, "0", "H"), ("1", 1, "D"), (0, "2", "A")]:
            with self.subTest(result=result):
                fixture = finished()
                fixture["scores"][1]["score"], fixture["scores"][0]["score"] = home_goals, away_goals
                self.assertEqual(parse_scores([fixture], now=NOW), [{
                    "fixture_id": "test_match", "kickoff": "2026-01-08T15:00:00Z",
                    "home": "North Town", "away": "South City", "result": result,
                }])

    def test_skips_live_and_unrelated_and_future(self):
        for field, value in [
            ("completed", False), ("completed", 1), ("completed", "true"),
            ("sport_key", "soccer_italy_serie_a"), ("commence_time", NOW.isoformat()),
            ("scores", None), ("scores", []), ("last_update", None),
            ("last_update", "2026-01-11T00:00:00Z"),
        ]:
            with self.subTest(field=field, value=value):
                fixture = finished()
                fixture[field] = value
                self.assertEqual(parse_scores([fixture], now=NOW), [])

    def test_requires_two_matching_teams_and_unsigned_exact_integers(self):
        for field, value in [
            ("score", True), ("score", 1.0), ("score", -1), ("score", "2-1"),
            ("score", "W"), ("score", None), ("name", "North Town"), ("name", "Other"),
        ]:
            with self.subTest(field=field, value=value):
                fixture = finished()
                fixture["scores"][0][field] = value
                self.assertEqual(parse_scores([fixture], now=NOW), [])
        fixture = finished()
        fixture["scores"].pop()
        self.assertEqual(parse_scores([fixture], now=NOW), [])

    def test_ambiguous_or_malformed_response_fails_closed(self):
        with self.assertRaises(FeedError):
            parse_scores({}, now=NOW)
        with self.assertRaisesRegex(FeedError, "Duplicate"):
            parse_scores([finished(), finished()], now=NOW)

    @patch("whistleline.scores._utcnow", return_value=NOW)
    @patch("whistleline.scores._request_json")
    def test_requests_three_day_window_for_selected_competition(self, read, _clock):
        for sport in ("soccer_italy_serie_a", "soccer_germany_bundesliga"):
            with self.subTest(sport=sport):
                read.return_value = [finished(sport)]
                self.assertEqual(fetch_scores(sport)[0]["result"], "H")
                read.assert_called_with(sport, "scores", {"daysFrom": "3", "dateFormat": "iso"})


if __name__ == "__main__":
    unittest.main()
