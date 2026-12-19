# open-bible-magazine-builder

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![Powered by scripture-verify](https://img.shields.io/badge/compliance-scripture--verify%20v2-1b5e4a.svg)](https://github.com/tinashesydney/scripture-verify)

**Turn Markdown Bible study notes into magazine-style A4 teaching books (PDF) and validated Open Study Format (OSF v1) JSON.**

## Ecosystem (3-Repo Suite)

| Repository | Role |
| --- | --- |
| **[scripture-verify](https://github.com/tinashesydney/scripture-verify)** | Core citation & publisher-rights linter and OSF v1 JSON Schema home |
| **[open-bible-magazine-builder](https://github.com/tinashesydney/open-bible-magazine-builder)** (this repo) | Markdown-to-A4 magazine PDF compiler and OSF v1 exporter |
| **[covenant-explorer](https://github.com/tinashesydney/covenant-explorer)** | Interactive web workspace for any OSF v1 study |

## What's New in v2.0

- **Single Source of Truth for Compliance:** `bible-mag check` now delegates Scripture reference verification and publisher quotation limits directly to `scripture-verify` (including `--profile crossway-esv-2025`, `biblica-niv`, `lockman-nasb`, `tyndale-nlt`).
- **One-Command OSF v1 Export:** `bible-mag export book.yaml --format osf -o study.osf.json` emits a schema- and SHA-256-hash-verified OSF v1 JSON file that opens directly in **covenant-explorer**.

## Quickstart

```bash
pip install open-bible-magazine

# Scaffold a new teaching book
bible-mag init my-study --theme navy-gold

# Run Scripture compliance checks via scripture-verify
bible-mag check examples/covenant-blessing-sample/book.yaml --profile lockman-nasb

# Export to Open Study Format (OSF v1) JSON for covenant-explorer
bible-mag export examples/covenant-blessing-sample/book.yaml --format osf -o study.osf.json

# Build a print-ready A4 PDF
bible-mag build examples/covenant-blessing-sample/book.yaml -o covenant-blessing.pdf
```

## License

MIT License — see [LICENSE](LICENSE), [DATA-LICENSE.md](DATA-LICENSE.md), and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
