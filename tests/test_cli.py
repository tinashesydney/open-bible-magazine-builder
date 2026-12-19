import json

from bible_mag.cli import main

from helpers import ROOT, SAMPLE, write_book

PROSE = "Teaching prose fills the page so the quotation stays a minority. " * 30


def test_check_accepts_a_relative_book_path(monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    assert main(["check", "examples/covenant-blessing-sample/book.yaml"]) == 0
    assert "PASS" in capsys.readouterr().out


def test_check_json_on_the_sample(capsys):
    assert main(["check", str(SAMPLE), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    # Prose citations count as well as verse blocks. Chapter mentions such as
    # "Genesis 12" are the whole chapter, which is how scripture-verify counts them.
    assert payload["scripture"]["verse_count"] == 367


def test_check_fails_on_a_broken_directive(tmp_path, capsys):
    path = write_book(tmp_path, {"01.md": ":::verse\nWords without a reference.\n:::\n" + PROSE})
    assert main(["check", str(path)]) == 1
    assert "FAIL" in capsys.readouterr().out


def test_init_then_check(tmp_path, capsys):
    target = tmp_path / "fresh"
    assert main(["init", str(target), "--theme", "emerald-ivory"]) == 0
    book = target / "book.yaml"
    assert "emerald-ivory" in book.read_text(encoding="utf-8")
    assert (target / "chapters" / "01-the-opening.md").is_file()
    capsys.readouterr()
    assert main(["check", str(book), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


def test_init_refuses_a_non_empty_directory(tmp_path, capsys):
    target = tmp_path / "busy"
    target.mkdir()
    (target / "notes.txt").write_text("keep", encoding="utf-8")
    assert main(["init", str(target)]) == 2
    assert "not empty" in capsys.readouterr().err
    assert not (target / "book.yaml").exists()


def test_missing_book_json(tmp_path, capsys):
    assert main(["check", str(tmp_path / "missing.yaml"), "--json"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
