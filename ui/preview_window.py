"""Operator Preview surface: scaled view of the actual projector composition."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from content.models import ManualSlide, PresentationProfile
from presentation.slide_renderer import get_shared_renderer, REFERENCE_SIZE


class PreviewWindow(QWidget):
    def __init__(self):
        super().__init__()
        self._renderer = get_shared_renderer()
        self._current_slide: ManualSlide | None = None
        self._current_profile: PresentationProfile | None = None

        self._header = QLabel("PREVIEW — NOT YET PROJECTED")
        self._header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._header.setStyleSheet(
            "background-color: #3d2f12; color: #f0d78a;"
            "padding: 6px; font-weight: bold;")

        self._reference = QLabel("")
        self._reference.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._reference.setStyleSheet(
            "background-color: #0b0d10; color: #d8c48a; padding: 6px;")

        self._warning = QLabel("")
        self._warning.setWordWrap(True)
        self._warning.setStyleSheet("background: #7a2e16; color: white; padding: 5px;")
        self._warning.hide()

        self._body = QLabel("")
        self._body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._body.setStyleSheet("background-color: #0b0d10;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._header)
        layout.addWidget(self._reference)
        layout.addWidget(self._warning)
        layout.addWidget(self._body, stretch=1)

    def show_preview(self, slide: ManualSlide,
                     profile: PresentationProfile) -> None:
        self._current_slide = slide
        self._current_profile = profile
        self.setStyleSheet(f"background-color: {profile.background_color};")

        # Title for text slides is inside the pixmap; show only the counter.
        # Image/pdf slides keep the title in the reference label.
        if slide.kind == "text":
            self._reference.setText(
                f"Slide {slide.slide_number} of {slide.total_slides}"
            )
        else:
            self._reference.setText(
                f"Slide {slide.slide_number} of {slide.total_slides}"
                + (f" — {slide.title}" if slide.title else "")
            )
        self._reference.setStyleSheet(
            f"background-color: {profile.background_color};"
            f"color: {profile.accent_color}; padding: 6px;")

        frame, result = self._renderer.render_slide_with_diagnostics(
            slide, profile, REFERENCE_SIZE
        )
        if result is not None and not result.fits:
            self._warning.setText(result.warning or "Text does not fit the available body area.")
            self._warning.show()
        else:
            self._warning.clear()
            self._warning.hide()
        self._body.setPixmap(frame.scaled(
            self._body.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ))

    def clear_preview(self) -> None:
        self._current_slide = None
        self._warning.clear()
        self._warning.hide()
        self._reference.clear()
        self._body.clear()
        self._body.setPixmap(QPixmap())

    def resizeEvent(self, evt) -> None:
        super().resizeEvent(evt)
        if self._current_slide is not None and self._current_profile is not None:
            self.show_preview(self._current_slide, self._current_profile)
        elif self._current_profile is not None:
            self.show_background(self._current_profile)

    def show_background(self, profile: PresentationProfile) -> None:
        """Show wallpaper/background only, no slide. Used when the draft is
        empty but a wallpaper is configured, so preview mirrors the projector."""
        self._current_slide = None
        self._current_profile = profile
        self.setStyleSheet(f"background-color: {profile.background_color};")
        self._reference.clear()
        self._warning.clear()
        self._warning.hide()
        renderer = get_shared_renderer()
        frame = renderer.render_background(profile, REFERENCE_SIZE)
        self._body.setPixmap(frame.scaled(
            self._body.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ))