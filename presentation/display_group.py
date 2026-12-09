"""Fan-out display for the projector and embedded Live Monitor.

It also owns the application-wide background profile. Hymn slides and Bible
verses receive the same background configuration, while manual typography
continues to come from that draft's profile.

Every dispatch method isolates per-surface failures: one surface raising
never blocks the other surface from receiving the update. Failures are
logged with the failing surface's type.
"""
from __future__ import annotations

import logging
from dataclasses import replace

from content.models import PresentationProfile

log = logging.getLogger(__name__)


class DisplayGroup:
    def __init__(self, projector, live_monitor,
                 global_profile: PresentationProfile | None = None):
        self.projector = projector
        self.live_monitor = live_monitor
        self.global_profile = global_profile or PresentationProfile(name="Global")
        self._paint_initial_background()

    # ------------------------------------------------------------------
    # Initial paint (idempotent — only fires if the surface supports it)
    # ------------------------------------------------------------------
    def _paint_initial_background(self) -> None:
        for surface in (self.projector, self.live_monitor):
            try:
                show_bg = getattr(surface, "show_background", None)
                if callable(show_bg):
                    show_bg(self.global_profile)
            except Exception:
                log.exception(
                    "Display %r failed on initial background render",
                    type(surface).__name__,
                )

    # ------------------------------------------------------------------
    # Profile merge helper
    # ------------------------------------------------------------------
    def _with_global_background(
        self, profile: PresentationProfile | None
    ) -> PresentationProfile:
        base = profile or self.global_profile
        return replace(
            base,
            background_color=self.global_profile.background_color,
            background_image=self.global_profile.background_image,
            background_fit=self.global_profile.background_fit,
            background_overlay_opacity=self.global_profile.background_overlay_opacity,
        )

    def profile_for_manual(
        self, profile: PresentationProfile | None
    ) -> PresentationProfile:
        return self._with_global_background(profile)

    # ------------------------------------------------------------------
    # Dispatch methods — each surface wrapped independently
    # ------------------------------------------------------------------
    def set_global_background(self, profile: PresentationProfile) -> None:
        self.global_profile = replace(
            self.global_profile,
            background_color=profile.background_color,
            background_image=profile.background_image,
            background_fit=profile.background_fit,
            background_overlay_opacity=profile.background_overlay_opacity,
        )
        for surface in (self.projector, self.live_monitor):
            try:
                current_slide = getattr(surface, "_current_slide", None)
                current_event = getattr(surface, "_current_event", None)
                if current_slide is not None:
                    surface.show_slide(
                        current_slide,
                        self._with_global_background(
                            getattr(surface, "_current_profile", None)
                        ),
                    )
                elif current_event is not None:
                    surface.display_event(current_event, self.global_profile)
                else:
                    show_bg = getattr(surface, "show_background", None)
                    if callable(show_bg):
                        show_bg(self.global_profile)
            except Exception:
                log.exception(
                    "Display %r failed on set_global_background",
                    type(surface).__name__,
                )

    def show(self, event) -> None:
        for surface in (self.projector, self.live_monitor):
            try:
                surface.display_event(event, self.global_profile)
            except Exception:
                log.exception(
                    "Display %r failed on display_event",
                    type(surface).__name__,
                )

    def show_slide(
        self,
        slide,
        profile: PresentationProfile | None = None,
    ) -> None:
        resolved = self._with_global_background(profile)
        for surface in (self.projector, self.live_monitor):
            try:
                surface.show_slide(slide, resolved)
            except Exception:
                log.exception(
                    "Display %r failed on show_slide",
                    type(surface).__name__,
                )

    def clear(self) -> None:
        for surface in (self.projector, self.live_monitor):
            try:
                surface.clear()
            except Exception:
                log.exception(
                    "Display %r failed on clear",
                    type(surface).__name__,
                )