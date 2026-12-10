"""QObject bridge exposing OpenVerse ManualSlide + PresentationProfile to QML.

Read-only properties. Python pushes updates by calling ``update(slide, profile)``;
QML binds to the properties and reacts to ``changed``.

No playback, navigation, approval or content-building logic. Reads only:
    content.models.ManualSlide
    content.models.PresentationProfile

Fitting is delegated to ``LayoutEngine`` — the same authority
``SlideRenderer`` uses. Do NOT re-implement the fitting algorithm here.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from content.models import ManualSlide, PresentationProfile
from presentation.layout_engine import LayoutEngine

import base64
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QPixmap


REFERENCE_WIDTH = 1920
REFERENCE_HEIGHT = 1080
REFERENCE_SIZE = (REFERENCE_WIDTH, REFERENCE_HEIGHT)

_ALIGN = {
    "left": 0x0001,
    "right": 0x0002,
    "center": 0x0004,
}


def _align_int(s: str) -> int:
    return _ALIGN.get((s or "").lower(), 0x0004)


def _to_url(path: Optional[str]) -> str:
    if not path:
        return ""
    p = Path(path)
    if not p.is_absolute():
        p = p.resolve()
    return QUrl.fromLocalFile(str(p)).toString()


def _fit_via_layout_engine(slide: ManualSlide, profile: PresentationProfile) -> tuple[int, bool, str]:
    """Return (fitted_pt, fits, warning) from LayoutEngine.

    Identical fitting path to the QWidget renderer. On any exception,
    fall back to base_point_size and mark as fitting (so QML renders
    something rather than blank).
    """
    try:
        result = LayoutEngine(profile).calculate(
            slide.body or "",
            REFERENCE_SIZE,
            tuple(slide.blocks or ()),
        )
        pt = result.font.pointSize()
        if pt <= 0:
            pt = int(round(result.font.pointSizeF()))
        if pt <= 0:
            pt = profile.base_point_size
        fits = bool(getattr(result, "fits", True))
        warning = str(getattr(result, "warning", "") or "")
        return pt, fits, warning
    except Exception:
        return max(profile.base_point_size, profile.min_font_point_size), True, ""


class QmlSlideAdapter(QObject):
    changed = Signal()
    cleared = Signal()

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._slide: Optional[ManualSlide] = None
        self._profile: Optional[PresentationProfile] = None
        self._effective_pt: int = 48
        self._fits: bool = True
        self._warning: str = ""
        self._show_diagnostics: bool = True
        self._paragraphs: list[dict] = []
        self._pixmap: Optional[QPixmap] = None

    # -- Slots ---------------------------------------------------------
    @Slot(object, object)
    def update(self, slide, profile) -> None:
        if not isinstance(slide, ManualSlide):
            return
        self._slide = slide
        self._profile = (
            profile if isinstance(profile, PresentationProfile)
            else PresentationProfile(name="default")
        )
        self._effective_pt, self._fits, self._warning = _fit_via_layout_engine(
            slide, self._profile
        )
        self._paragraphs = self._build_paragraphs()
        self.changed.emit()

    # New method — place after update():
    def update_from_pixmap(self, pixmap: QPixmap) -> None:
        """Display a pre-rendered pixmap (from SlideRenderer).

        Used by the pixmap bridge so QML renders the exact same composition
        as the QWidget Preview and Live Monitor. Clears the text-based
        properties since the pixmap contains everything (background, wallpaper,
        title, body).
        """
        self._pixmap = pixmap if (pixmap is not None and not pixmap.isNull()) else None
        self._slide = None
        self._profile = None
        self._effective_pt = 48
        self._fits = True
        self._warning = ""
        self._paragraphs = []
        self.changed.emit()

    @Slot()
    def clear(self) -> None:
        self._slide = None
        self._profile = None
        self._pixmap = None
        self._effective_pt = 48
        self._fits = True
        self._warning = ""
        self._paragraphs = []
        self.changed.emit()
        self.cleared.emit()

    # Replace update_background() — add self._pixmap = None:
    @Slot(object)
    def update_background(self, profile) -> None:
        self._slide = None
        self._pixmap = None
        self._profile = (
            profile if isinstance(profile, PresentationProfile)
            else PresentationProfile(name="default")
        )
        self._effective_pt = 48
        self._fits = True
        self._warning = ""
        self._paragraphs = []
        self.changed.emit()

    @Slot(bool)
    def setShowDiagnostics(self, enabled: bool) -> None:
        if self._show_diagnostics != enabled:
            self._show_diagnostics = enabled
            self.changed.emit()

    # Add new property, near other slide properties:
    @Property(str, notify=changed)
    def slideImage(self) -> str:
        """Base64 data URL of the pre-rendered pixmap (empty if none)."""
        if self._pixmap is None or self._pixmap.isNull():
            return ""
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        self._pixmap.save(buf, "PNG")
        buf.close()
        b64 = base64.b64encode(bytes(ba)).decode("ascii")
        return f"data:image/png;base64,{b64}"

    # -- Slide properties ---------------------------------------------
    @Property(bool, notify=changed)
    def hasSlide(self) -> bool:
        return self._slide is not None or self._pixmap is not None

    @Property(str, notify=changed)
    def title(self) -> str:
        return self._slide.title if self._slide else ""

    @Property(str, notify=changed)
    def body(self) -> str:
        return self._slide.body if self._slide else ""

    @Property(int, notify=changed)
    def slideNumber(self) -> int:
        return self._slide.slide_number if self._slide else 0

    @Property(int, notify=changed)
    def totalSlides(self) -> int:
        return self._slide.total_slides if self._slide else 0

    # @Property(str, notify=changed)
    # def kind(self) -> str:
    #    return self._slide.kind if self._slide else "text"

    @Property(str, notify=changed)
    def imagePath(self) -> str:
        return _to_url(self._slide.image_path if self._slide else None)

    @Property(list, notify=changed)
    def paragraphs(self) -> list:
        return self._paragraphs

    # -- Profile properties -------------------------------------------
    @Property(str, notify=changed)
    def fontFamily(self) -> str:
        return self._profile.font_family if self._profile else "Georgia"

    @Property(int, notify=changed)
    def fontWeight(self) -> int:
        return self._profile.weight if self._profile else 400

    @Property(float, notify=changed)
    def effectivePixelSize(self) -> float:
        return self._effective_pt * 4.0 / 3.0

    @Property(int, notify=changed)
    def horizontalAlignment(self) -> int:
        return _align_int(self._profile.alignment if self._profile else "center")

    @Property(str, notify=changed)
    def verticalAlignment(self) -> str:
        return self._profile.vertical_alignment if self._profile else "top"

    @Property(float, notify=changed)
    def lineLeading(self) -> float:
        return self._profile.line_leading if self._profile else 1.0

    @Property(str, notify=changed)
    def backgroundColor(self) -> str:
        return self._profile.background_color if self._profile else "#0b0d10"

    @Property(str, notify=changed)
    def backgroundImage(self) -> str:
        return _to_url(self._profile.background_image if self._profile else None)

    @Property(str, notify=changed)
    def backgroundFit(self) -> str:
        return self._profile.background_fit if self._profile else "cover"

    @Property(float, notify=changed)
    def backgroundOverlayOpacity(self) -> float:
        return (
            self._profile.background_overlay_opacity / 100.0
            if self._profile else 0.0
        )

    @Property(str, notify=changed)
    def foregroundColor(self) -> str:
        return self._profile.foreground_color if self._profile else "#f4f1ea"

    @Property(str, notify=changed)
    def accentColor(self) -> str:
        return self._profile.accent_color if self._profile else "#d8c48a"

    @Property(str, notify=changed)
    def imageFit(self) -> str:
        return self._profile.image_fit if self._profile else "contain"

    @Property(float, notify=changed)
    def bodyXFraction(self) -> float:
        return self._profile.body_x_fraction if self._profile else 0.0

    @Property(float, notify=changed)
    def bodyYFraction(self) -> float:
        return self._profile.body_y_fraction if self._profile else 0.0

    @Property(float, notify=changed)
    def bodyWidthFraction(self) -> float:
        return self._profile.body_width_fraction if self._profile else 1.0

    @Property(float, notify=changed)
    def bodyHeightFraction(self) -> float:
        return self._profile.body_height_fraction if self._profile else 1.0

    @Property(int, notify=changed)
    def marginTop(self) -> int:
        return self._profile.margin_top if self._profile else 0

    @Property(int, notify=changed)
    def marginBottom(self) -> int:
        return self._profile.margin_bottom if self._profile else 0

    @Property(int, notify=changed)
    def marginLeft(self) -> int:
        return self._profile.margin_left if self._profile else 0

    @Property(int, notify=changed)
    def marginRight(self) -> int:
        return self._profile.margin_right if self._profile else 0

    @Property(bool, notify=changed)
    def wordWrap(self) -> bool:
        return self._profile.word_wrap if self._profile else True

    @Property(bool, notify=changed)
    def breakLongWords(self) -> bool:
        return self._profile.break_long_words if self._profile else False

    # -- Diagnostics --------------------------------------------------
    @Property(bool, notify=changed)
    def fits(self) -> bool:
        return self._fits

    @Property(str, notify=changed)
    def warning(self) -> str:
        return self._warning

    @Property(bool, notify=changed)
    def showDiagnostics(self) -> bool:
        return self._show_diagnostics

    @Property(bool, notify=changed)
    def hasBackground(self) -> bool:
        return bool(self._profile and self._profile.background_image)

    # -- Internal ------------------------------------------------------
    def _build_paragraphs(self) -> list[dict]:
        """Split body into paragraphs with stanza/paragraph spacing above each.

        The kind attribution mirrors the LayoutEngine contract: it receives
        `slide.blocks` and uses each block's `kind` to decide spacing, so
        the adapter exposes the same decision to QML.
        """
        if self._slide is None or self._profile is None:
            return []
        raw = (self._slide.body or "").split("\n\n")
        kinds: list[str] = []
        for block in (self._slide.blocks or ()):
            k = getattr(block, "kind", "paragraph")
            kinds.append(
                "stanza" if k == "stanza"
                else "heading" if k == "heading"
                else "paragraph"
            )
        while len(kinds) < len(raw):
            kinds.append("paragraph")

        out: list[dict] = []
        first = True
        for idx, text in enumerate(raw):
            if not text.strip():
                continue
            kind = kinds[idx] if idx < len(kinds) else "paragraph"
            spacing = 0
            if not first:
                spacing = (
                    self._profile.stanza_spacing if kind == "stanza"
                    else self._profile.paragraph_spacing
                )
            out.append({
                "text": text,
                "kind": kind,
                "spacingAbove": spacing,
            })
            first = False
        return out