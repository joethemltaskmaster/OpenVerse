"""OpenVerse application entry point — integrated operator/preview/projector workspace."""
from __future__ import annotations

import logging
import os
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from PySide6.QtGui import QWindow
from dotenv import dotenv_values, load_dotenv

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot, Qt
from PySide6.QtGui import QGuiApplication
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

from content.upload_policy import validate_draft_upload, UnsupportedUploadError
from content import ContentLibrary, ManualPresentationSession, import_content_file
from content.songbook_models import Songbook

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------
# ENVIRONMENT CONFIGURATION
# ---------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent
ENV_FILE = PROJECT_ROOT / ".env"

if ENV_FILE.is_file():
    # Read values from the project's actual .env file.
    _dotenv_values = dotenv_values(ENV_FILE)

    # Load .env values without overriding non-empty system variables.
    load_dotenv(dotenv_path=ENV_FILE, override=False)

    # Handle environment variables that exist but are empty.
    # An empty system variable can otherwise prevent load_dotenv
    # from populating the corresponding .env value.
    for _key in (
        "OPENVERSE_DEVICE",
        "OPENVERSE_COLAB_URL",
        "OPENVERSE_COLAB_TOKEN",
    ):
        if not os.environ.get(_key, "").strip():
            _value = _dotenv_values.get(_key)

            if _value and _value.strip():
                os.environ[_key] = _value.strip()

else:
    log.warning(
        "OpenVerse environment file not found: %s",
        ENV_FILE,
    )

AUDIO_SOURCE: str | None = r"C:\Users\Joseph\Desktop\OpenVerse\sermon.mp3"


# ---------------------------------------------------------------------
# IMPORT WORKER
# ---------------------------------------------------------------------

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
            item = import_content_file(
                self.path,
                pdf_mode=self.pdf_mode,
            )
            self.finished.emit(item)

        except Exception as exc:
            log.exception("Content import failed")
            self.failed.emit(str(exc))

        finally:
            self.completed.emit()


# ---------------------------------------------------------------------
# IMPORT RESULT HANDLER
# ---------------------------------------------------------------------

class _ImportUiHandler(QObject):
    """Receives import results on the GUI thread and updates widgets safely."""

    def __init__(
        self,
        library: ContentLibrary,
        operator: OperatorWindow,
        source_path: str,
    ):
        # The handler is created on the GUI thread and parented to the operator.
        super().__init__(operator)

        self.library = library
        self.operator = operator
        self.source_path = source_path

    @Slot(object)
    def handle_imported(self, result) -> None:
        try:
            if isinstance(result, Songbook):
                self.library.save_songbook(result)
                self.operator.add_songbook(result)

                self.operator.set_status(
                    f"Imported songbook: {result.title} "
                    f"({result.song_count} songs)."
                )
                return

            # Non-songbook imports retain the existing single ContentItem path.
            if result is None or isinstance(result, list):
                raise TypeError(
                    "Importer returned an unsupported collection. "
                    "Expected a Songbook or one ContentItem."
                )

            self.library.save(result)
            self.operator.add_content_item(result)

            self.operator.set_status(f"Imported: {result.title}")

        except Exception as exc:
            log.exception("Could not save imported content")

            QMessageBox.warning(
                self.operator,
                "Import storage failed",
                str(exc),
            )

    @Slot(str)
    def handle_import_failed(self, message: str) -> None:
        self.operator.set_status(f"Import failed: {message}")

        QMessageBox.warning(
            self.operator,
            "Import failed",
            message,
        )


# ---------------------------------------------------------------------
# REUSABLE IMPORT JOB
# ---------------------------------------------------------------------

def start_import_job(
    path: str,
    pdf_mode: str,
    *,
    library: ContentLibrary,
    operator: OperatorWindow,
    import_jobs: dict,
    worker_class=None,
):
    """
    Validate and start a background content-import job.

    Responsibilities:
        1. Validate the selected file.
        2. Reject unsupported uploads.
        3. Create a QThread.
        4. Move the import worker into that thread.
        5. Route results back to the GUI thread.
        6. Track the running import job.
        7. Clean up the thread and handler after completion.
    """

    # 1. Validate the upload before starting background work.
    try:
        validate_draft_upload(path)

    except UnsupportedUploadError as exc:
        if operator:
            QMessageBox.warning(
                operator,
                "Unsupported file",
                str(exc),
            )

            operator.set_status(f"Import rejected: {exc}")

        return None

    # 2. Create the worker thread.
    thread = QThread()

    worker = (
        worker_class(path, pdf_mode)
        if worker_class
        else _ImportWorker(path, pdf_mode)
    )

    # 3. Create the GUI-thread result handler.
    ui_handler = _ImportUiHandler(
        library,
        operator,
        path,
    )

    # 4. Move the worker into the background thread.
    worker.moveToThread(thread)

    # 5. Deliver import results safely to the GUI thread.
    worker.finished.connect(
        ui_handler.handle_imported,
        Qt.ConnectionType.QueuedConnection,
    )

    worker.failed.connect(
        ui_handler.handle_import_failed,
        Qt.ConnectionType.QueuedConnection,
    )

    # 6. Stop the thread after the worker finishes.
    worker.completed.connect(thread.quit)

    # Schedule the worker for deletion.
    worker.completed.connect(worker.deleteLater)

    # 7. Track this import job.
    job_key = id(thread)

    import_jobs[job_key] = (
        thread,
        worker,
        ui_handler,
    )

    # 8. Clean up after the thread finishes.
    thread.finished.connect(thread.deleteLater)
    thread.finished.connect(ui_handler.deleteLater)

    thread.finished.connect(
        lambda key=job_key: import_jobs.pop(key, None)
    )

    # 9. Start the worker when the thread starts.
    thread.started.connect(worker.run)

    operator.set_status(
        f"Importing {Path(path).name}…"
    )

    thread.start()

    return thread


# ---------------------------------------------------------------------
# PROJECTOR DISPLAY MANAGEMENT
# ---------------------------------------------------------------------

def _assign_projector_screen(
    projector: AudienceWindow,
    screen_index: int,
) -> bool:
    """Position the projector window without opening it."""

    screens = QGuiApplication.screens()

    if screen_index < 0 or screen_index >= len(screens):
        log.warning(
            "Requested projector screen %s does not exist.",
            screen_index,
        )
        return False

    target = screens[screen_index]

    was_visible = projector.isVisible()
    was_fullscreen = projector.showFullScreen() if callable(projector.showFullScreen) else True

    # QWidget projectors need WA_NativeWindow + windowHandle().
    # QWindow projectors (QQuickView) have setScreen() directly.
    if isinstance(projector, QWindow):
        projector.setScreen(target)
    else:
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


# ---------------------------------------------------------------------
# MAIN APPLICATION
# ---------------------------------------------------------------------

def _make_projector() -> tuple:
    """Return (projector_instance, renderer_name).

    Default: "qml"    → QmlAudienceWindow, name "QML".
    Opt-in:  "widget" → AudienceWindow(embedded=False), name "QWidget".

    Auto-fallback: if QML cannot be constructed or its QML file fails to
    load, return the QWidget projector with name "QWidget (fallback)".
    Callers can log / display the fallback name; the app always has a
    working projector.
    """
    import os
    renderer = os.environ.get("OPENVERSE_RENDERER", "qml").lower().strip()

    if renderer == "widget":
        log.info("Projector renderer: QWidget (OPENVERSE_RENDERER=widget)")
        return AudienceWindow(embedded=False), "QWidget"

    # Default path: QML
    try:
        from presentation.qml_audience import QmlAudienceWindow
        w = QmlAudienceWindow()
        if not w.qml_ready:
            raise RuntimeError(
                f"QML loaded but not Ready: {w.qml_errors}"
            )
        log.info("Projector renderer: QML (default)")
        return w, "QML"
    except Exception as exc:
        log.warning(
            "QML projector unavailable (%s). Falling back to QWidget.", exc
        )
        return AudienceWindow(embedded=False), "QWidget (fallback)"

def main() -> None:

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    app = QApplication(sys.argv)

    presenter = VersePresenter(VersionLookup())
    controller = PlaybackController()
    library = ContentLibrary()

    global_background_profile = library.load_global_profile()

    # 1. Create separate live-monitor and projector surfaces.
    live_monitor = AudienceWindow(embedded=True)
    projector, projector_renderer = _make_projector()

    projector_renderer = (
        "QML"
        if projector.__class__.__name__ == "QmlAudienceWindow"
        else "QWidget"
    )

    # Only LIVE surfaces receive coordinator updates.
    # Draft Preview is excluded.
    display_group = DisplayGroup(
        projector,
        live_monitor,
        global_background_profile,
    )

    coordinator = PresentationCoordinator(
        controller,
        display_group,
    )

    operator = OperatorWindow(
        live_monitor=live_monitor,
        projector=projector,
    )

    operator.set_global_background(global_background_profile)

    if hasattr(projector, "navigate_previous"):
        projector.navigate_previous.connect(coordinator.previous)
        projector.navigate_next.connect(coordinator.next)

    # 2. Select the default projector display without showing the projector.
    screens = list_screens()
    default_index = pick_default_audience_screen(screens)

    operator.populate_screens(
        screens,
        selected_index=default_index,
    )

    if screens:
        if _assign_projector_screen(projector, default_index):
            projector.hide()

    operator.show()

    preview_renderer = "QML" if operator.preview_widget.__class__.__name__ == "QmlPreviewWindow" else "QWidget"
    operator.set_renderer_info(projector=projector_renderer, preview=preview_renderer)

    # 3. Existing Bible playback controls.
    operator.request_start.connect(coordinator.play)
    operator.request_pause.connect(coordinator.pause)
    operator.request_next.connect(coordinator.next)
    operator.request_previous.connect(coordinator.previous)
    operator.request_restart.connect(coordinator.restart)
    operator.request_clear.connect(coordinator.clear_display)

    operator.approve_event.connect(
        lambda event: controller.append([event])
    )

    # -----------------------------------------------------------------
    # 4. CONTENT IMPORT
    # -----------------------------------------------------------------

    import_jobs: dict[int, tuple] = {}

    def import_selected_file(
        path: str,
        pdf_mode: str,
    ) -> None:

        start_import_job(
            path,
            pdf_mode,
            library=library,
            operator=operator,
            import_jobs=import_jobs,
            worker_class=_ImportWorker,
        )

    operator.request_content_upload.connect(import_selected_file)

    # Restore saved content.
    try:
        migrated = library.migrate_legacy_vpc_items()

        for songbook in library.load_songbooks():
            operator.add_songbook(songbook)

        for item in library.load_all():
            operator.add_content_item(item)

        if migrated:
            operator.set_status(
                f"Grouped {migrated} legacy song entries into songbooks."
            )

    except Exception:
        log.exception("Could not restore content library")
        operator.set_status("Some saved content could not be loaded.")

    # -----------------------------------------------------------------
    # 5. DRAFT PREVIEW
    # -----------------------------------------------------------------

    def handle_preview_slide(index: int) -> None:
        draft = operator._draft
        if draft is None:
            return
        # If the requested index is stale (e.g. the draft shrank), fall back to 0
        if not (0 <= index < len(draft.slides)):
            if not draft.slides:
                return
            index = 0

        from content.models import ManualSlide
        draft_slide = draft.slides[index]
        source_meta = next(
            (
                block.source_meta
                for block in draft_slide.blocks
                if isinstance(block.source_meta, dict)
                   and block.source_meta.get("song_title")
            ),
            {},
        )

        preview_slide = ManualSlide(
            slide_id=draft_slide.slide_id,
            title=source_meta.get("song_title") or draft.title,
            body=draft_slide.body,
            slide_number=index + 1,
            total_slides=len(draft.slides),
            kind=draft_slide.kind,
            image_path=draft_slide.image_path,
            page_number=draft_slide.page_number,
            source_block_indices=draft_slide.source_block_indices,
            blocks=draft_slide.blocks,
        )
        preview_profile = display_group.profile_for_manual(draft.profile)
        operator.preview_widget.show_preview(preview_slide, preview_profile)
        operator.set_status(
            f"Previewing slide {index + 1} of {len(draft.slides)} — not live."
        )

    operator.request_preview_slide.connect(handle_preview_slide)

    # -----------------------------------------------------------------
    # 6. PROFILE / TYPOGRAPHY MANAGEMENT
    # -----------------------------------------------------------------

    def apply_profile_to_current_draft(profile) -> None:

        draft = operator._draft

        if draft is None:
            return

        # The background is application-global.
        # Do not store per-song wallpaper.
        profile = replace(
            profile,
            background_color=global_background_profile.background_color,
            background_image=global_background_profile.background_image,
            background_fit=global_background_profile.background_fit,
            background_overlay_opacity=(
                global_background_profile.background_overlay_opacity
            ),
        )

        if draft.profile.to_dict() == profile.to_dict():
            return

        # Apply the change through the operator's draft mutation mechanism.
        def mutate(d):

            new_d = replace(
                d,
                profile=profile,
                revision=d.revision + 1,
                approved_revision=None,
                approved_at=None,
                modified_at=datetime.now(timezone.utc).isoformat(),
            )

            return new_d, True

        operator._apply_draft_change(
            "Profile change",
            mutate,
        )

        operator.set_status(
            "Typography updated. Review and approve the revised draft."
        )

    def handle_profile_change(profile) -> None:

        if isinstance(profile, str):
            # Backward compatibility with older UI builds.
            from content.profiles import builtin_profiles

            profile = builtin_profiles().get(profile)

        if profile is None or not hasattr(profile, "to_dict"):
            operator.set_status(
                "Invalid presentation profile selection."
            )
            return

        apply_profile_to_current_draft(profile)

    operator.request_profile_change.connect(handle_profile_change)

    # -----------------------------------------------------------------
    # 7. GLOBAL BACKGROUND MANAGEMENT
    # -----------------------------------------------------------------

    def apply_global_background(profile) -> None:
        nonlocal global_background_profile

        global_background_profile = replace(
            global_background_profile,
            background_color=profile.background_color,
            background_image=profile.background_image,
            background_fit=profile.background_fit,
            background_overlay_opacity=profile.background_overlay_opacity,
        )

        display_group.set_global_background(
            global_background_profile
        )

        library.save_global_profile(
            global_background_profile
        )

        operator.set_global_background(
            global_background_profile
        )

        # Refresh current Preview using its own typography profile
        # and the newly selected global background.
        if operator._draft is not None:
            row = operator.current_draft_slide_index()
            if row is not None:
                handle_preview_slide(row)
            else:
                show_bg = getattr(operator.preview_widget, "show_background", None)
                if callable(show_bg):
                    show_bg(global_background_profile)
        else:
            show_bg = getattr(operator.preview_widget, "show_background", None)
            if callable(show_bg):
                show_bg(global_background_profile)

        operator.set_status(
            "Global presentation background updated for hymns and Bible verses."
        )

    operator.request_background_change.connect(
        apply_global_background
    )

    def handle_wallpaper_selected(source_path: str) -> None:

        try:
            managed_path = library.import_wallpaper(source_path)

            updated = replace(
                global_background_profile,
                background_image=managed_path,
            )

            apply_global_background(updated)

        except Exception as exc:
            log.exception("Could not apply global wallpaper")

            QMessageBox.warning(
                operator,
                "Wallpaper failed",
                str(exc),
            )

    operator.request_wallpaper_selected.connect(
        handle_wallpaper_selected
    )

    # -----------------------------------------------------------------
    # 8. APPROVAL, SAVING AND PRESENTATION
    # -----------------------------------------------------------------

    def handle_approve_draft(draft) -> None:

        if not draft.approved:
            operator.set_status(
                "Approval failed: draft revision is not approved."
            )
            return

        try:
            library.save_draft(draft)

            operator.set_status(
                f"Approved revision {draft.revision}. Ready to present."
            )

        except Exception as exc:
            log.exception("Could not save approved draft")

            QMessageBox.warning(
                operator,
                "Approval storage failed",
                str(exc),
            )

    operator.request_approve_draft.connect(handle_approve_draft)

    def handle_present_draft(draft) -> None:

        try:
            if not draft.approved:
                raise ValueError(
                    "This draft has changed since approval. "
                    "Review and approve it again before presenting."
                )

            # Do NOT instantiate DraftEditor here.
            # Its current constructor calls _touch(), increments revision
            # and invalidates approval.
            from content.builder import build_presentation_from_draft

            runtime = build_presentation_from_draft(draft)

            session = ManualPresentationSession(runtime)

            coordinator.present_manual(session)

            operator.set_status(
                f"Live: {draft.title} ({len(runtime.slides)} slides)."
            )

        except (ValueError, PresentationError) as exc:

            operator.set_status(f"Cannot present: {exc}")

            QMessageBox.warning(
                operator,
                "Cannot present",
                str(exc),
            )

        except Exception as exc:
            log.exception("Presentation failed")

            operator.set_status(
                f"Presentation failed: {exc}"
            )

            QMessageBox.warning(
                operator,
                "Presentation failed",
                str(exc),
            )

    operator.request_present_content.connect(handle_present_draft)

    # -----------------------------------------------------------------
    # DIRECT SELECTED-SLIDE PRESENTATION
    # -----------------------------------------------------------------

    def runtime_slide_at(draft, index):

        from content.builder import build_presentation_from_draft

        runtime = build_presentation_from_draft(draft)

        if not 0 <= index < len(runtime.slides):
            raise IndexError(
                "Selected slide is outside the current draft."
            )

        return runtime, runtime.slides[index]

    def handle_present_selected_slide(index: int) -> None:

        try:
            draft = operator._draft

            if draft is None or not draft.approved:
                raise ValueError(
                    "Approve the current draft revision before presenting."
                )

            runtime, _slide = runtime_slide_at(draft, index)

            session = ManualPresentationSession(
                runtime,
                start_index=index,
            )

            coordinator.present_manual(session)

            operator.set_status(
                f"Presented slide {index + 1} directly to Live."
            )

        except Exception as exc:
            log.exception("Direct selected-slide presentation failed")

            QMessageBox.warning(
                operator,
                "Cannot present selected slide",
                str(exc),
            )

    operator.request_present_selected_slide.connect(
        handle_present_selected_slide
    )

    # -----------------------------------------------------------------
    # UPDATE THE CURRENTLY LIVE SLIDE
    # -----------------------------------------------------------------

    def handle_update_live(index: int) -> None:

        try:
            draft = operator._draft

            if draft is None or not draft.approved:
                raise ValueError(
                    "Approve the edited draft revision before updating Live."
                )

            runtime, slide = runtime_slide_at(draft, index)

            if not coordinator.update_manual_slide(
                slide,
                runtime.profile,
            ):
                raise ValueError(
                    "The selected slide is not the slide currently live. "
                    "Present it first, or select the live slide."
                )

            operator.set_status(
                "Live slide refreshed with the approved revision."
            )

        except Exception as exc:
            QMessageBox.warning(
                operator,
                "Cannot update Live",
                str(exc),
            )

    operator.request_update_live.connect(handle_update_live)

    # -----------------------------------------------------------------
    # SAVE DRAFT
    # -----------------------------------------------------------------

    # def save_draft() -> None:

        # draft = operator._draft

        # if draft is None:
        #     operator.set_status("There is no draft to save.")
        #     return

        # try:
        #     library.save_draft(draft)

            # operator.set_status(
            #     "Draft saved. "
            #     + ("Approved." if draft.approved else "Not yet approved.")
            # )

        # except Exception as exc:
        #     log.exception("Draft save failed")

            # QMessageBox.warning(
            #     operator,
            #     "Save failed",
            #     str(exc),
            # )

    # operator.request_save_draft.connect(save_draft)

    operator.request_content_end.connect(coordinator.end_manual)

    # -----------------------------------------------------------------
    # 9. PROJECTOR SCREEN MANAGEMENT
    # -----------------------------------------------------------------

    def choose_screen(index: int) -> None:

        if _assign_projector_screen(projector, index):

            operator.set_status(
                f"Projector assigned to screen {index}. "
                "Use Show Projector when ready."
            )

        else:
            operator.set_status(
                f"Could not assign projector to screen {index}."
            )

    operator.request_choose_audience_screen.connect(choose_screen)

    def show_projector() -> None:
        projector.showFullScreen()
        # QWindow has requestActivate; QWidget has raise_ + activateWindow
        if hasattr(projector, "requestActivate"):
            projector.requestActivate()
        else:
            projector.raise_()
            projector.activateWindow()
        operator.set_status("Projector is visible.")

    def hide_projector() -> None:

        projector.hide()

        operator.set_status(
            "Projector is hidden. Presentation state is retained."
        )

    operator.request_show_projector.connect(show_projector)
    operator.request_hide_projector.connect(hide_projector)

    # -----------------------------------------------------------------
    # 10. PLAYBACK MONITOR TIMER
    # -----------------------------------------------------------------

    tick_timer = QTimer()
    tick_timer.setInterval(16)

    def playback_tick() -> None:

        controller.tick()

        monitor_state = coordinator.poll_monitor()

        if monitor_state is not None:
            operator.update_monitor(monitor_state)

    tick_timer.timeout.connect(playback_tick)
    tick_timer.start()

    # -----------------------------------------------------------------
    # 11. SCRIPTURE DETECTION / BACKEND RESOLUTION
    # -----------------------------------------------------------------

    detector = ScriptureDetector()

    # Resolve the transcription backend once. Imports are deliberately lazy:
    # a missing ASR dependency must not prevent the presentation interface
    # from starting.
    try:
        import ctranslate2

        from transcription import (
            BackendUnavailable,
            TranscriptionService,
            resolve_backend,
            set_service,
        )

        try:
            _decision = resolve_backend(
                os.environ,
                ctranslate2.get_cuda_device_count,
            )
            log.info(
                "Backend: %s/%s (%s) — %s",
                _decision.device,
                _decision.compute_type or "-",
                _decision.source,
                _decision.reason,
            )
        except BackendUnavailable as exc:
            log.error("Backend resolution failed: %s", exc)
            QMessageBox.warning(
                operator,
                "Transcription unavailable",
                f"{exc}\n\nOpenVerse will run without automatic transcription this session.",
            )
            _decision = None
    except Exception as exc:
        # Optional ASR imports must not prevent the presentation interface
        # from starting.
        log.exception("Transcription backend imports failed")
        QMessageBox.warning(
            operator,
            "Transcription unavailable",
            f"{exc}\n\nOpenVerse will run without automatic transcription this session.",
        )
        _decision = None

    transcription_service: Optional[TranscriptionService] = None
    if _decision is not None:
        try:
            transcription_service = TranscriptionService(
                _decision,
                model_name="small",
            )
            set_service(transcription_service)
        except Exception as exc:
            log.exception("TranscriptionService construction failed")
            QMessageBox.warning(
                operator,
                "Transcription disabled",
                f"Transcription could not be initialised:\n{exc}",
            )
            transcription_service = None

    detection_worker = None

    if transcription_service is not None:
        detection_worker = DetectionWorker(
            detect_text_fn=lambda text: detector.detect(text),
            detect_segments_fn=lambda segments: detector.detect_segments(segments),
            audio_source=AUDIO_SOURCE,
            service=transcription_service,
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
            lambda message: operator.set_status(
                f"Detection error: {message}"
            )
        )
        detection_worker.stopped.connect(
            lambda: operator.set_status("Detection stopped.")
        )

        detection_worker.start()
    else:
        operator.set_status(
            "Automatic transcription disabled (see startup message)."
        )

    # -----------------------------------------------------------------
    # 12. CLEAN SHUTDOWN
    # -----------------------------------------------------------------

    def shutdown() -> None:
        tick_timer.stop()

        if detection_worker is not None:
            detection_worker.stop()
            detection_worker.wait(2000)

        for thread, _worker, _handler in list(import_jobs.values()):
            if thread.isRunning():
                thread.quit()
                thread.wait(2000)

    app.aboutToQuit.connect(shutdown)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()

