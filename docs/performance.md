# Performance and prediction

A prospective bettor needs to know how much of the apparent return depends on a single result. In Whistleline’s timestamped test, a £10 paper stake on Crystal Palace to win away at Manchester City returned £210 gross. The other five positions lost. Changing that one result to a loss would turn the basket’s £160 profit into a £50 loss.

## Measured William Hill prices

The Odds API published a complete Premier League snapshot for 29 October 2021 at 23:55 UTC. All 20 William Hill prices had been updated at 23:45:18 UTC. The fixtures ran from 30 October to 7 November. We joined them to OpenFootball on both team names, London match date and kickoff minute. The rating input contained 470 earlier results, with the strategy’s seven-day embargo then applied at the observation time. All 20 forecasts used the same information cutoff. [Provider sample](https://the-odds-api.com/historical-odds-data/#sample-historical-odds-data) · [OpenFootball source revision](https://github.com/openfootball/football.json/tree/268e8237611c5fbc5854bda16c3206af49701beb)

| Snapshot measure | Observed value |
|---|---:|
| Quotes with a complete three-way forecast | 20 |
| Passed the 3% estimated edge threshold | 16 |
| Funded before reaching the open exposure cap | 6 |
| Winners | 1 |
| Starting paper bankroll / total staked | £1,000 / £50 |
| Gross payouts / ending paper bankroll | £210 / £1,160 |
| Net profit / return on bankroll | £160 / +16.0% |
| Profit divided by total stakes | +320.0% |
| Peak-to-trough drawdown at match-date closes | 0.14% |

The ledger allocated capacity in kickoff and fixture-ID order and reserved the entire basket before revealing results. The drawdown uses end-of-date equity and misses intraday fluctuations. The quoted prices assume full fills. The archive provides neither acceptance, stake limits nor prices available to a particular customer. One observation spanning two rounds has too few independent bets to establish a repeatable advantage. [Machine-readable report](results/odds-snapshot.json)

## Conditional prediction

For another basket with the **same six prices and stakes**, the market-based estimate is a **£2.31 expected loss**. This follows from multiplying each potential payout by William Hill’s probability after proportional margin removal. The model-based estimate uses the probabilities that selected the bets in the first place. Its optimism depends on the accuracy of those estimates, especially for long shots.

| Assumed win probabilities | Expected profit | Expected turnover ROI | Simulated 5th–95th percentile profit | Chance of a loss |
|---|---:|---:|---:|---:|
| Margin-adjusted William Hill | −£2.31 | −4.62% | −£50 to +£160 | 70.41% |
| 50/50 Elo and market blend | +£24.58 | +49.15% | −£50 to +£192 | 54.51% |

Expected values use exact payout arithmetic weighted by probabilities. Ranges and loss frequencies come from 10,000 independent-outcome simulations per scenario with seed 2026. A percentile range describes hypothetical basket outcomes under its assumptions. Uncertainty about the probabilities themselves, dependence between matches, price movement and future opportunity counts would add uncertainty. The evidence supports neither an annual return estimate nor a ranking against competing systems. [Forecast implementation](../src/whistleline/projection.py)

## Forecast quality on a larger sample

On the **20 priced fixtures**, the blended model’s mean log loss was **1.1590**, against **1.1937** for the margin-adjusted market. Multiclass Brier scores were **0.7100** and **0.7201**, respectively. Both comparisons include fixtures that failed the betting threshold or exposure cap.

For a separate test of the team ratings, we initialized Elo with two seasons containing 760 matches. We then evaluated three later seasons chronologically. The benchmark always predicts the observed home/draw/away frequencies from those first two seasons. Both forecasts were scored on the same fixtures, subject to team readiness. Lower values are better. This dataset contains outcomes only, so it measures the predictive contribution of team strength without estimating returns against a bookmaker. [Season report](results/league-outcomes.json)

| EPL season | Eligible / fixtures | Elo log loss | Frequency log loss | Elo Brier | Frequency Brier |
|---|---:|---:|---:|---:|---:|
| 2022–23 | 361 / 380 | 0.9787 | 1.0609 | 0.5822 | 0.6420 |
| 2023–24 | 369 / 380 | 0.9348 | 1.0619 | 0.5507 | 0.6430 |
| 2024–25 | 367 / 380 | 0.9936 | 1.0766 | 0.5949 | 0.6525 |
| **Overall** | **1,097 / 1,140** | **0.9689** | **1.0665** | **0.5758** | **0.6459** |

## Reproduce both reports

Install the package from the repository root. The following commands download the public inputs into the ignored `local/` directory, verify hashes during evaluation, and compare the results with the published aggregates. OpenFootball releases results under CC0. The Odds API permits analytical use of its data and restricts redistribution as a standalone raw-data product. [Results license](https://github.com/openfootball/football.json/blob/268e8237611c5fbc5854bda16c3206af49701beb/LICENSE.md) · [Odds data terms](https://the-odds-api.com/terms-and-conditions.html)

```sh
mkdir -p local/study/raw
revision=268e8237611c5fbc5854bda16c3206af49701beb
for season in 2020-21 2021-22 2022-23 2023-24 2024-25
do
  curl -fsSL "https://raw.githubusercontent.com/openfootball/football.json/$revision/$season/en.1.json" \
    -o "local/study/raw/$season.json" || exit 1
done
cp local/study/raw/2020-21.json local/study/raw/before.json
cp local/study/raw/2021-22.json local/study/raw/season.json
curl -fsSL https://public-odds-api-sample-data.s3.amazonaws.com/historical-epl.json \
  -o local/study/raw/sample.json
python scripts/quote_study.py local/study/raw local/study/derived > local/study/snapshot.json
python scripts/results_study.py local/study/raw > local/study/outcomes.json
diff docs/results/odds-snapshot.json local/study/snapshot.json
diff docs/results/league-outcomes.json local/study/outcomes.json
```
