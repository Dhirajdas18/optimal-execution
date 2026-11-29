import datetime as dt

import numpy as np
import pandas as pd

from oe import binance, days


def test_seconds_takes_the_book_at_t_and_flow_in_the_second():
    start = 0
    q = pd.DataFrame({"ts": [0, 1500], "bid": [10.0, 11.0], "ask": [10.2, 11.2],
                      "bid_qty": [1.0, 2.0], "ask_qty": [3.0, 4.0]})
    tr = pd.DataFrame({"ts": [100, 900, 1200, 2000], "price": [10.2, 10.0, 10.3, 11.0],
                       "qty": [1.0, 2.0, 1.0, 1.0], "sign": [1, -1, 1, -1]})
    s = days.seconds(q, tr, start)
    assert len(s) == 86_400
    assert s["bid"].iloc[:3].tolist() == [10.0, 10.0, 11.0]  # the quote at 1500 is live at t=2000
    assert s["buy_notional"].iloc[0] == 10.2 and s["sell_notional"].iloc[0] == 20.0
    assert s["hi_buy"].iloc[1] == 10.3 and np.isnan(s["lo_sell"].iloc[1])
    assert s["lo_sell"].iloc[2] == 11.0


def test_missing_raw_file_is_skipped_not_cached(monkeypatch, tmp_path):
    monkeypatch.setenv("OE_DATA_DIR", str(tmp_path / "binance"))

    def gone(*a):
        raise FileNotFoundError("404")

    monkeypatch.setattr(binance, "quotes", gone)
    assert days.reduce_day("XUSDT", dt.date(2023, 6, 1)) is None
    assert not (tmp_path / "derived").exists()


def test_reduce_all_fetches_ahead_and_keeps_job_order(monkeypatch, tmp_path):
    monkeypatch.setenv("OE_DATA_DIR", str(tmp_path / "binance"))
    seen = []
    monkeypatch.setattr(days, "prefetch", lambda job: seen.append(job))
    import concurrent.futures as cf

    monkeypatch.setattr(cf, "ProcessPoolExecutor", cf.ThreadPoolExecutor)  # no subprocess in tests
    monkeypatch.setattr(days, "_job", lambda j: f"{j[0]}|{j[1]}")
    monkeypatch.setattr(days, "_low_priority", lambda: None)
    dl = [dt.date(2023, 6, d) for d in range(1, 8)]
    out = days.reduce_all(dl, symbols=("AUSDT", "BUSDT"), workers=2)
    assert out == [f"{s}|{d}" for s in ("AUSDT", "BUSDT") for d in dl]
    assert sorted(seen) == sorted((s, d) for s in ("AUSDT", "BUSDT") for d in dl)
