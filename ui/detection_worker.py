"""ui/detection_worker.py — QThread bridge for VAD-gated, incremental
speech-to-reference detection.

Injected: detect_text_fn, detect_segments_fn, service.
The service is a TranscriptionService — persistent model, incremental
segments. The worker does not implement any ASR logic itself.

Modes:
    file      Whole-file transcription (baseline). RTF uses source duration.
    file_vad  Decode file → SpeechAccumulator → per-segment transcription.
              RTF uses source duration; VAD is genuinely exercised.
    mic       Continuous VAD-gated capture. RTF per speech segment.

Model load timing is captured separately (`model_load_ms`) so the first
chunk does not inherit 5–15 s of cold-start cost in its RTF.
"""
from __future__ import annotations

import logging
import time
from typing import Callable, Optional

import pyaudio
from PySide6.QtCore import QThread, Signal

from audio.metrics import MetricsRecorder
from audio.vad import SpeechAccumulator, VADConfig, SAMPLE_RATE, FRAME_SAMPLES, FRAME_BYTES

log = logging.getLogger(__name__)

_FORMAT = pyaudio.paInt16
_CHANNELS = 1
_CHUNK_FRAMES = FRAME_SAMPLES


class DetectionWorker(QThread):
    references_detected = Signal(list)
    error = Signal(str)
    stopped = Signal()
    metrics_updated = Signal(dict)

    def __init__(
            self,
            detect_text_fn: Callable[[str], list],
            detect_segments_fn: Callable[[list], list],
            audio_source: Optional[str] = None,
            service=None,
            vad_config: Optional[VADConfig] = None,
            metrics: Optional[MetricsRecorder] = None,
            use_vad_for_files: bool = False,
    ):
        super().__init__()
        self._detect_text = detect_text_fn
        self._detect_segments = detect_segments_fn
        self._source = audio_source
        self._service = service
        self._vad_config = vad_config or VADConfig()
        self._stop = False
        self._metrics = (
            metrics if metrics is not None
            else MetricsRecorder()
        )
        self._use_vad_for_files = use_vad_for_files
        # Model load captured once, attributed to the first metric only.
        self._pending_model_load_ms: float = 0.0

    # ------------------------------------------------------------------
    def stop(self) -> None:
        self._stop = True

    # ------------------------------------------------------------------
    def run(self) -> None:
        try:
            if self._service is None:
                from transcription.service import get_service
                self._service = get_service()

            if self._source:
                if self._use_vad_for_files:
                    self._run_file_vad(self._source)
                else:
                    self._run_file(self._source)
            else:
                self._run_mic()
        except Exception as exc:
            log.exception("DetectionWorker crashed")
            self.error.emit(str(exc))
        finally:
            self.stopped.emit()
            log.info("Metrics summary: %s", self._metrics.summary())

    # ------------------------------------------------------------------
    # Model loading (once per worker run, before transcription)
    # ------------------------------------------------------------------
    def _load_model_once(self) -> float:
        """Load the model if not already loaded. Return elapsed ms.

        Called at the start of every mode. If the service already has the
        model (e.g. worker restarted after a crash), elapsed is ~0.
        """
        t0 = time.perf_counter()
        self._service.ensure_loaded()
        elapsed_ms = (time.perf_counter() - t0) * 1000
        if elapsed_ms > 100:
            log.info("Model loaded in %.0f ms", elapsed_ms)
        return elapsed_ms

    # ------------------------------------------------------------------
    # Audio duration probe (PyAV, metadata only — no full decode)
    # ------------------------------------------------------------------
    def _probe_file_duration(self, path: str) -> float:
        """Return source audio duration in seconds using container metadata.

        Never decodes audio — uses `container.duration` (microseconds)
        primarily, falling back to the first audio stream's duration.

        Returns 0.0 on failure; callers fall back to summed segment duration.
        """
        try:
            import av
        except ImportError:
            log.warning(
                "PyAV not installed; cannot probe audio duration from metadata. "
                "RTF will use summed segment duration as a fallback."
            )
            return 0.0

        try:
            with av.open(path) as container:
                # 1. Container-level duration (most reliable for single-stream files)
                if container.duration is not None and container.duration > 0:
                    duration_s = float(container.duration) / av.time_base
                    log.debug(
                        "Duration from container metadata: %.3fs", duration_s
                    )
                    return duration_s

                # 2. Stream-level fallback
                if container.streams.audio:
                    stream = container.streams.audio[0]
                    if stream.duration is not None and stream.duration > 0:
                        duration_s = float(stream.duration) * float(stream.time_base)
                        log.debug(
                            "Duration from audio stream metadata: %.3fs",
                            duration_s,
                        )
                        return duration_s

                log.warning(
                    "Container has no duration metadata for %s; "
                    "RTF will use summed segment duration.", path,
                )
                return 0.0
        except Exception as exc:
            log.warning(
                "PyAV duration probe failed for %s (%s: %s); "
                "RTF will use summed segment duration.",
                path, type(exc).__name__, exc,
            )
            return 0.0

    # ------------------------------------------------------------------
    # File mode — whole file, no VAD
    # ------------------------------------------------------------------
    def _run_file(self, path: str) -> None:
        log.info("Transcribing file %s (whole-file, no VAD)", path)

        file_duration_s = self._probe_file_duration(path)
        model_load_ms = self._load_model_once()

        segments_holder: list[dict] = []

        def _on_segment(seg: dict) -> None:
            if self._stop:
                return
            segments_holder.append(seg)

        transcribe_start = time.perf_counter()
        raw_segments = self._service.transcribe_file(
            path, language="en", on_segment=_on_segment,
        )
        transcribe_ms = (time.perf_counter() - transcribe_start) * 1000

        if self._stop:
            return

        text = "".join(s.get("text", "") for s in raw_segments).strip()

        detect_start = time.perf_counter()
        refs = (
            self._detect_segments(raw_segments) if raw_segments
            else self._detect_text(text)
        ) or []
        detect_ms = (time.perf_counter() - detect_start) * 1000

        # Denominator: source duration (includes silence).
        # Fall back to summed segment duration only if probe failed.
        if file_duration_s > 0:
            audio_ms = int(file_duration_s * 1000)
            segment_sum_s = sum(
                max(0.0, (s["end"] - s["start"])) for s in raw_segments
            )
            if segment_sum_s > file_duration_s * 1.05:
                log.warning(
                    "Summed segment duration (%.2fs) exceeds source duration "
                    "(%.2fs) by %.0f%%. Likely overlapping Whisper segments; "
                    "source duration is used as RTF denominator. First few "
                    "segments: %s",
                    segment_sum_s, file_duration_s,
                    (segment_sum_s / file_duration_s - 1.0) * 100,
                    [
                        (round(s["start"], 2), round(s["end"], 2))
                        for s in raw_segments[:5]
                    ],
                )
        else:
            audio_ms = int(sum(
                max(0.0, (s["end"] - s["start"])) for s in raw_segments
            ) * 1000)

        self._metrics.record(
            audio_ms=audio_ms,
            vad_ms=0.0,
            transcribe_ms=transcribe_ms,
            detect_ms=detect_ms,
            segment_count=len(raw_segments),
            refs_found=len(refs),
            model_load_ms=model_load_ms,
            mode="file",
        )
        self.metrics_updated.emit(self._metrics.summary())

        if refs:
            self.references_detected.emit(refs)

        print("\n========== COMPLETE WHISPER TRANSCRIPT ==========")

        for i, seg in enumerate(raw_segments, start=1):
            print(
                f"[{seg['start']:.2f}s - {seg['end']:.2f}s] "
                f"{seg.get('text', '').strip()}"
            )

        print("=================================================\n")

    # ------------------------------------------------------------------
    # File mode — VAD-enabled
    # ------------------------------------------------------------------
    def _decode_file_for_vad(self, path: str) -> tuple[bytes, float]:
        """Decode to 16 kHz mono int16 PCM for VAD processing.

        Unlike the duration probe, this DOES decode — VAD requires the
        actual samples. Duration is derived from decoded length so it is
        guaranteed consistent with the samples fed to VAD.
        """
        import numpy as np
        from faster_whisper.audio import decode_audio
        audio = decode_audio(path, sampling_rate=SAMPLE_RATE)
        if audio.ndim > 1:
            audio = audio.mean(axis=0)
        duration_s = len(audio) / SAMPLE_RATE
        int16 = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
        return int16, duration_s

    def _run_file_vad(self, path: str) -> None:
        if self._service is None:
            log.error("VAD file mode: no transcription service")
            return

        try:
            audio_bytes, file_duration_s = self._decode_file_for_vad(path)
        except Exception as exc:
            log.exception("Could not decode file for VAD processing")
            self.error.emit(f"VAD file mode failed: {exc}")
            return

        model_load_ms = self._load_model_once()

        log.info("VAD file processing: %s (%.2fs)", path, file_duration_s)

        # 1. VAD pass
        segments_pcm: list[bytes] = []

        def _collect(pcm: bytes) -> None:
            segments_pcm.append(pcm)

        accumulator = SpeechAccumulator(
            config=self._vad_config,
            on_segment=_collect,
        )
        vad_start = time.perf_counter()
        for i in range(0, len(audio_bytes), FRAME_BYTES):
            if self._stop:
                return
            accumulator.feed(audio_bytes[i:i + FRAME_BYTES])
        accumulator.flush()
        vad_ms = (time.perf_counter() - vad_start) * 1000

        speech_bytes = sum(len(s) for s in segments_pcm)
        speech_ms = speech_bytes * 1000 // (SAMPLE_RATE * 2)
        log.info(
            "VAD: %d segment(s), %.2fs speech / %.2fs total (%.0f%%)",
            len(segments_pcm),
            speech_ms / 1000,
            file_duration_s,
            (100.0 * speech_ms / (file_duration_s * 1000))
            if file_duration_s > 0 else 0.0,
        )

        # 2. Transcribe each VAD segment
        all_refs: list = []
        raw_segment_count = 0
        total_tx_ms = 0.0
        total_detect_ms = 0.0

        for pcm in segments_pcm:
            if self._stop:
                return
            tx0 = time.perf_counter()
            raw_segments = self._service.transcribe_pcm(pcm, language="en")
            total_tx_ms += (time.perf_counter() - tx0) * 1000
            raw_segment_count += len(raw_segments)
            if raw_segments:
                dt0 = time.perf_counter()
                refs = self._detect_segments(raw_segments) or []
                total_detect_ms += (time.perf_counter() - dt0) * 1000
                all_refs.extend(refs)

        if self._stop:
            return

        audio_ms = (
            int(file_duration_s * 1000)
            if file_duration_s > 0
            else speech_ms
        )

        self._metrics.record(
            audio_ms=audio_ms,
            vad_ms=vad_ms,
            transcribe_ms=total_tx_ms,
            detect_ms=total_detect_ms,
            segment_count=raw_segment_count,
            refs_found=len(all_refs),
            model_load_ms=model_load_ms,
            mode="file_vad",
        )
        self.metrics_updated.emit(self._metrics.summary())

        if all_refs:
            self.references_detected.emit(all_refs)

    # ------------------------------------------------------------------
    # Mic mode
    # ------------------------------------------------------------------
    def _run_mic(self) -> None:
        # Load once, before the capture loop starts. Attribute the load
        # time to the first metric (via _pending_model_load_ms).
        self._pending_model_load_ms = self._load_model_once()

        accumulator = SpeechAccumulator(
            config=self._vad_config,
            on_segment=self._process_speech_segment,
        )

        audio = pyaudio.PyAudio()
        stream = audio.open(
            format=_FORMAT,
            channels=_CHANNELS,
            rate=SAMPLE_RATE,
            input=True,
            frames_per_buffer=_CHUNK_FRAMES,
        )
        log.info(
            "Mic capture started (VAD: aggressiveness=%d, silence=%dms, "
            "pre-roll=%dms)",
            self._vad_config.aggressiveness,
            self._vad_config.silence_trigger_ms,
            self._vad_config.pre_roll_ms,
        )
        try:
            while not self._stop:
                frame = stream.read(
                    _CHUNK_FRAMES, exception_on_overflow=False
                )
                accumulator.feed(frame)
            accumulator.flush()
        finally:
            stream.stop_stream()
            stream.close()
            audio.terminate()

    def _process_speech_segment(self, audio: bytes) -> None:
        if self._stop or self._service is None:
            return

        audio_ms = len(audio) * 1000 // (SAMPLE_RATE * 2)

        # Snapshot & clear the pending load so only the first metric carries it.
        model_load_ms = self._pending_model_load_ms
        self._pending_model_load_ms = 0.0

        tx0 = time.perf_counter()
        raw_segments = self._service.transcribe_pcm(audio, language="en")
        transcribe_ms = (time.perf_counter() - tx0) * 1000

        if not raw_segments:
            self._metrics.record(
                audio_ms=audio_ms,
                vad_ms=0.0,
                transcribe_ms=transcribe_ms,
                detect_ms=0.0,
                segment_count=0,
                refs_found=0,
                model_load_ms=model_load_ms,
                mode="mic",
            )
            self.metrics_updated.emit(self._metrics.summary())
            return

        dt0 = time.perf_counter()
        refs = self._detect_segments(raw_segments) or []
        detect_ms = (time.perf_counter() - dt0) * 1000

        self._metrics.record(
            audio_ms=audio_ms,
            vad_ms=0.0,
            transcribe_ms=transcribe_ms,
            detect_ms=detect_ms,
            segment_count=len(raw_segments),
            refs_found=len(refs),
            model_load_ms=model_load_ms,
            mode="mic",
        )
        self.metrics_updated.emit(self._metrics.summary())

        if refs:
            self.references_detected.emit(refs)