"""OpenVerse four-configuration VAD benchmark companion script."""

from __future__ import annotations

import argparse
import os
import traceback


CONFIGS = (
    {"name": "baseline", "whisper_vad_filter": False, "use_vad_for_files": False, "vad_type": "webrtc"},
    {"name": "config_a", "whisper_vad_filter": True, "use_vad_for_files": False, "vad_type": "webrtc"},
    {"name": "config_b", "whisper_vad_filter": False, "use_vad_for_files": True, "vad_type": "webrtc"},
    {"name": "config_c", "whisper_vad_filter": False, "use_vad_for_files": True, "vad_type": "silero"},
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", required=True)
    args = parser.parse_args()
    audio_path = os.path.abspath(args.audio)

    if not os.path.isfile(audio_path):
        raise FileNotFoundError("Audio file does not exist: " + audio_path)

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    import ctranslate2
    from ui.detection_worker import DetectionWorker
    from transcription.service import TranscriptionService
    from transcription.backend_resolver import resolve_backend
    from audio.metrics import MetricsRecorder

    decision = resolve_backend(
        {"OPENVERSE_DEVICE": "cpu"},
        ctranslate2.get_cuda_device_count,
    )
    print("Selected backend:", decision.device, flush=True)
    print("Audio:", audio_path, flush=True)

    for config in CONFIGS:
        print("\n" + "=" * 45, flush=True)
        print("Running:", config["name"], flush=True)
        print("=" * 45, flush=True)

        service = None
        try:
            service = TranscriptionService(decision, model_name="small")
            metrics = MetricsRecorder()
            worker = DetectionWorker(
                detect_text_fn=lambda text: [],
                detect_segments_fn=lambda segments: [],
                audio_source=audio_path,
                service=service,
                metrics=metrics,
                whisper_vad_filter=config["whisper_vad_filter"],
                use_vad_for_files=config["use_vad_for_files"],
                vad_type=config["vad_type"],
            )

            if config["use_vad_for_files"]:
                worker._run_file_vad(audio_path)
            else:
                worker._run_file(audio_path)

            summary = metrics.summary()
            print("Mode counts:", summary.get("modes", {}), flush=True)
            window = getattr(metrics, "_window", None)

            if not window:
                print("WARNING: No metrics were recorded.", flush=True)
                continue

            result = window[-1]
            print("Mode:", getattr(result, "mode", "unknown"), flush=True)
            print("Audio duration (ms):", getattr(result, "audio_ms", "n/a"), flush=True)
            print("VAD time (ms):", round(getattr(result, "vad_ms", 0.0), 2), flush=True)
            print("Transcription time (ms):", round(getattr(result, "transcribe_ms", 0.0), 2), flush=True)
            print("Detection time (ms):", round(getattr(result, "detect_ms", 0.0), 2), flush=True)
            print("RTF:", round(getattr(result, "rtf", 0.0), 3), flush=True)
            print("Segments:", getattr(result, "segment_count", "n/a"), flush=True)
            print("References:", getattr(result, "refs_found", "n/a"), flush=True)

        except Exception:
            print("FAILED:", config["name"], flush=True)
            traceback.print_exc()
            return 1
        finally:
            if service is not None and hasattr(service, "close"):
                try:
                    service.close()
                except Exception:
                    pass

    print("\nAll four configurations completed.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
