"""Operator window: intents only, plus review + typography UI."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QGroupBox, QHBoxLayout,
    QInputDialog, QLabel, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QSpinBox, QVBoxLayout, QWidget, QScrollArea,
)

from content.models import DraftPresentation, PresentationProfile
from content.profiles import builtin_profiles


class OperatorWindow(QWidget):
    # Existing intent signals (unchanged contract)
    request_start = Signal()
    request_pause = Signal()
    request_next = Signal()
    request_previous = Signal()
    request_restart = Signal()
    request_clear = Signal()
    approve_event = Signal(object)

    request_content_upload = Signal(str, str)   # path, pdf_mode
    request_present_content = Signal(object)
    request_content_next = Signal()
    request_content_previous = Signal()
    request_content_end = Signal()
    request_content_delete = Signal(str)

    # New
    request_approve_draft = Signal(object)      # DraftPresentation
    request_preview_slide = Signal(int)         # slide index in current draft
    request_profile_change = Signal(str)        # profile name
    request_save_draft = Signal()
    request_choose_audience_screen = Signal(int)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("OpenVerse — Operator")

        # FIX: Set a reasonable size that fits on laptop screens, and a minimum size
        self.resize(1050, 750)
        self.setMinimumSize(800, 600)

        self._pending = []
        self._draft: DraftPresentation | None = None
        self._profiles = builtin_profiles()

        # FIX: Wrap the entire UI in a QScrollArea for responsiveness
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        content_widget = QWidget()
        main_layout = QHBoxLayout(content_widget)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)

        # --- Left Column (Playback & Monitor) ---
        left_col = QVBoxLayout()
        left_col.setSpacing(10)
        left_col.addWidget(self._build_playback_box())
        left_col.addWidget(self._build_monitor_box())
        left_col.addWidget(self._build_approval_box(), 1)

        # Bottom left row for Typography & Screen
        bottom_left_row = QHBoxLayout()
        bottom_left_row.addWidget(self._build_typography_box())
        bottom_left_row.addWidget(self._build_screen_box())
        left_col.addLayout(bottom_left_row)

        # --- Right Column (Draft Review) ---
        right_col = QVBoxLayout()
        right_col.setSpacing(10)
        right_col.addWidget(self._build_draft_box(), 1)

        # Assemble main layout
        main_layout.addLayout(left_col, 1)
        main_layout.addLayout(right_col, 1)

        scroll.setWidget(content_widget)
        root_layout.addWidget(scroll)

        # Status bar at the very bottom (outside the scroll area)
        self._status = QLabel("Ready.")
        self._status.setStyleSheet("background-color: #1e1e1e; color: #ffffff; padding: 6px;")
        root_layout.addWidget(self._status)

        self.set_playing(False)

    # ---- Boxes ---------------------------------------------------------
    def _build_playback_box(self):
        box = QGroupBox("Bible Playback")
        v = QVBoxLayout(box)
        nav = QHBoxLayout()
        self._prev_btn = QPushButton("◀ Prev")
        self._next_btn = QPushButton("Next ▶")
        self._prev_btn.clicked.connect(self.request_previous.emit)
        self._next_btn.clicked.connect(self.request_next.emit)
        nav.addWidget(self._prev_btn)
        nav.addWidget(self._next_btn)

        ctrl = QHBoxLayout()
        self._start_btn = QPushButton("Start")
        self._pause_btn = QPushButton("Pause")
        self._restart_btn = QPushButton("Restart")
        self._clear_btn = QPushButton("Clear screen")
        self._start_btn.clicked.connect(self.request_start.emit)
        self._pause_btn.clicked.connect(self.request_pause.emit)
        self._restart_btn.clicked.connect(self.request_restart.emit)
        self._clear_btn.clicked.connect(self.request_clear.emit)
        for b in (self._start_btn, self._pause_btn,
                  self._restart_btn, self._clear_btn):
            ctrl.addWidget(b)

        self._auto_mode = QCheckBox("Auto-run (skip approval)")
        v.addLayout(nav)
        v.addLayout(ctrl)
        v.addWidget(self._auto_mode)
        return box

    def _build_monitor_box(self):
        box = QGroupBox("Live Playback Monitor")
        v = QVBoxLayout(box)
        self._monitor_headline = QLabel("Waiting for playback")
        self._monitor_headline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._monitor_countdown = QLabel("--:--")
        self._monitor_countdown.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._monitor_countdown.setStyleSheet(
            "font-size: 32px; font-weight: bold; color: #26965b;")
        self._monitor_status = QLabel("Idle")
        self._monitor_detail = QLabel("")
        self._monitor_detail.setWordWrap(True)
        v.addWidget(self._monitor_headline)
        v.addWidget(self._monitor_countdown)
        v.addWidget(self._monitor_status)
        v.addWidget(self._monitor_detail)
        return box

    def _build_approval_box(self):
        box = QGroupBox("Pending Scripture Approval")
        v = QVBoxLayout(box)
        self._queue = QListWidget()
        self._queue.setMinimumHeight(120) # Prevent collapsing
        self._approve_btn = QPushButton("Approve selected")
        self._approve_btn.clicked.connect(self._approve_selected)
        self._queue.itemDoubleClicked.connect(lambda _i: self._approve_selected())
        v.addWidget(self._queue)
        v.addWidget(self._approve_btn)
        return box

    def _build_draft_box(self):
        box = QGroupBox("Draft Review (not live until approved)")
        v = QVBoxLayout(box)

        top = QHBoxLayout()
        self._upload_btn = QPushButton("＋ Upload Content")
        self._upload_btn.clicked.connect(self._choose_content_file)
        self._pdf_mode = QComboBox()
        self._pdf_mode.addItems(["text", "page"])
        top.addWidget(self._upload_btn)
        top.addWidget(QLabel("PDF mode:"))
        top.addWidget(self._pdf_mode)
        v.addLayout(top)

        self._content_list = QListWidget()
        self._content_list.setMinimumHeight(100)
        self._content_list.itemDoubleClicked.connect(
            lambda _i: self._load_selected_content())
        self._load_btn = QPushButton("Load selected into review")
        self._load_btn.clicked.connect(self._load_selected_content)
        v.addWidget(QLabel("Content library:"))
        v.addWidget(self._content_list)
        v.addWidget(self._load_btn)

        self._draft_list = QListWidget()
        self._draft_list.setMinimumHeight(150)
        self._draft_list.itemClicked.connect(self._preview_clicked_slide)
        v.addWidget(QLabel("Draft slides:"))
        v.addWidget(self._draft_list)

        edit_row = QHBoxLayout()
        self._split_btn = QPushButton("Split")
        self._merge_btn = QPushButton("Merge Down")
        self._up_btn = QPushButton("Move Up")
        self._down_btn = QPushButton("Move Down")
        self._edit_btn = QPushButton("Edit Text")
        self._del_btn = QPushButton("Delete")
        for b, fn in (
            (self._split_btn, lambda: self._structural_action("split")),
            (self._merge_btn, lambda: self._structural_action("merge")),
            (self._up_btn, lambda: self._structural_action("up")),
            (self._down_btn, lambda: self._structural_action("down")),
            (self._edit_btn, lambda: self._structural_action("edit")),
            (self._del_btn, lambda: self._structural_action("delete")),
        ):
            b.clicked.connect(fn)
            edit_row.addWidget(b)
        v.addLayout(edit_row)

        ctrl_row = QHBoxLayout()
        self._approve_draft_btn = QPushButton("Approve presentation")
        self._present_btn = QPushButton("Present approved")
        self._end_btn = QPushButton("End presentation")
        self._save_btn = QPushButton("Save draft")
        self._approve_draft_btn.clicked.connect(self._emit_approve_draft)
        self._present_btn.clicked.connect(self._emit_present)
        self._end_btn.clicked.connect(self.request_content_end.emit)
        self._save_btn.clicked.connect(self.request_save_draft.emit)
        ctrl_row.addWidget(self._approve_draft_btn)
        ctrl_row.addWidget(self._present_btn)
        ctrl_row.addWidget(self._end_btn)
        ctrl_row.addWidget(self._save_btn)
        v.addLayout(ctrl_row)
        return box

    def _build_typography_box(self):
        box = QGroupBox("Typography")
        v = QVBoxLayout(box)
        self._profile_combo = QComboBox()
        for name in self._profiles:
            self._profile_combo.addItem(name)
        self._profile_combo.currentTextChanged.connect(
            self.request_profile_change.emit)
        v.addWidget(self._profile_combo)
        return box

    def _build_screen_box(self):
        box = QGroupBox("Audience Display")
        v = QVBoxLayout(box)
        self._screen_combo = QComboBox()
        self._screen_btn = QPushButton("Send to screen")
        self._screen_btn.clicked.connect(self._emit_screen_selection)
        v.addWidget(self._screen_combo)
        v.addWidget(self._screen_btn)
        return box

    # ---- Public state setters -----------------------------------------
    def populate_screens(self, screens):
        self._screen_combo.clear()
        for s in screens:
            label = f"{s.index}: {s.name} ({s.geometry[2]}×{s.geometry[3]})"
            if s.is_primary:
                label += " [primary]"
            self._screen_combo.addItem(label, s.index)

    def set_draft(self, draft: DraftPresentation) -> None:
        self._draft = draft
        self._draft_list.clear()
        for i, s in enumerate(draft.slides):
            preview = (s.body.split("\n", 1)[0][:70] or f"[{s.kind}]")
            self._draft_list.addItem(f"{i + 1}. {preview}")

    def set_profile_combo(self, name: str) -> None:
        idx = self._profile_combo.findText(name)
        if idx >= 0:
            self._profile_combo.setCurrentIndex(idx)

    def add_content_item(self, item) -> None:
        for i in range(self._content_list.count()):
            row = self._content_list.item(i)
            if getattr(row.data(Qt.ItemDataRole.UserRole), "id", None) == item.id:
                row.setText(item.title)
                row.setData(Qt.ItemDataRole.UserRole, item)
                return
        row = QListWidgetItem(item.title)
        row.setData(Qt.ItemDataRole.UserRole, item)
        row.setToolTip(item.source_name)
        self._content_list.addItem(row)

    def remove_content_item(self, item_id: str) -> bool:
        for i in range(self._content_list.count() - 1, -1, -1):
            row = self._content_list.item(i)
            item = row.data(Qt.ItemDataRole.UserRole)
            if getattr(item, "id", None) == item_id:
                self._content_list.takeItem(i)
                return True
        return False

    def is_auto_run(self) -> bool:
        return self._auto_mode.isChecked()

    def set_status(self, text: str) -> None:
        self._status.setText(text)

    def set_playing(self, playing: bool) -> None:
        self._start_btn.setEnabled(not playing)
        self._pause_btn.setEnabled(playing)

    def update_monitor(self, state) -> None:
        self._monitor_headline.setText(state.headline or "No active verse")
        self._monitor_countdown.setText(state.countdown)
        self._monitor_status.setText(state.status)
        details = []
        if state.next_title:
            details.append(f"Next: {state.next_title}")
        if state.pending_bible:
            details.append(f"Pending Bible events: {state.pending_bible}")
        if state.manual_progress:
            details.append(state.manual_progress)
        if state.bible_note:
            details.append(state.bible_note)
        self._monitor_detail.setText("  •  ".join(details))
        self.set_playing(state.status == "Playing")

    def enqueue(self, event) -> None:
        self._pending.append(event)
        preview = event.text[:60] + ("…" if len(event.text) > 60 else "")
        self._queue.addItem(
            f"{event.book} {event.chapter}:{event.verse} — {preview}")
        self._status.setText(f"{len(self._pending)} pending approval")

    # ---- Handlers ------------------------------------------------------
    def _choose_content_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import content", "",
            "Supported files (*.txt *.docx *.doc *.pdf *.jpg *.jpeg *.png);;"
            "All files (*)")
        if path:
            self._status.setText(f"Importing {Path(path).name}…")
            self.request_content_upload.emit(path, self._pdf_mode.currentText())

    def _load_selected_content(self):
        row = self._content_list.currentItem()
        if row is None:
            return
        item = row.data(Qt.ItemDataRole.UserRole)
        if item is None:
            return
        from content.builder import build_draft
        try:
            draft = build_draft(item)
            self.set_draft(draft)
            self.set_profile_combo(draft.profile.name)
            self.set_status(f"Draft generated: {len(draft.slides)} slide(s).")
            self.request_preview_slide.emit(0)
        except Exception as exc:
            QMessageBox.warning(self, "Cannot generate draft", str(exc))

    def _preview_clicked_slide(self, _row):
        idx = self._draft_list.currentRow()
        if idx >= 0:
            self.request_preview_slide.emit(idx)

    def _structural_action(self, what: str):
        idx = self._draft_list.currentRow()
        if idx < 0 or self._draft is None:
            return
        from content.session import DraftEditor
        ed = DraftEditor(self._draft)
        ok = False
        if what == "split":
            ok = ed.split(idx)
        elif what == "merge":
            ok = ed.merge(idx)
        elif what == "up":
            ok = ed.move(idx, -1)
        elif what == "down":
            ok = ed.move(idx, +1)
        elif what == "delete":
            ok = ed.remove(idx)
        elif what == "edit":
            text, accepted = QInputDialog.getMultiLineText(
                self, "Edit slide body", "Body:", self._draft.slides[idx].body)
            if accepted:
                ok = ed.edit_body(idx, text)
        if ok:
            self.set_draft(ed.draft)
            self.set_status(f"Draft modified ({what}). Re-approve before presenting.")

    def _emit_approve_draft(self):
        if self._draft is None:
            return
        from content.session import DraftEditor
        ed = DraftEditor(self._draft)
        ed.approve()
        self._draft = ed.draft
        self.request_approve_draft.emit(self._draft)
        self.set_status("Presentation approved. Ready to present.")

    def _emit_present(self):
        if self._draft is None or not self._draft.approved:
            QMessageBox.information(self, "Not approved",
                                    "Approve the draft before presenting.")
            return
        self.request_present_content.emit(self._draft)

    def _emit_screen_selection(self):
        data = self._screen_combo.currentData()
        if data is not None:
            self.request_choose_audience_screen.emit(int(data))

    def _approve_selected(self):
        index = self._queue.currentRow()
        if index < 0 or index >= len(self._pending):
            return
        event = self._pending.pop(index)
        self._queue.takeItem(index)
        self.approve_event.emit(event)
        self.set_status(f"{len(self._pending)} pending approval")