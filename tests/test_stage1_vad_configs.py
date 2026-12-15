"""Stage 1 verification: four independently selectable VAD configurations
on local CPU, with timestamp preservation for external VAD."""
from __future__ import annotations

import os
from unittest.mock import MagicMock

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from audio.metrics import MetricsRecorder
from audio.vad import VADConfig, SAMPLE_RATE
from transcription.backend_resolver import BackendDecision
from transcription.service import TranscriptionService
from ui.detection_worker import DetectionWorker


# ----------------------------------------------------------------------
# Fakes
# ----------------------------------------------------------------------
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


class _FakeModel:
    """Fake faster-whisper model — returns no segments."""
    def __init__(self):
        self.transcribe_calls = []

    def transcribe(
            self,
            path,
            language=None,
            vad_filter=False,
            condition_on_previous_text=True,
            **kwargs,
    ):
        self.transcribe_calls.append({
            "path": path,
            "vad_filter": vad_filter,
        })
        return iter([]), {}


class _FakeService:
    """Fake TranscriptionService. `pcm_segments` determines what each
    transcribe_pcm call returns. Records every call's pcm byte length."""
    device = "cpu"

    def __init__(self, pcm_segments_per_call=None):
        # A list of lists: outer index = call number, inner = segments
        self._pcm_segments_per_call = pcm_segments_per_call or []
        self.pcm_calls: list[int] = []   # byte lengths fed to each call

    def ensure_loaded(self): pass

    def transcribe_file(self, path, language="en", on_segment=None,
                        vad_filter=False):
        return []

    def transcribe_pcm(self, pcm, sample_rate=16000, language="en",
                       on_segment=None):
        idx = len(self.pcm_calls)
        self.pcm_calls.append(len(pcm))
        if idx < len(self._pcm_segments_per_call):
            return list(self._pcm_segments_per_call[idx])
        return []


# ======================================================================
# 1. All four configurations independently selectable & mode distinct
# ======================================================================
def test_config_baseline_mode(monkeypatch):
    _install_fake_decode(monkeypatch, _silence(3.0))
    import faster_whisper
    monkeypatch.setattr(
        faster_whisper, "WhisperModel", lambda *a, **kw: _FakeModel(),
    )

    svc = TranscriptionService(_cpu_decision(), model_name="small")
    m = MetricsRecorder()
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m,
        use_vad_for_files=False,  # ← ADD
        whisper_vad_filter=False,  # ← ADD
    )
    w._run_file("dummy.wav")
    assert m._window[-1].mode == "file"


def test_config_a_mode(monkeypatch):
    _install_fake_decode(monkeypatch, _silence(3.0))
    import faster_whisper
    monkeypatch.setattr(
        faster_whisper, "WhisperModel", lambda *a, **kw: _FakeModel(),
    )

    svc = TranscriptionService(_cpu_decision(), model_name="small")
    m = MetricsRecorder()
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m,
        use_vad_for_files=False,  # ← ADD
        whisper_vad_filter=True,
    )
    w._run_file("dummy.wav")
    assert m._window[-1].mode == "file_whisper_vad"


def test_config_b_webrtc_mode(monkeypatch):
    audio = np.concatenate([_silence(0.5), _sine(0.8), _silence(0.5)])
    _install_fake_decode(monkeypatch, audio)

    svc = _FakeService(pcm_segments_per_call=[
        [{"start": 0.0, "end": 0.8, "text": "x"}]
    ])
    m = MetricsRecorder()
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m,
        use_vad_for_files=True,
        vad_type="webrtc",
        vad_config=VADConfig(min_speech_ms=200, silence_trigger_ms=300),
    )
    w._run_file_vad("dummy.wav")
    assert m._window[-1].mode == "file_vad_webrtc"


def test_config_c_silero_mode(monkeypatch):
    audio = np.concatenate([_silence(0.5), _sine(0.8), _silence(0.5)])
    _install_fake_decode(monkeypatch, audio)

    # Mock extract_speech_segments to return a known region
    monkeypatch.setattr(
        "audio.silero_vad.extract_speech_segments",
        lambda arr, cfg=None, **kw: [
            (SAMPLE_RATE // 2, b"\x00\x00" * (SAMPLE_RATE * 8 // 10)),
        ],
    )

    svc = _FakeService(pcm_segments_per_call=[
        [{"start": 0.0, "end": 0.8, "text": "x"}]
    ])
    m = MetricsRecorder()
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m,
        use_vad_for_files=True,
        vad_type="silero",
    )
    w._run_file_vad("dummy.wav")
    assert m._window[-1].mode == "file_vad_silero"


# ======================================================================
# 2. Config B preserves timestamps (offset applied correctly)
# ======================================================================
def test_config_b_applies_start_offset_to_transcribed_segments(monkeypatch):
    """A VAD segment starting at 1.0 s must produce ASR segments whose
    timestamps are offset by 1.0 s, not starting at 0."""
    audio = np.concatenate([_silence(1.0), _sine(0.8), _silence(0.5)])
    _install_fake_decode(monkeypatch, audio)

    # VAD emits one segment starting at sample 16000 (= 1.0 s)
    def fake_accumulator_init(self, config=None, on_segment=None,
                              on_segment_positioned=None):
        self._config = config
        self._on_segment = on_segment
        self._on_segment_positioned = on_segment_positioned
    def fake_feed(self, chunk):
        if self._on_segment_positioned is not None:
            self._on_segment_positioned(
                SAMPLE_RATE,                          # start = 1.0 s
                b"\x00\x00" * (SAMPLE_RATE * 8 // 10),
            )

    from audio.vad import SpeechAccumulator
    monkeypatch.setattr(SpeechAccumulator, "__init__", fake_accumulator_init)
    monkeypatch.setattr(SpeechAccumulator, "feed", fake_feed)
    monkeypatch.setattr(SpeechAccumulator, "flush", lambda self: None)

    # ASR returns segments in *segment-local* time (start=0.0)
    svc = _FakeService(pcm_segments_per_call=[
        [{"start": 0.0, "end": 0.5, "text": "John 3:16"}]
    ])
    captured_segments = []

    def capture_detect(segs):
        captured_segments.extend(segs)
        return []

    m = MetricsRecorder()
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=capture_detect,
        audio_source="dummy.wav",
        service=svc, metrics=m,
        use_vad_for_files=True,
        vad_type="webrtc",
    )
    w._run_file_vad("dummy.wav")

    assert len(captured_segments) == 1
    seg = captured_segments[0]
    # Original was start=0.0, offset should push it to 1.0
    assert seg["start"] == pytest.approx(1.0, abs=1e-3)
    assert seg["end"] == pytest.approx(1.5, abs=1e-3)


# ======================================================================
# 3. Config C preserves timestamps (same offset rule)
# ======================================================================
def test_config_c_applies_start_offset(monkeypatch):
    audio = np.concatenate([_silence(2.0), _sine(1.0), _silence(1.0)])
    _install_fake_decode(monkeypatch, audio)

    # Silero returns one region starting at sample 32000 (= 2.0 s)
    monkeypatch.setattr(
        "audio.silero_vad.extract_speech_segments",
        lambda arr, cfg=None, **kw: [
            (SAMPLE_RATE * 2, b"\x00\x00" * SAMPLE_RATE),
        ],
    )

    svc = _FakeService(pcm_segments_per_call=[
        [{"start": 0.0, "end": 1.0, "text": "x"}]
    ])
    captured = []
    m = MetricsRecorder()
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda segs: (captured.extend(segs), [])[1],
        audio_source="dummy.wav",
        service=svc, metrics=m,
        use_vad_for_files=True,
        vad_type="silero",
    )
    w._run_file_vad("dummy.wav")

    assert len(captured) == 1
    assert captured[0]["start"] == pytest.approx(2.0, abs=1e-3)
    assert captured[0]["end"] == pytest.approx(3.0, abs=1e-3)


# ======================================================================
# 4. Detection runs once on the accumulated list (cross-segment context)
# ======================================================================
def test_config_b_runs_detection_once_on_accumulated_segments(monkeypatch):
    """Two VAD segments, each transcribed to one ASR segment. Detection
    must be invoked ONCE with both, not twice with one each."""
    audio = np.concatenate([
        _silence(0.5), _sine(0.5), _silence(0.5),
        _sine(0.5), _silence(0.5),
    ])
    _install_fake_decode(monkeypatch, audio)

    call_count = {"n": 0}
    seen_segments = []

    def fake_init(self, config=None, on_segment=None,
                  on_segment_positioned=None):
        self._config = config
        self._on_segment = on_segment
        self._on_segment_positioned = on_segment_positioned
    def fake_feed(self, chunk):
        # Emit two segments in one call to mimic batch behaviour
        if self._on_segment_positioned is not None:
            self._on_segment_positioned(
                0, b"\x00\x00" * (SAMPLE_RATE // 2),
            )
            self._on_segment_positioned(
                SAMPLE_RATE, b"\x00\x00" * (SAMPLE_RATE // 2),
            )
    from audio.vad import SpeechAccumulator
    monkeypatch.setattr(SpeechAccumulator, "__init__", fake_init)
    monkeypatch.setattr(SpeechAccumulator, "feed", fake_feed)
    monkeypatch.setattr(SpeechAccumulator, "flush", lambda self: None)

    svc = _FakeService(pcm_segments_per_call=[
        [{"start": 0.0, "end": 0.5, "text": "first"}],
        [{"start": 0.0, "end": 0.5, "text": "second"}],
    ])
    def detect(segs):
        call_count["n"] += 1
        seen_segments.extend(segs)
        return []

    m = MetricsRecorder()
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=detect,
        audio_source="dummy.wav",
        service=svc, metrics=m,
        use_vad_for_files=True,
    )
    w._run_file_vad("dummy.wav")

    assert call_count["n"] == 1, (
        f"Detection should run exactly once with accumulated segments; "
        f"ran {call_count['n']} times"
    )
    assert len(seen_segments) == 2


# ======================================================================
# 5. vad_type dispatch
# ======================================================================
def test_vad_type_silero_calls_silero_path(monkeypatch):
    audio = np.concatenate([_silence(0.5), _sine(0.8), _silence(0.5)])
    _install_fake_decode(monkeypatch, audio)

    silero_calls = {"n": 0}
    def fake_extract(arr, cfg=None, **kw):
        silero_calls["n"] += 1
        return []
    monkeypatch.setattr("audio.silero_vad.extract_speech_segments", fake_extract)

    svc = _FakeService()
    m = MetricsRecorder()
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="dummy.wav",
        service=svc, metrics=m,
        use_vad_for_files=True,
        vad_type="silero",
    )
    w._run_file_vad("dummy.wav")
    assert silero_calls["n"] == 1


# ======================================================================
# 6. Silero extraction preserves positions relative to whole audio
# ======================================================================
def test_silero_extract_returns_positions_in_original_samples(monkeypatch):
    """extract_speech_segments must return (start_sample_in_original, pcm)."""
    import numpy as np
    from audio.silero_vad import extract_speech_segments

    # 3s synthetic audio
    audio = np.zeros(SAMPLE_RATE * 3, dtype=np.float32)

    def fake_timestamps(arr, opts, sampling_rate=16000):
        return [
            {"start": 8000, "end": 24000},   # 0.5–1.5 s
            {"start": 40000, "end": 48000},  # 2.5–3.0 s
        ]
    import faster_whisper.vad
    monkeypatch.setattr(
        faster_whisper.vad, "get_speech_timestamps", fake_timestamps,
    )

    regions = extract_speech_segments(audio)
    assert len(regions) == 2
    assert regions[0][0] == 8000
    assert regions[1][0] == 40000
    # PCM lengths must match the region sizes
    assert len(regions[0][1]) == (24000 - 8000) * 2
    assert len(regions[1][1]) == (48000 - 40000) * 2