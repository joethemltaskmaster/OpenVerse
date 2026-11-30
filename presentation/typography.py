"""Typography resolution: profile -> QFont + measured metrics."""
from __future__ import annotations

from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QWidget

from content.models import PresentationProfile


def resolve_font(profile: PresentationProfile, scale: float = 1.0) -> QFont:
    font = QFont(profile.font_family,
                 max(6, int(round(profile.base_point_size * scale))))
    font.setWeight(QFont.Weight(profile.weight))
    return font


def metrics(profile: PresentationProfile, scale: float = 1.0) -> QFontMetrics:
    return QFontMetrics(resolve_font(profile, scale))


class TypographyContext:
    """Bundles a profile with the widget used to measure fonts so text
    layout matches the physical rendering surface."""

    def __init__(self, profile: PresentationProfile, widget: QWidget):
        self.profile = profile
        self.widget = widget

    def font(self, scale: float = 1.0) -> QFont:
        return resolve_font(self.profile, scale)

    def metrics(self, scale: float = 1.0) -> QFontMetrics:
        return QFontMetrics(self.font(scale))