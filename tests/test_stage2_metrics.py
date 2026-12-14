"""Stage 2 verification: new metric fields populated, defaults flipped
to WebRTC, hallucination fix in place."""
from __future__ import annotations

import os
from unittest.mock import MagicMock

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from audio.metrics import MetricsRecorder, SegmentMetric
from audio.vad import VADConfig, SAMPLE_RATE
from transcription.backend_resolver import BackendDecision
from transcription.service import TranscriptionService
from ui.detection_worker import DetectionWorker


def _cpu_decision():
    return BackendDecision(
        device="cpu", compute_type="int8",
        remote_url=None, source="test", reason="test",
    )


def _install_fake_decode(monkeypatch, audio: np.ndarray):
    monkeypatch.setattr(
        "faster_whisper.audio.decode_audio",
        lambda path, *a, **kw: audio,
    )


def _silence(seconds: float) -> np.ndarray:
    return np.zeros(int(SAMPLE_RATE * seconds), dtype=np.float32)


def _sine(seconds: float, freq: float = 300.0) -> np.ndarray:
    n = int(SAMPLE_RATE * seconds)
    t = np.arange(n) / SAMPLE_RATE
    return (0.5 * np.sin(2 * np.pi * freq * t)).astype(np.float32)


class _FakePCMService:
    device = "cpu"
    def __init__(self, segments_per_call):
        self._segments_per_call = segments_per_call
        self._calls = 0

    def ensure_loaded(self): pass

    def transcribe_file(self, path, language="en", on_segment=None,
                        vad_filter=False):
        return []

    def transcribe_pcm(self, pcm, sample_rate=16000, language="en",
                       on_segment=None):
        i = self._calls
        self._calls += 1
        segs = (
            self._segments_per_call[i]
            if i < len(self._segments_per_call) else []
        )
        for s in segs:
            if on_segment:
                on_segment(s)
        return list(segs)


# ======================================================================
# 1. Default flip: fresh DetectionWorker uses WebRTC for file mode
# ======================================================================
def test_default_use_vad_for_files_is_true():
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        service=object(),   # not used
    )
    assert w._use_vad_for_files is True
    assert w._vad_type == "webrtc"


def test_default_whisper_vad_filter_is_false():
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        service=object(),
    )
    assert w._whisper_vad_filter is False


# ======================================================================
# 2. Hallucination fix: condition_on_previous_text=False on both paths
# ======================================================================
def test_transcribe_local_sets_condition_on_previous_text_false(monkeypatch):
    called = {}

    class FakeModel:
        def transcribe(self, path, language, vad_filter,
                       condition_on_previous_text):
            called["condition_on_previous_text"] = condition_on_previous_text
            called["vad_filter"] = vad_filter
            return iter([]), {}

    import faster_whisper
    monkeypatch.setattr(
        faster_whisper, "WhisperModel", lambda *a, **kw: FakeModel(),
    )
    svc = TranscriptionService(_cpu_decision(), model_name="small")
    svc.ensure_loaded()
    svc.transcribe_file("dummy.wav")

    assert called["condition_on_previous_text"] is False
    assert called["vad_filter"] is False


def test_transcribe_pcm_sets_condition_on_previous_text_false(monkeypatch):
    called = {}

    class FakeModel:
        def transcribe(self, path, language, vad_filter,
                       condition_on_previous_text):
            called["condition_on_previous_text"] = condition_on_previous_text
            return iter([]), {}

    import faster_whisper
    monkeypatch.setattr(
        faster_whisper, "WhisperModel", lambda *a, **kw: FakeModel(),
    )
    svc = TranscriptionService(_cpu_decision(), model_name="small")
    svc.ensure_loaded()
    svc.transcribe_pcm(b"\x00\x00" * SAMPLE_RATE)

    assert called["condition_on_previous_text"] is False


# ======================================================================
# 3. speech_ms and speech_fraction populated for external VAD
# ======================================================================
def test_speech_fraction_populated_for_webrtc(monkeypatch):
    audio = np.concatenate([_silence(0.5), _sine(0.8), _silence(0.5)])
    _install_fake_decode(monkeypatch, audio)

    # VAD emits one segment
    from audio.vad import SpeechAccumulator
    def fake_init(
            self,
            config=None,
            on_segment=None,
            on_segment_positioned=None,
    ):
        self._on_segment = on_segment
        self._on_segment_positioned = on_segment_positioned
        self._emitted = False

    def fake_feed(self, chunk):
        if self._emitted:
            return

        self._emitted = True

        if self._on_segment_positioned:
            self._on_segment_positioned(
                SAMPLE_RATE // 2,
                b"\x00\x00" * (SAMPLE_RATE * 8 // 10),
            )
    monkeypatch.setattr(SpeechAccumulator, "__init__", fake_init)
    monkeypatch.setattr(SpeechAccumulator, "feed", fake_feed)
    monkeypatch.setattr(SpeechAccumulator, "flush", lambda self: None)

    svc = _FakePCMService([
        [{"start": 0.0, "end": 0.8, "text": "x"}]
    ])
    m = MetricsRecorder()
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m,
        use_vad_for_files=True, vad_type="webrtc",
    )
    w._run_file_vad("dummy.wav")

    metric = m._window[-1]
    assert metric.speech_ms is not None
    assert metric.speech_ms > 0
    assert metric.speech_fraction is not None
    assert 0 < metric.speech_fraction < 1


# ======================================================================
# 4. time_to_first_segment_ms populated
# ======================================================================
def test_time_to_first_segment_captured(monkeypatch):
    audio = np.concatenate([_silence(0.5), _sine(0.5), _silence(0.3)])
    _install_fake_decode(monkeypatch, audio)

    from audio.vad import SpeechAccumulator
    def fake_init(self, config=None, on_segment=None,
                  on_segment_positioned=None):
        self._on_segment = on_segment
        self._on_segment_positioned = on_segment_positioned
    def fake_feed(self, chunk):
        if self._on_segment_positioned:
            self._on_segment_positioned(0, b"\x00\x00" * (SAMPLE_RATE // 2))
    monkeypatch.setattr(SpeechAccumulator, "__init__", fake_init)
    monkeypatch.setattr(SpeechAccumulator, "feed", fake_feed)
    monkeypatch.setattr(SpeechAccumulator, "flush", lambda self: None)

    svc = _FakePCMService([
        [{"start": 0.0, "end": 0.5, "text": "x"}]
    ])
    m = MetricsRecorder()
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m,
        use_vad_for_files=True, vad_type="webrtc",
    )
    w._run_file_vad("dummy.wav")

    assert m._window[-1].time_to_first_segment_ms is not None
    assert m._window[-1].time_to_first_segment_ms >= 0


# ======================================================================
# 5. CSV includes new columns
# ======================================================================
def test_csv_includes_new_columns(tmp_path):
    m = MetricsRecorder()
    m.record(
        audio_ms=10000, vad_ms=5.0, transcribe_ms=3000.0,
        detect_ms=1.0, segment_count=3, refs_found=1,
        model_load_ms=0.0, mode="file_vad_webrtc", backend="cpu",
        time_to_first_segment_ms=120.0, speech_ms=5000,
        speech_fraction=0.5, peak_rss_mb=890.0, cpu_percent=42.0,
    )
    csv_path = tmp_path / "test.csv"
    m.flush_csv(csv_path)

    content = csv_path.read_text()
    header = content.splitlines()[0]
    for col in (
        "time_to_first_segment_ms", "speech_ms", "speech_fraction",
        "peak_rss_mb", "cpu_percent",
    ):
        assert col in header, f"Missing column {col} in CSV header"


# ======================================================================
# 6. summary() includes new aggregates
# ======================================================================
def test_summary_includes_new_aggregates():
    m = MetricsRecorder()
    m.record(
        audio_ms=10000, vad_ms=5.0, transcribe_ms=3000.0, detect_ms=1.0,
        segment_count=3, refs_found=1, mode="file_vad_webrtc",
        backend="cpu",
        time_to_first_segment_ms=120.0, speech_ms=5000,
        speech_fraction=0.5, peak_rss_mb=890.0, cpu_percent=42.0,
    )
    s = m.summary()
    assert "time_to_first_segment_ms_p50" in s
    assert "speech_fraction_mean" in s
    assert "peak_rss_mb_max" in s
    assert "cpu_percent_mean" in s
    assert s["speech_fraction_mean"] == pytest.approx(0.5, abs=1e-3)


# ======================================================================
# 7. Backward compat: record() with only legacy args still works
# ======================================================================
def test_record_without_new_fields():
    m = MetricsRecorder()
    m.record(
        audio_ms=10000, vad_ms=0.0, transcribe_ms=3000.0,
        detect_ms=1.0, segment_count=3, refs_found=0,
        mode="file", backend="cpu",
    )
    assert len(m._window) == 1
    assert m._window[-1].time_to_first_segment_ms is None
    assert m._window[-1].speech_ms is None
    s = m.summary()
    assert s["speech_fraction_mean"] is None