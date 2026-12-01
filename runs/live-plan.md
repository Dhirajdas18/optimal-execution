# Live paper sessions: the plan, fixed before the first session

Paper only: the executor reads Binance's public stream and sends no orders. Each session runs 30
minutes and starts only when the user says go (nothing runs unattended); each runs BTCUSDT and ETHUSDT
parent orders at two sizes side by side off the same stream (paper orders don't affect the market or
each other).

## Slots (IST, fixed in advance)
| Slot | Time (IST) | Covers | Needed |
|---|---|---|---|
| Asia | 10:30 | Asian trading hours | 2 sessions |
| Europe | 16:00 | European trading hours | 2 sessions |
| US | 20:30 | US open, the busiest hours | 2 sessions |

Rules: a session starts within about an hour of its slot time. A missed slot (Mac off, user away) is
recorded as missed and waits for the same slot on a later day; the next slot that comes round runs if
it still needs a session. Sessions are never moved to a different hour because of what the market is
doing.

## Log
| Date | Slot | Started (IST) | Session | Note |
|---|---|---|---|---|
| 2026-11-30 | Asia | 10:30 | 20261130T050007Z | 24/24 parents priced, ended on time; 0 reconnects; 41 late trades (cost uses only the book, so live = replay held, gap 0.0 bp) |
| 2026-11-30 | Europe | 16:00 | 20261130T103003Z | 24/24 parents priced, ended on time; 0 reconnects; 5 late trades; live = replay held (gap 0.0 bp) |
| 2026-11-30 | US | 20:30 | 20261130T150002Z | 24/24 parents priced, ended on time; 0 reconnects; 108 late trades; live = replay held (gap 0.0 bp) |
| 2026-12-01 | Asia | 10:30 | 20261201T050003Z | 24/24 parents priced, ended on time; 0 reconnects; 104 late trades; live = replay held (gap 0.0 bp) |
| 2026-12-01 | Europe | 16:13 | 20261201T104323Z | 24/24 parents priced, ended on time; 0 reconnects; 40 late trades; live = replay held (gap 0.0 bp); started 13 min late because the 16:00 run was stopped when the terminal session closed (it saved nothing), within the one-hour start rule |
| 2026-12-01 | US | 20:32 | 20261201T150228Z | 24/24 parents priced, ended on time; 0 reconnects; 45 late trades; live = replay held (gap 0.0 bp); started 2 min late because the wait timer did not count time the Mac was asleep, within the one-hour start rule |
