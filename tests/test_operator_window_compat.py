"""Compat surfaces that main.py depends on must remain available."""
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from content.models import (
    DraftPresentation,
    PresentationProfile,
    SlideContent,
)
from ui.audience_window import AudienceWindow
from ui.operator_window import OperatorWindow


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def op(app):
    live = AudienceWindow(embedded=True)
    proj = AudienceWindow(embedded=False)
    return OperatorWindow(live_monitor=live, projector=proj)


def test_compat_surfaces_exist(op):
    assert hasattr(op, "_draft")
    assert hasattr(op, "_apply_draft_change")
    assert hasattr(op, "current_draft_slide_index")
    assert hasattr(op, "preview_widget")


def test_draft_property_returns_controller_state(op):
    draft = DraftPresentation(
        id="d",
        content_id="c",
        title="T",
        slides=[SlideContent("s1", "text")],
        profile=PresentationProfile(name="T"),
    )
    op._controller.set_draft(draft, reset_history=True)
    assert op._draft is op._controller.state.draft
    assert op._draft.id == "d"


def test_draft_property_none_when_empty(op):
    assert op._draft is None


def test_apply_draft_change_routes_to_controller(op):
    draft = DraftPresentation(
        id="d",
        content_id="c",
        title="T",
        slides=[
            SlideContent("s1", "A\nline"),
            SlideContent("s2", "B"),
        ],
        profile=PresentationProfile(name="T"),
    )
    op._controller.set_draft(draft, reset_history=True)

    def mutate(d):
        from content.session import DraftEditor

        ed = DraftEditor(d)
        ok = ed.split(0)
        return ed.draft, ok

    result = op._apply_draft_change("Split", mutate)
    assert result is True
    assert len(op._controller.state.draft.slides) == 3


def test_apply_draft_change_returns_false_for_noop(op):
    draft = DraftPresentation(
        id="d",
        content_id="c",
        title="T",
        slides=[SlideContent("s1", "Only one line")],
        profile=PresentationProfile(name="T"),
    )
    op._controller.set_draft(draft, reset_history=True)

    def mutate(d):
        from content.session import DraftEditor

        ed = DraftEditor(d)
        ok = ed.split(0)  # one-line slide cannot be split
        return ed.draft, ok

    assert op._apply_draft_change("Split", mutate) is False


def test_current_draft_slide_index_safe_when_no_draft(op):
    assert op.current_draft_slide_index() is None


def test_preview_widget_has_expected_api(op):
    assert op.preview_widget is not None
    assert hasattr(op.preview_widget, "show_preview")
    assert hasattr(op.preview_widget, "clear_preview")