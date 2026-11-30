"""OpenVerse application entry point."""
from __future__ import annotations

import logging
import sys
import threading

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QMessageBox

from presentation.verse_presenter import VersePresenter
from presentation.verse_splitter import split_long_verses
from lookup.version_lookup import VersionLookup
from playback.controller import PlaybackController
from playback.coordinator import PresentationCoordinator, PresentationError
from ui.audience_window import AudienceWindow
from ui.operator_window import OperatorWindow
from ui.detection_worker import DetectionWorker
from ui.preview_window import PreviewWindow
from scripture_detector.detector import ScriptureDetector
from transcription import transcribe_audio

from content import (
    ContentLibrary, DraftEditor, ManualPresentationSession,
    build_draft, import_content_file,
)
from presentation.display_manager import (
    list_screens, pick_default_audience_screen, move_window_to_screen,
)

log = logging.getLogger(__name__)

AUDIO_SOURCE: str | None = r"C:\Users\Joseph\Desktop\OpenVerse\sermon.mp3"


class _ImportWorker(QObject):
    finished = Signal(object)   # ContentItem
    failed = Signal(str)

    def __init__(self, path: str, pdf_mode: str):
        super().__init__()
        self.path = path
        self.pdf_mode = pdf_mode

    def run(self):
        try:
            item = import_content_file(self.path, pdf_mode=self.pdf_mode)
            self.finished.emit(item)
        except Exception as exc:
            log.exception("Import failed")
            self.failed.emit(str(exc))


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
    preview = PreviewWindow()
    coordinator = PresentationCoordinator(controller, audience)
    library = ContentLibrary()

    # ---- Screen setup --------------------------------------------------
    screens = list_screens()
    operator.populate_screens(screens)
    if screens:
        default = pick_default_audience_screen(screens)
        if default >= 0:
            audience.place_on_screen(default)

    operator.show()
    preview.show()

    # ---- Draft state ---------------------------------------------------
    current_draft = {"draft": None, "editor": None}
    active_content_id = {"id": None}

    # ---- Playback intents ----------------------------------------------
    operator.request_start.connect(coordinator.play)
    operator.request_pause.connect(coordinator.pause)
    operator.request_next.connect(coordinator.next)
    operator.request_previous.connect(coordinator.previous)
    operator.request_restart.connect(coordinator.restart)

    def clear_display():
        coordinator.clear_display()
        active_content_id["id"] = None
    operator.request_clear.connect(clear_display)
    operator.approve_event.connect(lambda e: controller.append([e]))

    # ---- Import (background thread) ------------------------------------
    def import_selected_file(path: str, pdf_mode: str):
        worker = _ImportWorker(path, pdf_mode)

        def on_ok(item):
            library.save(item)
            operator.add_content_item(item)
            operator.set_status(f"Imported: {item.title}")
        def on_err(msg):
            operator.set_status(f"Import failed: {msg}")
            QMessageBox.warning(operator, "Import failed", msg)

        worker.finished.connect(on_ok)
        worker.failed.connect(on_err)
        # QThread not needed; extraction is CPU-bound and short. Use Python
        # thread with signal marshalling — Qt queues cross-thread signals.
        t = threading.Thread(target=worker.run, daemon=True)
        t.start()
        # Prevent worker GC before signal delivery
        worker._t = t
        app._openverse_workers = getattr(app, "_openverse_workers", [])
        app._openverse_workers.append(worker)

    operator.request_content_upload.connect(import_selected_file)

    for item in library.load_all():
        operator.add_content_item(item)

    # ---- Draft review & approval ---------------------------------------
    def handle_preview_slide(index: int):
        draft = current_draft["draft"]
        if draft is None or index < 0 or index >= len(draft.slides):
            return
        from content.models import ManualSlide
        s = draft.slides[index]
        preview.show_preview(ManualSlide(
            slide_id=s.slide_id, title=draft.title, body=s.body,
            slide_number=index + 1, total_slides=len(draft.slides),
            kind=s.kind, image_path=s.image_path, page_number=s.page_number,
            source_block_indices=s.source_block_indices,
        ), draft.profile)
        operator.set_status(f"Previewing slide {index + 1} (not live).")

    operator.request_preview_slide.connect(handle_preview_slide)

    def handle_profile_change(name: str):
        draft = current_draft["draft"]
        if draft is None:
            return
        from content.profiles import builtin_profiles
        prof = builtin_profiles().get(name)
        if prof is None:
            return
        ed = DraftEditor(draft)
        ed.set_profile(prof)
        current_draft["draft"] = ed.draft
        operator.set_draft(ed.draft)
        operator.set_status("Profile changed. Re-approve before presenting.")

    operator.request_profile_change.connect(handle_profile_change)

    def handle_approve_draft(draft):
        library.save_draft(draft)
        current_draft["draft"] = draft
        operator.set_status("Approved and saved.")

    operator.request_approve_draft.connect(handle_approve_draft)

    def handle_present_draft(draft):
        try:
            ed = DraftEditor(draft)
            runtime = ed.to_runtime()
            session = ManualPresentationSession(runtime)
            coordinator.present_manual(session)
            active_content_id["id"] = draft.content_id
            # Adopt the draft's profile for audience rendering
            audience._current_profile = draft.profile
            operator.set_status(f"Presenting: {draft.title}")
        except (ValueError, PresentationError) as exc:
            operator.set_status(f"Cannot present: {exc}")
            QMessageBox.warning(operator, "Cannot present", str(exc))
        except Exception as exc:
            log.exception("Present failed")
            operator.set_status(f"Present failed: {exc}")

    operator.request_present_content.connect(handle_present_draft)

    def save_draft():
        draft = current_draft["draft"]
        if draft is None:
            return
        try:
            library.save_draft(draft)
            operator.set_status("Draft saved.")
        except Exception as exc:
            log.exception("Save failed")
            QMessageBox.warning(operator, "Save failed", str(exc))

    operator.request_save_draft.connect(save_draft)

    def end_manual_presentation():
        ended = coordinator.end_manual()
        if ended:
            active_content_id["id"] = None
        return ended

    operator.request_content_end.connect(end_manual_presentation)

    # ---- Screen selection ----------------------------------------------
    def choose_screen(index: int):
        if move_window_to_screen(audience, index):
            operator.set_status(f"Audience moved to screen {index}.")
        else:
            operator.set_status(f"Screen {index} unavailable.")

    operator.request_choose_audience_screen.connect(choose_screen)

    # ---- Detection tick -------------------------------------------------
    tick_timer = QTimer()
    def playback_tick():
        controller.tick()
        monitor = coordinator.poll_monitor()
        if monitor is not None:
            operator.update_monitor(monitor)
    tick_timer.timeout.connect(playback_tick)
    tick_timer.start(16)

    # ---- Scripture detection (unchanged) --------------------------------
    detector = ScriptureDetector()
    def _transcribe(path: str):
        return transcribe_audio(filename=path, model_name="small",
                                mode="auto", language="en")
    worker = DetectionWorker(
        transcribe_fn=_transcribe,
        detect_text_fn=lambda text: detector.detect(text),
        detect_segments_fn=lambda segs: detector.detect_segments(segs),
        audio_source=AUDIO_SOURCE,
    )

    def on_refs(refs):
        events = presenter.expand(refs)
        events = split_long_verses(
            events, words_per_minute=presenter.words_per_minute,
            min_gap_seconds=presenter.min_gap_seconds, max_words_per_event=55)
        if operator.is_auto_run():
            controller.append(events)
        else:
            for event in events:
                operator.enqueue(event)

    worker.references_detected.connect(on_refs)
    worker.error.connect(
        lambda message: operator.set_status(f"Detection error: {message}"))
    worker.stopped.connect(lambda: operator.set_status("Detection stopped."))
    worker.start()

    def shutdown():
        worker.stop()
        worker.wait(2000)

    app.aboutToQuit.connect(shutdown)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()