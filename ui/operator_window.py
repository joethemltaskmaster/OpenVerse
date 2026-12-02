
"""Operator workspace: left controls + right (Preview over Live Monitor)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from content.models import DraftPresentation, PresentationProfile
from content.profiles import builtin_profiles
from ui.preview_window import PreviewWindow


class OperatorWindow(QWidget):
    """Main operator workspace for controlling OpenVerse presentations."""

    # =========================================================
    # PLAYBACK SIGNALS
    # =========================================================

    request_start = Signal()
    request_pause = Signal()
    request_next = Signal()
    request_previous = Signal()
    request_restart = Signal()
    request_clear = Signal()

    approve_event = Signal(object)

    # =========================================================
    # CONTENT MANAGEMENT SIGNALS
    # =========================================================

    request_content_upload = Signal(str, str)
    request_present_content = Signal(object)
    request_content_end = Signal()
    request_content_delete = Signal(str)

    # =========================================================
    # DRAFT MANAGEMENT SIGNALS
    # =========================================================

    request_approve_draft = Signal(object)
    request_preview_slide = Signal(int)
    request_save_draft = Signal()

    # =========================================================
    # PROFILE AND TYPOGRAPHY SIGNALS
    # =========================================================

    request_profile_change = Signal(object)

    # =========================================================
    # WALLPAPER SIGNALS
    # =========================================================

    # Public signal consumed by main.py.
    # Carries the selected wallpaper file path.
    request_wallpaper_selected = Signal(str)

    # =========================================================
    # PROJECTOR / DISPLAY SIGNALS
    # =========================================================

    request_choose_audience_screen = Signal(int)
    request_show_projector = Signal()
    request_hide_projector = Signal()

    # =========================================================
    # INITIALIZATION
    # =========================================================

    def __init__(self, live_monitor: QWidget, projector: QWidget):
        super().__init__()

        self.setWindowTitle("OpenVerse — Operator Workspace")
        self.resize(1400, 900)
        self.setMinimumSize(1100, 700)

        self._pending = []
        self._draft: DraftPresentation | None = None

        self._current_profile: PresentationProfile = (
            PresentationProfile(name="Default")
        )

        self._profiles = builtin_profiles()

        self.preview_widget = PreviewWindow()
        self.live_monitor = live_monitor
        self.projector = projector

        # Main layout
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        top_splitter = QSplitter(Qt.Orientation.Horizontal)
        main_layout.addWidget(top_splitter, 1)

        # -----------------------------------------------------
        # LEFT: OPERATOR CONTROLS
        # -----------------------------------------------------

        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)

        left_inner = QWidget()
        left_layout = QVBoxLayout(left_inner)
        left_layout.setSpacing(8)

        left_layout.addWidget(self._build_playback_box())
        left_layout.addWidget(self._build_monitor_box())
        left_layout.addWidget(self._build_approval_box(), 1)
        left_layout.addWidget(self._build_draft_box(), 2)

        extras = QHBoxLayout()

        extras.addWidget(self._build_typography_box())
        extras.addWidget(self._build_screen_box())

        left_layout.addLayout(extras)

        left_scroll.setWidget(left_inner)
        top_splitter.addWidget(left_scroll)

        # -----------------------------------------------------
        # RIGHT: PREVIEW AND LIVE AUDIENCE MONITOR
        # -----------------------------------------------------

        right_splitter = QSplitter(Qt.Orientation.Vertical)

        right_splitter.addWidget(
            self._build_display_panel(
                "PREVIEW — NOT YET PROJECTED",
                self.preview_widget,
            )
        )

        right_splitter.addWidget(
            self._build_display_panel(
                "LIVE AUDIENCE OUTPUT",
                self.live_monitor,
            )
        )

        right_splitter.setSizes([420, 420])

        right_splitter.setStretchFactor(0, 1)
        right_splitter.setStretchFactor(1, 1)

        top_splitter.addWidget(right_splitter)

        top_splitter.setSizes([520, 880])

        top_splitter.setStretchFactor(0, 1)
        top_splitter.setStretchFactor(1, 2)

        # -----------------------------------------------------
        # STATUS BAR
        # -----------------------------------------------------

        self._status = QLabel("Ready.")

        self._status.setStyleSheet(
            "background-color: #1e1e1e; "
            "color: #fff; "
            "padding: 6px;"
        )

        main_layout.addWidget(self._status)

        self.set_playing(False)

    # =========================================================
    # PANEL BUILDERS
    # =========================================================

    def _build_display_panel(
        self,
        title: str,
        widget: QWidget,
    ) -> QGroupBox:

        panel = QGroupBox(title)

        layout = QVBoxLayout(panel)

        layout.setContentsMargins(2, 2, 2, 2)
        layout.addWidget(widget)

        return panel

    def _build_playback_box(self) -> QGroupBox:

        box = QGroupBox("Bible Playback")
        v = QVBoxLayout(box)

        # Navigation controls
        nav = QHBoxLayout()

        self._prev_btn = QPushButton("◀ Prev")
        self._next_btn = QPushButton("Next ▶")

        self._prev_btn.clicked.connect(
            self.request_previous.emit
        )

        self._next_btn.clicked.connect(
            self.request_next.emit
        )

        nav.addWidget(self._prev_btn)
        nav.addWidget(self._next_btn)

        # Playback controls
        ctrl = QHBoxLayout()

        self._start_btn = QPushButton("Start")
        self._pause_btn = QPushButton("Pause")
        self._restart_btn = QPushButton("Restart")
        self._clear_btn = QPushButton("Clear")

        self._start_btn.clicked.connect(
            self.request_start.emit
        )

        self._pause_btn.clicked.connect(
            self.request_pause.emit
        )

        self._restart_btn.clicked.connect(
            self.request_restart.emit
        )

        self._clear_btn.clicked.connect(
            self.request_clear.emit
        )

        for button in (
            self._start_btn,
            self._pause_btn,
            self._restart_btn,
            self._clear_btn,
        ):
            ctrl.addWidget(button)

        self._auto_mode = QCheckBox(
            "Auto-run (skip approval)"
        )

        v.addLayout(nav)
        v.addLayout(ctrl)
        v.addWidget(self._auto_mode)

        return box

    def _build_monitor_box(self) -> QGroupBox:

        box = QGroupBox("Playback Status")
        v = QVBoxLayout(box)

        self._monitor_headline = QLabel("Waiting")

        self._monitor_headline.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self._monitor_countdown = QLabel("--:--")

        self._monitor_countdown.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self._monitor_countdown.setStyleSheet(
            "font-size: 28px; "
            "font-weight: bold; "
            "color: #26965b;"
        )

        self._monitor_status = QLabel("Idle")

        self._monitor_status.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self._monitor_detail = QLabel("")
        self._monitor_detail.setWordWrap(True)

        v.addWidget(self._monitor_headline)
        v.addWidget(self._monitor_countdown)
        v.addWidget(self._monitor_status)
        v.addWidget(self._monitor_detail)

        return box

    def _build_approval_box(self) -> QGroupBox:

        box = QGroupBox("Pending Scripture Approval")
        v = QVBoxLayout(box)

        self._queue = QListWidget()
        self._queue.setMinimumHeight(100)

        self._approve_btn = QPushButton("Approve selected")

        self._approve_btn.clicked.connect(
            self._approve_selected
        )

        self._queue.itemDoubleClicked.connect(
            lambda _item: self._approve_selected()
        )

        v.addWidget(self._queue)
        v.addWidget(self._approve_btn)

        return box

    def _build_draft_box(self) -> QGroupBox:

        box = QGroupBox("Draft Review")
        v = QVBoxLayout(box)

        # Content upload controls
        top = QHBoxLayout()

        self._upload_btn = QPushButton("＋ Upload")

        self._upload_btn.clicked.connect(
            self._choose_content_file
        )

        self._pdf_mode = QComboBox()
        self._pdf_mode.addItems(["text", "page"])

        top.addWidget(self._upload_btn)
        top.addWidget(QLabel("PDF mode:"))
        top.addWidget(self._pdf_mode)

        v.addLayout(top)

        # Content library
        self._content_list = QListWidget()
        self._content_list.setMinimumHeight(80)

        self._content_list.itemDoubleClicked.connect(
            lambda _item: self._load_selected_content()
        )

        self._load_btn = QPushButton("Load selected")

        self._load_btn.clicked.connect(
            self._load_selected_content
        )

        v.addWidget(QLabel("Library:"))
        v.addWidget(self._content_list)
        v.addWidget(self._load_btn)

        # Draft slides
        self._draft_list = QListWidget()
        self._draft_list.setMinimumHeight(120)

        self._draft_list.itemClicked.connect(
            self._preview_clicked_slide
        )

        v.addWidget(QLabel("Draft slides:"))
        v.addWidget(self._draft_list)

        # Structural editing controls
        edit_row = QHBoxLayout()

        for label, action in (
            ("Split", "split"),
            ("Merge", "merge"),
            ("Up", "up"),
            ("Down", "down"),
            ("Edit", "edit"),
            ("Delete", "delete"),
        ):

            button = QPushButton(label)

            button.clicked.connect(
                lambda _checked=False, a=action:
                self._structural_action(a)
            )

            edit_row.addWidget(button)

        v.addLayout(edit_row)

        # Draft approval and presentation controls
        ctrl_row = QHBoxLayout()

        self._approve_draft_btn = QPushButton("Approve")
        self._present_btn = QPushButton("Present")
        self._end_btn = QPushButton("End")
        self._save_btn = QPushButton("Save")

        self._approve_draft_btn.clicked.connect(
            self._emit_approve_draft
        )

        self._present_btn.clicked.connect(
            self._emit_present
        )

        self._end_btn.clicked.connect(
            self.request_content_end.emit
        )

        self._save_btn.clicked.connect(
            self.request_save_draft.emit
        )

        ctrl_row.addWidget(self._approve_draft_btn)
        ctrl_row.addWidget(self._present_btn)
        ctrl_row.addWidget(self._end_btn)
        ctrl_row.addWidget(self._save_btn)

        v.addLayout(ctrl_row)

        return box

    def _build_typography_box(self) -> QGroupBox:

        box = QGroupBox("Typography / Background")
        v = QVBoxLayout(box)

        # Profile selection
        self._profile_combo = QComboBox()

        for name in self._profiles:
            self._profile_combo.addItem(name)

        self._profile_combo.currentTextChanged.connect(
            self._on_profile_combo_changed
        )

        v.addWidget(self._profile_combo)

        # Wallpaper controls
        wp_row = QHBoxLayout()

        self._wp_btn = QPushButton("Choose Wallpaper")
        self._wp_remove_btn = QPushButton("Remove")

        self._wp_btn.clicked.connect(
            self._choose_wallpaper
        )

        self._wp_remove_btn.clicked.connect(
            self._remove_wallpaper
        )

        wp_row.addWidget(self._wp_btn)
        wp_row.addWidget(self._wp_remove_btn)

        v.addLayout(wp_row)

        # Wallpaper fit mode
        fit_row = QHBoxLayout()

        self._fit_combo = QComboBox()
        self._fit_combo.addItems(
            ["cover", "contain", "stretch"]
        )

        self._fit_combo.currentTextChanged.connect(
            self._on_fit_changed
        )

        fit_row.addWidget(QLabel("Fit:"))
        fit_row.addWidget(self._fit_combo)

        v.addLayout(fit_row)

        # Wallpaper overlay opacity
        overlay_row = QHBoxLayout()

        self._overlay_slider = QSlider(
            Qt.Orientation.Horizontal
        )

        self._overlay_slider.setRange(0, 100)

        self._overlay_slider.valueChanged.connect(
            self._on_overlay_changed
        )

        overlay_row.addWidget(QLabel("Overlay:"))
        overlay_row.addWidget(self._overlay_slider)

        v.addLayout(overlay_row)

        return box

    def _build_screen_box(self) -> QGroupBox:

        box = QGroupBox("Projector")
        v = QVBoxLayout(box)

        self._screen_combo = QComboBox()

        self._screen_select_btn = QPushButton(
            "Select Display"
        )

        self._screen_select_btn.clicked.connect(
            self._emit_screen_selection
        )

        self._show_proj_btn = QPushButton("Show Projector")
        self._hide_proj_btn = QPushButton("Hide Projector")

        self._show_proj_btn.clicked.connect(
            self.request_show_projector.emit
        )

        self._hide_proj_btn.clicked.connect(
            self.request_hide_projector.emit
        )

        v.addWidget(self._screen_combo)
        v.addWidget(self._screen_select_btn)

        vis_row = QHBoxLayout()

        vis_row.addWidget(self._show_proj_btn)
        vis_row.addWidget(self._hide_proj_btn)

        v.addLayout(vis_row)

        return box

    # =========================================================
    # PUBLIC SETTERS
    # =========================================================

    def populate_screens(self, screens) -> None:

        self._screen_combo.clear()

        for screen in screens:

            label = (
                f"{screen.index}: {screen.name} "
                f"({screen.geometry[2]}×{screen.geometry[3]})"
            )

            if screen.is_primary:
                label += " [primary]"

            self._screen_combo.addItem(
                label,
                screen.index,
            )

    def set_draft(self, draft: DraftPresentation) -> None:

        self._draft = draft
        self._current_profile = draft.profile

        # Synchronise UI with the draft profile.
        self.set_profile_combo(draft.profile.name)

        self._fit_combo.setCurrentText(
            draft.profile.background_fit
        )

        self._overlay_slider.setValue(
            draft.profile.background_overlay_opacity
        )

        self._draft_list.clear()

        for index, slide in enumerate(draft.slides):

            preview = (
                slide.body.split("\n", 1)[0][:40]
                if slide.body
                else f"[{slide.kind}]"
            )

            self._draft_list.addItem(
                f"{index + 1}. {preview}"
            )

        if draft.slides:

            self._draft_list.setCurrentRow(0)

            self.request_preview_slide.emit(0)

    def set_profile_combo(self, name: str) -> None:

        idx = self._profile_combo.findText(name)

        if idx >= 0:

            self._profile_combo.blockSignals(True)

            self._profile_combo.setCurrentIndex(idx)

            self._profile_combo.blockSignals(False)

    def add_content_item(self, item) -> None:

        for index in range(self._content_list.count()):

            row = self._content_list.item(index)

            existing = row.data(
                Qt.ItemDataRole.UserRole
            )

            if getattr(existing, "id", None) == item.id:

                row.setText(item.title)

                row.setData(
                    Qt.ItemDataRole.UserRole,
                    item,
                )

                return

        row = QListWidgetItem(item.title)

        row.setData(
            Qt.ItemDataRole.UserRole,
            item,
        )

        self._content_list.addItem(row)

    def is_auto_run(self) -> bool:
        return self._auto_mode.isChecked()

    def set_status(self, text: str) -> None:
        self._status.setText(text)

    def set_playing(self, playing: bool) -> None:

        self._start_btn.setEnabled(not playing)
        self._pause_btn.setEnabled(playing)

    def update_monitor(self, state) -> None:

        self._monitor_headline.setText(
            state.headline or "No active verse"
        )

        self._monitor_countdown.setText(state.countdown)
        self._monitor_status.setText(state.status)

        parts = []

        if state.next_title:
            parts.append(f"Next: {state.next_title}")

        if state.pending_bible:
            parts.append(f"Pending: {state.pending_bible}")

        if state.manual_progress:
            parts.append(state.manual_progress)

        if state.bible_note:
            parts.append(state.bible_note)

        self._monitor_detail.setText(
            "  •  ".join(parts)
        )

        self.set_playing(
            state.status == "Playing"
        )

    def enqueue(self, event) -> None:

        self._pending.append(event)

        preview = event.text[:50] + (
            "…" if len(event.text) > 50 else ""
        )

        self._queue.addItem(
            f"{event.book} {event.chapter}:{event.verse} — {preview}"
        )

        self._status.setText(
            f"{len(self._pending)} pending approval"
        )

    # =========================================================
    # PROFILE HANDLERS
    # =========================================================

    def _on_profile_combo_changed(self, name: str) -> None:

        profile = self._profiles.get(name)

        if profile:

            self._current_profile = profile

            self.request_profile_change.emit(profile)

    # =========================================================
    # WALLPAPER HANDLERS
    # =========================================================

    def _choose_wallpaper(self) -> None:

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Wallpaper",
            "",
            "Images (*.jpg *.jpeg *.png)",
        )

        if path:
            self._emit_wallpaper_selected(path)

    def _emit_wallpaper_selected(self, path: str) -> None:
        """
        Emit the selected wallpaper path to the application controller.

        main.py connects to request_wallpaper_selected and handles
        copying the image into managed storage and updating the profile.
        """

        self.request_wallpaper_selected.emit(path)

    def _remove_wallpaper(self) -> None:

        new_profile = dataclasses.replace(
            self._current_profile,
            background_image=None,
        )

        self._current_profile = new_profile

        self.request_profile_change.emit(new_profile)

    def _on_fit_changed(self, fit: str) -> None:

        new_profile = dataclasses.replace(
            self._current_profile,
            background_fit=fit,
        )

        self._current_profile = new_profile

        self.request_profile_change.emit(new_profile)

    def _on_overlay_changed(self, val: int) -> None:

        new_profile = dataclasses.replace(
            self._current_profile,
            background_overlay_opacity=val,
        )

        self._current_profile = new_profile

        self.request_profile_change.emit(new_profile)

    # =========================================================
    # CONTENT HANDLERS
    # =========================================================

    def _choose_content_file(self) -> None:

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import content",
            "",
            "Supported (*.txt *.docx *.doc *.pdf *.jpg *.jpeg *.png);;"
            "All files (*)",
        )

        if path:

            self._status.setText(
                f"Importing {Path(path).name}…"
            )

            self.request_content_upload.emit(
                path,
                self._pdf_mode.currentText(),
            )

    def _load_selected_content(self) -> None:

        row = self._content_list.currentItem()

        if row is None:
            return

        item = row.data(
            Qt.ItemDataRole.UserRole
        )

        if item is None:
            return

        from content.builder import build_draft

        try:

            draft = build_draft(item)

            self.set_draft(draft)

            self.set_status(
                f"Draft ready ({len(draft.slides)} slides). "
                "Approve before presenting."
            )

        except Exception as exc:

            QMessageBox.warning(
                self,
                "Cannot generate draft",
                str(exc),
            )

    # =========================================================
    # DRAFT PREVIEW AND EDITING
    # =========================================================

    def _preview_clicked_slide(self, _row) -> None:

        idx = self._draft_list.currentRow()

        if idx >= 0:
            self.request_preview_slide.emit(idx)

    def _structural_action(self, what: str) -> None:

        idx = self._draft_list.currentRow()

        if idx < 0 or self._draft is None:
            return

        from content.session import DraftEditor

        editor = DraftEditor(self._draft)

        ok = False

        if what == "split":
            ok = editor.split(idx)

        elif what == "merge":
            ok = editor.merge(idx)

        elif what == "up":
            ok = editor.move(idx, -1)

        elif what == "down":
            ok = editor.move(idx, +1)

        elif what == "delete":
            ok = editor.remove(idx)

        elif what == "edit":

            body = self._draft.slides[idx].body

            text, accepted = QInputDialog.getMultiLineText(
                self,
                "Edit slide body",
                "Body:",
                body,
            )

            if accepted:
                ok = editor.edit_body(idx, text)

        if ok:

            self.set_draft(editor.draft)

            self.set_status(
                f"Draft modified ({what}). "
                "Re-approve before presenting."
            )

    # =========================================================
    # APPROVAL AND PRESENTATION
    # =========================================================

    def _emit_approve_draft(self) -> None:

        if self._draft is None:
            return

        from content.session import DraftEditor

        editor = DraftEditor(self._draft)

        editor.approve()

        self._draft = editor.draft

        self.request_approve_draft.emit(
            self._draft
        )

        self.set_status(
            f"Approved at revision {self._draft.revision}. "
            "Ready to present."
        )

    def _emit_present(self) -> None:

        if self._draft is None:

            QMessageBox.information(
                self,
                "No draft",
                "Load a draft first.",
            )

            return

        if not self._draft.approved:

            QMessageBox.information(
                self,
                "Not approved",
                "Approve the current draft revision before presenting.",
            )

            return

        self.request_present_content.emit(
            self._draft
        )

    # =========================================================
    # PROJECTOR HANDLERS
    # =========================================================

    def _emit_screen_selection(self) -> None:

        data = self._screen_combo.currentData()

        if data is not None:

            self.request_choose_audience_screen.emit(
                int(data)
            )

    # =========================================================
    # SCRIPTURE APPROVAL
    # =========================================================

    def _approve_selected(self) -> None:

        index = self._queue.currentRow()

        if index < 0 or index >= len(self._pending):
            return

        event = self._pending.pop(index)

        self._queue.takeItem(index)

        self.approve_event.emit(event)

        self.set_status(
            f"{len(self._pending)} pending approval"
        )
