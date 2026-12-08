
"""VPC workflow: single Present button, no Add Selected button,
status-only error handling, tooltip, auto-add via double-click.
"""
from __future__ import annotations

import logging
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QPushButton

from content.models import (
    DraftPresentation,
    PresentationProfile,
    SlideContent,
)
from content.songbook_models import Song, Songbook, SongSection

from ui.audience_window import AudienceWindow
from ui.operator_window import OperatorWindow


# ---------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------

@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def op(app):
    live = AudienceWindow(embedded=True)
    proj = AudienceWindow(embedded=False)

    window = OperatorWindow(
        live_monitor=live,
        projector=proj,
    )

    yield window

    window.close()


# ---------------------------------------------------------------------
# Test data
# ---------------------------------------------------------------------

def _songbook() -> Songbook:
    sections = tuple(
        SongSection(
            id=f"sec{i}",
            position=i,
            label=f"Verse {i + 1}",
            section_type="verse",
            content=f"Verse {i + 1} line 1\nline 2",
        )
        for i in range(3)
    )

    return Songbook(
        id="book1",
        title="Test Songbook",
        songs=(
            Song(
                id="song1",
                title="Amazing Grace",
                sections=sections,
            ),
        ),
        abbreviation="TS",
        source_name="test.vpc",
        source_format="vpc",
    )


def _prep_draft(op) -> DraftPresentation:
    draft = DraftPresentation(
        id="d",
        content_id="c",
        title="T",
        slides=[
            SlideContent(f"s{i}", f"Slide {i + 1}")
            for i in range(3)
        ],
        profile=PresentationProfile(name="T"),
        revision=0,
        approved_revision=0,
    )

    op._controller.set_draft(draft, reset_history=True)
    return draft


# ---------------------------------------------------------------------
# Tree helpers
# ---------------------------------------------------------------------

def _first_song_item(op):
    """Return the current song item from the rebuilt draft tree."""
    root = op._draft_tree.topLevelItem(0)

    assert root is not None, "Songbook tree root was not created."

    song_item = root.child(0)

    assert song_item is not None, "Songbook tree contains no song."

    return song_item


def _first_section_item(op):
    """Expand the first song and return its first current section item.

    Always reacquire the item after invoking the expansion handler,
    because the handler or a subsequent draft refresh may rebuild the tree.
    """
    song_item = _first_song_item(op)

    song_item.setExpanded(True)
    op._on_draft_tree_item_expanded(song_item)

    # Reacquire the song item in case the tree was rebuilt.
    song_item = _first_song_item(op)

    # If the refresh recreated a collapsed song without its children,
    # expand the newly created item as well.
    if song_item.childCount() == 0:
        song_item.setExpanded(True)
        op._on_draft_tree_item_expanded(song_item)

        song_item = _first_song_item(op)

    assert song_item.childCount() > 0, (
        "Expanding the song did not populate its sections."
    )

    return song_item.child(0)


# ---------------------------------------------------------------------
# Add Selected button removed
# ---------------------------------------------------------------------

def test_no_add_selected_button(op):
    for button in op.findChildren(QPushButton):
        assert "Add selected" not in button.text(), (
            f"Unexpected button: {button.text()!r}"
        )


def test_add_method_still_exists(op):
    assert hasattr(op, "_add_selected_songbook_content")
    assert callable(op._add_selected_songbook_content)


# ---------------------------------------------------------------------
# Present button consolidation
# ---------------------------------------------------------------------

def test_present_button_is_single(op):
    present_buttons = [
        button
        for button in op.findChildren(QPushButton)
        if button.text() == "Present"
    ]

    existing_present_labels = [
        button.text()
        for button in op.findChildren(QPushButton)
        if "resent" in button.text()
    ]

    assert len(present_buttons) == 1, (
        "Expected one 'Present' button, found "
        f"{existing_present_labels!r}"
    )


def test_present_all_buttons_absent(op):
    for button in op.findChildren(QPushButton):
        assert button.text() != "Present all"
        assert button.text() != "Present selected"


def test_present_without_selection_emits_present_content(op):
    _prep_draft(op)

    op._draft_tree.clearSelection()
    op._draft_tree.setCurrentItem(None)

    captured = []
    op.request_present_content.connect(captured.append)

    op._emit_present()

    assert len(captured) == 1
    assert captured[0].id == "d"


def test_present_with_slide_selected_emits_present_selected(op):
    _prep_draft(op)

    # Find a slide row in the tree and select it.
    root = op._draft_tree.topLevelItem(0)

    assert root is not None

    slide_item = root.child(1)
    op._draft_tree.setCurrentItem(slide_item)

    indices = []
    op.request_present_selected_slide.connect(indices.append)

    op._emit_present()

    assert indices == [1]


def test_present_blocked_when_unapproved(op):
    draft = DraftPresentation(
        id="d",
        content_id="c",
        title="T",
        slides=[SlideContent("s1", "x")],
        profile=PresentationProfile(name="T"),
        revision=1,
        approved_revision=None,
    )

    op._controller.set_draft(draft, reset_history=True)

    contents = []
    indices = []

    op.request_present_content.connect(contents.append)
    op.request_present_selected_slide.connect(indices.append)

    # Approval warning would normally display a modal.
    from PySide6.QtWidgets import QMessageBox

    original_information = QMessageBox.information
    QMessageBox.information = staticmethod(
        lambda *args, **kwargs: None
    )

    try:
        op._emit_present()
    finally:
        QMessageBox.information = original_information

    assert contents == []
    assert indices == []


# ---------------------------------------------------------------------
# Tooltip
# ---------------------------------------------------------------------

def test_tree_tooltip_mentions_double_click(op):
    assert "Double-click" in op._draft_tree.toolTip()


# ---------------------------------------------------------------------
# Auto-add via double-click
# ---------------------------------------------------------------------

def test_double_click_section_adds_slide(op):
    book = _songbook()

    op.add_songbook(book)
    op._load_songbook_into_draft(book)

    section_item = _first_section_item(op)

    op._on_draft_tree_item_double_clicked(section_item, 0)

    assert op._draft is not None
    assert len(op._draft.slides) == 1


def test_double_click_same_section_twice_no_duplicate(op):
    book = _songbook()

    op.add_songbook(book)
    op._load_songbook_into_draft(book)

    # First addition.
    section_item = _first_section_item(op)
    op._on_draft_tree_item_double_clicked(section_item, 0)

    assert op._draft is not None
    assert len(op._draft.slides) == 1

    # The first addition may rebuild the tree. Never reuse the old
    # QTreeWidgetItem reference; retrieve the current section again.
    section_item = _first_section_item(op)
    op._on_draft_tree_item_double_clicked(section_item, 0)

    # The section must not be added twice.
    assert op._draft is not None
    assert len(op._draft.slides) == 1


def test_double_click_song_adds_all_sections(op):
    book = _songbook()

    op.add_songbook(book)
    op._load_songbook_into_draft(book)

    song_item = _first_song_item(op)

    op._on_draft_tree_item_double_clicked(song_item, 0)

    assert op._draft is not None
    assert len(op._draft.slides) == 3


def test_expand_does_not_add(op):
    book = _songbook()

    op.add_songbook(book)
    op._load_songbook_into_draft(book)

    song_item = _first_song_item(op)

    song_item.setExpanded(True)
    op._on_draft_tree_item_expanded(song_item)

    # Expanding a song must not create a draft.
    assert (
        op._draft is None
        or op._draft.content_id != f"songbook:{book.id}"
    )


# ---------------------------------------------------------------------
# Status feedback
# ---------------------------------------------------------------------

def test_success_status_message(op):
    book = _songbook()

    op.add_songbook(book)
    op._load_songbook_into_draft(book)

    section_item = _first_section_item(op)

    op._on_draft_tree_item_double_clicked(section_item, 0)

    assert "Added" in op._status.text()
    assert "slide(s)" in op._status.text()


def test_duplicate_status_message(op):
    book = _songbook()

    op.add_songbook(book)
    op._load_songbook_into_draft(book)

    # First addition.
    section_item = _first_section_item(op)
    op._on_draft_tree_item_double_clicked(section_item, 0)

    # Reacquire the section after the first addition refreshes the tree.
    section_item = _first_section_item(op)
    op._on_draft_tree_item_double_clicked(section_item, 0)

    assert "already in this Draft" in op._status.text()


def test_cross_source_blocked_with_status(op):
    # Set up a draft from a different source.
    _prep_draft(op)

    book = _songbook()

    op.add_songbook(book)
    op._load_songbook_into_draft(book)

    song_item = _first_song_item(op)

    op._on_draft_tree_item_double_clicked(song_item, 0)

    # The existing draft must remain untouched.
    assert op._draft is not None
    assert op._draft.content_id == "c"

    assert "different draft is open" in op._status.text()


def test_value_error_is_status_not_dialog(op, monkeypatch):
    """Expected validation errors land in status; no dialog."""
    book = _songbook()

    op.add_songbook(book)
    op._load_songbook_into_draft(book)

    from content import builder

    def _raise(_songbook, _selection, **_kwargs):
        raise ValueError("simulated empty selection")

    monkeypatch.setattr(
        builder,
        "build_songbook_selection_draft",
        _raise,
    )

    from PySide6.QtWidgets import QMessageBox

    warnings = []

    monkeypatch.setattr(
        QMessageBox,
        "warning",
        staticmethod(lambda *args, **kwargs: warnings.append(args)),
    )

    song_item = _first_song_item(op)

    op._on_draft_tree_item_double_clicked(song_item, 0)

    assert warnings == []
    assert "Cannot add songbook content:" in op._status.text()
    assert "simulated empty selection" in op._status.text()


def test_unexpected_error_logged_and_reported(
    op, monkeypatch, caplog
):
    book = _songbook()

    op.add_songbook(book)
    op._load_songbook_into_draft(book)

    from content import builder

    def _raise(_songbook, _selection, **_kwargs):
        raise KeyError("simulated unexpected")

    monkeypatch.setattr(
        builder,
        "build_songbook_selection_draft",
        _raise,
    )

    caplog.set_level(logging.ERROR)

    song_item = _first_song_item(op)

    op._on_draft_tree_item_double_clicked(song_item, 0)

    assert "Cannot add songbook content:" in op._status.text()
    assert "KeyError" in op._status.text()

    assert any(
        "Unexpected error adding songbook content" in record.message
        for record in caplog.records
    )
