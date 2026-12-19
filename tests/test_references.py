import pytest

from bible_mag.references import ReferenceError, count_reference


@pytest.mark.parametrize(
    ("citation", "expected"),
    [
        ("John 3:16", 1),
        ("Genesis 12:1-3", 3),
        ("Genesis 12:1–3", 3),
        ("Genesis 12:1—3", 3),
        ("Romans 8:28, 31-32", 3),
        ("Psalm 23:1-3; John 1:1", 4),
        ("1 Corinthians 13:4-7", 4),
        ("Song of Solomon 2:1", 1),
        ("3 John 1:4-5", 2),
        ("Genesis 12:1-3; 15:6", 4),
        ("Genesis 12:1-3, 15:6", 4),
        ("Genesis 12:1-3 (ASV)", 3),
        ("Psalm 119:1-176", 176),
        ("  John   1:1-3  ", 3),
    ],
)
def test_count_reference(citation, expected):
    assert count_reference(citation) == expected


@pytest.mark.parametrize(
    "citation",
    ["", "Genesis 12", "Genesis 12:3-1", "John 3:16 extra", "not a reference"],
)
def test_bad_reference(citation):
    with pytest.raises(ReferenceError):
        count_reference(citation)
