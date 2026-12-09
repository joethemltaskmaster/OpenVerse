"""QML-based preview window, embeddable in QWidget layouts.

Same public API as ui.preview_window.PreviewWindow:
    show_preview(slide, profile)
    clear_preview()
"""
from __future__ import annotations

from pathlib import Path
from PySide6.QtQuickWidgets import QQuickWidget

from PySide6.QtCore import QUrl
from PySide6.QtQuickWidgets import QQuickWidget

from content.models import ManualSlide, PresentationProfile
from presentation.qml_adapter import QmlSlideAdapter


_QML_DIR = Path(__file__).parent / "qml"


@property
def qml_ready(self) -> bool:
    return self.status() == QQuickWidget.Status.Ready


class QmlPreviewWindow(QQuickWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._adapter = QmlSlideAdapter(self)
        self._adapter.setShowDiagnostics(True)  # preview shows the overflow badge
        self.setResizeMode(QQuickWidget.SizeRootObjectToView)
        self.setMinimumSize(320, 180)
        self.rootContext().setContextProperty("slideAdapter", self._adapter)
        self.setSource(QUrl.fromLocalFile(str(_QML_DIR / "SlideView.qml")))

    def show_preview(self, slide: ManualSlide,
                     profile: PresentationProfile) -> None:
        from presentation.slide_renderer import get_shared_renderer, REFERENCE_SIZE
        pixmap = get_shared_renderer().render_slide(slide, profile, REFERENCE_SIZE)
        self._adapter.update_from_pixmap(pixmap)

    def clear_preview(self) -> None:
        self._adapter.clear()

    @property
    def qml_ready(self) -> bool:
        """Whether the QML preview has successfully loaded."""
        return self.status() == QQuickWidget.Status.Ready

    @property
    def qml_errors(self) -> list[str]:
        """Return QML loading errors."""
        return [error.toString() for error in self.errors()]

    @property
    def qml_status(self) -> str:
        """Expose the current QML loading status."""
        return str(self.status())

    def show_background(self, profile: PresentationProfile) -> None:
        self._adapter.update_background(profile)