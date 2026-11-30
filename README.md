# Dunesday presale tracker

Avengers: Doomsday and Dune: Part Three both open on 18 December 2026.

Box office numbers arrive on Monday 21 Dec. Presales show the race earlier.

This repo takes one snapshot a day of the **public seat maps** for opening-weekend showings (Thu 17 – Sun 20 Dec) at a fixed sample of US and UK cinemas. Then it compares how the two films are selling.

It's open so anyone can check the method, rerun it, or point it at a different release.

---

## What it measures

For every showing, once a day:

- seats on sale vs seats already taken
- format: standard, IMAX / IMAX 70mm, or other premium (Dolby, Infinity Vision, ScreenX…)
- ticket price range

From that it reports:

| Metric | Why |
|---|---|
| **Sell-through %** (sold ÷ on sale) | The main number. Raw seats sold mostly measures screen count. |
| **Seats sold per showing** | Demand per screen, independent of how many showings each film got. |
| **Matched-theater gap** | Only theaters that sell *both* films. Stops one chain's booking choices from skewing the result. |
| **Daily gap** | How the difference between the films moves from 1 Dec to opening day. |
| **Sold-out showings** | Counted separately. A sold-out show with no earlier capture has no known capacity, so it can't be in sell-through %. |

Breakdowns: by country, chain, city, format and show date.

## What it does *not* measure

Worth saying plainly, because presale numbers get misquoted a lot:

- **It's a sample, not a census.** A few hundred cinemas, not every screen in the US and UK.
- **Tracking starts on 1 Dec.** Doomsday premium tickets went on sale in July. Anything sold before the first snapshot is in the "sold" count, but not in the daily curve.
- **The formats aren't equal.** Dune has IMAX to itself for its first three weeks. Doomsday has the other premium formats. Compare formats separately; don't lump them.
- **A taken seat isn't always a sold seat.** Blocked seats, house seats and other people's temporary holds can all look taken on a public map.
- **It isn't a box office forecast.** It's a snapshot of advance demand.

## Ground rules

Enforced in code, not just written here:

- **Read-only.** The HTTP client refuses anything that isn't a GET ([`fetch.py`](src/presale_tracker/fetch.py)). It also refuses URLs that look like seat-hold or checkout endpoints.
- **No seat holds.** A chain is only added if opening its seat map creates no hold or checkout session. Chains that fail that check are dropped. See [`docs/ADDING_A_CHAIN.md`](docs/ADDING_A_CHAIN.md).
- **Low request rate.** At most one request per site every 3 seconds, with jitter and backoff.
- **No sign-in.** Only pages any visitor can see.
- **Only aggregates are published.** No raw seat maps, no per-showing dumps.

## Quick start

```bash
git clone https://github.com/AIWebScrapingGuy/dunesday-presale-tracker
cd dunesday-presale-tracker
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

Try the whole pipeline on the bundled fixture data, without touching a real site:

```bash
export FIXTURE_DIR=tests/fixtures
presale-tracker --db data/demo.sqlite --interval 0 discover --theaters tests/fixtures/theaters.csv
presale-tracker --db data/demo.sqlite --interval 0 snapshot
presale-tracker --db data/demo.sqlite report --out reports/demo
```

## Running it for real

Chain status:

| Chain | Status |
|---|---|
| AMC | Working. Verified 27 Nov 2026 (`docs/ADDING_A_CHAIN.md`) |
| Regal, Cinemark, ODEON, Cineworld, Vue | Not checked yet |

```bash
cp .env.example .env        # add SCRAPEOPS_API_KEY (or SCRAPER_PROXY_URL)

# 1. find opening-weekend showings (rerun every few days: chains add shows)
presale-tracker discover --theaters config/theaters.amc.csv

# 2. see what a daily run will cost before running it
presale-tracker plan

# 3. once a day, same time each day
presale-tracker snapshot
presale-tracker report --out reports/$(date +%F)
```

`config/theaters.amc.csv` is a 93-cinema AMC sample across 10 US metros. Trim it if `plan` says a run takes too long.

Try it on one cinema first:

```bash
head -2 config/theaters.amc.csv > config/one.csv
presale-tracker --db data/test.sqlite discover --theaters config/one.csv
presale-tracker --db data/test.sqlite plan
presale-tracker --db data/test.sqlite snapshot --limit 3
presale-tracker --db data/test.sqlite report --out reports/test
```

Example cron entry, 06:00 UTC daily:

```
0 6 * * * cd /path/to/repo && .venv/bin/presale-tracker snapshot && .venv/bin/presale-tracker report --out reports/$(date +\%F)
```

## Layout

```
src/presale_tracker/
  models.py      Theater, Showing, SeatSnapshot
  fetch.py       read-only, rate-limited HTTP client
  db.py          SQLite schema
  analysis.py    sell-through, matched theaters, daily gap
  report.py      CSVs + charts
  cli.py         discover / snapshot / report
  chains/
    base.py      adapter interface
    fixture.py   offline adapter used by tests
    amc.py       AMC (verified)
    live.py      Regal, Cinemark, ODEON, Cineworld, Vue (stubs until verified)
docs/
  METHODOLOGY.md
  ADDING_A_CHAIN.md
```

## Tools used

- **Python 3.10+**, **httpx**, **pandas**, **matplotlib**, **SQLite**
- **ScrapeOps** API for US and UK proxied requests (any HTTP proxy works: set `SCRAPER_PROXY_URL`)

## Contributing

Corrections to the method are the most useful thing you can send. Second most useful: a verified adapter for another chain, or a country outside the US and UK.

## Licence

MIT. Data published in `reports/` is aggregate only. Film titles belong to their studios; this project isn't affiliated with any studio or cinema chain.
