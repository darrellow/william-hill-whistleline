# Research behind Whistleline

Whistleline tests a value-betting strategy on William Hill’s full-time football market. The strategy asks whether a team-strength estimate adds enough information to the quoted price to cover the bookmaker’s margin. A team can be the likeliest winner and still offer a poor return at its price.

## Estimating home, draw and away probabilities

Hvattum and Arntzen used differences between football teams’ Elo ratings to forecast match results with ordered logit. Whistleline uses the same idea of updating strength after each result and uses Davidson’s paired-comparison model to assign a probability to the draw. Teams start at 1500. For a home side with rating advantage Δ, the three relative weights are `r`, `0.70 × √r` and `1`, where `r = 10^((Δ + 60)/400)`. Dividing each weight by their sum gives home, draw and away probabilities. The 60-point home advantage, draw coefficient and 20-point update factor are fixed project choices. [Hvattum and Arntzen, 2010](https://doi.org/10.1016/j.ijforecast.2009.10.002) · [Davidson, 1970](https://doi.org/10.1080/01621459.1970.10481082)

The market supplies a second estimate. Elaad, Reade and Singleton studied 51 bookmakers across more than 16,000 English fixtures. They found little systematic bias overall, although other bookmakers’ prices contained some information missing from individual quotes. Whistleline uses William Hill alone. It divides each inverse decimal price by the sum of all three inverse prices and averages that probability with the team estimate. This proportional margin adjustment is an approximation. Štrumbelj found that Shin’s adjustment produced more accurate forecasts in the markets he studied. [Elaad et al., 2020](https://doi.org/10.1016/j.frl.2019.09.006) · [Štrumbelj, 2014](https://doi.org/10.1016/j.ijforecast.2014.02.008)

## Choosing and sizing a paper bet

For probability `p` and decimal odds `o`, the expected net return per unit staked is `p × o − 1`. Whistleline considers the highest of the three estimated returns and requires at least 3%. At odds of 3.40, a 31% forecast implies a 5.4% expected return. Quarter Kelly then requests `0.25 × 0.054 / (3.40 − 1)`, about 0.56% of equity before rounding and exposure limits.

Kelly sizing maximizes expected long-run log growth under its probability assumptions. In experiments across three sports, Uhrín and colleagues found that scaling down full Kelly helped manage uncertainty in estimated probabilities. Whistleline fixes the fraction at one quarter, caps each position at 1% of equity and caps open exposure at 5%. An overly optimistic probability can still select a losing wager at any stake. [Kelly, 1956](https://doi.org/10.1002/j.1538-7305.1956.tb03809.x) · [Uhrín et al., 2021](https://doi.org/10.1093/imaman/dpaa029)

## Interpreting the results

The replay scores both forecasts on the same fixtures with complete odds and eligible teams. Log loss penalizes assigning little probability to the result that occurred. Multiclass Brier score sums the squared errors across all three outcomes. Lower values are better for both. These strictly proper scoring rules reward honest probabilities in expectation. Turnover ROI answers a different question about the selected and funded positions. [Gneiting and Raftery, 2007](https://doi.org/10.1198/016214506000001437)

Check the number of funded bets, their odds and the fraction of fixtures with usable quotes. A single long-priced win can dominate a small sample. Repeatedly choosing the best-looking league, date range or threshold also inflates apparent performance. Across 14 seasons in five European leagues, Winkelmann and colleagues found most profitable anomalies were short-lived. Their simulations produced apparent inefficiencies even in efficient markets. New, chronologically later observations provide a stronger test of a frozen rule. [Winkelmann et al., 2024](https://doi.org/10.1177/15270025231204997)
