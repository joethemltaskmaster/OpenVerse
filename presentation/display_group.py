"""Fan out live presentation updates to multiple display surfaces.

The PresentationCoordinator expects a single display object. When the
operator workspace has both an embedded Live Monitor and a separate
projector AudienceWindow, the coordinator calls through this group, which
in turn updates every attached display surface.
"""
from __future__ import annotations

import logging
from typing import Optional

from content.models import ManualSlide, PresentationProfile

log = logging.getLogger(__name__)


class DisplayGroup:
    def __init__(self, *displays):
        self._displays = [d for d in displays if d is not None]

    def add(self, display) -> None:
        if display is not None and display not in self._displays:
            self._displays.append(display)

    def remove(self, display) -> None:
        if display in self._displays:
            self._displays.remove(display)

    def display_event(self, event) -> None:
        for d in list(self._displays):
            try:
                d.display_event(event)
            except Exception:
                log.exception("Display %r failed on display_event", d)

    def show_slide(
        self,
        slide: ManualSlide,
        profile: Optional[PresentationProfile] = None,
    ) -> None:
        for d in list(self._displays):
            try:
                d.show_slide(slide, profile)
            except TypeError:
                # Some displays accept only the slide argument.
                try:
                    d.show_slide(slide)
                except Exception:
                    log.exception("Display %r failed on show_slide", d)
            except Exception:
                log.exception("Display %r failed on show_slide", d)

    def clear(self) -> None:
        for d in list(self._displays):
            try:
                d.clear()
            except Exception:
                log.exception("Display %r failed on clear", d)