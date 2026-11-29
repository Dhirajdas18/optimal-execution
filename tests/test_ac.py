import numpy as np
import pytest

from oe import ac

# Almgren & Chriss (2000), Table 1
T1 = {"X": 1e6, "T": 5.0, "N": 5, "sigma": 0.95, "eps": 0.0625, "gamma": 2.5e-7, "eta": 2.5e-6,
      "lam": 1e-6}


def test_table1_kappa_is_about_0_6_per_day():
    k = ac.kappa(T1["lam"], T1["sigma"], T1["eta"], T1["gamma"], T1["T"] / T1["N"])
    assert k == pytest.approx(0.6, abs=0.01) and k * T1["T"] == pytest.approx(3, abs=0.06)


def test_closed_form_equals_direct_sums():
    tau = T1["T"] / T1["N"]
    k = ac.kappa(T1["lam"], T1["sigma"], T1["eta"], T1["gamma"], tau)
    x = ac.trajectory(T1["X"], T1["T"], T1["N"], k)
    e_sum = ac.expected_cost(x, tau, T1["eps"], T1["eta"], T1["gamma"])
    v_sum = ac.variance(x, tau, T1["sigma"])
    e_cf, v_cf = ac.closed_form(T1["X"], T1["T"], T1["N"], k, T1["sigma"], T1["eps"], T1["eta"],
                                T1["gamma"])
    assert e_sum == pytest.approx(e_cf, rel=1e-9) and v_sum == pytest.approx(v_cf, rel=1e-9)


def test_small_kappa_is_linear_and_large_kappa_front_loads():
    lin = ac.trajectory(1.0, 5.0, 5, 1e-9)
    assert lin == pytest.approx([1.0, 0.8, 0.6, 0.4, 0.2, 0.0], abs=1e-6)
    fast = ac.trades(ac.trajectory(1.0, 5.0, 5, 3.0))
    assert fast[0] > 0.9 and np.all(np.diff(fast) < 0)


def test_trajectory_starts_full_ends_empty_and_falls():
    x = ac.trajectory(100.0, 1.0, 50, 2.0)
    assert x[0] == 100.0 and x[-1] == pytest.approx(0, abs=1e-12) and np.all(np.diff(x) <= 0)
    assert ac.trades(x).sum() == pytest.approx(100.0)


def test_frontier_cost_falls_and_risk_rises_with_lambda():
    lams = [1e-8, 1e-7, 1e-6, 1e-5]
    f = ac.frontier(T1["X"], T1["T"], T1["N"], T1["sigma"], T1["eps"], T1["eta"], T1["gamma"], lams)
    e = [r["E"] for r in f]
    v = [r["V"] for r in f]
    assert all(np.diff(e) > 0) and all(np.diff(v) < 0)  # more risk-averse: dearer, safer


def test_lam_for_kappa_inverts_kappa():
    k = ac.kappa(1e-6, 0.95, 2.5e-6, 2.5e-7, 1.0)
    assert ac.lam_for_kappa(k, 0.95, 2.5e-6, 2.5e-7, 1.0) == pytest.approx(1e-6, rel=1e-9)


def test_trajectory_stays_finite_at_extreme_urgency():
    x = ac.trajectory(1.0, 1.0, 200, 2000.0)  # κT = 2000: sinh overflows
    assert np.all(np.isfinite(x)) and x[0] == pytest.approx(1.0) and x[-1] == 0.0
