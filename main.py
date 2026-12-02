"""OpenVerse application entry point — integrated operator/preview/projector workspace."""
from __future__ import annotations

import logging
import shutil
import sys
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Qt
from PySide6.QtGui import QGuiApplication, QImageReader
from PySide6.QtWidgets import QApplication, QMessageBox

from presentation.verse_presenter import VersePresenter
from presentation.verse_splitter import split_long_verses
from presentation.display_group import DisplayGroup
from presentation.display_manager import list_screens, pick_default_audience_screen
from lookup.version_lookup import VersionLookup
from playback.controller import PlaybackController
from playback.coordinator import PresentationCoordinator, PresentationError
from ui.operator_window import OperatorWindow
from ui.audience_window import AudienceWindow
from ui.detection_worker import DetectionWorker
from scripture_detector.detector import ScriptureDetector
from transcription import transcribe_audio

from content import ContentLibrary, ManualPresentationSession, import_content_file

log = logging.getLogger(__name__)

PROJECT_DIR = Path(__file__).resolve().parent
WALLPAPER_DIR = PROJECT_DIR / "assets" / "wallpapers"
AUDIO_SOURCE: str | None = r"C:\Users\Joseph\Desktop\OpenVerse\sermon.mp3"


class _ImportWorker(QObject):
    """Runs file extraction away from the GUI thread."""

    finished = Signal(object)
    failed = Signal(str)
    completed = Signal()

    def __init__(self, path: str, pdf_mode: str):
        super().__init__()
        self.path = path
        self.pdf_mode = pdf_mode

    def run(self) -> None:
        try:
            item = import_content_file(self.path, pdf_mode=self.pdf_mode)
            self.finished.emit(item)
        except Exception as exc:
            log.exception("Content import failed")
            self.failed.emit(str(exc))
        finally:
            self.completed.emit()


def _copy_wallpaper_into_library(source_path: str) -> str:
    """Copy a selected wallpaper into the project so its path remains stable."""
    source = Path(source_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Wallpaper file does not exist: {source}")
    if source.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
        raise ValueError("Choose a JPG, JPEG or PNG wallpaper.")

    reader = QImageReader(str(source))
    reader.setAutoTransform(True)
    if not reader.canRead():
        raise ValueError(f"Qt cannot read this image: {reader.errorString()}")

    WALLPAPER_DIR.mkdir(parents=True, exist_ok=True)
    destination = WALLPAPER_DIR / f"{uuid.uuid4().hex}{source.suffix.lower()}"
    shutil.copy2(source, destination)
    return str(destination)


def _assign_projector_screen(projector: AudienceWindow, screen_index: int) -> bool:
    """Position the projector window without opening it."""
    screens = QGuiApplication.screens()
    if screen_index < 0 or screen_index >= len(screens):
        log.warning("Requested projector screen %s does not exist.", screen_index)
        return False

    target = screens[screen_index]
    was_visible = projector.isVisible()
    was_fullscreen = projector.isFullScreen()

    projector.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
    projector.winId()
    handle = projector.windowHandle()
    if handle is None:
        log.error("Could not obtain the projector QWindow handle.")
        return False

    handle.setScreen(target)
    projector.setGeometry(target.geometry())

    # Preserve the current visibility state when moving an already visible output.
    if was_fullscreen:
        projector.showFullScreen()
    elif was_visible:
        projector.show()

    return True


def _updated_profile_draft(draft, profile):
    """Apply a profile change and invalidate approval for the old revision."""
    return replace(
        draft,
        profile=profile,
        revision=draft.revision + 1,
        approved_revision=None,
        approved_at=None,
        modified_at=datetime.now(timezone.utc).isoformat(),
    )


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app = QApplication(sys.argv)

    presenter = VersePresenter(VersionLookup())
    controller = PlaybackController()
    library = ContentLibrary()

    # 1. Create separate live-monitor and projector surfaces.
    live_monitor = AudienceWindow(embedded=True)
    projector = AudienceWindow(embedded=False)

    # Only LIVE surfaces receive coordinator updates. Draft Preview is excluded.
    display_group = DisplayGroup(projector, live_monitor)
    coordinator = PresentationCoordinator(controller, display_group)

    operator = OperatorWindow(live_monitor=live_monitor, projector=projector)

    # 2. Select the default projector display without showing the projector.
    screens = list_screens()
    operator.populate_screens(screens)
    if screens:
        default_index = pick_default_audience_screen(screens)
        if default_index >= 0 and _assign_projector_screen(projector, default_index):
            projector.hide()

    operator.show()

    # 3. Existing Bible playback controls.
    operator.request_start.connect(coordinator.play)
    operator.request_pause.connect(coordinator.pause)
    operator.request_next.connect(coordinator.next)
    operator.request_previous.connect(coordinator.previous)
    operator.request_restart.connect(coordinator.restart)
    operator.request_clear.connect(coordinator.clear_display)
    operator.approve_event.connect(lambda event: controller.append([event]))

    # 4. Import content in a QThread; mutate widgets/library on the GUI thread.
    import_jobs: dict[int, tuple[QThread, _ImportWorker]] = {}

    def import_selected_file(path: str, pdf_mode: str) -> None:
        thread = QThread()
        worker = _ImportWorker(path, pdf_mode)
        worker.moveToThread(thread)

        def on_imported(item) -> None:
            try:
                library.save(item)
                operator.add_content_item(item)
                operator.set_status(f"Imported: {item.title}")
            except Exception as exc:
                log.exception("Could not save imported content")
                QMessageBox.warning(operator, "Import storage failed", str(exc))

        def on_import_failed(message: str) -> None:
            operator.set_status(f"Import failed: {message}")
            QMessageBox.warning(operator, "Import failed", message)

        worker.finished.connect(on_imported, Qt.ConnectionType.QueuedConnection)
        worker.failed.connect(on_import_failed, Qt.ConnectionType.QueuedConnection)
        worker.completed.connect(thread.quit)
        worker.completed.connect(worker.deleteLater)

        job_key = id(thread)
        import_jobs[job_key] = (thread, worker)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(lambda key=job_key: import_jobs.pop(key, None))
        thread.started.connect(worker.run)

        operator.set_status(f"Importing {Path(path).name}…")
        thread.start()

    operator.request_content_upload.connect(import_selected_file)

    try:
        for item in library.load_all():
            operator.add_content_item(item)
    except Exception:
        log.exception("Could not restore content library")
        operator.set_status("Some saved content could not be loaded.")

    # 5. Preview updates only the draft preview, never the audience display.
    def handle_preview_slide(index: int) -> None:
        draft = operator._draft
        if draft is None or not (0 <= index < len(draft.slides)):
            return

        from content.models import ManualSlide
        draft_slide = draft.slides[index]
        preview_slide = ManualSlide(
            slide_id=draft_slide.slide_id,
            title=draft.title,
            body=draft_slide.body,
            slide_number=index + 1,
            total_slides=len(draft.slides),
            kind=draft_slide.kind,
            image_path=draft_slide.image_path,
            page_number=draft_slide.page_number,
            source_block_indices=draft_slide.source_block_indices,
            blocks=draft_slide.blocks,
        )
        operator.preview_widget.show_preview(preview_slide, draft.profile)
        operator.set_status(
            f"Previewing slide {index + 1} of {len(draft.slides)} — not live."
        )

    operator.request_preview_slide.connect(handle_preview_slide)

    # 6. Profile selection: the supplied OperatorWindow signal emits a profile NAME.
    def apply_profile_to_current_draft(profile) -> None:
        draft = operator._draft
        if draft is None:
            operator.set_status("Load a draft before changing its typography.")
            return
        if draft.profile.to_dict() == profile.to_dict():
            return

        operator.set_draft(_updated_profile_draft(draft, profile))
        operator.set_status(
            "Presentation style updated. Review and approve the new draft."
        )

    def handle_profile_change(profile_name: str) -> None:
        from content.profiles import builtin_profiles
        profile = builtin_profiles().get(profile_name)
        if profile is None:
            operator.set_status(f"Unknown presentation profile: {profile_name}")
            return
        apply_profile_to_current_draft(profile)

    operator.request_profile_change.connect(handle_profile_change)

    # 7. Wallpaper support. See required UI/model/renderer changes below this file.
    def handle_wallpaper_selected(source_path: str) -> None:
        draft = operator._draft
        if draft is None:
            QMessageBox.information(
                operator, "No draft loaded",
                "Load a presentation before selecting its wallpaper.",
            )
            return

        try:
            managed_path = _copy_wallpaper_into_library(source_path)
            # PresentationProfile must define background_image.
            new_profile = replace(draft.profile, background_image=managed_path)
            apply_profile_to_current_draft(new_profile)
        except (TypeError, RuntimeError) as exc:
            log.exception("Wallpaper profile fields are not configured")
            QMessageBox.warning(
                operator,
                "Wallpaper support is not fully configured",
                "Add background_image, background_fit and "
                "background_overlay_opacity to PresentationProfile, and "
                "implement wallpaper painting in SlideRenderer.\n\n"
                f"Technical detail: {exc}",
            )
        except Exception as exc:
            log.exception("Could not apply wallpaper")
            QMessageBox.warning(operator, "Wallpaper failed", str(exc))

    # OperatorWindow must declare request_wallpaper_selected = Signal(str)
    # and emit it from its wallpaper file-picker button.
    operator.request_wallpaper_selected.connect(handle_wallpaper_selected)

    # 8. Approve, save and present.
    def handle_approve_draft(draft) -> None:
        if not draft.approved:
            operator.set_status("Approval failed: draft revision is not approved.")
            return
        try:
            library.save_draft(draft)
            operator.set_status(
                f"Approved revision {draft.revision}. Ready to present."
            )
        except Exception as exc:
            log.exception("Could not save approved draft")
            QMessageBox.warning(operator, "Approval storage failed", str(exc))

    operator.request_approve_draft.connect(handle_approve_draft)

    def handle_present_draft(draft) -> None:
        try:
            if not draft.approved:
                raise ValueError(
                    "This draft has changed since approval. "
                    "Review and approve it again before presenting."
                )

            # Do NOT instantiate DraftEditor here: its current constructor
            # calls _touch(), increments revision and invalidates approval.
            from content.builder import build_presentation_from_draft
            runtime = build_presentation_from_draft(draft)
            session = ManualPresentationSession(runtime)
            coordinator.present_manual(session)
            operator.set_status(
                f"Live: {draft.title} ({len(runtime.slides)} slides)."
            )
        except (ValueError, PresentationError) as exc:
            operator.set_status(f"Cannot present: {exc}")
            QMessageBox.warning(operator, "Cannot present", str(exc))
        except Exception as exc:
            log.exception("Presentation failed")
            operator.set_status(f"Presentation failed: {exc}")
            QMessageBox.warning(operator, "Presentation failed", str(exc))

    operator.request_present_content.connect(handle_present_draft)

    # Saving preserves work but does not approve or project it.
    def save_draft() -> None:
        draft = operator._draft
        if draft is None:
            operator.set_status("There is no draft to save.")
            return
        try:
            library.save_draft(draft)
            operator.set_status(
                "Draft saved. " + ("Approved." if draft.approved else "Not yet approved.")
            )
        except Exception as exc:
            log.exception("Draft save failed")
            QMessageBox.warning(operator, "Save failed", str(exc))

    operator.request_save_draft.connect(save_draft)
    operator.request_content_end.connect(coordinator.end_manual)

    # 9. Selecting the projector screen and showing it are separate actions.
    def choose_screen(index: int) -> None:
        if _assign_projector_screen(projector, index):
            operator.set_status(
                f"Projector assigned to screen {index}. Use Show Projector when ready."
            )
        else:
            operator.set_status(f"Could not assign projector to screen {index}.")

    operator.request_choose_audience_screen.connect(choose_screen)

    def show_projector() -> None:
        projector.showFullScreen()
        operator.set_status("Projector is visible.")

    def hide_projector() -> None:
        projector.hide()
        operator.set_status("Projector is hidden. Presentation state is retained.")

    operator.request_show_projector.connect(show_projector)
    operator.request_hide_projector.connect(hide_projector)

    # 10. One timer drives Bible playback and operator monitor updates.
    tick_timer = QTimer()
    tick_timer.setInterval(16)

    def playback_tick() -> None:
        controller.tick()
        monitor_state = coordinator.poll_monitor()
        if monitor_state is not None:
            operator.update_monitor(monitor_state)

    tick_timer.timeout.connect(playback_tick)
    tick_timer.start()

    # 11. Existing Scripture detection behaviour retained.
    detector = ScriptureDetector()

    def transcribe(path: str):
        return transcribe_audio(
            filename=path,
            model_name="small",
            mode="auto",
            language="en",
        )

    detection_worker = DetectionWorker(
        transcribe_fn=transcribe,
        detect_text_fn=lambda text: detector.detect(text),
        detect_segments_fn=lambda segments: detector.detect_segments(segments),
        audio_source=AUDIO_SOURCE,
    )

    def on_refs(refs) -> None:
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

    detection_worker.references_detected.connect(on_refs)
    detection_worker.error.connect(
        lambda message: operator.set_status(f"Detection error: {message}")
    )
    detection_worker.stopped.connect(
        lambda: operator.set_status("Detection stopped.")
    )
    detection_worker.start()

    # 12. Clean shutdown.
    def shutdown() -> None:
        tick_timer.stop()
        detection_worker.stop()
        detection_worker.wait(2000)
        for thread, _worker in list(import_jobs.values()):
            if thread.isRunning():
                thread.quit()
                thread.wait(2000)

    app.aboutToQuit.connect(shutdown)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
