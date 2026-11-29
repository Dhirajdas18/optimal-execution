import re
from pathlib import Path

import numpy as np
import pytest

from oe import live

PAR = {"lam": 5000.0, "adv": 1e9, "g_inf": 0.8, "T": 10.0, "density": 1e6, "half_spread": 0.05,
       "sigma_s": 0.5, "curve": np.full(48, 1 / 48)}
T0 = 1_700_000_000_000


def _stream(seconds=200, seed=0):
    rng = np.random.default_rng(seed)
    books, trades, mid = [], [], 30_000.0
    for k in range(seconds * 5):  # a quote every 200 ms
        t = T0 + k * 200 + int(rng.integers(0, 50))
        mid *= 1 + rng.normal(0, 2e-5)
        books.append((t, k, round(mid - 0.05, 1), float(rng.integers(1, 9)), round(mid + 0.05, 1),
                      float(rng.integers(1, 9))))
        if rng.random() < 0.6:
            trades.append((t + int(rng.integers(1, 150)), round(mid, 1), 0.01,
                           int(rng.choice([-1, 1]))))
    return books, sorted(trades)


def _session(minutes=2.0, horizon_s=30):
    return live.Session({"XUSDT": PAR}, minutes=minutes, horizon_s=horizon_s, sizes=(0.001,),
                        plans=("twap", "ac8"))


def _feed(s, books, trades, book_lag=0, trade_lag=0):
    """Deliver both streams in arrival order (each with its own delay), advancing as the live loop
    does after every message."""
    msgs = [(b[0] + book_lag, "b", b) for b in books] + [(t[0] + trade_lag, "t", t) for t in trades]
    for recv, kind, m in sorted(msgs, key=lambda x: x[0]):
        if kind == "b":
            s.on_book("XUSDT", *m, recv=recv)
        else:
            s.on_trade("XUSDT", *m, recv=recv)
            s.on_market_time("XUSDT", m[0], recv=recv)
        s.advance()


@pytest.mark.parametrize("book_lag,trade_lag", [(0, 0), (20, 1500), (1500, 20)])
def test_live_cost_equals_offline_replay(book_lag, trade_lag):
    books, trades = _stream()
    s = _session()
    _feed(s, books, trades, book_lag, trade_lag)
    res = s.results()
    assert len(res) >= 4 and all(r["live"] is not None for r in res)
    for r, rep in zip(res, live.replay(s.frames(), s.info()), strict=True):
        assert r["live"]["cost"] == pytest.approx(rep["cost"], abs=1e-9)


def test_a_second_waits_for_both_streams():
    books, trades = _stream(seconds=20)
    s = _session()
    for b in books:  # only the book stream: the market stream's clock never moves
        s.on_book("XUSDT", *b, recv=b[0])
        s.advance()
    assert s.rows_done("XUSDT") == 0


def test_stale_stream_is_detected():
    s = _session()
    s.on_book("XUSDT", T0, 1, 1.0, 1.0, 1.1, 1.0, recv=T0)
    assert s.stale(now_local=T0 + 6000) and not s.stale(now_local=T0 + 1000)


def test_prediction_uses_only_the_arrival_book():
    books, trades = _stream()
    s1, s2 = _session(), _session()
    _feed(s1, books, trades)
    late = [(t, u, b * 1.01, bq, a * 1.01, aq) for (t, u, b, bq, a, aq) in books]
    cut = s1.info()["t0"] + 31_000  # change every quote after the first parent's arrival
    _feed(s2, [b if b[0] <= cut else late[i] for i, b in enumerate(books)], trades)
    assert s1.results()[0]["predicted"] == pytest.approx(s2.results()[0]["predicted"])


def test_no_order_or_account_code():
    src = Path(live.__file__).read_text().lower()
    assert not re.search(r"api[_-]?key|secret|/fapi/v\d/order|listenkey|signature", src)


def test_replay_skips_parents_that_never_finished():
    books, trades = _stream(seconds=70)
    s = _session(minutes=2.0, horizon_s=30)  # 4 starts, but only ~60 s of stream
    _feed(s, books, trades)
    rep = live.replay(s.frames(), s.info())
    done = [r for r in s.results() if r["live"] is not None]
    assert len(done) < len(s.results()) and sum(r is not None for r in rep) == len(done)


def test_crossed_quotes_are_dropped_as_in_the_backtest():
    s = _session()
    s.on_book("XUSDT", T0, 1, 10.0, 1.0, 10.0, 1.0, recv=T0)  # locked
    s.on_book("XUSDT", T0 + 1, 2, 10.0, 1.0, 10.1, 1.0, recv=T0)
    assert [b[1] for b in s.books["XUSDT"]] == [2]


def test_sides_alternate_between_sessions():
    a = live.Session({"XUSDT": PAR}, minutes=2, horizon_s=30, session_no=0)
    b = live.Session({"XUSDT": PAR}, minutes=2, horizon_s=30, session_no=1)
    assert [p["side"] for p in a.parents] == [-p["side"] for p in b.parents]
