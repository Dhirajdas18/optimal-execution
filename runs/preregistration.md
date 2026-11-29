# Pre-registration: the once-only check

Written and pushed before any January–March 2024 file is downloaded. `oe report check` runs once,
writes `runs/check.json`, and refuses to run again.

## What is tested
For each symbol, the schedule picked on the 2023 fit days must beat TWAP on realised implementation
shortfall (cost against the arrival mid, in bp: spread and book walk + modelled own push + the market's
own move), paired order by order, on 30 unseen days.

- **Pick rule (fixed in topic 5, before this check):** per symbol × size × horizon, the candidate with the
  lowest mean shortfall on the 288 fit-zone orders among VWAP, Almgren–Chriss κT 0.5 / 1 / 2 / 4 / 8 and
  Obizhaeva–Wang (`oe report fitpick`, docs/data/fitpick.json). Headline cell, 1% of a median day over
  1 hour: **VWAP for BTCUSDT** (fit days 29.12 bp against TWAP 29.16) and **Obizhaeva–Wang for ETHUSDT**
  (32.14 against 32.19).
- **Check days:** 30 seeded days, 10 a month, 2024-01-01 to 2024-03-30 (seed 20261204), BTCUSDT and
  ETHUSDT; 6 seeded starts a day (seed 20261205), random buy or sell, each start used for TWAP and for the
  pick.
- **Frozen parameters:** own-impact rate, fade, book density, volume curve and ADV from all 16 fit days;
  order sizes are shares of the fit-zone median day value (fixed USDT amounts).
- **Pass:** in the headline cell the pick's mean shortfall is below TWAP's with a one-sided moving-block
  bootstrap p < 0.05 on the daily mean differences (5-day blocks, 10,000 draws, seed 20261131), for
  BTCUSDT and ETHUSDT separately. Every other cell is reported beside it, not as pass or fail.

## What is real and what is modelled
Prices, spreads and book depth come from the check days. Our own push on the price stays modelled (the
frozen fit-zone model), because no recorded price ever reacted to these orders.

## Expectation, stated in advance
On the fit days the picks beat TWAP by 0.04–0.05 bp in the headline cell, far less than the spread of the
market's move (about 24 bp over an hour). The check is expected to fail; it is run because the rule was
fixed in advance, and a failure is reported as such.

## After the run (added 2026-11-30, the check was not rerun)
- The check ran once (2026-11-29T19:50:18Z) and failed on both symbols, as expected.
- The check days were downloaded and reduced partly before and partly after a speed-only loader change
  (streaming instead of whole files); a 2023 day re-processed both ways gives identical results.
- Book depth is the frozen 2023 density, not the check days' (only top-of-book sizes are from the check
  days), contrary to "book depth come from the check days" above.
- Start times are a seeded fraction of the same range (not integer draws), and one generator serves both
  symbols.
