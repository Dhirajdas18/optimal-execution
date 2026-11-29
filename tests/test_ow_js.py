"""The lab's JS (src/oe/ow.js) against oe.ow on seeded cases (needs node)."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from oe import ow

LAB = Path(__file__).parents[1] / "src" / "oe" / "ow.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def test_js_matches_python_on_seeded_cases():
    rng = np.random.default_rng(13)
    cases = []
    for _ in range(20):
        q = float(rng.uniform(1e3, 1e5))
        cases.append({"X": float(rng.uniform(1e3, 1e6)), "T": float(rng.uniform(0.1, 5)),
                      "rho": float(10 ** rng.uniform(-2, 3)), "q": q,
                      "lam": float(rng.uniform(0, 1 / q))})
    out = subprocess.run(["node", "-"], capture_output=True, text=True, check=True, input=(
        f"const OW = require({json.dumps(str(LAB))}); const C = {json.dumps(cases)};"
        "console.log(JSON.stringify(C.map((c) => ({s: OW.schedule(c.X, c.T, c.rho),"
        " o: OW.costOptimal(c.X, c.T, c.rho, c.q, c.lam),"
        " e: OW.costEven(c.X, c.T, c.rho, c.q, c.lam),"
        " ok: OW.validParams(c)}))));"))
    for c, j in zip(cases, json.loads(out.stdout), strict=True):
        s = ow.schedule(c["X"], c["T"], c["rho"])
        assert j["s"]["x0"] == pytest.approx(s["x0"], rel=1e-12) and j["ok"]
        assert j["o"] == pytest.approx(ow.cost_optimal(c["X"], c["T"], c["rho"], c["q"], c["lam"]),
                                       rel=1e-9)
        assert j["e"] == pytest.approx(ow.cost_even(c["X"], c["T"], c["rho"], c["q"], c["lam"]),
                                       rel=1e-9)


def test_js_saving_stable_for_tiny_resilience():
    out = subprocess.run(["node", "-"], capture_output=True, text=True, check=True, input=(
        f"const OW = require({json.dumps(str(LAB))});"
        "console.log(JSON.stringify(OW.saving(1e5, 1, 1e-8, 5000, 0)));"))
    assert abs(json.loads(out.stdout)) < 1e-6
