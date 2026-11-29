"""The lab's JS (src/oe/ac.js) against oe.ac on seeded cases (needs node)."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from oe import ac

LAB = Path(__file__).parents[1] / "src" / "oe" / "ac.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def _cases():
    rng = np.random.default_rng(11)
    return [{"X": float(rng.uniform(1e4, 1e7)), "T": float(rng.uniform(0.5, 10)),
             "N": int(rng.integers(1, 60)), "sigma": float(rng.uniform(0.1, 3)),
             "eps": float(rng.uniform(0, 0.1)), "eta": float(rng.uniform(1e-7, 1e-5)),
             "gamma": float(rng.uniform(0, 1e-7)), "lam": float(10 ** rng.uniform(-9, -4))}
            for _ in range(20)]


def _node(script: str):
    out = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_js_matches_python_on_seeded_cases():
    cases = _cases()
    js = _node(f"const AC = require({json.dumps(str(LAB))}); const C = {json.dumps(cases)};"
               "console.log(JSON.stringify(C.map((c) => { const tau = c.T / c.N;"
               " const k = AC.kappa(c.lam, c.sigma, c.eta, c.gamma, tau);"
               " const x = AC.trajectory(c.X, c.T, c.N, k);"
               " return {k, x, E: AC.expectedCost(x, tau, c.eps, c.eta, c.gamma),"
               " V: AC.variance(x, tau, c.sigma), ok: AC.validParams(c)}; })));")
    for c, j in zip(cases, js, strict=True):
        tau = c["T"] / c["N"]
        k = ac.kappa(c["lam"], c["sigma"], c["eta"], c["gamma"], tau)
        x = ac.trajectory(c["X"], c["T"], c["N"], k)
        assert j["k"] == pytest.approx(k, rel=1e-9) and j["ok"]
        assert np.allclose(j["x"], x, rtol=1e-9, atol=1e-6)
        assert j["E"] == pytest.approx(ac.expected_cost(x, tau, c["eps"], c["eta"], c["gamma"]),
                                       rel=1e-9)
        assert j["V"] == pytest.approx(ac.variance(x, tau, c["sigma"]), rel=1e-9)


def test_js_rejects_bad_inputs():
    bad = [{"X": 1, "T": 1, "N": 0, "sigma": 1, "eps": 0, "eta": 1, "gamma": 0, "lam": 1},
           {"X": 1, "T": 1, "N": 5, "sigma": 1, "eps": 0, "eta": 1e-9, "gamma": 1, "lam": 1}]
    js = _node(f"const AC = require({json.dumps(str(LAB))});"
               f"console.log(JSON.stringify({json.dumps(bad)}.map(AC.validParams)));")
    assert js == [False, False]


def test_js_trajectory_finite_at_extreme_urgency():
    js = _node(f"const AC = require({json.dumps(str(LAB))});"
               "console.log(JSON.stringify(AC.trajectory(1, 1, 200, 2000)));")
    assert all(v is not None for v in js) and js[0] == pytest.approx(1.0)
