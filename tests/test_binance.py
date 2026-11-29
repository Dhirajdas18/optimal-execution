import datetime as dt
import hashlib
import io
import zipfile

import pytest

from oe import binance

QUOTES = ("update_id,best_bid_price,best_bid_qty,best_ask_price,best_ask_qty,transaction_time,"
          "event_time\n2,10.0,1,10.1,2,1000,1001\n1,9.9,1,10.0,2,1000,1001\n3,10.0,5,10.1,2,2000,2001\n")
TRADES = ("id,price,qty,quote_qty,time,is_buyer_maker\n"
          "1,10.1,2,20.2,1500,false\n2,10.0,1,10.0,1600,true\n")
DEPTH = ("timestamp,percentage,depth,notional\n2024-01-10 00:00:13,-1,10.5,1050.0\n"
         "2024-01-10 00:00:13,1,9.5,960.0\n2024-01-10 00:00:50,-1,11.0,1100.0\n")


def _zip(name: str, text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, text)
    return buf.getvalue()


@pytest.fixture
def fake_net(monkeypatch, tmp_path):
    """Serve hand-made zips instead of the network; `bad` corrupts the checksum."""
    state = {"bad": False}

    def fetch(url: str) -> bytes:
        kind = ("trades" if "/trades/" in url else "bookDepth" if "/bookDepth/" in url
                else "bookTicker")
        body = _zip("x.csv", {"trades": TRADES, "bookDepth": DEPTH}.get(kind, QUOTES))
        if url.endswith(".CHECKSUM"):
            digest = "0" * 64 if state["bad"] else hashlib.sha256(body).hexdigest()
            return f"{digest}  x.zip\n".encode()
        return body

    monkeypatch.setattr(binance, "_fetch", fetch)

    def fetch_to_file(url, path):
        body = fetch(url)
        path.write_bytes(body)
        return hashlib.sha256(body).hexdigest()

    monkeypatch.setattr(binance, "_fetch_to_file", fetch_to_file)
    monkeypatch.setenv("OE_DATA_DIR", str(tmp_path))
    return state


def test_quotes_sorted_and_typed(fake_net):
    q = binance.quotes("ABCUSDT", dt.date(2023, 10, 2))
    assert list(q.columns) == ["ts", "update_id", "bid", "bid_qty", "ask", "ask_qty"]
    assert q["update_id"].tolist() == [1, 2, 3]  # same ts: ordered by update_id
    assert q["ts"].dtype == "int64"


def test_trade_sign_follows_aggressor(fake_net):
    t = binance.trades("ABCUSDT", dt.date(2023, 10, 2))
    assert t["sign"].tolist() == [1, -1]  # is_buyer_maker=true -> seller hit the bid
    assert list(t.columns) == ["ts", "price", "qty", "sign"]


def test_bad_checksum_raises_and_leaves_nothing(fake_net, tmp_path):
    fake_net["bad"] = True
    with pytest.raises(ValueError, match="checksum"):
        binance.download("trades", "ABCUSDT", dt.date(2023, 10, 2))
    assert not list(tmp_path.rglob("*.zip")) and not list(tmp_path.rglob("*.parquet"))


def test_download_is_cached(fake_net):
    p = binance.download("trades", "ABCUSDT", dt.date(2023, 10, 2))
    assert p.suffix == ".parquet" and p.exists()
    fake_net["bad"] = True  # a second call must not touch the network
    assert binance.download("trades", "ABCUSDT", dt.date(2023, 10, 2)) == p


def test_sample_days_two_per_month_in_fit_zone():
    days = binance.sample_days()
    assert len(days) == 16 and days == sorted(days)
    assert min(days) >= dt.date(2023, 5, 16) and max(days) <= dt.date(2023, 12, 31)
    months = [d.month for d in days]
    assert all(months.count(m) == 2 for m in range(5, 13))
    assert binance.sample_days() == days  # seeded


def test_book_depth_parsed_to_ms_and_bands(fake_net):
    d = binance.book_depth("BTCUSDT", dt.date(2024, 1, 10))
    assert list(d.columns) == ["ts", "pct", "depth", "notional"]
    first = dt.datetime(2024, 1, 10, 0, 0, 13, tzinfo=dt.UTC)
    assert d["ts"].iloc[0] == int(first.timestamp() * 1000)
    assert d["pct"].tolist() == [-1, 1, -1] and d["notional"].iloc[1] == 960.0


def test_book_depth_rejects_unexpected_bands(fake_net, monkeypatch):
    import pandas as pd
    import pytest as pt

    bad = pd.DataFrame({"timestamp": ["2024-01-10 00:00:13"], "percentage": [0.2], "depth": [1.0],
                        "notional": [1.0]})
    monkeypatch.setattr(binance.pd, "read_csv", lambda *a, **k: bad)
    with pt.raises(ValueError):
        binance._parse("bookDepth", _zip("x.csv", "x"))


def test_stream_conversion_is_sorted_across_small_batches(tmp_path):
    import pandas as pd

    rows = ["update_id,best_bid_price,best_bid_qty,best_ask_price,best_ask_qty,"
            "transaction_time,event_time"]
    # equal times with a falling update id at what will be a batch boundary, then later times
    for i, (uid, ts) in enumerate([(5, 1000), (4, 1000), (6, 1000), (7, 1500), (8, 1400)] * 40):
        rows.append(f"{uid + 10 * i},10.0,1,10.1,2,{ts + i * 1000},{ts}")
    rows.append("3,10.0,1,10.1,2,1000,1000")  # out of order at the very end
    z = tmp_path / "q.zip"
    z.write_bytes(_zip("x.csv", "\n".join(rows) + "\n"))
    binance._stream_parquet("bookTicker", z, tmp_path / "out.parquet", block_size=256)
    got = pd.read_parquet(tmp_path / "out.parquet")
    want = binance._parse("bookTicker", z.read_bytes())
    assert got.reset_index(drop=True).equals(want.reset_index(drop=True))
