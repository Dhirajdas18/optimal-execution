from oe.site import build_html


def test_page_builds_without_data():
    html = build_html({})
    assert "<title>Execution Lab</title>" in html and "$" not in html.split("<style>")[0]
    assert 'id="what-a-large-order-faces"' in html


def test_impact_section_has_both_charts_and_valid_json():
    import json
    import re

    st = {"days": 16, "taus": [0, 1], "response": [2.0, 1.5], "vol_share": [1 / 48] * 48,
          "spread_bp": [0.1] * 48, "decay": {"R0": 2.0, "Rinf": 1.0, "T": 10.0}}
    html = build_html({"impact": {"symbols": ["AUSDT"], "stats": {"AUSDT": st}}})
    assert 'id="c-response"' in html and 'id="c-profile"' in html
    json.loads(re.search(r'id="oe-impact" type="application/json">(.*?)</script>', html).group(1))


def test_schedules_section_renders_with_valid_json():
    import json
    import re

    rows = [{"symbol": "AUSDT", "size": 0.01, "horizon": h, "schedule": k, "cost": 1.0, "sd": 2.0,
             "book": 0.5, "impact": 0.4, "drift": 0.1, "filled": 1.0, "n": 96}
            for h in (600, 3600) for k in ("once", "twap")]
    m = {"symbols": ["AUSDT"], "sizes": [0.01], "horizons": [600, 3600],
         "schedules": ["once", "twap"], "rows": rows}
    html = build_html({"schedules": m})
    assert 'id="c-schedules"' in html and "96" in html
    blob = re.search(r'id="oe-schedules" type="application/json">(.*?)</script>', html).group(1)
    json.loads(blob)


def test_ac_lab_renders_with_its_scripts():
    html = build_html({})
    assert 'id="c-ac-traj"' in html and 'id="c-ac-front"' in html and "$50 stock" in html
    assert "const AC = " in html


def test_ow_lab_renders():
    html = build_html({})
    assert 'id="c-ow"' in html and "const OW = " in html


def test_check_section_renders_with_verdicts():
    res = {f"AUSDT|{s}|{h}": {"pick": "vwap", "gain": 0.1, "gain_se": 0.2, "p": 0.4}
           for s in (0.001, 0.01, 0.05) for h in (600, 3600, 14400)}
    res["AUSDT|verdict"] = "FAIL"
    html = build_html({"check": {"ran": "2026-11-30T00:00:00Z", "results": res}})
    assert 'id="c-check"' in html and "AUSDT: FAIL" in html


def test_live_section_renders_with_valid_json():
    import json
    import re

    rows = [{"symbol": "AUSDT", "size": 0.01, "plan": p, "n": 9, "realised": 30.0, "sd": 8.0,
             "predicted": 31.0, "miss": -1.0, "miss_se": 2.0, "miss_ex": 0.01}
            for p in ("twap", "ac8")]
    html = build_html({"live": {"same": True, "rows": rows, "sessions": 3}})
    assert 'id="c-live"' in html and "18 paper orders" in html and "3\nsessions" in html
    assert "best quotes" in html
    json.loads(re.search(r'id="oe-live" type="application/json">(.*?)</script>', html).group(1))
    assert "has not run yet" in build_html({})
