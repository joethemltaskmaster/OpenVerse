"""Undo/redo command that applies state via the DraftController."""
from __future__ import annotations

import copy

from PySide6.QtGui import QUndoCommand

from content.models import DraftPresentation


class DraftSnapshotCommand(QUndoCommand):
    """Apply ``after`` on first push; ``before`` on undo; ``after`` on redo.

    Unlike the previous implementation, ``redo()`` is NOT skipped on the first
    invocation. ``QUndoStack.push()`` calls ``redo()`` immediately; that first
    call applies the new state, exactly as every subsequent redo will.
    """

    def __init__(
        self,
        controller,          # DraftController — duck-typed to avoid circular import
        label: str,
        before: DraftPresentation,
        after: DraftPresentation,
    ):
        super().__init__(label)
        self._controller = controller
        self._before = copy.deepcopy(before)
        self._after = copy.deepcopy(after)

    def undo(self) -> None:
        self._controller._apply_snapshot(copy.deepcopy(self._before))

    def redo(self) -> None:
        self._controller._apply_snapshot(copy.deepcopy(self._after))