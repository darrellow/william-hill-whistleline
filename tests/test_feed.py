import io
import json
import unittest
from copy import deepcopy
from datetime import datetime, timezone
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

from whistleline.feed import FeedError, fetch_fixtures, parse_fixtures


NOW = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)


def event():
    return {
        "id": "test_match", "sport_key": "soccer_epl",
        "commence_time": "2026-01-10T16:00:00+01:00",
        "home_team": "North Town", "away_team": "South City",
        "bookmakers": [{
            "key": "williamhill", "last_update": "2026-01-10T11:57:00Z",
            "markets": [{
                "key": "h2h", "last_update": "2026-01-10T11:55:00Z",
                "outcomes": [
                    {"name": "South City", "price": 2.45},
                    {"name": "Draw", "price": 3.25},
                    {"name": "North Town", "price": 2.1},
                ],
            }],
        }],
    }


class FeedTests(unittest.TestCase):
    def test_selects_target_and_orders_outcomes_by_name(self):
        fixture = event()
        book = fixture["bookmakers"][0]
        other = deepcopy(book)
        other["key"] = "williamhill_us"
        other["markets"][0]["outcomes"][0]["price"] = 99
        fixture["bookmakers"].insert(0, other)
        self.assertEqual(parse_fixtures([fixture], now=NOW), [{
            "fixture_id": "test_match", "kickoff": "2026-01-10T15:00:00Z",
            "home": "North Town", "away": "South City", "home_odds": 2.1,
            "draw_odds": 3.25, "away_odds": 2.45, "quoted_at": "2026-01-10T11:55:00Z",
        }])

    def test_uses_book_timestamp_if_market_has_none(self):
        fixture = event()
        del fixture["bookmakers"][0]["markets"][0]["last_update"]
        self.assertEqual(parse_fixtures([fixture], now=NOW)[0]["quoted_at"], "2026-01-10T11:57:00Z")

    def test_skips_started_wrong_competition_and_missing_target(self):
        started, foreign, other = event(), event(), event()
        started["commence_time"] = NOW.isoformat()
        foreign["sport_key"] = "soccer_spain_la_liga"
        other["bookmakers"][0]["key"] = "williamhill_us"
        self.assertEqual(parse_fixtures([started, foreign, other], now=NOW), [])

    def test_rejects_bad_price_or_outcomes_and_period_markets(self):
        variants = [
            ("key", "h2h_h1"), ("outcomes", []), ("outcomes", None),
            ("last_update", "2026-01-10T12:00:00"),
        ]
        for field, value in variants:
            with self.subTest(field=field, value=value):
                fixture = event()
                fixture["bookmakers"][0]["markets"][0][field] = value
                self.assertEqual(parse_fixtures([fixture], now=NOW), [])
        for field, value in [
            ("name", "Draw"), ("name", None), ("price", float("inf")), ("price", 1),
            ("price", True), ("price", "2.45"), ("price", float("nan")),
        ]:
            with self.subTest(field=field, value=value):
                fixture = event()
                fixture["bookmakers"][0]["markets"][0]["outcomes"][0][field] = value
                self.assertEqual(parse_fixtures([fixture], now=NOW), [])

    def test_validates_inputs_and_ambiguity(self):
        with self.assertRaises(FeedError):
            parse_fixtures({}, now=NOW)
        with self.assertRaises(FeedError):
            parse_fixtures([], "soccer_../../test", now=NOW)
        with self.assertRaises(FeedError):
            parse_fixtures([], now=datetime(2026, 1, 10))
        with self.assertRaisesRegex(FeedError, "Duplicate"):
            parse_fixtures([event(), event()], now=NOW)
        fixture = event()
        fixture["bookmakers"].append(deepcopy(fixture["bookmakers"][0]))
        self.assertEqual(parse_fixtures([fixture], now=NOW), [])

    def test_sorts_by_kickoff_then_id(self):
        first, second, third = event(), event(), event()
        first["id"], second["id"], third["id"] = "a", "b", "c"
        first["commence_time"] = "2026-01-10T15:00:00.01Z"
        rows = parse_fixtures([third, first, second], now=NOW)
        self.assertEqual([row["fixture_id"] for row in rows], ["b", "c", "a"])

    @patch.dict("os.environ", {"WHISTLELINE_ODDS_API_KEY": "test-only"})
    @patch("whistleline.feed.urlopen")
    def test_fetch_scopes_market_and_keeps_secret_out_of_url(self, open_url):
        open_url.return_value = io.BytesIO(json.dumps([event()]).encode())
        self.assertEqual(len(fetch_fixtures(now=NOW)), 1)
        request = open_url.call_args.args[0]
        url = urlsplit(request.full_url)
        self.assertEqual((url.scheme, url.netloc), ("https", "api.the-odds-api.com"))
        self.assertEqual(url.path, "/v4/sports/soccer_epl/odds")
        params = parse_qs(url.query)
        self.assertEqual(params["markets"], ["h2h"])
        self.assertEqual(params["bookmakers"], ["williamhill"])
        self.assertEqual(params["oddsFormat"], ["decimal"])
        self.assertEqual(params["commenceTimeFrom"], ["2026-01-10T12:00:00Z"])
        self.assertNotIn("test-only", request.full_url)
        self.assertEqual(request.unredirected_hdrs.get("X-api-key"), "test-only")

    @patch.dict("os.environ", {"WHISTLELINE_ODDS_API_KEY": ""})
    @patch("whistleline.feed.urlopen")
    def test_missing_credentials_do_not_make_request(self, open_url):
        with self.assertRaisesRegex(FeedError, "WHISTLELINE_ODDS_API_KEY"):
            fetch_fixtures(now=NOW)
        open_url.assert_not_called()

    @patch.dict("os.environ", {"WHISTLELINE_ODDS_API_KEY": "test-only"})
    @patch("whistleline.feed.urlopen")
    def test_http_and_payload_errors_are_safe_to_print(self, open_url):
        for error in [HTTPError("test-only", 429, "test-only", {}, io.BytesIO()), URLError("test-only")]:
            open_url.side_effect = error
            with self.assertRaises(FeedError) as caught:
                fetch_fixtures(now=NOW)
            self.assertNotIn("test-only", str(caught.exception))
        open_url.side_effect = None
        open_url.return_value = io.BytesIO(b"malformed payload test-only")
        with self.assertRaisesRegex(FeedError, "invalid JSON"):
            fetch_fixtures(now=NOW)


if __name__ == "__main__":
    unittest.main()
