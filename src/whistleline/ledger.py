"""Durable reservations and settlement for a single paper bankroll."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP, localcontext


_SIDES = ("H", "D", "A")
_MAX_CENTS = 2**63 - 1
_MAX_QUOTE_AGE = timedelta(minutes=30)


def _instant(value):
    if isinstance(value, str):
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("timestamps must include a UTC offset")
    return value.astimezone(timezone.utc)


def _decimal(value, name):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"{name} must be a finite number") from error
    if not number.is_finite():
        raise ValueError(f"{name} must be a finite number")
    return number


def _scaled_cents(cents, multiplier, rounding):
    # Preserve all input digits through multiplication, even near a half-cent.
    with localcontext() as context:
        context.prec = max(28, len(multiplier.as_tuple().digits) + 20)
        amount = Decimal(cents) * multiplier
        return int(amount.to_integral_value(rounding=rounding))


class Ledger:
    """Use one instance per connection, within a with statement."""

    def __init__(self, path, initial_cents=100000):
        if type(initial_cents) is not int or not 0 <= initial_cents <= _MAX_CENTS:
            raise ValueError("initial_cents must be a nonnegative SQLite integer")
        self.path = path
        self.initial_cents = initial_cents
        self._db = None

    def __enter__(self):
        self._db = sqlite3.connect(self.path, isolation_level=None, timeout=30)
        try:
            with self._transaction() as db:
                db.execute("""
                    CREATE TABLE IF NOT EXISTS wallet (
                        id INTEGER PRIMARY KEY CHECK(id = 1),
                        initial_cents INTEGER NOT NULL,
                        cash_cents INTEGER NOT NULL CHECK(cash_cents >= 0),
                        reserved_cents INTEGER NOT NULL CHECK(reserved_cents >= 0)
                    )
                """)
                db.execute("""
                    CREATE TABLE IF NOT EXISTS bets (
                        fixture_id TEXT PRIMARY KEY NOT NULL,
                        home TEXT NOT NULL, away TEXT NOT NULL,
                        kickoff TEXT NOT NULL, quoted_at TEXT NOT NULL, placed_at TEXT NOT NULL,
                        side TEXT NOT NULL, odds TEXT NOT NULL, probability TEXT NOT NULL,
                        fraction TEXT NOT NULL, stake_cents INTEGER NOT NULL CHECK(stake_cents > 0),
                        win_payout_cents INTEGER NOT NULL,
                        result TEXT, settled_at TEXT, payout_cents INTEGER
                    )
                """)
                db.execute("""
                    CREATE TABLE IF NOT EXISTS finals (
                        fixture_id TEXT PRIMARY KEY NOT NULL, home TEXT NOT NULL, away TEXT NOT NULL,
                        kickoff TEXT NOT NULL, result TEXT NOT NULL
                    )
                """)
                db.execute("CREATE TABLE IF NOT EXISTS observation (id INTEGER PRIMARY KEY, at TEXT NOT NULL)")
                db.execute("CREATE INDEX IF NOT EXISTS open_fixtures ON bets (fixture_id) WHERE result IS NULL")
                db.execute(
                    "INSERT OR IGNORE INTO wallet VALUES (1, ?, ?, 0)",
                    (self.initial_cents, self.initial_cents),
                )
        except BaseException:
            self._db.close()
            self._db = None
            raise
        return self

    def __exit__(self, exc_type, exc, traceback):
        self._db.close()
        self._db = None

    @contextmanager
    def _transaction(self):
        db = self._db
        if db.in_transaction:
            yield db
            return
        # Acquire the write lock before reading capacity or checking fixture IDs.
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def _advance(self, db, when):
        previous = db.execute("SELECT at FROM observation WHERE id = 1").fetchone()
        if previous and when < _instant(previous[0]):
            raise ValueError("the ledger has a later observation; use a separate ledger for replay")
        db.execute("INSERT OR REPLACE INTO observation VALUES (1, ?)", (when.isoformat(),))

    @contextmanager
    def observation(self, when):
        """Keep one feed observation and its reservations atomic across processes."""
        with self._transaction() as db:
            self._advance(db, _instant(when))
            yield

    def place(self, fixture_id, home, away, kickoff, quoted_at, side, odds,
              probability, fraction, as_of):
        """Return newly reserved cents. A fixture can have only one position."""
        if not all(isinstance(value, str) and value.strip() for value in (fixture_id, home, away)):
            raise ValueError("fixture_id, home and away must be nonempty strings")
        if side not in _SIDES:
            raise ValueError("side must be H, D or A")
        price = _decimal(odds, "odds")
        chance = _decimal(probability, "probability")
        sizing = _decimal(fraction, "fraction")
        if price <= 1 or price > _MAX_CENTS:
            raise ValueError("decimal odds must exceed one and fit in the ledger")
        if not 0 <= chance <= 1 or not 0 < sizing <= 1:
            raise ValueError("probability must be in [0, 1] and fraction in (0, 1]")
        start, quoted, now = map(_instant, (kickoff, quoted_at, as_of))
        with self._transaction() as db:
            if db.execute("SELECT 1 FROM bets WHERE fixture_id = ?", (fixture_id,)).fetchone():
                return 0
            if start <= now or not timedelta(0) <= now - quoted <= _MAX_QUOTE_AGE:
                raise ValueError("placement requires a future kickoff and a quote at most 30 minutes old")
            self._advance(db, now)
            cash, reserved = db.execute(
                "SELECT cash_cents, reserved_cents FROM wallet WHERE id = 1"
            ).fetchone()
            equity = cash + reserved
            stake = min(_scaled_cents(equity, sizing, ROUND_DOWN), equity // 100,
                        equity * 5 // 100 - reserved, cash)
            if stake <= 0:
                return 0
            payout = _scaled_cents(stake, price, ROUND_HALF_UP)
            open_profit = db.execute("""
                SELECT COALESCE(SUM(win_payout_cents - stake_cents), 0)
                FROM bets WHERE result IS NULL
            """).fetchone()[0]
            if equity + open_profit - stake + payout > _MAX_CENTS:
                raise ValueError("potential payout exceeds ledger capacity")
            db.execute("""
                INSERT INTO bets (fixture_id, home, away, kickoff, quoted_at, placed_at,
                                  side, odds, probability, fraction, stake_cents, win_payout_cents)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (fixture_id, home, away, start.isoformat(), quoted.isoformat(), now.isoformat(),
                  side, str(price), str(chance), str(sizing), stake, payout))
            db.execute("""
                UPDATE wallet SET cash_cents = cash_cents - ?, reserved_cents = reserved_cents + ?
                WHERE id = 1
            """, (stake, stake))
            return stake

    def settle(self, fixture_id, result, as_of):
        """Credit the winning gross payout, refund a void, or write off a loss."""
        if result not in (*_SIDES, "V"):
            raise ValueError("result must be H, D, A or V")
        now = _instant(as_of)
        with self._transaction() as db:
            record = db.execute("""
                SELECT kickoff, side, win_payout_cents, stake_cents, result FROM bets WHERE fixture_id = ?
            """, (fixture_id,)).fetchone()
            if record is None:
                raise ValueError(f"unknown fixture: {fixture_id}")
            kickoff, side, win_payout, stake, previous = record
            if now < _instant(kickoff):
                raise ValueError("settlement precedes kickoff")
            if previous is not None:
                if previous != result:
                    raise ValueError("fixture already settled with a different result")
                return False
            self._advance(db, now)
            payout = 0
            if result == "V":
                payout = stake
            elif side == result:
                payout = win_payout
            db.execute("""
                UPDATE bets SET result = ?, settled_at = ?, payout_cents = ? WHERE fixture_id = ?
            """, (result, now.isoformat(), payout, fixture_id))
            db.execute("""
                UPDATE wallet SET cash_cents = cash_cents + ?, reserved_cents = reserved_cents - ?
                WHERE id = 1
            """, (payout, stake))
            return True

    def status(self):
        """Read cash, outstanding principal, equity and order counts in one snapshot."""
        cash, reserved, opened, settled = self._db.execute("""
            SELECT cash_cents, reserved_cents,
                   (SELECT COUNT(*) FROM bets WHERE result IS NULL),
                   (SELECT COUNT(*) FROM bets WHERE result IS NOT NULL)
            FROM wallet WHERE id = 1
        """).fetchone()
        return {"cash_cents": cash, "reserved_cents": reserved, "equity_cents": cash + reserved,
                "open_bets": opened, "settled_bets": settled}

    def tickets(self):
        cursor = self._db.execute("""
            SELECT fixture_id, home, away, kickoff, placed_at, quoted_at, side, odds, probability,
                   stake_cents, result, payout_cents
            FROM bets ORDER BY placed_at, kickoff, fixture_id
        """)
        fields = [column[0] for column in cursor.description]
        return [dict(zip(fields, row)) for row in cursor]

    def record_final(self, fixture_id, home, away, kickoff, result):
        if result not in _SIDES:
            raise ValueError("expected a full-time result")
        record = home, away, _instant(kickoff).isoformat(), result
        with self._transaction() as db:
            previous = db.execute(
                "SELECT home, away, kickoff, result FROM finals WHERE fixture_id = ?", (fixture_id,)
            ).fetchone()
            if previous is not None and previous != record:
                return False
            db.execute("INSERT OR IGNORE INTO finals VALUES (?, ?, ?, ?, ?)", (fixture_id, *record))
            return True

    def finals(self):
        return self._db.execute("SELECT kickoff, home, away, result FROM finals ORDER BY kickoff").fetchall()
