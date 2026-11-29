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

- [ ] What a large order faces: price impact, its decay, intraday volume and book depth
- [ ] The simple schedules: all at once, TWAP, VWAP, participation of volume
- [ ] Almgren–Chriss from scratch: the cost–risk frontier
- [ ] Obizhaeva–Wang: a book that refills, and what it changes
- [ ] Every schedule on real ticks, and a once-only check on unseen days
- [ ] A live paper executor on the exchange stream
- [ ] When and how much the reference model should trade

## Findings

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
- `src/oe/reports.py`, `plots.py`, `site.py`: report numbers and charts, chart style, the lab page.
- Conventions: costs in basis points of the arrival mid; a trade's quote is the last one stamped strictly
  before it; sizes in USDT notional; times are Binance's matching-engine times (UTC).
- Data: Binance USD-M futures public files (data.binance.vision), local only.

Research only, not investment advice. MIT licence.
