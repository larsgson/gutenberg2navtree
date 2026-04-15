#!/usr/bin/env python3
"""
Step 2a: Whisper transcription — produces word-level timestamps.

Reads audio from books/{BOOK_ID}/source/audio/, runs Whisper,
writes {locale}_whisper_raw.json to books/{BOOK_ID}/timing/.
Skips if output already exists (use --force to re-run).

Usage:
    python scripts/step2a_whisper.py --book books/PRB --locale eng
"""

import argparse
import json
import os
import sys


def find_audio(book_dir, locale):
    audio_dir = os.path.join(book_dir, "source", "audio")
    for ext in ("mp3", "wav", "m4a", "ogg"):
        path = os.path.join(audio_dir, f"{locale}.{ext}")
        if os.path.exists(path):
            return path
    return None


def transcribe_whisper(audio_path, language, model_name):
    try:
        import mlx_whisper
        result = mlx_whisper.transcribe(
            audio_path,
            path_or_hf_repo=model_name,
            language=language,
            word_timestamps=True,
        )
    except ImportError:
        try:
            import whisper
            model = whisper.load_model(model_name if "/" not in model_name else "large-v3")
            result = model.transcribe(
                audio_path,
                language=language,
                word_timestamps=True,
            )
        except ImportError:
            print("ERROR: Neither mlx-whisper nor openai-whisper is installed.")
            print("  pip install mlx-whisper   (Apple Silicon)")
            print("  pip install openai-whisper (any platform)")
            sys.exit(1)

    words = []
    for segment in result.get("segments", []):
        for w in segment.get("words", []):
            words.append({
                "text": w.get("word", "").strip(),
                "start": round(w.get("start", 0), 3),
                "end": round(w.get("end", 0), 3),
            })

    if not words:
        for segment in result.get("segments", []):
            seg_text = segment.get("text", "").strip()
            if seg_text:
                words.append({
                    "text": seg_text,
                    "start": round(segment.get("start", 0), 3),
                    "end": round(segment.get("end", 0), 3),
                })

    return words, result


def main():
    parser = argparse.ArgumentParser(description="Step 2a: Whisper transcription")
    parser.add_argument("--book", required=True, help="Book directory (e.g. books/PRB)")
    parser.add_argument("--locale", default="eng", help="Locale code")
    parser.add_argument("--language", default="en", help="Whisper language code")
    parser.add_argument("--model", default="mlx-community/whisper-large-v3-mlx")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    timing_dir = os.path.join(args.book, "timing")
    os.makedirs(timing_dir, exist_ok=True)
    out_path = os.path.join(timing_dir, f"{args.locale}_whisper_raw.json")

    if os.path.exists(out_path) and not args.force:
        print(f"Already exists: {out_path} (use --force to re-run)")
        return

    audio_path = find_audio(args.book, args.locale)
    if not audio_path:
        print(f"ERROR: No audio found in {args.book}/source/audio/")
        sys.exit(1)

    print(f"Running Whisper on {audio_path} (language={args.language})...")
    words, raw_result = transcribe_whisper(audio_path, args.language, args.model)

    with open(out_path, "w") as f:
        json.dump({
            "words": words,
            "segment_count": len(raw_result.get("segments", [])),
            "word_count": len(words),
            "language": raw_result.get("language", args.language),
        }, f, indent=2, ensure_ascii=False)

    print(f"Whisper: {len(words)} words, saved to {out_path}")
    if words:
        print(f"  Duration: {words[-1]['end']:.1f}s")


if __name__ == "__main__":
    main()
