"""Whistleline command line."""

import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

from .cycle import cached_history, reconcile, scan
from .feed import FeedError, fetch_fixtures, parse_fixtures
from .history import merge, read_aliases, read_history
from .import_csv import convert, convert_openfootball
from .ledger import Ledger
from .projection import project
from .replay import backtest
from .scores import fetch_scores, parse_scores


def instant(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("use an ISO timestamp with an explicit UTC offset")
    return parsed.astimezone(timezone.utc)


def emit(value):
    print(json.dumps(value, allow_nan=False, sort_keys=True), flush=True)


def history_args(parser):
    parser.add_argument("--history", required=True, type=Path, nargs="+", help="completed EPL CSV files")
    parser.add_argument("--aliases", type=Path, help="CSV mapping source team names to canonical names")


def command_line():
    parser = argparse.ArgumentParser(prog="whistleline", description="William Hill UK football paper trader")
    sub = parser.add_subparsers(dest="action", required=True)
    importer = sub.add_parser("import-season", help="convert a local Football-Data E0 CSV to stdout")
    importer.add_argument("file", type=Path)
    results = sub.add_parser("import-results", help="convert a local OpenFootball EPL JSON season to stdout")
    results.add_argument("file", type=Path)
    replay = sub.add_parser("backtest", help="replay an inclusive date range with prior results for warmup")
    history_args(replay)
    replay.add_argument("--start", type=date.fromisoformat, required=True)
    replay.add_argument("--end", type=date.fromisoformat, required=True)
    replay.add_argument("--bankroll-cents", type=int, default=100_000)
    replay.add_argument("--draws", type=int, default=10_000, help="repetitions per predictive scenario")
    run = sub.add_parser("run", help="reconcile final scores and scan upcoming EPL fixtures")
    history_args(run)
    run.add_argument("--db", type=Path, required=True)
    run.add_argument("--bankroll-cents", type=int, default=100_000, help="initial balance for a new ledger")
    run.add_argument("--every", type=int, metavar="SECONDS", help="repeat live cycles until interrupted")
    run.add_argument("--odds-json", type=Path, help="offline v4 array of upcoming events")
    run.add_argument("--scores-json", type=Path, help="offline v4 scores array")
    run.add_argument("--as-of", type=instant, help="observation time for offline replay")
    for action, description in (("status", "show cash and exposure"), ("tickets", "list audited paper tickets"),
                                ("settle", "apply a confirmed full-time result or void")):
        command = sub.add_parser(action, help=description)
        command.add_argument("--db", type=Path, required=True)
        if action == "settle":
            command.add_argument("fixture_id")
            command.add_argument("result", choices=("H", "D", "A", "V"))
    return parser


def run_paper(args):
    offline = bool(args.odds_json or args.scores_json or args.as_of)
    if offline and not (args.odds_json and args.scores_json and args.as_of):
        raise ValueError("offline runs require --odds-json, --scores-json and --as-of together")
    if args.every is not None and (offline or args.every <= 0):
        raise ValueError("--every requires a positive interval and the live feed")
    if not offline and not os.getenv("WHISTLELINE_ODDS_API_KEY", "").strip():
        raise ValueError("set WHISTLELINE_ODDS_API_KEY for live prices and scores")
    if args.bankroll_cents <= 0:
        raise ValueError("initial balance must be positive")
    args.db.parent.mkdir(exist_ok=True, parents=True)
    with Ledger(args.db, args.bankroll_cents) as ledger:
        while True:
            aliases = read_aliases(args.aliases)
            history = read_history(args.history, aliases)
            try:
                if offline:
                    score_time = args.as_of
                    scores = parse_scores(json.loads(args.scores_json.read_text()), now=score_time)
                else:
                    scores = fetch_scores()
                    score_time = datetime.now(timezone.utc)
                with ledger.observation(score_time):
                    settlement = reconcile(ledger, scores, score_time)
                if offline:
                    now = args.as_of
                    rows = parse_fixtures(json.loads(args.odds_json.read_text()), now=now)
                else:
                    rows = fetch_fixtures()
                    now = datetime.now(timezone.utc)
                with ledger.observation(now):
                    combined = merge([*history, *cached_history(ledger, aliases)])
                    decisions = scan(ledger, combined, rows, now, aliases)
                emit({"as_of": now.isoformat(), "mode": "paper", **settlement,
                      "decisions": decisions, "wallet": ledger.status()})
            except FeedError as error:
                if args.every is None:
                    raise
                print(f"feed error: {error}", file=sys.stderr, flush=True)
            if args.every is None:
                return
            time.sleep(args.every)


def main(argv=None):
    parser = command_line()
    args = parser.parse_args(argv)
    try:
        if args.action == "import-season":
            convert(args.file, sys.stdout)
        elif args.action == "import-results":
            convert_openfootball(args.file, sys.stdout)
        elif args.action == "backtest":
            matches = read_history(args.history, read_aliases(args.aliases))
            replay = backtest(matches, args.start, args.end, args.bankroll_cents)
            emit({**replay.summary(), "projection": project(replay.tickets, draws=args.draws)})
        elif args.action == "run":
            run_paper(args)
        else:
            if not args.db.is_file():
                raise ValueError("ledger does not exist; initialize with run")
            with Ledger(args.db) as ledger:
                if args.action == "settle":
                    changed = ledger.settle(args.fixture_id, args.result, datetime.now(timezone.utc))
                    emit({"changed": changed, "wallet": ledger.status()})
                elif args.action == "tickets":
                    emit(ledger.tickets())
                else:
                    emit(ledger.status())
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(2, f"whistleline: {error}\n")
    except KeyboardInterrupt:
        return 130
    return 0
