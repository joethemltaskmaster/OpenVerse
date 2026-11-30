"""Built-in presentation profiles and profile suggestion."""
from __future__ import annotations

from .models import PresentationProfile


HYMN_PROFILE = PresentationProfile(
    name="Hymn and Poetry",
    font_family="Georgia", base_point_size=52, weight=400,
    alignment="center", line_leading=1.30,
    paragraph_spacing=8, stanza_spacing=32,
    margin_top=90, margin_bottom=90, margin_left=120, margin_right=120,
    background_color="#0b0d10", foreground_color="#f4f1ea",
    accent_color="#d8c48a",
)

SCRIPTURE_PROFILE = PresentationProfile(
    name="Scripture",
    font_family="Georgia", base_point_size=56, weight=400,
    alignment="center", line_leading=1.30,
    paragraph_spacing=14, stanza_spacing=18,
    margin_top=100, margin_bottom=100, margin_left=100, margin_right=100,
    background_color="#0b0d10", foreground_color="#f4f1ea",
    accent_color="#d8c48a",
)

ANNOUNCEMENT_PROFILE = PresentationProfile(
    name="Announcement",
    font_family="Arial", base_point_size=44, weight=400,
    alignment="left", line_leading=1.30,
    paragraph_spacing=18, stanza_spacing=28,
    margin_top=80, margin_bottom=80, margin_left=100, margin_right=100,
    background_color="#0f1218", foreground_color="#f4f1ea",
    accent_color="#6fbf73",
)

READING_PROFILE = PresentationProfile(
    name="Reading",
    font_family="Georgia", base_point_size=40, weight=400,
    alignment="left", line_leading=1.45,
    paragraph_spacing=22, stanza_spacing=22,
    margin_top=90, margin_bottom=90, margin_left=120, margin_right=120,
    background_color="#0b0d10", foreground_color="#f4f1ea",
    accent_color="#d8c48a",
)

IMAGE_PROFILE = PresentationProfile(
    name="Image",
    font_family="Georgia", base_point_size=28, weight=400,
    alignment="center", line_leading=1.2,
    paragraph_spacing=8, stanza_spacing=8,
    margin_top=20, margin_bottom=20, margin_left=20, margin_right=20,
    background_color="#000000", foreground_color="#ffffff",
    accent_color="#d8c48a", image_fit="contain",
)

_BUILTIN = {
    HYMN_PROFILE.name: HYMN_PROFILE,
    SCRIPTURE_PROFILE.name: SCRIPTURE_PROFILE,
    ANNOUNCEMENT_PROFILE.name: ANNOUNCEMENT_PROFILE,
    READING_PROFILE.name: READING_PROFILE,
    IMAGE_PROFILE.name: IMAGE_PROFILE,
}


def builtin_profiles() -> dict[str, PresentationProfile]:
    return dict(_BUILTIN)


def suggest_profile(structure: str) -> PresentationProfile:
    return {
        "poetry": HYMN_PROFILE,
        "announcement": ANNOUNCEMENT_PROFILE,
        "reading": READING_PROFILE,
    }.get(structure, READING_PROFILE)