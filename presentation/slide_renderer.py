"""Paints a laid-out slide into a QTextDocument / QPixmap for display."""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt, QSize
from PySide6.QtGui import (
    QColor, QFont, QPainter, QPixmap, QTextBlockFormat,
    QTextCharFormat, QTextCursor, QTextDocument,
)

from content.models import ManualSlide, PresentationProfile
from .layout_engine import LayoutEngine
from .typography import TypographyContext, resolve_font


class SlideRenderer:
    """Render text slides and image/pdf pages at a target QWidget size."""

    def __init__(self, widget):
        self.widget = widget
        self._image_cache: dict[str, QPixmap] = {}

    def render_text(self, slide: ManualSlide, profile: PresentationProfile,
                    width: int, height: int) -> QTextDocument:
        doc = QTextDocument()
        doc.setDocumentMargin(0)
        font = resolve_font(profile)
        doc.setDefaultFont(font)

        cursor = QTextCursor(doc)
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        align = {
            "center": Qt.AlignmentFlag.AlignHCenter,
            "left": Qt.AlignmentFlag.AlignLeft,
            "right": Qt.AlignmentFlag.AlignRight,
        }.get(profile.alignment, Qt.AlignmentFlag.AlignHCenter)

        blocks = slide.body.replace("\r\n", "\n").split("\n\n")
        first = True
        for para_idx, para in enumerate(blocks):
            if not para.strip():
                continue
            lines = para.split("\n")
            char_fmt = QTextCharFormat()
            char_fmt.setForeground(QColor(profile.foreground_color))
            char_fmt.setFont(font)

            block_fmt = QTextBlockFormat()
            block_fmt.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
            block_fmt.setLineHeight(
                100 * profile.line_leading,
                QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
            )
            if not first:
                spacer = (profile.stanza_spacing if "\n" in para
                          else profile.paragraph_spacing)
                block_fmt.setTopMargin(spacer)
            cursor.insertBlock(block_fmt, char_fmt)
            for li, line in enumerate(lines):
                cursor.insertText(line)
                if li < len(lines) - 1:
                    cursor.insertText("\n")
            first = False

        doc.setTextWidth(width)
        return doc

    def image_pixmap(self, path: str) -> QPixmap | None:
        if path in self._image_cache:
            return self._image_cache[path]
        pm = QPixmap(path)
        if pm.isNull():
            return None
        self._image_cache[path] = pm
        return pm

    def render_image(self, image_path: str, profile: PresentationProfile,
                     width: int, height: int) -> QPixmap:
        source = self.image_pixmap(image_path)
        out = QPixmap(width, height)
        out.fill(QColor(profile.background_color))
        if source is None:
            return out
        painter = QPainter(out)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        scaled = source.scaled(
            width, height,
            Qt.AspectRatioMode.KeepAspectRatio
            if profile.image_fit == "contain"
            else Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        if profile.image_fit == "cover" and (
            scaled.width() > width or scaled.height() > height
        ):
            x = (scaled.width() - width) // 2
            y = (scaled.height() - height) // 2
            scaled = scaled.copy(x, y, width, height)
            painter.drawPixmap(0, 0, scaled)
        else:
            x = (width - scaled.width()) // 2
            y = (height - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        painter.end()
        return out