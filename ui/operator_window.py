
"""Operator workspace: left controls + right (Preview over Live Monitor)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

from PySide6.QtCore import Qt, Signal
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

from content.models import DraftPresentation, PresentationProfile
from content.profiles import builtin_profiles
from ui.preview_window import PreviewWindow


BODY_PRESETS = {
    # x, y, width, height as fractions of the reference slide canvas.
    "Full area": (0.00, 0.00, 1.00, 1.00),
    "Upper area": (0.05, 0.05, 0.90, 0.45),
    "Centre area": (0.08, 0.18, 0.84, 0.64),
    "Lower third": (0.08, 0.56, 0.84, 0.36),
}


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
    request_present_selected_slide = Signal(int)
    request_update_live = Signal(int)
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
    request_background_change = Signal(object)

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
        self._loaded_songbook = None

        self._current_profile: PresentationProfile = PresentationProfile(name="Default")
        self._background_profile: PresentationProfile = PresentationProfile(name="Global")
        self._syncing_profile_controls = False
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

        # Library: songbooks are parent nodes; ordinary files remain leaf items.
        self._content_list = QTreeWidget()
        self._content_list.setColumnCount(2)
        self._content_list.setHeaderLabels(["Library", "Contents"])
        self._content_list.setMinimumHeight(120)
        self._content_list.setColumnWidth(0, 340)
        self._content_list.setUniformRowHeights(True)
        self._content_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._content_list.itemDoubleClicked.connect(
            lambda *_args: self._load_selected_content()
        )

        self._load_btn = QPushButton("Load selected into Draft")
        self._load_btn.clicked.connect(self._load_selected_content)

        library_tools = QHBoxLayout()
        library_tools.addWidget(QLabel("Library:"))
        library_tools.addStretch(1)
        expand_library_btn = QPushButton("Expand")
        collapse_library_btn = QPushButton("Collapse")
        expand_library_btn.clicked.connect(self._content_list.expandAll)
        collapse_library_btn.clicked.connect(self._content_list.collapseAll)
        library_tools.addWidget(expand_library_btn)
        library_tools.addWidget(collapse_library_btn)
        v.addLayout(library_tools)
        v.addWidget(self._content_list)
        v.addWidget(self._load_btn)

        # Songbook browser: a second hierarchy for choosing songs/sections.
        # Loading a songbook expands its root, but each song starts collapsed.
        browser_tools = QHBoxLayout()
        browser_tools.addWidget(QLabel("Draft content browser:"))
        browser_tools.addStretch(1)
        expand_browser_btn = QPushButton("Expand all")
        collapse_browser_btn = QPushButton("Collapse all")
        browser_tools.addWidget(expand_browser_btn)
        browser_tools.addWidget(collapse_browser_btn)
        v.addLayout(browser_tools)

        self._draft_content_tree = QTreeWidget()
        self._draft_content_tree.setColumnCount(2)
        self._draft_content_tree.setHeaderLabels(["Song / Section", "Type"])
        self._draft_content_tree.setMinimumHeight(150)
        self._draft_content_tree.setColumnWidth(0, 340)
        self._draft_content_tree.setUniformRowHeights(True)
        self._draft_content_tree.setToolTip(
            "Select a song to add all its lyric sections, or Ctrl-select individual sections."
        )
        self._draft_content_tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        expand_browser_btn.clicked.connect(self._draft_content_tree.expandAll)
        collapse_browser_btn.clicked.connect(self._draft_content_tree.collapseAll)
        self._draft_content_tree.itemDoubleClicked.connect(
            lambda *_args: self._add_selected_songbook_content()
        )
        self._draft_content_tree.itemExpanded.connect(self._on_draft_tree_item_expanded)
        v.addWidget(self._draft_content_tree)

        self._add_selected_to_draft_btn = QPushButton("＋ Add selected song / section to Draft")
        self._add_selected_to_draft_btn.clicked.connect(self._add_selected_songbook_content)
        v.addWidget(self._add_selected_to_draft_btn)

        # Draft slides
        self._draft_list = QListWidget()
        self._draft_list.setMinimumHeight(120)

        # Selection changes (mouse or keyboard) load the chosen slide into
        # Preview. This never changes the Live audience display.
        self._draft_list.currentRowChanged.connect(
            self._preview_selected_row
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
        self._present_btn = QPushButton("Present all")
        self._present_selected_btn = QPushButton("Present selected")
        self._update_live_btn = QPushButton("Update Live")
        self._end_btn = QPushButton("End")
        self._save_btn = QPushButton("Save")

        self._approve_draft_btn.clicked.connect(
            self._emit_approve_draft
        )

        self._present_btn.clicked.connect(
            self._emit_present
        )

        self._present_selected_btn.clicked.connect(self._emit_present_selected_slide)
        self._update_live_btn.clicked.connect(self._emit_update_live)

        self._end_btn.clicked.connect(
            self.request_content_end.emit
        )

        self._save_btn.clicked.connect(
            self.request_save_draft.emit
        )

        ctrl_row.addWidget(self._approve_draft_btn)
        ctrl_row.addWidget(self._present_btn)
        ctrl_row.addWidget(self._present_selected_btn)
        ctrl_row.addWidget(self._update_live_btn)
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

        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(12, 180)
        self._font_size_spin.setSuffix(" pt")
        self._font_size_spin.valueChanged.connect(self._on_typography_controls_changed)

        self._min_font_spin = QSpinBox()
        self._min_font_spin.setRange(8, 100)
        self._min_font_spin.setSuffix(" pt min")
        self._min_font_spin.valueChanged.connect(self._on_typography_controls_changed)

        self._word_wrap_check = QCheckBox("Automatic word wrap")
        self._word_wrap_check.toggled.connect(self._on_typography_controls_changed)
        self._auto_fit_check = QCheckBox("Automatically reduce font to fit")
        self._auto_fit_check.toggled.connect(self._on_typography_controls_changed)

        self._horizontal_alignment_combo = QComboBox()
        self._horizontal_alignment_combo.addItems(["left", "center", "right"])
        self._horizontal_alignment_combo.currentTextChanged.connect(self._on_typography_controls_changed)

        self._vertical_alignment_combo = QComboBox()
        self._vertical_alignment_combo.addItems(["top", "middle", "bottom"])
        self._vertical_alignment_combo.currentTextChanged.connect(self._on_typography_controls_changed)

        self._body_position_combo = QComboBox()
        self._body_position_combo.addItems(["Full area", "Upper area", "Centre area", "Lower third"])
        self._body_position_combo.currentTextChanged.connect(self._on_typography_controls_changed)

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

        # Independent body-area inset margins, measured on the 1920x1080
        # reference canvas and scaled by the LayoutEngine for each output.
        margin_row = QHBoxLayout()
        self._margin_spins = {}
        for key, label in (("margin_top", "Top"), ("margin_bottom", "Bottom"),
                           ("margin_left", "Left"), ("margin_right", "Right")):
            spin = QSpinBox()
            spin.setRange(0, 600)
            spin.setSuffix(" px")
            spin.valueChanged.connect(self._on_typography_controls_changed)
            self._margin_spins[key] = spin
            margin_row.addWidget(QLabel(label))
            margin_row.addWidget(spin)
        v.addLayout(margin_row)

        v.addWidget(self._text_color_btn)

        # Wallpaper controls are global: same image for hymn and Bible output.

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

        had_previous_draft = self._draft is not None
        previous_row = self._draft_list.currentRow()
        self._draft = draft
        self._current_profile = draft.profile
        self._syncing_profile_controls = True
        try:
            self.set_profile_combo(draft.profile.name)
            self._font_size_spin.setValue(draft.profile.base_point_size)
            self._min_font_spin.setValue(draft.profile.min_font_point_size)
            self._word_wrap_check.setChecked(draft.profile.word_wrap)
            self._horizontal_alignment_combo.setCurrentText(draft.profile.alignment)
            self._auto_fit_check.setChecked(draft.profile.auto_font_reduction)
            self._vertical_alignment_combo.setCurrentText(draft.profile.vertical_alignment)
            current_geometry = (
                draft.profile.body_x_fraction,
                draft.profile.body_y_fraction,
                draft.profile.body_width_fraction,
                draft.profile.body_height_fraction,
            )
            position = min(
                BODY_PRESETS,
                key=lambda name: sum(
                    abs(a - b) for a, b in zip(current_geometry, BODY_PRESETS[name])
                ),
            )
            self._body_position_combo.setCurrentText(position)
            for key, spin in self._margin_spins.items():
                spin.setValue(int(getattr(draft.profile, key)))
            self._fit_combo.setCurrentText(self._background_profile.background_fit)
            self._overlay_slider.setValue(self._background_profile.background_overlay_opacity)
        finally:
            self._syncing_profile_controls = False

        self._draft_list.clear()

        for index, slide in enumerate(draft.slides):

            source_meta = next(
                (block.source_meta for block in slide.blocks
                 if isinstance(block.source_meta, dict) and block.source_meta.get("song_title")),
                {},
            )
            song_title = source_meta.get("song_title")
            section_label = source_meta.get("section_label")
            if song_title:
                preview = f"{song_title} — {section_label or 'Section'}"
            else:
                preview = slide.body.split("\n", 1)[0][:40] if slide.body else f"[{slide.kind}]"

            self._draft_list.addItem(f"{index + 1}. {preview[:90]}")

        if draft.slides:
            selected_row = previous_row if had_previous_draft and previous_row >= 0 else 0
            selected_row = min(selected_row, len(draft.slides) - 1)
            self._draft_list.setCurrentRow(selected_row)

    def set_profile_combo(self, name: str) -> None:

        idx = self._profile_combo.findText(name)

        if idx >= 0:

            self._profile_combo.blockSignals(True)

            self._profile_combo.setCurrentIndex(idx)

            self._profile_combo.blockSignals(False)

    def add_songbook(self, songbook) -> None:
        """Add/update one collapsible songbook parent in the Library tree."""
        existing_item = None
        for index in range(self._content_list.topLevelItemCount()):
            candidate = self._content_list.topLevelItem(index)
            payload = candidate.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(payload, tuple) and payload and payload[0] == "songbook":
                current_book = payload[1]
                if getattr(current_book, "id", None) == songbook.id:
                    existing_item = candidate
                    break

        if existing_item is None:
            existing_item = QTreeWidgetItem()
            self._content_list.addTopLevelItem(existing_item)
        else:
            existing_item.takeChildren()

        abbreviation = f" [{songbook.abbreviation}]" if songbook.abbreviation else ""
        existing_item.setText(0, f"📖 {songbook.title}{abbreviation}")
        existing_item.setText(1, f"{len(songbook.songs)} songs")
        existing_item.setToolTip(0, f"Source: {songbook.source_name}\nFormat: {songbook.source_format}")
        existing_item.setData(0, Qt.ItemDataRole.UserRole, ("songbook", songbook))

        for song_index, song in enumerate(songbook.songs):
            number = song.collection_number
            prefix = f"{number:03d} · " if isinstance(number, int) else (f"{number} · " if number else f"{song_index + 1:03d} · ")
            child = QTreeWidgetItem(existing_item)
            child.setText(0, f"♫ {prefix}{song.title}")
            child.setText(1, f"{len(song.sections)} sections")
            child.setData(0, Qt.ItemDataRole.UserRole, ("song_preview", songbook, song))
        existing_item.setExpanded(False)

    def add_content_item(self, item) -> None:
        """Add/update a non-songbook resource in the Library tree."""
        for index in range(self._content_list.topLevelItemCount()):
            row = self._content_list.topLevelItem(index)
            existing = row.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(existing, tuple) and existing and existing[0] == "content":
                existing = existing[1]
            if getattr(existing, "id", None) == item.id:
                row.setText(0, getattr(item, "display_title", item.title))
                row.setText(1, item.content_type.upper())
                row.setData(0, Qt.ItemDataRole.UserRole, ("content", item))
                return

        row = QTreeWidgetItem()
        row.setText(0, getattr(item, "display_title", item.title))
        row.setText(1, item.content_type.upper())
        row.setData(0, Qt.ItemDataRole.UserRole, ("content", item))
        self._content_list.addTopLevelItem(row)

    def _load_songbook_browser(self, songbook, *, focus_song_id: str | None = None) -> None:
        self._loaded_songbook = songbook
        self._draft_content_tree.clear()
        root = QTreeWidgetItem()
        root.setText(0, f"📖 {songbook.title}")
        root.setText(1, f"{len(songbook.songs)} songs")
        root.setData(0, Qt.ItemDataRole.UserRole, ("songbook", songbook))
        self._draft_content_tree.addTopLevelItem(root)
        focus_item = None

        for song_index, song in enumerate(songbook.songs):
            number = song.collection_number
            prefix = f"{number:03d} · " if isinstance(number, int) else (f"{number} · " if number else f"{song_index + 1:03d} · ")
            song_item = QTreeWidgetItem(root)
            song_item.setText(0, f"♫ {prefix}{song.title}")
            song_item.setText(1, f"{len(song.sections)} sections")
            song_item.setData(0, Qt.ItemDataRole.UserRole, ("song", song))
            if song.sections:
                placeholder = QTreeWidgetItem(song_item)
                placeholder.setText(0, "Expand to load sections…")
                placeholder.setText(1, "")
            if song.id == focus_song_id:
                focus_item = song_item

        root.setExpanded(True)
        if focus_item is not None:
            focus_item.setExpanded(True)
            self._draft_content_tree.setCurrentItem(focus_item)
        self.set_status(
            f"Loaded songbook '{songbook.title}' into Draft browser. "
            "Expand a song to inspect its sections; select a song or sections to add."
        )

    def _on_draft_tree_item_expanded(self, item) -> None:
        """Populate a song's section rows only when that song is expanded."""
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(payload, tuple) or not payload or payload[0] != "song":
            return
        loaded_role = int(Qt.ItemDataRole.UserRole) + 1
        if item.data(0, loaded_role):
            return
        song = payload[1]
        item.takeChildren()
        for section in sorted(song.sections, key=lambda value: value.position):
            section_item = QTreeWidgetItem(item)
            section_item.setText(0, section.label)
            section_item.setText(1, section.section_type)
            section_item.setData(0, Qt.ItemDataRole.UserRole, ("section", song, section))
            section_item.setToolTip(0, section.content[:1200])
            if section.chords:
                chord_item = QTreeWidgetItem(section_item)
                chord_item.setText(0, "♫ Chords")
                chord_item.setText(1, "chords")
                chord_item.setData(0, Qt.ItemDataRole.UserRole, ("chords", song, section))
                chord_item.setToolTip(0, str(section.chords)[:1200])
        item.setData(0, loaded_role, True)

    def _add_selected_songbook_content(self) -> None:
        if self._loaded_songbook is None:
            self.set_status("Load a songbook into the Draft content browser first.")
            return
        selected_items = self._draft_content_tree.selectedItems()
        if not selected_items:
            self.set_status("Select one or more songs or sections first.")
            return

        selected_by_song: dict[str, tuple[object, dict[str, object]]] = {}
        selected_song_ids: set[str] = set()
        for item in selected_items:
            payload = item.data(0, Qt.ItemDataRole.UserRole)
            if not isinstance(payload, tuple) or not payload:
                continue
            if payload[0] == "song":
                song = payload[1]
                selected_song_ids.add(song.id)
                selected_by_song.setdefault(song.id, (song, {s.id: s for s in song.sections}))
            elif payload[0] == "section":
                song, section = payload[1], payload[2]
                selected_by_song.setdefault(song.id, (song, {}))
                selected_by_song[song.id][1][section.id] = section
            elif payload[0] == "chords":
                song, section = payload[1], payload[2]
                selected_by_song.setdefault(song.id, (song, {}))
                chord_section = dataclasses.replace(
                    section,
                    id=f"{section.id}:chords",
                    label=f"{section.label} — Chords",
                    section_type="chords",
                    content=str(section.chords or ""),
                    chords=None,
                )
                selected_by_song[song.id][1][chord_section.id] = chord_section

        # A selected song represents all of its sections, so ignore redundant
        # child selections. Keep song order from the source book, not click order.
        selections = []
        for song in self._loaded_songbook.songs:
            entry = selected_by_song.get(song.id)
            if entry is None:
                continue
            sections = list(entry[1].values())
            if song.id in selected_song_ids:
                sections = list(song.sections)
            sections.sort(key=lambda value: value.position)
            if sections:
                selections.append((song, sections))

        if not selections:
            self.set_status("The selected nodes do not contain any sections.")
            return

        from content.builder import build_songbook_selection_draft
        existing = self._draft if self._draft and self._draft.content_id == "songbook-selection" else None
        if self._draft is not None and existing is None:
            answer = QMessageBox.question(
                self,
                "Start song selection draft?",
                "A different draft is currently open. Start a new song selection draft?\n"
                "OpenVerse will save the current draft before starting the song selection draft.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            self.request_save_draft.emit()

        try:
            previous_slide_count = len(existing.slides) if existing is not None else 0
            draft = build_songbook_selection_draft(
                self._loaded_songbook,
                selections,
                existing_draft=existing,
                profile=self._current_profile,
            )
            self.set_draft(draft)
            if draft.slides:
                self._draft_list.setCurrentRow(min(previous_slide_count, len(draft.slides) - 1))
            self.set_status(
                f"Added {sum(len(parts) for _song, parts in selections)} section(s) "
                f"from {len(selections)} song(s) to Draft. Review and approve before presenting."
            )
        except Exception as exc:
            QMessageBox.warning(self, "Cannot add songbook content", str(exc))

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

    def set_global_background(self, profile: PresentationProfile) -> None:
        self._background_profile = profile
        self._fit_combo.blockSignals(True)
        self._overlay_slider.blockSignals(True)
        self._fit_combo.setCurrentText(profile.background_fit)
        self._overlay_slider.setValue(profile.background_overlay_opacity)
        self._fit_combo.blockSignals(False)
        self._overlay_slider.blockSignals(False)

    def _on_typography_controls_changed(self, *_args) -> None:
        if self._syncing_profile_controls or self._draft is None:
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
            **{key: spin.value() for key, spin in self._margin_spins.items()},
        )
        self._current_profile = updated
        self.request_profile_change.emit(updated)

    def _choose_text_colour(self) -> None:
        from PySide6.QtGui import QColor
        selected = QColorDialog.getColor(QColor(self._current_profile.foreground_color), self, "Choose presentation text colour")
        if not selected.isValid():
            return
        updated = dataclasses.replace(self._current_profile, foreground_color=selected.name())
        self._current_profile = updated
        self.request_profile_change.emit(updated)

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
            self._background_profile,
            background_image=None,
        )

        self._background_profile = new_profile
        self.request_background_change.emit(new_profile)

    def _on_fit_changed(self, fit: str) -> None:

        new_profile = dataclasses.replace(self._background_profile, background_fit=fit)
        self._background_profile = new_profile
        self.request_background_change.emit(new_profile)

    def _on_overlay_changed(self, val: int) -> None:

        new_profile = dataclasses.replace(self._background_profile, background_overlay_opacity=val)
        self._background_profile = new_profile
        self.request_background_change.emit(new_profile)

    # =========================================================
    # CONTENT HANDLERS
    # =========================================================

    def _choose_content_file(self) -> None:

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import content",
            "",
            "Supported (*.txt *.docx *.doc *.pdf *.jpg *.jpeg *.png *.vpc);;"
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
        payload = row.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(payload, tuple) or not payload:
            return
        node_type = payload[0]

        if node_type == "songbook":
            self._load_songbook_browser(payload[1])
            return
        if node_type == "song_preview":
            _kind, songbook, song = payload
            self._load_songbook_browser(songbook, focus_song_id=song.id)
            return
        if node_type != "content":
            return

        item = payload[1]
        from content.builder import build_draft
        try:
            draft = build_draft(item)
            self._loaded_songbook = None
            self._draft_content_tree.clear()
            self.set_draft(draft)
            self.set_status(
                f"Draft ready ({len(draft.slides)} slides). Approve before presenting."
            )
        except Exception as exc:
            QMessageBox.warning(self, "Cannot generate draft", str(exc))

    # =========================================================
    # DRAFT PREVIEW AND EDITING
    # =========================================================

    def _preview_selected_row(self, index: int) -> None:
        """Load a selected draft slide into Preview, never into Live."""
        if index >= 0 and self._draft is not None:
            self.request_preview_slide.emit(index)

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

    def _emit_present_selected_slide(self) -> None:
        if self._draft is None:
            QMessageBox.information(self, "No draft", "Load a presentation first.")
            return
        if not self._draft.approved:
            QMessageBox.information(self, "Not approved", "Approve the current draft revision before presenting.")
            return
        index = self._draft_list.currentRow()
        if index >= 0:
            self.request_present_selected_slide.emit(index)

    def _emit_update_live(self) -> None:
        if self._draft is None:
            return
        if not self._draft.approved:
            QMessageBox.information(self, "Not approved", "Approve the edited revision before updating Live.")
            return
        index = self._draft_list.currentRow()
        if index >= 0:
            self.request_update_live.emit(index)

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
