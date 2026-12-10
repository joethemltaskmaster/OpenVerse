"""Operator workspace: left controls + right (Preview over Live Monitor)."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from PySide6.QtWidgets import QSizePolicy  # add to existing import block

from PySide6.QtCore import Qt, Signal
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QColorDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QAbstractItemView,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from content.draft_controller import DraftController
import os
from content.draft_state import DraftState, SelectionTarget
from content.models import DraftPresentation, PresentationProfile
from content.profiles import builtin_profiles
from ui.preview_window import PreviewWindow
import logging

log = logging.getLogger(__name__)


BODY_PRESETS = {
    "Full area": (0.00, 0.00, 1.00, 1.00),
    "Upper area": (0.05, 0.05, 0.90, 0.45),
    "Centre area": (0.08, 0.18, 0.84, 0.64),
    "Lower third": (0.08, 0.56, 0.84, 0.36),
}


class OperatorWindow(QWidget):
    """Main operator workspace for controlling OpenVerse presentations."""

    # =========================================================
    # SIGNALS
    # =========================================================
    request_start = Signal()
    request_pause = Signal()
    request_next = Signal()
    request_previous = Signal()
    request_restart = Signal()
    request_clear = Signal()
    approve_event = Signal(object)

    request_content_upload = Signal(str, str)
    request_present_content = Signal(object)
    request_present_selected_slide = Signal(int)
    request_update_live = Signal(int)
    request_content_end = Signal()
    request_content_delete = Signal(str)

    request_approve_draft = Signal(object)
    request_preview_slide = Signal(int)
    request_save_draft = Signal()

    request_profile_change = Signal(object)

    request_wallpaper_selected = Signal(str)
    request_background_change = Signal(object)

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
        self.preview_widget = PreviewWindow()
        self.preview_widget = self._make_preview_widget()

        self._pending: list = []
        self._loaded_songbook = None
        self._expanded_song_ids: set[str] = set()
        self._expanded_section_ids: set[str] = set()

        self._current_profile: PresentationProfile = PresentationProfile(name="Default")
        self._background_profile: PresentationProfile = PresentationProfile(name="Global")
        self._syncing_profile_controls = False
        self._profiles = builtin_profiles()

        # Controller: single owner of draft state, undo history and profile.
        self._controller = DraftController(self)
        self._last_state: DraftState = DraftState()
        self._pending_preferred_slide_index: int | None = None
        self._controller.state_changed.connect(self._on_draft_state_changed)

        # === UNDO/REDO SHORTCUT REGISTRATION ===
        # The QUndoStack lives on the controller. createUndoAction /
        # createRedoAction return QActions whose `triggered` signal is
        # already wired to that stack's undo()/redo(), and whose enabled
        # state auto-tracks canUndo()/canRedo(). We register them on the
        # window so Ctrl+Z / Ctrl+Y dispatch here when focus is not inside
        # an editor that handles those keys itself (QLineEdit/QTextEdit
        # inside QInputDialog take precedence via Qt's ShortcutOverride).
        self._undo_action = self._controller.undo_stack.createUndoAction(
            self, "Undo"
        )
        self._redo_action = self._controller.undo_stack.createRedoAction(
            self, "Redo"
        )
        self._undo_action.setShortcut(QKeySequence("Ctrl+Z"))
        self._redo_action.setShortcut(QKeySequence("Ctrl+Y"))
        self._undo_action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._redo_action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.addAction(self._undo_action)
        self.addAction(self._redo_action)
        # === END UNDO/REDO SHORTCUT REGISTRATION ===

        self.preview_widget = PreviewWindow()
        self.live_monitor = live_monitor
        self.projector = projector

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        top_splitter = QSplitter(Qt.Orientation.Horizontal)
        main_layout.addWidget(top_splitter, 1)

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

        right_splitter = QSplitter(Qt.Orientation.Vertical)
        right_splitter.addWidget(
            self._build_display_panel(
                "PREVIEW — NOT YET PROJECTED", self.preview_widget
            )
        )
        right_splitter.addWidget(
            self._build_display_panel("LIVE AUDIENCE OUTPUT", self.live_monitor)
        )
        right_splitter.setSizes([420, 420])
        right_splitter.setStretchFactor(0, 1)
        right_splitter.setStretchFactor(1, 1)
        top_splitter.addWidget(right_splitter)

        top_splitter.setSizes([520, 880])
        top_splitter.setStretchFactor(0, 1)
        top_splitter.setStretchFactor(1, 2)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(0)

        self._status = QLabel("Ready.")
        self._status.setStyleSheet(
            "background-color: #1e1e1e; color: #fff; padding: 6px;"
        )
        self._status.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )

        self._renderer_label = QLabel("Projector: — | Preview: —")
        self._renderer_label.setStyleSheet(
            "background-color: #1a1a1a; color: #9aa0a6; padding: 6px; "
            "border-left: 1px solid #333;"
        )
        self._renderer_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._renderer_label.setMinimumWidth(360)

        status_row.addWidget(self._status)
        status_row.addWidget(self._renderer_label)
        main_layout.addLayout(status_row)

        self.set_playing(False)

    # =========================================================
    # COMPAT SHIMS
    # =========================================================

    @property
    def _draft(self):
        return self._controller.state.draft

    def set_draft(self, draft: DraftPresentation) -> None:
        self._controller.set_draft(draft, reset_history=False)

    def _apply_draft_change(self, label: str, mutate_fn) -> bool:
        return self._controller.apply_change(label, mutate_fn)

    def current_draft_slide_index(self) -> int | None:
        item = self._draft_tree.currentItem()
        draft = self._controller.state.draft
        if item is None or draft is None:
            return None
        value = item.data(0, int(Qt.ItemDataRole.UserRole) + 2)
        if value is None:
            payload = item.data(0, Qt.ItemDataRole.UserRole)
            if (
                isinstance(payload, tuple)
                and len(payload) == 2
                and payload[0] == "draft_slide"
            ):
                value = payload[1]
        if value is None:
            return None
        try:
            index = int(value)
        except (TypeError, ValueError):
            return None
        return index if 0 <= index < len(draft.slides) else None

    def set_renderer_info(self, projector: str, preview: str) -> None:
        """Called once at startup by main.py to display which renderer each
        surface is using. Value is informational only — changing it here does
        not affect which renderer is active."""
        self._renderer_label.setText(
            f"Projector: {projector}   |   Preview: {preview}"
        )

    # =========================================================
    # STATE CHANGE HANDLER
    # =========================================================

    def _on_draft_state_changed(self, state: DraftState) -> None:
        from PySide6.QtCore import QTimer

        prev_draft = self._last_state.draft if self._last_state else None
        self._last_state = state
        draft = state.draft

        draft_changed = (
                draft is not prev_draft
                or (
                        draft is not None
                        and prev_draft is not None
                        and draft.revision != prev_draft.revision
                )
        )

        if draft is not None:
            self._current_profile = draft.profile
            self._sync_profile_controls(draft.profile)

        if draft_changed:
            preferred = self._pending_preferred_slide_index
            if preferred is None:
                preferred = self.current_draft_slide_index()
            self._pending_preferred_slide_index = None
            self._render_draft_tree(preferred_slide_index=preferred)

        # Button enablement
        self._clear_draft_btn.setEnabled(state.has_slides)
        has_actionable_selection = (
                not state.selection.is_empty()
                or bool(self._draft_tree.selectedItems())
        )
        self._remove_selected_btn.setEnabled(has_actionable_selection)
        self._approve_draft_btn.setEnabled(state.has_slides)
        self._present_btn.setEnabled(state.is_approved and state.has_slides)
        self._update_live_btn.setEnabled(state.is_approved and state.has_slides)
        self._save_btn.setEnabled(state.has_draft)

        if not state.has_slides:
            show_bg = getattr(self.preview_widget, "show_background", None)
            if callable(show_bg):
                show_bg(self._background_profile)
            else:
                self.preview_widget.clear_preview()
        else:
            # FIX: Defer the preview emission to the next event loop turn.
            # The tree rebuild above may not have fully populated/expanded
            # song rows yet. Deferring gives Qt time to settle before we
            # ask the preview to display a slide.
            idx = self.current_draft_slide_index()
            if idx is None:
                idx = 0
            self._defer_preview_emit(idx)

            print(f"[DIAG-STATE] has_slides={state.has_slides}, "
                  f"content_id={state.draft.content_id if state.draft else None}, "
                  f"tree_idx={self.current_draft_slide_index()}, "
                  f"preview_slide={getattr(self.preview_widget, '_current_slide', None) and getattr(self.preview_widget._current_slide, 'slide_id', None)}")

    def _defer_preview_emit(self, idx: int) -> None:
        """Emit request_preview_slide after the event loop has processed the
        pending tree rebuild. Ensures the tree's currentItem and the underlying
        draft are consistent by the time main.handle_preview_slide runs."""
        from PySide6.QtCore import QTimer

        def _emit():
            # Verify the draft still has this index before emitting — the
            # draft may have changed again while we were queued.
            draft = self._controller.state.draft
            if draft is None or not (0 <= idx < len(draft.slides)):
                if draft is not None and draft.slides:
                    idx_now = 0
                else:
                    return
            else:
                idx_now = idx
            self.request_preview_slide.emit(idx_now)

        QTimer.singleShot(0, _emit)

    # =========================================================
    # PANEL BUILDERS
    # =========================================================

    def _build_display_panel(self, title: str, widget: QWidget) -> QGroupBox:
        """Build a titled display panel.

        The panel whose title contains "LIVE" gets a red border and red bold
        title so the operator can immediately distinguish the live audience
        output from the draft preview. The Preview panel keeps its default
        styling.
        """
        panel = QGroupBox(title)
        if "LIVE" in title.upper():
            panel.setStyleSheet(
                "QGroupBox {"
                "  border: 2px solid #a04444;"
                "  border-radius: 6px;"
                "  margin-top: 10px;"
                "  padding-top: 4px;"
                "}"
                "QGroupBox::title {"
                "  subcontrol-origin: margin;"
                "  subcontrol-position: top left;"
                "  left: 10px;"
                "  padding: 0 6px;"
                "  color: #ff6b6b;"
                "  font-weight: bold;"
                "}"
            )
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.addWidget(widget)
        return panel

    def _make_preview_widget(self):
        """Preview widget factory. Defaults to QML; QWidget behind a flag.

        Falls back to QWidget automatically if QML cannot be constructed or
        its QML file fails to load.
        """
        import os
        import logging
        log = logging.getLogger(__name__)

        if os.environ.get("OPENVERSE_PREVIEW_RENDERER", "qml").lower().strip() == "widget":
            from ui.preview_window import PreviewWindow
            return PreviewWindow()

        try:
            from presentation.qml_preview_window import QmlPreviewWindow
            w = QmlPreviewWindow()
            if w.status() == QQuickWidget.Status.Error:
                raise RuntimeError(
                    f"QML preview failed to load: {w.qml_errors}"
                )
            return w
        except Exception as exc:
            log.warning(
                "QML preview unavailable (%s). Falling back to QWidget.", exc
            )
            from ui.preview_window import PreviewWindow
            return PreviewWindow()

    def _build_playback_box(self) -> QGroupBox:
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
        self._clear_playback_btn = QPushButton("Clear")
        self._start_btn.clicked.connect(self.request_start.emit)
        self._pause_btn.clicked.connect(self.request_pause.emit)
        self._restart_btn.clicked.connect(self.request_restart.emit)
        self._clear_playback_btn.clicked.connect(self.request_clear.emit)
        for button in (
            self._start_btn,
            self._pause_btn,
            self._restart_btn,
            self._clear_playback_btn,
        ):
            ctrl.addWidget(button)

        self._auto_mode = QCheckBox("Auto-run (skip approval)")
        v.addLayout(nav)
        v.addLayout(ctrl)
        v.addWidget(self._auto_mode)
        return box

    def _build_monitor_box(self) -> QGroupBox:
        box = QGroupBox("Playback Status")
        v = QVBoxLayout(box)
        self._monitor_headline = QLabel("Waiting")
        self._monitor_headline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._monitor_countdown = QLabel("--:--")
        self._monitor_countdown.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._monitor_countdown.setStyleSheet(
            "font-size: 28px; font-weight: bold; color: #26965b;"
        )
        self._monitor_status = QLabel("Idle")
        self._monitor_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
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
        self._approve_btn.clicked.connect(self._approve_selected)
        self._queue.itemDoubleClicked.connect(
            lambda _item: self._approve_selected()
        )
        v.addWidget(self._queue)
        v.addWidget(self._approve_btn)
        return box

    def _build_draft_box(self) -> QGroupBox:
        box = QGroupBox("Draft Review")
        v = QVBoxLayout(box)

        top = QHBoxLayout()
        self._upload_btn = QPushButton("＋ Upload")
        self._upload_btn.clicked.connect(self._choose_content_file)
        self._pdf_mode = QComboBox()
        self._pdf_mode.addItems(["text", "page"])
        top.addWidget(self._upload_btn)
        top.addWidget(QLabel("PDF mode:"))
        top.addWidget(self._pdf_mode)
        v.addLayout(top)

        self._content_list = QTreeWidget()
        self._content_list.setColumnCount(2)
        self._content_list.setHeaderLabels(["Library", "Contents"])
        self._content_list.setMinimumHeight(120)
        self._content_list.setColumnWidth(0, 340)
        self._content_list.setUniformRowHeights(True)
        self._content_list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self._content_list.itemDoubleClicked.connect(
            lambda *_args: self._load_selected_content()
        )

        self._load_btn = QPushButton("Load selected into Draft")
        self._load_btn.clicked.connect(self._load_selected_content)

        v.addWidget(QLabel("Library:"))
        v.addWidget(self._content_list)
        v.addWidget(self._load_btn)

        v.addWidget(QLabel("Draft slides:"))

        self._draft_tree = QTreeWidget()
        self._draft_tree.setColumnCount(2)
        self._draft_tree.setHeaderLabels(
            ["Songbook / Song / Section / Slide", "Draft status"]
        )
        self._draft_tree.setMinimumHeight(220)
        self._draft_tree.setColumnWidth(0, 390)
        self._draft_tree.setUniformRowHeights(True)
        self._draft_tree.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self._draft_tree.setToolTip(
            "Expand a song to inspect its sections.\n"
            "Double-click a song or section to add it to the draft.\n"
            "Double-click a slide to preview it."
        )
        self._draft_tree.itemExpanded.connect(
            self._on_draft_tree_item_expanded
        )
        self._draft_tree.itemCollapsed.connect(
            self._on_draft_tree_item_collapsed
        )
        self._draft_tree.currentItemChanged.connect(
            self._on_draft_tree_current_changed
        )
        self._draft_tree.itemDoubleClicked.connect(
            self._on_draft_tree_item_double_clicked
        )
        v.addWidget(self._draft_tree)

        edit_row = QHBoxLayout()
        for label, action in (
                ("Split", "split"),
                ("Merge", "merge"),
                ("Up", "up"),
                ("Down", "down"),
                ("Edit", "edit"),
        ):
            button = QPushButton(label)
            button.clicked.connect(
                lambda _c=False, a=action: self._structural_action(a)
            )
            edit_row.addWidget(button)
        v.addLayout(edit_row)

        bulk_row = QHBoxLayout()
        self._remove_selected_btn = QPushButton("Remove selected from Draft")
        self._remove_selected_btn.clicked.connect(self._remove_selected)
        self._remove_selected_btn.setEnabled(False)
        self._clear_draft_btn = QPushButton("Clear")
        self._clear_draft_btn.clicked.connect(self._clear_draft)
        self._clear_draft_btn.setEnabled(False)
        bulk_row.addWidget(self._remove_selected_btn)
        bulk_row.addWidget(self._clear_draft_btn)
        v.addLayout(bulk_row)

        ctrl_row = QHBoxLayout()
        self._approve_draft_btn = QPushButton("Approve")
        self._present_btn = QPushButton("Present")
        self._update_live_btn = QPushButton("Update Live")
        self._end_btn = QPushButton("End")
        self._save_btn = QPushButton("Save")

        self._approve_draft_btn.clicked.connect(self._emit_approve_draft)
        self._present_btn.clicked.connect(self._emit_present)
        self._update_live_btn.clicked.connect(self._emit_update_live)
        self._end_btn.clicked.connect(self.request_content_end.emit)
        self._save_btn.clicked.connect(self.request_save_draft.emit)

        for w in (
                self._approve_draft_btn,
                self._present_btn,
                self._update_live_btn,
                self._end_btn,
                self._save_btn,
        ):
            ctrl_row.addWidget(w)
        v.addLayout(ctrl_row)

        return box

    def _build_typography_box(self) -> QGroupBox:
        box = QGroupBox("Typography / Background")
        v = QVBoxLayout(box)

        self._profile_combo = QComboBox()
        for name in self._profiles:
            self._profile_combo.addItem(name)
        self._profile_combo.currentTextChanged.connect(
            self._on_profile_combo_changed
        )
        v.addWidget(self._profile_combo)

        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(12, 180)
        self._font_size_spin.setSuffix(" pt")
        self._font_size_spin.valueChanged.connect(
            self._on_typography_controls_changed
        )

        self._min_font_spin = QSpinBox()
        self._min_font_spin.setRange(8, 100)
        self._min_font_spin.setSuffix(" pt min")
        self._min_font_spin.valueChanged.connect(
            self._on_typography_controls_changed
        )

        self._word_wrap_check = QCheckBox("Automatic word wrap")
        self._word_wrap_check.toggled.connect(
            self._on_typography_controls_changed
        )
        self._auto_fit_check = QCheckBox(
            "Automatically reduce font to fit"
        )
        self._auto_fit_check.toggled.connect(
            self._on_typography_controls_changed
        )

        self._horizontal_alignment_combo = QComboBox()
        self._horizontal_alignment_combo.addItems(
            ["left", "center", "right"]
        )
        self._horizontal_alignment_combo.currentTextChanged.connect(
            self._on_typography_controls_changed
        )

        self._vertical_alignment_combo = QComboBox()
        self._vertical_alignment_combo.addItems(
            ["top", "middle", "bottom"]
        )
        self._vertical_alignment_combo.currentTextChanged.connect(
            self._on_typography_controls_changed
        )

        self._body_position_combo = QComboBox()
        self._body_position_combo.addItems(
            ["Full area", "Upper area", "Centre area", "Lower third"]
        )
        self._body_position_combo.currentTextChanged.connect(
            self._on_typography_controls_changed
        )

        self._text_color_btn = QPushButton("Text colour")
        self._text_color_btn.clicked.connect(self._choose_text_colour)

        font_row = QHBoxLayout()
        font_row.addWidget(QLabel("Requested size:"))
        font_row.addWidget(self._font_size_spin)
        font_row.addWidget(self._min_font_spin)
        v.addLayout(font_row)
        v.addWidget(self._word_wrap_check)
        v.addWidget(self._auto_fit_check)

        horizontal_row = QHBoxLayout()
        horizontal_row.addWidget(QLabel("Horizontal:"))
        horizontal_row.addWidget(self._horizontal_alignment_combo)
        v.addLayout(horizontal_row)

        align_row = QHBoxLayout()
        align_row.addWidget(QLabel("Vertical:"))
        align_row.addWidget(self._vertical_alignment_combo)
        v.addLayout(align_row)

        body_row = QHBoxLayout()
        body_row.addWidget(QLabel("Body position:"))
        body_row.addWidget(self._body_position_combo)
        v.addLayout(body_row)

        margin_row = QHBoxLayout()
        self._margin_spins = {}
        for key, label in (
            ("margin_top", "Top"),
            ("margin_bottom", "Bottom"),
            ("margin_left", "Left"),
            ("margin_right", "Right"),
        ):
            spin = QSpinBox()
            spin.setRange(0, 600)
            spin.setSuffix(" px")
            spin.valueChanged.connect(self._on_typography_controls_changed)
            self._margin_spins[key] = spin
            margin_row.addWidget(QLabel(label))
            margin_row.addWidget(spin)
        v.addLayout(margin_row)

        v.addWidget(self._text_color_btn)

        wp_row = QHBoxLayout()
        self._wp_btn = QPushButton("Choose Wallpaper")
        self._wp_remove_btn = QPushButton("Remove")
        self._wp_btn.clicked.connect(self._choose_wallpaper)
        self._wp_remove_btn.clicked.connect(self._remove_wallpaper)
        wp_row.addWidget(self._wp_btn)
        wp_row.addWidget(self._wp_remove_btn)
        v.addLayout(wp_row)

        fit_row = QHBoxLayout()
        self._fit_combo = QComboBox()
        self._fit_combo.addItems(["cover", "contain", "stretch"])
        self._fit_combo.currentTextChanged.connect(self._on_fit_changed)
        fit_row.addWidget(QLabel("Fit:"))
        fit_row.addWidget(self._fit_combo)
        v.addLayout(fit_row)

        overlay_row = QHBoxLayout()
        self._overlay_slider = QSlider(Qt.Orientation.Horizontal)
        self._overlay_slider.setRange(0, 100)
        self._overlay_slider.valueChanged.connect(self._on_overlay_changed)
        overlay_row.addWidget(QLabel("Overlay:"))
        overlay_row.addWidget(self._overlay_slider)
        v.addLayout(overlay_row)

        return box

    def _build_screen_box(self) -> QGroupBox:
        box = QGroupBox("Projector")
        v = QVBoxLayout(box)
        self._screen_combo = QComboBox()
        self._screen_select_btn = QPushButton("Select Display")
        self._screen_select_btn.clicked.connect(self._emit_screen_selection)
        self._show_proj_btn = QPushButton("Show Projector")
        self._hide_proj_btn = QPushButton("Hide Projector")
        self._show_proj_btn.clicked.connect(self.request_show_projector.emit)
        self._hide_proj_btn.clicked.connect(self.request_hide_projector.emit)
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

    def populate_screens(self, screens, selected_index: int | None = None) -> None:
        self._screen_combo.clear()
        screens = list(screens)
        for screen in screens:
            label = (
                f"{screen.index}: {screen.name} "
                f"({screen.geometry[2]}×{screen.geometry[3]})"
            )
            if screen.is_primary:
                label += " [primary]"
            self._screen_combo.addItem(label, screen.index)
        if selected_index is None and screens:
            selected_index = next(
                (
                    screen.index
                    for screen in screens
                    if not screen.is_primary
                ),
                screens[0].index,
            )
        if selected_index is not None:
            combo_index = self._screen_combo.findData(selected_index)
            if combo_index >= 0:
                self._screen_combo.setCurrentIndex(combo_index)

    def _sync_profile_controls(self, profile: PresentationProfile) -> None:
        self._syncing_profile_controls = True
        try:
            self.set_profile_combo(profile.name)
            self._font_size_spin.setValue(profile.base_point_size)
            self._min_font_spin.setValue(profile.min_font_point_size)
            self._word_wrap_check.setChecked(profile.word_wrap)
            self._horizontal_alignment_combo.setCurrentText(profile.alignment)
            self._auto_fit_check.setChecked(profile.auto_font_reduction)
            self._vertical_alignment_combo.setCurrentText(
                profile.vertical_alignment
            )
            current_geometry = (
                profile.body_x_fraction,
                profile.body_y_fraction,
                profile.body_width_fraction,
                profile.body_height_fraction,
            )
            position = min(
                BODY_PRESETS,
                key=lambda name: sum(
                    abs(a - b)
                    for a, b in zip(current_geometry, BODY_PRESETS[name])
                ),
            )
            self._body_position_combo.setCurrentText(position)
            for key, spin in self._margin_spins.items():
                spin.setValue(int(getattr(profile, key)))
            self._fit_combo.setCurrentText(
                self._background_profile.background_fit
            )
            self._overlay_slider.setValue(
                self._background_profile.background_overlay_opacity
            )
        finally:
            self._syncing_profile_controls = False

    def set_profile_combo(self, name: str) -> None:
        idx = self._profile_combo.findText(name)
        if idx >= 0:
            self._profile_combo.blockSignals(True)
            self._profile_combo.setCurrentIndex(idx)
            self._profile_combo.blockSignals(False)

    # =========================================================
    # LIBRARY TREES
    # =========================================================

    def add_songbook(self, songbook) -> None:
        existing_item = None
        for index in range(self._content_list.topLevelItemCount()):
            candidate = self._content_list.topLevelItem(index)
            payload = candidate.data(0, Qt.ItemDataRole.UserRole)
            if (
                isinstance(payload, tuple)
                and payload
                and payload[0] == "songbook"
            ):
                if getattr(payload[1], "id", None) == songbook.id:
                    existing_item = candidate
                    break
        if existing_item is None:
            existing_item = QTreeWidgetItem()
            self._content_list.addTopLevelItem(existing_item)
        else:
            existing_item.takeChildren()

        abbreviation = (
            f" [{songbook.abbreviation}]" if songbook.abbreviation else ""
        )
        existing_item.setText(0, f"📖 {songbook.title}{abbreviation}")
        existing_item.setText(1, f"{len(songbook.songs)} songs")
        existing_item.setToolTip(
            0, f"Source: {songbook.source_name}\nFormat: {songbook.source_format}"
        )
        existing_item.setData(
            0, Qt.ItemDataRole.UserRole, ("songbook", songbook)
        )

        for song_index, song in enumerate(songbook.songs):
            number = song.collection_number
            if isinstance(number, int):
                prefix = f"{number:03d} · "
            elif number:
                prefix = f"{number} · "
            else:
                prefix = f"{song_index + 1:03d} · "
            child = QTreeWidgetItem(existing_item)
            child.setText(0, f"♫ {prefix}{song.title}")
            child.setText(1, f"{len(song.sections)} sections")
            child.setData(
                0,
                Qt.ItemDataRole.UserRole,
                ("song_preview", songbook, song),
            )
        existing_item.setExpanded(False)

    def add_content_item(self, item) -> None:
        for index in range(self._content_list.topLevelItemCount()):
            row = self._content_list.topLevelItem(index)
            existing = row.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(existing, tuple) and existing and existing[0] == "content":
                existing = existing[1]
            if getattr(existing, "id", None) == item.id:
                row.setText(0, getattr(item, "display_title", item.title))
                row.setText(1, item.content_type.upper())
                row.setData(
                    0, Qt.ItemDataRole.UserRole, ("content", item)
                )
                return
        row = QTreeWidgetItem()
        row.setText(0, getattr(item, "display_title", item.title))
        row.setText(1, item.content_type.upper())
        row.setData(0, Qt.ItemDataRole.UserRole, ("content", item))
        self._content_list.addTopLevelItem(row)

    def _draft_slide_lookup(self) -> dict[tuple[str, str], list[int]]:
        lookup: dict[tuple[str, str], list[int]] = {}
        draft = self._controller.state.draft
        if draft is None:
            return lookup
        for slide_index, slide in enumerate(draft.slides):
            for block in slide.blocks:
                meta = (
                    block.source_meta
                    if isinstance(block.source_meta, dict)
                    else {}
                )
                song_id, section_id = (
                    meta.get("song_id"),
                    meta.get("section_id"),
                )
                if song_id and section_id:
                    key = (str(song_id), str(section_id))
                    indexes = lookup.setdefault(key, [])
                    if slide_index not in indexes:
                        indexes.append(slide_index)
        return lookup

    def _make_slide_tree_item(
        self, parent, slide_index: int, label: str | None = None
    ) -> QTreeWidgetItem:
        item = QTreeWidgetItem(parent)
        item.setText(0, label or f"Slide {slide_index + 1}")
        item.setText(1, f"Slide {slide_index + 1}")
        item.setData(
            0, Qt.ItemDataRole.UserRole, ("draft_slide", slide_index)
        )
        item.setData(0, int(Qt.ItemDataRole.UserRole) + 2, slide_index)
        return item

    def _render_draft_tree(
        self,
        *,
        preferred_slide_index: int | None = None,
        focus_song_id: str | None = None,
    ) -> None:
        tree = self._draft_tree
        tree.blockSignals(True)
        tree.clear()
        selected_target = None
        slide_lookup = self._draft_slide_lookup()
        songs_to_expand: list[QTreeWidgetItem] = []
        draft = self._controller.state.draft

        if self._loaded_songbook is not None:
            book = self._loaded_songbook
            root = QTreeWidgetItem()
            root.setText(0, f"📖 {book.title}")
            count = len(draft.slides) if draft else 0
            root.setText(
                1, f"{len(book.songs)} songs · {count} slides in Draft"
            )
            root.setData(
                0, Qt.ItemDataRole.UserRole, ("draft_songbook", book)
            )
            tree.addTopLevelItem(root)
            root.setExpanded(True)
            for song_index, song in enumerate(book.songs):
                number = song.collection_number
                if isinstance(number, int):
                    prefix = f"{number:03d} · "
                elif number:
                    prefix = f"{number} · "
                else:
                    prefix = f"{song_index + 1:03d} · "
                song_item = QTreeWidgetItem(root)
                song_item.setText(0, f"♫ {prefix}{song.title}")
                song_indexes = sorted(
                    {
                        slide_index
                        for section in song.sections
                        for slide_index in slide_lookup.get(
                            (song.id, section.id), []
                        )
                    }
                )
                if song_indexes:
                    status = (
                        f"{len(song.sections)} sections · "
                        f"{len(song_indexes)} slides"
                    )
                else:
                    status = (
                        f"{len(song.sections)} sections · Available"
                    )
                song_item.setText(1, status)
                song_item.setData(
                    0,
                    Qt.ItemDataRole.UserRole,
                    ("draft_song", book, song),
                )
                if song.sections:
                    placeholder = QTreeWidgetItem(song_item)
                    placeholder.setText(0, "Expand to inspect sections…")
                    placeholder.setData(
                        0, Qt.ItemDataRole.UserRole, ("placeholder",)
                    )
                if song.id in self._expanded_song_ids:
                    songs_to_expand.append(song_item)
                if focus_song_id and song.id == focus_song_id:
                    selected_target = song_item
        elif draft is not None:
            root = QTreeWidgetItem()
            root.setText(0, draft.title)
            root.setText(1, f"{len(draft.slides)} slides")
            root.setData(0, Qt.ItemDataRole.UserRole, ("draft_root",))
            tree.addTopLevelItem(root)
            root.setExpanded(True)
            for index, slide in enumerate(draft.slides):
                meta = next(
                    (
                        b.source_meta
                        for b in slide.blocks
                        if isinstance(b.source_meta, dict)
                        and b.source_meta.get("song_title")
                    ),
                    {},
                )
                song_title = meta.get("song_title")
                section_label = meta.get("section_label")
                if song_title:
                    preview = (
                        f"{song_title} — {section_label or 'Section'}"
                    )
                elif slide.body:
                    preview = slide.body.split("\n", 1)[0][:55]
                else:
                    preview = f"[{slide.kind}]"
                row = self._make_slide_tree_item(
                    root, index, f"{index + 1}. {preview[:100]}"
                )
                if preferred_slide_index == index:
                    selected_target = row
            if selected_target is None and draft.slides:
                selected_target = root.child(0)

        tree.blockSignals(False)
        for song_item in songs_to_expand:
            song_item.setExpanded(True)
        if selected_target is not None:
            payload = selected_target.data(
                0, Qt.ItemDataRole.UserRole
            )
            if (
                isinstance(payload, tuple)
                and payload
                and payload[0] == "draft_song"
            ):
                selected_target.setExpanded(True)
            tree.setCurrentItem(selected_target)
        if preferred_slide_index is not None:
            self._select_tree_item_for_slide(preferred_slide_index)

    def _on_draft_tree_item_collapsed(self, item) -> None:
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(payload, tuple) and payload:
            if payload[0] == "draft_song":
                self._expanded_song_ids.discard(payload[2].id)
            elif payload[0] == "draft_section":
                self._expanded_section_ids.discard(payload[3].id)

    def _on_draft_tree_item_expanded(self, item) -> None:
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(payload, tuple) or not payload:
            return
        loaded_role = int(Qt.ItemDataRole.UserRole) + 1
        if item.data(0, loaded_role):
            return
        lookup = self._draft_slide_lookup()
        if payload[0] == "draft_song":
            _kind, book, song = payload
            self._expanded_song_ids.add(song.id)
            item.takeChildren()
            for section in sorted(
                song.sections, key=lambda value: value.position
            ):
                section_item = QTreeWidgetItem(item)
                section_item.setText(0, section.label)
                section_item.setText(
                    1, f"{section.section_type.title()} · Available"
                )
                section_item.setData(
                    0,
                    Qt.ItemDataRole.UserRole,
                    ("draft_section", book, song, section),
                )
                section_item.setToolTip(0, section.content[:1200])
                indexes = lookup.get((song.id, section.id), [])
                if indexes:
                    if len(indexes) == 1:
                        section_item.setText(
                            1,
                            f"{section.section_type.title()} · "
                            f"Slide {indexes[0] + 1}",
                        )
                        section_item.setData(
                            0,
                            int(Qt.ItemDataRole.UserRole) + 2,
                            indexes[0],
                        )
                    else:
                        section_item.setText(
                            1,
                            f"{section.section_type.title()} · "
                            f"{len(indexes)} slides",
                        )
                        for slide_index in indexes:
                            self._make_slide_tree_item(
                                section_item, slide_index
                            )
                if section.chords:
                    placeholder = QTreeWidgetItem(section_item)
                    placeholder.setText(0, "Expand to inspect chords…")
                    placeholder.setData(
                        0, Qt.ItemDataRole.UserRole, ("placeholder",)
                    )
                if section.id in self._expanded_section_ids:
                    section_item.setExpanded(True)
            item.setData(0, loaded_role, True)
            return
        if payload[0] == "draft_section":
            _kind, book, song, section = payload
            self._expanded_section_ids.add(section.id)
            for child_index in reversed(range(item.childCount())):
                child = item.child(child_index)
                child_payload = child.data(
                    0, Qt.ItemDataRole.UserRole
                )
                if (
                    isinstance(child_payload, tuple)
                    and child_payload
                    and child_payload[0] == "placeholder"
                ):
                    item.removeChild(child)
            if section.chords:
                chord = QTreeWidgetItem(item)
                chord.setText(0, "♫ Chords")
                indexes = lookup.get(
                    (song.id, f"{section.id}:chords"), []
                )
                chord.setText(
                    1,
                    f"Chords · Slide {indexes[0] + 1}"
                    if indexes
                    else "Chords · Available",
                )
                chord.setData(
                    0,
                    Qt.ItemDataRole.UserRole,
                    ("draft_chords", book, song, section),
                )
                chord.setToolTip(0, str(section.chords)[:1200])
                if indexes:
                    chord.setData(
                        0,
                        int(Qt.ItemDataRole.UserRole) + 2,
                        indexes[0],
                    )
            item.setData(0, loaded_role, True)

    def _build_selection_target(self) -> SelectionTarget:
        slide_indices: list[int] = []
        song_ids: set[str] = set()
        section_ids: set[tuple[str, str]] = set()

        for item in self._draft_tree.selectedItems():
            payload = item.data(0, Qt.ItemDataRole.UserRole)

            if not isinstance(payload, tuple) or not payload:
                idx = item.data(0, int(Qt.ItemDataRole.UserRole) + 2)
                if isinstance(idx, int):
                    slide_indices.append(idx)
                continue

            kind = payload[0]
            if kind == "draft_slide":
                slide_indices.append(payload[1])
            elif kind == "draft_song":
                song_ids.add(payload[2].id)
            elif kind == "draft_section":
                song, section = payload[2], payload[3]
                section_ids.add((song.id, section.id))
            elif kind == "draft_chords":
                song, section = payload[2], payload[3]
                section_ids.add((song.id, f"{section.id}:chords"))

        filtered_sections = tuple(
            (s, sec) for s, sec in sorted(section_ids)
            if s not in song_ids
        )
        return SelectionTarget(
            slide_indices=tuple(sorted(set(slide_indices))),
            song_ids=tuple(sorted(song_ids)),
            section_ids=filtered_sections,
        )

    def _on_draft_tree_current_changed(self, _current, _previous) -> None:
        target = self._build_selection_target()
        if target != self._controller.state.selection:
            self._controller.set_selection(target)
        self._remove_selected_btn.setEnabled(not target.is_empty())
        index = self.current_draft_slide_index()
        if index is not None:
            self.request_preview_slide.emit(index)

    def _on_draft_tree_item_double_clicked(self, item, _column: int) -> None:
        """Handle double-clicks on draft slides and songbook content."""

        payload = item.data(0, Qt.ItemDataRole.UserRole)

        # Handle songbook content first.
        # This takes priority over the slide-preview index.
        if (
                isinstance(payload, tuple)
                and payload
                and payload[0] in {
            "draft_song",
            "draft_section",
            "draft_chords",
        }
        ):
            self._add_selected_songbook_content(clicked_item=item)
            return

        # Otherwise, handle existing draft-slide preview.
        index = item.data(
            0,
            int(Qt.ItemDataRole.UserRole) + 2
        )

        if index is not None:
            self.request_preview_slide.emit(int(index))

    def _load_songbook_into_draft(
            self, songbook, *, focus_song_id: str | None = None
    ) -> None:
        target_id = f"songbook:{songbook.id}"
        current_draft = self._controller.state.draft

        # If a draft from a *different* source is currently open, save and
        # clear it before switching songbooks. Without this, the previous
        # draft persists and the cross-source guard in
        # _add_selected_songbook_content refuses every subsequent add —
        # leaving the Preview stuck on the old songbook's slides.
        if current_draft is not None and current_draft.content_id != target_id:
            self.request_save_draft.emit()
            self._controller.set_draft(None, reset_history=True)
            # Explicitly reset the preview so any stale rendered frame is
            # discarded immediately, not after the next state_changed.
            self.preview_widget.clear_preview()

        if (
                self._loaded_songbook is None
                or self._loaded_songbook.id != songbook.id
        ):
            self._expanded_song_ids.clear()
            self._expanded_section_ids.clear()

        self._loaded_songbook = songbook
        print(f"[DIAG-LOAD] loaded={songbook.id}, old_draft={self._controller.state.draft}")
        self._render_draft_tree(focus_song_id=focus_song_id)
        self.set_status(
            f"Loaded '{songbook.title}'. Expand a song to view its sections. "
            "Double-click a song to add all its sections, or double-click a "
            "section to add that section to Draft Slides."
        )

    def _add_selected_songbook_content(self, *, clicked_item=None) -> None:
        """Add selected song(s) or section(s) to the draft.

        Double-click is the primary interaction. The clicked item is passed
        explicitly so the operation does not depend on Qt selection timing.

        All expected errors are displayed in the status bar. Unexpected
        exceptions are logged with their full traceback.
        """
        if self._loaded_songbook is None:
            self.set_status(
                "Load a songbook from the Library into Draft Slides first."
            )
            return

        # Resolve the selection. Preserve multi-selection when the clicked
        # item is already selected; otherwise use the explicitly clicked item.
        if clicked_item is not None:
            selected_items = self._draft_tree.selectedItems()

            if clicked_item not in selected_items:
                selected_items = [clicked_item]
        else:
            selected_items = self._draft_tree.selectedItems()

            if not selected_items:
                current = self._draft_tree.currentItem()
                if current is not None:
                    selected_items = [current]

        if not selected_items:
            self.set_status(
                "Select one or more songs or sections in the tree, then "
                "double-click to add them to the draft."
            )
            return

        selected_by_song: dict[
            str, tuple[object, dict[str, object]]
        ] = {}
        selected_song_ids: set[str] = set()

        for item in selected_items:
            payload = item.data(0, Qt.ItemDataRole.UserRole)

            if not isinstance(payload, tuple) or not payload:
                continue

            if payload[0] == "draft_song":
                song = payload[2]
                selected_song_ids.add(song.id)

                selected_by_song.setdefault(
                    song.id,
                    (song, {section.id: section for section in song.sections})
                )

            elif payload[0] == "draft_section":
                song, section = payload[2], payload[3]

                selected_by_song.setdefault(
                    song.id, (song, {})
                )[1][section.id] = section

            elif payload[0] == "draft_chords":
                song, section = payload[2], payload[3]

                chord_section = dataclasses.replace(
                    section,
                    id=f"{section.id}:chords",
                    label=f"{section.label} — Chords",
                    section_type="chords",
                    content=str(section.chords or ""),
                    chords=None,
                )

                selected_by_song.setdefault(
                    song.id, (song, {})
                )[1][chord_section.id] = chord_section

        current_draft = self._controller.state.draft
        target_id = f"songbook:{self._loaded_songbook.id}"

        # Identify sections already present in this songbook draft.
        existing_refs: set[tuple[str, str]] = set()

        if current_draft is not None and current_draft.content_id == target_id:
            for slide in current_draft.slides:
                for block in slide.blocks:
                    meta = (
                        block.source_meta
                        if isinstance(block.source_meta, dict)
                        else {}
                    )

                    if meta.get("song_id") and meta.get("section_id"):
                        existing_refs.add(
                            (
                                str(meta["song_id"]),
                                str(meta["section_id"]),
                            )
                        )

        # Build the selected song/section collection in songbook order.
        selections = []

        for song in self._loaded_songbook.songs:
            entry = selected_by_song.get(song.id)

            if entry is None:
                continue

            sections = list(entry[1].values())

            if song.id in selected_song_ids:
                sections = list(song.sections)

            sections.sort(
                key=lambda section: (section.position, section.id)
            )

            sections = [
                section
                for section in sections
                if (song.id, section.id) not in existing_refs
            ]

            if sections:
                selections.append((song, sections))

        if not selections:
            self.set_status(
                "The selected content is already in this Draft or has no "
                "displayable sections."
            )
            return

        existing = (
            current_draft
            if current_draft is not None
               and current_draft.content_id == target_id
            else None
        )

        # Prevent content from another source from replacing the current draft.
        if current_draft is not None and existing is None:
            self.set_status(
                "Cannot add songbook content while a different draft is open. "
                "Save or clear the current draft first."
            )
            return

        from content.builder import build_songbook_selection_draft

        try:
            previous_count = (
                len(existing.slides) if existing is not None else 0
            )

            draft = build_songbook_selection_draft(
                self._loaded_songbook,
                selections,
                existing_draft=existing,
                profile=self._current_profile,
            )

        except ValueError as exc:
            self.set_status(f"Cannot add songbook content: {exc}")
            return

        except Exception as exc:
            log.exception(
                "Unexpected error adding songbook content (songbook=%r, "
                "selected songs=%d)",
                self._loaded_songbook.id,
                len(selected_by_song),
            )

            self.set_status(
                f"Cannot add songbook content: "
                f"{type(exc).__name__}: {exc}"
            )
            return

        target_idx = (
            min(previous_count, len(draft.slides) - 1)
            if draft.slides
            else None
        )

        self._pending_preferred_slide_index = target_idx

        print(f"[DIAG-ADD] new_draft={draft.content_id}, slides={len(draft.slides)}, "
              f"existing={self._controller.state.draft}")

        self._controller.set_draft(
            draft,
            reset_history=(existing is None),
        )

        added_count = sum(
            len(sections) for _song, sections in selections
        )
        total_slides = len(draft.slides)

        self.set_status(
            f"Added {added_count} section(s) from "
            f"{len(selections)} song(s). Draft now has "
            f"{total_slides} slide(s)."
        )

    def _select_tree_item_for_slide(self, slide_index: int) -> None:
        self._select_draft_slide(slide_index)

    def _select_draft_slide(self, slide_index: int) -> None:
        draft = self._controller.state.draft
        if not draft or not 0 <= slide_index < len(draft.slides):
            return
        target_role = int(Qt.ItemDataRole.UserRole) + 2
        slide = draft.slides[slide_index]
        meta = next(
            (
                b.source_meta
                for b in slide.blocks
                if isinstance(b.source_meta, dict)
                and b.source_meta.get("song_id")
            ),
            {},
        )
        if self._loaded_songbook is not None and meta:
            song_id = meta.get("song_id")
            section_id = meta.get("section_id")
            root = (
                self._draft_tree.topLevelItem(0)
                if self._draft_tree.topLevelItemCount()
                else None
            )
            if root is not None:
                for si in range(root.childCount()):
                    song_item = root.child(si)
                    sp = song_item.data(0, Qt.ItemDataRole.UserRole)
                    if (
                        isinstance(sp, tuple)
                        and sp[0] == "draft_song"
                        and sp[2].id == song_id
                    ):
                        song_item.setExpanded(True)
                        for qi in range(song_item.childCount()):
                            section_item = song_item.child(qi)
                            qp = section_item.data(
                                0, Qt.ItemDataRole.UserRole
                            )
                            if not (
                                isinstance(qp, tuple)
                                and qp[0] == "draft_section"
                            ):
                                continue
                            base_id = qp[3].id
                            if section_id == f"{base_id}:chords":
                                section_item.setExpanded(True)
                                for ci in range(section_item.childCount()):
                                    chord_item = section_item.child(ci)
                                    if (
                                        chord_item.data(0, target_role)
                                        == slide_index
                                    ):
                                        self._draft_tree.setCurrentItem(
                                            chord_item
                                        )
                                        self._draft_tree.scrollToItem(
                                            chord_item
                                        )
                                        return
                            if (
                                section_item.data(0, target_role)
                                == slide_index
                            ):
                                self._draft_tree.setCurrentItem(
                                    section_item
                                )
                                self._draft_tree.scrollToItem(
                                    section_item
                                )
                                return
                            for ci in range(section_item.childCount()):
                                child = section_item.child(ci)
                                if (
                                    child.data(0, target_role)
                                    == slide_index
                                ):
                                    self._draft_tree.setCurrentItem(child)
                                    self._draft_tree.scrollToItem(child)
                                    return

        def walk(parent):
            for index in range(parent.childCount()):
                child = parent.child(index)
                if child.data(0, target_role) == slide_index:
                    return child
                found = walk(child)
                if found is not None:
                    return found
            return None

        for top_index in range(self._draft_tree.topLevelItemCount()):
            found = walk(self._draft_tree.topLevelItem(top_index))
            if found is not None:
                self._draft_tree.setCurrentItem(found)
                self._draft_tree.scrollToItem(found)
                return

    # =========================================================
    # STATUS / MONITOR
    # =========================================================

    def is_auto_run(self) -> bool:
        return self._auto_mode.isChecked()

    def set_status(self, text: str) -> None:
        self._status.setText(text)

    def set_playing(
        self, playing: bool, *, manual_presentation: bool = False
    ) -> None:
        self._start_btn.setEnabled(
            not playing and not manual_presentation
        )
        self._pause_btn.setEnabled(
            playing and not manual_presentation
        )
        self._restart_btn.setEnabled(not manual_presentation)
        self._end_btn.setEnabled(manual_presentation)

    def update_monitor(self, state) -> None:
        self._monitor_headline.setText(
            state.headline or "No active verse"
        )
        self._monitor_countdown.setText(state.countdown)
        self._monitor_status.setText(state.status)
        parts: list[str] = []
        if state.next_title:
            parts.append(f"Next: {state.next_title}")
        if state.pending_bible:
            parts.append(f"Pending: {state.pending_bible}")
        if state.manual_progress:
            parts.append(state.manual_progress)
        if state.bible_note:
            parts.append(state.bible_note)
        self._monitor_detail.setText("  •  ".join(parts))
        self.set_playing(
            state.status == "Playing",
            manual_presentation=state.mode == "manual_content",
        )

    def enqueue(self, event) -> None:
        self._pending.append(event)
        preview = event.text[:50] + (
            "…" if len(event.text) > 50 else ""
        )
        self._queue.addItem(
            f"{event.book} {event.chapter}:{event.verse} — {preview}"
        )
        self._status.setText(f"{len(self._pending)} pending approval")

    def set_global_background(self, profile: PresentationProfile) -> None:
        self._background_profile = profile
        self._fit_combo.blockSignals(True)
        self._overlay_slider.blockSignals(True)
        self._fit_combo.setCurrentText(profile.background_fit)
        self._overlay_slider.setValue(
            profile.background_overlay_opacity
        )
        self._fit_combo.blockSignals(False)
        self._overlay_slider.blockSignals(False)

    # =========================================================
    # TYPOGRAPHY
    # =========================================================

    def _on_typography_controls_changed(self, *_args) -> None:
        if self._syncing_profile_controls:
            return
        if self._controller.state.draft is None:
            return
        position = self._body_position_combo.currentText()
        body_x, body_y, body_width, body_height = BODY_PRESETS[position]
        updated = dataclasses.replace(
            self._current_profile,
            base_point_size=self._font_size_spin.value(),
            min_font_point_size=self._min_font_spin.value(),
            word_wrap=self._word_wrap_check.isChecked(),
            alignment=self._horizontal_alignment_combo.currentText(),
            auto_font_reduction=self._auto_fit_check.isChecked(),
            vertical_alignment=self._vertical_alignment_combo.currentText(),
            body_x_fraction=body_x,
            body_y_fraction=body_y,
            body_width_fraction=body_width,
            body_height_fraction=body_height,
            **{
                key: spin.value()
                for key, spin in self._margin_spins.items()
            },
        )
        self._current_profile = updated
        self.request_profile_change.emit(updated)

    def _choose_text_colour(self) -> None:
        from PySide6.QtGui import QColor

        selected = QColorDialog.getColor(
            QColor(self._current_profile.foreground_color),
            self,
            "Choose presentation text colour",
        )
        if not selected.isValid():
            return
        updated = dataclasses.replace(
            self._current_profile,
            foreground_color=selected.name(),
        )
        self._current_profile = updated
        self.request_profile_change.emit(updated)

    def _on_profile_combo_changed(self, name: str) -> None:
        profile = self._profiles.get(name)
        if profile:
            self._current_profile = profile
            self.request_profile_change.emit(profile)

    # =========================================================
    # WALLPAPER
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
        self.request_wallpaper_selected.emit(path)

    def _remove_wallpaper(self) -> None:
        new_profile = dataclasses.replace(
            self._background_profile, background_image=None
        )
        self._background_profile = new_profile
        self.request_background_change.emit(new_profile)

    def _on_fit_changed(self, fit: str) -> None:
        new_profile = dataclasses.replace(
            self._background_profile, background_fit=fit
        )
        self._background_profile = new_profile
        self.request_background_change.emit(new_profile)

    def _on_overlay_changed(self, val: int) -> None:
        new_profile = dataclasses.replace(
            self._background_profile,
            background_overlay_opacity=val,
        )
        self._background_profile = new_profile
        self.request_background_change.emit(new_profile)

    # =========================================================
    # CONTENT
    # =========================================================

    def _choose_content_file(self) -> None:
        from content.upload_policy import (
            UnsupportedUploadError,
            validate_draft_upload,
        )

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import content",
            "",
            "OpenVerse Files (*.txt *.vpc *.docx *.doc *.pdf)",
        )
        if not path:
            return
        try:
            validate_draft_upload(path)
        except UnsupportedUploadError as exc:
            QMessageBox.warning(self, "Unsupported file", str(exc))
            return
        self._status.setText(f"Importing {Path(path).name}…")
        self.request_content_upload.emit(
            path, self._pdf_mode.currentText()
        )

    def _load_selected_content(self) -> None:
        row = self._content_list.currentItem()
        if row is None:
            return
        payload = row.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(payload, tuple) or not payload:
            return
        node_type = payload[0]
        if node_type == "songbook":
            self._load_songbook_into_draft(payload[1])
            return
        if node_type == "song_preview":
            _kind, songbook, song = payload
            self._load_songbook_into_draft(
                songbook, focus_song_id=song.id
            )
            return
        if node_type != "content":
            return

        item = payload[1]
        from content.builder import build_draft

        try:
            if self._controller.state.draft is not None:
                self.request_save_draft.emit()
            self._loaded_songbook = None
            self._expanded_song_ids.clear()
            self._expanded_section_ids.clear()
            draft = build_draft(item)
            self._pending_preferred_slide_index = (
                0 if draft.slides else None
            )
            self._controller.set_draft(draft, reset_history=True)
            self.set_status(
                f"Draft ready ({len(draft.slides)} slides). "
                "Approve before presenting."
            )
        except Exception as exc:
            self._pending_preferred_slide_index = None
            QMessageBox.warning(
                self, "Cannot generate draft", str(exc)
            )

    # =========================================================
    # STRUCTURAL EDITING
    # =========================================================

    def _structural_action(self, what: str) -> None:
        idx = self.current_draft_slide_index()
        draft = self._controller.state.draft
        if idx is None or draft is None:
            self.set_status("Select a draft slide first.")
            return

        from content.session import DraftEditor

        new_body: str | None = None
        if what == "edit":
            body = draft.slides[idx].body
            text, accepted = QInputDialog.getMultiLineText(
                self, "Edit slide body", "Body:", body
            )
            if not accepted:
                return
            new_body = text

        def mutate(d: DraftPresentation):
            ed = DraftEditor(d)
            ok = False
            if what == "split":
                ok = ed.split(idx)
            elif what == "merge":
                ok = ed.merge(idx)
            elif what == "up":
                ok = ed.move(idx, -1)
            elif what == "down":
                ok = ed.move(idx, +1)
            elif what == "edit" and new_body is not None:
                ok = ed.edit_body(idx, new_body)
            return ed.draft, ok

        if self._apply_draft_change(what.capitalize(), mutate):
            self.set_status(
                f"Draft modified ({what}). Re-approve before presenting."
            )
        else:
            self.set_status(
                f"No change ({what} not applicable to this slide)."
            )

    def _remove_selected(self) -> None:
        target = self._build_selection_target()
        if target.is_empty():
            self.set_status(
                "Select a slide, section, or song to remove."
            )
            return
        if self._controller.apply_selection_removal(target):
            self.set_status("Removed selection from Draft.")
        else:
            self.set_status(
                "Nothing to remove (selection already empty or inapplicable)."
            )

    def _clear_draft(self) -> None:
        if self._controller.state.draft is None:
            return
        if self._controller.clear_draft():
            self.set_status("Draft cleared.")
        else:
            self.set_status("Draft is already empty.")

    # =========================================================
    # APPROVAL / PRESENTATION
    # =========================================================

    def _emit_approve_draft(self) -> None:
        draft = self._controller.state.draft
        if draft is None:
            QMessageBox.information(
                self, "No draft",
                "Load content into the Draft first. For songbooks: select sections "
                "in the tree, then click '＋ Add selected song / section to Draft'."
            )
            return
        if not draft.slides:
            QMessageBox.information(
                self, "Empty draft",
                "The Draft contains no slides. Select sections in the tree and "
                "click '＋ Add selected song / section to Draft' before approving."
            )
            return
        from content.session import DraftEditor

        editor = DraftEditor(draft)
        editor.approve()
        self._controller.set_draft(editor.draft, reset_history=False)
        approved = self._controller.state.draft
        self.request_approve_draft.emit(approved)
        self.set_status(
            f"Approved at revision {approved.revision}. Ready to present."
        )

    def _emit_present(self) -> None:
        """Single Present button.

        - No slide selected → start from the beginning.
        - Slide (or single-slide section) selected → start from that slide.
        """
        draft = self._controller.state.draft
        if draft is None:
            QMessageBox.information(self, "No draft", "Load a draft first.")
            return
        if not draft.approved:
            QMessageBox.information(
                self,
                "Not approved",
                "Approve the current draft revision before presenting.",
            )
            return

        index = self.current_draft_slide_index()
        if index is not None:
            self.request_present_selected_slide.emit(index)
        else:
            self.request_present_content.emit(draft)

    def _emit_update_live(self) -> None:
        draft = self._controller.state.draft
        if draft is None:
            return
        if not draft.approved:
            QMessageBox.information(
                self,
                "Not approved",
                "Approve the edited revision before updating Live.",
            )
            return
        index = self.current_draft_slide_index()
        if index is None:
            self.set_status(
                "Select the Draft slide that is currently live before "
                "choosing Update Live."
            )
            return
        self.request_update_live.emit(index)

    # =========================================================
    # PROJECTOR
    # =========================================================

    def _emit_screen_selection(self) -> None:
        data = self._screen_combo.currentData()
        if data is None:
            self.set_status(
                "No projector display is available to select."
            )
            return
        self.request_choose_audience_screen.emit(int(data))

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
        self.set_status(f"{len(self._pending)} pending approval")