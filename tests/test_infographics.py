import xml.etree.ElementTree as ET

import pytest

from bible_mag.blocks import Graphic, GraphicItem, parse_chapter
from bible_mag.infographics import render_infographic
from bible_mag.themes import THEMES
from pathlib import Path


def _graphic(kind: str, body: str) -> Graphic:
    chapter = parse_chapter(Path("ch.md"), f":::infographic {kind}\n{body}\n:::\n", number=1)
    assert chapter.errors == [], chapter.errors
    return next(block for block in chapter.blocks if isinstance(block, Graphic))


def test_chain_timeline_and_comparison_are_valid_svg():
    chain = _graphic(
        "chain",
        "title: Moves\n- Called | Leave\n- Sent | Nations\n",
    )
    timeline = _graphic(
        "timeline",
        "title: Night\neyebrow: Genesis 15\n- Brought out | Night\n- Reckoned | Trust\n",
    )
    comparison = _graphic(
        "comparison",
        "title: Given\nleft: Gift\nright: Aim\n- A land | The nations\n- A seed | A name\n",
    )
    for graphic, label in ((chain, "Called"), (timeline, "Brought out"), (comparison, "A land")):
        svg = render_infographic(graphic, THEMES["navy-gold"])
        ET.fromstring(svg)
        assert label in svg
        assert "#0B2545" in svg or "#C9A227" in svg


def test_comparison_requires_column_titles():
    chapter = parse_chapter(
        Path("ch.md"),
        ":::infographic comparison\ntitle: Given\n- A land | A name\n- A seed | A people\n:::\n",
        number=1,
    )
    assert any("left and right" in error for error in chapter.errors)


def test_graphic_item_round_trip():
    graphic = Graphic(
        kind="timeline",
        title="A <title> & more",
        eyebrow="At a glance",
        caption="",
        left="",
        right="",
        items=[GraphicItem("Call", "Go")],
        line=1,
    )
    # Parser minimum is two items; the renderer itself must still escape.
    graphic.items.append(GraphicItem("Stay", "Here"))
    svg = render_infographic(graphic, THEMES["burgundy-cream"])
    ET.fromstring(svg)
    assert "A &lt;title&gt; &amp; more" in svg
    assert "#5C1A2E" in svg


@pytest.mark.parametrize("kind", ["chain", "timeline", "comparison"])
def test_each_theme_can_draw_each_kind(kind):
    body = "title: Sample\nleft: One\nright: Two\n- Alpha | First\n- Beta | Second\n"
    graphic = _graphic(kind, body)
    for theme in THEMES.values():
        ET.fromstring(render_infographic(graphic, theme))
