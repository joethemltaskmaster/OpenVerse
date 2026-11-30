"""
playback/slide_display.py — the ONE extra method an audience display needs
to present manual content. `Display` (display.py) is unchanged; a display
that supports hymns/announcements additionally implements show_slide().

`slide` is a content.ManualSlide: .title, .body, .slide_number, .total_slides
"""
from typing import Protocol, runtime_checkable

from playback.console_display import ConsoleDisplay


@runtime_checkable
class SlideDisplay(Protocol):
    def display_event(self, event) -> None: ...
    def clear(self) -> None: ...
    def show_slide(self, slide) -> None: ...


class ConsoleSlideDisplay(ConsoleDisplay):
    """Console stand-in for testing manual presentation without a GUI."""

    def show_slide(self, slide) -> None:
        print(
            f"\n[slide {slide.slide_number}/{slide.total_slides}] "
            f"{slide.title}\n{slide.body}\n"
        )