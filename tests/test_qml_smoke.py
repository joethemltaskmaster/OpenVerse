import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from content.models import ManualSlide, PresentationProfile
from presentation.qml_adapter import QmlSlideAdapter


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def test_qml_view_loads_and_renders(app):
    pytest.importorskip("PySide6.QtQuick")
    from PySide6.QtCore import QUrl
    from PySide6.QtQuick import QQuickView
    from pathlib import Path

    qml_path = Path(__file__).parent.parent / "presentation" / "qml" / "SlideView.qml"
    assert qml_path.exists(), f"Missing QML at {qml_path}"

    adapter = QmlSlideAdapter()
    adapter.update(
        ManualSlide(slide_id="t", title="Test", body="Hello QML",
                    slide_number=1, total_slides=1, kind="text"),
        PresentationProfile(name="T"),
    )
    view = QQuickView()
    view.setResizeMode(QQuickView.SizeRootObjectToView)
    view.rootContext().setContextProperty("slideAdapter", adapter)
    view.setSource(QUrl.fromLocalFile(str(qml_path)))
    view.resize(1280, 720)
    view.show()
    app.processEvents()

    assert view.status() == QQuickView.Status.Ready
    assert view.rootObject() is not None
    assert view.errors() == []