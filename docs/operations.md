# Operating the paper bot

Whistleline follows English Premier League full-time home/draw/away prices from William Hill UK. It accesses The Odds API using its bookmaker key `williamhill` and uses completed scores from the same provider to settle paper positions. William Hill settles this market on normal time including stoppage time. Its UK terms address automated play without human intervention in clause 10.1.7. All execution here takes place in a local SQLite ledger. [Bookmaker identifiers](https://the-odds-api.com/sports-odds-data/bookmaker-apis.html) · [Football settlement rules](https://help.williamhill.com/hc/en-gb/articles/28860648769565--Other-Football-Rules) · [William Hill customer terms](https://help.williamhill.com/hc/en-gb/articles/29441300852893-Terms-Conditions-UK-Jersey-and-Gibraltar-Customers)

## Start a live feed

After installing the package, seed the ratings with completed results. Each season file should cover the English Premier League. Choose the most recent seasons with completed matches when running this example. OpenFootball updates depend on upstream contributors. Check the latest completed date in the CSV and fill any missing period from your results source. [OpenFootball updates](https://github.com/openfootball/football.json#frequently-asked-questions--answers)

```sh
mkdir -p local
for season in 2025-26 2026-27
do
  curl -fsSL "https://raw.githubusercontent.com/openfootball/football.json/master/$season/en.1.json" \
    -o "local/$season.json" || exit 1
  whistleline import-results "local/$season.json" > "local/$season.csv" || exit 1
done
```

Set `WHISTLELINE_ODDS_API_KEY` in the process environment to a key from The Odds API. The client sends it as an HTTPS request header. Each successful polling cycle requests the three-day scores feed and one bookmaker’s match-result odds. The published quota costs are two credits for recent scores and one for the odds request when data is returned. Choose an interval that fits your subscription. [API authentication, costs and coverage](https://the-odds-api.com/liveapi/guides/v4/)

```sh
whistleline run --history local/2025-26.csv local/2026-27.csv \
  --aliases examples/epl-aliases.csv --db local/paper.sqlite --every 1800
```

Omit `--every` for one cycle. The process prints one JSON record per successful cycle. A new ledger starts with 100,000 minor units (£1,000 in this guide). Override that first balance with `--bankroll-cents`. Use a separate database for each bankroll or replay. Every observation must move forward in time or repeat the previous timestamp. A restart reloads cash, reservations, final scores and the last observation.

## Read and settle tickets

```sh
whistleline status --db local/paper.sqlite
whistleline tickets --db local/paper.sqlite
```

A qualifying quote must have a kickoff in the future and a provider timestamp in the last 30 minutes. The oldest and newest accepted quote times are inclusive. Both teams need eight historical matches and a result within 120 days of observation among the eligible history. Ratings use results strictly earlier than the observation’s London calendar date minus seven days. The runner records reasons for abstaining on parsed three-way fixtures. An empty decision list means no upcoming complete William Hill markets were available in that response.

The runner orders simultaneous opportunities by kickoff and fixture ID, and reserves cash until settlement. It caps new exposure at 5% of current equity, counting every open stake across dates. It accepts a partial final stake if capacity is low. Repeated polls cannot reserve money twice for the same provider ID. Tickets preserve the selection, accepted paper odds, probability, stake and settlement.

The scores endpoint covers the last three days. If polling was offline longer, check outstanding tickets against confirmed full-time results. The runner flags a changed kickoff, changed teams or conflicting cached final for review. A confirmed home win, draw, away win or void can be applied manually with `H`, `D`, `A` or `V` respectively. A void refunds the original stake. The code accepts a manual result from kickoff onward and requires a consistent result on repeats. [Scores endpoint](https://the-odds-api.com/liveapi/guides/v4/#get-scores)

```sh
whistleline settle --db local/paper.sqlite FIXTURE_ID V
```

In offline mode, provide `--as-of` with a UTC offset, `--odds-json` with a v4 event array, and `--scores-json` with a v4 scores array. Use `[]` for an empty feed. Completed scores require a provider `last_update` after kickoff and no later than observation. The runnable example is in the [README](../README.md).

## Replay local seasons

The canonical CSV uses ISO match date, home team, away team and confirmed full-time result. Add `wh_home,wh_draw,wh_away` for William Hill decimal prices. Each result can update team strength. Only a complete three-way market can be scored or staked. Aliases use two columns, `source,canonical`, and match case-insensitively. Record explicit aliases when two sources spell a team differently. Conflicting scores or conflicting complete prices for a fixture stop the import.

```csv
date,home,away,result,wh_home,wh_draw,wh_away
2025-01-03,North Town,South City,D,2.50,3.10,2.90
```

To backtest locally downloaded Football-Data EPL seasons, convert the historical files into this schema. The importer takes the pre-closing `WHH/WHD/WHA` triplet and skips unplayed fixtures. The archive describes these as snapshots collected after opening. Publication times differ from kickoff times. Follow the source’s personal and academic use terms for files you download. [Data notes](https://www.football-data.co.uk/data.php) · [Use terms](https://www.football-data.co.uk/contact.php)

```sh
whistleline import-season local/E0-2324.csv > local/2023-24-quotes.csv
whistleline import-season local/E0-2425.csv > local/2024-25-quotes.csv
whistleline backtest --history local/2023-24-quotes.csv local/2024-25-quotes.csv \
  --start 2024-08-01 --end 2025-06-01
```

This date-only replay assumes the quoted prices are observable together on each match date. It computes ratings with the seven-day embargo relative to that date. It allocates stakes in canonical home/away order, settles the day as a batch, and carries the resulting balance to the next date. The live runner uses the actual observation time, can reserve stakes across multiple future match dates, and may face different prices or capacity. To test those mechanics with real timestamps, use the [snapshot study](performance.md).
