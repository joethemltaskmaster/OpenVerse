"""ui/detection_worker.py — QThread bridge for VAD-gated, incremental
speech-to-reference detection.

Default configuration (post Stage 2):
    file mode  → OpenVerse WebRTC VAD (use_vad_for_files=True, vad_type="webrtc")
    mic mode   → OpenVerse WebRTC VAD (SpeechAccumulator)

Baseline and alternative configs remain reachable via explicit kwargs.
"""
from __future__ import annotations

import logging
import time
from typing import Callable, Optional

import pyaudio
from PySide6.QtCore import QThread, Signal

from audio.metrics import MetricsRecorder,ChunkProfile
from audio.vad import (
    SpeechAccumulator, VADConfig, SAMPLE_RATE, FRAME_SAMPLES, FRAME_BYTES,
)

try:
    import psutil as _psutil
    _HAS_PSUTIL = True
except ImportError:
    _psutil = None  # type: ignore[assignment]
    _HAS_PSUTIL = False

_proc_self = None


def _get_proc_self():
    global _proc_self
    if _proc_self is None and _HAS_PSUTIL:
        try:
            _proc_self = _psutil.Process()
        except Exception:
            pass
    return _proc_self


def _sample_rss_mb() -> Optional[float]:
    """Return current process RSS in MB, or None if psutil unavailable."""
    proc = _get_proc_self()
    if proc is None:
        return None
    try:
        return proc.memory_info().rss / (1024 * 1024)
    except Exception:
        return None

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
            chunk_seconds: int = 8,
            metrics: Optional[MetricsRecorder] = None,
            use_vad_for_files: bool = True,
            whisper_vad_filter: bool = False,
            vad_type: str = "webrtc",
            chunk_profiler=None,  # ← NEW: ChunkProfiler | None
    ):
        super().__init__()
        self._detect_text = detect_text_fn
        self._detect_segments = detect_segments_fn
        self._source = audio_source
        self._chunk_profiler = chunk_profiler
        self._service = service
        self._vad_config = vad_config or VADConfig()
        self._stop = False
        self._metrics = metrics if metrics is not None else MetricsRecorder()
        self._use_vad_for_files = use_vad_for_files
        self._whisper_vad_filter = whisper_vad_filter
        self._vad_type = vad_type.lower().strip()
        self._pending_model_load_ms: float = 0.0

        if self._use_vad_for_files and self._whisper_vad_filter:
            log.warning(
                "Both use_vad_for_files and whisper_vad_filter are True; "
                "only use_vad_for_files will run."
            )
        if self._use_vad_for_files and self._vad_type not in ("webrtc", "silero"):
            log.warning(
                "Unknown vad_type=%r; falling back to 'webrtc'.", self._vad_type,
            )
            self._vad_type = "webrtc"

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
    def _load_model_once(self) -> float:
        t0 = time.perf_counter()
        self._service.ensure_loaded()
        elapsed_ms = (time.perf_counter() - t0) * 1000
        if elapsed_ms > 100:
            log.info("Model loaded in %.0f ms", elapsed_ms)
        return elapsed_ms

    def _sample_resources(self) -> tuple[Optional[float], Optional[float]]:
        """Return (peak_rss_mb, cpu_percent). (None, None) if psutil absent."""
        if not _HAS_PSUTIL:
            return None, None
        try:
            proc = _psutil.Process()
            mem_mb = proc.memory_info().rss / (1024 * 1024)
            cpu_pct = proc.cpu_percent(interval=None)
            return mem_mb, cpu_pct
        except Exception:
            log.debug("psutil sample failed", exc_info=True)
            return None, None

    # ------------------------------------------------------------------
    def _probe_file_duration(self, path: str) -> float:
        try:
            import av
        except ImportError:
            log.warning(
                "PyAV not installed; cannot probe duration from metadata."
            )
            return 0.0
        try:
            with av.open(path) as container:
                if container.duration is not None and container.duration > 0:
                    return float(container.duration) / av.time_base
                if container.streams.audio:
                    stream = container.streams.audio[0]
                    if stream.duration is not None and stream.duration > 0:
                        return float(stream.duration) * float(stream.time_base)
                log.warning(
                    "Container has no duration metadata for %s.", path,
                )
                return 0.0
        except Exception as exc:
            log.warning(
                "PyAV duration probe failed for %s (%s); using segment sum.",
                path, exc,
            )
            return 0.0

    # ------------------------------------------------------------------
    # File mode — baseline / Config A (whole-file, optional Whisper VAD)
    # ------------------------------------------------------------------
    def _run_file(self, path: str) -> None:
        vad_label = "whisper VAD filter" if self._whisper_vad_filter else "no VAD"
        log.info("Transcribing file %s (%s)", path, vad_label)

        file_duration_s = self._probe_file_duration(path)
        model_load_ms = self._load_model_once()

        first_seg_time: list[float] = []

        def _on_segment(seg: dict) -> None:
            if self._stop:
                return
            if not first_seg_time:
                first_seg_time.append(time.perf_counter())

        transcribe_start = time.perf_counter()
        raw_segments = self._service.transcribe_file(
            path,
            language="en",
            on_segment=_on_segment,
            vad_filter=self._whisper_vad_filter,
        )
        transcribe_ms = (time.perf_counter() - transcribe_start) * 1000

        if self._stop:
            return

        time_to_first_ms = (
            (first_seg_time[0] - transcribe_start) * 1000
            if first_seg_time else None
        )

        text = "".join(s.get("text", "") for s in raw_segments).strip()

        detect_start = time.perf_counter()
        refs = (
            self._detect_segments(raw_segments) if raw_segments
            else self._detect_text(text)
        ) or []
        detect_ms = (time.perf_counter() - detect_start) * 1000

        if file_duration_s > 0:
            audio_ms = int(file_duration_s * 1000)
        else:
            audio_ms = int(sum(
                max(0.0, (s["end"] - s["start"])) for s in raw_segments
            ) * 1000)

        mode = "file_whisper_vad" if self._whisper_vad_filter else "file"
        peak_rss, cpu_pct = self._sample_resources()

        self._metrics.record(
            audio_ms=audio_ms,
            vad_ms=0.0,
            transcribe_ms=transcribe_ms,
            detect_ms=detect_ms,
            segment_count=len(raw_segments),
            refs_found=len(refs),
            model_load_ms=model_load_ms,
            mode=mode,
            backend=self._service.device,
            time_to_first_segment_ms=time_to_first_ms,
            peak_rss_mb=peak_rss,
            cpu_percent=cpu_pct,
        )
        self.metrics_updated.emit(self._metrics.summary())

        if refs:
            self.references_detected.emit(refs)

    # ------------------------------------------------------------------
    # File mode — external VAD dispatcher
    # ------------------------------------------------------------------
    def _run_file_vad(self, path: str) -> None:
        if self._vad_type == "silero":
            self._run_file_silero(path)
        else:
            self._run_file_webrtc(path)

    def _run_file_webrtc(self, path: str) -> None:
        if self._service is None:
            log.error("WebRTC VAD mode: no transcription service")
            return

        try:
            audio_bytes, file_duration_s = self._decode_file_for_vad(path)
        except Exception as exc:
            log.exception("Could not decode file for WebRTC VAD")
            self.error.emit(f"WebRTC VAD file mode failed: {exc}")
            return

        model_load_ms = self._load_model_once()
        log.info("WebRTC VAD file processing: %s (%.2fs)", path, file_duration_s)

        positioned: list[tuple[int, bytes]] = []

        def _collect(start_sample: int, pcm: bytes) -> None:
            positioned.append((start_sample, pcm))

        accumulator = SpeechAccumulator(
            config=self._vad_config,
            on_segment_positioned=_collect,
        )
        vad_start = time.perf_counter()
        for i in range(0, len(audio_bytes), FRAME_BYTES):
            if self._stop:
                return
            accumulator.feed(audio_bytes[i:i + FRAME_BYTES])
        accumulator.flush()
        vad_ms = (time.perf_counter() - vad_start) * 1000

        log.info("WebRTC VAD: %d segment(s)", len(positioned))

        self._transcribe_positioned(
            positioned,
            mode="file_vad_webrtc",
            vad_ms=vad_ms,
            file_duration_s=file_duration_s,
            model_load_ms=model_load_ms,
        )

    def _run_file_silero(self, path: str) -> None:
        if self._service is None:
            log.error("Silero VAD mode: no transcription service")
            return

        try:
            audio_bytes, file_duration_s = self._decode_file_for_vad(path)
        except Exception as exc:
            log.exception("Could not decode file for Silero VAD")
            self.error.emit(f"Silero VAD file mode failed: {exc}")
            return

        model_load_ms = self._load_model_once()
        log.info("Silero VAD file processing: %s (%.2fs)", path, file_duration_s)

        import numpy as np
        arr_i16 = np.frombuffer(audio_bytes, dtype=np.int16)
        arr_f32 = arr_i16.astype(np.float32) / 32768.0

        from audio.silero_vad import SileroConfig, extract_speech_segments
        vad_start = time.perf_counter()
        positioned = extract_speech_segments(arr_f32, SileroConfig())
        vad_ms = (time.perf_counter() - vad_start) * 1000

        if self._stop:
            return

        self._transcribe_positioned(
            positioned,
            mode="file_vad_silero",
            vad_ms=vad_ms,
            file_duration_s=file_duration_s,
            model_load_ms=model_load_ms,
        )

    def _transcribe_positioned(
            self,
            positioned: list[tuple[int, bytes]],
            *,
            mode: str,
            vad_ms: float,
            file_duration_s: float,
            model_load_ms: float,
    ) -> None:
        if not positioned:
            if self._stop:
                return
            audio_ms = (
                int(file_duration_s * 1000) if file_duration_s > 0 else 0
            )
            peak_rss = _sample_rss_mb()
            self._metrics.record(
                audio_ms=audio_ms, vad_ms=vad_ms, transcribe_ms=0.0,
                detect_ms=0.0, segment_count=0, refs_found=0,
                model_load_ms=model_load_ms, mode=mode,
                backend=self._service.device,
                peak_rss_mb=peak_rss,
                # cpu_percent intentionally omitted — deprecated (see docstring)
            )
            self.metrics_updated.emit(self._metrics.summary())
            return

        all_raw: list[dict] = []
        total_tx_ms = 0.0
        speech_samples = 0
        first_seg_time_run: list[float] = []  # run-level capture (existing)
        tx_loop_start = time.perf_counter()

        # Per-chunk accumulated tuples (existing, preserved for compatibility)
        per_seg_tx: list[float] = []
        per_seg_audio: list[int] = []

        for chunk_index, (start_sample, pcm) in enumerate(positioned):
            if self._stop:
                return

            # ---- START per-chunk timing (NEW) ---------------------------
            chunk_wall_t0 = time.perf_counter()
            chunk_cpu_t0 = time.process_time()
            rss_before = _sample_rss_mb()
            # -------------------------------------------------------------

            offset_s = start_sample / SAMPLE_RATE
            seg_audio_ms = len(pcm) * 1000 // (SAMPLE_RATE * 2)
            end_sample = start_sample + len(pcm) // 2

            # ---- Per-chunk first-segment capture (NEW) ------------------
            chunk_first_times: list[float] = []

            def _on_seg(seg: dict) -> None:
                if not chunk_first_times:
                    chunk_first_times.append(time.perf_counter())
                if not first_seg_time_run:
                    first_seg_time_run.append(time.perf_counter())

            # -------------------------------------------------------------

            # ---- Transcribe (unchanged) --------------------------------
            tx0 = time.perf_counter()
            raw_segments = self._service.transcribe_pcm(
                pcm, language="en", on_segment=_on_seg,
            )
            seg_tx_ms = (time.perf_counter() - tx0) * 1000
            # -------------------------------------------------------------

            # ---- END per-chunk timing (NEW) -----------------------------
            chunk_wall_t1 = time.perf_counter()
            chunk_cpu_t1 = time.process_time()
            rss_after = _sample_rss_mb()
            # -------------------------------------------------------------

            # ---- Accumulate (existing) ---------------------------------
            total_tx_ms += seg_tx_ms
            per_seg_tx.append(seg_tx_ms)
            per_seg_audio.append(seg_audio_ms)
            speech_samples += len(pcm) // 2

            for s in raw_segments:
                all_raw.append({
                    "start": float(s["start"]) + offset_s,
                    "end": float(s["end"]) + offset_s,
                    "text": s["text"],
                })
            # -------------------------------------------------------------

            # ---- Build and record ChunkProfile (NEW) -------------------
            if self._chunk_profiler is not None:
                chunk_wall_ms = (chunk_wall_t1 - chunk_wall_t0) * 1000
                chunk_cpu_ms = (chunk_cpu_t1 - chunk_cpu_t0) * 1000
                cpu_pct_eff = (
                    (chunk_cpu_ms / chunk_wall_ms * 100)
                    if chunk_wall_ms > 0 else None
                )
                chunk_first_ms = (
                    (chunk_first_times[0] - tx0) * 1000
                    if chunk_first_times else None
                )
                text_chars = sum(len(s.get("text", "")) for s in raw_segments)

                self._chunk_profiler.record(ChunkProfile(
                    run_label=getattr(self._chunk_profiler, "run_label", ""),
                    chunk_index=chunk_index,
                    start_sample=start_sample,
                    end_sample=end_sample,
                    start_s=start_sample / SAMPLE_RATE,
                    end_s=end_sample / SAMPLE_RATE,
                    chunk_audio_ms=seg_audio_ms,
                    wall_ms=chunk_wall_ms,
                    transcribe_ms=seg_tx_ms,
                    time_to_first_segment_ms=chunk_first_ms,
                    postprocess_ms=chunk_wall_ms - seg_tx_ms,
                    segment_count=len(raw_segments),
                    text_chars=text_chars,
                    cpu_time_delta_ms=chunk_cpu_ms,
                    cpu_percent_effective=cpu_pct_eff,
                    rss_mb_before=rss_before,
                    rss_mb_after=rss_after,
                    rss_mb_delta=(
                        (rss_after - rss_before)
                        if rss_after is not None and rss_before is not None
                        else None
                    ),
                    backend=self._service.device,
                    mode=mode,
                ))
            # -------------------------------------------------------------

        if self._stop:
            return

        # ---- Run-level metrics (mostly unchanged) ----------------------
        time_to_first_ms = (
            (first_seg_time_run[0] - tx_loop_start) * 1000
            if first_seg_time_run else None
        )

        dt0 = time.perf_counter()
        refs = self._detect_segments(all_raw) if all_raw else []
        detect_ms = (time.perf_counter() - dt0) * 1000
        refs = refs or []

        audio_ms = (
            int(file_duration_s * 1000) if file_duration_s > 0 else 0
        )
        speech_ms = speech_samples * 1000 // SAMPLE_RATE
        speech_fraction = speech_ms / audio_ms if audio_ms > 0 else 0.0
        peak_rss = _sample_rss_mb()

        self._metrics.record(
            audio_ms=audio_ms, vad_ms=vad_ms, transcribe_ms=total_tx_ms,
            detect_ms=detect_ms, segment_count=len(all_raw),
            refs_found=len(refs), model_load_ms=model_load_ms,
            mode=mode, backend=self._service.device,
            time_to_first_segment_ms=time_to_first_ms,
            speech_ms=speech_ms, speech_fraction=speech_fraction,
            peak_rss_mb=peak_rss,
            # cpu_percent intentionally omitted — deprecated
            transcribe_ms_per_segment=tuple(per_seg_tx),
            speech_ms_per_segment=tuple(per_seg_audio),
        )
        self.metrics_updated.emit(self._metrics.summary())

        log.info(
            "%s: %d VAD seg(s) → %d ASR seg(s), %.2fs speech / "
            "%.2fs total (%.0f%%), %d ref(s)",
            mode, len(positioned), len(all_raw),
            speech_ms / 1000, file_duration_s,
            speech_fraction * 100, len(refs),
        )

        if refs:
            self.references_detected.emit(refs)

    # ------------------------------------------------------------------
    def _decode_file_for_vad(self, path: str) -> tuple[bytes, float]:
        import numpy as np
        from faster_whisper.audio import decode_audio
        audio = decode_audio(path, sampling_rate=SAMPLE_RATE)
        if audio.ndim > 1:
            audio = audio.mean(axis=0)
        duration_s = len(audio) / SAMPLE_RATE
        int16 = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
        return int16, duration_s

    # ------------------------------------------------------------------
    # Mic mode
    # ------------------------------------------------------------------
    def _run_mic(self) -> None:
        self._pending_model_load_ms = self._load_model_once()

        accumulator = SpeechAccumulator(
            config=self._vad_config,
            on_segment=self._process_speech_segment,
        )

        audio = pyaudio.PyAudio()
        stream = audio.open(
            format=_FORMAT, channels=_CHANNELS,
            rate=SAMPLE_RATE, input=True,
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
        model_load_ms = self._pending_model_load_ms
        self._pending_model_load_ms = 0.0

        first_seg_time: list[float] = []

        def _capture_first(_seg: dict) -> None:
            if not first_seg_time:
                first_seg_time.append(time.perf_counter())

        tx0 = time.perf_counter()
        raw_segments = self._service.transcribe_pcm(
            audio, language="en", on_segment=_capture_first,
        )
        transcribe_ms = (time.perf_counter() - tx0) * 1000

        time_to_first_ms = (
            (first_seg_time[0] - tx0) * 1000
            if first_seg_time else None
        )

        if not raw_segments:
            peak_rss, cpu_pct = self._sample_resources()
            self._metrics.record(
                audio_ms=audio_ms, vad_ms=0.0,
                transcribe_ms=transcribe_ms, detect_ms=0.0,
                segment_count=0, refs_found=0,
                model_load_ms=model_load_ms, mode="mic",
                backend=self._service.device,
                time_to_first_segment_ms=time_to_first_ms,
                peak_rss_mb=peak_rss, cpu_percent=cpu_pct,
            )
            self.metrics_updated.emit(self._metrics.summary())
            return

        dt0 = time.perf_counter()
        refs = self._detect_segments(raw_segments) or []
        detect_ms = (time.perf_counter() - dt0) * 1000
        peak_rss, cpu_pct = self._sample_resources()

        self._metrics.record(
            audio_ms=audio_ms, vad_ms=0.0,
            transcribe_ms=transcribe_ms, detect_ms=detect_ms,
            segment_count=len(raw_segments), refs_found=len(refs),
            model_load_ms=model_load_ms, mode="mic",
            backend=self._service.device,
            time_to_first_segment_ms=time_to_first_ms,
            peak_rss_mb=peak_rss, cpu_percent=cpu_pct,
        )
        self.metrics_updated.emit(self._metrics.summary())

        if refs:
            self.references_detected.emit(refs)