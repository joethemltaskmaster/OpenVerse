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
    """Records everything the coordinator pushes at it."""

    def __init__(self):
        self.calls = []       # ordered list of (kind, detail) tuples
        self.last = None      # last recorded entry, or None

    def _record(self, kind, detail):
        self.calls.append((kind, detail))
        self.last = (kind, detail)

    # -- Display protocol -------------------------------------------------
    def display_event(self, event):
        self._record("show", f"{event.book} {event.chapter}:{event.verse}")

    def show(self, event):     # backward-compatible alias
        self.display_event(event)

    def clear(self):
        self._record("clear", None)

    # -- SlideDisplay protocol -------------------------------------------
    def show_slide(self, slide):
        self._record(
            "slide",
            f"{slide.title} {slide.slide_number}/{slide.total_slides}",
        )


@pytest.fixture
def display():
    return FakeDisplay()
