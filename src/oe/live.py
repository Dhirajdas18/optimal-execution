"""The live paper executor: paper parent orders worked on Binance's public stream. Paper only: no
account, no keys, nothing is ever sent.

Everything runs in exchange time (each message's `T`). Each second t gets one row, as in the
backtest (days.seconds): the book at t and the aggressor flow in [t, t + 1 s). A row is built only
once both streams of its symbol have moved SLACK_MS past t + 1 s, so a recorded session replays to
the same result offline (`replay`). Each parent order is priced with the backtest's own
execution.run_order once its seconds are in. Session plumbing (slower-stream stepping, reconnect,
stale stop, save on every exit) follows market-making-bot's live module (mm.live).
"""

import asyncio
import bisect
import datetime as dt
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from oe import ac, binance, days, execution

PUBLIC = "wss://fstream.binance.com/public/stream?streams={streams}"
MARKET = "wss://fstream.binance.com/market/stream?streams={streams}"
STALE_MS = 5000
SLACK_MS = 1000  # wait this long past a second's window, on the slower stream, for late messages


def plan_children(plan: str, n: int, q: float) -> np.ndarray:
    """The schedules worked live: TWAP and Almgren–Chriss κT = 8 (fixed at the start)."""
    if plan == "twap":
        return execution.schedule_twap(n, q)
    if plan.startswith("ac"):
        return ac.trades(ac.trajectory(q, float(n), n, float(plan[2:]) / n))
    raise ValueError(plan)


class Session:
    def __init__(self, params: dict[str, dict], minutes: float = 30, horizon_s: int = 600,
                 sizes=(0.001, 0.01), plans=("twap", "ac8"), session_no: int = 0):
        self.params = params
        self.total = int(minutes * 60)
        self.h = horizon_s
        self.books = {s: [] for s in params}
        self.book_t = {s: [] for s in params}
        self.trades = {s: [] for s in params}
        self.trade_t = {s: [] for s in params}
        self.market_t = dict.fromkeys(params)
        self.recv = {(s, k): None for s in params for k in ("book", "market")}
        self.rows = {s: [] for s in params}
        self.t0 = None
        self.reconnects = 0
        self.late = {"books": 0, "trades": 0}
        starts = range(0, self.total - horizon_s + 1, horizon_s)
        self.parents = [{"symbol": s, "size": z, "plan": p, "start": k,
                         # buys and sells alternate within a session and flip between sessions
                         "side": 1 if (i + session_no) % 2 == 0 else -1, "q": z * params[s]["adv"],
                         "predicted": None, "live": None}
                        for s in params for z in sizes for p in plans
                        for i, k in enumerate(starts)]

    # --- the two streams -------------------------------------------------------------------------
    def on_book(self, sym, T, u, bid, bq, ask, aq, recv):
        self.recv[(sym, "book")] = recv
        if bid >= ask:  # crossed or locked: dropped, as the backtest does
            return
        # a quote can only change a row already built if it is stamped at or before that row's t
        built = len(self.rows[sym])
        if self.t0 is not None and built and T <= self.t0 + 1000 * (built - 1):
            self.late["books"] += 1
        self.books[sym].append((T, u, bid, bq, ask, aq))
        self.book_t[sym].append(T)

    def on_trade(self, sym, T, price, qty, sign, recv):
        if self.t0 is not None and T < self.t0 + 1000 * len(self.rows[sym]):
            self.late["trades"] += 1
        self.trades[sym].append((T, price, qty, sign))
        self.trade_t[sym].append(T)
        self.on_market_time(sym, T, recv)

    def on_market_time(self, sym, T, recv=None):
        self.market_t[sym] = max(T, self.market_t[sym] or T)
        if recv is not None:
            self.recv[(sym, "market")] = recv

    def stale(self, now_local: int) -> bool:
        return any(r is not None and now_local - r > STALE_MS for r in self.recv.values())

    def horizon(self, sym) -> int | None:
        """Exchange time every second up to which is complete: the slower stream, less SLACK_MS."""
        if not self.book_t[sym] or self.market_t[sym] is None:
            return None
        return min(self.book_t[sym][-1], self.market_t[sym]) - SLACK_MS

    # --- seconds and orders ----------------------------------------------------------------------
    def _row(self, sym, t) -> dict:
        i = bisect.bisect_right(self.book_t[sym], t) - 1
        if i >= 0:
            _, _, bid, bq, ask, aq = self.books[sym][i]
        else:
            bid = bq = ask = aq = np.nan
        a = bisect.bisect_left(self.trade_t[sym], t)
        b = bisect.bisect_left(self.trade_t[sym], t + 1000)
        buy = sell = 0.0
        hi, lo = np.nan, np.nan
        for _, px, qty, sg in self.trades[sym][a:b]:
            if sg > 0:
                buy += px * qty
                hi = px if np.isnan(hi) else max(hi, px)
            else:
                sell += px * qty
                lo = px if np.isnan(lo) else min(lo, px)
        return {"t": t, "bid": bid, "ask": ask, "mid": (bid + ask) / 2, "bid_qty": bq,
                "ask_qty": aq, "buy_notional": buy, "sell_notional": sell, "hi_buy": hi,
                "lo_sell": lo}

    def rows_done(self, sym) -> int:
        return len(self.rows[sym])

    def advance(self) -> None:
        """Build every second whose window has closed on both streams; price finished parents."""
        if self.t0 is None:
            if any(not self.book_t[s] or self.market_t[s] is None for s in self.params):
                return
            # the first whole second after every symbol has a quote and its market stream is live
            first = max(max(self.book_t[s][0], self.market_t[s]) for s in self.params)
            self.t0 = (first // 1000 + 1) * 1000
        for sym in self.params:
            hz = self.horizon(sym)
            while (len(self.rows[sym]) < self.total
                   and self.t0 + 1000 * (len(self.rows[sym]) + 1) <= hz):
                self.rows[sym].append(self._row(sym, self.t0 + 1000 * len(self.rows[sym])))
        for p in self.parents:
            rows = self.rows[p["symbol"]]
            if p["predicted"] is None and len(rows) > p["start"]:
                p["predicted"] = predicted_cost(rows[p["start"]], p, self.h,
                                                self.params[p["symbol"]])
            if p["live"] is None and len(rows) >= p["start"] + self.h:
                sec = pd.DataFrame(rows[p["start"]:p["start"] + self.h])
                x = plan_children(p["plan"], self.h, p["q"])
                p["live"] = execution.run_order(sec, p["side"], p["q"], 0, x,
                                                self.params[p["symbol"]])

    def results(self) -> list[dict]:
        return [dict(p) for p in self.parents]

    def info(self) -> dict:
        return {"t0": self.t0, "rows": {s: len(r) for s, r in self.rows.items()}, "h": self.h,
                "parents": [{k: p[k] for k in ("symbol", "size", "plan", "start", "side", "q")}
                            for p in self.parents],
                "params": {s: {k: (v.tolist() if isinstance(v, np.ndarray) else v)
                               for k, v in par.items()} for s, par in self.params.items()},
                "late": self.late, "reconnects": self.reconnects}

    def frames(self) -> dict[str, tuple[pd.DataFrame, pd.DataFrame]]:
        out = {}
        for s in self.params:
            q = pd.DataFrame(self.books[s], columns=["ts", "update_id", "bid", "bid_qty", "ask",
                                                     "ask_qty"])
            tr = pd.DataFrame(self.trades[s], columns=["ts", "price", "qty", "sign"])
            out[s] = (q.sort_values(["ts", "update_id"], kind="stable").reset_index(drop=True),
                      tr.sort_values("ts", kind="stable").reset_index(drop=True))
        return out

    def lags(self) -> dict:
        return {"late": self.late, "reconnects": self.reconnects}


def predicted_cost(arrival: dict, p: dict, h: int, par: dict) -> float:
    """What the frozen model expects before the order starts: the plan priced on the arrival book
    held fixed (no market move)."""
    sec = pd.DataFrame([arrival] * h)
    r = execution.run_order(sec, p["side"], p["q"], 0, plan_children(p["plan"], h, p["q"]), par)
    return r["book"] + r["impact"]


def replay(frames: dict, info: dict) -> list[dict]:
    """Every parent priced offline from the recorded stream with the backtest's own row builder."""
    out = []
    for p in info["parents"]:
        if p["start"] + info["h"] > info["rows"][p["symbol"]]:
            out.append(None)  # the session ended before this parent finished
            continue
        q, tr = frames[p["symbol"]]
        sec = days.seconds(q, tr, info["t0"], info["rows"][p["symbol"]])
        par = {k: (np.array(v) if isinstance(v, list) else v)
               for k, v in info["params"][p["symbol"]].items()}
        x = plan_children(p["plan"], info["h"], p["q"])
        out.append(execution.run_order(sec, p["side"], p["q"], p["start"], x, par))
    return out


def _ms() -> int:
    return int(time.time() * 1000)


async def run(s: Session, minutes: float) -> str:
    """Work the session's paper orders on the live stream for `minutes` (plus a little slack);
    returns why it ended. The caller owns `s` and saves it whatever happens."""
    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed

    params = s.params
    syms = [x.lower() for x in params]
    by_lower = {x.lower(): x for x in params}
    public = PUBLIC.format(streams="/".join(f"{x}@bookTicker" for x in syms))
    market = MARKET.format(streams="/".join(f"{x}@aggTrade/{x}@markPrice@1s" for x in syms))
    end = time.time() + minutes * 60 + 30  # connect, the first whole second, and the last window
    reason = "end"

    async def feed(url, handle):
        # reconnect on drops (websockets' backoff); a gap over STALE_MS stops the session as stale
        async for ws in connect(url):
            try:
                async for msg in ws:
                    handle(json.loads(msg)["data"])
            except ConnectionClosed:
                pass
            s.reconnects += 1  # a clean close ends the loop without raising: count it too

    def on_book(d):
        s.on_book(by_lower[d["s"].lower()], d["T"], d["u"], float(d["b"]), float(d["B"]),
                  float(d["a"]), float(d["A"]), _ms())

    def on_market(d):
        sym = by_lower[d["s"].lower()]
        if d["e"] == "aggTrade":
            s.on_trade(sym, d["T"], float(d["p"]), float(d["q"]), -1 if d["m"] else 1, _ms())
        elif d["e"] == "markPriceUpdate":
            s.on_market_time(sym, int(d["E"]), _ms())

    tasks = [asyncio.create_task(feed(public, on_book)),
             asyncio.create_task(feed(market, on_market))]
    last_print = time.time()
    try:
        while time.time() < end:
            await asyncio.sleep(0.2)
            failed = [t for t in tasks if t.done() and t.exception()]
            if failed:  # a fatal feed error ends the session; what was recorded is kept
                reason = f"feed error: {failed[0].exception()!r}"
                break
            s.advance()
            if s.stale(_ms()):
                reason = "stale stream"
                break
            if all(len(r) >= s.total for r in s.rows.values()):
                break
            if time.time() - last_print >= 60:
                done = sum(p["live"] is not None for p in s.parents)
                print(f"{dt.datetime.now():%H:%M:%S} seconds "
                      + ", ".join(f"{k} {len(v)}" for k, v in s.rows.items())
                      + f"; parents priced {done}/{len(s.parents)}", flush=True)
                last_print = time.time()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return reason


def save(s: Session, reason: str) -> Path:
    stamp = dt.datetime.fromtimestamp(s.t0 / 1000, dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    out = binance.data_dir().parent / "live" / stamp
    out.mkdir(parents=True, exist_ok=True)
    for sym, (q, tr) in s.frames().items():
        q.to_parquet(out / f"{sym}_quotes.parquet", index=False)
        tr.to_parquet(out / f"{sym}_trades.parquet", index=False)
    info = s.info() | {"reason": reason, "results": s.results()}
    (out / "session.json").write_text(json.dumps(info, indent=1, default=float))
    return out
