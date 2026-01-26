import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from whistleline.cli import main
from whistleline.cycle import reconcile
from whistleline.feed import FeedError
from whistleline.ledger import Ledger
from whistleline.scores import parse_scores

DEMO = Path(__file__).resolve().parents[1] / "examples" / "demo"
FIRST = "2026-01-03T14:00:00Z"
FINAL = "2026-01-03T17:15:00Z"


class RunnerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "paper.sqlite"
        self.run_args = ["run", "--history", str(DEMO / "history.csv"), "--db", str(self.db)]

    def cycle(self, instant, odds="odds.json", scores="scores.json"):
        stream = io.StringIO()
        with redirect_stdout(stream):
            main([*self.run_args, "--as-of", instant, "--odds-json", str(DEMO / odds),
                  "--scores-json", str(DEMO / scores)])
        return json.loads(stream.getvalue())

    def test_run_restart_score_and_repeat_with_same_ledger(self):
        self.assertEqual(self.cycle(FIRST)["wallet"]["reserved_cents"], 1000)
        self.assertEqual(self.cycle(FIRST)["wallet"]["open_bets"], 1)
        self.assertEqual(self.cycle("2026-01-03T15:15:00Z")["settled"], 0)
        self.assertEqual(self.cycle(FINAL)["wallet"]["cash_cents"], 103000)
        self.assertEqual(self.cycle(FINAL)["settled"], 0)
        with Ledger(self.db) as ledger:
            self.assertEqual(ledger.tickets()[0]["payout_cents"], 4000)
            with self.assertRaisesRegex(ValueError, "later observation"):
                with ledger.observation(datetime.fromisoformat(FIRST)):
                    self.fail("backward observation should be rejected")

    def test_stale_price_and_untrained_opponent_abstain(self):
        self.assertEqual(self.cycle("2026-01-03T14:26:00Z")["decisions"][0]["status"], "stale_or_future_quote")
        file = Path(self.db).with_suffix(".csv")
        file.write_text("date,home,away,result\n")
        self.run_args[2] = str(file)
        self.assertEqual(self.cycle("2026-01-03T14:26:00Z")["wallet"]["open_bets"], 0)
        # Fresh price, empty form history.
        odds = json.loads((DEMO / "odds.json").read_text())
        odds[0]["bookmakers"][0]["last_update"] = "2026-01-03T14:26:00Z"
        quote_file = file.with_suffix(".json")
        quote_file.write_text(json.dumps(odds))
        result = self.cycle("2026-01-03T14:26:00Z", str(quote_file))
        self.assertEqual(result["decisions"][0]["status"], "insufficient_history")

    def test_conflicting_cached_final_is_reported_without_replacing_result(self):
        self.cycle(FIRST)
        self.cycle(FINAL)
        now = datetime.fromisoformat(FINAL)
        row, = parse_scores(json.loads((DEMO / "scores.json").read_text()), now=now)
        with Ledger(self.db) as ledger:
            other = dict(row, fixture_id="second", home="Other")
            result = reconcile(ledger, [dict(row, result="A"), other], now)
            self.assertEqual(result["review_fixture_ids"], ["demo-round-nine"])
            self.assertEqual(len(ledger.finals()), 2)
            self.assertEqual(ledger.tickets()[0]["result"], "H")

    def test_score_is_durable_if_the_odds_endpoint_is_down(self):
        self.cycle(FIRST)
        rows = parse_scores(json.loads((DEMO / "scores.json").read_text()),
                            now=datetime.fromisoformat(FINAL))
        with (patch("whistleline.cli.datetime") as clock,
              patch.dict("os.environ", {"WHISTLELINE_ODDS_API_KEY": "test"}),
              patch("whistleline.cli.fetch_scores", return_value=rows),
              patch("whistleline.cli.fetch_fixtures", side_effect=FeedError("offline")),
              patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(SystemExit)):
            clock.now.return_value = datetime.fromisoformat(FINAL)
            main(self.run_args)
        with Ledger(self.db) as ledger:
            self.assertEqual(ledger.status()["settled_bets"], 1)
