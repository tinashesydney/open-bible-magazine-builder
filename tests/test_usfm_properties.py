"""USFM import keeps paragraph text with its verse and does not materialize spans."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from bible_mag.usfm import usfm_to_markdown

_WORDS = st.text(alphabet="abcde ", min_size=1, max_size=24).filter(lambda text: text.strip())


def test_paragraph_text_stays_with_the_open_verse():
    markdown = usfm_to_markdown("\\id GEN\n\\c 1\n\\v 1 First words\n\\p more words\n")
    assert ":::verse Genesis 1:1" in markdown
    assert "First words more words" in markdown
    assert ":::verse Genesis 1:2" not in markdown


def test_large_verse_gap_is_a_span_comparison():
    markdown = usfm_to_markdown(
        "\\id GEN\n\\c 1\n\\v 1 In the beginning\n\\v 1000000000 And then\n"
    )
    assert "Genesis 1:1,1000000000" in markdown
    assert "1-1000000000" not in markdown


def test_unsupported_marker_text_is_reported():
    warnings: list[str] = []
    markdown = usfm_to_markdown(
        "\\id GEN\n\\c 1\n\\v 1 Hello\n\\mt A title that must not vanish\n",
        warnings,
    )
    assert warnings
    assert "\\mt" in warnings[0]
    assert "A title that must not vanish" in markdown
    assert "not supported" in markdown


@given(extra=_WORDS, marker=st.sampled_from(["mt", "s", "wj", "add"]))
@settings(max_examples=30, deadline=None)
def test_paragraph_and_unsupported_text_survive(extra: str, marker: str):
    source = (
        "\\id GEN\n\\c 1\n\\p\n\\v 1 First words\n"
        f"\\p {extra}\n"
        f"\\{marker} {extra}\n"
        "\\v 2 Second line\n"
    )
    warnings: list[str] = []
    markdown = usfm_to_markdown(source, warnings)
    assert "First words" in markdown
    assert extra.strip() in markdown
    assert "Second line" in markdown
    assert "Genesis 1:1-2" in markdown
    assert any(marker in warning for warning in warnings)


@given(start=st.integers(min_value=1, max_value=50), count=st.integers(min_value=1, max_value=8))
@settings(max_examples=25, deadline=None)
def test_contiguous_verses_are_a_range_without_building_the_span(start: int, count: int):
    lines = ["\\id GEN", "\\c 1"]
    for offset in range(count):
        lines.append(f"\\v {start + offset} Word{offset}")
    markdown = usfm_to_markdown("\n".join(lines) + "\n")
    if count == 1:
        assert f"Genesis 1:{start}" in markdown
    else:
        assert f"Genesis 1:{start}-{start + count - 1}" in markdown
