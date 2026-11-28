"""Shared test helper (own module name so it can never collide with another conftest)."""
from scripture_detector.models import ScriptureReference, VerseEvent


def timeline(specs, start_at=0.0):
    """specs: [(book, chapter, verse, duration), ...] -> sequential VerseEvents
    (display_at[n] = display_at[n-1] + duration[n-1]), like VersePresenter."""
    events, clock_pos = [], start_at
    for book, chapter, verse, duration in specs:
        events.append(VerseEvent(
            book=book, chapter=chapter, verse=verse, text=f"{book} {chapter}:{verse} text",
            display_at=clock_pos, timing_source="estimated",
            source_ref=ScriptureReference(book, chapter, verse, verse),
            duration_estimate=duration))
        clock_pos += duration
    return events
