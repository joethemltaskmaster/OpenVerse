import dataclasses

import pytest

from lookup.version_lookup import VersionLookup
from playback.controller import PlaybackController
from playback.snapshot import (STATUS_FINISHED, STATUS_IDLE, STATUS_PAUSED,
                               STATUS_PLAYING, book_title, format_countdown,
                               reference_label)
from presentation.verse_presenter import VersePresenter
from presentation.verse_splitter import split_long_verses
from scripture_detector.models import ScriptureReference

from playback_helpers import timeline


def play(controller):
    controller.start()
    controller.tick()


def test_idle_before_start(controller):
    s = controller.snapshot()
    assert s.status == STATUS_IDLE and s.current_title is None
    assert s.remaining_seconds is None and s.next_title == "John 3:16" and s.total == 2


def test_nothing_loaded():
    s = PlaybackController().snapshot()
    assert s.status == STATUS_IDLE and s.total == 0 and s.remaining_seconds is None


def test_countdown_follows_the_controllers_own_timeline(controller, clock):
    play(controller)
    s = controller.snapshot()
    assert (s.status, s.current_title, s.next_title) == (STATUS_PLAYING, "John 3:16", "John 3:17")
    assert s.remaining_seconds == pytest.approx(10.0)
    clock.advance(3); controller.tick()
    assert controller.snapshot().remaining_seconds == pytest.approx(7.0)
    clock.advance(6.5); controller.tick()
    assert controller.snapshot().remaining_seconds == pytest.approx(0.5)


def test_zero_is_reached_exactly_when_the_audience_display_changes(controller, clock):
    shown = []
    controller.add_on_show(lambda e: shown.append(e.verse))
    play(controller)
    clock.advance(9.999); controller.tick()
    s = controller.snapshot()
    assert shown == [16] and s.current_title == "John 3:16"
    assert s.remaining_seconds == pytest.approx(0.001, abs=1e-6)
    assert format_countdown(s.remaining_seconds) == "00:01"   # not 00:00 while still on screen
    clock.advance(0.001); controller.tick()
    s = controller.snapshot()
    assert shown == [16, 17] and s.current_title == "John 3:17"
    assert s.remaining_seconds == pytest.approx(8.0) and s.next_title is None


def test_pause_freezes_and_resume_continues(controller, clock):
    play(controller)
    clock.advance(4); controller.tick()
    controller.pause()
    frozen = controller.snapshot()
    assert frozen.is_paused and frozen.status == STATUS_PAUSED
    assert frozen.remaining_seconds == pytest.approx(6.0)
    clock.advance(500); controller.tick()
    assert controller.snapshot().remaining_seconds == pytest.approx(6.0)
    controller.play()
    clock.advance(2)
    controller.tick()
    s = controller.snapshot()
    assert s.status == STATUS_PLAYING and s.remaining_seconds == pytest.approx(4.0)


def test_next_and_previous_reset_the_remaining_time(controller, clock):
    play(controller)
    clock.advance(4); controller.tick()
    controller.next()
    s = controller.snapshot()
    assert s.current_title == "John 3:17" and s.remaining_seconds == pytest.approx(8.0)
    controller.previous()
    s = controller.snapshot()
    assert s.current_title == "John 3:16" and s.remaining_seconds == pytest.approx(10.0)


def test_completion(controller, clock):
    play(controller)
    clock.advance(18); controller.tick()
    s = controller.snapshot()
    assert s.status == STATUS_FINISHED and s.remaining_seconds is None
    assert s.current_title is None and s.pending == 0


def _no_duration_last(clock):
    events = timeline([("john", 3, 16, 10.0), ("john", 3, 17, 8.0)])
    events[-1] = dataclasses.replace(events[-1], duration_estimate=None)
    return PlaybackController(events)


def test_last_event_without_duration_finishes_immediately_under_the_existing_rule(clock):
    # PlaybackController.tick(): finish_at = last.display_at + (duration or 0.0)
    c = _no_duration_last(clock)
    play(c)
    clock.advance(11); c.tick()
    assert c.snapshot().status == STATUS_FINISHED


def test_last_event_without_duration_has_unknown_remaining_when_jumped_to(clock):
    c = _no_duration_last(clock)
    play(c)
    c.next()                                   # manual jump: no tick, so it is not finished
    s = c.snapshot()
    assert s.current_title == "John 3:17" and s.remaining_seconds is None
    assert format_countdown(s.remaining_seconds) == "--:--"


def test_snapshot_has_no_side_effects(controller, clock):
    play(controller)
    clock.advance(12)                         # past the transition, but tick() not called
    before = controller.state()
    for _ in range(5):
        s = controller.snapshot()
    assert controller.state() == before        # the snapshot did not advance playback
    assert s.current_title == "John 3:16" and s.remaining_seconds == 0.0
    controller.tick()
    assert controller.snapshot().current_title == "John 3:17"


def test_snapshot_is_immutable(controller):
    s = controller.snapshot()
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.remaining_seconds = 99


def test_appended_events_are_rebased_after_the_existing_timeline(controller, clock):
    play(controller)
    # New batches always arrive with relative display_at values starting at zero.
    controller.append(timeline([("psalms", 23, 1, 5.0)]))

    s = controller.snapshot()
    assert s.pending == 2 and s.total == 3

    clock.advance(10); controller.tick()
    s = controller.snapshot()
    assert s.current_title == "John 3:17" and s.next_title == "Psalms 23:1"
    assert s.remaining_seconds == pytest.approx(8.0)


def test_append_of_fresh_presenter_output_is_rebased_and_displayed(controller, clock):
    shown = []
    controller.add_on_show(lambda e: shown.append((e.book, e.verse)))
    play(controller)
    clock.advance(3); controller.tick()

    fresh_events = timeline([
        ("psalms", 23, 1, 5.0),
        ("psalms", 23, 2, 5.0),
    ])
    original_times = [event.display_at for event in fresh_events]
    controller.append(fresh_events)

    # append() must not mutate the caller's fresh, zero-based event objects.
    assert [event.display_at for event in fresh_events] == original_times

    # Existing John 3:17 ends at 18s; the appended Psalm events start at 18s and 23s.
    clock.advance(7); controller.tick()   # t=10: John 3:17
    clock.advance(8); controller.tick()   # t=18: Psalm 23:1
    clock.advance(5); controller.tick()   # t=23: Psalm 23:2

    psalm_verses = [verse for book, verse in shown if book == "psalms"]
    assert psalm_verses == [1, 2]


def test_long_verse_pieces_are_labelled_and_timed_per_piece(clock):
    lookup = VersionLookup()
    ref = ScriptureReference(book="esther", chapter=8, verse_start=9, verse_end=9)
    events = split_long_verses(VersePresenter(lookup).expand([ref]))
    assert len(events) >= 2, "Esther 8:9 should split into several events"
    c = PlaybackController(events)
    play(c)
    s = c.snapshot()
    assert s.current_title == f"Esther 8:9 (1/{len(events)})"
    assert s.remaining_seconds == pytest.approx(events[0].duration_estimate)
    clock.advance(events[0].duration_estimate); c.tick()
    s = c.snapshot()
    assert s.current_title == f"Esther 8:9 (2/{len(events)})"
    assert s.remaining_seconds == pytest.approx(events[1].duration_estimate)


def test_two_separate_detections_of_the_same_verse_are_not_labelled_as_parts(clock):
    events = timeline([("john", 3, 16, 5.0), ("john", 3, 16, 5.0)])  # distinct source_ref objects
    assert reference_label(events, 0) == "John 3:16" and reference_label(events, 1) == "John 3:16"


@pytest.mark.parametrize("remaining,expected", [
    (8.0, "00:08"), (7.01, "00:08"), (0.4, "00:01"), (0.0, "00:00"),
    (59.999, "01:00"), (125.0, "02:05"), (None, "--:--"), (-3.0, "00:00"),
])
def test_countdown_formatting_rounds_up(remaining, expected):
    assert format_countdown(remaining) == expected


def test_book_titles():
    assert book_title("1 john") == "1 John"
    assert book_title("song of solomon") == "Song of Solomon"
    assert book_title("john") == "John"
