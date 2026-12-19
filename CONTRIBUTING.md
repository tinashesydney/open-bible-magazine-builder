# Contributing

Open Bible Magazine is a Python library and a command-line publisher. Changes should keep `bible-mag init`, `bible-mag check`, `bible-mag export`, and `bible-mag build` working on the sample book.

## Setup

Use Python 3.10 or newer. WeasyPrint needs Pango and Cairo. On Debian or Ubuntu:

```bash
sudo apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0
python -m pip install -e ".[dev]"
```

On macOS, `brew install weasyprint` installs the libraries the Python package expects. Then install this project with pip as above.

## Tests

```bash
pytest
bible-mag check examples/covenant-blessing-sample/book.yaml
bible-mag export examples/covenant-blessing-sample/book.yaml --format osf -o /tmp/covenant-blessing.osf.json
bible-mag export examples/covenant-blessing-sample/book.yaml --format epub -o /tmp/covenant-blessing.epub
bible-mag build examples/covenant-blessing-sample/book.yaml -o /tmp/covenant-blessing.pdf
```

`pytest` includes a PDF build of the sample. A change that only touches wording in a chapter should still pass `check`. A change to themes, CSS, or block syntax should be covered by a unit test and by the sample build.

## Adding a theme

1. Add a `Theme` in `src/bible_mag/themes.py` and register it in `THEMES`.
2. Keep every colour a hex value. `accent` must stay readable as a rule on white and as text on `ink`.
3. The scroll box (`rabbi` / `rabbi_bg`) should stay visually distinct from the main ink, because it is a second voice on the page.
4. Add a test that the theme name resolves and that its ink colour appears in the generated CSS.

`theme_overrides` in `book.yaml` can replace any colour field without a code change. Overrides are for a single book. A new built-in theme is for a palette other books should be able to ask for by name.

## Adding an infographic

Built-in kinds are `chain`, `timeline`, and `comparison`. They are drawn as SVG in `src/bible_mag/infographics.py` and wrapped by the figure chrome in `render.py`.

A new kind needs:

- a name added to `INFOGRAPHIC_KINDS`
- a parser branch that states the minimum and maximum item counts
- an SVG function that takes colours from the `Theme` and escapes every text node
- a unit test that the SVG parses as XML and contains the item labels

Prefer a few short labels over a paragraph inside the SVG. SVG text does not wrap on its own; the helper `_wrap` breaks lines by character count.

## Scripture

The sample book quotes the American Standard Version (1901) and the King James Version, both public domain. Do not add a copyrighted translation to the sample or the tests.

If you change a quotation, check it against a public-domain source and keep the citation in the verse block accurate. `bible-mag check` counts the citation, not the number of sentences in the panel.

The compliance checker is a counting tool. It is not permission to quote a copyrighted Bible. Publishers still need the current terms for their translation. See the README section on Lockman-style limits.

## Pull requests

Keep the diff limited to the change you are making. Update the README syntax guide when a directive or a `book.yaml` field changes. Do not add personal names, machine-specific paths, or a single congregation's book as a default.
