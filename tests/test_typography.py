from content.models import PresentationProfile
from presentation.typography import resolve_font


def test_leading_multiplier_not_baked_into_font():
    p = PresentationProfile(name="x", base_point_size=40, line_leading=2.0)
    font = resolve_font(p)
    assert font.pointSize() == 40  # leading applied at layout, not font


def test_profile_serialization_roundtrip():
    p = PresentationProfile(name="Hymn", base_point_size=52,
                            paragraph_spacing=10, stanza_spacing=30)
    q = PresentationProfile.from_dict(p.to_dict())
    assert q == p