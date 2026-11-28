"""
SCRIPTED demo (instant, deterministic): a hymn takes the Audience display in
the middle of a Bible verse, a reference is detected while it is showing, the
hymn is navigated and ended, and the Bible resumes with its preserved time.
Uses a fake clock so you can see the exact seconds.

    python demo_ownership.py
"""
import types

import playback.controller as controller_module
from content import ContentItem, ManualPresentationSession, build_presentation
from lookup.version_lookup import VersionLookup
from playback.controller import PlaybackController
from playback.coordinator import PresentationCoordinator
from playback.slide_display import ConsoleSlideDisplay
from presentation.verse_presenter import VersePresenter
from scripture_detector.models import ScriptureReference


class Clock:
    t = 0.0
    def monotonic(self): return self.t

clk = Clock()
controller_module.time = types.SimpleNamespace(monotonic=clk.monotonic)   # demo only


class QuietDisplay(ConsoleSlideDisplay):
    def show(self, e):        print(f"      AUDIENCE <- verse  {e.book} {e.chapter}:{e.verse}")
    def show_slide(self, s):  print(f"      AUDIENCE <- slide  {s.title} ({s.slide_number}/{s.total_slides}): {s.body.splitlines()[0]} ...")
    def clear(self):          print("      AUDIENCE <- (blank)")


def step(msg):
    m = coord.monitor_state()
    print(f"[t={clk.t:5.1f}s] {msg}\n      monitor: {m.status} | {m.headline} | {m.countdown}"
          + (f" | {m.manual_progress}" if m.manual_progress else "")
          + (f" | {m.bible_note}" if m.bible_note else "")
          + f" | pending Bible events: {m.pending_bible}")


presenter = VersePresenter(VersionLookup(), words_per_minute=150)
controller = PlaybackController(presenter.expand([ScriptureReference("john", 3, 16, 17)]))
coord = PresentationCoordinator(controller, QuietDisplay())
HYMN = "Amazing Grace, how sweet the sound\nThat saved a wretch like me\n\nI once was lost, but now am found\nWas blind, but now I see"
session = ManualPresentationSession(build_presentation(
    ContentItem("h1", "Amazing Grace", "hymn", HYMN, "h.txt", "x", "now", "now")))

controller.start(); controller.tick()
step("Bible playing John 3:16")
clk.t = 6.0; controller.tick()
step("6 seconds in; operator starts the hymn")
coord.present_manual(session)
step("hymn now owns the screen; Bible paused")
clk.t = 306.0; controller.tick()
step("5 minutes of singing later: Bible time must be unchanged")
planned = presenter.expand([ScriptureReference("john", 3, 16, 17)])
timeline_end = planned[-1].display_at + planned[-1].duration_estimate
late = presenter.expand(
    [ScriptureReference("psalms", 23, 1)]
)
controller.append(late)
step("preacher cites Psalm 23:1 during the hymn; retained, hymn not disturbed")
coord.next(); step("operator presses NEXT: hymn slide 2")
coord.end_manual(); step("operator ends the hymn: Bible verse re-shown, playing resumes")
clk.t += 4.0; controller.tick(); step("4 s later")
clk.t += controller.snapshot().remaining_seconds; controller.tick(); step("preserved time elapsed: next Bible event")
