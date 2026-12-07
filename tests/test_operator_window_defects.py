"""End-to-end defect verification for the OperatorWindow."""
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from content.draft_state import SelectionTarget
from content.models import (
    DraftPresentation,
    PresentationProfile,
    SlideContent,
    SourceBlock,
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


def _make_draft_with_songs():
    a1 = SourceBlock(
        kind="stanza",
        text="A s1",
        source_index=0,
        source_meta={"song_id": "A", "section_id": "sec1"},
    )
    a2 = SourceBlock(
        kind="stanza",
        text="A s2",
        source_index=1,
        source_meta={"song_id": "A", "section_id": "sec2"},
    )
    b1 = SourceBlock(
        kind="stanza",
        text="B s1",
        source_index=2,
        source_meta={"song_id": "B", "section_id": "sec1"},
    )
    slides = [
        SlideContent("s1", "A s1", blocks=(a1,)),
        SlideContent("s2", "A s2", blocks=(a2,)),
        SlideContent("s3", "B s1", blocks=(b1,)),
    ]
    return DraftPresentation(
        id="d",
        content_id="c",
        title="T",
        slides=slides,
        profile=PresentationProfile(name="T"),
        source_blocks=(a1, a2, b1),
    )


# ---------------------------------------------------------- D5
def test_clear_buttons_are_distinct(op):
    """Playback Clear and Draft Clear must be separate attributes."""
    assert hasattr(op, "_clear_playback_btn")
    assert hasattr(op, "_clear_draft_btn")
    assert op._clear_playback_btn is not op._clear_draft_btn


# ---------------------------------------------------------- D6
def test_new_draft_resets_undo_history(op):
    op._controller.set_draft(_make_draft_with_songs(), reset_history=True)

    def mutate(d):
        from content.session import DraftEditor

        ed = DraftEditor(d)
        ed.split(0)
        return ed.draft, True

    op._apply_draft_change("Split", mutate)
    assert op._controller.state.can_undo

    new_draft = DraftPresentation(
        id="d2",
        content_id="c2",
        title="T2",
        slides=[SlideContent("x1", "X")],
        profile=PresentationProfile(name="T"),
    )
    op._controller.set_draft(new_draft, reset_history=True)
    assert not op._controller.state.can_undo


# ---------------------------------------------------------- D3/D4
def test_remove_section_removes_only_that_section(op):
    op._controller.set_draft(_make_draft_with_songs(), reset_history=True)
    target = SelectionTarget(section_ids=(("A", "sec1"),))
    assert op._controller.apply_selection_removal(target) is True
    slides = op._controller.state.draft.slides
    assert len(slides) == 2
    bodies = {s.body for s in slides}
    assert bodies == {"A s2", "B s1"}


def test_remove_multiple_sections(op):
    op._controller.set_draft(_make_draft_with_songs(), reset_history=True)
    target = SelectionTarget(
        section_ids=(("A", "sec1"), ("A", "sec2"))
    )
    assert op._controller.apply_selection_removal(target) is True
    slides = op._controller.state.draft.slides
    assert len(slides) == 1
    assert slides[0].body == "B s1"


def test_remove_song_removes_entire_song(op):
    op._controller.set_draft(_make_draft_with_songs(), reset_history=True)
    target = SelectionTarget(song_ids=("A",))
    assert op._controller.apply_selection_removal(target) is True
    slides = op._controller.state.draft.slides
    assert len(slides) == 1
    assert slides[0].body == "B s1"


def test_remove_slide_only(op):
    op._controller.set_draft(_make_draft_with_songs(), reset_history=True)
    target = SelectionTarget(slide_indices=(0,))
    assert op._controller.apply_selection_removal(target) is True
    assert len(op._controller.state.draft.slides) == 2


# ---------------------------------------------------------- D7
def test_remove_on_empty_selection_is_no_op(op):
    op._controller.set_draft(_make_draft_with_songs(), reset_history=True)
    rev_before = op._controller.state.draft.revision
    assert (
        op._controller.apply_selection_removal(SelectionTarget()) is False
    )
    assert op._controller.state.draft.revision == rev_before
    assert not op._controller.state.can_undo


def test_clear_empty_draft_is_no_op(op):
    op._controller.set_draft(
        DraftPresentation(
            id="d",
            content_id="c",
            title="T",
            slides=[],
            profile=PresentationProfile(name="T"),
        ),
        reset_history=True,
    )
    assert op._controller.clear_draft() is False
    assert not op._controller.state.can_undo


# ---------------------------------------------------------- D1
def test_profile_persists_through_state_changes(op):
    from dataclasses import replace

    draft = _make_draft_with_songs()
    op._controller.set_draft(draft, reset_history=True)
    new_profile = replace(draft.profile, base_point_size=96)
    op._controller.set_profile(new_profile)
    assert op._controller.state.profile.base_point_size == 96
    assert op._controller.state.draft.profile.base_point_size == 96


def test_profile_controls_track_new_draft(op):
    """After loading a different draft, _current_profile reflects the new one."""
    op._controller.set_draft(_make_draft_with_songs(), reset_history=True)
    draft2 = DraftPresentation(
        id="d2",
        content_id="c2",
        title="T2",
        slides=[SlideContent("x1", "X")],
        profile=PresentationProfile(name="Different", base_point_size=60),
    )
    op._controller.set_draft(draft2, reset_history=True)
    assert op._current_profile.name == "Different"
    assert op._current_profile.base_point_size == 60