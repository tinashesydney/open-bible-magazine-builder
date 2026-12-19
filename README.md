# open-bible-magazine-builder

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![Powered by scripture-verify](https://img.shields.io/badge/compliance-scripture--verify%20v2-1b5e4a.svg)](https://github.com/tinashesydney/scripture-verify)

**Turn Markdown Bible study notes into magazine-style A4 teaching books (PDF), EPUB 3, and validated Open Study Format (OSF v1) JSON.**

## Ecosystem (3-Repo Suite)

| Repository | Role |
| --- | --- |
| **[scripture-verify](https://github.com/tinashesydney/scripture-verify)** | Core citation & publisher-rights linter and OSF v1 JSON Schema home |
| **[open-bible-magazine-builder](https://github.com/tinashesydney/open-bible-magazine-builder)** (this repo) | Markdown-to-A4 magazine PDF compiler, EPUB 3 exporter, and OSF v1 exporter |
| **[covenant-explorer](https://github.com/tinashesydney/covenant-explorer)** | Interactive web workspace for any OSF v1 study |

## What's New in v3.0

- **Quotations in prose count.** `bible-mag check` measures scripture cited in verse blocks and in the surrounding prose in one assessment. A verse quoted only in a paragraph is no longer invisible to the verse limit or the word-percentage cap. The same quotation is not counted twice because it was stored in two strings.
- **Structured references must parse.** A verse block whose reference scripture-verify cannot recognise (`Genessis 1:1`, a bare `1:1`) is a located error. A compound citation such as `Genesis 12:1-3; 15:6` still inherits the book. Passing reference evidence is not recorded for a block the verifier would drop.
- **Scaffolds do not pretend to be finished.** `bible-mag init --translation NASB` or `WEB` leaves the verse blocks empty and does not claim a permission or a public-domain quotation that was never supplied. `check`, PDF, EPUB, and OSF all refuse that scaffold, including with `--skip-check` and `--allow-failing-evidence`. KJV and ASV still ship their public-domain sample text.
- **Strong's identifiers are not repaired.** `G27 17` is not saved as `G2717`, and `G999999` is not treated as a number the checker failed to see. The gloss exported to OSF is the gloss `osf verify` checks (`meaning (G3056)`).
- **Study notes stay study notes.** The default scaffold and the sample book keep original commentary in teaching blocks. They do not invent a rabbinic citation so that export will pass.
- **Private files stay private.** Replacing an output file keeps its existing mode. A new file follows the process umask instead of being forced to `0644`.
- **Evidence overrides do not rewrite the result.** `--allow-failing-evidence` may publish a failed lexical or reference dimension. It does not turn that dimension into a pass, and it does not count the same finding as both an error and a warning. An empty diagnostic code is an internal error, not a lexical failure.
- **Optional URLs are omitted when blank.** An OSF export does not write `"source_url": ""`. Under OSF v1 the property is optional, and an empty string is not a URI.
- **scripture-verify 2.5 through 3.x.** The dependency is `scripture-verify>=2.5.0,<4.0.0`. CI still installs current `main`, commit `0f5b9324629606a9fec6e2a20cd8514b2bc57f96` (v2.5.0), until v3.0.0 of that package is published.
- **Tagged PDF, not a PDF/UA certificate.** WeasyPrint may write the `pdf/ua-1` variant (headings, bookmarks, language, and a document title). This repository does not claim ISO 14289-1 conformance unless a veraPDF run is part of CI.

## What's New in v2.5

- **Accurate provenance.** A passage keeps the translation it names. When a study quotes more than one translation, `rights.scripture_translation` is `mixed` and each passage records its own label. Unknown provenance fails with `file:line` instead of being recorded as Public Domain. A rabbinic note does not inherit `book.edition`.
- **One OSF encoding.** Text is normalized to Unicode NFC before `content_hash`. The export is encoded once, checked against the 5,000,000 byte and 32-level limits, validated, and written with `os.replace`.
- **Tagged PDF.** Chapter titles are headings, pages have bookmarks, `/Lang` follows `book.yaml`, and WeasyPrint writes `pdf/ua-1` when that variant is available. That variant is tagged structure, not an ISO 14289-1 certificate. Images need an `alt` attribute (`alt=""` for decorative).
- **`bible-mag doctor`.** Reports WeasyPrint, Hebrew and Greek font coverage, and the scripture-verify version. Manifest errors include `file:line:col` and a suggestion, and a failed `check` or `export` prints the next command.
- **Pinned actions.** Third-party GitHub Actions are pinned to commit SHAs, including the workflow `bible-mag init --ci github` writes. Dependabot checks them weekly.
- **scripture-verify 2.5.0.** Evidence dimensions come from that release's `derive_dimensions`. CI installs commit `0f5b9324629606a9fec6e2a20cd8514b2bc57f96`.

## What's New in v2.4

- **Stable OSF ids.** Repeated citations no longer collide with a verse-range id. Natural passage ids and the study id are reserved first; a taken suffix becomes `…-occ-2`. Quotation percentages are compared unrounded, with the same boundary rules as scripture-verify 2.3.0.
- **EPUB 3.3 and print contrast.** The cover is in the spine (`linear="no"`). The package `dir` follows the book language. Verse labels and word-card transliterations use the theme ink so every built-in theme clears WCAG AA 4.5:1. NFD Greek combining marks stay inside one run.
- **Publication boundaries.** WeasyPrint can only read regular files inside the book (or the bundled fonts) and small image `data:` URLs. Book YAML and chapter frontmatter are capped before they are parsed. Symlinks that resolve outside the book are rejected. `--explorer-compatible` refuses an OSF file above 5,000,000 UTF-8 bytes. The generated EPUB identifier no longer depends on the directory path.
- **scripture-verify 2.3.0.** `content_hash` uses that release's RFC 8785 JCS, including the tiny-decimal and subnormal vectors.

## What's New in v2.3

- **EPUBCheck and Ace.** The EPUB stylesheet no longer uses `unicode-bidi`. Direction comes from `dir` on the element. Takeaway links inherit their box colour. Chapters, the table of contents, verse figures, and landmarks carry matching DPUB roles. `dcterms:conformsTo` is written only when `book.yaml` sets `conforms_to`.
- **One Markdown pipeline.** PDF and EPUB share python-markdown (`extra`, `sane_lists`, `smarty`, `tables`). EPUB asks for XHTML, sanitizes the fragment, and checks that every XHTML document parses as XML. Local images are packaged; an image needs alt text.
- **Stable books.** `book.yaml` can set `id`, `study_number`, `identifier`, `authors`, `date`, and `cover` (`book.schema.json`). Passage ids come from the Scripture reference. `content_hash` is RFC 8785 canonical JSON. `SOURCE_DATE_EPOCH` fixes EPUB, PDF, and OSF timestamps.
- **Print presets and import.** `bible-mag build --preset` accepts `a4`, `a5`, `letter`, `kdp-6x9`, and `ingram-6x9`, with mirrored pages and `--pdf-variant` when WeasyPrint supports it. `bible-mag init` writes identity, `.gitignore`, and an optional GitHub workflow. `bible-mag import usfm` turns `\id`, `\c`, `\v`, `\p`, and `\q` into book Markdown.

## What's New in v2.2

- **Honest OSF evidence.** Strong's fields must be a whole identifier. A Greek word with no number is not saved as Hebrew `H1`, and `G3056x` is not repaired into `G3056`. Lexical evidence comes from scripture-verify (`SV304` and malformed-number errors). Dimensions that were not checked stay `not_checked`. `rights.license` is the `license` value in `book.yaml`. Every translation actually quoted is listed in `sources`.
- **One preflight for every format.** `bible-mag build`, `--format osf`, and `--format epub` all stop on a missing chapter, an unclosed directive, or any other structural error, and they leave an existing output file in place. Finished files are swapped in with `os.replace` only after the new file is complete.
- **EPUB reading and print fixes.** A relative link such as `[Next](two.md#grace)` becomes `chapter-02.xhtml#grace`, and a missing target is rejected. Ancient Greek is marked `lang="grc"`. The package document carries EPUB accessibility metadata. Prose loses `<script>`, `<iframe>`, `<object>`, and `<link>` tags. Print CSS isolates bidirectional text and keeps `.verse` and `.word` from splitting across pages.

## What's New in v2.1

- **Pure-MIT EPUB 3 export.** `bible-mag export book.yaml --format epub -o study.epub` writes an EPUB 3 reading edition with Python's `zipfile` module, so the export path stays under this project's MIT license. The first zip entry is the uncompressed `mimetype` file (`application/epub+zip`). The archive also contains `META-INF/container.xml`, `OEBPS/content.opf` (Dublin Core metadata, manifest, and spine), `OEBPS/nav.xhtml` (the EPUB 3 navigation document), `OEBPS/styles.css`, and one XHTML file per chapter. Chapter files include Scripture panels, Hebrew and Greek word cards, and takeaways.
- **Renderer interface.** Print backends live in `bible_mag.renderers`. `Renderer` is the protocol. `WeasyPrintRenderer` is the default used by `bible-mag build`. `TypstRenderer` is optional: this package does not depend on Typst, and selecting `--renderer typst` without the Typst CLI or the `typst` Python package raises an install message. A default install keeps using WeasyPrint.

## What's New in v2.0

- **Single Source of Truth for Compliance:** `bible-mag check` now delegates Scripture reference verification and publisher quotation limits directly to `scripture-verify` (including `--profile crossway-esv-2025`, `biblica-niv`, `lockman-nasb`, `tyndale-nlt`).
- **One-Command OSF v1 Export:** `bible-mag export book.yaml --format osf -o study.osf.json` emits a schema- and SHA-256-hash-verified OSF v1 JSON file that opens directly in **covenant-explorer**.

## Quickstart

```bash
# scripture-verify is not on PyPI yet. Install the commit CI tests, then this package.
pip install "scripture-verify @ git+https://github.com/tinashesydney/scripture-verify.git@0f5b9324629606a9fec6e2a20cd8514b2bc57f96"
pip install "open-bible-magazine @ git+https://github.com/tinashesydney/open-bible-magazine-builder.git"

# Scaffold a new teaching book
bible-mag init my-study --theme navy-gold

# Run Scripture compliance checks via scripture-verify
bible-mag check examples/covenant-blessing-sample/book.yaml --profile lockman-nasb

# Export to Open Study Format (OSF v1) JSON for covenant-explorer
bible-mag export examples/covenant-blessing-sample/book.yaml --format osf -o study.osf.json

# Export an EPUB 3 book (stdlib zipfile, MIT)
bible-mag export examples/covenant-blessing-sample/book.yaml --format epub -o covenant-blessing.epub

# Build a print-ready A4 PDF (WeasyPrint by default)
bible-mag build examples/covenant-blessing-sample/book.yaml -o covenant-blessing.pdf
```

## EPUB 3

`--format` accepts `osf` (default) and `epub`.

OSF JSON is written to `-o`, or to stdout when `-o` is omitted. EPUB is a zip archive, so it is written to `-o`, or to `book.epub` beside `book.yaml` when `-o` is omitted.

```bash
bible-mag export path/to/book.yaml --format epub
# writes path/to/book.epub
```

The exporter is `src/bible_mag/export_epub.py`. It builds the Open Container Format archive with `zipfile` only.

## Renderers

`bible-mag build` calls `WeasyPrintRenderer` unless you pass `--renderer`.

```python
from bible_mag.renderers import get_renderer

get_renderer()          # WeasyPrintRenderer
get_renderer("typst")   # TypstRenderer
```

`TypstRenderer` looks for a `typst` executable, then for an importable `typst` package. When neither is present, `render` raises `RendererUnavailable` and tells you how to install Typst. Importing `bible_mag.renderers` does not import Typst, and `bible-mag build` without `--renderer typst` does not need it.

```bash
# Optional, after Typst itself is installed
bible-mag build examples/covenant-blessing-sample/book.yaml -o covenant-blessing.pdf --renderer typst
```

## License

MIT License — see [LICENSE](LICENSE), [DATA-LICENSE.md](DATA-LICENSE.md), and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
