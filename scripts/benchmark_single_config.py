"""Run one VAD config against one audio file, measuring COLD then WARM.

One invocation, one process:

    resolve backend  →  create service  →  cold run  →  warm run  →  report

Cold run  : model loads during this run (model_load_ms > 0).
Warm run  : same service, same audio, same detector — model already loaded
            (model_load_ms ≈ 0). No reload.

Usage:
    python -m scripts.benchmark_single_config --config webrtc --audio sermon_5.mp3
    python -m scripts.benchmark_single_config --config baseline --audio sermon.mp3 --cold-only
"""
import argparse
import os
import sys

from audio.metrics import MetricsRecorder,ChunkProfiler
from scripture_detector.detector import ScriptureDetector
from transcription.backend_resolver import resolve_backend
from transcription.service import TranscriptionService
from ui.detection_worker import DetectionWorker


_CONFIGS = {
    "baseline":     dict(use_vad_for_files=False, whisper_vad_filter=False),
    "whisper_vad":  dict(use_vad_for_files=False, whisper_vad_filter=True),
    "webrtc":       dict(use_vad_for_files=True,  vad_type="webrtc"),
    "silero":       dict(use_vad_for_files=True,  vad_type="silero"),
}


def _run_once(service, detector, config_kwargs, audio_path,
              capture_refs, chunk_profiler=None):
    metrics = MetricsRecorder()
    worker = DetectionWorker(
        detect_text_fn=lambda text: detector.detect(text),
        detect_segments_fn=lambda segs: detector.detect_segments(segs),
        audio_source=audio_path,
        service=service,
        metrics=metrics,
        chunk_profiler=chunk_profiler,
        **config_kwargs,
    )
    worker.references_detected.connect(capture_refs.extend)

    if worker._use_vad_for_files:
        worker._run_file_vad(audio_path)
    else:
        worker._run_file(audio_path)

    if not metrics._window:
        raise RuntimeError("No metric recorded — measurement failed")
    return metrics._window[-1], metrics.summary()


def _print_report(label, metric, detected_refs, audio_ms):
    """Print a single measurement block for debugging / verbosity."""
    print(f"\n=== {label} ===")
    print(f"  mode                          : {metric.mode}")
    print(f"  backend                       : {metric.backend}")
    print(f"  audio_ms                      : {metric.audio_ms}")
    print(f"  model_load_ms                 : {metric.model_load_ms:.1f}")
    print(f"  vad_ms                        : {metric.vad_ms:.1f}")
    print(f"  transcribe_ms                 : {metric.transcribe_ms:.1f}")
    print(f"  detect_ms                     : {metric.detect_ms:.1f}")
    print(f"  total_ms                      : {metric.total_ms:.1f}")
    print(f"  rtf (inference-only)          : {metric.rtf:.3f}")
    print(f"  rtf (end-to-end)              : "
          f"{(metric.total_ms / audio_ms) if audio_ms > 0 else 0:.3f}")
    print(f"  time_to_first_segment_ms      : "
          f"{metric.time_to_first_segment_ms}")
    print(f"  segment_count                 : {metric.segment_count}")
    print(f"  references detected           : {len(detected_refs)}")
    for r in detected_refs:
        print(f"      - {r}")


def _print_combined_report(cold_m, warm_m, cold_refs, warm_refs):
    """Cold vs warm side-by-side table."""
    audio_ms = cold_m.audio_ms
    cold_e2e_rtf = cold_m.total_ms / audio_ms if audio_ms else 0
    warm_e2e_rtf = warm_m.total_ms / audio_ms if audio_ms else 0
    cold_first_result_latency = (
        cold_m.model_load_ms
        + (cold_m.time_to_first_segment_ms or 0.0)
    )
    warm_first_result_latency = warm_m.time_to_first_segment_ms or 0.0

    def _ratio(a, b):
        if not b:
            return "—"
        return f"{a / b:.2f}×"

    rows = [
        ("Model loading",
         f"{cold_m.model_load_ms:>10.1f} ms",
         f"{warm_m.model_load_ms:>10.1f} ms",
         _ratio(cold_m.model_load_ms, warm_m.model_load_ms)),
        ("First-result latency (cold incl. load)",
         f"{cold_first_result_latency:>10.1f} ms",
         f"{warm_first_result_latency:>10.1f} ms",
         _ratio(cold_first_result_latency, warm_first_result_latency)),
        ("Transcription time",
         f"{cold_m.transcribe_ms:>10.1f} ms",
         f"{warm_m.transcribe_ms:>10.1f} ms",
         _ratio(cold_m.transcribe_ms, warm_m.transcribe_ms)),
        ("Detection time",
         f"{cold_m.detect_ms:>10.1f} ms",
         f"{warm_m.detect_ms:>10.1f} ms",
         _ratio(cold_m.detect_ms, warm_m.detect_ms)),
        ("VAD time",
         f"{cold_m.vad_ms:>10.1f} ms",
         f"{warm_m.vad_ms:>10.1f} ms",
         _ratio(cold_m.vad_ms, warm_m.vad_ms)),
        ("Total processing",
         f"{cold_m.total_ms:>10.1f} ms",
         f"{warm_m.total_ms:>10.1f} ms",
         _ratio(cold_m.total_ms, warm_m.total_ms)),
        ("RTF (inference only)",
         f"{cold_m.rtf:>10.3f}",
         f"{warm_m.rtf:>10.3f}",
         _ratio(cold_m.rtf, warm_m.rtf)),
        ("RTF (end-to-end)",
         f"{cold_e2e_rtf:>10.3f}",
         f"{warm_e2e_rtf:>10.3f}",
         _ratio(cold_e2e_rtf, warm_e2e_rtf)),
        ("Segments",
         f"{cold_m.segment_count:>10d}",
         f"{warm_m.segment_count:>10d}",
         _ratio(cold_m.segment_count, warm_m.segment_count)),
        ("References detected",
         f"{len(cold_refs):>10d}",
         f"{len(warm_refs):>10d}",
         _ratio(len(cold_refs), len(warm_refs)),)
    ]

    print("\n" + "=" * 78)
    print("  COLD vs WARM SUMMARY")
    print("=" * 78)
    print(f"  {'Metric':<40s} {'Cold':>14s} {'Warm':>14s} {'Speedup':>8s}")
    print("-" * 78)
    for name, cold_s, warm_s, ratio in rows:
        print(f"  {name:<40s} {cold_s:>14s} {warm_s:>14s} {ratio:>8s}")
    print("=" * 78)


def main() -> None:
    global Path
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, choices=list(_CONFIGS))
    ap.add_argument("--audio", required=True)
    ap.add_argument("--model", default="small")
    ap.add_argument("--csv", default=None,
                    help="Write COLD metrics to this CSV")
    ap.add_argument("--csv-warm", default=None,
                    help="Write WARM metrics to this CSV "
                         "(default: derive from --csv with '_warm' suffix)")
    ap.add_argument("--cold-only", action="store_true",
                    help="Skip the warm run (backward-compatible single-run)")
    ap.add_argument("--csv-chunks", default=None,
                    help="Write per-chunk COLD profiles to this CSV "
                         "(separate from --csv)")
    ap.add_argument("--csv-chunks-warm", default=None,
                    help="Write per-chunk WARM profiles. Auto-derived from "
                         "--csv-chunks (appends '_warm') if not given.")
    args = ap.parse_args()

    import ctranslate2
    decision = resolve_backend(os.environ, ctranslate2.get_cuda_device_count)
    print(f"Backend:  {decision.device} "
          f"({decision.compute_type or '-'}) — {decision.source}")

    service = TranscriptionService(decision, model_name=args.model)
    detector = ScriptureDetector()

    # ---------- COLD ----------
    print(f"\n### COLD run (config={args.config}, audio={args.audio})")
    cold_refs: list = []
    cold_metric, cold_summary = _run_once(
        service, detector, _CONFIGS[args.config], args.audio, cold_refs,
    )
    _print_report("Cold", cold_metric, cold_refs, cold_metric.audio_ms)

    if args.csv:
        from audio.metrics import MetricsRecorder as _MR
        # Re-write cold CSV via a fresh recorder holding only the cold metric
        tmp = _MR()
        tmp._window.append(cold_metric)
        tmp.flush_csv(args.csv)
        print(f"Cold CSV: {args.csv}")

    if args.cold_only:
        print("\n--cold-only: skipping warm run.")
        return

    cold_profiler = (
        ChunkProfiler(run_label="cold")
        if (args.csv_chunks or args.csv_chunks_warm) else None
    )
    cold_refs: list = []
    cold_metric, cold_summary = _run_once(
        service, detector, _CONFIGS[args.config], args.audio,
        cold_refs, chunk_profiler=cold_profiler,
    )
    # ... existing print_report + cold CSV write ...
    if args.csv_chunks and cold_profiler:
        cold_profiler.flush_csv(args.csv_chunks)
        print(f"Cold chunks CSV: {args.csv_chunks}")
        print("  Chunk summary:")
        for k, v in cold_profiler.summary().items():
            print(f"    {k}: {v}")

    # ---------- WARM ----------
    print(f"\n### WARM run (config={args.config}, audio={args.audio}, "
          f"same service instance, model already loaded)")
    warm_refs: list = []
    warm_metric, warm_summary = _run_once(
        service, detector, _CONFIGS[args.config], args.audio, warm_refs,
    )
    _print_report("Warm", warm_metric, warm_refs, warm_metric.audio_ms)

    warm_csv_path = args.csv_warm
    if not warm_csv_path and args.csv:
        from pathlib import Path
        p = Path(args.csv)
        warm_csv_path = str(p.with_name(p.stem + "_warm" + p.suffix))
    if warm_csv_path:
        from audio.metrics import MetricsRecorder as _MR
        tmp = _MR()
        tmp._window.append(warm_metric)
        tmp.flush_csv(warm_csv_path)
        print(f"Warm CSV: {warm_csv_path}")

    warm_profiler = (
        ChunkProfiler(run_label="warm")
        if (args.csv_chunks or args.csv_chunks_warm) else None
    )
    warm_refs: list = []
    warm_metric, warm_summary = _run_once(
        service, detector, _CONFIGS[args.config], args.audio,
        warm_refs, chunk_profiler=warm_profiler,
    )
    # ... existing print_report + warm CSV write ...
    warm_chunks_path = args.csv_chunks_warm
    if not warm_chunks_path and args.csv_chunks:
        p = Path(args.csv_chunks)
        warm_chunks_path = str(p.with_name(p.stem + "_warm" + p.suffix))
    if warm_chunks_path and warm_profiler:
        warm_profiler.flush_csv(warm_chunks_path)
        print(f"Warm chunks CSV: {warm_chunks_path}")

    # ---------- COMBINED ----------
    _print_combined_report(cold_metric, warm_metric, cold_refs, warm_refs)

    # Sanity assertions printed to aid debugging
    if cold_metric.model_load_ms < 100:
        print(
            "\nWARNING: cold model_load_ms < 100 ms — the model may have "
            "been pre-loaded by an earlier operation. Verify this is a "
            "genuinely fresh process."
        )
    if warm_metric.model_load_ms > 100:
        print(
            "\nWARNING: warm model_load_ms > 100 ms — the model was "
            "reloaded between runs. The warm measurement is invalid."
        )


if __name__ == "__main__":
    main()