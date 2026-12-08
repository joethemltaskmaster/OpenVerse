"""The songbook-to-draft flow must be reachable from the operator UI."""
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QPushButton

from content.songbook_models import Songbook, Song, SongSection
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


def _songbook() -> Songbook:
    sections = tuple(
        SongSection(
            id=f"sec{i}", position=i, label=f"Verse {i + 1}",
            section_type="verse",
            content=f"Verse {i + 1} line 1\nline 2",
        )
        for i in range(3)
    )
    song = Song(id="song1", title="Amazing Grace", sections=sections)
    return Songbook(
        id="book1", title="Test Songbook", songs=(song,),
        abbreviation="TS", source_name="test.vpc", source_format="vpc",
    )


def test_add_button_exists(op):
    """The Add button must be reachable in the UI tree."""
    buttons = [b for b in op.findChildren(QPushButton)
               if "Add selected" in b.text()]
    assert buttons, "No 'Add selected' button in operator UI"


def test_add_button_disabled_before_songbook(op):
    assert op._add_song_btn.isEnabled() is False


def test_add_button_enabled_after_songbook_load(op):
    book = _songbook()
    op.add_songbook(book)
    op._load_songbook_into_draft(book)
    assert op._add_song_btn.isEnabled() is True


def test_add_section_creates_slide(op):
    book = _songbook()
    op.add_songbook(book)
    op._load_songbook_into_draft(book)
    # Expand song
    root = op._draft_tree.topLevelItem(0)
    song_item = root.child(0)
    song_item.setExpanded(True)
    op.app.processEvents() if hasattr(op, "app") else None
    # Select first section and add
    section_item = song_item.child(0)
    op._draft_tree.setCurrentItem(section_item)
    op._add_selected_songbook_content()
    # Draft now has one slide
    assert op._draft is not None
    assert len(op._draft.slides) == 1


def test_add_whole_song_creates_all_sections(op):
    book = _songbook()
    op.add_songbook(book)
    op._load_songbook_into_draft(book)
    root = op._draft_tree.topLevelItem(0)
    song_item = root.child(0)
    # Select song row directly (no expansion) - should add all sections
    op._draft_tree.setCurrentItem(song_item)
    op._add_selected_songbook_content()
    assert op._draft is not None
    assert len(op._draft.slides) == 3


def test_preview_request_emitted_after_add(op):
    """After adding, the operator must request preview for the new slide."""
    book = _songbook()
    op.add_songbook(book)
    op._load_songbook_into_draft(book)

    captured = []
    op.request_preview_slide.connect(captured.append)

    root = op._draft_tree.topLevelItem(0)
    song_item = root.child(0)
    op._draft_tree.setCurrentItem(song_item)
    op._add_selected_songbook_content()
    op._last_state = op._controller.state  # ensure refresh ran

    assert captured, "No preview signal emitted after Add"


def test_approve_works_after_add(op):
    book = _songbook()
    op.add_songbook(book)
    op._load_songbook_into_draft(book)
    root = op._draft_tree.topLevelItem(0)
    song_item = root.child(0)
    op._draft_tree.setCurrentItem(song_item)
    op._add_selected_songbook_content()

    assert op._draft is not None
    assert op._draft.approved is False

    op._emit_approve_draft()
    assert op._draft.approved is True