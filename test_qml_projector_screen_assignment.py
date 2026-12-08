"""Verify _assign_projector_screen works for QWidget and QWindow projectors."""
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QWidget

from main import _assign_projector_screen


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def test_assigns_qwidget_projector(app):
    screens = QGuiApplication.screens()
    if not screens:
        pytest.skip("No screens in offscreen environment")

    w = QWidget()
    w.resize(100, 100)
    result = _assign_projector_screen(w, 0)
    assert result is True


def test_assigns_qquickview_projector(app):
    pytest.importorskip("PySide6.QtQuick")
    from presentation.qml_audience import QmlAudienceWindow

    screens = QGuiApplication.screens()
    if not screens:
        pytest.skip("No screens in offscreen environment")

    w = QmlAudienceWindow()
    result = _assign_projector_screen(w, 0)
    assert result is True


def test_invalid_screen_index_returns_false(app):
    w = QWidget()
    assert _assign_projector_screen(w, -1) is False
    assert _assign_projector_screen(w, 9999) is False