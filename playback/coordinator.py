"""Display ownership coordinator: Bible playback or manual content."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from playback.snapshot import (
    STATUS_FINISHED, STATUS_PAUSED, STATUS_PLAYING, format_countdown,
)


class DisplayMode(str, Enum):
    IDLE = "idle"
    BIBLE = "bible"
    MANUAL_CONTENT = "manual_content"


class ReturnPolicy(str, Enum):
    RESUME_IF_WAS_PLAYING = "resume_if_was_playing"
    SHOW_BIBLE_PAUSED = "show_bible_paused"
    IDLE = "idle"


class PresentationError(Exception):
    pass


@dataclass(frozen=True)
class MonitorState:
    mode: str
    status: str
    headline: Optional[str]
    countdown: str
    next_title: Optional[str]
    pending_bible: int
    manual_progress: Optional[str]
    bible_note: Optional[str]


class PresentationCoordinator:
    def __init__(self, controller, display,
                 return_policy: ReturnPolicy = ReturnPolicy.RESUME_IF_WAS_PLAYING,
                 enforce_thread: bool = True):
        self._controller = controller
        self._display = display
        self.return_policy = return_policy
        self._enforce = enforce_thread
        self._owner = threading.get_ident()
        self._mode = DisplayMode.IDLE
        self._session = None
        self._last_bible_event = None
        self._bible_was_playing = False
        self._request_counter = 0
        self._last_monitor: Optional[MonitorState] = None

        if not hasattr(display, "display_event"):
            raise PresentationError(
                "AudienceWindow must implement display_event(event)."
            )
        controller.add_on_show(self._on_bible_show)
        controller.add_on_finished(self._on_bible_finished)

    def request_token(self) -> int:
        """Reserve a monotonic request token for a future ``present_manual``.

        A token is live only while it equals ``self._request_counter``; any
        newer call (via ``request_token()`` or a direct ``present_manual``)
        stales it silently.
        """
        self._check_thread()
        self._request_counter += 1
        return self._request_counter

    @property
    def mode(self):
        return self._mode

    def _show_bible_event(self, event):
        self._display.display_event(event)

    def _on_bible_show(self, event):
        self._last_bible_event = event
        if self._mode is DisplayMode.MANUAL_CONTENT:
            return
        self._mode = DisplayMode.BIBLE
        self._show_bible_event(event)

    def _on_bible_finished(self):
        if self._mode is DisplayMode.BIBLE:
            self._display.clear()
            self._mode = DisplayMode.IDLE

    def load_bible(self, events):
        self._check_thread()
        self._controller.load(events)
        self._last_bible_event = None
        self._bible_was_playing = False
        self._last_monitor = None

    def present_manual(self, session, token=None):
        self._check_thread()
        if not hasattr(self._display, "show_slide"):
            raise PresentationError(
                "Display must implement show_slide(slide) to present "
                "manual content."
            )
        if token is not None and token != self._request_counter:
            return False
        if token is None:
            self._request_counter += 1
        if session.current() is None:
            raise PresentationError("That presentation has already ended.")

        if self._mode is DisplayMode.MANUAL_CONTENT:
            self._session.end()
        else:
            self._bible_was_playing = self._controller.state().playing
            if self._bible_was_playing:
                self._controller.pause()

        self._session = session
        self._mode = DisplayMode.MANUAL_CONTENT
        self._display.show_slide(session.current())
        self._last_monitor = None
        return True

    def end_manual(self, policy=None):
        self._check_thread()
        if self._mode is not DisplayMode.MANUAL_CONTENT:
            return False
        self._session.end()
        self._session = None
        policy = policy or self.return_policy
        was_playing, self._bible_was_playing = self._bible_was_playing, False

        last = self._last_bible_event
        if (policy is ReturnPolicy.IDLE or last is None
                or self._controller.state().finished):
            self._display.clear()
            self._mode = DisplayMode.IDLE
        else:
            self._mode = DisplayMode.BIBLE
            self._show_bible_event(last)

        if policy is ReturnPolicy.RESUME_IF_WAS_PLAYING and was_playing:
            self._controller.play()
        self._last_monitor = None
        return True

    def clear_display(self):
        self._check_thread()
        if self._mode is DisplayMode.MANUAL_CONTENT:
            self._session.end()
            self._session = None
        self._bible_was_playing = False
        if self._controller.state().playing:
            self._controller.pause()
        self._display.clear()
        self._mode = DisplayMode.IDLE
        self._last_monitor = None

    def next(self):
        self._check_thread()
        if self._mode is DisplayMode.MANUAL_CONTENT:
            moved = self._session.next()
            if moved:
                self._display.show_slide(self._session.current())
            return moved
        self._controller.next()
        return True

    def previous(self):
        self._check_thread()
        if self._mode is DisplayMode.MANUAL_CONTENT:
            moved = self._session.previous()
            if moved:
                self._display.show_slide(self._session.current())
            return moved
        self._controller.previous()
        return True

    def pause(self):
        self._check_thread()
        if self._mode is DisplayMode.MANUAL_CONTENT:
            return False
        self._controller.pause()
        return True

    def play(self):
        self._check_thread()
        if self._mode is DisplayMode.MANUAL_CONTENT:
            return False
        state = self._controller.state()
        if (self._mode is DisplayMode.IDLE and self._last_bible_event is not None
                and not state.playing and not state.finished):
            self._show_bible_event(self._last_bible_event)
            self._mode = DisplayMode.BIBLE
        self._controller.play()
        return True

    def restart(self):
        self._check_thread()
        if self._mode is DisplayMode.MANUAL_CONTENT:
            return False
        self._controller.restart()
        return True

    def monitor_state(self):
        snap = self._controller.snapshot()
        if self._mode is DisplayMode.MANUAL_CONTENT:
            session = self._session
            note = None
            if snap.current_title is not None:
                note = (
                    f"Bible paused on {snap.current_title}, "
                    f"{format_countdown(snap.remaining_seconds)} left"
                )
            return MonitorState(
                mode=self._mode.value,
                status="Manual presentation",
                headline=session.presentation.title,
                countdown=session.countdown_label(),
                next_title=snap.next_title,
                pending_bible=snap.pending,
                manual_progress=session.progress_label(),
                bible_note=note,
            )

        if snap.status == STATUS_FINISHED:
            status, countdown = "Completed", "Completed"
        elif self._mode is DisplayMode.BIBLE and snap.status in (
            STATUS_PLAYING, STATUS_PAUSED
        ):
            status = "Playing" if snap.status == STATUS_PLAYING else "Paused"
            countdown = format_countdown(snap.remaining_seconds)
        else:
            status, countdown = "Idle", "--:--"

        headline = snap.current_title if self._mode is DisplayMode.BIBLE else None
        return MonitorState(
            mode=self._mode.value,
            status=status,
            headline=headline,
            countdown=countdown,
            next_title=snap.next_title,
            pending_bible=snap.pending,
            manual_progress=None,
            bible_note=None,
        )

    def poll_monitor(self):
        self._check_thread()
        state = self.monitor_state()
        if state == self._last_monitor:
            return None
        self._last_monitor = state
        return state

    def _check_thread(self):
        if self._enforce and threading.get_ident() != self._owner:
            raise RuntimeError(
                "PresentationCoordinator must be used from the GUI thread."
            )
