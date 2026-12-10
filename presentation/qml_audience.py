"""QML-based projector window.

Same three-method contract as ui.audience_window.AudienceWindow:
    display_event(event, profile=None)
    show_slide(slide, profile=None)
    clear()

Also exposes _current_slide / _current_event / _current_profile, which
DisplayGroup.set_global_background() reads to re-render on wallpaper changes.

QQuickView (QWindow) is used directly, not wrapped in createWindowContainer:
    - full-screen / setScreen / hide / showFullScreen all work first-class
    - avoids the Windows z-ordering and focus-transfer defect class
    - matches how a projector is actually used (dedicated full-screen surface)

main._assign_projector_screen detects QWindow vs QWidget and calls the
appropriate screen-assignment API.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView

from content.models import ManualSlide, PresentationProfile
from presentation.qml_adapter import QmlSlideAdapter
from PySide6.QtCore import Signal

log = logging.getLogger(__name__)

_QML_PATH = Path(__file__).parent / "qml" / "SlideView.qml"


def _slide_from_bible_event(event) -> ManualSlide:
    """Build a ManualSlide from a VerseEvent.

    Mirrors what ui.audience_window.AudienceWindow.display_event does:
        - title = "Book chapter:verse"
        - body = event.text
        - no slide numbering (0 / 0)
    """
    book = getattr(event, "book", "") or ""
    chapter = getattr(event, "chapter", "") or ""
    verse = getattr(event, "verse", "") or ""
    title = f"{book} {chapter}:{verse}".strip()
    text = getattr(event, "text", "") or ""
    return ManualSlide(
        slide_id=f"bible-{title or 'verse'}",
        title=title,
        body=text,
        slide_number=0,
        total_slides=0,
        kind="text",
    )


class QmlAudienceWindow(QQuickView):
    """Full-screen QML projector; same display contract as AudienceWindow."""
    navigate_previous = Signal()
    navigate_next = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)

        from PySide6.QtGui import QColor
        self.setColor(QColor("#0b0d10"))

        self._adapter = QmlSlideAdapter(self)
        # Projector: no overflow banner (the audience must not see
        # diagnostics). The preview host sets this to True.
        self._adapter.setShowDiagnostics(False)

        self._current_slide: Optional[ManualSlide] = None
        self._current_event = None
        self._current_profile: PresentationProfile = PresentationProfile(
            name="default"
        )

        self.setResizeMode(QQuickView.SizeRootObjectToView)
        self.setTitle("OpenVerse — Projector (QML)")

        if not _QML_PATH.exists():
            log.error("QML file missing at %s", _QML_PATH)

        self.rootContext().setContextProperty("slideAdapter", self._adapter)
        self.setSource(QUrl.fromLocalFile(str(_QML_PATH)))


        if self.status() != QQuickView.Status.Ready:
            for err in self.errors():
                log.error("QML load error: %s", err.toString())

    # -- Display contract ----------------------------------------------
    def display_event(self, event, profile: Optional[PresentationProfile] = None) -> None:
        self._current_event = event
        if profile is not None:
            self._current_profile = profile

        slide = _slide_from_bible_event(event)
        self._current_slide = slide
        self._adapter.update(slide, self._current_profile)

    def keyPressEvent(self, event):
        print(f"[QML] key={event.key()}")
        if event.key() == Qt.Key.Key_Escape:
            self.showNormal()
        elif event.key() == Qt.Key.Key_Left:
            self.navigate_previous.emit()
        elif event.key() == Qt.Key.Key_Right:
            self.navigate_next.emit()
        else:
            super().keyPressEvent(event)

    def show_slide(
            self,
            slide: ManualSlide,
            profile: Optional[PresentationProfile] = None,
    ) -> None:
        self._current_slide = slide
        self._current_event = None
        if profile is not None:
            self._current_profile = profile

        from presentation.slide_renderer import get_shared_renderer, REFERENCE_SIZE
        pixmap = get_shared_renderer().render_slide(
            slide, self._current_profile, REFERENCE_SIZE
        )
        self._adapter.update_from_pixmap(pixmap)

    def show_background(self, profile: PresentationProfile) -> None:
        self._current_slide = None
        self._current_event = None
        self._current_profile = profile
        self._adapter.update_background(profile)

    def clear(self) -> None:
        """Clear slide content. The current wallpaper/background persists."""
        self._current_slide = None
        self._current_event = None
        # Preserve the profile — wallpaper should remain visible
        self._adapter.update_background(self._current_profile)

    # -- Escape handling (parity with AudienceWindow) -----------------
    # QML signal bridge — connect root's key-emitted signals to our own

    # In __init__, after setSource and status check:

    # -- Diagnostics ---------------------------------------------------
    @property
    def adapter(self) -> QmlSlideAdapter:
        return self._adapter

    @property
    def qml_status(self) -> str:
        return str(self.status())

    @property
    def qml_errors(self) -> list[str]:
        return [e.toString() for e in self.errors()]

    @property
    def qml_ready(self) -> bool:
        return self.status() == QQuickView.Status.Ready


# -- Sanity check for the coordinator's inspect.signature probe -----
# PresentationCoordinator._show_manual_slide() inspects the signature of
# display.show_slide to decide whether to pass profile. Our signature
# `(slide, profile=None)` yields 2 parameters -> accepts_profile = True.
# If someone later changes this signature to (slide) only, the profile is
# silently dropped. Guard it in code:
import inspect as _inspect
_param_count = len(_inspect.signature(QmlAudienceWindow.show_slide).parameters)
del _inspect
if _param_count < 2:
    raise RuntimeError(
        "QmlAudienceWindow.show_slide must accept (slide, profile=None) "
        "so the PresentationCoordinator passes the profile through."
    )