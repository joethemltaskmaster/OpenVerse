"""Transcription package — public interface.

Layers, when present:
    backend_resolver  — single source of truth for CPU/GPU/remote selection
    service           — executes the resolved backend; owns WhisperModel lifecycle
    transcribe        — the module moved from root transcription.py; kept for
                        backward compatibility with record_audio.py and scripts

Public contract preserved for external callers:
    from transcription import transcribe_audio
        → works whether or not the resolver-based service exists.
        → if service.transcribe_audio exists, it is the primary; the legacy
          version is available as `transcribe_audio_legacy`.
"""
from __future__ import annotations

# ---- Resolver (required by main.py per the backend refactor) ----------
try:
    from .backend_resolver import (
        BackendDecision,
        BackendUnavailable,
        resolve_backend,
    )
    _HAS_RESOLVER = True
except ImportError:  # package in transition — resolver not yet present
    BackendDecision = None  # type: ignore[assignment]
    class BackendUnavailable(RuntimeError):  # type: ignore[no-redef]
        """Placeholder until backend_resolver.py is installed."""
    resolve_backend = None  # type: ignore[assignment]
    _HAS_RESOLVER = False

# ---- Service (required by main.py + ui/detection_worker.py) -----------
try:
    from .service import (
        TranscriptionService,
        get_service,
        set_service,
        transcribe_audio,     # resolver-based primary
    )
    _HAS_SERVICE = True
except ImportError:
    TranscriptionService = None  # type: ignore[assignment]
    get_service = None  # type: ignore[assignment]
    set_service = None  # type: ignore[assignment]
    _HAS_SERVICE = False

# ---- Moved legacy module (used by record_audio.py + scripts) ----------
# The file was transcription.py at the repo root; after the move it lives
# as transcription/transcribe.py. Its public function is still
# `transcribe_audio`. It is exposed here as `transcribe_audio_legacy` so
# that a caller depending on the old remote-first `mode="auto"` behaviour
# can still reach it explicitly.
transcribe_audio_legacy = None
try:
    from . import transcribe as _legacy_mod  # type: ignore[import-untyped]
    if hasattr(_legacy_mod, "transcribe_audio"):
        transcribe_audio_legacy = _legacy_mod.transcribe_audio
except ImportError:
    # If the moved file has a different name, add a second try/except here
    # (e.g. `from . import transcribe_audio as _legacy_mod`). See §6.
    pass

# ---- Fallback: legacy becomes primary if service.py is absent ---------
if not _HAS_SERVICE and transcribe_audio_legacy is not None:
    transcribe_audio = transcribe_audio_legacy  # type: ignore[assignment]
    _HAS_SERVICE = True

# ---- If nothing provides transcribe_audio, fail loudly ----------------
if not _HAS_SERVICE:
    raise ImportError(
        "The 'transcription' package has no `transcribe_audio` implementation. "
        "Expected either:\n"
        "  - transcription/service.py exporting `transcribe_audio` (resolver-"
        "based), or\n"
        "  - transcription/transcribe.py exporting `transcribe_audio` "
        "(moved from root).\n"
        "Confirm the moved file's name matches one of the above."
    )

__all__ = [
    "BackendDecision",
    "BackendUnavailable",
    "resolve_backend",
    "TranscriptionService",
    "get_service",
    "set_service",
    "transcribe_audio",
    "transcribe_audio_legacy",
]