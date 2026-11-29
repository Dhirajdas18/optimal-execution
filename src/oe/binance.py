"""Binance USD-M futures public files (data.binance.vision): download, verify, store, read.
Copied from market-making-bot (mm.binance), plus book depth.

Files are checked against Binance's published SHA-256 before use, converted to parquet under
OE_DATA_DIR/<kind>/<SYMBOL>/<day>.parquet, and the zip is deleted. Nothing here is committed.
"""

import datetime as dt
import hashlib
import io
import os
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

BASE = "https://data.binance.vision/data/futures/um"
FIT = (dt.date(2023, 5, 16), dt.date(2023, 12, 31))  # bookTicker starts 2023-05-16
CHECK = (dt.date(2024, 1, 1), dt.date(2024, 3, 30))  # bookTicker ends 2024-03-30
SEED = 20261202
KLINE_COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time",
              "quote_volume", "count", "taker_buy_volume", "taker_buy_quote_volume", "ignore"]


def data_dir() -> Path:
    return Path(os.environ.get("OE_DATA_DIR", "data/binance"))


def _fetch(url: str) -> bytes:
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise FileNotFoundError(url) from e
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
    raise AssertionError("unreachable")


def _url(kind: str, symbol: str, period: str) -> str:
    if kind == "klines-1d":  # monthly file of daily bars; period = "YYYY-MM"
        return f"{BASE}/monthly/klines/{symbol}/1d/{symbol}-1d-{period}.zip"
    return f"{BASE}/daily/{kind}/{symbol}/{symbol}-{kind}-{period}.zip"


def _parse(kind: str, raw: bytes) -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        text = z.read(z.namelist()[0])
    if kind == "bookTicker":
        df = pd.read_csv(io.BytesIO(text), engine="pyarrow")
        df = df.rename(columns={"transaction_time": "ts", "best_bid_price": "bid",
                                "best_bid_qty": "bid_qty", "best_ask_price": "ask",
                                "best_ask_qty": "ask_qty"})
        df = df[["ts", "update_id", "bid", "bid_qty", "ask", "ask_qty"]]
        return df.sort_values(["ts", "update_id"], kind="stable").reset_index(drop=True)
    if kind == "trades":
        df = pd.read_csv(io.BytesIO(text), engine="pyarrow")
        sign = np.where(df["is_buyer_maker"].astype(str).str.lower() == "true", -1, 1)
        out = pd.DataFrame({"ts": df["time"], "price": df["price"], "qty": df["qty"],
                            "sign": sign.astype("int8")})
        return out.sort_values(["ts"], kind="stable").reset_index(drop=True)
    if kind == "klines-1d":
        has_header = not text[:1].isdigit()
        df = pd.read_csv(io.BytesIO(text), header=0 if has_header else None)
        df.columns = KLINE_COLS
        df["day"] = pd.to_datetime(df["open_time"], unit="ms").dt.date.astype(str)
        return df[["day", "open", "high", "low", "close", "volume", "quote_volume", "count"]]
    if kind == "bookDepth":
        df = pd.read_csv(io.BytesIO(text))
        if not set(df["percentage"].unique()) <= {-5, -4, -3, -2, -1, 1, 2, 3, 4, 5}:
            raise ValueError(f"unexpected book-depth bands {sorted(df['percentage'].unique())}")
        ts = pd.to_datetime(df["timestamp"]).dt.tz_localize("UTC")
        return pd.DataFrame({"ts": ts.dt.as_unit("ms").astype("int64"),  # unit-safe in pandas 3
                             "pct": df["percentage"].astype(int), "depth": df["depth"],
                             "notional": df["notional"]})
    raise ValueError(f"unknown kind {kind!r}")


def _fetch_to_file(url: str, path: Path) -> str:
    """Stream `url` to `path` (never the whole file in memory); return its SHA-256."""
    for attempt in range(4):
        try:
            h = hashlib.sha256()
            with urllib.request.urlopen(url, timeout=120) as r, open(path, "wb") as f:
                while chunk := r.read(1 << 20):
                    h.update(chunk)
                    f.write(chunk)
            return h.hexdigest()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise FileNotFoundError(url) from e
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
    raise AssertionError("unreachable")


STREAM_KINDS = {
    "bookTicker": (["transaction_time", "update_id", "best_bid_price", "best_bid_qty",
                    "best_ask_price", "best_ask_qty"], ["ts", "update_id"]),
    "trades": (["time", "price", "qty", "is_buyer_maker"], ["ts"]),
}


def _stream_batch(kind: str, b):
    import pyarrow as pa
    import pyarrow.compute as pc

    if kind == "bookTicker":
        return pa.table({"ts": b["transaction_time"], "update_id": b["update_id"],
                         "bid": b["best_bid_price"], "bid_qty": b["best_bid_qty"],
                         "ask": b["best_ask_price"], "ask_qty": b["best_ask_qty"]})
    maker = pc.equal(pc.utf8_lower(pc.cast(b["is_buyer_maker"], pa.string())), "true")
    sign = pc.if_else(maker, pa.scalar(-1, pa.int8()), pa.scalar(1, pa.int8()))
    return pa.table({"ts": b["time"], "price": b["price"], "qty": b["qty"], "sign": sign})


def _stream_parquet(kind: str, zpath: Path, tmp: Path, block_size: int = 64 << 20) -> None:
    """Convert a big daily csv inside the zip to parquet batch by batch (a busy day's quotes are
    several GB as text); sorted as before, re-sorting only if the file is out of order."""
    import pyarrow.csv as pcsv
    import pyarrow.parquet as pq

    cols, keys = STREAM_KINDS[kind]
    writer, last, ordered = None, None, True
    try:
        with zipfile.ZipFile(zpath) as z, z.open(z.namelist()[0]) as f:
            reader = pcsv.open_csv(f, read_options=pcsv.ReadOptions(block_size=block_size),
                                   convert_options=pcsv.ConvertOptions(include_columns=cols))
            for batch in reader:
                t = _stream_batch(kind, batch)
                if t.num_rows == 0:
                    continue
                k = np.column_stack([t[c].to_numpy() for c in keys])  # sort keys, row by row
                if last is not None:
                    k = np.vstack([last, k])
                d = np.diff(k, axis=0)
                # in order when the first key rises, or stays equal while the next doesn't fall
                bad = d[:, 0] < 0
                if d.shape[1] > 1:
                    bad |= (d[:, 0] == 0) & (d[:, 1] < 0)
                ordered = ordered and not bad.any()
                last = k[-1:]
                writer = writer or pq.ParquetWriter(tmp, t.schema)
                writer.write_table(t)
    finally:
        if writer is not None:
            writer.close()
    if not ordered:
        # ties and rare out-of-order rows: sort exactly as the in-memory parser did
        df = pd.read_parquet(tmp).sort_values(keys, kind="stable").reset_index(drop=True)
        df.to_parquet(tmp, index=False)


def fetch_zip(kind: str, symbol: str, day: dt.date | str) -> Path:
    """Download one daily zip to disk (cached) and verify its checksum. Network-bound and uses
    almost no memory, so several can run in threads while other days are processed."""
    period = day if isinstance(day, str) else day.isoformat()
    zpath = data_dir() / kind / symbol / f"{period}.zip"
    if zpath.exists():
        return zpath
    url = _url(kind, symbol, period)
    zpath.parent.mkdir(parents=True, exist_ok=True)
    part = zpath.with_suffix(".zip.part")
    try:
        got = _fetch_to_file(url, part)
        want = _fetch(url + ".CHECKSUM").decode().split()[0]
        if got != want:
            raise ValueError(f"checksum mismatch for {url}")
        part.rename(zpath)  # only a verified zip ever has the final name
    finally:
        part.unlink(missing_ok=True)
    return zpath


def download(kind: str, symbol: str, day: dt.date | str) -> Path:
    """One file as parquet (cached): the verified zip (fetch_zip), converted in batches for big csv
    files so a busy day never sits in memory as text; the zip is deleted once converted."""
    period = day if isinstance(day, str) else day.isoformat()
    out = data_dir() / kind / symbol / f"{period}.parquet"
    if out.exists():
        return out
    zpath = fetch_zip(kind, symbol, period)
    tmp = out.with_suffix(".tmp")
    try:
        if kind in STREAM_KINDS:
            _stream_parquet(kind, zpath, tmp)
        else:
            _parse(kind, zpath.read_bytes()).to_parquet(tmp, index=False)
        tmp.rename(out)  # never leave a half-written parquet behind
        zpath.unlink(missing_ok=True)
    finally:
        tmp.unlink(missing_ok=True)
    return out


def quotes(symbol: str, day: dt.date) -> pd.DataFrame:
    """Every best bid/ask change: ts (ms, engine time), update_id, bid, bid_qty, ask, ask_qty."""
    return pd.read_parquet(download("bookTicker", symbol, day))


def trades(symbol: str, day: dt.date) -> pd.DataFrame:
    """Every trade: ts (ms), price, qty, sign (+1 buyer took the ask, −1 seller hit the bid)."""
    return pd.read_parquet(download("trades", symbol, day))


def book_depth(symbol: str, day: dt.date) -> pd.DataFrame:
    """Snapshots (every ~30-40 s) of cumulative depth and notional within ±1..5% of the mid."""
    return pd.read_parquet(download("bookDepth", symbol, day))


def daily_bars(symbol: str, month: str) -> pd.DataFrame:
    """Daily bars for one month ("YYYY-MM")."""
    return pd.read_parquet(download("klines-1d", symbol, month))


SEED_CHECK_DAYS = 20261204


def check_days(seed: int = SEED_CHECK_DAYS) -> list[dt.date]:
    """Ten seeded days a month in the check zone (January to March 2024), used once."""
    rng = np.random.default_rng(seed)
    out = []
    for month in (1, 2, 3):
        first = dt.date(2024, month, 1)
        last = min(CHECK[1], dt.date(2024, month + 1, 1) - dt.timedelta(1))
        all_days = np.array([first + dt.timedelta(i) for i in range((last - first).days + 1)])
        out += sorted(rng.choice(all_days, size=10, replace=False).tolist())
    return out


SEED_RISK_DAYS = 20261206


def risk_days(seed: int = SEED_RISK_DAYS) -> list[dt.date]:
    """Ten seeded days a month from the check zone's days the once-only check did not use."""
    rng = np.random.default_rng(seed)
    used = set(check_days())
    out = []
    for month in (1, 2, 3):
        first = dt.date(2024, month, 1)
        last = min(CHECK[1], dt.date(2024, month + 1, 1) - dt.timedelta(1))
        month_days = (first + dt.timedelta(i) for i in range((last - first).days + 1))
        free = np.array([d for d in month_days if d not in used])
        out += sorted(rng.choice(free, size=10, replace=False).tolist())
    return out


def sample_days(seed: int = SEED) -> list[dt.date]:
    """Two seeded days per calendar month of the fit zone (16 days)."""
    rng = np.random.default_rng(seed)
    out = []
    for month in range(FIT[0].month, FIT[1].month + 1):
        first = max(FIT[0], dt.date(2023, month, 1))
        nxt = dt.date(2023, month + 1, 1) if month < 12 else dt.date(2024, 1, 1)
        last = nxt - dt.timedelta(1)
        days = [first + dt.timedelta(i) for i in range((last - first).days + 1)]
        out += sorted(rng.choice(np.array(days), size=2, replace=False).tolist())
    return out
