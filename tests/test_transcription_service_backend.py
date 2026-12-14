"""The service must construct the right backend for each decision."""
from unittest.mock import MagicMock

import pytest

from transcription.backend_resolver import BackendDecision
from transcription.service import TranscriptionService


def _decision(device, compute, url=None):
    return BackendDecision(
        device=device, compute_type=compute,
        remote_url=url, source="test", reason="test",
    )


def test_cpu_constructs_local_model(monkeypatch):
    calls = []
    class FakeWM:
        def __init__(self, name, device, compute_type):
            calls.append((name, device, compute_type))
    import faster_whisper
    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeWM)

    svc = TranscriptionService(_decision("cpu", "int8"), model_name="small")
    svc.ensure_loaded()
    assert calls == [("small", "cpu", "int8")]


def test_cuda_constructs_local_model(monkeypatch):
    calls = []
    class FakeWM:
        def __init__(self, name, device, compute_type):
            calls.append((name, device, compute_type))
    import faster_whisper
    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeWM)

    svc = TranscriptionService(_decision("cuda", "float16"), model_name="small")
    svc.ensure_loaded()
    assert calls == [("small", "cuda", "float16")]


def test_remote_never_constructs_local_model(monkeypatch):
    import faster_whisper
    monkeypatch.setattr(
        faster_whisper, "WhisperModel",
        MagicMock(side_effect=AssertionError("must not load")),
    )
    svc = TranscriptionService(
        _decision("remote", None, "http://fake"), model_name="small",
    )
    svc.ensure_loaded()   # no-op for remote