"""Manual presentation navigation and revision-safe draft editing."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

from .models import DraftPresentation, ManualPresentation, SlideContent, SourceBlock
from .analysis import split_preserving_stanzas


def _edited_blocks_with_source_provenance(text: str, original_blocks) -> tuple[SourceBlock, ...]:
    """Re-segment edited slide text without discarding song/section provenance."""
    parsed = split_preserving_stanzas(text)
    original_blocks = tuple(original_blocks or ())
    if not original_blocks:
        return tuple(parsed)

    references = [dict(block.source_meta or {}) for block in original_blocks]
    primary = dict(references[0]) if references else {}
    primary["edited_from_source"] = True
    if len(references) > 1:
        primary["source_references"] = references

    result = []
    for index, block in enumerate(parsed):
        result.append(SourceBlock(
            kind=block.kind,
            text=block.text,
            level=block.level,
            line_count=block.line_count,
            source_index=(original_blocks[0].source_index + index),
            page_number=block.page_number,
            image_path=block.image_path,
            source_meta=dict(primary),
        ))
    return tuple(result)


class ManualPresentationSession:
    def __init__(self, presentation: ManualPresentation, start_index: int = 0):
        if not presentation.slides:
            raise ValueError("A manual presentation must contain at least one slide.")
        if not 0 <= start_index < len(presentation.slides):
            raise IndexError("start_index is outside the presentation.")
        self.presentation = presentation
        self._index = start_index
        self._ended = False

    @property
    def profile(self):
        return self.presentation.profile

    @property
    def index(self) -> int:
        return self._index

    def current(self):
        if self._ended or not self.presentation.slides:
            return None
        return self.presentation.slides[self._index]

    def next(self) -> bool:
        if self._ended or self._index >= len(self.presentation.slides) - 1:
            return False
        self._index += 1
        return True

    def previous(self) -> bool:
        if self._ended or self._index <= 0:
            return False
        self._index -= 1
        return True

    def replace_current(self, slide, profile=None) -> bool:
        if self._ended or self.current() is None or slide.slide_id != self.current().slide_id:
            return False
        slides = list(self.presentation.slides)
        slides[self._index] = slide
        self.presentation = replace(
            self.presentation,
            slides=tuple(slides),
            profile=profile if profile is not None else self.presentation.profile,
        )
        return True

    def end(self) -> None:
        self._ended = True

    def countdown_label(self) -> str:
        return "Manual advance"

    def progress_label(self) -> str:
        if self._ended:
            return "Presentation ended"
        return f"Slide {self._index + 1} of {len(self.presentation.slides)}"


class DraftEditor:
    """Mutates a draft only through explicit methods; construction is inert.

    Every content/profile mutation increments revision and invalidates approval.
    Calling approve() records approval for the current revision without changing it.
    """
    def __init__(self, draft: DraftPresentation):
        self.draft = draft

    def _touch(self) -> None:
        self.draft.revision += 1
        self.draft.approved_revision = None
        self.draft.approved_at = None
        self.draft.modified_at = datetime.now(timezone.utc).isoformat()

    def split(self, index: int) -> bool:
        if not 0 <= index < len(self.draft.slides):
            return False
        slide = self.draft.slides[index]
        lines = slide.body.splitlines()
        if len(lines) < 2:
            return False
        blank = [i for i, line in enumerate(lines) if not line.strip()]
        midpoint = len(lines) // 2
        boundary = min(blank, key=lambda i: abs(i - midpoint)) if blank else midpoint
        if boundary <= 0 or boundary >= len(lines):
            boundary = midpoint
        left, right = "\n".join(lines[:boundary]).strip(), "\n".join(lines[boundary:]).strip()
        if not left or not right:
            return False
        first = replace(
            slide, slide_id=f"{slide.slide_id}-a", body=left,
            blocks=_edited_blocks_with_source_provenance(left, slide.blocks),
        )
        second = replace(
            slide, slide_id=f"{slide.slide_id}-b", body=right,
            blocks=_edited_blocks_with_source_provenance(right, slide.blocks),
        )
        self.draft.slides[index:index + 1] = [first, second]
        self._touch()
        return True

    def merge(self, index: int) -> bool:
        if not 0 <= index < len(self.draft.slides) - 1:
            return False
        first, second = self.draft.slides[index:index + 2]
        if first.kind != second.kind or first.kind != "text":
            return False
        merged = replace(
            first, slide_id=f"{first.slide_id}+{second.slide_id}",
            body="\n\n".join(part for part in (first.body, second.body) if part),
            blocks=tuple(first.blocks) + tuple(second.blocks),
            source_block_indices=tuple(first.source_block_indices) + tuple(second.source_block_indices),
        )
        self.draft.slides[index:index + 2] = [merged]
        self._touch()
        return True

    def move(self, index: int, offset: int) -> bool:
        target = index + offset
        if not 0 <= index < len(self.draft.slides) or not 0 <= target < len(self.draft.slides):
            return False
        self.draft.slides[index], self.draft.slides[target] = self.draft.slides[target], self.draft.slides[index]
        self._touch()
        return True

    def edit_body(self, index: int, body: str) -> bool:
        if not 0 <= index < len(self.draft.slides) or not body.strip():
            return False
        self.draft.slides[index] = replace(
            self.draft.slides[index], body=body,
            blocks=_edited_blocks_with_source_provenance(body, self.draft.slides[index].blocks),
        )
        self._touch()
        return True

    def remove(self, index: int) -> bool:
        if not 0 <= index < len(self.draft.slides):
            return False
        del self.draft.slides[index]
        self._touch()
        return True

    def set_profile(self, profile) -> None:
        self.draft.profile = profile
        self._touch()

    def approve(self) -> None:
        self.draft.approved_revision = self.draft.revision
        self.draft.approved_at = datetime.now(timezone.utc).isoformat()

    # ------------------------------------------------------------------
    # Bulk / provenance-aware removals (D3/D4 support)
    # ------------------------------------------------------------------
    def clear(self) -> bool:
        """Empty the draft. Returns False (no-op) when already empty."""
        if not self.draft.slides and not self.draft.source_blocks:
            return False
        self.draft.slides = []
        self.draft.source_blocks = ()
        self._touch()
        return True

    def remove_song(self, song_id: str) -> int:
        """Remove every block belonging to ``song_id`` across the whole draft.

        Returns the number of slides that were affected. Slides without any
        matching song_id block are untouched. Slides that become empty are
        removed entirely. Mixed slides keep their other content and are
        recomputed.
        """
        changed = 0
        new_slides: list[SlideContent] = []
        for slide in self.draft.slides:
            kept = tuple(
                b for b in slide.blocks
                if (b.source_meta or {}).get("song_id") != song_id
            )
            if len(kept) == len(slide.blocks):
                new_slides.append(slide)
                continue
            changed += 1
            if not kept:
                continue
            body = "\n\n".join(b.text for b in kept if b.text.strip())
            new_slides.append(replace(
                slide, body=body, blocks=kept,
                source_block_indices=tuple(b.source_index for b in kept),
            ))

        if changed == 0:
            return 0

        self.draft.slides = new_slides
        self.draft.source_blocks = tuple(
            b for b in self.draft.source_blocks
            if (b.source_meta or {}).get("song_id") != song_id
        )
        self._touch()
        return changed

    def remove_section(self, song_id: str, section_id: str) -> int:
        """Remove every block matching the ``(song_id, section_id)`` pair.

        Returns the number of slides affected (modified or removed). This is
        the precise operation corresponding to selecting one section row in
        the Draft tree and clicking Remove.
        """
        changed = 0
        new_slides: list[SlideContent] = []
        for slide in self.draft.slides:
            kept = tuple(
                b for b in slide.blocks
                if not (
                    (b.source_meta or {}).get("song_id") == song_id
                    and (b.source_meta or {}).get("section_id") == section_id
                )
            )
            if len(kept) == len(slide.blocks):
                new_slides.append(slide)
                continue
            changed += 1
            if not kept:
                continue
            body = "\n\n".join(b.text for b in kept if b.text.strip())
            new_slides.append(replace(
                slide, body=body, blocks=kept,
                source_block_indices=tuple(b.source_index for b in kept),
            ))

        if changed == 0:
            return 0

        self.draft.slides = new_slides
        self.draft.source_blocks = tuple(
            b for b in self.draft.source_blocks
            if not (
                (b.source_meta or {}).get("song_id") == song_id
                and (b.source_meta or {}).get("section_id") == section_id
            )
        )
        self._touch()
        return changed