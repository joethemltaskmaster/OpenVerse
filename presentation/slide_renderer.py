"""Single rendering authority for text, image and PDF-page slides.

All displays (Preview, embedded Live Monitor, projector AudienceWindow)
produce the same composition by calling ``render_slide(slide, profile,
target_size)`` and scaling the resulting QPixmap to their own widget size.

Text slides:
  - body is split into blocks by blank lines ("\\n\\n")
  - each block's kind is looked up on ``slide.blocks`` when available
  - font size is chosen by binary search so the entire content fits inside
    the profile margins
  - leading, paragraph spacing and stanza spacing are drawn by
    QTextBlockFormat (line-height = profile.line_leading × 100%)

Image and PDF-page slides paint the source pixmap with the profile's fit
mode ("contain" or "cover").
"""
from __future__ import annotations

import hashlib
from typing import Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QPainter, QPixmap,
    QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument,
)

from content.models import ManualSlide, PresentationProfile, SourceBlock

REFERENCE_WIDTH = 1920
REFERENCE_HEIGHT = 1080
REFERENCE_SIZE = (REFERENCE_WIDTH, REFERENCE_HEIGHT)

_ALIGN = {
    "center": Qt.AlignmentFlag.AlignHCenter,
    "left": Qt.AlignmentFlag.AlignLeft,
    "right": Qt.AlignmentFlag.AlignRight,
}


class SlideRenderer:
    """Caches rendered frames keyed by (slide identity, body, profile, size)."""

    def __init__(self):
        self._cache: dict = {}
        self._cache_order: list = []

    def render_slide(
        self,
        slide: ManualSlide,
        profile: PresentationProfile,
        target_size: Optional[tuple[int, int]] = None,
    ) -> QPixmap:
        target_size = target_size or REFERENCE_SIZE
        key = self._cache_key(slide, profile, target_size)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        pm = self._render_uncached(slide, profile, target_size)
        self._cache[key] = pm
        self._cache_order.append(key)
        if len(self._cache_order) > 30:
            oldest = self._cache_order.pop(0)
            self._cache.pop(oldest, None)
        return pm

    def _cache_key(self, slide, profile, target_size):
        body_hash = hashlib.md5((slide.body or "").encode("utf-8")).hexdigest()
        image_key = slide.image_path or ""
        profile_hash = hashlib.md5(
            str(sorted(profile.to_dict().items())).encode("utf-8")
        ).hexdigest()
        return (slide.slide_id, body_hash, image_key, slide.kind,
                profile_hash, target_size)

    def _render_uncached(self, slide, profile, target_size):
        w, h = target_size
        pm = QPixmap(w, h)
        pm.fill(QColor(profile.background_color))

        if slide.kind in ("image", "pdf_page") and slide.image_path:
            self._paint_image(pm, slide.image_path, profile)
        else:
            self._paint_text(pm, slide, profile)
        return pm

    # ---- Image ---------------------------------------------------------
    def _paint_image(self, pm, image_path, profile):
        source = QPixmap(image_path)
        if source.isNull():
            return
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = pm.width(), pm.height()

        if profile.image_fit == "cover":
            scaled = source.scaled(
                w, h,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (scaled.width() - w) // 2
            y = (scaled.height() - h) // 2
            painter.drawPixmap(0, 0, scaled.copy(x, y, w, h))
        else:
            scaled = source.scaled(
                w, h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (w - scaled.width()) // 2
            y = (h - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        painter.end()

    # ---- Text ----------------------------------------------------------
    def _paint_text(self, pm, slide, profile):
        w, h = pm.width(), pm.height()
        content_w = w - profile.margin_left - profile.margin_right
        content_h = h - profile.margin_top - profile.margin_bottom

        if content_w <= 0 or content_h <= 0:
            return

        # Binary search for largest font that fits
        lo, hi = 10, 300
        best_doc: Optional[QTextDocument] = None

        while lo <= hi:
            mid = (lo + hi) // 2
            doc = self._build_doc(slide, profile, mid, content_w)
            if doc.size().height() <= content_h:
                best_doc = doc
                lo = mid + 1
            else:
                hi = mid - 1

        if best_doc is None:
            best_doc = self._build_doc(slide, profile, 10, content_w)

        text_h = min(best_doc.size().height(), content_h)
        y_offset = profile.margin_top + max(0, (content_h - text_h) / 2)

        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.translate(profile.margin_left, y_offset)
        best_doc.drawContents(
            painter, QRectF(0, 0, content_w, text_h)
        )
        painter.end()

    def _build_doc(self, slide, profile, font_size, content_w):
        doc = QTextDocument()
        doc.setDocumentMargin(0)
        doc.setTextWidth(content_w)

        font = QFont(profile.font_family, font_size)
        font.setWeight(QFont.Weight(profile.weight))
        doc.setDefaultFont(font)

        align = _ALIGN.get(profile.alignment, Qt.AlignmentFlag.AlignHCenter)
        line_height_mode = int(
            QTextBlockFormat.LineHeightTypes.ProportionalHeight.value
        )
        leading_pct = int(round(100 * profile.line_leading))

        paragraphs = (slide.body or "").split("\n\n")
        block_kinds = self._block_kinds(slide, paragraphs)

        cursor = QTextCursor(doc)
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        first = True

        for idx, para in enumerate(paragraphs):
            if not para.strip():
                continue

            fmt = QTextBlockFormat()
            fmt.setAlignment(align)
            fmt.setLineHeight(leading_pct, line_height_mode)
            if not first:
                kind = block_kinds[idx] if idx < len(block_kinds) else "paragraph"
                if kind == "stanza":
                    fmt.setTopMargin(profile.stanza_spacing)
                else:
                    fmt.setTopMargin(profile.paragraph_spacing)

            char_fmt = QTextCharFormat()
            char_fmt.setForeground(QColor(profile.foreground_color))
            char_fmt.setFont(font)

            cursor.insertBlock(fmt, char_fmt)
            cursor.insertText(para)
            first = False

        return doc

    @staticmethod
    def _block_kinds(slide, paragraphs) -> list[str]:
        """Return the kind of each rendered paragraph, if the slide carries
        explicit block metadata. Falls back to 'paragraph' for everything
        when blocks are absent."""
        blocks = getattr(slide, "blocks", ())
        if not blocks:
            return ["paragraph"] * len(paragraphs)

        kinds: list[str] = []
        for block in blocks:
            if not isinstance(block, SourceBlock):
                kinds.append("paragraph")
                continue
            if block.kind == "heading":
                kinds.append("heading")
            elif block.kind == "stanza":
                kinds.append("stanza")
            else:
                kinds.append("paragraph")

        # Pad if body has more paragraph splits than blocks.
        while len(kinds) < len(paragraphs):
            kinds.append("paragraph")
        return kinds


_shared: Optional[SlideRenderer] = None


def get_shared_renderer() -> SlideRenderer:
    global _shared
    if _shared is None:
        _shared = SlideRenderer()
    return _shared