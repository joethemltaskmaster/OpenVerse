# tests/test_renderer_flag.py
import os
import pytest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def test_default_is_widget(monkeypatch, app):
    monkeypatch.delenv("OPENVERSE_RENDERER", raising=False)
    import main
    projector, name = main._make_projector()
    assert name == "QWidget"


def test_qml_flag_selects_qml(monkeypatch, app):
    pytest.importorskip("PySide6.QtQuick")
    monkeypatch.setenv("OPENVERSE_RENDERER", "qml")
    import main
    projector, name = main._make_projector()
    assert name == "QML"


def test_unknown_flag_falls_back_to_widget(monkeypatch, app):
    monkeypatch.setenv("OPENVERSE_RENDERER", "bogus")
    import main
    projector, name = main._make_projector()
    assert name == "QWidget"