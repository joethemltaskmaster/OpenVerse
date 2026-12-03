"""Deterministic text-structure detection for imported content.

Preserves blank-line boundaries and explicit line breaks. Markdown headings
are identified as headings; ordinary prose stays paragraph content; line-based
verse/poetry is classified as a stanza.
"""
from __future__ import annotations

import re
from .models import SourceBlock

_HEADING_RE = re.compile(r"^#{1,6}\s+\S")
_SENTENCE_END_RE = re.compile(r"[.!?][\"'\u201d\u2019)]*$")


def _classify_chunk(chunk: str) -> str:
    lines = [line.strip() for line in chunk.splitlines() if line.strip()]
    if not lines:
        return "paragraph"
    if _HEADING_RE.match(lines[0]):
        return "heading"
    if len(lines) == 1:
        return "paragraph"

    # Multi-line text is treated as poetry/stanza only when most lines look
    # like verse lines rather than complete prose sentences.
    non_sentence_lines = sum(not _SENTENCE_END_RE.search(line) for line in lines)
    return "stanza" if non_sentence_lines >= max(2, (len(lines) + 1) // 2) else "paragraph"


def split_preserving_stanzas(text: str) -> list[SourceBlock]:
    """Split on blank lines while preserving each chunk's internal newlines."""
    normalised = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalised:
        return []

    chunks = [
        part.strip("\n")
        for part in re.split(r"\n[ \t]*\n+", normalised)
        if part.strip()
    ]
    blocks: list[SourceBlock] = []
    for index, chunk in enumerate(chunks):
        lines = [line for line in chunk.splitlines() if line.strip()]
        kind = _classify_chunk(chunk)
        level = 0
        if kind == "heading":
            match = re.match(r"^(#{1,6})\s+", lines[0].strip())
            level = len(match.group(1)) if match else 1
        blocks.append(SourceBlock(
            kind=kind,
            text=chunk.strip(),
            level=level,
            line_count=max(1, len(lines)),
            source_index=index,
        ))
    return blocks


def detect_dominant_structure(blocks) -> str:
    """Return the high-level content category used for profile selection."""
    if not blocks:
        return "paragraph"
    kinds = [getattr(block, "kind", "paragraph") for block in blocks]
    if any(kind in {"image", "pdf_page"} for kind in kinds):
        return "image"
    if any(kind == "heading" for kind in kinds):
        return "document"
    if any(kind in {"stanza", "line_group"} for kind in kinds):
        return "poetry"
    return "paragraph"
