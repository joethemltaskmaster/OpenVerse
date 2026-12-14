"""Transcription service tests — uses a fake model to verify lifecycle."""
import os
# import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from transcription.service import TranscriptionService
from transcription.backend_resolver import BackendDecision

def _cpu_decision():
    return BackendDecision(
        device="cpu",
        compute_type="int8",
        remote_url=None,
        source="test",
        reason="Unit test local CPU",
    )


class _FakeSegment:
    def __init__(self, start, end, text):
        self.start, self.end, self.text = start, end, text


class _FakeModel:
    def __init__(self, name, device, compute_type):
        self.name = name
        self.load_count = 1

    def transcribe(self, path, language, vad_filter):
        return iter([
            _FakeSegment(0.0, 1.5, "John three sixteen. "),
            _FakeSegment(1.5, 3.0, "For God so loved the world."),
        ]), {}


def test_model_loaded_once(monkeypatch):
    load_count = [0]
    def fake_whisper_model(name, device, compute_type):
        load_count[0] += 1
        return _FakeModel(name, device, compute_type)

    import faster_whisper
    monkeypatch.setattr(faster_whisper, "WhisperModel", fake_whisper_model)

    svc = TranscriptionService(
        _cpu_decision(),
        model_name="tiny",
    )
    svc.ensure_loaded()
    svc.ensure_loaded()
    svc.ensure_loaded()
    assert load_count[0] == 1, "model must be loaded exactly once"


def test_incremental_segments(monkeypatch, tmp_path):
    import faster_whisper
    monkeypatch.setattr(
        faster_whisper, "WhisperModel",
        lambda name, device, compute_type: _FakeModel(name, device, compute_type),
    )

    svc = TranscriptionService(
        _cpu_decision(),
        model_name="tiny",
    )
    seen = []
    result = svc.transcribe_file(
        str(tmp_path / "dummy.wav"),
        on_segment=lambda s: seen.append(s["text"].strip()),
    )
    assert len(result) == 2
    assert seen == [
        "John three sixteen.",
        "For God so loved the world.",
    ]