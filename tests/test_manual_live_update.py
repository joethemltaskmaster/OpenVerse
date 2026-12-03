from dataclasses import replace
from types import SimpleNamespace

from content.models import ManualPresentation, ManualSlide, PresentationProfile
from content.session import ManualPresentationSession
from playback.coordinator import PresentationCoordinator, DisplayMode


class FakeController:
    def __init__(self):
        self.on_show = None
        self.on_finished = None
        self._state = SimpleNamespace(playing=False, finished=False)

    def add_on_show(self, callback):
        self.on_show = callback

    def add_on_finished(self, callback):
        self.on_finished = callback

    def state(self):
        return self._state


class FakeDisplay:
    def __init__(self):
        self.live_slide = None
        self.live_profile = None
        self.calls = []

    def show(self, event):
        self.calls.append(("event", event))

    def show_slide(self, slide, profile=None):
        self.live_slide = slide
        self.live_profile = profile
        self.calls.append(("slide", slide.slide_id, profile))

    def clear(self):
        self.live_slide = None
        self.live_profile = None
        self.calls.append(("clear",))


def test_update_live_is_explicit_and_preserves_profile():
    controller = FakeController()
    display = FakeDisplay()
    coordinator = PresentationCoordinator(controller, display)
    profile = PresentationProfile(name="Hymn", foreground_color="#ffff00")
    first = ManualSlide("s1", "Hymn", "Old text", 1, 1)
    presentation = ManualPresentation("p1", "Hymn", "text", (first,), profile)
    session = ManualPresentationSession(presentation)

    assert coordinator.present_manual(session)
    assert coordinator.mode is DisplayMode.MANUAL_CONTENT
    assert display.live_slide.body == "Old text"

    revised = replace(first, body="Updated text")
    assert coordinator.update_manual_slide(revised, profile)
    assert display.live_slide.body == "Updated text"
    assert display.live_profile.foreground_color == "#ffff00"
    assert display.calls[-1][0] == "slide"
