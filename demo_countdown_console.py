"""
REAL-TIME demo (about 14 s): Bible playback with the operator countdown,
including a pause and resume. Uses your real VersePresenter/PlaybackController;
only the reading pace is raised (300 WPM) so you don't wait minutes.

    python demo_countdown_console.py
"""
import time

from lookup.version_lookup import VersionLookup
from playback.controller import PlaybackController
from playback.coordinator import PresentationCoordinator
from playback.slide_display import ConsoleSlideDisplay
from presentation.verse_presenter import VersePresenter
from scripture_detector.models import ScriptureReference

presenter = VersePresenter(VersionLookup(), words_per_minute=300)
events = presenter.expand([ScriptureReference("john", 3, 16, 17)])
for e in events:
    print(f"  planned: {e.book} {e.chapter}:{e.verse}  display_at={e.display_at:5.2f}s  duration={e.duration_estimate:4.2f}s")

controller = PlaybackController(events)
coordinator = PresentationCoordinator(controller, ConsoleSlideDisplay())  # registers itself on the controller
controller.start()

t0, paused_once, resumed = time.monotonic(), False, False
while True:
    controller.tick()                    # the app's existing timer does this
    state = coordinator.poll_monitor()   # one extra line in that same slot
    now = time.monotonic() - t0
    if state:
        print(f"[{now:5.1f}s] {state.status:<9} {state.headline or '-':<11} "
              f"time remaining {state.countdown}   up next: {state.next_title or '-'}")
    if not paused_once and now > 2.0:
        print("        >>> operator presses PAUSE"); coordinator.pause(); paused_once = True; pause_at = now
    if paused_once and not resumed and now > pause_at + 3.0:
        print("        >>> operator presses PLAY (countdown continues from the frozen value)")
        coordinator.play(); resumed = True
    if controller.state().finished:
        print(f"[{now:5.1f}s] {coordinator.monitor_state().countdown}"); break
    time.sleep(0.05)
