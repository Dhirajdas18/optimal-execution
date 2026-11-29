from oe.site import build_html


def test_page_builds_without_data():
    html = build_html({})
    assert "<title>Execution Lab</title>" in html and "$" not in html.split("<style>")[0]
    assert 'id="what-a-large-order-faces"' in html
