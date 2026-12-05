"""Undo/Redo command for Draft state changes."""
import copy
from PySide6.QtGui import QUndoCommand

class DraftSnapshotCommand(QUndoCommand):
    def __init__(self, before, after, label, operator_window):
        super().__init__(label)
        self.before = copy.deepcopy(before)
        self.after = copy.deepcopy(after)
        self.operator = operator_window
        self._first_redo = True

    def undo(self):
        self.operator.restore_draft(copy.deepcopy(self.before))

    def redo(self):
        # QUndoStack.push() calls redo() immediately after the change is applied.
        # We must skip this first call to avoid double-applying.
        if self._first_redo:
            self._first_redo = False
            return
        self.operator.restore_draft(copy.deepcopy(self.after))