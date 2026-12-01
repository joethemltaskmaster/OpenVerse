"""Screen enumeration and correct audience-window placement."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScreenInfo:
    index: int
    name: str
    geometry: tuple
    is_primary: bool


def list_screens() -> list[ScreenInfo]:
    primary = QGuiApplication.primaryScreen()
    out = []
    for i, screen in enumerate(QGuiApplication.screens()):
        g = screen.geometry()
        out.append(ScreenInfo(
            index=i, name=screen.name() or f"Screen {i + 1}",
            geometry=(g.x(), g.y(), g.width(), g.height()),
            is_primary=(screen is primary),
        ))
    return out


def pick_default_audience_screen(screens: list[ScreenInfo]) -> int:
    if not screens:
        return -1
    for s in screens:
        if not s.is_primary:
            return s.index
    return screens[0].index


def move_window_to_screen(window, index: int) -> bool:
    """Move a QWidget-based window to the given screen index.

    A QWidget has no ``setScreen``; we must ensure it has a native QWindow
    handle, then move that handle.
    """
    screens = QGuiApplication.screens()
    if not screens or index < 0 or index >= len(screens):
        log.warning("Cannot place window on screen %s", index)
        return False

    target = screens[index]

    # Force creation of the native window so a QWindow handle exists.
    window.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
    window.winId()

    handle = window.windowHandle()
    if handle is None:
        log.warning("Window has no QWindow handle yet; skipping screen move.")
        return False

    handle.setScreen(target)
    window.setGeometry(target.geometry())
    window.showFullScreen()
    return True