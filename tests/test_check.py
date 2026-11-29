import json

import numpy as np
import pytest

from oe import binance, reports


def test_check_days_ten_a_month_in_the_check_zone():
    d = binance.check_days()
    assert len(d) == 30 and all(binance.CHECK[0] <= x <= binance.CHECK[1] for x in d)
    assert [sum(x.month == m for x in d) for m in (1, 2, 3)] == [10, 10, 10]
    assert not set(d) & set(binance.sample_days())


def test_bootstrap_p_on_known_cases():
    rng = np.random.default_rng(0)
    assert reports.block_bootstrap_p(np.full(30, 1.0) + rng.normal(0, 0.1, 30)) < 0.001
    p = reports.block_bootstrap_p(rng.normal(0, 1, 300))
    assert 0.2 < p < 0.8


def test_check_refuses_a_second_run(tmp_path, monkeypatch):
    monkeypatch.setattr(reports, "RUNS", tmp_path)
    (tmp_path / "check.json").write_text(json.dumps({"ran": "2026-11-30T00:00:00Z",
                                                     "printed": {"x": "y"}}))
    out = reports.check_report(tmp_path)
    assert "already run" in out and out["x"] == "y"


def test_frozen_params_ignore_check_days(monkeypatch):
    called = []
    real = reports.days.reduce_day

    def spy(sym, d):
        called.append(d)
        return real(sym, d)

    if not (reports.days.derived() / "days" / "BTCUSDT").exists():
        pytest.skip("needs the reduced fit days on disk")
    monkeypatch.setattr(reports.days, "reduce_day", spy)
    reports.frozen_params("BTCUSDT")
    assert not set(called) & set(binance.check_days())


def test_risk_days_are_fresh():
    r = binance.risk_days()
    assert len(r) == 30 and not set(r) & set(binance.check_days())
    assert not set(r) & set(binance.sample_days())
    assert all(binance.CHECK[0] <= x <= binance.CHECK[1] for x in r)


def test_sd_gap_bootstrap_on_known_cases():
    rng = np.random.default_rng(1)
    days = np.repeat(np.arange(30), 6)
    twap = rng.normal(0, 3, 180)
    p_good = reports.sd_gap_p(twap, twap / 3, days)  # front-loaded spread a third of TWAP's
    p_none = reports.sd_gap_p(twap, rng.normal(0, 3, 180), days)
    assert p_good < 0.01 and p_none > 0.05


def test_riskcheck_refuses_a_second_run(tmp_path, monkeypatch):
    monkeypatch.setattr(reports, "RUNS", tmp_path)
    (tmp_path / "riskcheck.json").write_text(json.dumps({"ran": "x", "printed": {"a": "b"}}))
    assert "already run" in reports.riskcheck_report(tmp_path)
