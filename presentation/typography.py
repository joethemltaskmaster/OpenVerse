"""Font resolution and metrics used by the single layout engine."""
from __future__ import annotations
from PySide6.QtGui import QFont, QFontMetricsF
from content.models import PresentationProfile


def resolve_font(profile: PresentationProfile, scale: float = 1.0,
                 point_size: float | None = None) -> QFont:
    size = point_size if point_size is not None else profile.base_point_size * scale
    font = QFont(profile.font_family)
    font.setPointSizeF(max(1.0, float(size)))
    try:
        font.setWeight(QFont.Weight(profile.weight))
    except (TypeError, ValueError):
        font.setWeight(QFont.Weight.Normal)
    return font


def metrics(profile: PresentationProfile, scale: float = 1.0,
            point_size: float | None = None) -> QFontMetricsF:
    return QFontMetricsF(resolve_font(profile, scale, point_size))


class TypographyContext:
    """A profile plus the reference-canvas scale used for measurement."""
    def __init__(self, profile: PresentationProfile, scale: float = 1.0):
        self.profile = profile
        self.scale = scale

    def font(self, point_size: float | None = None) -> QFont:
        return resolve_font(self.profile, self.scale, point_size)

    def metrics(self, point_size: float | None = None) -> QFontMetricsF:
        return QFontMetricsF(self.font(point_size))
