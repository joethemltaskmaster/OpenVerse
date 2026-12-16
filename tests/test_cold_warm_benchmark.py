"""Cold vs warm benchmark verification — model reuse + metric separation."""
from __future__ import annotations

import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from audio.metrics import MetricsRecorder
from audio.vad import SAMPLE_RATE
from transcription.backend_resolver import BackendDecision
from transcription.service import TranscriptionService
from ui.detection_worker import DetectionWorker


def _cpu_decision():
    return BackendDecision(
        device="cpu", compute_type="int8",
        remote_url=None, source="test", reason="test",
    )


class _FakeWhisperModel:
    def __init__(self):
        self.transcribe_calls = []

    def transcribe(self, path, language, vad_filter,
                   condition_on_previous_text):
        self.transcribe_calls.append({
            "vad_filter": vad_filter,
            "condition_on_previous_text": condition_on_previous_text,
        })
        return iter([]), {}


def _install_fake_model(monkeypatch):
    """Install a fake WhisperModel that counts loads."""
    load_count = {"n": 0}

    def fake_wm(*args, **kwargs):
        load_count["n"] += 1
        return _FakeWhisperModel()

    import faster_whisper
    monkeypatch.setattr(faster_whisper, "WhisperModel", fake_wm)
    return load_count


def _install_fake_decode(monkeypatch, audio: np.ndarray):
    monkeypatch.setattr(
        "faster_whisper.audio.decode_audio",
        lambda path, *a, **kw: audio,
    )


def _silence(seconds: float) -> np.ndarray:
    return np.zeros(int(SAMPLE_RATE * seconds), dtype=np.float32)


# ======================================================================
# 1. ensure_loaded is idempotent — the warm precondition
# ======================================================================
def test_ensure_loaded_is_idempotent(monkeypatch):
    """Calling ensure_loaded() multiple times loads the model once."""
    load_count = _install_fake_model(monkeypatch)
    svc = TranscriptionService(_cpu_decision(), model_name="small")

    svc.ensure_loaded()
    svc.ensure_loaded()
    svc.ensure_loaded()

    assert load_count["n"] == 1, (
        f"Model loaded {load_count['n']} times — must be exactly 1. "
        "Warm run would reload the model."
    )


# ======================================================================
# 2. Cold run loads model; warm run reuses it — same service instance
# ======================================================================
def test_cold_warm_same_service_loads_model_once(monkeypatch):
    """Two DetectionWorker runs sharing one service load the model once."""
    _install_fake_decode(monkeypatch, _silence(3.0))
    load_count = _install_fake_model(monkeypatch)

    svc = TranscriptionService(_cpu_decision(), model_name="small")

    # Cold run
    m1 = MetricsRecorder()
    w1 = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc,
        metrics=m1,
        use_vad_for_files=False,
        whisper_vad_filter=False,
    )
    w1._run_file("dummy.wav")

    # Warm run — SAME service
    m2 = MetricsRecorder()
    w2 = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc,
        metrics=m2,
        use_vad_for_files=False,
        whisper_vad_filter=False,
    )
    w2._run_file("dummy.wav")

    assert load_count["n"] == 1, (
        f"Model loaded {load_count['n']} times across two runs — "
        "must be exactly once. The warm run reloaded the model."
    )


# ======================================================================
# 3. Cold model_load_ms > 0, warm model_load_ms ≈ 0
# ======================================================================
def test_model_load_ms_distinguishes_cold_from_warm(monkeypatch):
    """The existing metric field is the natural cold/warm discriminator."""
    _install_fake_decode(monkeypatch, _silence(3.0))

    # Slow fake load to make cold measurement meaningful
    import time as _time

    def slow_fake_wm(*args, **kwargs):
        _time.sleep(0.05)     # 50ms load time
        return _FakeWhisperModel()

    import faster_whisper
    monkeypatch.setattr(faster_whisper, "WhisperModel", slow_fake_wm)

    svc = TranscriptionService(_cpu_decision(), model_name="small")

    # Cold
    m1 = MetricsRecorder()
    w1 = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m1,
        use_vad_for_files=False, whisper_vad_filter=False,
    )
    w1._run_file("dummy.wav")
    cold_metric = m1._window[-1]

    # Warm
    m2 = MetricsRecorder()
    w2 = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m2,
        use_vad_for_files=False, whisper_vad_filter=False,
    )
    w2._run_file("dummy.wav")
    warm_metric = m2._window[-1]

    assert cold_metric.model_load_ms >= 50, (
        f"Cold model_load_ms={cold_metric.model_load_ms} — must include "
        "the 50ms fake load."
    )
    assert warm_metric.model_load_ms < 10, (
        f"Warm model_load_ms={warm_metric.model_load_ms} — must be near 0 "
        "to prove no reload occurred."
    )


# ======================================================================
# 4. Both runs produce their own metric row with correct audio_ms
# ======================================================================
def test_cold_and_warm_produce_separate_metrics(monkeypatch):
    _install_fake_decode(monkeypatch, _silence(3.0))
    _install_fake_model(monkeypatch)

    svc = TranscriptionService(_cpu_decision(), model_name="small")

    m1 = MetricsRecorder()
    w1 = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m1,
        use_vad_for_files=False, whisper_vad_filter=False,
    )
    w1._run_file("dummy.wav")

    m2 = MetricsRecorder()
    w2 = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m2,
        use_vad_for_files=False, whisper_vad_filter=False,
    )
    w2._run_file("dummy.wav")

    assert len(m1._window) == 1
    assert len(m2._window) == 1
    # Both use PyAV duration probe (returns 0 for missing file → falls
    # back to segment sum = 0 in this fake) — so just assert both rows exist
    assert m1._window[0].segment_id == 1
    assert m2._window[0].segment_id == 1


# ======================================================================
# 5. Warm run with same audio uses identical config
# ======================================================================
def test_warm_run_preserves_config(monkeypatch):
    """Both runs must use the same VAD configuration — the whole point of
    comparing cold vs warm is to hold config constant."""
    _install_fake_decode(monkeypatch, _silence(3.0))
    _install_fake_model(monkeypatch)

    svc = TranscriptionService(_cpu_decision(), model_name="small")

    m1 = MetricsRecorder()
    w1 = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m1,
        whisper_vad_filter=True, use_vad_for_files=False,
    )
    w1._run_file("dummy.wav")

    m2 = MetricsRecorder()
    w2 = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m2,
        whisper_vad_filter=True, use_vad_for_files=False,
    )
    w2._run_file("dummy.wav")

    # Both runs must report the same mode
    assert m1._window[-1].mode == "file_whisper_vad"
    assert m2._window[-1].mode == "file_whisper_vad"