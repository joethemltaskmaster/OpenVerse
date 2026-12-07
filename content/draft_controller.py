"""Single authoritative owner of draft state, undo history and profile.

No QWidget, no QMessageBox, no OperatorWindow reference. Emits state_changed
and status signals; the caller (OperatorWindow) decides how to display them.
"""
from __future__ import annotations

import copy
from dataclasses import replace
from typing import Callable, Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QUndoStack

from content.draft_commands import DraftSnapshotCommand
from content.draft_state import DraftState, SelectionTarget
from content.models import DraftPresentation, PresentationProfile
from content.session import DraftEditor


MutatorFn = Callable[[DraftPresentation], tuple[DraftPresentation, bool]]


class DraftController(QObject):
    state_changed = Signal(object)   # DraftState
    status = Signal(str)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._undo_stack = QUndoStack(self)
        self._undo_stack.setUndoLimit(100)
        self._undo_stack.indexChanged.connect(self._on_index_changed)
        self._state = DraftState()

    # ------------------------------------------------------------------
    # Read-only access
    # ------------------------------------------------------------------
    @property
    def state(self) -> DraftState:
        return self._state

    @property
    def undo_stack(self) -> QUndoStack:
        return self._undo_stack

    # ------------------------------------------------------------------
    # State publication
    # ------------------------------------------------------------------
    def _on_index_changed(self, _index: int) -> None:
        self._publish()

    def _publish(self) -> None:
        self._state = replace(
            self._state,
            can_undo=self._undo_stack.canUndo(),
            can_redo=self._undo_stack.canRedo(),
        )
        self.state_changed.emit(self._state)

    def _apply_snapshot(self, draft: Optional[DraftPresentation]) -> None:
        """Called only by ``DraftSnapshotCommand`` (undo/redo and initial push)."""
        profile = draft.profile if draft is not None else self._state.profile
        self._state = replace(self._state, draft=draft, profile=profile)
        self._publish()

    # ------------------------------------------------------------------
    # Draft loading (clears undo history — D6)
    # ------------------------------------------------------------------
    def set_draft(
        self,
        draft: Optional[DraftPresentation],
        *,
        reset_history: bool = False,
    ) -> None:
        if reset_history:
            self._undo_stack.clear()
        profile = draft.profile if draft is not None else self._state.profile
        self._state = replace(self._state, draft=draft, profile=profile)
        self._publish()

    # ------------------------------------------------------------------
    # Undo / redo
    # ------------------------------------------------------------------
    def undo(self) -> None:
        self._undo_stack.undo()

    def redo(self) -> None:
        self._undo_stack.redo()

    # ------------------------------------------------------------------
    # Generic mutation entry point
    # ------------------------------------------------------------------
    def apply_change(self, label: str, mutate_fn: MutatorFn) -> bool:
        """Run ``mutate_fn`` on the current draft, push a snapshot if changed."""
        draft = self._state.draft
        if draft is None:
            return False

        before = copy.deepcopy(draft)
        after_candidate, changed = mutate_fn(draft)
        if not changed:
            return False

        after = copy.deepcopy(after_candidate)
        command = DraftSnapshotCommand(self, label, before, after)
        self._undo_stack.push(command)
        return True

    # ------------------------------------------------------------------
    # Profile updates
    # ------------------------------------------------------------------
    def set_profile(self, profile: PresentationProfile) -> bool:
        draft = self._state.draft
        if draft is None:
            self._state = replace(self._state, profile=profile)
            self._publish()
            return False
        if draft.profile.to_dict() == profile.to_dict():
            return False

        def mutate(d: DraftPresentation) -> tuple[DraftPresentation, bool]:
            from datetime import datetime, timezone
            return (
                replace(
                    d,
                    profile=profile,
                    revision=d.revision + 1,
                    approved_revision=None,
                    approved_at=None,
                    modified_at=datetime.now(timezone.utc).isoformat(),
                ),
                True,
            )

        return self.apply_change("Profile change", mutate)

    # ------------------------------------------------------------------
    # Selection tracking
    # ------------------------------------------------------------------
    def set_selection(self, target: SelectionTarget) -> None:
        self._state = replace(self._state, selection=target)
        self._publish()

    # ------------------------------------------------------------------
    # Typed operations — each routes through DraftEditor
    # ------------------------------------------------------------------
    def remove_song(self, song_id: str) -> bool:
        def mutate(d: DraftPresentation) -> tuple[DraftPresentation, bool]:
            editor = DraftEditor(d)
            count = editor.remove_song(song_id)
            return editor.draft, count > 0
        return self.apply_change(f"Remove song {song_id}", mutate)

    def remove_section(self, song_id: str, section_id: str) -> bool:
        def mutate(d: DraftPresentation) -> tuple[DraftPresentation, bool]:
            editor = DraftEditor(d)
            count = editor.remove_section(song_id, section_id)
            return editor.draft, count > 0
        return self.apply_change(f"Remove section {section_id}", mutate)

    def remove_slides(self, indices: tuple[int, ...]) -> bool:
        if not indices:
            return False

        def mutate(d: DraftPresentation) -> tuple[DraftPresentation, bool]:
            editor = DraftEditor(d)
            changed = False
            for idx in sorted(indices, reverse=True):
                if editor.remove(idx):
                    changed = True
            return editor.draft, changed
        return self.apply_change("Remove slides", mutate)

    def clear_draft(self) -> bool:
        def mutate(d: DraftPresentation) -> tuple[DraftPresentation, bool]:
            editor = DraftEditor(d)
            ok = editor.clear()
            return editor.draft, ok
        return self.apply_change("Clear draft", mutate)

    def apply_selection_removal(self, target: SelectionTarget) -> bool:
        """D3/D4: precise removal driven by typed SelectionTarget."""
        if target.is_empty():
            return False

        def mutate(d: DraftPresentation) -> tuple[DraftPresentation, bool]:
            editor = DraftEditor(d)
            changed = False

            for song_id in target.song_ids:
                if editor.remove_song(song_id) > 0:
                    changed = True

            for song_id, section_id in target.section_ids:
                if editor.remove_section(song_id, section_id) > 0:
                    changed = True

            if target.slide_indices:
                for idx in sorted(target.slide_indices, reverse=True):
                    if editor.remove(idx):
                        changed = True

            return editor.draft, changed

        label_parts = []
        if target.song_ids:
            label_parts.append(f"{len(target.song_ids)} song(s)")
        if target.section_ids:
            label_parts.append(f"{len(target.section_ids)} section(s)")
        if target.slide_indices:
            label_parts.append(f"{len(target.slide_indices)} slide(s)")
        label = "Remove " + ", ".join(label_parts) if label_parts else "Remove"
        return self.apply_change(label, mutate)