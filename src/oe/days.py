"""One symbol-day reduced once from the raw Binance files, then the raw quote and trade files are
deleted. Kept: a per-second table (book at each second, aggressor flow in it) that the schedule
backtests reuse, and the day's impact facts (response sums, profiles, depth) as json."""

import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd

from oe import binance, impact, micro

TAUS_S = (0, 1, 2, 5, 10, 30, 60, 120, 300)
TOP = 0.01  # the largest 1% of aggressor orders by notional


def derived() -> Path:
    return binance.data_dir().parent / "derived"


def day_start(day: dt.date) -> int:
    return int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.UTC).timestamp() * 1000)


def seconds(q, trades: pd.DataFrame, start: int) -> pd.DataFrame:
    """Each second t of the day: the book at t (last quote at or before t), mid, and the buy and
    sell aggressor notional and the worst trade prices in [t, t + 1 s)."""
    t = start + 1000 * np.arange(86_400)
    i = np.searchsorted(np.asarray(q["ts"]), t, side="right") - 1
    ok = i >= 0
    ii = np.clip(i, 0, None)
    bid = np.where(ok, np.asarray(q["bid"])[ii], np.nan)
    ask = np.where(ok, np.asarray(q["ask"])[ii], np.nan)
    out = pd.DataFrame({"t": t, "bid": bid, "ask": ask, "mid": (bid + ask) / 2,
                        "bid_qty": np.where(ok, np.asarray(q["bid_qty"])[ii], np.nan),
                        "ask_qty": np.where(ok, np.asarray(q["ask_qty"])[ii], np.nan)})
    k = (trades["ts"].to_numpy() - start) // 1000
    m = (k >= 0) & (k < 86_400)
    k, n = k[m], (trades["price"] * trades["qty"]).to_numpy()[m]
    s, px = trades["sign"].to_numpy()[m], trades["price"].to_numpy()[m]
    out["buy_notional"] = np.bincount(k[s > 0], weights=n[s > 0], minlength=86_400)
    out["sell_notional"] = np.bincount(k[s < 0], weights=n[s < 0], minlength=86_400)
    hi = np.full(86_400, np.nan)
    lo = np.full(86_400, np.nan)
    np.fmax.at(hi, k[s > 0], px[s > 0])
    np.fmin.at(lo, k[s < 0], px[s < 0])
    out["hi_buy"], out["lo_sell"] = hi, lo
    return out


def reduce_day(sym: str, day: dt.date) -> dict | None:
    """Cached day facts; None (and nothing cached) when a raw file is missing."""
    base = derived() / "days" / sym / day.isoformat()
    if base.with_suffix(".json").exists():
        return json.loads(base.with_suffix(".json").read_text())
    try:
        qpath = binance.download("bookTicker", sym, day)
        trades = binance.trades(sym, day)
        book = binance.book_depth(sym, day)
    except FileNotFoundError:
        return None
    start = day_start(day)
    # plain arrays, one copy, only the columns used: a busy day has tens of millions of quotes
    import pyarrow.parquet as pq

    tbl = pq.read_table(qpath, columns=["ts", "bid", "bid_qty", "ask", "ask_qty"])
    q = {c: tbl.column(c).to_numpy() for c in tbl.column_names}
    del tbl
    bad = q["bid"] >= q["ask"]  # crossed or locked quotes are dropped (as micro.clean)
    crossed = int(bad.sum())
    if crossed:
        q = {c: v[~bad] for c, v in q.items()}
    del bad
    mid = np.add(q["bid"], q["ask"])  # in place, same values as micro.quoted's (bid + ask) / 2
    mid /= 2
    spread = np.subtract(q["ask"], q["bid"])
    spread /= mid
    spread *= 1e4
    qt = {"ts": q["ts"], "mid": mid, "spread_bp": spread}
    o = micro.taker_orders(trades)
    o["notional"] = o["price"] * o["qty"]
    big = o[o["notional"] >= o["notional"].quantile(1 - TOP)]
    sums, counts = impact.response_sums(big, qt, TAUS_S, end=start + impact.DAY_MS)
    prof = impact.profiles(qt["ts"], qt["spread_bp"], trades["ts"].to_numpy(),
                           (trades["price"] * trades["qty"]).to_numpy(), start)
    sec = seconds(q, trades, start)
    base.parent.mkdir(parents=True, exist_ok=True)
    sec.to_parquet(base.with_suffix(".parquet"), index=False)
    row = {"symbol": sym, "day": day.isoformat(), "crossed": crossed,
           "day_notional": float(o["notional"].sum()), "orders": len(o), "big_orders": len(big),
           "big_min_notional": float(big["notional"].min()),
           "resp_sum": sums.tolist(), "resp_n": counts.tolist(),
           "vol_share": prof["vol_share"].tolist(),
           "spread_bp": prof["spread_bp"].tolist(), "depth": impact.depth(book),
           "mean_spread_bp": micro.time_weighted(qt["spread_bp"], qt["ts"],
                                                 start + impact.DAY_MS)}
    base.with_suffix(".json").write_text(json.dumps(row))
    for kind in ("bookTicker", "trades"):  # reduced: the raw files are not needed again
        (binance.data_dir() / kind / sym / f"{day.isoformat()}.parquet").unlink(missing_ok=True)
    return row


def load_seconds(sym: str, day: dt.date) -> pd.DataFrame:
    return pd.read_parquet(derived() / "days" / sym / f"{day.isoformat()}.parquet")


SYMBOLS = ("BTCUSDT", "ETHUSDT", "TRBUSDT")


def _job(j):
    return reduce_day(*j)


def reduce_all(days_list=None, symbols=SYMBOLS, workers: int | None = None) -> list[dict | None]:
    """Every symbol-day, in parallel processes (parsing is CPU-bound); cached days are read back.
    A busy day's quotes take several GB per worker: as many as free RAM allows with 6 GB kept free,
    at most half the cores or OE_WORKERS (oe.resources)."""
    from concurrent.futures import ProcessPoolExecutor

    from oe import resources

    workers = workers or resources.workers()  # leaves 6 GB of RAM free for other work

    jobs = [(s, d) for s in symbols for d in (days_list or binance.sample_days())]
    with ProcessPoolExecutor(workers) as ex:
        return list(ex.map(_job, jobs))
