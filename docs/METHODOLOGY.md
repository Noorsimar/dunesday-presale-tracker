# Methodology

## Sample

- A fixed list of cinemas in `config/theaters.csv`. It's chosen once, before tracking starts, and doesn't change during the run. Adding cinemas part-way through would make the daily curve jump.
- US: AMC, Regal, Cinemark. UK: ODEON, Cineworld, Vue. Only chains whose adapter passes the checks in `ADDING_A_CHAIN.md` are included.
- Spread across large and mid-size metros, and suburban as well as city-centre sites, so the result isn't just a Times Square story.

## Window

- Showings: Thursday 17 – Sunday 20 December 2026, local time. Thursday covers the UK opening day and US early previews.
- Snapshots: daily from 1 Dec, at the same UTC time each day.
- `discover` is rerun every few days, because chains add showtimes as demand builds. New showings are tracked from the day they're first seen.

## Counting

- `seats_total`: every seat the public map shows as a seat, excluding ones marked broken or unavailable for sale.
- `seats_sold`: seats shown as taken. This includes some seats that are blocked, held by other buyers, or reserved by the house. Not separable from outside.
- Wheelchair and companion seats count as seats.
- **Sold-out showings are kept, not dropped.** Chains often show no seat map for a sold-out showing (AMC just says "This showtime is sold out"). Dropping those would remove the busiest showings and understate whichever film sells out more.
  - If the showing was captured earlier with a seat map, that capacity is used and it counts as 100% sold.
  - If it sold out before it was ever captured, its capacity is unknown. It's counted in `sold_out_showings` and `unknown_capacity_showings` but left out of sell-through %, because there's no denominator. No capacity is guessed.
  - Read sell-through % together with the sold-out counts, especially in the first days of tracking.

## Comparing the films

Headline numbers use **matched theaters only**: cinemas that list showings of both films. Within those:

- **Sell-through %** = Σ sold ÷ Σ on sale, per film.
- **Sold per showing** = Σ sold ÷ number of showings, per film.
- **Seats-sold ratio** = Doomsday sold ÷ Dune sold. Reported, but it carries the screen-allocation caveat.

Formats are always reported separately as well as combined, since IMAX is Dune-only.

## Known biases

1. Sample cinemas skew to the chains that expose seat maps publicly.
2. Pre-1 Dec sales are in the totals but not in the daily curve.
3. Some "taken" seats are holds, not sales. This inflates both films roughly equally on busy shows.
4. Chains add showings late for strong sellers, which lowers sell-through % just as demand rises. Read sell-through together with showing count.
5. Showings that sold out before tracking started have no known capacity, so they're missing from sell-through %. This lowers the % for whichever film sold out earliest. The sold-out counts show how big the effect is.

## What gets published

Aggregate CSVs and charts in `reports/`. No raw seat maps, no per-showing rows, no data that would let someone rebuild a chain's inventory.
