import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from whistleline.ledger import Ledger


PLACED = "2024-12-01T14:00:00Z"
KICKOFF = "2024-12-01T15:00:00Z"
FINAL = "2024-12-01T17:00:00Z"


def order(ledger, fixture="first", **overrides):
    fields = dict(fixture_id=fixture, home="North", away="South", kickoff=KICKOFF,
                  quoted_at=PLACED, side="H", odds="2.005", probability=0.56,
                  fraction=0.25, as_of=PLACED)
    return ledger.place(**(fields | overrides))


class LedgerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "paper.sqlite"

    def test_rounding_profit_and_idempotence_after_restart(self):
        with Ledger(self.path, 10_099) as book:
            self.assertEqual(order(book), 100)
            self.assertEqual(order(book), 0)
        with Ledger(self.path) as book:
            self.assertEqual(order(book, as_of=FINAL), 0)
            self.assertEqual(book.status(), {"cash_cents": 9_999, "reserved_cents": 100,
                                            "equity_cents": 10_099, "open_bets": 1, "settled_bets": 0})
            self.assertTrue(book.settle("first", "H", FINAL))
            self.assertFalse(book.settle("first", "H", FINAL))
            with self.assertRaises(ValueError):
                book.settle("first", "A", FINAL)
            self.assertEqual(book.status(), {"cash_cents": 10_200, "reserved_cents": 0,
                                            "equity_cents": 10_200, "open_bets": 0, "settled_bets": 1})

    def test_reservations_loss_void_and_floor(self):
        with Ledger(self.path, 10_099) as book:
            self.assertEqual(order(book, "small", fraction=0.001), 10)
            self.assertEqual(order(book, "tiny", fraction=0.00001), 0)
            for idx in range(4):
                self.assertEqual(order(book, str(idx)), 100)
            self.assertEqual(order(book, "last"), 94)
            self.assertEqual(order(book, "over"), 0)
            self.assertEqual(book.status()["reserved_cents"], 504)
            self.assertTrue(book.settle("small", "V", FINAL))
            self.assertTrue(book.settle("0", "D", FINAL))
            self.assertEqual(book.status()["reserved_cents"], 394)
            self.assertEqual(book.status()["equity_cents"], 9_999)

    def test_input_cutoffs_and_transaction_rollback(self):
        with Ledger(self.path) as book:
            for invalid in (
                {"quoted_at": "2024-12-01T13:29:59Z"},
                {"quoted_at": "2024-12-01T14:00:01Z"},
                {"kickoff": PLACED}, {"quoted_at": "2024-12-01T13:59:00"},
                {"side": "X"}, {"fixture_id": ""}, {"odds": float("nan")},
                {"probability": 1.01}, {"fraction": -0.5},
            ):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    order(book, **invalid)
            self.assertEqual(order(book, quoted_at="2024-12-01T14:30:00+01:00"), 1000)
            for fixture, result, as_of in (("bad", "H", FINAL), ("first", "D", PLACED), ("first", "X", FINAL)):
                with self.subTest(fixture=fixture, result=result), self.assertRaises(ValueError):
                    book.settle(fixture, result, as_of)
            self.assertEqual(book.status()["open_bets"], 1)

    def test_concurrent_orders_share_capacity_and_fixture_ids(self):
        def place(fixture):
            with Ledger(self.path) as book:
                return order(book, fixture)

        with ThreadPoolExecutor(max_workers=8) as pool:
            amounts = list(pool.map(place, ["same"] * 8))
            self.assertEqual(sum(amounts), 1000)
            amounts = list(pool.map(place, map(str, range(16))))
            self.assertEqual(sum(amounts), 4000)
        with Ledger(self.path) as book:
            self.assertEqual(book.status(), {"cash_cents": 95_000, "reserved_cents": 5000,
                                            "equity_cents": 100_000, "open_bets": 5, "settled_bets": 0})
