import csv
import io
import math
import tempfile
import unittest
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

from whistleline.history import Match, read_aliases, read_history
from whistleline.import_csv import convert
from whistleline.market import Prices
from whistleline.ratings import Ratings, Timeline
from whistleline.replay import backtest
from whistleline.strategy import probabilities, select


DAY = date(2025, 1, 25)
LONG_HOME = Prices(10.0, 2.0, 2.0)


def training(pair_count=1):
    return [
        Match(DAY - timedelta(days=lag), f"Home {i}", f"Away {i}", "D")
        for lag in range(8, 16)
        for i in range(pair_count)
    ]


class MarketStrategyTests(unittest.TestCase):
    def test_normalization_and_blend_preserve_the_three_outcomes(self):
        prices = Prices(2, 4, 3)
        self.assertAlmostEqual(prices.book, 13 / 12)
        normalized = prices.probabilities()
        for actual, expected in zip(normalized, [6 / 13, 3 / 13, 4 / 13]):
            self.assertAlmostEqual(actual, expected)
        blend = probabilities((0.6, 0.1, 0.3), prices)
        self.assertAlmostEqual(sum(blend), 1)
        self.assertAlmostEqual(blend[1], (0.1 + 3 / 13) / 2)
        for bad in (1, 0, float("nan"), float("inf")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Prices(2, bad, 3)

    def test_selects_largest_expected_return_and_scales_kelly(self):
        prices = Prices(2, 3, 5)
        self.assertIsNone(select((0.51, 0.30, 0.19), prices))
        pick = select((0.52, 0.27, 0.21), prices)
        self.assertEqual(pick.side, "A")
        self.assertAlmostEqual(pick.edge, 0.05)
        self.assertAlmostEqual(pick.fraction, 0.25 * 0.05 / 4)
        self.assertEqual(select((0.7, 0.2, 0.1), prices).fraction, 0.01)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def write(self, name, contents):
        path = self.directory / name
        path.write_text(contents, encoding="utf-8")
        return path

    def test_merge_prefers_complete_target_price_after_aliasing(self):
        aliases = read_aliases(self.write("aliases.csv", "source,canonical\nN. Town,North Town\n"))
        header = "date,home,away,result,wh_home,wh_draw,wh_away\n"
        partial = self.write("partial.csv", header +
                             "2025-01-21,N. Town,South,D,2,,3\n2025-01-20,West,East,A,1.8,3.8,\n")
        complete = self.write("complete.csv", header + "2025-01-21,North Town,South,D,2,4,3\n")
        for order in ([partial, complete], [complete, partial]):
            west, north = read_history(order, aliases)
            self.assertEqual((west.result, west.prices), ("A", None))
            self.assertEqual((north.home, north.prices), ("North Town", Prices(2, 4, 3)))
        for bad_row in ("2025-01-21,N. Town,South,A,2,4,3", "2025-01-21,N. Town,South,D,3,4,2"):
            conflicting = self.write("bad.csv", header + bad_row + "\n")
            with self.subTest(row=bad_row), self.assertRaises(ValueError):
                read_history([complete, conflicting], aliases)

    def test_archived_league_conversion_uses_wh_preclose_triplet(self):
        archive = self.write("raw.csv",
            "Div,Date,HomeTeam,AwayTeam,FTR,WHH,WHD,WHA,WHCH,WHCD,WHCA,B365H\n"
            "E0,01/01/25,East,West,H,2,4,3,8,2,2,9\n"
            "E0,02/01/2025,North,South,D,1.7,,4.5,2,3,3,3\n"
            "I1,03/01/25,Town,City,A,3,3,2,2,4,3,3\n"
            "E0,05/01/25,City,North,,3,3,2,3,3,2,3\n")
        converted = io.StringIO()
        convert(archive, converted, "epl")
        rows = list(csv.DictReader(io.StringIO(converted.getvalue())))
        self.assertEqual([row["date"] for row in rows], ["2025-01-01", "2025-01-02"])
        self.assertEqual([rows[0][field] for field in ("wh_home", "wh_draw", "wh_away")], ["2", "4", "3"])
        self.assertEqual(rows[1]["wh_draw"], "")


class RatingTests(unittest.TestCase):
    def test_embargo_boundary_and_inactive_teams(self):
        extra = Match(DAY - timedelta(days=7), "Home 0", "Away 0", "H")
        timeline = Timeline([extra] + training())
        first = timeline.before(DAY)
        self.assertTrue(first.ready("Home 0", "Away 0", DAY))
        self.assertFalse(first.ready("Home 0", "New club", DAY))
        self.assertEqual(first.played["home 0"], 8)
        forecast = first.forecast("Home 0", "Away 0")
        following = timeline.before(DAY + timedelta(days=1))
        self.assertEqual(following.played["home 0"], 9)
        self.assertGreater(following.forecast("Home 0", "Away 0")[0], forecast[0])
        self.assertFalse(following.ready("Home 0", "Away 0", DAY + timedelta(days=121)))
        with self.assertRaises(ValueError):
            timeline.before(DAY)

    def test_same_day_rating_updates_use_opening_ratings(self):
        matches = [Match(DAY, "A", "B", "H"), Match(DAY, "B", "C", "A")]
        normal, reverse = Ratings(), Ratings()
        normal.observe_day(matches)
        reverse.observe_day(matches[::-1])
        self.assertEqual(normal.rating, reverse.rating)
        self.assertAlmostEqual(sum(normal.rating.values()), 4500)


class ReplayTests(unittest.TestCase):
    def test_same_day_exposure_and_both_scores_cover_all_eligible_games(self):
        slate = [Match(DAY, f"Home {i}", f"Away {i}", "H" if i % 2 == 0 else "A", LONG_HOME)
                 for i in range(6)]
        missing_quote = Match(DAY, "Home 6", "Away 6", "A")
        unready = Match(DAY, "Debut", "Away 6", "H", LONG_HOME)
        history = training(7) + slate + [missing_quote, unready]
        run = backtest(history[::-1], DAY, DAY)
        self.assertEqual(run.tickets, backtest(history, DAY, DAY).tickets)
        self.assertEqual((run.fixtures, run.quoted), (8, 7))
        self.assertEqual((run.model.matches, run.market.matches), (6, 6))
        self.assertEqual([t.home for t in run.tickets], [f"Home {i}" for i in range(5)])
        self.assertEqual([t.stake_cents for t in run.tickets], [1000] * 5)
        self.assertEqual(run.risk_skips, 1)
        base = LONG_HOME.probabilities()
        model = probabilities(Timeline(training(7)).before(DAY).forecast("Home 0", "Away 0"), LONG_HOME)
        for score, probs in ((run.market, base), (run.model, model)):
            self.assertAlmostEqual(score.summary()["log_loss"], -(math.log(probs[0]) + math.log(probs[2])) / 2)
        self.assertEqual(run.summary()["staked_cents"], 5000)
        self.assertEqual(run.final_cents, 125_000)

    def test_decisions_ignore_current_and_future_results(self):
        current = Match(DAY, "Home 0", "Away 0", "H", LONG_HOME)
        recent = replace(current, day=DAY - timedelta(days=2))
        late = replace(current, day=DAY + timedelta(days=1))
        original = training() + [current, recent, late]
        changed = training() + [replace(match, result="A") for match in (current, recent, late)]
        first = backtest(original, DAY, DAY).tickets
        second = backtest(changed, DAY, DAY).tickets
        self.assertEqual(len(first), 1)
        self.assertEqual(first, [replace(ticket, result="H") for ticket in second])
        self.assertGreater(first[0].profit_cents, 0)
        self.assertLess(second[0].profit_cents, 0)

    def test_no_bets_has_undefined_turnover_roi_and_flat_equity(self):
        market = Match(DAY, "Home 0", "Away 0", "D", Prices(1.2, 1.2, 1.2))
        report = backtest(training() + [market], DAY, DAY).summary()
        self.assertEqual(report["model_scores"]["matches"], 1)
        self.assertEqual(report["bets"], 0)
        self.assertEqual(report["profit_cents"], 0)
        self.assertEqual(report["bankroll_return"], 0)
        self.assertIsNone(report["turnover_roi"])
