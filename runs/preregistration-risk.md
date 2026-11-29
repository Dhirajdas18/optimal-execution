# Pre-registration: the second once-only check (risk)

Written and pushed before any of these days is downloaded, after the first check (cost) failed as
expected. A new question, not a rerun: the first check is final. `oe report riskcheck` runs once,
writes `runs/riskcheck.json`, and refuses to run again.

## What is tested
Does front-loading (Almgren–Chriss κT = 8, finding 3) make the realised cost of an order less uncertain
than TWAP's, on unseen days?

- **Cell:** 1% of the fit-zone median day's value over 1 hour, BTCUSDT and ETHUSDT separately.
- **Days:** 30 seeded days (seed 20261206), 10 a month, from the January–March 2024 days the first check
  did not use; 6 seeded starts a day (seed 20261207), random buy or sell, each start used for TWAP and
  for κT = 8. Thirty of the sixty unused days: the fit-zone effect is large (finding 3: spread of the
  market's move 24.1 → 7.8 bp on BTCUSDT, 18.7 → 8.2 on ETHUSDT), so 30 days are enough and take half
  the time.
- **Frozen parameters:** as in the first check (all 16 fit days); book depth and own push are the frozen
  2023 model, prices, spreads and top-of-book sizes are the check days'.
- **Pass:** the standard deviation of κT = 8's realised shortfall is below TWAP's, with a one-sided
  moving-block bootstrap p < 0.05 (resampling days in 5-day blocks, 10,000 draws, seed 20261131), for
  each symbol.
- **Reported beside, not pass/fail:** the mean extra cost of κT = 8 over TWAP with its standard error,
  and the bootstrap p that it is under 1 bp. Realised cost includes the market's move, so with 180
  orders its error is about 1–2 bp; on the fit days the realised difference was +4.12 bp (BTCUSDT) and
  +1.54 (ETHUSDT) while the modelled extra cost was +0.29 and +0.23 (`oe report fitpick`,
  `oe report ac`). A 1 bp cost bar can't be judged with this sample, so it does not decide the verdict.

## Expectation, stated in advance
Pass on both: front-loading leaves less of the order exposed to the market's move. A failure is
reported as such.

## After the run (added 2026-11-30, not rerun)
- Ran once (2026-11-29T20:47:55Z): PASS on both symbols.
- As in the first check, start times are a seeded fraction of the range and one generator serves both
  symbols, so each symbol's orders start at different times.
