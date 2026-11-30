"""Text layout: wraps slide body into blocks separated by profile spacing.

Kept deliberately separate from ``slide_renderer`` (which paints) and from
``builder`` (which decides what text is on a slide). This module does not
decide what a slide contains — only how it would occupy pixels.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PySide6.QtGui import QFontMetrics
from PySide6.QtCore import Qt

from content.models import PresentationProfile
from .typography import TypographyContext


@dataclass
class LaidLine:
    text: str
    is_last_of_block: bool
    is_blank_separator: bool = False


@dataclass
class LaidBlock:
    lines: list[LaidLine]
    block_kind: str


class LayoutEngine:
    def __init__(self, typography: TypographyContext):
        self.t = typography

    def _split_body_into_blocks(self, body: str) -> list[tuple[str, list[str]]]:
        """A slide body is one or more paragraphs separated by ``\\n\\n``.
        A paragraph containing single newlines is treated as a stanza
        (poetry) if any inner line looks verse-like."""
        body = body.replace("\r\n", "\n").replace("\r", "\n")
        raw_blocks = [b for b in body.split("\n\n") if b.strip()]
        result = []
        for block in raw_blocks:
            lines = block.split("\n")
            block_kind = ("stanza" if len(lines) > 1 and any(
                not l.endswith((".", "!", "?")) for l in lines if l.strip()
            ) else "paragraph")
            result.append((block_kind, lines))
        return result or [("paragraph", [body])]

    def _wrap(self, text: str, metrics: QFontMetrics, width: int) -> list[str]:
        words = text.split()
        if not words:
            return [""]
        lines, line = [], ""
        for word in words:
            candidate = f"{line} {word}".strip()
            if metrics.horizontalAdvance(candidate) <= width or not line:
                line = candidate
            else:
                lines.append(line)
                line = word
        if line:
            lines.append(line)
        return lines

    def layout(self, body: str, width: int, height: int, scale: float = 1.0
               ) -> tuple[list[LaidBlock], bool]:
        """Return laid blocks plus a fit flag. Never truncates."""
        metrics = self.t.metrics(scale)
        profile = self.t.profile

        blocks = self._split_body_into_blocks(body)
        laid: list[LaidBlock] = []
        total = 0
        line_h = metrics.lineSpacing()
        line_step = int(round(line_h * profile.line_leading))

        for block_idx, (kind, source_lines) in enumerate(blocks):
            block_lines: list[LaidLine] = []
            if kind == "stanza":
                # Preserve each stanza line as its own visual line, wrapping
                # only if a single line exceeds width.
                for raw in source_lines:
                    wrapped = self._wrap(raw, metrics, width)
                    for j, w_line in enumerate(wrapped):
                        block_lines.append(LaidLine(
                            text=w_line,
                            is_last_of_block=(j == len(wrapped) - 1),
                        ))
                        total += line_step
            else:
                for raw in source_lines:
                    wrapped = self._wrap(raw, metrics, width)
                    for j, w_line in enumerate(wrapped):
                        block_lines.append(LaidLine(
                            text=w_line,
                            is_last_of_block=(j == len(wrapped) - 1),
                        ))
                        total += line_step
            laid.append(LaidBlock(lines=block_lines, block_kind=kind))

            if block_idx < len(blocks) - 1:
                if kind == "stanza":
                    total += profile.stanza_spacing
                else:
                    total += profile.paragraph_spacing

        return laid, total <= height