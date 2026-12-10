"""Demo: VAD + persistent-model pipeline for files or mic.

File (baseline, no VAD):
    python -m scripts.demo_audio_pipeline --file sermon.mp3

File (VAD-enabled benchmark):
    python -m scripts.demo_audio_pipeline --file sermon.mp3 --vad

Mic (record until 60s timeout or Ctrl+C):
    python -m scripts.demo_audio_pipeline --mic
"""
import argparse
import sys
import time

from PySide6.QtCore import QCoreApplication, QTimer, QObject, Signal

from audio.metrics import MetricsRecorder
from audio.vad import VADConfig
from ui.detection_worker import DetectionWorker
from scripture_detector.detector import ScriptureDetector


class _Demo(QObject):
    finished = Signal()

    def __init__(self, args):
        super().__init__()
        self.detector = ScriptureDetector()
        self.metrics = MetricsRecorder()

        self.worker = DetectionWorker(
            transcribe_fn=None,
            detect_text_fn=lambda text: self.detector.detect(text),
            detect_segments_fn=lambda segs: self.detector.detect_segments(segs),
            audio_source=args.file,
            vad_config=VADConfig(
                aggressiveness=2,
                min_speech_ms=200,
                silence_trigger_ms=700,
                pre_roll_ms=300,
            ),
            metrics=self.metrics,
            use_vad_for_files=args.vad,
        )
        self.worker.references_detected.connect(self._on_refs)
        self.worker.metrics_updated.connect(self._on_metrics)
        self.worker.stopped.connect(self.finished.emit)

    def start(self) -> None:
        t0 = time.perf_counter()
        self.worker.start()
        self._t0 = t0

    def _on_refs(self, refs) -> None:
        for r in refs:
            print(f"  ✓ {r}")

    def _on_metrics(self, summary: dict) -> None:
        print(
            f"  RTF avg={summary.get('rtf_avg', 0):.3f} "
            f"p95={summary.get('rtf_p95', 0):.3f} "
            f"transcribe_p50={summary.get('transcribe_ms_p50', 0):.0f}ms "
            f"detect_p50={summary.get('detect_ms_p50', 0):.0f}ms "
            f"total_p50={summary.get('total_ms_p50', 0):.0f}ms "
            f"modes={summary.get('modes', {})}"
        )


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--file", help="Audio file to process")
    g.add_argument("--mic", action="store_true", help="Live mic mode")
    ap.add_argument(
        "--vad", action="store_true",
        help="Use VAD for file mode (default: whole-file baseline)",
    )
    ap.add_argument(
        "--csv", default=None,
        help="Write per-segment metrics to this CSV path",
    )
    args = ap.parse_args()

    app = QCoreApplication(sys.argv)
    demo = _Demo(args)

    def on_finished() -> None:
        print("\nDone. Metrics summary:")
        for k, v in demo.metrics.summary().items():
            print(f"  {k}: {v}")
        if args.csv:
            demo.metrics.flush_csv(args.csv)
        app.quit()

    demo.finished.connect(on_finished)
    demo.start()

    if args.mic:
        print("Recording… press Ctrl+C to stop (auto-stop at 60s).")
        QTimer.singleShot(60_000, demo.worker.stop)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()