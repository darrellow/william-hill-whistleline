import unittest
from dataclasses import dataclass, replace

from whistleline.projection import project


@dataclass(frozen=True)
class Quote:
    odds: float = 2.0
    stake_cents: int = 100
    probability: float = 0.6
    market_probability: float = 0.45


class ProjectionTests(unittest.TestCase):
    def test_exact_expectation_and_simulation_for_one_binary_pick(self):
        quote = Quote()
        result = project(iter([quote]), draws=10000, seed=3)
        self.assertEqual(result["ticket_count"], 1)
        self.assertEqual(result["turnover_cents"], 100)
        self.assertEqual(result["draws"], 10000)
        self.assertEqual(result["seed"], 3)
        for scenario, expected, roi, loss_rate in [
            ("market", -10, -0.1, 0.55), ("blend", 20, 0.2, 0.40)
        ]:
            with self.subTest(scenario=scenario):
                summary = result[scenario]
                self.assertAlmostEqual(summary["expected_profit_cents"], expected)
                self.assertAlmostEqual(summary["expected_roi"], roi)
                self.assertEqual((summary["profit_p05_cents"], summary["profit_p95_cents"]), (-100, 100))
                self.assertEqual((summary["roi_p05"], summary["roi_p95"]), (-1, 1))
                self.assertAlmostEqual(summary["loss_probability"], loss_rate, delta=0.025)

    def test_repeatable_and_equal_scenarios_when_probabilities_match(self):
        quotes = [Quote(market_probability=0.6)] * 3
        first = project(quotes, draws=270, seed=4)
        self.assertEqual(first, project(quotes, draws=270, seed=4))
        self.assertEqual(first["blend"], first["market"])

    def test_rounding_and_zero_profit_and_outcomes_are_never_needed(self):
        # A winning 1-cent ticket at 1.50 pays 2 cents after half-up rounding.
        certain = Quote(odds=1.5, stake_cents=1, probability=1.0, market_probability=0.0)
        never = replace(certain, probability=0)
        report = project([certain, never], draws=1)
        self.assertEqual(report["blend"]["expected_profit_cents"], 0)
        self.assertEqual(report["blend"]["loss_probability"], 0)
        self.assertEqual(report["market"]["loss_probability"], 1)
        self.assertEqual(report["market"]["profit_p05_cents"], -2)

    def test_empty_basket_has_no_performance_prediction(self):
        result = project([])
        self.assertEqual(result["ticket_count"], 0)
        self.assertEqual(result["turnover_cents"], 0)
        for scenario in ("market", "blend"):
            self.assertTrue(all(value is None for value in result[scenario].values()))

    def test_rejects_bad_inputs(self):
        for draws in (True, 0, 1.5):
            with self.subTest(draws=draws), self.assertRaises(ValueError):
                project([], draws=draws)
        with self.assertRaises(ValueError):
            project([], seed=None)
        for overrides in [
            {"probability": float("nan")}, {"market_probability": -0.1}, {"stake_cents": 0},
            {"stake_cents": 0.2}, {"odds": float("inf")}, {"odds": 1.0},
        ]:
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                project([replace(Quote(), **overrides)])


if __name__ == "__main__":
    unittest.main()
