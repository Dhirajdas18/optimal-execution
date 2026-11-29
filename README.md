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
- [ ] Almgren–Chriss from scratch: the cost–risk frontier
- [ ] Obizhaeva–Wang: a book that refills, and what it changes
- [ ] Every schedule on real ticks, and a once-only check on unseen days
- [ ] A live paper executor on the exchange stream
- [ ] When and how much the reference model should trade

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

### 2. Taking longer cuts the cost of a big order only a little, and adds a lot of risk

<a href="docs/img/schedules.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/schedules.png"><img src="docs/img/schedules.gif" alt="Mean cost of an order worth 1% of a day's value by schedule and time allowed, per symbol"></picture></a>

288 parent orders (6 seeded starts a day on the 16 days of finding 1, random buy or sell) worth 0.1%,
1% or 5% of a median day's traded value, each finished within 10 minutes, 1 hour or 4 hours by every
schedule: all at once, TWAP (evenly over time), VWAP (by the volume curve of the other days), POV
(5% or 20% of what the market traded in the previous second). One decision a second; each piece pays the
spread and walks a linear book whose depth comes from the other days; our earlier pieces push the mid by
the 1-second rate of finding 1 with its measured decay (fitted on the other 15 days); the market's own
move is kept apart. Cost is against the mid when the order arrived, in bp.

- **All at once is costly for big orders:** 1% of a day sent in one go costs 52.20 bp (BTCUSDT), 61.47
  (ETHUSDT) and 324.78 (TRBUSDT) walking the book; 0.1% costs 4.91, 5.81 and 33.61.
- **Spreading it out costs less, but taking longer helps little:** TWAP for 1% of a BTCUSDT day costs
  33.77 bp over 10 minutes, 29.29 over 1 hour and 21.14 over 4 hours, while the spread of outcomes grows
  from 8.1 to 24.1 to 57.9 bp. In the model most of the push stays (finding 1), so slowing down can't
  avoid it; the market's own move becomes the main risk.
- **VWAP is TWAP here:** 33.80, 29.33 and 20.80 bp for the same orders; within 4 hours the volume curve
  hardly changes.
- **POV often doesn't finish:** at 5% of the market it completes 21% of a 1%-of-a-day BTCUSDT order in
  an hour; its cost covers only what it traded, so it is not compared like for like.
- **The answer rests on the own-impact rate:** halving or doubling it moves the 1-hour TWAP cost for 1%
  of a BTCUSDT day from 29.29 to 12.16 or 63.56 bp. The rate measures everyone's flow, so our own push may
  be smaller, and recorded prices can't show it: no past price reacted to these orders.

## Quick start

```bash
uv sync
uv run oe report impact   # downloads the sample days into OE_DATA_DIR (default data/binance)
uv run oe report schedules
# topics: impact, schedules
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
- `src/oe/reports.py`, `plots.py`, `site.py`: report numbers and charts, chart style, the lab page.
- Conventions: costs in basis points of the arrival mid; a trade's quote is the last one stamped strictly
  before it; sizes in USDT notional; times are Binance's matching-engine times (UTC).
- Data: Binance USD-M futures public files (data.binance.vision), local only.

Research only, not investment advice. MIT licence.
