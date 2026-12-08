"""Standalone QML prototype — renders a real ManualSlide at 1280x720.

Run:  python -m prototypes.qml_renderer.prototype

Arrow keys: Left/Right to step through the fixture hymn.
Esc: quit.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView

from content.builder import build_presentation_from_draft
from content.models import (
    DraftPresentation,
    PresentationProfile,
    SlideContent,
    SourceBlock,
)
from presentation.qml_adapter import QmlSlideAdapter


_STANZAS = [
    "Amazing grace, how sweet the sound\nThat saved a wretch like me",
    "I once was lost, but now am found\nWas blind, but now I see",
    "'Twas grace that taught my heart to fear\nAnd grace my fears relieved",
    "How precious did that grace appear\nThe hour I first believed",
    "Through many dangers, toils and snares\nI have already come",
]


def _fixture_presentation():
    blocks = []
    slides = []
    for i, text in enumerate(_STANZAS):
        block = SourceBlock(kind="stanza", text=text, line_count=2, source_index=i)
        blocks.append(block)
        slides.append(
            SlideContent(
                slide_id=f"s{i}",
                body=text,
                blocks=(block,),
                source_block_indices=(i,),
            )
        )
    draft = DraftPresentation(
        id="fixture",
        content_id="fixture",
        title="Amazing Grace",
        slides=slides,
        profile=PresentationProfile(
            name="Hymn",
            font_family="Georgia",
            base_point_size=56,
            line_leading=1.05,
            stanza_spacing=32,
            background_color="#0b0d10",
            foreground_color="#f4f1ea",
            accent_color="#d8c48a",
        ),
        source_blocks=tuple(blocks),
        revision=0,
        approved_revision=0,
    )
    return build_presentation_from_draft(draft)


def _qml_path() -> Path:
    """Look for SlideView.qml next to the prototype first, then in production.

    FIX: previously only looked next to prototype.py. Now also falls back to
    presentation/qml/SlideView.qml so there is one canonical QML file.
    """
    local = Path(__file__).parent / "SlideView.qml"
    if local.exists():
        return local
    repo_root = Path(__file__).resolve().parents[2]
    prod = repo_root / "presentation" / "qml" / "SlideView.qml"
    if prod.exists():
        return prod
    raise FileNotFoundError(
        f"SlideView.qml not found.\n"
        f"Looked in:\n  {local}\n  {prod}\n"
        f"Create one of these (content from the Phase 2 delivery)."
    )


class _KeyFilter(QObject):
    def __init__(self, view, slides, profile, adapter, parent=None):
        super().__init__(parent)
        self._view = view
        self._slides = slides
        self._profile = profile
        self._adapter = adapter
        self._index = 0
        self._apply()

    def _apply(self) -> None:
        self._adapter.update(self._slides[self._index], self._profile)
        self._view.setTitle(
            f"OpenVerse QML Prototype — slide {self._index + 1} / "
            f"{len(self._slides)}   (← → navigate, Esc quit)"
        )

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Left:
                self._index = max(0, self._index - 1)
                self._apply()
                return True
            if key == Qt.Key.Key_Right:
                self._index = min(len(self._slides) - 1, self._index + 1)
                self._apply()
                return True
            if key == Qt.Key.Key_Escape:
                QGuiApplication.quit()
                return True
        return super().eventFilter(obj, event)


def main() -> None:
    app = QGuiApplication(sys.argv)

    presentation = _fixture_presentation()
    profile = presentation.profile
    slides = presentation.slides

    adapter = QmlSlideAdapter()
    view = QQuickView()
    view.setResizeMode(QQuickView.SizeRootObjectToView)
    view.rootContext().setContextProperty("slideAdapter", adapter)
    view.setSource(QUrl.fromLocalFile(str(_qml_path())))
    view.resize(1280, 720)
    view.show()

    key_filter = _KeyFilter(view, slides, profile, adapter, parent=view)
    view.installEventFilter(key_filter)
    view._key_filter = key_filter  # type: ignore[attr-defined]

    # FIX: QQuickView is a QWindow, not a QWidget. There is no setFocus().
    # requestActivate() asks the OS window manager to give us keyboard focus.
    view.requestActivate()

    if view.status() != QQuickView.Status.Ready:
        for err in view.errors():
            print(f"QML error: {err.toString()}", file=sys.stderr)
        sys.exit(1)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()