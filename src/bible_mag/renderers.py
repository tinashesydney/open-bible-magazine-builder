"""Print backends for a magazine HTML document.

`WeasyPrintRenderer` is the default. `TypstRenderer` is an optional hook:
importing this module does not import Typst, and a default install keeps
working when the Typst CLI and the ``typst`` package are both absent.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import tempfile
from html import unescape
from pathlib import Path
from typing import Protocol, runtime_checkable

TYPST_INSTALL_MESSAGE = (
    "Typst is not installed, so the optional Typst renderer cannot run. "
    "The default renderer is WeasyPrint and does not need Typst. "
    "To enable this backend, install the Typst CLI from https://github.com/typst/typst "
    "or install the Python package with: pip install typst"
)

_SKIPPED_BLOCKS = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAGS = re.compile(r"</?[A-Za-z][^>]*>")


class RendererUnavailable(RuntimeError):
    """A print backend was requested but cannot run in this environment."""


@runtime_checkable
class Renderer(Protocol):
    """Render a complete magazine HTML document to a print file."""

    name: str

    def render(self, html: str, output: Path, *, base_url: Path | None = None) -> None:
        """Write `output` from a complete HTML document."""


class WeasyPrintRenderer:
    """Default PDF backend. WeasyPrint is a required dependency of this package."""

    name = "weasyprint"

    def render(
        self,
        html: str,
        output: Path,
        *,
        base_url: Path | None = None,
        pdf_variant: str | None = None,
    ) -> None:
        try:
            from weasyprint import HTML
        except ImportError as exc:
            raise RendererUnavailable(
                "WeasyPrint is required for the default renderer. "
                "Install it with: pip install weasyprint"
            ) from exc
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        options: dict = {}
        if pdf_variant:
            supported = supported_pdf_variants()
            if pdf_variant not in supported:
                known = ", ".join(sorted(supported)) or "none"
                raise RendererUnavailable(
                    f"PDF variant {pdf_variant!r} is not supported by this WeasyPrint build. "
                    f"Supported variants: {known}."
                )
            options["pdf_variant"] = pdf_variant
        HTML(string=html, base_url=None if base_url is None else str(base_url)).write_pdf(
            str(output),
            **options,
        )


class TypstRenderer:
    """Optional Typst backend.

    `available` is true when a ``typst`` executable is on ``PATH`` or the
    ``typst`` Python package can be found. `render` raises
    :class:`RendererUnavailable` with install instructions when neither is present.
    """

    name = "typst"

    def available(self) -> bool:
        return typst_backend() is not None

    def render(
        self,
        html: str,
        output: Path,
        *,
        base_url: Path | None = None,
        pdf_variant: str | None = None,
    ) -> None:
        del base_url
        if pdf_variant:
            raise RendererUnavailable(
                "PDF variants such as pdf/x-1a are a WeasyPrint option. "
                "The Typst renderer does not emit PDF/X."
            )
        backend = typst_backend()
        if backend is None:
            raise RendererUnavailable(TYPST_INSTALL_MESSAGE)
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        source = html_to_typst(html)
        if backend == "cli":
            _compile_typst_cli(source, output)
            return
        output.write_bytes(_compile_typst_package(source))


def supported_pdf_variants() -> frozenset[str]:
    """PDF variants the installed WeasyPrint can write.

    Detection reads WeasyPrint's variant table, which is how ``pdf/x-1a``,
    ``pdf/x-3``, and ``pdf/x-4`` are recognised on builds that include them.
    """

    try:
        from weasyprint.pdf import VARIANTS
    except Exception:
        return frozenset()
    return frozenset(str(name) for name in VARIANTS)


def get_renderer(name: str | None = None) -> Renderer:
    """Return the named backend. The default is :class:`WeasyPrintRenderer`."""

    key = (name or "weasyprint").strip().lower()
    if key in {"weasyprint", "default"}:
        return WeasyPrintRenderer()
    if key == "typst":
        return TypstRenderer()
    raise RendererUnavailable(
        f"Unknown renderer {name!r}. Choose 'weasyprint' (default) or 'typst'."
    )


def typst_backend() -> str | None:
    """Return ``cli``, ``package``, or ``None``.

    The ``typst`` package is only located, not imported, so a missing install
    stays quiet.
    """

    if shutil.which("typst"):
        return "cli"
    try:
        spec = importlib.util.find_spec("typst")
    except (ImportError, ValueError):
        return None
    if spec is None:
        return None
    return "package"


def html_to_typst(document: str) -> str:
    """Flatten magazine HTML into a small Typst document.

    This is the optional hook's reading path. Markup characters in the text
    are escaped so chapter prose cannot be read as Typst code.
    """

    stripped = _SKIPPED_BLOCKS.sub(" ", document or "")
    text = unescape(_TAGS.sub("\n", stripped))
    paragraphs = [_typst_escape(line.strip()) for line in text.splitlines() if line.strip()]
    body = "\n\n".join(paragraphs) if paragraphs else ""
    return '#set page(paper: "a4", margin: 18mm)\n#set text(size: 11pt)\n\n' + body + ("\n" if body else "")


def _typst_escape(text: str) -> str:
    replacements = {
        "\\": "\\\\",
        "#": "\\#",
        "*": "\\*",
        "_": "\\_",
        "`": "\\`",
        "$": "\\$",
        "<": "\\<",
        ">": "\\>",
        "@": "\\@",
        "[": "\\[",
        "]": "\\]",
    }
    return "".join(replacements.get(char, char) for char in text)


def _compile_typst_cli(source: str, output: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="bible-mag-typst-") as tmp:
        src = Path(tmp) / "book.typ"
        src.write_text(source, encoding="utf-8")
        command = ["typst", "compile", str(src), str(output)]
        try:
            subprocess.run(command, check=True, capture_output=True, text=True)
        except FileNotFoundError as exc:
            raise RendererUnavailable(TYPST_INSTALL_MESSAGE) from exc
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or exc.stdout or "").strip().splitlines()
            tail = detail[-1] if detail else "typst compile failed"
            raise RendererUnavailable(f"Typst could not compile this book: {tail}") from exc


def _compile_typst_package(source: str) -> bytes:
    try:
        import typst
    except ImportError as exc:
        raise RendererUnavailable(TYPST_INSTALL_MESSAGE) from exc
    try:
        compiled = typst.compile(source.encode("utf-8"))
    except Exception as exc:
        raise RendererUnavailable(f"Typst could not compile this book: {exc}") from exc
    if isinstance(compiled, (bytes, bytearray)):
        return bytes(compiled)
    raise RendererUnavailable("The installed typst package did not return PDF bytes.")
