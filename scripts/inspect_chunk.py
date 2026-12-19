r"""Extract and diagnose a single VAD chunk from the source audio.

Usage:
    python -m scripts.inspect_chunk `
        --chunks "renders\cold_5min_webrtc_chunks.csv" `
        --chunk-index 14 `
        --audio "C:\Users\Joseph\Desktop\OpenVerse\sermon_5.mp3" `
        --out "renders\chunk14.wav"

Optional:
    --transcribe   Re-run Whisper on the extracted chunk to expose
                   per-segment fallback metadata (temperature,
                   avg_logprob, compression_ratio, no_speech_prob).
                   Costs 10-60s depending on the model and CPU.
    --silence-db   RMS threshold for silence classification (default -40.0)
    --model        Whisper model for --transcribe (default "small")
"""
from __future__ import annotations

import argparse
import csv
import sys
import wave
from pathlib import Path

import numpy as np


_CSV_COLUMNS = (
    "chunk_index", "start_s", "end_s", "chunk_audio_ms",
    "wall_ms", "transcribe_ms", "time_to_first_segment_ms",
    "postprocess_ms", "segment_count", "text_chars",
    "cpu_time_delta_ms", "cpu_percent_effective",
    "rss_mb_before", "rss_mb_after", "rss_mb_delta",
    # future Stage 4 columns — may not exist yet
    "chunk_segment_temp_max", "chunk_token_count_total",
)


def load_chunk_row(csv_path: str, chunk_index: int) -> dict:
    with open(csv_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if int(row["chunk_index"]) == chunk_index:
                return row
    raise ValueError(f"chunk_index {chunk_index} not found in {csv_path}")


def decode_slice(audio_path: str, start_s: float, end_s: float,
                 out_wav: str) -> np.ndarray:
    """Decode audio, slice [start_s, end_s] at 16 kHz, write WAV."""
    from faster_whisper.audio import decode_audio
    audio = decode_audio(audio_path, sampling_rate=16000)
    if audio.ndim > 1:
        audio = audio.mean(axis=0)
    start_i = int(round(start_s * 16000))
    end_i = int(round(end_s * 16000))
    slice_f32 = audio[start_i:end_i]
    int16 = (np.clip(slice_f32, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(int16.tobytes())
    return slice_f32


def rms_profile(slice_f32: np.ndarray, sr: int = 16000,
                window_s: float = 0.5) -> list[tuple[float, float]]:
    """RMS in dB per window. Silence is typically < -40 dB; speech -10 to -25 dB."""
    win = int(sr * window_s)
    prof = []
    for i in range(0, len(slice_f32), win):
        seg = slice_f32[i:i + win]
        if len(seg) == 0:
            continue
        rms = float(np.sqrt(np.mean(seg * seg)))
        db = 20.0 * np.log10(max(rms, 1e-10))
        prof.append((round(i / sr, 1), round(db, 1)))
    return prof


def _print_chunk_metrics(row: dict) -> None:
    print("Chunk metrics from CSV:")
    for k in _CSV_COLUMNS:
        if k in row and row[k] not in ("", None):
            print(f"  {k:<28s} {row[k]}")
        elif k in row:
            print(f"  {k:<28s} <empty>")


def _print_rms(prof: list[tuple[float, float]],
               silence_db: float) -> None:
    print("\nRMS energy profile (0.5s windows):")
    for t, db in prof:
        bar_len = max(0, int((db + 60.0) / 2.0))   # 2 dB per char from -60
        bar = "#" * bar_len
        marker = "  (silence)" if db < silence_db else ""
        print(f"  {t:>5.1f}s  {db:>6.1f} dB  {bar}{marker}")

    silences = [t for t, db in prof if db < silence_db]
    print()
    if silences:
        print(f"  Silence windows (< {silence_db} dB) at: {silences}")
    else:
        print(f"  No silence windows below {silence_db} dB — "
              "continuous speech throughout.")


def _retranscribe(out_wav: str, model_name: str) -> None:
    """Run Whisper on the extracted chunk to expose fallback metadata."""
    print("\nRe-transcribing chunk to expose per-segment fallback metadata:")
    from faster_whisper import WhisperModel
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, info = model.transcribe(
        out_wav, language="en",
        vad_filter=False, condition_on_previous_text=False,
    )
    print(f"  detected language: {info.language} "
          f"(prob {info.language_probability:.3f})")
    any_fallback = False
    for i, s in enumerate(segments):
        temp = float(getattr(s, "temperature", 0.0))
        logprob = float(getattr(s, "avg_logprob", 0.0))
        comp = float(getattr(s, "compression_ratio", 0.0))
        nsp = float(getattr(s, "no_speech_prob", 0.0))
        tok_n = len(s.tokens) if getattr(s, "tokens", None) else 0
        if temp > 0.0:
            any_fallback = True
        print(
            f"  seg {i}: [{s.start:6.2f} - {s.end:6.2f}] "
            f"temp={temp:.1f} logprob={logprob:+.3f} "
            f"comp={comp:.2f} nsp={nsp:.3f} tokens={tok_n}"
        )
        print(f"      text: {s.text.strip()[:120]}")
    print()
    if any_fallback:
        print("  ⚠ FALLBACK CONFIRMED: at least one segment was accepted "
              "at temperature > 0 → multiple decode passes were attempted.")
    else:
        print("  ✓ No fallback: all segments accepted at temperature 0.0.")
        print("    (Decode was clean; cost is proportional to audio length.)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunks", required=True)
    ap.add_argument("--chunk-index", type=int, required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--silence-db", type=float, default=-40.0)
    ap.add_argument("--transcribe", action="store_true")
    ap.add_argument("--model", default="small")
    args = ap.parse_args()

    try:
        row = load_chunk_row(args.chunks, args.chunk_index)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(f"Chunk {args.chunk_index} from {args.chunks}\n")
    _print_chunk_metrics(row)

    if not Path(args.audio).exists():
        print(f"\nERROR: source audio not found: {args.audio}", file=sys.stderr)
        return 2

    start_s = float(row["start_s"])
    end_s = float(row["end_s"])
    print(f"\nExtracting [{start_s:.2f}s, {end_s:.2f}s] "
          f"({end_s - start_s:.2f}s) from {args.audio}")

    try:
        slice_f32 = decode_slice(args.audio, start_s, end_s, args.out)
    except Exception as exc:
        print(f"\nERROR: could not decode audio: {exc}", file=sys.stderr)
        return 2

    print(f"Wrote {args.out}  ({len(slice_f32) / 16000:.2f}s, 16 kHz mono int16)")

    prof = rms_profile(slice_f32)
    _print_rms(prof, args.silence_db)

    print("\n")
    print("=" * 78)
    print("  NEXT: listen to the extracted WAV file to characterize audio.")
    print("  Then optionally re-run with --transcribe to see fallback metadata.")
    print("=" * 78)

    if args.transcribe:
        try:
            _retranscribe(args.out, args.model)
        except Exception as exc:
            print(f"\nERROR: re-transcription failed: {exc}", file=sys.stderr)
            return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())