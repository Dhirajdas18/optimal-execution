import numpy as np
import pandas as pd
import pytest

from oe import impact


def test_kyle_recovers_linear_and_concave_impact():
    rng = np.random.default_rng(0)
    f = rng.normal(0, 0.002, 20_000)
    lin = impact.fit_kyle(f, 300 * f + rng.normal(0, 0.05, f.size))
    assert lin["lambda"] == pytest.approx(300, rel=0.05)
    dm = 4.0 * np.sign(f) * np.abs(f / 0.002) ** 0.5 + rng.normal(0, 0.05, f.size)
    con = impact.fit_kyle(f / 0.002, dm)
    assert con["beta"] == pytest.approx(0.5, abs=0.05)
    assert con["lambda_c"] == pytest.approx(4, rel=0.1)


def test_kyle_windows_tile_the_day_and_use_mids_at_the_boundaries():
    mid_ts = np.array([0, 500, 1500])
    mid = np.array([100.0, 101.0, 102.0])
    trade_ts = np.array([100, 1200, 1700])
    sn = np.array([10.0, -5.0, 20.0])
    f, dm = impact.kyle_windows(mid_ts, mid, trade_ts, sn, day_notional=100.0, w_ms=1000,
                                start=0, end=2000)
    assert f.tolist() == [0.1, 0.15]
    assert dm == pytest.approx([1e4 * (101 / 100 - 1), 1e4 * (102 / 101 - 1)])


def test_response_uses_the_mid_strictly_before_the_order():
    q = pd.DataFrame({"ts": [0, 1000, 1000, 3000], "mid": [100.0, 100.0, 105.0, 101.0]})
    o = pd.DataFrame({"ts": [1000], "sign": [1], "notional": [1e6]})
    r = impact.response(o, q, taus_s=[0, 2, 10], top=1.0)
    # before = 100 (the quote at 1000 is in the same ms, so not "before");
    # at τ=0 the last mid at or before 1000 is 105
    assert r == pytest.approx([500.0, 100.0, 100.0])


def test_decay_fit_recovers_permanent_part_and_time():
    taus = np.array([0, 1, 2, 5, 10, 30, 60, 120, 300], float)
    r = 1.0 + 3.0 * np.exp(-taus / 20.0)
    d = impact.fit_decay(taus, r)
    assert d["Rinf"] == pytest.approx(1.0, abs=0.02) and d["R0"] == pytest.approx(4.0, abs=0.02)
    assert d["T"] == pytest.approx(20.0, rel=0.05)


def test_profiles_shares_sum_to_one_and_spread_is_time_weighted():
    day = 0
    qts = np.array([0, 1_800_000 * 47])
    spread = np.array([1.0, 3.0])
    tts = np.array([10, 1_800_000 * 47 + 5])
    notional = np.array([3.0, 1.0])
    p = impact.profiles(qts, spread, tts, notional, day_start=day)
    assert len(p) == 48 and p["vol_share"].sum() == pytest.approx(1.0)
    assert p["vol_share"].iloc[0] == pytest.approx(0.75) and p["spread_bp"].iloc[0] == 1.0
    assert p["spread_bp"].iloc[47] == 3.0


def test_depth_takes_both_sides_and_a_slope():
    rows = []
    for t in (0, 30_000):
        for k in range(1, 6):
            rows += [(t, -k, 0, 100.0 * k), (t, k, 0, 120.0 * k)]
    d = impact.depth(pd.DataFrame(rows, columns=["ts", "pct", "depth", "notional"]))
    assert d["notional_1pct"] == pytest.approx(110.0) and d["slope_per_pct"] == pytest.approx(110.0)


def test_day_blocks_never_share_a_day():
    days = list(range(16))
    blocks = impact.day_blocks(days, k=4)
    assert len(blocks) == 4
    for fit, test in blocks:
        assert not set(fit) & set(test) and len(test) == 4 and len(fit) == 12


def test_mid_after_the_last_quote_or_day_end_is_missing_not_stale():
    q = pd.DataFrame({"ts": [0, 500], "mid": [100.0, 101.0]})
    o = pd.DataFrame({"ts": [600], "sign": [1], "notional": [1.0]})
    s, n = impact.response_sums(o, q, taus_s=[0, 1], end=1000)
    assert n.tolist() == [1, 0]  # t+1 s = 1600 is past the day's end: not counted


def test_kyle_windows_stop_at_the_last_full_window_with_a_mid_after_it():
    mid_ts = np.array([0, 999])
    f, dm = impact.kyle_windows(mid_ts, np.array([100.0, 101.0]), np.array([10]), np.array([1.0]),
                                day_notional=1.0, w_ms=1000, start=0, end=1000)
    assert len(f) == 1 and dm[0] == pytest.approx(100.0)


def test_profiles_skip_a_missing_spread_instead_of_blanking_the_day():
    ts = np.arange(0, 86_400_000, 600_000)  # a quote every 10 minutes
    sp = np.full(len(ts), 2.0)
    sp[3] = np.nan
    p = impact.profiles(ts, sp, np.array([0]), np.array([1.0]), day_start=0)
    assert p["spread_bp"].notna().all() and np.allclose(p["spread_bp"], 2.0)
