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
