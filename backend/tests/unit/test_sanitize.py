from app.services.sanitize import sanitize_html


def test_strips_scripts_and_handlers():
    out = sanitize_html('<p onclick="x()">Hi<script>alert(1)</script></p><iframe src="e"></iframe>')
    assert "script" not in out and "onclick" not in out and "iframe" not in out
    assert "<p>Hi</p>" in out


def test_keeps_citation_spans_and_safe_links():
    out = sanitize_html('<p><span data-cite="smith2023" class="citation">[1]</span>'
                        '<a href="javascript:alert(1)">bad</a><a href="https://doi.org/10.1/x">ok</a></p>')
    assert 'data-cite="smith2023"' in out
    assert "javascript" not in out
    assert 'href="https://doi.org/10.1/x"' in out


def test_style_whitelist():
    out = sanitize_html('<p style="text-align: center; background: url(x)">t</p>')
    assert "background" not in out
