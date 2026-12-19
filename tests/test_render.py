from bible_mag.css import build_css
from bible_mag.load import load_project
from bible_mag.render import render_html
from bible_mag.themes import THEMES, resolve_theme

from helpers import SAMPLE


def test_sample_html_contains_the_study_furniture():
    html = render_html(load_project(SAMPLE))
    for marker in (
        "coverpage",
        "Covenant Blessing",
        "class=\"verse\"",
        "Genesis 12:1-3",
        "lang=\"he\"",
        "dir=\"rtl\"",
        "class=\"rabbi\"",
        "class=\"faith\"",
        "class=\"take\"",
        "class=\"infographic\"",
        "<svg",
        "How the blessing moves",
        "public domain",
        "target-counter",
    ):
        assert marker in html
    assert "בְּרָכָה" in html
    assert "εὐλογέω" in html


def test_stylesheet_keeps_print_rules_for_every_theme():
    for name, theme in THEMES.items():
        css = build_css(theme, "Header", 'Footer "quoted"')
        assert "@page" in css
        assert "size: A4" in css
        assert "orphans: 3" in css
        assert "widows: 3" in css
        assert "counter(page)" in css
        assert theme.ink in css
        assert name != "missing"
    navy = build_css(resolve_theme("navy-gold"), "Covenant Blessing", "Footer")
    assert "#0B2545" in navy
    assert "page: opener" in navy
    assert "div.opener" not in navy
    assert "#C9A227" in navy
    assert "#FBF6E9" in navy
    emerald = build_css(resolve_theme("emerald-ivory", {"accent": "#112233"}), "H", "F")
    assert "#112233" in emerald
    assert "#C4A265" not in emerald


def test_bad_override_is_rejected():
    try:
        resolve_theme("navy-gold", {"accent": "gold"})
    except ValueError as exc:
        assert "hex" in str(exc).lower()
    else:
        raise AssertionError("expected a colour error")
