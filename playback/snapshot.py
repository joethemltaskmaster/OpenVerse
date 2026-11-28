"""
playback/snapshot.py — read-only view of PlaybackController state.

There is NO clock in this module. `build_snapshot` is a pure function of
(events, state, position); `position` is whatever PlaybackController._position()
returns, i.e. the controller's own monotonic timeline. The remaining time is
derived with exactly the rule PlaybackController.tick() uses to decide when
to transition:

    transition_at(i) = events[i+1].display_at          if there is a next event
                     = last.display_at + last.duration_estimate   for the last event
    remaining        = max(0, transition_at(i) - position)

so the number shown to the operator reaches zero at the same instant the
audience display changes. Nothing here can alter playback.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional

STATUS_IDLE = "idle"          # nothing loaded, or loaded and not started
STATUS_PLAYING = "playing"
STATUS_PAUSED = "paused"
STATUS_FINISHED = "finished"


@dataclass(frozen=True)
class PlaybackSnapshot:
    status: str
    current_title: Optional[str]
    remaining_seconds: Optional[float]   # None = unknown / not applicable
    next_title: Optional[str]
    is_paused: bool
    index: int                           # -1 = nothing shown yet
    total: int
    pending: int                         # events after the current one


def book_title(book: str) -> str:
    """'1 john' -> '1 John', 'song of solomon' -> 'Song of Solomon'.
    Display-only; canonical names stay owned by bible_books.py."""
    return " ".join(w if w == "of" else w.capitalize() for w in book.split())


def reference_label(events: List, i: int) -> str:
    """'John 3:16', or 'John 3:16 (2/3)' when a long verse was split into
    several events (same source reference and same verse, consecutive)."""
    e = events[i]
    base = f"{book_title(e.book)} {e.chapter}:{e.verse}"

    def same(a, b):
        return a.source_ref is b.source_ref and a.verse == b.verse

    lo = i
    while lo > 0 and same(events[lo - 1], e):
        lo -= 1
    hi = i
    while hi + 1 < len(events) and same(events[hi + 1], e):
        hi += 1
    parts = hi - lo + 1
    return f"{base} ({i - lo + 1}/{parts})" if parts > 1 else base


def transition_at(events: List, i: int) -> Optional[float]:
    """When the controller will leave event i. None if it can't be known
    (last event with no duration_estimate)."""
    if i + 1 < len(events):
        return events[i + 1].display_at
    last = events[-1]
    if last.duration_estimate is None:
        return None
    return last.display_at + last.duration_estimate


def build_snapshot(events: List, state, position: float) -> PlaybackSnapshot:
    total = len(events)
    if total == 0 or not state.loaded:
        return PlaybackSnapshot(STATUS_IDLE, None, None, None, False, -1, 0, 0)

    if state.finished:
        return PlaybackSnapshot(STATUS_FINISHED, None, None, None, False,
                                state.index, total, 0)

    idx = state.index
    if state.playing:
        status = STATUS_PLAYING
    elif idx >= 0:
        status = STATUS_PAUSED
    else:
        status = STATUS_IDLE

    if idx < 0 or idx >= total:
        # Loaded but the first event hasn't been shown yet.
        return PlaybackSnapshot(status, None, None, reference_label(events, 0),
                                status == STATUS_PAUSED, -1, total, total)

    at = transition_at(events, idx)
    remaining = None if at is None else max(0.0, at - position)
    nxt = reference_label(events, idx + 1) if idx + 1 < total else None
    return PlaybackSnapshot(
        status=status,
        current_title=reference_label(events, idx),
        remaining_seconds=remaining,
        next_title=nxt,
        is_paused=(status == STATUS_PAUSED),
        index=idx,
        total=total,
        pending=total - idx - 1,
    )


def format_countdown(remaining: Optional[float]) -> str:
    """mm:ss, rounded UP. A verse with 0.4s left reads 00:01 and only
    reads 00:00 at the instant it is replaced, so the label never says
    'finished' while the verse is still on screen."""
    if remaining is None:
        return "--:--"
    whole = int(math.ceil(max(0.0, remaining) - 1e-9))
    return f"{whole // 60:02d}:{whole % 60:02d}"
