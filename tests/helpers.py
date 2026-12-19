from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "covenant-blessing-sample" / "book.yaml"


def write_book(directory: Path, chapters: dict[str, str], **fields) -> Path:
    """Write a tiny book.yaml plus chapter files. Returns the book path."""

    chapter_dir = directory / "chapters"
    chapter_dir.mkdir(parents=True, exist_ok=True)
    names = []
    for name, text in chapters.items():
        (chapter_dir / name).write_text(text, encoding="utf-8")
        names.append(f"chapters/{name}")
    book = {
        "title": "Test Book",
        "theme": "navy-gold",
        "scripture": {
            "translation": "KJV",
            "verse_limit": 1000,
            "word_percent_limit": 50,
            "copyright_notice": "Scripture quotations marked KJV are from the King James Version.",
        },
        "chapters": names,
    }
    book.update(fields)
    path = directory / "book.yaml"
    path.write_text(yaml.safe_dump(book, sort_keys=False), encoding="utf-8")
    return path
