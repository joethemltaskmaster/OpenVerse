"""Run one VAD config against one audio file with full Stage 2 metrics.

Usage:
    python -m scripts.benchmark_single_config --config webrtc --audio sermon.mp3
    python -m scripts.benchmark_single_config --config baseline --audio sermon.mp3
    python -m scripts.benchmark_single_config --config whisper_vad --audio sermon.mp3
    python -m scripts.benchmark_single_config --config silero --audio sermon.mp3

Prints every metric, every detected reference (with timestamp), and
optionally saves the metric CSV.
"""
import argparse
import sys

from audio.metrics import MetricsRecorder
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, choices=list(_CONFIGS))
    ap.add_argument("--audio", required=True)
    ap.add_argument("--csv", default=None,
                    help="Write metrics to this CSV path")
    ap.add_argument("--model", default="small")
    args = ap.parse_args()

    import ctranslate2
    decision = resolve_backend(
        __import__("os").environ,
        ctranslate2.get_cuda_device_count,
    )
    print(f"Backend resolved: device={decision.device} "
          f"compute={decision.compute_type} source={decision.source}")

    service = TranscriptionService(decision, model_name=args.model)
    detector = ScriptureDetector()
    metrics = MetricsRecorder()
    detected_refs: list = []

    def on_refs(refs):
        for r in refs:
            detected_refs.append(r)
            print(f"  ✓ {r}  (timestamp: "
                  f"{getattr(r, 'timestamp', None)})")

    worker = DetectionWorker(
        detect_text_fn=lambda text: detector.detect(text),
        detect_segments_fn=lambda segs: detector.detect_segments(segs),
        audio_source=args.audio,
        service=service,
        metrics=metrics,
        **_CONFIGS[args.config],
    )
    worker.references_detected.connect(on_refs)

    print(f"\n=== Running config={args.config} on {args.audio} ===\n")
    if worker._use_vad_for_files:
        worker._run_file_vad(args.audio)
    else:
        worker._run_file(args.audio)

    print("\n=== Metrics ===")
    summary = metrics.summary()
    for k, v in summary.items():
        print(f"  {k}: {v}")
    print(f"\n=== References detected: {len(detected_refs)} ===")
    for r in detected_refs:
        print(f"  {r}")

    if args.csv:
        metrics.flush_csv(args.csv)
        print(f"\nMetrics written to {args.csv}")


if __name__ == "__main__":
    main()