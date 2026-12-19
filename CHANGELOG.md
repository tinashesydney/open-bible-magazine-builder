# Changelog

## 3.0.0 — 2026-12-19

### Fixed

- Scripture cited in prose is included in the verse count, scripture-word count, and publisher limits. A quotation stored once is not counted twice.
- A structured verse reference that scripture-verify cannot recognise is a located error. Passing reference evidence is not recorded for that block. Compound citations still inherit the book name.
- `bible-mag init` for a translation without bundled sample text (including NASB and WEB) no longer places editing instructions inside scripture blocks or asserts a permission it has not established. Publication commands refuse the unfinished scaffold, and `--skip-check` / `--allow-failing-evidence` do not waive that refusal.
- Strong's fields are validated as a whole identifier. Internal whitespace is not stripped, and a number longer than five digits is not treated as unseen. The exported gloss is checked with the same `gloss (H1234)` probe OSF verification uses.
- The default KJV scaffold and the sample book keep original teaching notes out of `rabbinic_notes`. Word-card glosses that would fail lexical verification were aligned with the bundled lexicon. Scripture quotation text is unchanged.
- `atomic_publish` preserves an existing file mode and applies the process umask to a new file.
- `--allow-failing-evidence` no longer records one Strong's finding as both an error and a warning, and it does not turn a failed dimension into a pass. Reference and lexical failures follow the same override rule.
- An empty or unknown diagnostic code is reported as an uncoded diagnostic. It is not forced into the lexical dimension.
- OSF export omits a blank optional URI (`source_url`, `url`, `license_url`) instead of writing `""`.

### Changed

- Package version is 3.0.0.
- `scripture-verify` is accepted from `2.5.0` up to, but not including, `4.0.0`. CI continues to install scripture-verify commit `0f5b9324629606a9fec6e2a20cd8514b2bc57f96` (v2.5.0, current `main`).
- The build requires `setuptools>=78.1.1`.
- EPUBCheck 5.4.0 is downloaded only after its SHA-256 is checked.
- Checkout in CI does not persist credentials.
- README install instructions use Git until the packages are on PyPI. Tagged PDF output is described as WeasyPrint's `pdf/ua-1` variant, not as an ISO 14289-1 certificate.

## 2.5.0

Provenance, one OSF encoding, tagged PDF output, `bible-mag doctor`, and pinned GitHub Actions. See the v2.5 section of the README.
