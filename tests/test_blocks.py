from pathlib import Path

from bible_mag.blocks import Note, Takeaways, Verse, WordCards, parse_chapter


def test_verse_info_string_and_word_cards():
    text = """\
---
title: Opening
deck: A short deck
---

Intro.

:::verse John 1:1-3 (KJV)
In the beginning was the Word.
:::

:::word-card
term: בְּרָכָה
transliteration: berakhah
strongs: H1293
meaning: blessing
---
term: λόγος
transliteration: logos
strongs: G3056
meaning: word
:::
"""
    chapter = parse_chapter(Path("chapters/01.md"), text, number=1)
    assert chapter.errors == []
    assert chapter.title == "Opening"
    assert chapter.deck == "A short deck"
    verse = next(block for block in chapter.blocks if isinstance(block, Verse))
    assert verse.verse_count == 3
    assert verse.translation == "KJV"
    cards = next(block for block in chapter.blocks if isinstance(block, WordCards))
    assert [card.language for card in cards.cards] == ["he", "el"]


def test_line_number_on_a_bad_verse():
    text = "---\ntitle: Hello\n---\n:::verse not-a-ref\nSome words.\n:::\n"
    chapter = parse_chapter(Path("chapters/01.md"), text, number=1)
    assert chapter.errors
    assert "chapters/01.md:4:" in chapter.errors[0]


def test_unclosed_unknown_and_takeaways():
    text = """\
:::nope
Hello
:::

:::takeaways
- One
plain line
:::

:::verse John 3:16
For God so loved the world.
"""
    chapter = parse_chapter(Path("ch.md"), text, number=2, default_translation="KJV")
    joined = " ".join(chapter.errors)
    assert "unknown directive" in joined
    assert "takeaways items must be a Markdown bullet list" in joined
    assert "missing its closing" in joined


def test_notes_and_headings():
    text = """\
# Kept

Body.

## A second heading

:::rabbis
source: Study note

The verb is an imperative.
:::

:::teachers Study note

Say it in your own words.
:::
"""
    chapter = parse_chapter(Path("ch.md"), text, number=3)
    assert chapter.errors == []
    assert chapter.title == "Kept"
    assert chapter.headings == ["A second heading"]
    notes = [block for block in chapter.blocks if isinstance(block, Note)]
    assert notes[0].heading == "From the Rabbis"
    assert notes[1].kind == "teachers"
    assert notes[1].source == "Study note"
    assert not any(isinstance(block, Takeaways) for block in chapter.blocks)
