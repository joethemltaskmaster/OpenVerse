"""playback/console_display.py — console renderer used by tests and demos."""
from __future__ import annotations


class ConsoleDisplay:
    """Minimal console implementation of the ``Display`` protocol."""

    def display_event(self, event) -> None:
        print(f"\n[{event.book} {event.chapter}:{event.verse}] {event.text}\n")

    # Backward-compatible alias for any caller still using the old name.
    def show(self, event) -> None:
        self.display_event(event)

    def clear(self) -> None:
        print("\n[display cleared]\n")