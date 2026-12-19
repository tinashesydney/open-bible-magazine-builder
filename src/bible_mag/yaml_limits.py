"""Size and alias caps for book.yaml and chapter frontmatter.

PyYAML resolves aliases even under ``safe_load``. The byte cap and the alias
cap both run before any node is constructed, so a small document cannot expand
into a large one.
"""

from __future__ import annotations

from pathlib import Path

import yaml

MAX_YAML_BYTES = 64 * 1024
MAX_YAML_ALIASES = 64


class YamlLimitError(yaml.YAMLError):
    """A YAML document exceeded the publication cap."""


class _GuardedLoader(yaml.SafeLoader):
    def __init__(self, stream: str) -> None:
        super().__init__(stream)
        self.alias_count = 0

    def compose_node(self, parent, index):  # type: ignore[override]
        if self.check_event(yaml.events.AliasEvent):
            self.alias_count += 1
            if self.alias_count > MAX_YAML_ALIASES:
                raise YamlLimitError(
                    f"YAML alias count exceeds {MAX_YAML_ALIASES}. "
                    "Aliases are rejected before they are expanded."
                )
        return super().compose_node(parent, index)


def format_yaml_error(path: Path, exc: yaml.YAMLError, *, line_offset: int = 0) -> str:
    """`file:line:col` diagnostic for a YAML failure, with a quoting suggestion.

    `line_offset` is added to the 1-based line inside `exc`. Chapter
    frontmatter starts after the opening `---` line, so that call passes 1.
    """

    mark = getattr(exc, "problem_mark", None)
    if mark is not None:
        line = int(mark.line) + 1 + line_offset
        column = int(mark.column) + 1
    else:
        line = 1 + line_offset
        column = 1
    problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
    return (
        f"{Path(path).as_posix()}:{line}:{column}: {problem}. "
        "Suggestion: quote values such as On, No, Yes, 2026, and dates, "
        "and do not leave an unquoted ':' in a plain scalar."
    )


def load_capped_yaml(text: str, *, label: str):
    """Parse `text` as a safe YAML document within the publication caps.

    Returns the loaded object (often a mapping, or ``None`` for an empty
    document). Raises :class:`yaml.YAMLError` when the document is too large,
    has too many aliases, or is not valid YAML.
    """

    encoded = text.encode("utf-8")
    if len(encoded) > MAX_YAML_BYTES:
        raise YamlLimitError(
            f"{label} is {len(encoded)} bytes; the limit is {MAX_YAML_BYTES} bytes."
        )
    loader = _GuardedLoader(text)
    try:
        return loader.get_single_data()
    finally:
        loader.dispose()
