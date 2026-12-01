"""Runtime session + draft editor with revision-tracked approval."""
from __future__ import annotations

from datetime import datetime, timezone

from .models import DraftPresentation, ManualPresentation, SlideContent


class ManualPresentationSession:
    """Runtime navigation over an approved ``ManualPresentation``."""

    def __init__(self, presentation: ManualPresentation):
        self.presentation = presentation
        self._index = 0
        self._ended = False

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

    def end(self) -> None:
        self._ended = True

    def countdown_label(self) -> str:
        return "Manual advance"

    def progress_label(self) -> str:
        if self._ended:
            return "Presentation ended"
        return f"Slide {self._index + 1} of {len(self.presentation.slides)}"


class DraftEditor:
    """Mutating operations on a ``DraftPresentation``.

    Every content-affecting change bumps ``draft.revision`` and clears
    approval (``approved_revision`` stays behind ``revision``).
    """

    def __init__(self, draft: DraftPresentation):
        self.draft = draft
        self._touch()

    def _touch(self) -> None:
        self.draft.modified_at = datetime.now(timezone.utc).isoformat()
        self.draft.revision += 1

    def _reindex(self) -> None:
        self.draft.slides = [
            SlideContent(
                slide_id=f"s{i}", body=s.body, blocks=s.blocks,
                kind=s.kind, image_path=s.image_path,
                page_number=s.page_number,
                source_block_indices=s.source_block_indices,
            )
            for i, s in enumerate(self.draft.slides)
        ]
        self._touch()

    def split(self, index: int) -> bool:
        if index < 0 or index >= len(self.draft.slides):
            return False
        s = self.draft.slides[index]
        if s.kind != "text":
            return False
        blocks = s.body.split("\n\n")
        if len(blocks) > 1:
            half = len(blocks) // 2
            a, b = "\n\n".join(blocks[:half]), "\n\n".join(blocks[half:])
        else:
            words = s.body.split()
            if len(words) < 2:
                return False
            mid = len(words) // 2
            a, b = " ".join(words[:mid]), " ".join(words[mid:])
        self.draft.slides[index] = SlideContent(
            slide_id=s.slide_id, body=a, blocks=s.blocks,
            kind=s.kind, image_path=s.image_path, page_number=s.page_number,
            source_block_indices=s.source_block_indices,
        )
        self.draft.slides.insert(index + 1, SlideContent(
            slide_id=f"s{index+1}", body=b, blocks=s.blocks,
            kind=s.kind, image_path=s.image_path, page_number=s.page_number,
            source_block_indices=s.source_block_indices,
        ))
        self._reindex()
        return True

    def merge(self, index: int) -> bool:
        if index < 0 or index + 1 >= len(self.draft.slides):
            return False
        a, b = self.draft.slides[index], self.draft.slides[index + 1]
        if a.kind != "text" or b.kind != "text":
            return False
        self.draft.slides[index] = SlideContent(
            slide_id=a.slide_id, body=f"{a.body}\n\n{b.body}".strip(),
            blocks=a.blocks + b.blocks, kind="text",
            source_block_indices=a.source_block_indices + b.source_block_indices,
        )
        del self.draft.slides[index + 1]
        self._reindex()
        return True

    def move(self, index: int, delta: int) -> bool:
        new_index = index + delta
        if not (0 <= index < len(self.draft.slides)):
            return False
        if not (0 <= new_index < len(self.draft.slides)):
            return False
        slides = self.draft.slides
        slides[index], slides[new_index] = slides[new_index], slides[index]
        self._reindex()
        return True

    def edit_body(self, index: int, body: str) -> bool:
        if index < 0 or index >= len(self.draft.slides):
            return False
        s = self.draft.slides[index]
        self.draft.slides[index] = SlideContent(
            slide_id=s.slide_id, body=body, blocks=s.blocks,
            kind=s.kind, image_path=s.image_path, page_number=s.page_number,
            source_block_indices=s.source_block_indices,
        )
        self._reindex()
        return True

    def remove(self, index: int) -> bool:
        if index < 0 or index >= len(self.draft.slides):
            return False
        if len(self.draft.slides) <= 1:
            return False
        del self.draft.slides[index]
        self._reindex()
        return True

    def set_profile(self, profile) -> None:
        self.draft.profile = profile
        self._touch()

    def approve(self) -> None:
        self.draft.approved_revision = self.draft.revision
        self.draft.approved_at = datetime.now(timezone.utc).isoformat()

    def to_runtime(self) -> ManualPresentation:
        from .builder import build_presentation_from_draft
        return build_presentation_from_draft(self.draft)