
"""
ui/audience_window.py

Fullscreen scripture and manual-content display.
Auto-shrinks text to fit the available screen space.
Uses screen 2 when attached, otherwise the primary screen.
"""

from __future__ import annotations

import logging
import os

from PySide6.QtCore import (
    Qt,
    QTimer,
    QPropertyAnimation,
    QEasingCurve,
)
from PySide6.QtGui import (
    QFont,
    QFontMetrics,
    QGuiApplication,
    QPixmap,
    QColor,
    QPainter,
)
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QWidget,
)

log = logging.getLogger(__name__)

_FONT_FAMILY = "Georgia"
_TEXT_COLOR = "#f4f1ea"
_ACCENT_COLOR = "#d8c48a"
_BG_COLOR = "#0b0d10"

_MIN_POINT = 16
_MAX_POINT = 180

_LOGO_PATH = r"C:\Users\Joseph\Desktop\OpenVerse\cac_logo.jpg"

class _TimingDot(QWidget):
    """Small indicator showing the source of the timing information."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self._color = QColor("#8a9099")
        self.setFixedSize(9, 9)

    def set_timing_source(self, src: str) -> None:
        if src == "real":
            self._color = QColor("#6fbf73")
        elif src == "estimated":
            self._color = QColor("#d8a34e")
        else:
            self._color = QColor("#8a9099")

        self.update()

    def paintEvent(self, _evt) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(self._color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(0, 0, 9, 9)
        painter.end()

class AudienceWindow(QWidget):
    """
    Audience-facing fullscreen display.

    Bible playback:
        display_event(event)

    Manual presentation:
        show_slide(slide)

    Clear audience display:
        clear()

    Window visibility:
        show()
    """

    def __init__(self):
        super().__init__()

        self.setWindowTitle("OpenVerse — Audience")
        self.setStyleSheet(f"background-color: {_BG_COLOR};")
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.setAttribute(
            Qt.WidgetAttribute.WA_ShowWithoutActivating,
            True,
        )

        self._current_event = None
        self._current_slide = None

        # --------------------------------------------------
        # Scripture reference
        # --------------------------------------------------

        self._reference_label = QLabel("")
        self._reference_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._reference_label.setStyleSheet(
            f"color: {_ACCENT_COLOR}; letter-spacing: 6px;"
            "background: transparent;"
        )
        self._reference_label.setWordWrap(True)

        # --------------------------------------------------
        # Main display text
        # --------------------------------------------------

        self._verse_label = QLabel("")
        self._verse_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._verse_label.setWordWrap(True)
        self._verse_label.setStyleSheet(
            f"color: {_TEXT_COLOR}; background: transparent;"
        )

        # --------------------------------------------------
        # Fade animation
        # --------------------------------------------------

        self._opacity = QGraphicsOpacityEffect(self._verse_label)
        self._opacity.setOpacity(1.0)
        self._verse_label.setGraphicsEffect(self._opacity)

        self._fade = QPropertyAnimation(
            self._opacity,
            b"opacity",
            self,
        )
        self._fade.setDuration(600)
        self._fade.setEasingCurve(QEasingCurve.Type.InOutQuad)

        # --------------------------------------------------
        # Logo
        # --------------------------------------------------

        self._logo = QLabel(self)
        self._logo_visible = False

        if os.path.exists(_LOGO_PATH):
            pixmap = QPixmap(_LOGO_PATH)

            if not pixmap.isNull():
                self._logo.setPixmap(
                    pixmap.scaledToHeight(
                        73,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                self._logo.setStyleSheet("background: transparent;")
                self._logo_visible = True

        if not self._logo_visible:
            self._logo.hide()

        # --------------------------------------------------
        # Timing indicator
        # --------------------------------------------------

        self._dot = _TimingDot(self)
        self._dot.setStyleSheet("background: transparent;")

        # --------------------------------------------------
        # Layout
        # --------------------------------------------------

        layout = QVBoxLayout(self)
        layout.setContentsMargins(80, 120, 80, 120)

        layout.addWidget(self._reference_label)
        layout.addSpacing(40)
        layout.addWidget(self._verse_label, stretch=1)

        # Position the window on the intended display.
        self._show_on_target_screen()

    # ======================================================
    # SCREEN MANAGEMENT
    # ======================================================

    def _show_on_target_screen(self) -> None:
        screens = QGuiApplication.screens()

        if not screens:
            log.warning("No available display screen was detected.")
            return

        target = screens[1] if len(screens) >= 2 else screens[0]

        self.setGeometry(target.geometry())
        self.showFullScreen()

    # ======================================================
    # BIBLE SCRIPTURE DISPLAY
    # ======================================================

    def display_event(self, event) -> None:
        """
        Render a Bible VerseEvent received from PlaybackController.

        IMPORTANT:
        Register this method with controller.add_on_show().
        Do not register QWidget.show() as the event callback.
        """

        self._current_event = event
        self._current_slide = None

        # Resolve the reference from the event.
        book = getattr(event, "book", "")
        chapter = getattr(event, "chapter", "")
        verse = getattr(event, "verse", "")

        reference = f"{book} {chapter}:{verse}".strip()

        # Resolve verse text.
        text = getattr(event, "text", None)

        if text is None:
            text = getattr(event, "body", "")

        self._reference_label.setText(reference)
        self._verse_label.setText(str(text))

        # Timing source may be real, estimated, or unspecified.
        timing_source = getattr(event, "timing_source", "")
        self._dot.set_timing_source(timing_source)

        self._apply_fit()
        self._fade_in()

    # ======================================================
    # MANUAL CONTENT DISPLAY
    # ======================================================

    def show_slide(self, slide) -> None:
        """
        Render a manually selected presentation slide.

        Expected slide attributes:
            title
            body
        """

        self._current_event = None
        self._current_slide = slide

        self._reference_label.setText(
            str(getattr(slide, "title", ""))
        )

        self._verse_label.setText(
            str(getattr(slide, "body", ""))
        )

        self._dot.set_timing_source("")

        self._apply_fit()
        self._fade_in()

    # ======================================================
    # ANIMATION
    # ======================================================

    def _fade_in(self) -> None:
        self._fade.stop()

        self._opacity.setOpacity(0.0)

        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)

        self._fade.start()

    # ======================================================
    # CLEAR DISPLAY
    # ======================================================

    def clear(self) -> None:
        """Clear the audience screen without modifying playback queues."""

        self._fade.stop()
        self._opacity.setOpacity(1.0)

        self._current_event = None
        self._current_slide = None

        self._reference_label.clear()
        self._verse_label.clear()

        self._dot.set_timing_source("")

    # ======================================================
    # FONT FITTING
    # ======================================================

    def _apply_fit(self) -> None:

        text = self._verse_label.text()

        if not text:
            return

        available = self._verse_label.contentsRect().size()

        if available.width() <= 0 or available.height() <= 0:
            QTimer.singleShot(50, self._apply_fit)
            return

        low = _MIN_POINT
        high = _MAX_POINT
        best = _MIN_POINT

        while low <= high:

            middle = (low + high) // 2

            if self._fits(text, middle, available):
                best = middle
                low = middle + 1
            else:
                high = middle - 1

        self._verse_label.setFont(
            QFont(_FONT_FAMILY, best)
        )

        self._reference_label.setFont(
            QFont(
                _FONT_FAMILY,
                max(14, int(best * 0.4))
            )
        )

        if not self._fits(text, best, available):
            log.warning(
                "Content still exceeds available screen space. "
                "Consider splitting this slide into smaller sections."
            )

    def _fits(self, text: str, point: int, available) -> bool:
        font = QFont(_FONT_FAMILY, point)
        metrics = QFontMetrics(font)

        bounds = metrics.boundingRect(
            0,
            0,
            available.width(),
            available.height(),
            Qt.TextFlag.TextWordWrap
            | Qt.AlignmentFlag.AlignCenter,
            text,
        )

        return (
            bounds.height() <= available.height()
            and bounds.width() <= available.width()
        )

    # ======================================================
    # RESIZE HANDLING
    # ======================================================

    def resizeEvent(self, evt) -> None:
        super().resizeEvent(evt)
        self._dot.move(self.width() - 30, 18)
        if self._logo_visible and self._logo.pixmap() is not None:
            self._logo.setFixedSize(self._logo.pixmap().width(),
                                    self._logo.pixmap().height())
            self._logo.move(18, 18)
        if self._current_event is not None:
            self._apply_fit()

    # ======================================================
    # KEYBOARD HANDLING
    # ======================================================

    def keyPressEvent(self, evt) -> None:
        if evt.key() == Qt.Key.Key_Escape:
            self.showNormal()
        else:
            super().keyPressEvent(evt)