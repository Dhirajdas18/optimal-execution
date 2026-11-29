import numpy as np
import pytest

from oe import ow

Q, X, T = 5000.0, 1e5, 1.0


@pytest.mark.parametrize("rho,x0", [(0.5, 40_000), (2, 25_000), (10, 8_333), (300, 331)])
def test_table1_blocks(rho, x0):
    s = ow.schedule(X, T, rho)
    assert s["x0"] == pytest.approx(x0, abs=1) and s["xT"] == pytest.approx(x0, abs=1)
    assert s["x0"] + s["rate"] * T + s["xT"] == pytest.approx(X)


@pytest.mark.parametrize("rho,lam,saving", [(2, 1 / (2 * Q), 4.32), (2, 0.0, 11.92),
                                            (300, 0.0, 0.33), (0.5, 1 / (2 * Q), 2.82),
                                            (10, 1 / (10 * Q), 4.58)])
def test_table2_savings(rho, lam, saving):
    assert 100 * ow.saving(X, T, rho, Q, lam) == pytest.approx(saving, abs=0.01)


def test_direct_simulation_matches_both_closed_forms():
    rho, lam = 2.0, 1 / (2 * Q)
    n = 20_000
    s = ow.schedule(X, T, rho)
    opt = np.r_[s["x0"], np.full(n, s["rate"] * T / n), s["xT"]]
    times = np.r_[0.0, (np.arange(n) + 0.5) * T / n, T]
    assert ow.cost(opt, times, rho, Q, lam) == pytest.approx(ow.cost_optimal(X, T, rho, Q, lam),
                                                            rel=1e-4)
    even = np.full(n, X / n)
    assert ow.cost(even, (np.arange(n) + 0.5) * T / n, rho, Q, lam) == pytest.approx(
        ow.cost_even(X, T, rho, Q, lam), rel=1e-4)


def test_limits_of_resilience():
    assert ow.schedule(X, T, 1e9)["x0"] < 1e-3 * X
    assert ow.schedule(X, T, 1e-9)["x0"] == pytest.approx(X / 2, rel=1e-6)


def test_simulator_children_put_blocks_at_both_ends():
    from oe import reports

    x = reports.ow_children(1000.0, 10, 0.1)  # ρT = 1: blocks of 1000/3
    assert x[0] == pytest.approx(1000 / 3) and x[-1] == pytest.approx(1000 / 3)
    assert x.sum() == pytest.approx(1000.0) and np.allclose(x[1:-1], x[1])


def test_even_cost_is_stable_for_tiny_resilience():
    # ρT → 0: the transient part never decays, so even trading costs κX²/2 and the saving → 0
    assert ow.saving(X, T, 1e-8, Q, 0.0) == pytest.approx(0.0, abs=1e-6)
    assert ow.cost_even(X, T, 1e-8, Q, 0.0) == pytest.approx(X**2 / Q / 2, rel=1e-6)
