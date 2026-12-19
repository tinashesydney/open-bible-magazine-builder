"""Renderer protocol: WeasyPrint by default, Typst only when installed."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from bible_mag.build import build_pdf
from bible_mag.cli import main
from bible_mag.renderers import (
    TYPST_INSTALL_MESSAGE,
    Renderer,
    RendererUnavailable,
    TypstRenderer,
    WeasyPrintRenderer,
    get_renderer,
    html_to_typst,
)

from helpers import SAMPLE


def test_default_renderer_is_weasyprint():
    renderer = get_renderer()
    assert isinstance(renderer, WeasyPrintRenderer)
    assert isinstance(renderer, Renderer)
    assert renderer.name == "weasyprint"
    assert isinstance(get_renderer("weasyprint"), WeasyPrintRenderer)
    assert isinstance(get_renderer("default"), WeasyPrintRenderer)


def test_typst_renderer_satisfies_the_protocol():
    renderer = get_renderer("typst")
    assert isinstance(renderer, TypstRenderer)
    assert isinstance(renderer, Renderer)
    assert renderer.name == "typst"


def test_unknown_renderer_is_rejected():
    with pytest.raises(RendererUnavailable, match="weasyprint"):
        get_renderer("latex")


def test_typst_import_is_not_required_for_the_default(monkeypatch):
    import sys

    sys.modules.pop("typst", None)
    monkeypatch.setattr("bible_mag.renderers.typst_backend", lambda: None)
    import bible_mag.renderers as renderers

    assert "typst" not in sys.modules
    assert renderers.TypstRenderer().available() is False


def test_typst_renderer_explains_the_install_when_missing(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("bible_mag.renderers.typst_backend", lambda: None)
    renderer = TypstRenderer()
    assert renderer.available() is False
    with pytest.raises(RendererUnavailable, match="pip install typst"):
        renderer.render("<html><body><p>Peace</p></body></html>", tmp_path / "book.pdf")
    assert TYPST_INSTALL_MESSAGE.startswith("Typst is not installed")
    assert not (tmp_path / "book.pdf").exists()


def test_build_cli_reports_a_missing_typst_install(tmp_path: Path, capsys, monkeypatch):
    monkeypatch.setattr("bible_mag.renderers.typst_backend", lambda: None)
    output = tmp_path / "study.pdf"
    code = main(["build", str(SAMPLE), "-o", str(output), "--renderer", "typst"])
    assert code == 2
    error = capsys.readouterr().err
    assert "bible-mag:" in error
    assert "pip install typst" in error
    assert "WeasyPrint" in error
    assert not output.exists()


def test_typst_renderer_compiles_through_the_cli_when_present(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("bible_mag.renderers.typst_backend", lambda: "cli")
    seen: dict[str, str] = {}

    def fake_run(command, **kwargs):
        source = Path(command[-2]).read_text(encoding="utf-8")
        seen["source"] = source
        Path(command[-1]).write_bytes(b"%PDF-typst")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("bible_mag.renderers.subprocess.run", fake_run)
    output = tmp_path / "book.pdf"
    TypstRenderer().render(
        "<html><head><title>A # B</title></head><body><p>Peace &amp; quiet</p></body></html>",
        output,
    )
    assert output.read_bytes().startswith(b"%PDF")
    assert r"\#" in seen["source"]
    assert "Peace & quiet" in seen["source"]
    assert "#set page" in seen["source"]


def test_typst_cli_failure_is_a_renderer_error(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("bible_mag.renderers.typst_backend", lambda: "cli")

    def fake_run(command, **kwargs):
        raise subprocess.CalledProcessError(1, command, stderr="unknown variable: blessing\n")

    monkeypatch.setattr("bible_mag.renderers.subprocess.run", fake_run)
    with pytest.raises(RendererUnavailable, match="unknown variable: blessing"):
        TypstRenderer().render("<html><body><p>Hi</p></body></html>", tmp_path / "book.pdf")


def test_html_to_typst_escapes_markup():
    source = html_to_typst("<html><body><p>1 < 2</p><style>body{}</style></body></html>")
    assert r"1 \< 2" in source
    assert "body{}" not in source


def test_build_pdf_uses_the_given_renderer(tmp_path: Path):
    class Recording:
        name = "recording"

        def render(self, html: str, output: Path, *, base_url: Path | None = None) -> None:
            self.html = html
            self.base_url = base_url
            output.write_bytes(b"%PDF-recording")

    recorder = Recording()
    output = tmp_path / "out.pdf"
    report = build_pdf(SAMPLE, output, renderer=recorder)
    assert report.ok
    assert output.read_bytes().startswith(b"%PDF-recording")
    assert "Covenant Blessing" in recorder.html
    assert recorder.base_url == SAMPLE.resolve().parent
