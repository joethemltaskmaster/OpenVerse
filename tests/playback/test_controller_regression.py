"""Controller regression tests, including read-only snapshots and append rebasing."""
import types

import pytest

from playback.console_display import ConsoleDisplay
from playback.controller import PlaybackController

from playback_helpers import timeline


def test_events_show_in_order_and_finish_fires_once(controller, clock):
    shown, finished = [], []
    controller.add_on_show(lambda e: shown.append(e.verse))
    controller.add_on_finished(lambda: finished.append(1))
    controller.start()
    for dt in (0, 10, 8):
        clock.advance(dt); controller.tick()
    assert shown == [16, 17] and finished == [1]


def test_pause_freezes_position_and_resume_rebases(controller, clock):
    controller.start(); controller.tick()
    clock.advance(4); controller.pause()
    clock.advance(500); controller.tick()
    assert controller.state().playing is False
    controller.play(); clock.advance(6); controller.tick()
    assert controller.state().index == 1


def test_previous_is_clamped_and_next_past_the_end_finishes(controller):
    controller.previous()
    assert controller.state().index == 0
    controller.next(); controller.next()
    assert controller.state().finished


def test_start_after_finish_replays_from_the_beginning(controller, clock):
    controller.start(); controller.tick()
    clock.advance(18); controller.tick()
    assert controller.state().finished
    controller.start(); controller.tick()
    assert controller.state().index == 0 and controller.state().playing


def test_load_sorts_events_by_display_at(clock):
    evs = timeline([("john", 3, 16, 5.0), ("john", 3, 17, 5.0)])
    c = PlaybackController(list(reversed(evs)))
    c.start(); c.tick()
    assert c.snapshot().current_title == "John 3:16"


def test_validation_still_rejects_malformed_events():
    with pytest.raises(ValueError):
        PlaybackController([types.SimpleNamespace(display_at=0.0)])


def test_console_display_still_works_with_the_controller(controller, capsys):
    d = ConsoleDisplay()
    controller.add_on_show(d.show)
    controller.start(); controller.tick()
    out = capsys.readouterr().out
    assert "john 3:16" in out and "text" in out



def test_append_rebases_fresh_events_after_existing_timeline(controller, clock):
    shown = []
    controller.add_on_show(lambda event: shown.append((event.book, event.verse)))

    controller.start()
    controller.tick()  # John 3:16 at t=0

    fresh_batch = timeline([
        ("psalms", 23, 1, 5.0),
        ("psalms", 23, 2, 5.0),
    ])
    original_times = [event.display_at for event in fresh_batch]
    controller.append(fresh_batch)

    assert [event.display_at for event in fresh_batch] == original_times

    clock.advance(10); controller.tick()  # John 3:17
    clock.advance(8); controller.tick()   # Psalm 23:1 at timeline end
    clock.advance(5); controller.tick()   # Psalm 23:2, preserving batch spacing

    assert shown == [("john", 16), ("john", 17), ("psalms", 1), ("psalms", 2)]

def test_snapshot_does_not_change_state(controller, clock):
    controller.start(); controller.tick()
    clock.advance(3)
    before = controller.state()
    controller.snapshot()
    assert controller.state() == before
