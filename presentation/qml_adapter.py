"""QObject bridge exposing OpenVerse ManualSlide + PresentationProfile to QML.

Read-only properties. Python pushes updates by calling ``update(slide, profile)``;
QML binds to the properties and reacts to ``changed``.

No playback, navigation, approval or content-building logic. Reads only:
    content.models.ManualSlide
    content.models.PresentationProfile
    content.models.SourceBlock   (only .kind for stanza/paragraph spacing)
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import (
    QFont, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument,
)

from content.models import ManualSlide, PresentationProfile, SourceBlock


REFERENCE_WIDTH = 1920
REFERENCE_HEIGHT = 1080

# QML expects horizontalAlignment as Qt.AlignmentFlag integer values
_ALIGN = {
    "left": 0x0001,   # Qt.AlignLeft
    "right": 0x0002,  # Qt.AlignRight
    "center": 0x0004, # Qt.AlignHCenter
}


def _align_int(s: str) -> int:
    return _ALIGN.get((s or "").lower(), 0x0004)


def _block_kinds(slide: ManualSlide, paragraphs: list[str]) -> list[str]:
    kinds: list[str] = []
    for block in slide.blocks or ():
        if not isinstance(block, SourceBlock):
            kinds.append("paragraph")
        elif block.kind == "stanza":
            kinds.append("stanza")
        elif block.kind == "heading":
            kinds.append("heading")
        else:
            kinds.append("paragraph")
    while len(kinds) < len(paragraphs):
        kinds.append("paragraph")
    return kinds


def _doc_for_fit(
    slide: ManualSlide,
    profile: PresentationProfile,
    pt_size: int,
    body_w: int,
) -> QTextDocument:
    """Build a QTextDocument at (pt_size, body_w) to measure rendering height.

    Mirrors presentation.slide_renderer._build_doc as reconstructed from
    the earlier conversation. If slide_renderer.py diverges, align this.
    """
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setTextWidth(body_w)
    font = QFont(profile.font_family, pt_size)
    font.setWeight(QFont.Weight(profile.weight))
    doc.setDefaultFont(font)

    paragraphs = (slide.body or "").split("\n\n")
    kinds = _block_kinds(slide, paragraphs)

    cursor = QTextCursor(doc)
    cursor.movePosition(QTextCursor.MoveOperation.Start)
    align = _align_int(profile.alignment)
    leading_pct = int(round(100 * profile.line_leading))
    lh_mode = int(QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)

    first = True
    for idx, para in enumerate(paragraphs):
        if not para.strip():
            continue
        fmt = QTextBlockFormat()
        fmt.setAlignment(align)
        fmt.setLineHeight(leading_pct, lh_mode)
        if not first:
            kind = kinds[idx] if idx < len(kinds) else "paragraph"
            fmt.setTopMargin(
                profile.stanza_spacing if kind == "stanza"
                else profile.paragraph_spacing
            )
        char_fmt = QTextCharFormat()
        char_fmt.setFont(font)
        cursor.insertBlock(fmt, char_fmt)
        cursor.insertText(para)
        first = False
    return doc


def _fitted_point_size(slide: ManualSlide, profile: PresentationProfile) -> int:
    if not profile.auto_font_reduction:
        return max(profile.base_point_size, profile.min_font_point_size)
    body_w = max(50, int(
        REFERENCE_WIDTH * profile.body_width_fraction
        - profile.margin_left - profile.margin_right
    ))
    body_h = max(50, int(
        REFERENCE_HEIGHT * profile.body_height_fraction
        - profile.margin_top - profile.margin_bottom
    ))
    lo = profile.min_font_point_size
    hi = profile.base_point_size
    best = lo
    while lo <= hi:
        mid = (lo + hi) // 2
        try:
            if _doc_for_fit(slide, profile, mid, body_w).size().height() <= body_h:
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        except Exception:
            hi = mid - 1
    return max(best, profile.min_font_point_size)


def _to_url(path: Optional[str]) -> str:
    if not path:
        return ""
    p = Path(path)
    if not p.is_absolute():
        p = p.resolve()
    return QUrl.fromLocalFile(str(p)).toString()


class QmlSlideAdapter(QObject):
    changed = Signal()
    cleared = Signal()

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._slide: Optional[ManualSlide] = None
        self._profile: Optional[PresentationProfile] = None
        self._effective_pt: int = 48
        self._paragraphs: list[dict] = []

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
        self._effective_pt = _fitted_point_size(slide, self._profile)
        self._paragraphs = self._build_paragraphs()
        self.changed.emit()

    @Slot()
    def clear(self) -> None:
        self._slide = None
        self._profile = None
        self._paragraphs = []
        self.cleared.emit()

    @Slot(int, int)
    def recalculateFit(self, _w: int, _h: int) -> None:
        """Recalculate the fitted point size (reserved for per-size fitting)."""
        if self._slide is None or self._profile is None:
            return
        new_pt = _fitted_point_size(self._slide, self._profile)
        if new_pt != self._effective_pt:
            self._effective_pt = new_pt
            self.changed.emit()

    # -- Slide properties ---------------------------------------------
    @Property(bool, notify=changed)
    def hasSlide(self) -> bool:
        return self._slide is not None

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

    @Property(str, notify=changed)
    def kind(self) -> str:
        return self._slide.kind if self._slide else "text"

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
        # Point size (96-DPI reference) → pixels
        return self._effective_pt * 4.0 / 3.0

    @Property(int, notify=changed)
    def horizontalAlignment(self) -> int:
        return _align_int(self._profile.alignment if self._profile else "center")

    @Property(str, notify=changed)
    def verticalAlignment(self) -> str:
        return self._profile.vertical_alignment if self._profile else "middle"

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

    # -- Internal ------------------------------------------------------
    def _build_paragraphs(self) -> list[dict]:
        if self._slide is None or self._profile is None:
            return []
        raw = (self._slide.body or "").split("\n\n")
        kinds = _block_kinds(self._slide, raw)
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