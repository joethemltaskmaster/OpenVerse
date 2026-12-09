"""Full-bleed audience output and embedded live monitor.

The renderer paints to the actual body viewport size. The widget itself adds
no presentation margins; all content margins belong to PresentationProfile
and SlideRenderer, so projector output can occupy the complete screen.
"""
from __future__ import annotations

import logging
import os

from PySide6.QtCore import Qt, QPropertyAnimation, QEasingCurve, QTimer
from PySide6.QtGui import QColor, QPalette, QPixmap
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QLabel,
    QVBoxLayout,
    QWidget,
    QFrame,
)

from content.models import ManualSlide, PresentationProfile
from presentation.qml_adapter import REFERENCE_SIZE
from presentation.slide_renderer import get_shared_renderer

log = logging.getLogger(__name__)

_LOGO_PATH = r"C:\Users\Joseph\Desktop\OpenVerse\cac_logo.jpg"
_BG_COLOR = "#0b0d10"


class AudienceWindow(QWidget):
    def __init__(self, embedded: bool = False):
        super().__init__()
        self._embedded = embedded
        self._renderer = get_shared_renderer()

        self.setObjectName("AudienceWindow")
        self.setWindowTitle(
            "OpenVerse — Live Monitor" if embedded else "OpenVerse — Projector"
        )
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self._set_background(_BG_COLOR)

        if not embedded:
            # Explicitly remove the native frame from the audience surface.
            self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
            self.setCursor(Qt.CursorShape.BlankCursor)
            self.setAttribute(
                Qt.WidgetAttribute.WA_ShowWithoutActivating, True
            )

        self._current_slide: ManualSlide | None = None
        self._current_event = None
        self._current_profile = PresentationProfile(name="default")

        self._reference_label = QLabel("")
        self._reference_label.setFrameShape(QFrame.Shape.NoFrame)
        self._reference_label.setContentsMargins(0, 0, 0, 0)
        self._reference_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._reference_label.setStyleSheet("background: transparent; color: #d8c48a;")

        self._body = QLabel("")
        self._body.setObjectName("AudienceCanvas")
        self._body.setFrameShape(QFrame.Shape.NoFrame)
        self._body.setContentsMargins(0, 0, 0, 0)
        self._body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._body.setStyleSheet("background: transparent; border: 0; padding: 0; margin: 0;")
        self._body.setScaledContents(False)

        self._opacity = QGraphicsOpacityEffect(self._body)
        self._opacity.setOpacity(1.0)
        self._body.setGraphicsEffect(self._opacity)
        self._fade = QPropertyAnimation(self._opacity, b"opacity", self)
        self._fade.setDuration(400)
        self._fade.setEasingCurve(QEasingCurve.Type.InOutQuad)

        self._logo = QLabel(self)
        self._logo_visible = False
        if os.path.exists(_LOGO_PATH):
            logo_pixmap = QPixmap(_LOGO_PATH)
            if not logo_pixmap.isNull():
                scale_height = 50 if embedded else 73
                self._logo.setPixmap(
                    logo_pixmap.scaledToHeight(
                        scale_height,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                self._logo.setStyleSheet("background: transparent; border: 0;")
                self._logo_visible = True
        if not self._logo_visible:
            self._logo.hide()

        layout = QVBoxLayout(self)
        # Critical: no 80/120 px projector inset. Profile margins are handled
        # inside SlideRenderer, not by the outer audience window.
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._reference_label)
        layout.addWidget(self._body, stretch=1)

    def _set_background(self, color: str) -> None:
        self.setStyleSheet(
            f"QWidget#AudienceWindow {{ background-color: {color}; border: 0; }}"
            "QLabel#AudienceCanvas { background: transparent; border: 0; padding: 0; margin: 0; }"
        )
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(color))
        self.setPalette(palette)

    # ---- Public API -------------------------------------------------
    def display_event(
        self,
        event,
        profile: PresentationProfile | None = None,
    ) -> None:
        """Display a Bible event using the supplied shared presentation profile.

        DisplayGroup calls both display_event(event, profile) and
        show_slide(slide, profile). Accepting the optional profile here keeps
        the Bible and manual-slide display contracts consistent and allows
        the application's global wallpaper/background to apply to Bible text.
        """
        self._current_event = event
        self._current_slide = None
        if profile is not None:
            self._current_profile = profile
        self._set_background(self._current_profile.background_color)

        ref = (
            f"{getattr(event, 'book', '')} "
            f"{getattr(event, 'chapter', '')}:{getattr(event, 'verse', '')}"
        ).strip()
        self._reference_label.setText(ref)
        self._reference_label.setStyleSheet(
            f"color: {self._current_profile.accent_color};"
            "background: transparent; border: 0;"
        )
        self._render_current_content()
        self._fade_in()

    def show_background(self, profile: PresentationProfile) -> None:
        """Display just the wallpaper / background colour, with no slide.

        Called by DisplayGroup when:
          - a wallpaper is selected and no content is currently showing, or
          - the initial background is rendered at startup, or
          - the presentation is cleared but the wallpaper should persist.
        """
        self._current_slide = None
        self._current_event = None
        self._current_profile = profile
        self._render_background_frame(profile)
        self._fade_in()

    def _render_background_frame(self, profile: PresentationProfile) -> None:
        """Instant background paint (no fade). Used by clear() and resizeEvent."""
        self.setStyleSheet(f"background-color: {profile.background_color};")
        self._reference_label.clear()
        renderer = get_shared_renderer()
        frame = renderer.render_background(profile, REFERENCE_SIZE)
        self._body.setPixmap(frame.scaled(
            self._body.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ))

    def show_slide(self, slide: ManualSlide,
                   profile: PresentationProfile | None = None) -> None:
        self._current_slide = slide
        if profile is not None:
            self._current_profile = profile
        prof = self._current_profile

        self.setStyleSheet(f"background-color: {prof.background_color};")

        if slide.kind in ("image", "pdf_page") and slide.image_path:
            # Image slides: pixmap is just the image; title stays in the label
            self._reference_label.setText(slide.title or "")
            self._reference_label.setStyleSheet(
                f"color: {prof.accent_color}; letter-spacing: 6px;"
                "background: transparent;"
            )
            self._render_image_slide(slide, prof)
        else:
            # Text slides: title is drawn into the pixmap; keep label empty
            self._reference_label.setText("")
            self._render_text_slide(slide, prof)

    def _render_text_slide(self, slide: ManualSlide,
                           prof: PresentationProfile) -> None:
        self._body.setText("")
        renderer = get_shared_renderer()
        frame = renderer.render_slide(slide, prof, REFERENCE_SIZE)
        self._body.setPixmap(frame.scaled(
            self._body.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ))
        self._fade_in()

    def clear(self) -> None:
        """Clear slide content. The current wallpaper/background persists."""
        self._fade.stop()
        self._opacity.setOpacity(1.0)
        self._current_slide = None
        self._current_event = None
        # Do NOT reset _current_profile — the wallpaper/background should survive
        self._render_background_frame(self._current_profile)

    # ---- Rendering --------------------------------------------------
    def _render_current_content(self) -> None:
        viewport = self._body.contentsRect().size()
        if viewport.width() <= 0 or viewport.height() <= 0:
            return

        # Render exactly to the viewport's physical pixel dimensions. This
        # avoids KeepAspectRatio letterboxing and prevents a thin exposed edge
        # when the available widget size is not exactly 16:9.
        dpr = max(1.0, float(self._body.devicePixelRatioF()))
        pixel_size = (
            max(1, round(viewport.width() * dpr)),
            max(1, round(viewport.height() * dpr)),
        )

        if self._current_slide is not None:
            frame = self._renderer.render_slide(
                self._current_slide, self._current_profile, pixel_size
            )
        elif self._current_event is not None:
            event = self._current_event
            temp_slide = ManualSlide(
                slide_id=(
                    f"__bible__:{getattr(event, 'book', '')}:"
                    f"{getattr(event, 'chapter', '')}:"
                    f"{getattr(event, 'verse', '')}"
                ),
                title="",
                body=getattr(event, "text", ""),
                slide_number=0,
                total_slides=0,
                kind="text",
            )
            frame = self._renderer.render_slide(
                temp_slide, self._current_profile, pixel_size
            )
        else:
            self._body.clear()
            self._body.setPixmap(QPixmap())
            return

        # Copy before changing DPR: the shared renderer may return a cached
        # pixmap used by another display surface.
        frame = frame.copy()
        frame.setDevicePixelRatio(dpr)
        self._body.setPixmap(frame)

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
                self._current_slide, self._current_profile
            ))
        elif self._current_event is not None:
            QTimer.singleShot(0, lambda: self.display_event(
                self._current_event, self._current_profile
            ))
        else:
            # No content — re-render background at new size
            QTimer.singleShot(0, lambda: self._render_background_frame(
                self._current_profile
            ))

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and not self._embedded:
            self.showNormal()
        else:
            super().keyPressEvent(event)
