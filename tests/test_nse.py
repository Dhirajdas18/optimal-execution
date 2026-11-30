import numpy as np
import pandas as pd
import pytest

from oe import nse


def _panel(days=40, noise=0.0):
    d = pd.bdate_range("2024-01-01", periods=days)
    rng = np.random.default_rng(0)
    rows = []
    for sym, base, drift in (("AAA", 100.0, 0.001), ("BBB", 50.0, -0.001)):
        c = base * np.cumprod(1 + drift + noise * rng.normal(size=days))
        for i, x in enumerate(d):
            rows.append({"date": x, "symbol": sym, "open": c[i] * 0.999, "close": c[i],
                         "adj_open": c[i] * 0.999, "adj_close": c[i],
                         "turnover": 1e9 * c[i], "volume": 1e9 * 1.0005})
    return nse.add_fields(pd.DataFrame(rows))


def test_fills_are_entries_and_exits_only():
    d = pd.bdate_range("2024-01-01", periods=4)
    picks = pd.DataFrame({"config": "c", "h": 1, "k": 1, "signal_date": [d[0], d[1], d[2]],
                          "trade_date": [d[1], d[2], d[3]], "symbol": ["AAA", "AAA", "BBB"]})
    f = nse.fills(picks)
    assert f[["symbol", "side"]].values.tolist() == [["AAA", 1], ["BBB", 1], ["AAA", -1]]


def test_timing_signs_buy_above_signal_close_is_a_cost():
    p = _panel()
    d = sorted(p["date"].unique())
    fl = pd.DataFrame({"config": "c", "signal_date": [d[25], d[25]], "trade_date": [d[26], d[26]],
                       "symbol": ["AAA", "AAA"], "side": [1, -1]})
    t = nse.timing(fl, p)
    assert t["close"].iloc[0] > 0 and t["close"].iloc[1] == pytest.approx(-t["close"].iloc[0])


def test_simulate_without_trades_follows_the_close_after_the_first_buy():
    p = _panel()
    d = sorted(p["date"].unique())
    picks = pd.DataFrame({"config": "c", "h": 100, "k": 1, "signal_date": [d[24]],
                          "trade_date": [d[25]], "symbol": ["AAA"]})
    nav = nse.simulate(picks, p, "close", capital=1e5, model="flat")
    entry = nse.charges(1e5, 0, 0) / 1e5 + nse.FLAT_SLIP
    want = (1 - entry) * (1.001 ** (len(nav) - 2))  # first point: the signal close, before entry
    assert nav.iloc[-1] == pytest.approx(want, rel=1e-9)


def test_bigger_capital_costs_more_with_the_square_root_push():
    p = _panel(noise=0.01)  # the push scales with daily volatility
    d = sorted(p["date"].unique())
    picks = pd.DataFrame({"config": "c", "h": 1, "k": 1, "signal_date": d[24:38:2],
                          "trade_date": d[25:39:2], "symbol": ["AAA", "BBB"] * 3 + ["AAA"]})
    small = nse.simulate(picks, p, "open", capital=1e6, model="impact").iloc[-1]
    big = nse.simulate(picks, p, "open", capital=1e11, model="impact").iloc[-1]
    assert big < small


def test_lake_end_is_respected(tmp_path, monkeypatch):
    p = _panel(days=10)
    late = p.assign(date=pd.Timestamp("2025-12-01"))
    pd.concat([p, late]).drop(columns=["adj_vwap", "sigma_d", "adv"]).to_parquet(
        tmp_path / "panel.parquet")
    monkeypatch.setenv("OE_LAKE_DIR", str(tmp_path))
    assert nse.load_panel()["date"].max() <= pd.Timestamp(nse.LAKE_END)


def test_a_book_eaten_by_costs_stops_at_zero():
    p = _panel()
    d = sorted(p["date"].unique())
    picks = pd.DataFrame({"config": "c", "h": 1, "k": 1, "signal_date": d[24:38],
                          "trade_date": d[25:39], "symbol": ["AAA", "BBB"] * 7})
    nav = nse.simulate(picks, p, "open", capital=100.0, model="flat")  # ₹100: DP fee eats it
    assert nav.iloc[-1] == 0 and (nav >= 0).all() and nse.perf(nav)["wiped_out"]


def test_total_return_adds_dividend_points_and_handles_the_yearly_reset():
    d = pd.bdate_range("2024-03-27", periods=5)
    price = pd.Series([100.0, 100.0, 100.0, 100.0, 100.0], index=d)
    points = pd.Series([9.0, 10.0, 0.0, 1.0, 0.9], index=d)  # day 3 reset, day 5 fix
    tr = nse.total_return(price, points)
    assert tr.iloc[0] == 1.0
    assert tr.iloc[1:].div(tr.shift().iloc[1:]).round(6).tolist() == [1.01, 1.0, 1.01, 0.999]


def test_value_starts_at_one_before_the_first_trade():
    p = _panel()
    d = sorted(p["date"].unique())
    picks = pd.DataFrame({"config": "c", "h": 100, "k": 1, "signal_date": [d[24]],
                          "trade_date": [d[25]], "symbol": ["AAA"]})
    nav = nse.simulate(picks, p, "close", capital=1e5, model="flat")
    assert nav.index[0] == d[24] and nav.iloc[0] == 1.0 and nav.iloc[1] < 1.0


def test_order_cost_is_push_plus_charges_and_flags_size():
    c = nse.order_cost(1e5, 0.02, 1e9, "buy")
    assert c["push"] == nse.push(1e5, 0.02, 1e9)
    assert c["charges"] == pytest.approx(nse.charges(1e5, 0, 0) / 1e5)
    s = nse.order_cost(1e5, 0.02, 1e9, "sell")
    assert s["charges"] == pytest.approx(nse.charges(0, 1e5, 1) / 1e5)
    assert c["timing"] == "open" and not c["above_floor"] and not c["over_1pct_adv"]
    big = nse.order_cost(2e7, 0.02, 1e9, "buy")
    assert big["above_floor"] and big["over_1pct_adv"]
    assert big["total"] == pytest.approx(big["push"] + big["charges"])


def test_plan_command_prints_the_cost(capsys):
    from oe import cli
    assert cli.main(["plan", "--value", "100000", "--sigma", "0.02", "--adv", "1e9"]) == 0
    out = capsys.readouterr().out
    assert "open" in out and "bp" in out


def test_order_cost_rejects_bad_inputs_and_flags_unknown_adv():
    with pytest.raises(ValueError):
        nse.order_cost(0.0, 0.02, 1e9, "buy")
    with pytest.raises(ValueError):
        nse.order_cost(1e5, 0.02, 1e9, "SELL")
    assert nse.order_cost(1e5, 0.02, float("nan"), "buy")["adv_unknown"]
