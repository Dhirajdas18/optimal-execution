import numpy as np
import pandas as pd
import pytest

from oe import execution as ex


def _sec(n=3600, mid=100.0, drift=0.0, vol=1000.0):
    m = mid * (1 + drift * np.arange(n) / n)
    return pd.DataFrame({"t": np.arange(n) * 1000, "mid": m, "bid": m - 0.01, "ask": m + 0.01,
                         "bid_qty": 1e9, "ask_qty": 1e9, "buy_notional": vol / 2,
                         "sell_notional": vol / 2})


P0 = {"lam": 0.0, "adv": 1e6, "g_inf": 0.8, "T": 10.0, "density": np.inf}


def test_no_impact_and_deep_book_cost_is_half_spread_plus_drift():
    sec = _sec(drift=0.001)  # the mid rises 10 bp over the hour
    for x in (ex.schedule_once(600, 1e5), ex.schedule_twap(600, 1e5)):
        r = ex.run_order(sec, +1, 1e5, 0, x, P0)
        hs = 1e4 * 0.01 / 100
        assert r["book"] == pytest.approx(hs, rel=1e-3) and r["impact"] == 0
        assert r["cost"] == pytest.approx(r["book"] + r["drift"])
    assert ex.run_order(sec, -1, 1e5, 0, ex.schedule_twap(600, 1e5), P0)["drift"] < 0


def test_own_impact_comes_only_from_earlier_children():
    x = np.array([0.0, 1e4, 0.0, 0.0])
    imp = ex.own_impact(x, lam=100.0, adv=1e6, g_inf=0.5, T=1.0)
    assert imp[0] == 0 and imp[1] == 0  # nothing before second 1 traded
    assert imp[2] == pytest.approx(100 * 0.01)  # whole push one second later
    assert imp[3] == pytest.approx(100 * 0.01 * (0.5 + 0.5 * np.exp(-1)))


def test_walking_the_book_costs_more_beyond_the_touch():
    assert ex.fill_cost(50.0, 1.0, 100.0, 10.0) == 1.0
    assert ex.fill_cost(300.0, 1.0, 100.0, 10.0) == pytest.approx((100 + 200 * (1 + 10)) / 300)


def test_vwap_weights_follow_the_curve_given():
    curve = np.r_[np.full(24, 1.0), np.full(24, 3.0)] / 96
    t = np.array([0, 1, 43_200, 43_201])
    x = ex.schedule_vwap(t, 4.0, curve)
    assert x.sum() == pytest.approx(4.0) and x[2] == pytest.approx(3 * x[0])


def test_pov_caps_each_second_and_reports_leftover():
    mv = np.full(10, 100.0)
    x = ex.schedule_pov(mv, 1e9, 0.2)
    assert x.max() <= 0.2 * 100 + 1e-9 and x[0] == 0
    sec = _sec(n=10)
    r = ex.run_order(sec, +1, 1e9, 0, x, P0)
    assert r["filled"] < 1e-5


def test_all_at_once_and_twap_fill_everything():
    sec = _sec()
    for x in (ex.schedule_once(60, 5e4), ex.schedule_twap(60, 5e4)):
        assert ex.run_order(sec, +1, 5e4, 0, x, P0)["filled"] == pytest.approx(1.0)


def test_vectorised_fill_costs_match_the_scalar_rule():
    x = np.array([0.0, 50.0, 300.0])
    got = ex.fill_costs(x, np.full(3, 1.0), np.full(3, 100.0), 10.0)
    assert got.tolist() == pytest.approx([0.0] + [ex.fill_cost(v, 1.0, 100.0, 10.0) for v in x[1:]])
