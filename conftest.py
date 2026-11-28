import types

import pytest

import playback.controller as controller_module
from playback.controller import PlaybackController
from playback_helpers import timeline


class FakeClock:
    """Injected in place of the `time` module inside playback.controller, so
    the REAL PlaybackController runs against a clock the test controls."""
    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


@pytest.fixture
def clock(monkeypatch):
    c = FakeClock()
    monkeypatch.setattr(controller_module, "time", types.SimpleNamespace(monotonic=c.monotonic))
    return c


@pytest.fixture
def two_verses():
    return timeline([("john", 3, 16, 10.0), ("john", 3, 17, 8.0)])


@pytest.fixture
def controller(clock, two_verses):
    return PlaybackController(two_verses)


class FakeDisplay:
    """Records every call the audience window would receive."""
    def __init__(self):
        self.calls = []

    def show(self, event):
        self.calls.append(("show", f"{event.book} {event.chapter}:{event.verse}"))

    def show_slide(self, slide):
        self.calls.append(("slide", f"{slide.title} {slide.slide_number}/{slide.total_slides}"))

    def clear(self):
        self.calls.append(("clear",))

    @property
    def last(self):
        return self.calls[-1] if self.calls else None


@pytest.fixture
def display():
    return FakeDisplay()
