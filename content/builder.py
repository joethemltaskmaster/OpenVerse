"""Build presentation slides from source structure, not guessed pixel widths.

Pagination preserves explicit stanza boundaries. The layout engine—not this
module—decides whether the resulting slide fits the current output rectangle.
"""
from __future__ import annotations

from typing import Optional
from .analysis import detect_dominant_structure, split_preserving_stanzas
from .models import (ContentItem, DraftPresentation, ManualPresentation,
                     ManualSlide, SlideContent, SourceBlock)
from .profiles import builtin_profiles, suggest_profile


def _logical_line_count(block: SourceBlock) -> int:
    return max(1, block.line_count or (block.text.count("\n") + 1))


def _group_source_blocks(blocks: list[SourceBlock], max_source_lines: int = 8) -> list[SlideContent]:
    """Group document paragraphs using source line counts; stanzas stay intact.

    This is a semantic pagination policy. It deliberately does not estimate
    rendered character width or calculate font sizes.
    """
    if max_source_lines < 1:
        raise ValueError("max_source_lines must be at least 1")

    result: list[SlideContent] = []
    pending: list[SourceBlock] = []
    pending_lines = 0
    serial = 1

    def flush() -> None:
        nonlocal pending, pending_lines, serial
        if not pending:
            return
        media = next((b for b in pending if b.kind in {"image", "pdf_page"}), None)
        kind = "image" if media and media.kind == "image" else ("pdf_page" if media else "text")
        body = "\n\n".join(b.text for b in pending if b.text.strip())
        result.append(SlideContent(
            slide_id=f"s{serial}", body=body, blocks=tuple(pending), kind=kind,
            image_path=media.image_path if media else None,
            page_number=media.page_number if media else None,
            source_block_indices=tuple(b.source_index for b in pending),
        ))
        serial += 1
        pending, pending_lines = [], 0

    for block in blocks:
        if block.kind in {"image", "pdf_page"}:
            flush()
            pending.append(block)
            flush()
            continue

        if block.kind == "stanza":
            flush()
            pending.append(block)
            flush()
            continue

        # Keep headings with the next paragraph where possible.
        if block.kind == "heading":
            if pending:
                flush()
            pending.append(block)
            pending_lines = _logical_line_count(block)
            continue

        lines = _logical_line_count(block)
        if pending and pending_lines + lines > max_source_lines:
            flush()
        pending.append(block)
        pending_lines += lines

    flush()
    return result


def build_draft(item: ContentItem, *, profile_name: Optional[str] = None,
                max_source_lines: int = 8) -> DraftPresentation:
    blocks = list(item.blocks)
    if not blocks:
        blocks = split_preserving_stanzas(item.text or "")
    if not blocks and item.kind not in {"image"}:
        raise ValueError("Content has no source blocks or displayable text.")

    profiles = builtin_profiles()
    if profile_name and profile_name in profiles:
        profile = profiles[profile_name]
    else:
        profile = (profiles["Image"] if item.kind == "image"
                   else suggest_profile(detect_dominant_structure(blocks)))

    slides = _group_source_blocks(blocks, max_source_lines=max_source_lines)
    if not slides:
        if item.kind == "image" and item.media_path:
            slides = [SlideContent(slide_id="s1", body="", kind="image",
                                   image_path=item.media_path)]
        else:
            raise ValueError("Slide generation produced no slides.")

    return DraftPresentation(
        id=f"draft-{item.id}", content_id=item.id, title=item.title,
        slides=slides, profile=profile, source_blocks=tuple(blocks),
        revision=0, approved_revision=None, extraction_mode=item.extraction_mode,
    )


def build_presentation_from_draft(draft: DraftPresentation) -> ManualPresentation:
    if not draft.approved:
        raise ValueError("Presentation must be approved at the current revision before display.")
    if not draft.slides:
        raise ValueError("Cannot present an empty draft.")
    total = len(draft.slides)
    slides = tuple(ManualSlide(
        slide_id=s.slide_id, title=draft.title, body=s.body,
        slide_number=index + 1, total_slides=total, kind=s.kind,
        image_path=s.image_path, page_number=s.page_number,
        source_block_indices=s.source_block_indices, blocks=s.blocks,
    ) for index, s in enumerate(draft.slides))
    return ManualPresentation(
        id=draft.id, title=draft.title, content_type="presentation",
        slides=slides, profile=draft.profile,
    )


def build_presentation(item: ContentItem, max_words: int | None = None, **_kwargs) -> ManualPresentation:
    """Backward-compatible helper. A draft is built and explicitly approved."""
    draft = build_draft(item)
    draft.approved_revision = draft.revision
    return build_presentation_from_draft(draft)
