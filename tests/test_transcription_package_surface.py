"""Verify the transcription package exposes the required public names
after the module → package move."""
from __future__ import annotations

import pytest


def test_package_imports():
    import transcription
    assert transcription.__file__.endswith("transcription\\__init__.py") or \
           transcription.__file__.endswith("transcription/__init__.py")


def test_public_names_present():
    import transcription
    for name in (
        "BackendDecision",
        "BackendUnavailable",
        "resolve_backend",
        "TranscriptionService",
        "get_service",
        "set_service",
        "transcribe_audio",
        "transcribe_audio_legacy",
    ):
        assert hasattr(transcription, name), (
            f"transcription.{name} missing from package __init__"
        )


def test_transcribe_audio_is_callable():
    import transcription
    assert callable(transcription.transcribe_audio)


def test_no_root_module_shadow():
    """After the move, `import transcription` must resolve to the package."""
    import transcription
    assert hasattr(transcription, "__path__"), (
        "transcription resolved to a module, not a package — "
        "root transcription.py still present?"
    )


def test_resolver_is_wired():
    import transcription
    assert transcription.resolve_backend is not None
    assert callable(transcription.resolve_backend)


def test_service_is_wired():
    import transcription
    assert transcription.TranscriptionService is not None