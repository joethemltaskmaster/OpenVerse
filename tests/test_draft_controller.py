"""DraftController tests — no OperatorWindow, no panels, no widgets."""
from __future__ import annotations

import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from content.draft_controller import DraftController
from content.draft_state import SelectionTarget
from content.models import (
    DraftPresentation, PresentationProfile, SlideContent, SourceBlock,
)
from content.session import DraftEditor


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def _make_draft(stanzas: int = 2) -> DraftPresentation:
    slides = [SlideContent(f"s{i}", f"Stanza {i + 1} line 1\nline 2")
              for i in range(stanzas)]
    return DraftPresentation(
        id="d", content_id="c", title="T",
        slides=slides, profile=PresentationProfile(name="T"),
    )


def _song_blocks(song_id: str, section_id: str, text: str, idx: int) -> SourceBlock:
    return SourceBlock(
        kind="stanza", text=text, line_count=text.count("\n") + 1,
        source_index=idx,
        source_meta={"song_id": song_id, "section_id": section_id},
    )


# ---------------------------------------------------------------- imports
def test_controller_has_no_widget_imports():
    """Assert the controller does not import UI widgets or modules.

    AST-based: we inspect actual ``import`` / ``from ... import`` nodes,
    not raw source text. This avoids false positives from docstrings and
    comments (which legitimately mention widget names) and false negatives
    from aliased imports.
    """
    import ast
    import inspect

    import content.draft_controller as mod

    forbidden_top_modules = {"ui"}
    forbidden_module_paths = {"PySide6.QtWidgets"}
    forbidden_names = {
        "QWidget", "QMessageBox", "QDialog", "QMainWindow",
        "QDockWidget", "QApplication", "QFrame", "QGroupBox",
        "QPushButton", "QLabel", "QTreeWidget", "QListWidget",
        "QLineEdit", "QTextEdit", "QPlainTextEdit", "QComboBox",
        "QScrollArea", "QSplitter", "QFileDialog", "QInputDialog",
        "QSlider", "QSpinBox", "QCheckBox", "QColorDialog",
    }

    tree = ast.parse(inspect.getsource(mod))

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            top = module.split(".")[0] if module else ""
            assert top not in forbidden_top_modules, (
                f"controller must not import from module {module!r}"
            )
            assert module not in forbidden_module_paths, (
                f"controller must not import from {module!r}"
            )
            for alias in node.names:
                assert alias.name not in forbidden_names, (
                    f"controller imports forbidden name {alias.name!r} "
                    f"from {module!r}"
                )
        elif isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                assert top not in forbidden_top_modules, (
                    f"controller imports forbidden module {alias.name!r}"
                )
                assert alias.name not in forbidden_module_paths, (
                    f"controller imports forbidden module {alias.name!r}"
                )


# ---------------------------------------------------------------- apply
def test_apply_change_publishes_new_state(app):
    ctrl = DraftController()
    ctrl.set_draft(_make_draft(2))
    received = []
    ctrl.state_changed.connect(received.append)

    def mutate(draft):
        ed = DraftEditor(draft)
        ok = ed.split(0)
        return ed.draft, ok

    assert ctrl.apply_change("Split", mutate) is True
    assert received, "state_changed must fire"
    assert received[-1].draft is ctrl.state.draft
    assert len(ctrl.state.draft.slides) == 3
    assert ctrl.state.can_undo is True


def test_apply_change_no_op_returns_false(app):
    ctrl = DraftController()
    ctrl.set_draft(_make_draft(1))

    def mutate(draft):
        return draft, False

    assert ctrl.apply_change("Noop", mutate) is False
    assert ctrl.state.can_undo is False


# ---------------------------------------------------------------- undo / redo
def test_undo_restores_before(app):
    ctrl = DraftController()
    ctrl.set_draft(_make_draft(2))

    def mutate(draft):
        ed = DraftEditor(draft)
        ok = ed.split(0)
        return ed.draft, ok

    ctrl.apply_change("Split", mutate)
    assert len(ctrl.state.draft.slides) == 3
    ctrl.undo()
    assert len(ctrl.state.draft.slides) == 2
    ctrl.redo()
    assert len(ctrl.state.draft.slides) == 3


def test_first_redo_applies_state(app):
    """On push, redo() runs immediately and must apply after."""
    ctrl = DraftController()
    ctrl.set_draft(_make_draft(2))

    def mutate(draft):
        ed = DraftEditor(draft)
        ed.split(0)
        return ed.draft, True

    ctrl.apply_change("Split", mutate)
    assert len(ctrl.state.draft.slides) == 3


# ---------------------------------------------------------------- reset history (D6)
def test_set_draft_reset_history_clears_undo(app):
    ctrl = DraftController()
    ctrl.set_draft(_make_draft(2))

    def mutate(draft):
        ed = DraftEditor(draft)
        ed.split(0)
        return ed.draft, True

    ctrl.apply_change("Split", mutate)
    assert ctrl.state.can_undo is True

    ctrl.set_draft(_make_draft(5), reset_history=True)
    assert ctrl.state.can_undo is False
    assert ctrl.state.can_redo is False


# ---------------------------------------------------------------- profile (D1)
def test_profile_change_via_apply_change_is_undoable(app):
    ctrl = DraftController()
    ctrl.set_draft(_make_draft(1))
    original_rev = ctrl.state.draft.revision

    from dataclasses import replace
    new_profile = replace(ctrl.state.profile, base_point_size=72)

    def mutate(draft):
        return replace(
            draft, profile=new_profile,
            revision=draft.revision + 1, approved_revision=None,
        ), True

    ctrl.apply_change("Profile change", mutate)
    assert ctrl.state.draft.revision == original_rev + 1
    assert ctrl.state.draft.profile.base_point_size == 72
    ctrl.undo()
    assert ctrl.state.draft.profile.base_point_size != 72


# ---------------------------------------------------------------- precise removal (D3/D4)
def test_remove_section_preserves_other_sections(app):
    ctrl = DraftController()
    a = _song_blocks("A", "verse1", "A v1", 0)
    b = _song_blocks("A", "verse2", "A v2", 1)
    c = _song_blocks("B", "verse1", "B v1", 2)
    slides = [
        SlideContent("s1", "A v1", blocks=(a,)),
        SlideContent("s2", "A v2", blocks=(b,)),
        SlideContent("s3", "B v1", blocks=(c,)),
    ]
    ctrl.set_draft(DraftPresentation(
        id="d", content_id="c", title="T", slides=slides,
        profile=PresentationProfile(name="T"),
        source_blocks=(a, b, c),
    ))
    assert ctrl.remove_section("A", "verse1") is True
    assert len(ctrl.state.draft.slides) == 2
    assert ctrl.state.draft.slides[0].body == "A v2"
    assert ctrl.state.draft.slides[1].body == "B v1"


def test_remove_song_keeps_other_song(app):
    ctrl = DraftController()
    a = _song_blocks("A", "s1", "A s1", 0)
    b = _song_blocks("B", "s1", "B s1", 1)
    slides = [
        SlideContent("s1", "A s1", blocks=(a,)),
        SlideContent("s2", "B s1", blocks=(b,)),
    ]
    ctrl.set_draft(DraftPresentation(
        id="d", content_id="c", title="T", slides=slides,
        profile=PresentationProfile(name="T"),
        source_blocks=(a, b),
    ))
    assert ctrl.remove_song("A") is True
    assert len(ctrl.state.draft.slides) == 1
    assert ctrl.state.draft.slides[0].body == "B s1"


def test_apply_selection_removal_multi_song(app):
    ctrl = DraftController()
    a = _song_blocks("A", "s1", "A", 0)
    b = _song_blocks("B", "s1", "B", 1)
    c = _song_blocks("C", "s1", "C", 2)
    slides = [
        SlideContent("s1", "A", blocks=(a,)),
        SlideContent("s2", "B", blocks=(b,)),
        SlideContent("s3", "C", blocks=(c,)),
    ]
    ctrl.set_draft(DraftPresentation(
        id="d", content_id="c", title="T", slides=slides,
        profile=PresentationProfile(name="T"),
        source_blocks=(a, b, c),
    ))
    target = SelectionTarget(song_ids=("A", "B"))
    assert ctrl.apply_selection_removal(target) is True
    assert len(ctrl.state.draft.slides) == 1
    assert ctrl.state.draft.slides[0].body == "C"


# ---------------------------------------------------------------- clear (D5/D7)
def test_clear_draft_and_undo(app):
    ctrl = DraftController()
    ctrl.set_draft(_make_draft(3))
    assert ctrl.clear_draft() is True
    assert ctrl.state.draft.slides == []
    ctrl.undo()
    assert len(ctrl.state.draft.slides) == 3


def test_clear_empty_returns_false(app):
    ctrl = DraftController()
    ctrl.set_draft(DraftPresentation(
        id="d", content_id="c", title="T", slides=[],
        profile=PresentationProfile(name="T"),
    ))
    assert ctrl.clear_draft() is False
    assert ctrl.state.can_undo is False


# ---------------------------------------------------------------- selection state
def test_set_selection_publishes(app):
    ctrl = DraftController()
    ctrl.set_draft(_make_draft(1))
    target = SelectionTarget(slide_indices=(0,))
    ctrl.set_selection(target)
    assert ctrl.state.selection.slide_indices == (0,)