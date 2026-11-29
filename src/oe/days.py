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


def seconds(q, trades: pd.DataFrame, start: int, n: int = 86_400) -> pd.DataFrame:
    """Each of n seconds t from `start` (a day by default): the book at t (last quote at or before
    t), mid, and the buy and sell aggressor notional and the worst trade prices in [t, t + 1 s)."""
    t = start + 1000 * np.arange(n)
    i = np.searchsorted(np.asarray(q["ts"]), t, side="right") - 1
    ok = i >= 0
    ii = np.clip(i, 0, None)
    bid = np.where(ok, np.asarray(q["bid"])[ii], np.nan)
    ask = np.where(ok, np.asarray(q["ask"])[ii], np.nan)
    out = pd.DataFrame({"t": t, "bid": bid, "ask": ask, "mid": (bid + ask) / 2,
                        "bid_qty": np.where(ok, np.asarray(q["bid_qty"])[ii], np.nan),
                        "ask_qty": np.where(ok, np.asarray(q["ask_qty"])[ii], np.nan)})
    k = (trades["ts"].to_numpy() - start) // 1000
    m = (k >= 0) & (k < n)
    k, val = k[m], (trades["price"] * trades["qty"]).to_numpy()[m]
    s, px = trades["sign"].to_numpy()[m], trades["price"].to_numpy()[m]
    out["buy_notional"] = np.bincount(k[s > 0], weights=val[s > 0], minlength=n)
    out["sell_notional"] = np.bincount(k[s < 0], weights=val[s < 0], minlength=n)
    hi = np.full(n, np.nan)
    lo = np.full(n, np.nan)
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


def _low_priority():
    """Workers use every idle core but give way to the user's apps (macOS lowers their QoS)."""
    import os

    os.nice(10)


DOWNLOAD_THREADS = 4  # downloads are network-bound and stream to disk: threads, almost no RAM
RAW_KINDS = ("bookTicker", "trades", "bookDepth")


def prefetch(job) -> None:
    """Fetch a symbol-day's zips ahead of its processing (skipped once the day is cached)."""
    sym, day = job
    if (derived() / "days" / sym / f"{day.isoformat()}.json").exists():
        return
    for kind in RAW_KINDS:
        try:
            if not (binance.data_dir() / kind / sym / f"{day.isoformat()}.parquet").exists():
                binance.fetch_zip(kind, sym, day)
        except FileNotFoundError:
            return  # reduce_day reports the day as missing


def reduce_all(days_list=None, symbols=SYMBOLS, workers: int | None = None) -> list[dict | None]:
    """Every symbol-day: downloads run ahead in threads (network-bound, almost no RAM) while as many
    processing workers as free RAM allows (6 GB kept free, oe.resources) parse the days already
    fetched, at low priority. Cached days are read back."""
    from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

    from oe import resources

    workers = workers or resources.workers()
    jobs = [(s, d) for s in symbols for d in (days_list or binance.sample_days())]
    ahead = max(DOWNLOAD_THREADS, 2 * workers)  # days fetched ahead: bounds disk use
    with ThreadPoolExecutor(DOWNLOAD_THREADS) as dl, \
            ProcessPoolExecutor(workers, initializer=_low_priority) as ex:
        fetched = {i: dl.submit(prefetch, jobs[i]) for i in range(min(ahead, len(jobs)))}
        done = []
        for i, job in enumerate(jobs):
            fetched.pop(i).result()  # its zips are on disk (or it is cached / missing)
            done.append(ex.submit(_job, job))
            if i + ahead < len(jobs):
                if i + 1 >= workers:
                    # at most `workers` days being processed and `ahead` fetched: bounds disk use
                    done[i + 1 - workers].result()
                fetched[i + ahead] = dl.submit(prefetch, jobs[i + ahead])
        return [f.result() for f in done]
