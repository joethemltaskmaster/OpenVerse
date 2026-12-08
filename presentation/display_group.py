"""Fan-out display for the projector and embedded Live Monitor.

It also owns the application-wide background profile. Hymn slides and Bible
verses receive the same background configuration, while manual typography
continues to come from that draft's profile.
"""
from __future__ import annotations
from dataclasses import replace
from content.models import PresentationProfile


class DisplayGroup:
    def __init__(self, projector, live_monitor, global_profile: PresentationProfile | None = None):
        self.projector = projector
        self.live_monitor = live_monitor
        self.global_profile = global_profile or PresentationProfile(name="Global")
        self._paint_initial_background()

    def _paint_initial_background(self) -> None:
        """Render the persisted wallpaper on both surfaces at startup.

        Ensures a saved wallpaper is visible immediately, before any content
        is loaded or presented.
        """
        for surface in (self.projector, self.live_monitor):
            show_bg = getattr(surface, "show_background", None)
            if callable(show_bg):
                try:
                    show_bg(self.global_profile)
                except Exception as exc:
                    import logging
                    logging.getLogger(__name__).warning(
                        "Initial background render failed on %r: %s",
                        type(surface).__name__, exc,
                    )

    def _with_global_background(self, profile: PresentationProfile | None) -> PresentationProfile:
        base = profile or self.global_profile
        return replace(
            base,
            background_color=self.global_profile.background_color,
            background_image=self.global_profile.background_image,
            background_fit=self.global_profile.background_fit,
            background_overlay_opacity=self.global_profile.background_overlay_opacity,
        )

    def profile_for_manual(self, profile: PresentationProfile | None) -> PresentationProfile:
        return self._with_global_background(profile)

    def set_global_background(self, profile: PresentationProfile) -> None:
        self.global_profile = replace(
            self.global_profile,
            background_color=profile.background_color,
            background_image=profile.background_image,
            background_fit=profile.background_fit,
            background_overlay_opacity=profile.background_overlay_opacity,
        )
        for surface in (self.projector, self.live_monitor):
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
                # No content — render the wallpaper/background standalone
                show_bg = getattr(surface, "show_background", None)
                if callable(show_bg):
                    show_bg(self.global_profile)

    def show(self, event) -> None:
        for surface in (self.projector, self.live_monitor):
            surface.display_event(event, self.global_profile)

    def show_slide(self, slide, profile: PresentationProfile | None = None) -> None:
        resolved = self._with_global_background(profile)
        for surface in (self.projector, self.live_monitor):
            surface.show_slide(slide, resolved)

    def clear(self) -> None:
        """Clear content, but preserve the wallpaper/background."""
        for surface in (self.projector, self.live_monitor):
            clear_method = getattr(surface, "clear", None)
            if callable(clear_method):
                clear_method()