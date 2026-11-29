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
- [ ] The simple schedules: all at once, TWAP, VWAP, participation of volume
- [ ] Almgren–Chriss from scratch: the cost–risk frontier
- [ ] Obizhaeva–Wang: a book that refills, and what it changes
- [ ] Every schedule on real ticks, and a once-only check on unseen days
- [ ] A live paper executor on the exchange stream
- [ ] When and how much the reference model should trade

## Findings

### 1. Prices move with order flow in proportion to the day's volatility, and most of the move after a big order stays

<table><tr>
<td><a href="docs/img/response.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/response.png"><img src="docs/img/response.gif" alt="Share of the one-second price move still there up to five minutes after the largest orders, per symbol"></picture></a></td>
<td><a href="docs/img/profile.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/profile.png"><img src="docs/img/profile.gif" alt="Share of the day's volume in each 30 minutes of the day, per symbol"></picture></a></td>
</tr></table>

Sixteen seeded days of 2023 (2 a month, May–December) on Binance USD-M futures for BTCUSDT, ETHUSDT and
TRBUSDT (a thinner contract): every best bid/ask change, every trade, and book-depth snapshots. Net
aggressor flow (buys minus sells) over windows from 1 s to 1 h is set against the mid's move; the mid after
the largest 1% of aggressor orders of each day is followed for 5 minutes; intraday volume shares come
per 30 minutes. Each fitted number is fitted on 12 days and scored on the other 4, four times over.

- **The move per unit of flow changes from day to day, with volatility:** per-day slopes (60 s windows)
  move with that day's volatility at a correlation of 0.97 (BTCUSDT), 0.84 (ETHUSDT) and 0.91
  (TRBUSDT). A raw slope fitted on other days does worse than a flat guess on some held-out blocks
  (R² down to −1.70 at 60 s on BTCUSDT).
- **Scaled by the day's volatility it holds:** move = k × daily volatility × flow as a share of the
  day, with k at 60 s of 47.6 (BTCUSDT), 42.1 (ETHUSDT) and 47.3 (TRBUSDT); held-out R² 0.48 to 0.63
  (BTCUSDT) and 0.37 to 0.49 (ETHUSDT). This is co-movement of everyone's flow with the price, not the
  effect of one trader's order, and the volatility is the same day's.
- **Most of the move after a big order stays:** after the largest 1% of orders (BTCUSDT: 189,868 USDT and up on
  a median day), the mid is 1.71 bp along after 1 s and 1.36 bp after 5 minutes; ETHUSDT 1.87 and 1.48;
  TRBUSDT 7.27 and 3.30. A fade-plus-floor fit (BTCUSDT: 1.35 bp stays, fading in 17.2 s) does not
  predict held-out days better than a flat guess (0.43 bp against 0.42).
- **Volume peaks with US trading hours but the curve is noisy:** the busiest 30 minutes are 13:30 UTC
  for BTCUSDT (3.9% of the day) and 16:00 for ETHUSDT and TRBUSDT, against about 1% at the quietest; an
  average curve from other days matches a held-out block's at a correlation of only 0.28 to 0.54, 33%
  to 37% off per half hour.
- **Depth is thin next to a day's trading:** within 1% of the mid sit 103.9M USDT (BTCUSDT), 43.0M
  (ETHUSDT) and 0.4M (TRBUSDT) on a median snapshot, 1.1%, 1.0% and 0.2% of a median day's traded value.

## Quick start

```bash
uv sync
uv run oe report impact   # downloads the sample days into OE_DATA_DIR (default data/binance)
# topics: impact
uv run python scripts/build_site.py  # site/index.html from docs/data
uv run pytest
```

## Design

- `src/oe/binance.py`: downloads Binance daily files (quotes, trades, book depth, daily bars) with checksum
  checks, stores parquet; the seeded sample days.
- `src/oe/micro.py`: quoted spread, the prevailing quote, taker orders rebuilt from same-millisecond fills,
  the mid after a horizon.
- `src/oe/impact.py`, `days.py`: Kyle's λ over windows, the response after large orders and its decay
  fit, intraday profiles, book depth, day blocks; each symbol-day reduced once to a per-second table.
- `src/oe/reports.py`, `plots.py`, `site.py`: report numbers and charts, chart style, the lab page.
- Conventions: costs in basis points of the arrival mid; a trade's quote is the last one stamped strictly
  before it; sizes in USDT notional; times are Binance's matching-engine times (UTC).
- Data: Binance USD-M futures public files (data.binance.vision), local only.

Research only, not investment advice. MIT licence.
