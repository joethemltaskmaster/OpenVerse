"""Operator window. Emits intent signals; owns no playback clock/state."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog, QCheckBox, QGroupBox, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)


class OperatorWindow(QWidget):
    request_start = Signal()
    request_pause = Signal()
    request_next = Signal()
    request_previous = Signal()
    request_restart = Signal()
    request_clear = Signal()
    approve_event = Signal(object)

    request_content_upload = Signal(str)
    request_present_content = Signal(object)
    request_content_next = Signal()
    request_content_previous = Signal()
    request_content_end = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("OpenVerse — Operator")
        self.resize(560, 820)
        self._pending = []

        root = QVBoxLayout(self)
        root.setSpacing(10)

        # Bible playback controls
        playback_box = QGroupBox("Bible Playback")
        playback = QVBoxLayout(playback_box)
        nav = QHBoxLayout()
        self._prev_btn = QPushButton("◀ Prev")
        self._next_btn = QPushButton("Next ▶")
        self._prev_btn.clicked.connect(self.request_previous.emit)
        self._next_btn.clicked.connect(self.request_next.emit)
        nav.addWidget(self._prev_btn)
        nav.addWidget(self._next_btn)

        controls = QHBoxLayout()
        self._start_btn = QPushButton("Start")
        self._pause_btn = QPushButton("Pause")
        self._restart_btn = QPushButton("Restart")
        self._clear_btn = QPushButton("Clear screen")
        self._start_btn.clicked.connect(self.request_start.emit)
        self._pause_btn.clicked.connect(self.request_pause.emit)
        self._restart_btn.clicked.connect(self.request_restart.emit)
        self._clear_btn.clicked.connect(self.request_clear.emit)
        for button in (self._start_btn, self._pause_btn,
                       self._restart_btn, self._clear_btn):
            controls.addWidget(button)

        self._auto_mode = QCheckBox("Auto-run (skip approval)")
        self._auto_mode.setChecked(False)
        playback.addLayout(nav)
        playback.addLayout(controls)
        playback.addWidget(self._auto_mode)
        root.addWidget(playback_box)

        # Read-only monitor. Values are supplied by PresentationCoordinator.
        monitor_box = QGroupBox("Live Playback Monitor")
        monitor = QVBoxLayout(monitor_box)
        self._monitor_headline = QLabel("Waiting for playback")
        self._monitor_headline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._monitor_headline.setWordWrap(True)
        self._monitor_countdown = QLabel("--:--")
        self._monitor_countdown.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._monitor_countdown.setStyleSheet(
            "font-size: 36px; font-weight: bold; color: #26965b; padding: 4px;"
        )
        self._monitor_status = QLabel("Idle")
        self._monitor_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._monitor_detail = QLabel("")
        self._monitor_detail.setWordWrap(True)
        monitor.addWidget(self._monitor_headline)
        monitor.addWidget(self._monitor_countdown)
        monitor.addWidget(self._monitor_status)
        monitor.addWidget(self._monitor_detail)
        root.addWidget(monitor_box)

        # Approval queue
        approval_box = QGroupBox("Pending Scripture Approval")
        approval = QVBoxLayout(approval_box)
        approval.addWidget(QLabel("Pending (waiting for approval):"))
        self._queue = QListWidget()
        self._approve_btn = QPushButton("Approve selected")
        self._approve_btn.clicked.connect(self._approve_selected)
        self._queue.itemDoubleClicked.connect(
            lambda _item: self._approve_selected()
        )
        approval.addWidget(self._queue)
        approval.addWidget(self._approve_btn)
        root.addWidget(approval_box, 1)

        # Content library
        content_box = QGroupBox("Manual Content Library")
        content = QVBoxLayout(content_box)
        self._upload_btn = QPushButton("＋ Upload Content")
        self._upload_btn.clicked.connect(self._choose_content_file)
        self._content_list = QListWidget()
        self._content_list.itemDoubleClicked.connect(
            lambda _item: self._present_selected_content()
        )
        self._present_btn = QPushButton("Present selected content")
        self._present_btn.clicked.connect(self._present_selected_content)
        content_nav = QHBoxLayout()
        self._content_previous_btn = QPushButton("◀ Previous slide")
        self._content_next_btn = QPushButton("Next slide ▶")
        self._content_end_btn = QPushButton("End presentation")
        self._content_previous_btn.clicked.connect(self.request_content_previous.emit)
        self._content_next_btn.clicked.connect(self.request_content_next.emit)
        self._content_end_btn.clicked.connect(self.request_content_end.emit)
        content_nav.addWidget(self._content_previous_btn)
        content_nav.addWidget(self._content_next_btn)
        content.addWidget(self._upload_btn)
        content.addWidget(QLabel("Imported content:"))
        content.addWidget(self._content_list)
        content.addWidget(self._present_btn)
        content.addLayout(content_nav)
        content.addWidget(self._content_end_btn)
        root.addWidget(content_box, 2)

        self._status = QLabel("Ready.")
        root.addWidget(self._status)

        self._present_btn.setEnabled(False)
        self._content_list.currentItemChanged.connect(
            lambda current, _previous: self._present_btn.setEnabled(current is not None)
        )
        self._set_manual_controls_enabled(False)
        self.set_playing(False)

    def _choose_content_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import presentation content", "",
            "Supported files (*.txt *.docx *.pdf);;"
            "Text files (*.txt);;Word documents (*.docx);;"
            "PDF documents (*.pdf)"
        )
        if path:
            self._status.setText(f"Importing {Path(path).name}…")
            self.request_content_upload.emit(path)

    def add_content_item(self, item):
        """Add a persisted ContentItem to the list without duplicating it."""
        for index in range(self._content_list.count()):
            existing = self._content_list.item(index)
            existing_data = existing.data(Qt.ItemDataRole.UserRole)
            if getattr(existing_data, "id", None) == item.id:
                existing.setText(item.title)
                existing.setData(Qt.ItemDataRole.UserRole, item)
                return
        row = QListWidgetItem(item.title)
        row.setData(Qt.ItemDataRole.UserRole, item)
        row.setToolTip(item.source_name)
        self._content_list.addItem(row)
        self._status.setText(f"Imported: {item.title}")

    def _present_selected_content(self):
        row = self._content_list.currentItem()
        if row is not None:
            item = row.data(Qt.ItemDataRole.UserRole)
            if item is not None:
                self.request_present_content.emit(item)

    def _approve_selected(self):
        index = self._queue.currentRow()
        if index < 0 or index >= len(self._pending):
            return
        event = self._pending.pop(index)
        self._queue.takeItem(index)
        self.approve_event.emit(event)
        self._status.setText(f"{len(self._pending)} pending approval")

    def enqueue(self, event):
        self._pending.append(event)
        preview = event.text[:60] + ("…" if len(event.text) > 60 else "")
        self._queue.addItem(
            f"{event.book} {event.chapter}:{event.verse} — {preview}"
        )
        self._status.setText(f"{len(self._pending)} pending approval")

    def is_auto_run(self) -> bool:
        return self._auto_mode.isChecked()

    def set_status(self, text: str):
        self._status.setText(text)

    def set_playing(self, playing: bool):
        self._start_btn.setEnabled(not playing)
        self._pause_btn.setEnabled(playing)

    def update_monitor(self, state):
        """Render a MonitorState snapshot; does not run or modify a timer."""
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
        self._set_manual_controls_enabled(state.mode == "manual_content")

    def _set_manual_controls_enabled(self, enabled: bool):
        self._content_previous_btn.setEnabled(enabled)
        self._content_next_btn.setEnabled(enabled)
        self._content_end_btn.setEnabled(enabled)
