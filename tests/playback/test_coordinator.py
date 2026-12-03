import dataclasses
import threading

import pytest

from ...content import ContentItem, ManualPresentationSession, build_presentation
from playback.console_display import ConsoleDisplay
from playback.controller import PlaybackController
from playback.coordinator import (DisplayMode, PresentationCoordinator,
                                  PresentationError, ReturnPolicy)

from playback_helpers import timeline

HYMN = ("Amazing Grace, how sweet the sound\nThat saved a wretch like me\n\n"
        "I once was lost, but now am found\nWas blind, but now I see\n\n"
        "'Twas Grace that taught my heart to fear")


def hymn(title="Amazing Grace"):
    item = ContentItem("hymn1", title, "hymn", HYMN, "h.txt", "x", "now", "now")
    return ManualPresentationSession(build_presentation(item))


@pytest.fixture
def coord(controller, display):
    return PresentationCoordinator(controller, display)


def start(coord, controller):
    controller.start()
    controller.tick()


# ------------------------------------------------------------ ownership
def test_bible_events_reach_the_display_through_the_coordinator(coord, controller, display, clock):
    start(coord, controller)
    assert coord.mode is DisplayMode.BIBLE and display.calls == [("show", "john 3:16")]
    clock.advance(10); controller.tick()
    assert display.last == ("show", "john 3:17")


def test_manual_takes_ownership_and_suspends_the_bible(coord, controller, display, clock):
    start(coord, controller)
    clock.advance(4); controller.tick()
    assert coord.present_manual(hymn()) is True
    assert coord.mode is DisplayMode.MANUAL_CONTENT
    assert display.last == ("slide", "Amazing Grace 1/3")
    assert controller.state().playing is False
    assert controller.snapshot().remaining_seconds == pytest.approx(6.0)


def test_a_hymn_does_not_consume_the_bible_verses_remaining_time(coord, controller, display, clock):
    start(coord, controller)
    clock.advance(4); controller.tick()
    coord.present_manual(hymn())
    clock.advance(300); controller.tick()                  # five minutes of singing
    assert controller.snapshot().remaining_seconds == pytest.approx(6.0)
    assert ("show", "john 3:17") not in display.calls      # Bible did not advance behind the hymn
    coord.end_manual()
    assert display.last == ("show", "john 3:16")           # preserved verse is re-shown
    assert coord.mode is DisplayMode.BIBLE and controller.state().playing
    assert controller.snapshot().remaining_seconds == pytest.approx(6.0)
    clock.advance(5.9); controller.tick()
    assert display.last == ("show", "john 3:16")
    clock.advance(0.1); controller.tick()
    assert display.last == ("show", "john 3:17")           # transitions exactly 6s after resuming


def test_references_detected_during_a_hymn_are_retained_not_shown(coord, controller, display, clock):
    start(coord, controller)
    coord.present_manual(hymn())
    controller.append(timeline([("psalms", 23, 1, 5.0)]))   # zero-based batch; controller places it after the existing timeline
    clock.advance(60); controller.tick()
    assert display.last == ("slide", "Amazing Grace 1/3")  # hymn untouched
    assert coord.monitor_state().pending_bible == 2        # john 3:17 + psalms 23:1 still queued
    coord.end_manual()
    clock.advance(10); controller.tick()
    clock.advance(8); controller.tick()
    assert ("show", "psalms 23:1") in display.calls        # queue survived and plays in order


def test_bible_event_forced_through_the_controller_cannot_overwrite_a_hymn(coord, controller, display):
    start(coord, controller)
    coord.present_manual(hymn())
    controller.next()                                      # old code path bypassing the coordinator
    assert display.last == ("slide", "Amazing Grace 1/3")
    coord.end_manual(ReturnPolicy.SHOW_BIBLE_PAUSED)
    assert display.last == ("show", "john 3:17")           # but the Bible position was tracked


def test_manual_replaces_manual_and_keeps_the_original_resume_decision(coord, controller, display, clock):
    start(coord, controller)
    coord.present_manual(hymn("First"))
    coord.present_manual(hymn("Second"))
    assert display.last == ("slide", "Second 1/3")
    coord.end_manual()
    assert controller.state().playing                      # still resumes: it WAS playing originally


def test_bible_that_was_paused_before_the_hymn_stays_paused_after(coord, controller, display, clock):
    start(coord, controller)
    coord.pause()
    coord.present_manual(hymn())
    coord.end_manual()
    assert controller.state().playing is False and display.last == ("show", "john 3:16")


# ----------------------------------------------------------- navigation
def test_next_previous_route_to_slides_then_back_to_the_bible(coord, controller, display, clock):
    start(coord, controller)
    coord.present_manual(hymn())
    assert coord.next() is True and display.last == ("slide", "Amazing Grace 2/3")
    assert coord.next() is True and display.last == ("slide", "Amazing Grace 3/3")
    before = controller.state()
    assert coord.next() is False                           # last slide: operator presses End
    assert controller.state() == before                    # Bible index untouched
    assert coord.previous() is True and display.last == ("slide", "Amazing Grace 2/3")
    coord.end_manual()
    clock.advance(0); coord.next()                         # now routes to the controller again
    assert display.last == ("show", "john 3:17")


def test_pause_play_restart_are_ignored_while_a_hymn_is_showing(coord, controller, display, clock):
    start(coord, controller)
    coord.present_manual(hymn())
    assert (coord.play(), coord.pause(), coord.restart()) == (False, False, False)
    clock.advance(100); controller.tick()
    assert controller.state().playing is False


# -------------------------------------------------------- return policy
def test_policy_show_bible_paused(controller, display, clock):
    c = PresentationCoordinator(controller, display, ReturnPolicy.SHOW_BIBLE_PAUSED)
    start(c, controller)
    c.present_manual(hymn()); c.end_manual()
    assert display.last == ("show", "john 3:16") and controller.state().playing is False


def test_policy_idle_then_play_reshows_the_preserved_verse(controller, display, clock):
    c = PresentationCoordinator(controller, display, ReturnPolicy.IDLE)
    start(c, controller)
    clock.advance(4); controller.tick()
    c.present_manual(hymn()); c.end_manual()
    assert display.last == ("clear",) and c.mode is DisplayMode.IDLE
    assert controller.state().playing is False
    c.play()
    assert display.last == ("show", "john 3:16") and c.mode is DisplayMode.BIBLE
    assert controller.snapshot().remaining_seconds == pytest.approx(6.0)


def test_clear_display_during_a_hymn_leaves_the_bible_paused(coord, controller, display, clock):
    start(coord, controller)
    coord.present_manual(hymn())
    coord.clear_display()
    assert display.last == ("clear",) and coord.mode is DisplayMode.IDLE
    assert controller.state().playing is False


def test_clear_display_during_bible_pauses_and_preserves_remaining_time(
    coord, controller, display, clock
):
    start(coord, controller)
    clock.advance(4)
    controller.tick()
    remaining_before_clear = controller.snapshot().remaining_seconds
    assert remaining_before_clear == pytest.approx(6.0)

    coord.clear_display()

    assert display.last == ("clear",)
    assert coord.mode is DisplayMode.IDLE
    assert controller.state().playing is False
    assert controller.snapshot().remaining_seconds == pytest.approx(6.0)

    # Time passing must not advance the hidden Bible timeline or repopulate the screen.
    clock.advance(60)
    controller.tick()
    assert display.last == ("clear",)
    assert controller.state().playing is False
    assert controller.snapshot().remaining_seconds == pytest.approx(6.0)

    # Explicit Play restores the preserved verse and resumes its remaining time.
    coord.play()
    assert display.last == ("show", "john 3:16")
    assert coord.mode is DisplayMode.BIBLE
    assert controller.state().playing is True
    assert controller.snapshot().remaining_seconds == pytest.approx(6.0)


def test_bible_finishing_clears_the_screen(coord, controller, display, clock):
    start(coord, controller)
    clock.advance(18); controller.tick()
    assert display.last == ("clear",) and coord.mode is DisplayMode.IDLE
    assert coord.monitor_state().countdown == "Completed"


def test_ending_a_hymn_after_the_bible_finished_leaves_a_blank_screen(coord, controller, display, clock):
    start(coord, controller)
    clock.advance(18); controller.tick()
    coord.present_manual(hymn()); coord.end_manual()
    assert display.last == ("clear",) and controller.state().playing is False


# ------------------------------------------------------ stale / errors
def test_stale_request_cannot_overwrite_a_newer_one(coord, display):
    old = coord.request_token()
    new = coord.request_token()
    assert coord.present_manual(hymn("Old"), token=old) is False     # late async result
    assert display.calls == []
    assert coord.present_manual(hymn("New"), token=new) is True
    assert display.last == ("slide", "New 1/3")


def test_a_direct_present_supersedes_pending_tokens(coord):
    pending = coord.request_token()
    coord.present_manual(hymn("Direct"))
    assert coord.present_manual(hymn("Late"), token=pending) is False


def test_display_without_show_slide_gives_a_clear_error(controller):
    c = PresentationCoordinator(controller, ConsoleDisplay())
    with pytest.raises(PresentationError, match="show_slide"):
        c.present_manual(hymn())


def test_an_ended_session_is_rejected(coord):
    s = hymn(); s.end()
    with pytest.raises(PresentationError, match="ended"):
        coord.present_manual(s)


def test_coordinator_refuses_to_be_driven_from_another_thread(controller, display):
    c = PresentationCoordinator(controller, display)
    errors = []

    def worker():
        try:
            c.present_manual(hymn())
        except RuntimeError as e:
            errors.append(str(e))
    t = threading.Thread(target=worker); t.start(); t.join()
    assert errors and "GUI thread" in errors[0]
    assert display.calls == []                              # nothing reached the display


def test_thread_guard_can_be_disabled(controller, display):
    c = PresentationCoordinator(controller, display, enforce_thread=False)
    t = threading.Thread(target=lambda: c.present_manual(hymn())); t.start(); t.join()
    assert display.last == ("slide", "Amazing Grace 1/3")


# --------------------------------------------------------- monitor
def test_monitor_when_nothing_is_active(coord):
    m = coord.monitor_state()
    assert (m.mode, m.status, m.countdown, m.headline) == ("idle", "Idle", "--:--", None)


def test_monitor_for_a_timed_bible_verse_and_its_pause(coord, controller, clock):
    start(coord, controller)
    clock.advance(4); controller.tick()
    m = coord.monitor_state()
    assert (m.status, m.headline, m.countdown, m.next_title) == ("Playing", "John 3:16", "00:06", "John 3:17")
    coord.pause()
    clock.advance(99)
    m = coord.monitor_state()
    assert (m.status, m.countdown) == ("Paused", "00:06")      # frozen, labelled Paused


def test_monitor_during_a_hymn_never_shows_a_bible_countdown_as_its_own(coord, controller, clock):
    start(coord, controller)
    clock.advance(4); controller.tick()
    coord.present_manual(hymn())
    m = coord.monitor_state()
    assert (m.mode, m.status, m.countdown) == ("manual_content", "Manual presentation", "Manual advance")
    assert m.headline == "Amazing Grace" and m.manual_progress == "Slide 1 of 3"
    assert m.bible_note == "Bible paused on John 3:16, 00:06 left"
    coord.next()
    assert coord.monitor_state().manual_progress == "Slide 2 of 3"


def test_monitor_state_is_read_only(coord):
    with pytest.raises(dataclasses.FrozenInstanceError):
        coord.monitor_state().countdown = "00:00"


def test_poll_monitor_only_reports_visible_changes(coord, controller, clock):
    start(coord, controller)
    first = coord.poll_monitor()
    assert first is not None and first.countdown == "00:10"
    assert coord.poll_monitor() is None                     # nothing changed
    clock.advance(0.5); controller.tick()
    assert coord.poll_monitor() is None                     # 9.5s still reads 00:10
    clock.advance(0.6); controller.tick()
    assert coord.poll_monitor().countdown == "00:09"        # whole-second boundary crossed
    coord.present_manual(hymn())
    assert coord.poll_monitor().countdown == "Manual advance"


def test_load_bible_resets_ownership_tracking(coord, controller, display, clock):
    start(coord, controller)
    coord.load_bible(timeline([("psalms", 23, 1, 5.0)]))
    coord.present_manual(hymn()); coord.end_manual()
    assert display.last == ("clear",)                       # no stale verse from the old sermon
