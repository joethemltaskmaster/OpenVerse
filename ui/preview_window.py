"""Independent operator preview surface.

Resizable. Renders from the SAME ManualSlide + PresentationProfile that the
AudienceWindow uses, but at its own size. It never touches the audience
window's geometry or full-screen state.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from content.models import ManualSlide, PresentationProfile
from presentation.slide_renderer import SlideRenderer


class PreviewWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("OpenVerse — Preview (not live)")
        self.resize(720, 480)

        self._renderer = SlideRenderer(self)
        self._current_slide: ManualSlide | None = None
        self._current_profile: PresentationProfile | None = None

        self._header = QLabel("PREVIEW — not shown to audience")
        self._header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._header.setStyleSheet(
            "background-color: #2b3038; color: #f0d78a;"
            "padding: 6px; font-weight: bold;")

        self._reference = QLabel("")
        self._reference.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._body = QLabel("")
        self._body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._body.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._header)
        layout.addWidget(self._reference)
        layout.addWidget(self._body, stretch=1)

    def show_preview(self, slide: ManualSlide,
                     profile: PresentationProfile) -> None:
        self._current_slide = slide
        self._current_profile = profile
        self.setStyleSheet(f"background-color: {profile.background_color};")
        self._reference.setText(f"Slide {slide.slide_number} of "
                                f"{slide.total_slides} — {slide.title}")
        self._reference.setStyleSheet(
            f"color: {profile.accent_color}; padding: 8px;")
        self._reference.setFont(QFont(profile.font_family, 14))

        if slide.kind in ("image", "pdf_page") and slide.image_path:
            w = max(320, self.width())
            h = max(220, self.height() - 80)
            pm = self._renderer.render_image(slide.image_path, profile, w, h)
            self._body.setPixmap(pm.scaled(
                self._body.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
            return

        self._body.setPixmap(QPixmap())
        self._body.setText(slide.body)
        self._body.setStyleSheet(
            f"color: {profile.foreground_color}; background: transparent;"
            f"line-height: {int(profile.line_leading * 100)}%;")
        self._fit_font(profile)

    def clear_preview(self) -> None:
        self._current_slide = None
        self._reference.clear()
        self._body.clear()
        self._body.setPixmap(QPixmap())

    def resizeEvent(self, evt) -> None:
        super().resizeEvent(evt)
        if self._current_slide and self._current_profile:
            QTimer.singleShot(0, lambda: self.show_preview(
                self._current_slide, self._current_profile))

    def _fit_font(self, profile: PresentationProfile) -> None:
        avail = self._body.contentsRect().size()
        if avail.width() <= 0 or avail.height() <= 0:
            return
        low, high, best = 10, profile.base_point_size, 10
        while low <= high:
            mid = (low + high) // 2
            f = QFont(profile.font_family, mid)
            f.setWeight(QFont.Weight(profile.weight))
            self._body.setFont(f)
            hint = self._body.sizeHint()
            if hint.width() <= avail.width() and hint.height() <= avail.height():
                best = mid
                low = mid + 1
            else:
                high = mid - 1
        f = QFont(profile.font_family, best)
        f.setWeight(QFont.Weight(profile.weight))
        self._body.setFont(f)