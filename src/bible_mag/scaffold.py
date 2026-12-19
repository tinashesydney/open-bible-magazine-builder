"""Scaffold a new teaching-book project."""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

from bible_mag.repro import source_datetime

BOOK_YAML = """\
id: {book_id}
identifier: {identifier}
title: {title}
subtitle: Notes for a magazine-style study
series: Open Bible Studies
edition: Draft
byline: {author}
authors:
  - {author}
study_number: 1
date: {date}
license: MIT
publisher: Open Bible Magazine
theme: {theme}
preset: {preset}
profile: {profile}
language: en
header: {header}
footer: {footer}
cover_note: |
  {cover_note}
# theme_overrides:
#   accent: "#B8860B"
scripture:
  translation: {translation}
  verse_limit: 1000
  word_percent_limit: 50
  copyright_notice: |
    {copyright_notice}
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

:::verse John 1:1-3 (__TRANSLATION__)
__JOHN__
:::

__NOTE__ The sentences around it are the teaching. That
proportion is the whole of the compliance check this project will run: count
the verses you quoted, then ask whether the Scripture has become most of the book.

:::word-card
term: λόγος
transliteration: logos
strongs: G3056
meaning: word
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

:::verse Psalm 23:1-2 | __TRANSLATION__
__PSALM__
:::

:::teachers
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


_GITIGNORE = """\
*.pdf
*.epub
*.osf.json
__pycache__/
.DS_Store
"""

_GITHUB_WORKFLOW = """\
name: CI

on:
  push:
  pull_request:

permissions:
  contents: read

jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with:
          python-version: "3.12"
      - name: Install WeasyPrint system libraries
        run: |
          sudo apt-get update
          sudo apt-get install -y --no-install-recommends \\
            libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b \\
            libffi-dev libjpeg-dev shared-mime-info
      - name: Install bible-mag
        run: |
          python -m pip install "scripture-verify @ git+https://github.com/tinashesydney/scripture-verify.git@0f5b9324629606a9fec6e2a20cd8514b2bc57f96"
          python -m pip install "open-bible-magazine @ git+https://github.com/tinashesydney/open-bible-magazine-builder.git"
      - name: Check the book
        run: bible-mag check book.yaml
"""


_YAML_BOOL = frozenset(
    {"y", "n", "yes", "no", "true", "false", "on", "off", "null", "~"}
)


def _yaml_plain(value: str) -> str:
    """Quote scalars YAML 1.1 would read as booleans, numbers, or broken mappings.

    ``On``, ``No``, ``Yes``, and ``2026`` are not strings when they are left
    bare. ``A Study: Grace`` is not a legal plain scalar because of ``: ``.
    """

    text = value or ""
    plain = bool(text) and re.fullmatch(r"[A-Za-z][A-Za-z0-9 .'_-]*", text) is not None
    if (
        not plain
        or text.lower() in _YAML_BOOL
        or ": " in text
        or re.fullmatch(r"[+-]?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?", text)
        or re.fullmatch(r"\d{4}-\d{2}-\d{2}", text)
    ):
        return json.dumps(text, ensure_ascii=False)
    return text


_JOHN_KJV = (
    "In the beginning was the Word, and the Word was with God, and the Word was God. "
    "The same was in the beginning with God. All things were made by him; and without "
    "him was not any thing made that was made."
)
_JOHN_ASV = (
    "In the beginning was the Word, and the Word was with God, and the Word was God. "
    "The same was in the beginning with God. All things were made through him; and without "
    "him was not anything made that hath been made."
)
_PSALM_KJV = (
    "The LORD is my shepherd; I shall not want. He maketh me to lie down in green "
    "pastures: he leadeth me beside the still waters."
)
_PSALM_ASV = (
    "Jehovah is my shepherd; I shall not want. He maketh me to lie down in green "
    "pastures; He leadeth me beside still waters."
)


def _sample_chapters(translation: str) -> tuple[str, str]:
    label = translation or "KJV"
    folded = label.upper()
    if folded == "ASV":
        john, psalm = _JOHN_ASV, _PSALM_ASV
        note = "The quotation is the American Standard Version, which is in the public domain."
    elif folded == "KJV":
        john, psalm = _JOHN_KJV, _PSALM_KJV
        note = "The quotation is public domain."
    else:
        # Instructions stay outside the verse block. An empty quotation is a
        # structural error, so check, PDF, EPUB, and OSF all refuse the scaffold
        # until the author supplies the text. WEB has no bundled sample either.
        john = ""
        psalm = ""
        note = (
            f"This scaffold is not ready to publish. {label} text is not bundled. "
            "Write the quotation you have permission to print inside each verse block, "
            "then replace the copyright notice. This file does not assert that permission."
        )
    tokens = {
        "__TRANSLATION__": label,
        "__JOHN__": john,
        "__PSALM__": psalm,
        "__NOTE__": note,
    }
    chapter_one = CHAPTER_ONE
    chapter_two = CHAPTER_TWO
    for key, value in tokens.items():
        chapter_one = chapter_one.replace(key, value)
        chapter_two = chapter_two.replace(key, value)
    return chapter_one, chapter_two


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "study").lower()).strip("-")
    return cleaned or "study"


def init_project(
    directory: Path,
    *,
    theme: str = "navy-gold",
    force: bool = False,
    title: str | None = None,
    author: str | None = None,
    translation: str | None = None,
    profile: str | None = None,
    preset: str | None = None,
    ci: str | None = None,
) -> Path:
    """Create a book skeleton. Returns the new book.yaml path."""

    directory = Path(directory)
    if directory.exists() and any(directory.iterdir()) and not force:
        raise FileExistsError(
            f"{directory} is not empty. Choose another folder, or pass --force to overwrite the scaffold files."
        )
    chapters = directory / "chapters"
    chapters.mkdir(parents=True, exist_ok=True)
    book_title = (title or "A New Teaching Book").strip() or "A New Teaching Book"
    book_author = (author or "A teaching book").strip() or "A teaching book"
    book_translation = (translation or "KJV").strip() or "KJV"
    book_preset = (preset or "a4").strip() or "a4"
    book_profile = (profile or "").strip()
    if book_translation.upper() in {"KJV", "ASV"}:
        copyright_notice = (
            f"Scripture quotations marked {book_translation} are from the {book_translation}, "
            "which is in the public domain."
        )
    else:
        copyright_notice = (
            f"This scaffold does not include {book_translation} text and does not "
            f"assert permission to quote it. Replace this notice with the publisher's "
            f"required statement when you add quotations."
        )
    book = directory / "book.yaml"
    book.write_text(
        BOOK_YAML.format(
            theme=theme,
            title=_yaml_plain(book_title),
            header=_yaml_plain(book_title),
            footer=_yaml_plain(f"Open Bible Studies · {book_title}"),
            author=_yaml_plain(book_author),
            translation=_yaml_plain(book_translation),
            preset=book_preset,
            profile=_yaml_plain(book_profile) if book_profile else '""',
            book_id=_slug(book_title),
            identifier=f"urn:uuid:{uuid.uuid4()}",
            date=_yaml_plain(source_datetime().date().isoformat()),
            cover_note=f"Scripture quotations marked {book_translation}",
            copyright_notice=copyright_notice,
        ),
        encoding="utf-8",
    )
    chapter_one, chapter_two = _sample_chapters(book_translation)
    (chapters / "01-the-opening.md").write_text(chapter_one, encoding="utf-8")
    (chapters / "02-a-word-to-keep.md").write_text(chapter_two, encoding="utf-8")
    (directory / ".gitignore").write_text(_GITIGNORE, encoding="utf-8")
    if ci == "github":
        workflow = directory / ".github" / "workflows"
        workflow.mkdir(parents=True, exist_ok=True)
        (workflow / "ci.yml").write_text(_GITHUB_WORKFLOW, encoding="utf-8")
    return book
