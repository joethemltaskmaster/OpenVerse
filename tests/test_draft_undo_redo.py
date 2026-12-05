import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QUndoStack
from ui.operator_window import OperatorWindow
from ui.audience_window import AudienceWindow
from content.models import DraftPresentation, PresentationProfile, SlideContent


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def op(app):
    live = AudienceWindow(embedded=True)
    proj = AudienceWindow(embedded=False)
    w = OperatorWindow(live_monitor=live, projector=proj)
    w._draft = DraftPresentation(
        id="d", content_id="c", title="T",
        slides=[SlideContent("s1", "one"), SlideContent("s2", "two")],
        profile=PresentationProfile(name="T")
    )
    return w


def test_undo_redo_split(op):
    idx = 0
    op._apply_draft_change("Split", lambda d: (d, False))  # dummy to init

    # Real test
    def mutate(d):
        from content.session import DraftEditor
        ed = DraftEditor(d)
        ok = ed.split(0)
        return ed.draft, ok

    op._apply_draft_change("Split", mutate)
    assert len(op._draft.slides) == 3

    op._undo_stack.undo()
    assert len(op._draft.slides) == 2
    op._undo_stack.redo()
    assert len(op._draft.slides) == 3


def test_first_redo_is_noop(op):
    # Pushing applies the change immediately (via mutate)
    # First redo (from push) must NOT call restore_draft.
    restored = []
    original_restore = op.restore_draft
    op.restore_draft = lambda d: restored.append(d)

    def mutate(d):
        from content.session import DraftEditor
        ed = DraftEditor(d)
        ok = ed.split(0)
        return ed.draft, ok

    op._apply_draft_change("Split", mutate)
    assert len(restored) == 0  # no restore called during push
    op.restore_draft = original_restore


def test_new_action_clears_redo_branch(op):
    def split_mutate(d):
        from content.session import DraftEditor
        ed = DraftEditor(d)
        ed.split(0)
        return ed.draft, True

    op._apply_draft_change("A", split_mutate)
    op._undo_stack.undo()
    assert op._undo_stack.canRedo()

    op._apply_draft_change("B", split_mutate)
    assert not op._undo_stack.canRedo()