"""Build manual presentation slides.

Two entry points:

- ``build_presentation(item)`` — legacy character/line-based splitting.
  Preserved verbatim for existing callers and the pre-approval test suite.
  Does not require ``item.blocks`` to be populated.

- ``build_draft(item)`` — structure-aware draft generation for the new
  review workflow. Falls back to ``split_preserving_stanzas(item.text)``
  when ``item.blocks`` is empty so legacy items still work.
"""
from __future__ import annotations

from typing import Callable, Optional

try:
    from PySide6.QtGui import QFont, QFontMetrics
except ImportError:      # headless tests
    QFont = None
    QFontMetrics = None

from .analysis import detect_dominant_structure, split_preserving_stanzas
from .models import (
    ContentItem, DraftPresentation, ManualPresentation, ManualSlide,
    SlideContent, SourceBlock,
)
from .profiles import builtin_profiles, suggest_profile

FONT_FAMILY = "Georgia"
MIN_FONT_POINT = 16
DEFAULT_SAFE_WIDTH = 1200
DEFAULT_SAFE_HEIGHT = 600

Measure = Callable[[str, str], int]
DEFAULT_MAX_LINES = 12


# ---------------------------------------------------------------------------
# Legacy line-count splitting (unchanged behaviour, used by build_presentation)
# ---------------------------------------------------------------------------
def _wrap_to_width(text: str, metrics, width: int) -> list[str]:
    result: list[str] = []
    for paragraph in text.splitlines():
        words = paragraph.split()
        if not words:
            if result and result[-1] != "":
                result.append("")
            continue
        line = ""
        for word in words:
            pieces = [word]
            if metrics.horizontalAdvance(word) > width:
                pieces = []
                piece = ""
                for char in word:
                    if piece and metrics.horizontalAdvance(piece + char) > width:
                        pieces.append(piece)
                        piece = char
                    else:
                        piece += char
                if piece:
                    pieces.append(piece)
            for piece in pieces:
                candidate = f"{line} {piece}".strip()
                if line and metrics.horizontalAdvance(candidate) > width:
                    result.append(line)
                    line = piece
                else:
                    line = candidate
        if line:
            result.append(line)
    return result or [""]


def _build_slide_bodies(
    text: str,
    available_width: int = DEFAULT_SAFE_WIDTH,
    available_height: int = DEFAULT_SAFE_HEIGHT,
    font_point: int = MIN_FONT_POINT,
) -> list[str]:
    width = max(320, int(available_width * 0.90))
    height = max(220, int(available_height * 0.88))
    if QFontMetrics is not None:
        metrics = QFontMetrics(QFont(FONT_FAMILY, font_point))
        line_height = max(metrics.lineSpacing(), 1)
    else:
        class _FallbackMetrics:
            def horizontalAdvance(self, value):
                return len(value) * font_point * 0.62
        metrics = _FallbackMetrics()
        line_height = max(int(font_point * 1.35), 1)
    max_lines = max(4, int(height // line_height) - 2)

    lines = _wrap_to_width(text.strip(), metrics, width)
    slides: list[str] = []
    for start in range(0, len(lines), max_lines):
        body = "\n".join(lines[start:start + max_lines]).strip()
        if body:
            slides.append(body)
    return slides or [text.strip()]


def build_presentation(
    item: ContentItem,
    max_words: int | None = None,
    *,
    available_width: int = DEFAULT_SAFE_WIDTH,
    available_height: int = DEFAULT_SAFE_HEIGHT,
) -> ManualPresentation:
    """Legacy entry point — split by measured rendered line count."""
    if not item.text or not item.text.strip():
        raise ValueError("Presentation content cannot be empty.")
    slide_bodies = _build_slide_bodies(
        item.text,
        available_width=available_width,
        available_height=available_height,
    )
    total = len(slide_bodies)
    slides = tuple(
        ManualSlide(
            slide_id=f"{item.id}-{index}",
            title=item.title,
            body=body,
            slide_number=index,
            total_slides=total,
        )
        for index, body in enumerate(slide_bodies, start=1)
    )
    return ManualPresentation(
        id=item.id,
        title=item.title,
        content_type=item.content_type,
        slides=slides,
    )


# ---------------------------------------------------------------------------
# Structure-aware draft generation (new approval workflow)
# ---------------------------------------------------------------------------
def _default_measure(text: str, _kind: str) -> int:
    return max(1, text.count("\n") + 1 + (len(text) // 60))


def _group_blocks(blocks, measure, max_lines):
    slides: list[SlideContent] = []
    pending: list = []
    pending_lines = 0
    counter = 0

    def flush():
        nonlocal pending, pending_lines, counter
        if not pending:
            return
        body = "\n\n".join(b.text for b in pending if b.text)
        if not body.strip() and not any(
                b.image_path or b.page_number for b in pending
        ):
            pending, pending_lines = [], 0
            return
        kind = "text"
        image_path = None
        page_number = None
        for b in pending:
            if b.kind == "image":
                kind, image_path = "image", b.image_path
                break
            if b.kind == "pdf_page":
                kind, page_number = "pdf_page", b.page_number
                image_path = b.image_path
                break
        slides.append(SlideContent(
            slide_id=f"s{counter}",
            body=body,
            blocks=tuple(pending),
            kind=kind,
            image_path=image_path,
            page_number=page_number,
            source_block_indices=tuple(b.source_index for b in pending),
        ))
        counter += 1
        pending, pending_lines = [], 0

    for block in blocks:
        if block.kind in ("image", "pdf_page"):
            flush()
            pending.append(block)
            flush()
            continue

        if block.kind == "heading":
            flush()
            pending.append(block)
            pending_lines = 1
            continue

        # NEW: Force a new slide for every stanza (poetry/hymn blocks)
        if block.kind == "stanza":
            flush()
            pending.append(block)
            pending_lines = measure(block.text, block.kind)
            continue

        # For general paragraphs, group them until they hit the line limit
        block_lines = measure(block.text, block.kind)
        if pending and pending_lines + block_lines > max_lines:
            flush()
        pending.append(block)
        pending_lines += block_lines

    flush()
    return slides


def build_draft(
    item: ContentItem,
    *,
    profile_name: Optional[str] = None,
    measure: Optional[Measure] = None,
    max_lines: int = DEFAULT_MAX_LINES,
) -> DraftPresentation:
    """Structure-aware draft. Falls back to text re-parsing when
    ``item.blocks`` is empty so legacy ContentItems still work."""
    blocks: list[SourceBlock] = list(item.blocks)
    if not blocks:
        text = (item.text or "").strip()
        if not text:
            raise ValueError("Content has no source blocks or text.")
        blocks = list(split_preserving_stanzas(text))
    if not blocks:
        raise ValueError("Content has no source blocks.")

    profiles = builtin_profiles()
    if profile_name and profile_name in profiles:
        profile = profiles[profile_name]
    else:
        hint = detect_dominant_structure(blocks)
        profile = (profiles["Image"] if item.kind == "image"
                   else suggest_profile(hint))

    measure_fn = measure or _default_measure
    slides = _group_blocks(blocks, measure_fn, max_lines)
    if not slides:
        raise ValueError("Slide generation produced no slides.")

    return DraftPresentation(
        id=f"draft-{item.id}",
        content_id=item.id,
        title=item.title,
        slides=slides,
        profile=profile,
        source_blocks=tuple(blocks),
        approved=False,
        extraction_mode=item.extraction_mode,
    )


def build_presentation_from_draft(draft: DraftPresentation) -> ManualPresentation:
    if not draft.approved:
        raise ValueError(
            "Presentation must be approved at the current revision before display."
        )
    total = len(draft.slides)
    slides = tuple(
        ManualSlide(
            slide_id=s.slide_id,
            title=draft.title,
            body=s.body,
            slide_number=i + 1,
            total_slides=total,
            kind=s.kind,
            image_path=s.image_path,
            page_number=s.page_number,
            source_block_indices=s.source_block_indices,
            blocks=s.blocks,   # <-- preserved so renderer can distinguish stanza/paragraph
        )
        for i, s in enumerate(draft.slides)
    )
    return ManualPresentation(
        id=draft.id,
        title=draft.title,
        content_type="presentation",
        slides=slides,
    )