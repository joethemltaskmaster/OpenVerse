"""Audience surface: full-screen projector OR embedded live monitor.

Both share the exact same rendering path (``SlideRenderer``). The
``embedded=True`` constructor produces a QWidget suitable for embedding
in the operator window; the default full-screen behaviour produces the
projector window.
"""
from __future__ import annotations

import logging
import os

from PySide6.QtCore import Qt, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect, QLabel, QVBoxLayout, QWidget,
)

from content.models import ManualSlide, PresentationProfile
from presentation.slide_renderer import get_shared_renderer, REFERENCE_SIZE

log = logging.getLogger(__name__)

_LOGO_PATH = r"C:\Users\Joseph\Desktop\OpenVerse\cac_logo.jpg"
_BG_COLOR = "#0b0d10"
_TEXT_COLOR = "#f4f1ea"
_ACCENT_COLOR = "#d8c48a"


class AudienceWindow(QWidget):
    def __init__(self, embedded: bool = False):
        super().__init__()
        self._embedded = embedded
        self._renderer = get_shared_renderer()

        self.setWindowTitle("OpenVerse — Projector" if not embedded
                            else "OpenVerse — Live Monitor")
        self.setStyleSheet(f"background-color: {_BG_COLOR};")
        if not embedded:
            self.setCursor(Qt.CursorShape.BlankCursor)
            self.setAttribute(
                Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._current_slide: ManualSlide | None = None
        self._current_profile = PresentationProfile(name="default")

        self._reference_label = QLabel("")
        self._reference_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._reference_label.setStyleSheet(
            f"color: {_ACCENT_COLOR}; letter-spacing: 6px;"
            "background: transparent;")

        self._body = QLabel("")
        self._body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._body.setStyleSheet(
            f"color: {_TEXT_COLOR}; background: transparent;")

        self._opacity = QGraphicsOpacityEffect(self._body)
        self._opacity.setOpacity(1.0)
        self._body.setGraphicsEffect(self._opacity)
        self._fade = QPropertyAnimation(self._opacity, b"opacity", self)
        self._fade.setDuration(400)
        self._fade.setEasingCurve(QEasingCurve.Type.InOutQuad)

        self._logo = QLabel(self)
        self._logo_visible = False
        if os.path.exists(_LOGO_PATH):
            pm = QPixmap(_LOGO_PATH)
            if not pm.isNull():
                scale_height = 50 if embedded else 73
                self._logo.setPixmap(pm.scaledToHeight(
                    scale_height, Qt.TransformationMode.SmoothTransformation))
                self._logo.setStyleSheet("background: transparent;")
                self._logo_visible = True
        if not self._logo_visible:
            self._logo.hide()

        layout = QVBoxLayout(self)
        margins = (20, 20, 20, 20) if embedded else (80, 120, 80, 120)
        layout.setContentsMargins(*margins)
        layout.addWidget(self._reference_label)
        layout.addWidget(self._body, stretch=1)

    # ---- Public API (called by DisplayGroup) --------------------------
    def display_event(self, event) -> None:
        self.setStyleSheet(f"background-color: {_BG_COLOR};")
        ref = (f"{getattr(event, 'book', '')} "
               f"{getattr(event, 'chapter', '')}:{getattr(event, 'verse', '')}").strip()
        self._reference_label.setText(ref)
        self._reference_label.setStyleSheet(
            f"color: {_ACCENT_COLOR}; letter-spacing: 6px;"
            "background: transparent;")
        self._body.setText(getattr(event, "text", ""))
        self._render_bible()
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

        frame = self._renderer.render_slide(slide, prof, REFERENCE_SIZE)
        self._body.setPixmap(frame.scaled(
            self._body.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ))
        self._fade_in()

    def clear(self) -> None:
        self._fade.stop()
        self._opacity.setOpacity(1.0)
        self._current_slide = None
        self.setStyleSheet(f"background-color: {_BG_COLOR};")
        self._reference_label.clear()
        self._body.clear()
        self._body.setPixmap(QPixmap())

    # ---- Internal -----------------------------------------------------
    def _render_bible(self) -> None:
        # Bible text is not a slide, so we build a temporary ManualSlide
        # and reuse the exact same renderer path.
        temp = ManualSlide(
            slide_id="__bible__",
            title="",
            body=self._body.text(),
            slide_number=0, total_slides=0, kind="text",
        )
        frame = self._renderer.render_slide(
            temp, self._current_profile, REFERENCE_SIZE)
        self._body.setPixmap(frame.scaled(
            self._body.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ))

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
            self.show_slide(self._current_slide, self._current_profile)

    def keyPressEvent(self, evt) -> None:
        if evt.key() == Qt.Key.Key_Escape and not self._embedded:
            self.showNormal()
        else:
            super().keyPressEvent(evt)