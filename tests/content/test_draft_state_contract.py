"""Regression checks for the shared Draft Slides selection contract.

These source-level checks run without a Qt installation. The interactive
selection/preview behaviour must additionally be exercised on Windows.
"""
from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[2]


def _class_method(path: Path, class_name: str, method_name: str):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return next(
                (item for item in node.body
                 if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and item.name == method_name),
                None,
            )
    return None


def test_operator_window_exposes_shared_current_slide_accessor():
    method = _class_method(ROOT / "ui" / "operator_window.py", "OperatorWindow",
                           "current_draft_slide_index")
    assert method is not None
    source = ast.get_source_segment(
        (ROOT / "ui" / "operator_window.py").read_text(encoding="utf-8"), method
    )
    assert "currentItem()" in source
    assert "UserRole" in source
    assert "len(self._draft.slides)" in source


def test_songbook_collection_title_is_not_used_as_presentation_title():
    source = (ROOT / "content" / "builder.py").read_text(encoding="utf-8")
    assert 'title="Selected song content"' in source
    assert '"songbook_title": songbook.title' in source
    assert '"song_id": song.id' in source
    assert '"section_id": section.id' in source
