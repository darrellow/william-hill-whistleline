# William Hill Whistleline

Whistleline is a Python paper-betting bot for William Hill UK’s English Premier League full-time result market. It reads home, draw and away prices, estimates their fair probabilities, and reserves a paper stake when the estimated return clears 3%. It polls for final scores, settles its own tickets and keeps an auditable SQLite bankroll across restarts.

**Performance in context.** The timestamped William Hill study funded six positions across 20 fixtures. It staked £50, returned £210 gross and finished £160 ahead. A single 21.0 winner produced the entire payout. At the market’s margin-adjusted probabilities, the same basket has an expected **loss of £2.31** and lost money in **70.41%** of simulations. The larger, three-season outcome test covers 1,097 eligible fixtures and measures forecast quality. [Performance and reproduction](docs/performance.md)

## Run a paper trade

From a repository checkout, install with Python 3.11 or later. Whistleline uses the Python standard library and the IANA time zone database. On systems without zone data, install the `tzdata` package in the environment.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

The included synthetic fixture demonstrates a complete trade without a feed account. On a fresh demo ledger, the first command reserves £10 of a £1,000 balance. The second settles the 4.0 home winner and ends at £1,030.

```sh
whistleline run --db local/demo.sqlite --history examples/demo/history.csv \
  --odds-json examples/demo/odds.json --scores-json examples/demo/empty.json \
  --as-of 2026-01-03T14:00:00Z

whistleline run --db local/demo.sqlite --history examples/demo/history.csv \
  --odds-json examples/demo/empty.json --scores-json examples/demo/scores.json \
  --as-of 2026-01-03T17:15:00Z

whistleline tickets --db local/demo.sqlite
```

## Strategy and operation

- **Price the match.** Sequential Elo ratings with a Davidson draw term estimate home, draw and away probabilities. The bot averages these with William Hill’s margin-adjusted probabilities. [Research and worked staking example](docs/research.md)
- **Size the stake.** The highest qualifying expected return gets a quarter-Kelly stake, capped at 1% of equity per match and 5% across open positions. Exposure, quoted odds and settlements persist locally. [Operations and ledger commands](docs/operations.md)
- **Connect real prices.** Set `WHISTLELINE_ODDS_API_KEY`, import recent league results and run the polling loop. The feed reads William Hill prices through The Odds API. The bot executes paper positions. William Hill UK's retail terms prohibit automated play without human intervention. [Live feed setup](docs/operations.md#start-a-live-feed) · [William Hill terms, clause 10.1.7](https://help.williamhill.com/hc/en-gb/articles/29441300852893-Terms-Conditions-UK-Jersey-and-Gibraltar-Customers)
- **Evaluate changes.** Run `python -m unittest discover -s tests -v` for the offline suite. The two published studies include source hashes, replay commands and machine-readable aggregates. [Evaluation and replication](docs/performance.md#reproduce-both-reports)

## Project history

Built and published in December 2026. The Git author and committer dates were set retrospectively to December 2025 and January 2026 at the project owner’s request. They describe the requested commit sequence. The performance evidence comes from the dated data snapshots and reproducible scripts.

Whistleline is independent of William Hill and The Odds API. The MIT license covers the project code. Refer to the data providers’ terms for external inputs. [License](LICENSE) · [Data provenance](docs/performance.md#reproduce-both-reports)
