"""Scaffold a new teaching-book project."""

from __future__ import annotations

from pathlib import Path

BOOK_YAML = """\
title: A New Teaching Book
subtitle: Notes for a magazine-style study
series: Open Bible Studies
edition: Draft
byline: A teaching book
publisher: Open Bible Magazine
theme: {theme}
language: en
header: A New Teaching Book
footer: Open Bible Studies · A New Teaching Book
cover_note: |
  Public-domain Scripture
  King James Version
# theme_overrides:
#   accent: "#B8860B"
scripture:
  translation: KJV
  verse_limit: 1000
  word_percent_limit: 50
  copyright_notice: |
    Scripture quotations marked KJV are from the King James Version,
    which is in the public domain.
copyright: |
  Teaching prose in this draft is yours to revise.
  The Open Bible Magazine tools that built it are MIT licensed.
reading_note: |
  Cream panels are Scripture. Word cards pause on the original languages.
  Scroll boxes and teaching cards hold study notes. Takeaways close a chapter.
chapters:
  - chapters/01-the-opening.md
  - chapters/02-a-word-to-keep.md
"""

CHAPTER_ONE = """\
---
title: The Opening Word
deck: A beginning that is already a blessing
---

A study can start with a definition, or it can start with a sentence that has
been read aloud for centuries. This chapter does the second. The point of the
page is to show the furniture of a teaching book: a Scripture panel, a word
card, a study note, and a picture made of type.

:::verse John 1:1-3 (KJV)
In the beginning was the Word, and the Word was with God, and the Word was God.
The same was in the beginning with God. All things were made by him; and without
him was not any thing made that was made.
:::

The quotation is public domain. The sentences around it are the teaching. That
proportion is the whole of the compliance check this project will run: count
the verses you quoted, then ask whether the Scripture has become most of the book.

:::word-card
term: λόγος
transliteration: logos
strongs: G3056
meaning: word, message, reason, account
:::

:::infographic chain
title: How a page teaches
eyebrow: Four moves
caption: A chapter can move in a straight line and still leave room to linger.
- Read | The text, in a panel of its own
- Pause | One word, held up to the light
- Note | A question the tradition already asked
- Keep | A few lines you can carry
:::

## What the opening is doing

John does not ease into the subject. The Word is already there, already with
God, already the one through whom things are made. A magazine page should be
as direct. Say the claim, show the text, then give the reader a place to stand.

:::takeaways
- Begin with the text you actually want read.
- Keep original-language notes short enough to finish on one card.
- Let the teaching prose outweigh the quotation.
:::
"""

CHAPTER_TWO = """\
---
title: A Word to Keep
deck: Peace enough for a green pasture
---

The second chapter is here so a new book already has a table of contents worth
turning. Psalm 23 is short, familiar, and in the public domain. The notes beside
it are original to this scaffold. Replace them.

:::verse Psalm 23:1-2 | KJV
The LORD is my shepherd; I shall not want. He maketh me to lie down in green
pastures: he leadeth me beside the still waters.
:::

:::rabbis
source: Study note, not a quotation
Readers in the Jewish tradition often linger on the shepherd image as care that
is practical: food, water, a place to lie down. This box is for that kind of
observation. Do not invent a saying and attach a sage's name to it.
:::

:::teachers
source: Study note
The psalm's gift is not a theory of leadership. It is a claim about being led,
and about rest that happens in a real field. Teach that claim in your own words.
:::

:::infographic timeline
title: The psalm's first movement
eyebrow: Psalm 23:1-2
- Shepherd | The LORD
- Lack | I shall not want
- Rest | Green pastures
- Water | Still waters
:::

:::takeaways
- Two chapters are enough to prove a book builds.
- Name sources honestly when a box is your own study note.
- Swap this scaffold for the argument you actually want to print.
:::
"""


def init_project(directory: Path, *, theme: str = "navy-gold", force: bool = False) -> Path:
    """Create a book skeleton. Returns the new book.yaml path."""

    directory = Path(directory)
    if directory.exists() and any(directory.iterdir()) and not force:
        raise FileExistsError(
            f"{directory} is not empty. Choose another folder, or pass --force to overwrite the scaffold files."
        )
    chapters = directory / "chapters"
    chapters.mkdir(parents=True, exist_ok=True)
    book = directory / "book.yaml"
    book.write_text(BOOK_YAML.format(theme=theme), encoding="utf-8")
    (chapters / "01-the-opening.md").write_text(CHAPTER_ONE, encoding="utf-8")
    (chapters / "02-a-word-to-keep.md").write_text(CHAPTER_TWO, encoding="utf-8")
    return book
