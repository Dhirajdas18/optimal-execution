# Optimal Execution

[![CI](https://github.com/Dhirajdas18/optimal-execution/actions/workflows/ci.yml/badge.svg)](https://github.com/Dhirajdas18/optimal-execution/actions/workflows/ci.yml)
[![Dashboard](https://github.com/Dhirajdas18/optimal-execution/actions/workflows/pages.yml/badge.svg)](https://dhirajdas18.github.io/optimal-execution/)

How to trade a large order over time so its total cost is smallest: price impact measured on real Binance
USD-M futures ticks, the classic schedules (TWAP, VWAP, Almgren–Chriss, Obizhaeva–Wang) built and tested on
days nobody looked at, a live paper executor, and when and how much a daily NSE stock model should trade.
(Binance public tick files and daily NSE bars, kept locally; only derived results are committed. The code
never places an order.)

**Live lab: [dhirajdas18.github.io/optimal-execution](https://dhirajdas18.github.io/optimal-execution/)**,
explore the impact measurements and run the execution schedules with your own settings.

## Features

- [x] What a large order faces: price impact, its decay, intraday volume and book depth
- [x] The simple schedules: all at once, TWAP, VWAP, participation of volume
- [x] Almgren–Chriss from scratch: the cost–risk frontier
- [x] Obizhaeva–Wang: a book that refills, and what it changes
- [x] Every schedule on real ticks, and a once-only check on unseen days
- [x] A live paper executor on the exchange stream
- [x] When and how much the reference model should trade
- [x] An order plan for a daily stock order: when to send it and what it should cost

## Findings

### 1. Prices move with net order flow at a steady rate, and on BTC and ETH most of the move after a big order stays

<table><tr>
<td><a href="docs/img/response.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/response.png"><img src="docs/img/response.gif" alt="Share of the one-second price move still there up to five minutes after the largest orders, per symbol"></picture></a></td>
<td><a href="docs/img/profile.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/profile.png"><img src="docs/img/profile.gif" alt="Share of the day's volume in each 30 minutes of the day, per symbol"></picture></a></td>
</tr></table>

Sixteen seeded days of 2023 (2 a month, May–December) on Binance USD-M futures for BTCUSDT, ETHUSDT and
TRBUSDT (a thinner contract): every best bid/ask change, every trade, and book-depth snapshots. Net
aggressor flow (buys minus sells, as a share of a median day's traded value) over windows from 1 s to 1 h
is set against the mid's move; the mid after the largest 1% of aggressor orders of each day is followed
for 5 minutes; intraday volume shares come per 30 minutes. The printed fits use all 16 days; every
held-out score fits on 12 days (median day value taken from those days too) and scores the other 4, four
times over.

- **A steady rate per unit of flow:** net flow worth 1% of a median day's value in a 60 s window goes
  with a mid move of 78.21 bp (BTCUSDT), 76.73 (ETHUSDT) and 209.94 (TRBUSDT); fitted on other days it
  explains 0.42 to 0.59 (BTCUSDT), 0.39 to 0.48 (ETHUSDT) and 0.07 to 0.50 (TRBUSDT) of a held-out
  block's variation (R²). This is the co-movement of everyone's flow with the price, not the effect of
  one trader's order.
- **Scaling by the day's volatility adds nothing here:** move = k × daily volatility × flow share scores
  0.43 to 0.62, 0.33 to 0.41 and 0.04 to 0.46 held out at 60 s. An earlier version divided each day's
  flow by that day's own total, which made the slopes look tied to volatility; the review caught it.
- **Most of the move after a big BTC or ETH order stays; on TRBUSDT under half does:** after the
  largest 1% of orders (BTCUSDT: 189,868 USDT and up on a median day), the mid's average move is 1.71 bp
  after 1 s and 1.37 bp after 5 minutes; ETHUSDT 1.87 and 1.48; TRBUSDT 7.27 and 3.30. Later orders on
  the same side are part of these averages. A fade-plus-floor fit (BTCUSDT: 1.35 bp stays, fading in
  17.0 s) does not predict held-out days better than a flat guess (0.43 bp against 0.42).
- **Volume peaks with US trading hours but the curve is noisy:** the busiest 30 minutes are 13:30 UTC
  for BTCUSDT (3.9% of the day) and 16:00 for ETHUSDT and TRBUSDT, against about 1% at the quietest; an
  average curve from other days matches a held-out block's at a correlation of only 0.28 to 0.54, 33%
  to 37% off per half hour.
- **Depth is thin next to a day's trading:** within 1% of the mid sit 103.9M USDT (BTCUSDT), 43.0M
  (ETHUSDT) and 0.4M (TRBUSDT) on a median snapshot, 1.1%, 1.0% and 0.2% of a median day's traded value.

### 2. In the model, splitting a big order pays, but taking longer mostly adds risk

<a href="docs/img/schedules.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/schedules.png"><img src="docs/img/schedules.gif" alt="Expected cost of an order worth 1% of a day's value by schedule and time allowed, per symbol, with the market move's spread"></picture></a>

288 parent orders (6 seeded starts a day on the 16 days of finding 1, after each day's first quote;
random buy or sell) worth 0.1%, 1% or 5% of a median day's traded value, each finished within 10
minutes, 1 hour or 4 hours by every schedule: all at once, TWAP (evenly over time), VWAP (by the volume
curve of the other days), POV (5% or 20% of what the market traded in the previous second). One decision
a second; each piece pays the spread and walks a linear book (depth from the other days, assumed to
refill every second; topic 4 drops that); our earlier pieces push the mid by the 1-second rate of finding
1 with its measured decay (fitted on the other 15 days). Expected cost = spread and book + own push, in
bp of the arrival mid; the market's own move averages zero and is shown as risk (its spread).

- **All at once is costly for big orders:** 1% of a day in one go costs 52.19 bp (BTCUSDT), 61.52
  (ETHUSDT) and 326.21 (TRBUSDT) walking the book; TWAP over 10 minutes 34.79, 34.83 and 84.16.
- **Taking longer barely lowers the expected cost on BTC and ETH, and multiplies the risk:** TWAP for 1%
  of a BTCUSDT day expects 34.79 bp over 10 minutes, 34.29 over 1 hour and 34.21 over 4 hours, while the
  market's move spreads ±7.5, ±24.1 and ±59.4 bp. This follows from the model: most of the push stays
  (finding 1) and the rest fades within seconds. On TRBUSDT, whose push fades over minutes, time helps:
  84.16, 54.49 and 48.07 bp.
- **VWAP is TWAP here:** 34.79, 34.29 and 34.21 bp for the same BTCUSDT orders.
- **POV often doesn't finish:** at 5% of the market it completes 22% of a 1%-of-a-day BTCUSDT order in
  an hour; its cost covers only what it traded, so it is not compared like for like.
- **The answer rests on the own-impact rate:** halving or doubling it moves the 1-hour TWAP cost for 1%
  of a BTCUSDT day from 34.29 to 17.15 or 68.55 bp. The rate measures everyone's flow, so our own push may
  be smaller, and recorded prices can't show it: no past price reacted to these orders.

### 3. In the model, front-loading over 1–4 hours on BTC and ETH costs under 0.3 bp and halves the risk or better

<a href="docs/img/ac_frontier.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/ac_frontier.png"><img src="docs/img/ac_frontier.gif" alt="Expected cost against risk for Almgren-Chriss schedules of rising urgency, simulated and modelled, per symbol and time allowed"></picture></a>

Almgren and Chriss (2000) choose the selling schedule that minimises expected cost plus λ times its
variance, with linear permanent and temporary impact; the answer front-loads the trade at a rate κ
(κT = 0 is TWAP). Built from the paper's equations and checked on its Table 1 example (1 million shares
of a $50 stock over 5 days: κ = 0.607 a day, the paper says about 0.6), with a browser version that
matches Python in CI. Each Binance order day's own-impact model (finding 2, fitted on the other 15 days)
is then mapped to its inputs (permanent part as γ, the steady push of the fading part as η, the
half-spread as ε, the other days' pooled per-second volatility as σ; the book walk is left out), and
schedules of κT 0, 0.5, 1, 2, 4 and 8 run through the simulator on the 288 orders of finding 2. The
cost side is the impact model of finding 2, not the market; only the risk side uses real prices.

- **Hurrying is cheap where most of the push stays:** for 1% of a day, κT = 8 against TWAP costs 34.58
  against 34.29 bp over 1 hour on BTCUSDT (risk 7.8 against 24.1 bp) and 34.29 against 34.21 over 4
  hours (21.6 against 59.4); ETHUSDT 34.66 against 34.43 (8.2 against 18.7) and 34.42 against 34.36
  (16.2 against 43.2). Over 10 minutes it costs more: 36.26 against 34.79 on BTCUSDT.
- **The mapping reproduces the simulator's cost on BTC and ETH:** 34.29 / 34.59 bp (model) against 34.29
  / 34.58 (simulated) for TWAP / κT = 8 over 1 hour on BTCUSDT. This checks the algebra, not the market.
- **The model's risk is close over an hour but not beyond:** for TWAP, 22.6 bp (model) against 24.1
  realised over 1 hour on BTCUSDT, but 45.1 against 59.4 over 4 hours; on ETHUSDT the model is higher,
  23.7 against 18.7 (1 hour), likely because 1-second mids carry bid-ask bounce (not checked).
- **The mapping breaks when the push fades slowly:** on TRBUSDT, whose push fades over minutes, the model
  expects 100.83 bp for TWAP over 10 minutes against 84.16 simulated, and 265.96 against 109.11 at
  κT = 8; its steady-push shortcut doesn't hold when the fade is long next to the horizon (topic 4's
  model handles that).

### 4. On BTC and ETH the push fades in seconds, so Obizhaeva–Wang's plan is TWAP; on the thin contract its blocks cost more than it expects

<a href="docs/img/ow.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/ow.png"><img src="docs/img/ow.gif" alt="Expected cost of TWAP, Almgren-Chriss and Obizhaeva-Wang schedules for an order worth 1% of a day, per symbol and time allowed"></picture></a>

Obizhaeva and Wang (2013) model a book of fixed depth that refills at a rate ρ after each trade; the best
plan is then a block at the start, a steady rate, and a block at the end, each block X/(ρT + 2). Built
from the paper and checked on its Tables 1 and 2 (for example a 25,000-unit block and a 4.32% saving at
ρ = 2), with a direct simulation of the paper's book matching its formulas and a browser version that
matches Python in CI. Each order day's own-impact model (finding 2) gives the inputs: depth from the
1-second rate, the permanent share, and ρ = 1 / the fade time. The plan, TWAP and Almgren–Chriss at
κT = 8 are priced both in the model's own book and in the simulator (whose book walk uses the
depth snapshots), on the 288 orders worth 1% of a day.

- **On BTC and ETH the plan is TWAP:** the push fades in 17.0 s (BTCUSDT) and 8.8 s (ETHUSDT) in
  finding 1; with each day's fade from the other days, the median ρT is 35.9 and 73.5 even over 10
  minutes and each end block is 2.6% and 1.3% of the order. The model predicts a 0.1% saving; the
  simulator gives 34.77 against TWAP's 34.79 bp (BTCUSDT, 10 minutes).
- **On TRBUSDT over 10 minutes the saving holds in the model's book but not on the real one:** ρT is
  3.3 and the end blocks are 18.9% each. In the model's own book the plan costs 77.11 bp against TWAP's
  81.67 (the predicted 5.7% saving); in the simulator 93.44 against 84.16, because the depth snapshots
  show a thinner book than the model's, so its blocks walk further (25.88 bp against 2.50).
- **Over 1 hour or more it is TWAP everywhere:** 54.87 against 54.49 bp on TRBUSDT (1 hour), 48.08
  against 48.07 (4 hours).
- **Urgency moves the outcome more than resilience does:** Almgren–Chriss at κT = 8 cuts the risk to 3.2,
  7.8 and 21.6 bp on BTCUSDT (10 minutes, 1 hour, 4 hours) against TWAP's 7.5, 24.1 and 59.4, for 36.26,
  34.58 and 34.29 bp of cost against 34.79, 34.29 and 34.21; on TRBUSDT over 10 minutes it costs 109.11
  against 84.16.

### 5. On unseen days no schedule is shown to cost less than TWAP, but front-loading more than halves the spread of cost

<a href="docs/img/check.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/check.png"><img src="docs/img/check.gif" alt="How much cheaper than TWAP the pre-registered picks were on 30 days of early 2024, by size and time allowed, per symbol, with standard errors"></picture></a>

On the 2023 days every candidate (VWAP, Almgren–Chriss κT 0.5 to 8, Obizhaeva–Wang) ran on the 288 orders
of finding 2, and for each size and time allowed the one with the lowest mean cost was picked: VWAP for
BTCUSDT and Obizhaeva–Wang for ETHUSDT in the headline cell (1% of a median day over an hour), each 0.04
to 0.05 bp cheaper than TWAP there. The picks, the 30 check days (10 a month, January–March 2024), the
frozen 2023 parameters and the pass rule (the pick cheaper than TWAP with a one-sided block-bootstrap p
below 0.05, per symbol) were [pre-registered](runs/preregistration.md) before any 2024 file was read,
including the expectation that it would fail. The check then ran once on 180 orders a symbol (6 a day);
prices, spreads and top-of-book sizes are real; book depth and our own push are the frozen 2023 model.

- **BTCUSDT fails:** VWAP cost 32.80 bp against TWAP's 32.71, a gain of −0.09 ± 0.13 bp (p 0.828).
- **ETHUSDT fails:** Obizhaeva–Wang cost 34.88 against 34.89, a gain of +0.00 ± 0.01 bp (p 0.190).
- **No cell clears the bar:** the largest gains are +0.66 bp for BTCUSDT over 4 hours (p 0.16, for every
  size) and +0.02 bp for ETHUSDT at 5% over 10 minutes (p 0.054); several are negative.
- **A second pre-registered check, on risk, passes on both:** written after the first failed, on 30
  other unseen days of early 2024 ([pre-registration](runs/preregistration-risk.md)): Almgren–Chriss at
  κT = 8 against TWAP for 1% of a day over an hour (the one cell tested). The standard deviation of
  realised cost was 15.90 bp against 35.90 on BTCUSDT and 15.43 against 43.79 on ETHUSDT (p 0.000 both:
  no resample out of 10,000 reached zero; one generator drew both symbols' starts, as in the first check). Its extra cost, reported beside as
  pre-registered, is +0.91 ± 2.13 bp and +3.72 ± 2.36: too noisy to judge with 180 orders.
- **The gain hardly depends on size:** +0.66, +0.66 and +0.66 bp for 0.1%, 1% and 5% of a day (BTCUSDT,
  4 hours).
- **What it means:** among the schedules here, on these markets, none is shown to beat evenly spread
  trading on realised cost (some cells come out ahead, none significantly). Choosing among them is a
  choice about risk (finding 3), not expected cost.
- **Disclosed after the run:** the check days were processed partly before and partly after a
  speed-only change to the loader (streaming instead of loading whole files); re-processing a 2023 day
  both ways gives an identical per-second table and day facts. Two details differ from the
  pre-registration's wording without changing the result: start times are drawn as a seeded fraction of
  the same range, and one random generator serves both symbols.

### 6. Live, the paper executor matches its offline replay exactly, misses its prediction only by the market's move, and front-loading halves the spread of cost again

<a href="docs/img/live.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/live.png"><img src="docs/img/live.gif" alt="Paper minus predicted cost for live paper orders, by symbol, size and schedule, with standard errors; with the market's move taken out every group sits at zero"></picture></a>

Six 30-minute sessions on Binance's live public stream, two at each of 10:30, 16:00 and 20:30 IST on
30 November and 1 December 2026 (one started 13 minutes late, one 2 minutes, within the plan's one-hour rule), fixed in a [plan](runs/live-plan.md) before the first one ran. Each
session worked 24 paper parent orders of 10 minutes (BTCUSDT and ETHUSDT, 0.1% and 1% of the frozen
2023 median day, TWAP and Almgren–Chriss κT = 8, started at minutes 0, 10 and 20; buys and sells
alternate by start minute and flip between sessions). Nothing is sent: each second's child is priced as in the backtest, at that second's live
quotes, down the frozen 2023 book and with the frozen own-push model, and the market's move is the live
mid. The prediction is made at each parent's start from the arrival book, without any market move. Every
stream message was recorded so the same orders can be replayed offline.

- **Live equals replay:** all 144 parents cost exactly what the offline replay of the recorded stream
  gives (largest gap 0.0 bp). All six sessions ended on time with 0 reconnects; 5 to 108 trades per
  session arrived after their second was processed; they change no cost, because TWAP and κT 8 are
  priced from quotes alone and the replay, which includes them, agrees.
- **Paper minus predicted is the market's move:** with it taken out, the gap is −0.02 to +0.00 bp in
  every group of 18 orders. With it left in, it is −0.52 ± 1.84 to −4.51 ± 4.45 bp, none more than about
  one standard error from zero, and almost the same for 0.1% and 1% by design: both sizes share the same
  windows and sides, so the eight groups are four sets of market moves.
- **Front-loading halves the spread of cost:** the standard deviation of paper cost is 7.80 bp for κT 8
  against 15.91 for TWAP on BTCUSDT, and 8.59 against 18.88 on ETHUSDT, the same pattern as the
  second check in finding 5.
- **What it does not test:** paper cost uses the same frozen book and own push as the prediction, so it
  measures only the market's move and changes in the spread and best quotes. Whether real fills cost
  what the model says needs real orders, which this repo never sends.

### 7. A daily NSE stock model's fast configs should fill at the next open, and only its slow momentum replica beats a Nifty fund, up to ₹10 crore

<a href="docs/img/nse_timing.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/nse_timing.png"><img src="docs/img/nse_timing.gif" alt="Average fill cost at the next day's open, VWAP and close against the signal day's close, for each of six configs of a daily NSE stock model"></picture></a>

<a href="docs/img/capacity.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/capacity.png"><img src="docs/img/capacity.gif" alt="After-cost Sharpe against capital from 10 lakh to 100 crore rupees for each config, filled at the open and at VWAP, with the Sharpe of the Nifty 50 with dividends as a reference line"></picture></a>

The reference model's six walk-forward configs (a 6-monthly momentum replica and five ridge or
boosted-tree rankers rebalanced every 1 to 63 days) imply 50,627 buys and sells on NSE stocks from
2016-01-04 to 2025-11-26. Each was priced at the next day's open, the day's VWAP (turnover ÷ volume) or
the close, against the signal day's close, all split-adjusted. Each config's equal-weight book (dividends
included, worth 1 at the first signal close) was then run at ₹10 lakh to ₹100 crore with delivery charges
(STT, stamp, exchange, SEBI, GST, DP fee) and a square-root price push of at least 5 bp on 21-day
volatility and median daily value. The benchmark is the Nifty 50 with dividends reinvested, built from
NSE's dividend-points index (CAGR 14.2%, Sharpe 0.47; the price index alone: 12.8%, 0.39). The data and
picks stay local; only the aggregates here are published.

- **Over all fills the open is cheapest:** the day's VWAP costs +5.7 ± 0.7 bp more and the close +7.8 ±
  1.0 bp more (paired by trade date, ± one standard error). 37,020 of the fills are the 1-day ranker's.
- **The gap comes from the fast configs:** +6.0 ± 0.8 bp at VWAP for the 1-day ranker, +5.7 ± 1.8 for the
  5-day one. The slower configs show no clear difference, and for the momentum replica the estimates
  point the other way (VWAP −6.5 ± 8.1, close −12.2 ± 11.2 bp against the open).
- **Capacity, filled at the open, against the Nifty with dividends:** the momentum replica beats it up to
  ₹10 crore (Sharpe 0.54 at ₹10 lakh, 0.50 at ₹10 crore) and falls below at ₹100 crore (0.38); the 21-day
  boosted ranker beats it only at ₹10 lakh (0.49, then 0.41 at ₹1 crore); the other four are below it at
  every size. Against the price index alone (0.39) each crossing comes at the same size or one size later.
- **Filling later shrinks the fast configs further:** the 5-day ranker's Sharpe at ₹10 lakh falls from
  0.47 at the open to 0.23 at VWAP and 0.14 at the close; at VWAP or the close the 1-day ranker's ₹10 lakh
  account is wiped out.
- **Without the 5 bp floor** (square root alone) every config crosses the benchmark at the same capital.
- **Cross-check:** with the reference model's own settings (open fills, the same cost rule, ₹10 lakh) this
  simpler book's CAGR is within 2.3 points and its Sharpe within 0.08 of the model's walk-forward on every
  config (17.9% against 16.8%, Sharpe 0.54 against 0.53, for the momentum replica).
- **Not tested:** the price push is the same model at the open, VWAP and close (there is no NSE intraday
  data here to tell them apart), so the timing result is about where the price goes, not about impact
  differing by time of day. Names with no fill price on an exit day are sold at their last close.

## Quick start

```bash
uv sync
uv run oe report impact   # downloads the sample days into OE_DATA_DIR (default data/binance)
uv run oe report schedules
uv run oe report ac
uv run oe report ow
uv run oe report fitpick   # the 2023 picks; `check` ran once (runs/check.json), `checkview` reads it
uv run oe live --minutes 30   # paper orders on the live stream (nothing is sent); then `oe report live`
OE_LAKE_DIR=... OE_PICKS=... uv run oe report nse   # needs a local daily NSE panel and the model's picks
uv run oe plan --value 100000 --sigma 0.02 --adv 5e8   # one order: timing, predicted cost in bp
# topics: impact, schedules, ac, ow, fitpick, check, checkview, riskcheck, live, nse
uv run python scripts/build_site.py  # site/index.html from docs/data
uv run pytest
```

## Design

- `src/oe/binance.py`: downloads Binance daily files (quotes, trades, book depth, daily bars) with checksum
  checks, stores parquet; the seeded sample days.
- `src/oe/micro.py`: quoted spread, the prevailing quote, taker orders rebuilt from same-millisecond fills,
  the mid after a horizon.
- `src/oe/impact.py`, `days.py`: Kyle's λ over windows (raw and volatility-scaled), the response after
  large orders and its decay fit, intraday profiles, book depth, day blocks; each symbol-day reduced once to a per-second table.
- `src/oe/execution.py`: one child decision a second: fills at the touch and down a linear book, our own
  earlier pieces' push with its decay, the market's own move apart; TWAP, VWAP, POV and all at once.
- `src/oe/ac.py`, `ac.js`: Almgren–Chriss (2000): κ, the sinh schedule, expected cost and variance (sums
  and closed form), the frontier; the browser version is checked against Python in node.
- `src/oe/ow.py`, `ow.js`: Obizhaeva–Wang (2013): the block-rate-block plan, net costs of the optimal and
  even plans, the saving, and a direct simulation of the paper's book.
- `src/oe/live.py`: the live paper executor: per-second rows built in exchange time once both streams pass
  them, each parent priced with `execution.run_order`, the recorded stream replayed offline; no account
  or order code.
- `src/oe/nse.py`: fills implied by a daily model's picks, their cost at the open, VWAP and close, and an
  equal-weight book at any capital with NSE delivery charges and a square-root price push; `order_cost`
  (`oe plan`) prices one order at the next open.
- `src/oe/reports.py`, `plots.py`, `site.py`: report numbers and charts, chart style, the lab page.
- Conventions: costs in basis points of the arrival mid; a trade's quote is the last one stamped strictly
  before it; sizes in USDT notional; times are Binance's matching-engine times (UTC).
- Data: Binance USD-M futures public files (data.binance.vision), local only.

Research only, not investment advice. MIT licence.
