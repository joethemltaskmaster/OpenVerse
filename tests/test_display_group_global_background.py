from content.models import ManualSlide, PresentationProfile
from presentation.display_group import DisplayGroup


class FakeSurface:
    def __init__(self):
        self.events = []
        self._current_slide = None
        self._current_event = None
        self._current_profile = None

    def display_event(self, event, profile=None):
        self.events.append(("event", event, profile))
        self._current_event = event
        self._current_slide = None
        self._current_profile = profile

    def show_slide(self, slide, profile=None):
        self.events.append(("slide", slide, profile))
        self._current_slide = slide
        self._current_event = None
        self._current_profile = profile

    def clear(self):
        self.events.append(("clear",))
        self._current_slide = None
        self._current_event = None


def test_one_global_background_is_shared_by_manual_and_bible_surfaces():
    projector = FakeSurface()
    monitor = FakeSurface()
    global_profile = PresentationProfile(
        name="Global", background_color="#112233",
        background_image="wallpaper.png", background_overlay_opacity=35,
    )
    displays = DisplayGroup(projector, monitor, global_profile)

    hymn_profile = PresentationProfile(
        name="Hymn", font_family="Georgia", foreground_color="#ffff00",
        background_color="#000000", background_image=None,
    )
    slide = ManualSlide("h1", "Hymn", "lyrics", 1, 1)
    displays.show_slide(slide, hymn_profile)

    for surface in (projector, monitor):
        kind, shown_slide, resolved = surface.events[-1]
        assert kind == "slide" and shown_slide is slide
        assert resolved.background_color == "#112233"
        assert resolved.background_image == "wallpaper.png"
        assert resolved.background_overlay_opacity == 35
        assert resolved.foreground_color == "#ffff00"
        assert resolved.font_family == "Georgia"

    event = object()
    displays.show(event)
    for surface in (projector, monitor):
        kind, shown_event, resolved = surface.events[-1]
        assert kind == "event" and shown_event is event
        assert resolved.background_color == "#112233"
        assert resolved.background_image == "wallpaper.png"
        assert resolved.background_overlay_opacity == 35
