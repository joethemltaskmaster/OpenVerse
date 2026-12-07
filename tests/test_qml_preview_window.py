import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from content.models import ManualSlide, PresentationProfile
from presentation.qml_preview_window import QmlPreviewWindow


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def _slide(body="Body"):
    return ManualSlide(
        slide_id="t", title="Title", body=body,
        slide_number=1, total_slides=1, kind="text",
    )


def test_preview_shows_slide(app):
    w = QmlPreviewWindow()
    w.show_preview(_slide(), PresentationProfile(name="T"))
    app.processEvents()
    assert w._adapter.hasSlide is True
    assert w._adapter.title == "Title"
    assert w.status() == QmlPreviewWindow.Status.Ready


def test_preview_clears(app):
    w = QmlPreviewWindow()
    w.show_preview(_slide(), PresentationProfile(name="T"))
    app.processEvents()
    w.clear_preview()
    app.processEvents()
    assert w._adapter.hasSlide is False


def test_preview_reflects_profile_change(app):
    w = QmlPreviewWindow()
    w.show_preview(_slide(), PresentationProfile(name="T", foreground_color="#ff0000"))
    app.processEvents()
    assert w._adapter.foregroundColor == "#ff0000"

    w.show_preview(_slide(), PresentationProfile(name="T", foreground_color="#00ff00"))
    app.processEvents()
    assert w._adapter.foregroundColor == "#00ff00"


def test_preview_qml_loads_without_errors(app):
    w = QmlPreviewWindow()
    app.processEvents()
    assert w.status() == QmlPreviewWindow.Status.Ready
    assert w.errors() == []