"""Immutable snapshot of the operator draft workspace."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .models import DraftPresentation, PresentationProfile


@dataclass(frozen=True)
class SelectionTarget:
    """Typed selection: what the operator has chosen in the Draft tree.

    A caller building a ``SelectionTarget`` inspects the tree items and fills
    the appropriate fields. The controller uses the fields, not the tree.
    """
    slide_indices: tuple[int, ...] = ()
    song_ids: tuple[str, ...] = ()
    section_ids: tuple[tuple[str, str], ...] = ()   # (song_id, section_id)
    songbook_id: Optional[str] = None

    def is_empty(self) -> bool:
        return not (
            self.slide_indices
            or self.song_ids
            or self.section_ids
            or self.songbook_id
        )


@dataclass(frozen=True)
class DraftState:
    """Authoritative snapshot published to all panels."""

    draft: Optional[DraftPresentation] = None
    profile: Optional[PresentationProfile] = None
    selection: SelectionTarget = field(default_factory=SelectionTarget)
    can_undo: bool = False
    can_redo: bool = False

    @property
    def has_draft(self) -> bool:
        return self.draft is not None

    @property
    def has_slides(self) -> bool:
        return self.draft is not None and bool(self.draft.slides)

    @property
    def is_approved(self) -> bool:
        return self.draft is not None and self.draft.approved