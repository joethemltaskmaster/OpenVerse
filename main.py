"""OpenVerse application entry point."""
from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from presentation.verse_presenter import VersePresenter
from presentation.verse_splitter import split_long_verses
from lookup.version_lookup import VersionLookup
from playback.controller import PlaybackController
from playback.coordinator import PresentationCoordinator, PresentationError
from ui.audience_window import AudienceWindow
from ui.operator_window import OperatorWindow
from ui.detection_worker import DetectionWorker
from scripture_detector.detector import ScriptureDetector
from transcription import transcribe_audio

from content import build_presentation, ManualPresentationSession
from content.importer import import_content_file
from content.store import ContentLibrary

log = logging.getLogger(__name__)

AUDIO_SOURCE: str | None = (
    r"C:\Users\Joseph\Desktop\OpenVerse\sermon.mp3"
)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app = QApplication(sys.argv)

    presenter = VersePresenter(VersionLookup())
    controller = PlaybackController()
    audience = AudienceWindow()
    operator = OperatorWindow()
    coordinator = PresentationCoordinator(controller, audience)
    library = ContentLibrary()

    operator.show()

    # All playback/display commands pass through the coordinator.
    operator.request_start.connect(coordinator.play)
    operator.request_pause.connect(coordinator.pause)
    operator.request_next.connect(coordinator.next)
    operator.request_previous.connect(coordinator.previous)
    operator.request_restart.connect(coordinator.restart)
    operator.request_clear.connect(coordinator.clear_display)

    # Approved Bible events are appended to the controller's timeline.
    operator.approve_event.connect(lambda event: controller.append([event]))

    # Import and persist content; it is NOT displayed automatically.
    def import_selected_file(path: str):
        try:
            item = import_content_file(path)
            library.save(item)
            operator.add_content_item(item)
            operator.set_status(f"Added to content library: {item.title}")
        except Exception as exc:
            log.exception("Content import failed")
            operator.set_status(f"Import failed: {exc}")
            QMessageBox.warning(operator, "Content import failed", str(exc))

    operator.request_content_upload.connect(import_selected_file)

    # Restore the library on startup.
    for item in library.load_all():
        operator.add_content_item(item)

    # Present only when the operator explicitly selects an item.
    def present_selected_item(item):
        try:
            presentation = build_presentation(item)
            session = ManualPresentationSession(presentation)
            coordinator.present_manual(session)
            operator.set_status(f"Presenting: {item.title}")
        except (ValueError, PresentationError) as exc:
            operator.set_status(f"Cannot present content: {exc}")
            QMessageBox.warning(operator, "Cannot present content", str(exc))
        except Exception as exc:
            log.exception("Manual presentation failed")
            operator.set_status(f"Presentation failed: {exc}")
            QMessageBox.warning(operator, "Presentation failed", str(exc))

    operator.request_present_content.connect(present_selected_item)
    operator.request_content_next.connect(coordinator.next)
    operator.request_content_previous.connect(coordinator.previous)
    operator.request_content_end.connect(coordinator.end_manual)

    # The controller remains the only playback clock.
    tick_timer = QTimer()
    def playback_tick():
        controller.tick()
        monitor = coordinator.poll_monitor()
        if monitor is not None:
            operator.update_monitor(monitor)
    tick_timer.timeout.connect(playback_tick)
    tick_timer.start(16)

    detector = ScriptureDetector()

    def _transcribe(path: str):
        return transcribe_audio(
            filename=path,
            model_name="small",
            mode="auto",
            language="en",
        )

    worker = DetectionWorker(
        transcribe_fn=_transcribe,
        detect_text_fn=lambda text: detector.detect(text),
        detect_segments_fn=lambda segs: detector.detect_segments(segs),
        audio_source=AUDIO_SOURCE,
    )

    def on_refs(refs):
        events = presenter.expand(refs)
        events = split_long_verses(
            events,
            words_per_minute=presenter.words_per_minute,
            min_gap_seconds=presenter.min_gap_seconds,
            max_words_per_event=55,
        )
        if operator.is_auto_run():
            controller.append(events)
        else:
            for event in events:
                operator.enqueue(event)

    worker.references_detected.connect(on_refs)
    worker.error.connect(
        lambda message: operator.set_status(f"Detection error: {message}")
    )
    worker.stopped.connect(
        lambda: operator.set_status("Detection stopped.")
    )
    worker.start()

    def shutdown():
        worker.stop()
        worker.wait(2000)

    app.aboutToQuit.connect(shutdown)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
