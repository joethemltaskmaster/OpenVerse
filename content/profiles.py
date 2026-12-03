"""Built-in profiles and content-aware profile suggestions."""
from __future__ import annotations

from .models import PresentationProfile


def builtin_profiles() -> dict[str, PresentationProfile]:
    profiles = [
        PresentationProfile(name="Default"),
        PresentationProfile(name="Hymn", font_family="Georgia", base_point_size=58,
                            line_leading=1.0, stanza_spacing=24,
                            vertical_alignment="middle"),
        PresentationProfile(name="Bible", font_family="Georgia", base_point_size=54,
                            line_leading=1.0, paragraph_spacing=18,
                            vertical_alignment="middle"),
        PresentationProfile(name="Image", background_color="#000000",
                            image_fit="contain"),
    ]
    return {profile.name: profile for profile in profiles}


def suggest_profile(structure: str) -> PresentationProfile:
    profiles = builtin_profiles()
    value = (structure or "").lower()
    if "image" in value or "pdf" in value:
        return profiles["Image"]
    if "verse" in value or "scripture" in value or "bible" in value:
        return profiles["Bible"]
    if "stanza" in value or "lyric" in value or "song" in value:
        return profiles["Hymn"]
    return profiles["Default"]
