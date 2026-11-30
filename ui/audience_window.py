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

from content.models import ManualSlide, PresentationProfile
from presentation.display_manager import move_window_to_screen
from presentation.slide_renderer import SlideRenderer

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
    def __init__(self):
        super().__init__()
        self.setWindowTitle("OpenVerse — Audience")

        # FIX: Restore the black background color for the window
        self.setStyleSheet(f"background-color: {_BG_COLOR};")

        self.setCursor(Qt.CursorShape.BlankCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._current_slide: ManualSlide | None = None
        self._current_profile = PresentationProfile(name="default")
        self._renderer = SlideRenderer(self)

        self._reference_label = QLabel("")
        self._reference_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._reference_label.setStyleSheet(
            f"color: #d8c48a; letter-spacing: 6px; background: transparent;")

        self._body = QLabel("")
        self._body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._body.setWordWrap(True)
        self._body.setStyleSheet("color: #f4f1ea; background: transparent;")

        self._opacity = QGraphicsOpacityEffect(self._body)
        self._opacity.setOpacity(1.0)
        self._body.setGraphicsEffect(self._opacity)
        self._fade = QPropertyAnimation(self._opacity, b"opacity", self)
        self._fade.setDuration(500)
        self._fade.setEasingCurve(QEasingCurve.Type.InOutQuad)

        self._logo = QLabel(self)
        self._logo_visible = False
        if os.path.exists(_LOGO_PATH):
            pm = QPixmap(_LOGO_PATH)
            if not pm.isNull():
                self._logo.setPixmap(pm.scaledToHeight(
                    73, Qt.TransformationMode.SmoothTransformation))
                self._logo.setStyleSheet("background: transparent;")
                self._logo_visible = True
        if not self._logo_visible:
            self._logo.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(80, 120, 80, 120)
        layout.addWidget(self._reference_label)
        layout.addWidget(self._body, stretch=1)

    # ---- Public API ----------------------------------------------------
    def display_event(self, event) -> None:
        # FIX: Ensure Bible playback resets the window to the default black background
        self.setStyleSheet(f"background-color: {_BG_COLOR};")

        reference = f"{getattr(event, 'book', '')} {getattr(event, 'chapter', '')}:{getattr(event, 'verse', '')}".strip()
        self._reference_label.setText(reference)

        # Reset reference label styling in case it was changed by a profile
        self._reference_label.setStyleSheet(
            f"color: {_ACCENT_COLOR}; letter-spacing: 6px; background: transparent;")

        self._body.setText(getattr(event, "text", ""))
        self._apply_bible_fit()
        self._fade_in()

    def show_slide(self, slide: ManualSlide,
                   profile: PresentationProfile | None = None) -> None:
        self._current_slide = slide
        if profile is not None:
            self._current_profile = profile
        prof = self._current_profile

        self.setStyleSheet(f"background-color: {prof.background_color};")
        self._reference_label.setText(slide.title or "")
        self._reference_label.setStyleSheet(
            f"color: {prof.accent_color}; letter-spacing: 6px;"
            "background: transparent;")

        if slide.kind == "image" or slide.kind == "pdf_page":
            self._render_image_slide(slide, prof)
            return

        self._render_text_slide(slide, prof)

    def clear(self) -> None:
        self._fade.stop()
        self._opacity.setOpacity(1.0)
        self._current_slide = None

        # FIX: Reset the background to black when clearing the screen
        self.setStyleSheet(f"background-color: {_BG_COLOR};")
        self._reference_label.clear()
        self._body.clear()
        self._body.setPixmap(QPixmap())  # type: ignore[arg-type]

    def content_area_size(self) -> tuple[int, int]:
        r = self._body.contentsRect()
        if r.width() > 0 and r.height() > 0:
            return r.width(), r.height()
        screen = self.screen() or QGuiApplication.primaryScreen()
        g = screen.geometry() if screen else None
        if g is None:
            return 1200, 600
        return max(320, g.width() - 160), max(220, g.height() - 280)

    def place_on_screen(self, index: int) -> bool:
        return move_window_to_screen(self, index)

    # ---- Rendering -----------------------------------------------------
    def _render_text_slide(self, slide: ManualSlide,
                           prof: PresentationProfile) -> None:
        self._body.setPixmap(QPixmap())
        self._body.setText(slide.body)

        low, high = 12, max(prof.base_point_size, 200)
        best = low
        avail = self._body.contentsRect().size()
        while low <= high:
            mid = (low + high) // 2
            f = QFont(prof.font_family, mid)
            f.setWeight(QFont.Weight(prof.weight))
            self._body.setFont(f)
            # Measure using the actual laid-out size.
            needed = self._body.sizeHint()
            if (needed.width() <= avail.width()
                    and needed.height() <= avail.height()):
                best = mid
                low = mid + 1
            else:
                high = mid - 1
        f = QFont(prof.font_family, best)
        f.setWeight(QFont.Weight(prof.weight))
        self._body.setFont(f)
        self._body.setStyleSheet(
            f"color: {prof.foreground_color}; background: transparent;"
            f"line-height: {int(prof.line_leading * 100)}%;")
        self._reference_label.setFont(QFont(prof.font_family,
                                            max(12, best // 3)))
        self._fade_in()

    def _render_image_slide(self, slide: ManualSlide,
                            prof: PresentationProfile) -> None:
        if not slide.image_path:
            self._body.setText("[image slide: no source]")
            return
        w, h = self.content_area_size()
        pm = self._renderer.render_image(slide.image_path, prof, w, h)
        self._body.setPixmap(pm)
        self._fade_in()

    def _apply_bible_fit(self) -> None:
        avail = self._body.contentsRect().size()
        if avail.width() <= 0 or avail.height() <= 0:
            QTimer.singleShot(50, self._apply_bible_fit)
            return
        text = self._body.text()
        if not text:
            return
        low, high, best = 16, 180, 16
        while low <= high:
            mid = (low + high) // 2
            f = QFont("Georgia", mid)
            self._body.setFont(f)
            hint = self._body.sizeHint()
            if hint.width() <= avail.width() and hint.height() <= avail.height():
                best = mid
                low = mid + 1
            else:
                high = mid - 1
        self._body.setFont(QFont("Georgia", best))
        self._reference_label.setFont(QFont("Georgia", max(14, best // 3)))

    def _fade_in(self) -> None:
        self._fade.stop()
        self._opacity.setOpacity(0.0)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()

    def resizeEvent(self, evt) -> None:
        super().resizeEvent(evt)
        if self._logo_visible and self._logo.pixmap() is not None:
            self._logo.adjustSize()
            self._logo.move(18, 18)
        if self._current_slide is not None:
            QTimer.singleShot(0, lambda: self.show_slide(
                self._current_slide, self._current_profile))

    def keyPressEvent(self, evt) -> None:
        if evt.key() == Qt.Key.Key_Escape:
            self.showNormal()
        else:
            super().keyPressEvent(evt)