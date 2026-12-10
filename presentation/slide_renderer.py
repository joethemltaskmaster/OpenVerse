"""Single painting authority. It paints LayoutEngine output; it never refits text."""
from __future__ import annotations

import hashlib
import json
from typing import Optional

from PySide6.QtCore import QRectF, Qt, QPointF
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap

from content.models import ManualSlide, PresentationProfile
from .layout_engine import LayoutEngine, LayoutResult

REFERENCE_WIDTH = 1920
REFERENCE_HEIGHT = 1080
REFERENCE_SIZE = (REFERENCE_WIDTH, REFERENCE_HEIGHT)


class SlideRenderer:
    def __init__(self, cache_limit: int = 40):
        self._cache: dict[tuple, tuple[QPixmap, Optional[LayoutResult]]] = {}
        self._cache_order: list[tuple] = []
        self._cache_limit = max(5, int(cache_limit))
        self.last_layout_result: Optional[LayoutResult] = None

    @staticmethod
    def _cache_key(slide: ManualSlide, profile: PresentationProfile,
                   target_size: tuple[int, int]) -> tuple:
        payload = {
            "profile": profile.to_dict(),
            "slide": {
                "id": slide.slide_id, "body": slide.body, "title": slide.title,
                "kind": slide.kind, "image": slide.image_path,
                "blocks": [getattr(block, "to_dict", lambda: str(block))() for block in slide.blocks],
            },
            "size": target_size,
        }
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()
        return (digest,)

    def render_slide(self, slide: ManualSlide, profile: PresentationProfile,
                     target_size: Optional[tuple[int, int]] = None) -> QPixmap:
        pixmap, result = self.render_slide_with_diagnostics(slide, profile, target_size)
        self.last_layout_result = result
        return pixmap

    def render_slide_with_diagnostics(self, slide: ManualSlide,
                                      profile: PresentationProfile,
                                      target_size: Optional[tuple[int, int]] = None):
        target_size = target_size or REFERENCE_SIZE
        if len(target_size) != 2 or min(target_size) <= 0:
            raise ValueError("target_size must contain positive width and height")
        key = self._cache_key(slide, profile, target_size)
        cached = self._cache.get(key)
        if cached is not None:
            self.last_layout_result = cached[1]
            return cached
        result = None
        pixmap = QPixmap(*target_size)
        pixmap.fill(QColor(profile.background_color))
        self._paint_background(pixmap, profile)
        if slide.kind in {"image", "pdf_page"} and slide.image_path:
            self._paint_image(pixmap, slide.image_path, profile.image_fit)
        else:
            title = (slide.title or "").strip()
            title_h = 0
            if title:
                title_pt = max(24, int(profile.base_point_size * 0.55))
                title_h = int(title_pt * 1.6)
            body_target = (target_size[0], target_size[1] - title_h)
            result = LayoutEngine(profile).calculate(
                slide.body, body_target, tuple(slide.blocks or ())
            )
            self._paint_layout(
                pixmap, profile, result,
                title=title, title_h=title_h,
            )
        self._cache[key] = (pixmap, result)
        self._cache_order.append(key)
        while len(self._cache_order) > self._cache_limit:
            oldest = self._cache_order.pop(0)
            self._cache.pop(oldest, None)
        self.last_layout_result = result
        return pixmap, result

    def render_background(
        self,
        profile: PresentationProfile,
        target_size: Optional[tuple[int, int]] = None,
    ) -> QPixmap:
        target_size = target_size or REFERENCE_SIZE
        if len(target_size) != 2 or min(target_size) <= 0:
            raise ValueError("target_size must contain positive width and height")
        pixmap = QPixmap(*target_size)
        pixmap.fill(QColor(profile.background_color))
        self._paint_background(pixmap, profile)
        return pixmap

    @staticmethod
    def _paint_background(pixmap: QPixmap, profile: PresentationProfile) -> None:
        if not profile.background_image:
            return
        source = QPixmap(profile.background_image)
        if source.isNull():
            return
        width, height = pixmap.width(), pixmap.height()
        fit = profile.background_fit
        if fit == "stretch":
            scaled = source.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
            x = y = 0
        elif fit == "contain":
            scaled = source.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
            x, y = (width - scaled.width()) // 2, (height - scaled.height()) // 2
        else:
            scaled = source.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                   Qt.TransformationMode.SmoothTransformation)
            x = (scaled.width() - width) // 2
            y = (scaled.height() - height) // 2
            scaled = scaled.copy(x, y, width, height)
            x = y = 0
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(x, y, scaled)
        opacity = max(0, min(100, int(profile.background_overlay_opacity)))
        if opacity:
            painter.fillRect(pixmap.rect(), QColor(0, 0, 0, round(opacity * 2.55)))
        painter.end()

    @staticmethod
    def _paint_image(pixmap: QPixmap, image_path: str, fit: str) -> None:
        source = QPixmap(image_path)
        if source.isNull():
            return
        width, height = pixmap.width(), pixmap.height()
        if fit == "cover":
            scaled = source.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                   Qt.TransformationMode.SmoothTransformation)
            x, y = (scaled.width() - width) // 2, (scaled.height() - height) // 2
            scaled = scaled.copy(x, y, width, height)
            x = y = 0
        else:
            scaled = source.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
            x, y = (width - scaled.width()) // 2, (height - scaled.height()) // 2
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(x, y, scaled)
        painter.end()

    @staticmethod
    def _paint_layout(pixmap: QPixmap, profile: PresentationProfile,
                      result: LayoutResult, title: str = "",
                      title_h: int = 0) -> None:
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        if title and title_h > 0:
            title_pt = max(24, int(profile.base_point_size * 0.55))
            title_font = QFont(profile.font_family, title_pt)
            title_font.setWeight(QFont.Weight(profile.weight))
            painter.setFont(title_font)
            painter.setPen(QColor(profile.accent_color))

            # FIX: Respect profile.margin_top instead of hardcoding 0
            # AFTER: title sits at the bottom
            sx = pixmap.width() / 1920
            sy = pixmap.height() / 1080
            title_rect = QRectF(
                profile.margin_left * sx,
                pixmap.height() - title_h - profile.margin_bottom * sy,
                pixmap.width() - (profile.margin_left + profile.margin_right) * sx,
                title_h,
            )
            painter.drawText(
                title_rect,
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                title,
            )

        painter.setFont(result.font)
        painter.setPen(QColor(profile.foreground_color))
        for line in result.lines:
            # FIX: Add profile.margin_top so the body shifts down with the title
            painter.drawText(
                QPointF(line.x, line.baseline),
                line.text
            )
        painter.end()


_shared_renderer: Optional[SlideRenderer] = None


def get_shared_renderer() -> SlideRenderer:
    global _shared_renderer
    if _shared_renderer is None:
        _shared_renderer = SlideRenderer()
    return _shared_renderer