"""Structure recovery from raw text: paragraphs, stanzas, headings."""
from __future__ import annotations

import re
from .models import SourceBlock

_HEADING_PATTERN = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*$")
_VERSE_NUMBER = re.compile(r"^\s*\d+[\.\)]?\s+")


def split_preserving_stanzas(text: str) -> list[SourceBlock]:
    """Turn raw text into blocks, preserving blank-line stanza boundaries.

    A blank line separates blocks. Consecutive non-blank lines inside one
    block become a ``stanza`` if the block has ≥2 lines and the lines are
    short (indicative of verse/poetry), otherwise a ``paragraph``.
    """
    blocks: list[SourceBlock] = []
    index = 0
    paragraphs: list[list[str]] = []
    current: list[str] = []

    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw_line.rstrip()
        if not line.strip():
            if current:
                paragraphs.append(current)
                current = []
        else:
            current.append(line)
    if current:
        paragraphs.append(current)

    for para in paragraphs:
        joined = "\n".join(para).strip()
        if not joined:
            continue

        # Headings
        heading_match = _HEADING_PATTERN.match(joined)
        if heading_match and len(para) == 1:
            level = len(heading_match.group(1))
            blocks.append(SourceBlock(
                kind="heading", text=heading_match.group(2).strip(),
                level=level, line_count=1, source_index=index,
            ))
            index += 1
            continue

        # Detect poetry/stanza: many short lines
        line_lengths = [len(line) for line in para]
        avg = sum(line_lengths) / max(len(line_lengths), 1)
        is_stanza = len(para) >= 2 and avg < 55 and any(
            not line.endswith(".") for line in para
        )

        # Strip verse numbers at line starts (hymn convention)
        cleaned = [_VERSE_NUMBER.sub("", line) for line in para]
        joined_clean = "\n".join(cleaned).strip()

        kind = "stanza" if is_stanza else "paragraph"
        blocks.append(SourceBlock(
            kind=kind, text=joined_clean,
            line_count=len(para), source_index=index,
        ))
        index += 1
    return blocks


def detect_dominant_structure(blocks: list[SourceBlock]) -> str:
    """Return a coarse structure hint used for profile suggestion."""
    stanzas = sum(1 for b in blocks if b.kind == "stanza")
    headings = sum(1 for b in blocks if b.kind == "heading")
    paragraphs = sum(1 for b in blocks if b.kind == "paragraph")
    if stanzas >= 2 and stanzas >= paragraphs:
        return "poetry"
    if headings >= 2 and headings >= paragraphs:
        return "announcement"
    if paragraphs >= 3:
        return "reading"
    return "reading"