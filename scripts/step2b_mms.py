#!/usr/bin/env python3
"""
Step 2b: MMS forced alignment — aligns known text against audio.

Reads source text and audio from books/{BOOK_ID}/, optionally uses Whisper
output for header detection, runs MMS-FA, writes {locale}_mms_raw.json.
Skips if output already exists (use --force to re-run).

Requires Whisper (step 2a) to have run first — the Whisper output is used
to detect audio headers (title announcements, narrator credits) so MMS
can skip them.

Usage:
    python scripts/step2b_mms.py --book books/PRB --locale eng
"""

import argparse
import json
import os
import re
import sys
from difflib import SequenceMatcher


def normalize(text):
    text = text.lower()
    text = re.sub(r'[^\w\s]', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def load_segments(txt_path):
    with open(txt_path) as f:
        return [line.strip() for line in f if line.strip()]


def find_audio(book_dir, locale):
    audio_dir = os.path.join(book_dir, "source", "audio")
    for ext in ("mp3", "wav", "m4a", "ogg"):
        path = os.path.join(audio_dir, f"{locale}.{ext}")
        if os.path.exists(path):
            return path
    return None


def detect_audio_header(whisper_words, ref_segments, max_scan_words=80, max_header_duration=120.0):
    """Detect spoken header (title, credits, cast list) before actual story text.

    Uses a sliding-window approach: finds where the first segment's opening
    words appear as a consecutive run in the Whisper transcript. Everything
    before that run is the header.
    """
    if not whisper_words or not ref_segments:
        return None, None

    first_seg_words = normalize(ref_segments[0]).split()[:5]
    if len(first_seg_words) < 3:
        return None, None

    anchor_len = min(4, len(first_seg_words))
    scan_end = min(max_scan_words, len(whisper_words))

    best_pos = None
    best_score = 0

    for wi in range(scan_end):
        if whisper_words[wi]["start"] > max_header_duration:
            break
        score = 0
        for j in range(anchor_len):
            if wi + j >= len(whisper_words):
                break
            w_norm = normalize(whisper_words[wi + j]["text"])
            r_norm = first_seg_words[j]
            if w_norm == r_norm:
                score += 2
            elif SequenceMatcher(None, w_norm, r_norm).ratio() >= 0.7:
                score += 1

        if score > best_score:
            best_score = score
            best_pos = wi

        if score >= anchor_len * 2:
            break

    if best_pos is None or best_pos == 0:
        return None, None

    if best_score < anchor_len:
        return None, None

    header_end_time = whisper_words[best_pos]["start"]
    header_text_parts = [w["text"].strip() for w in whisper_words[:best_pos]]
    header_text = " ".join(header_text_parts)

    return header_end_time, header_text


def run_mms_alignment(audio_path, ref_text, header_end_time=None):
    """Run MMS-FA forced alignment. Returns list of {text, start, end, score}."""
    import torch
    import torchaudio
    from uroman import Uroman

    print("  Loading MMS-FA model...")
    bundle = torchaudio.pipelines.MMS_FA
    model = bundle.get_model()
    model.eval()
    tokenizer = bundle.get_tokenizer()
    aligner = bundle.get_aligner()
    uroman = Uroman()

    print("  Loading audio...")
    waveform, sample_rate = torchaudio.load(audio_path)
    if waveform.shape[0] > 1:
        waveform = waveform.mean(dim=0, keepdim=True)
    if sample_rate != bundle.sample_rate:
        waveform = torchaudio.functional.resample(waveform, sample_rate, bundle.sample_rate)

    time_offset = 0.0
    if header_end_time and header_end_time > 0:
        skip_samples = int(header_end_time * bundle.sample_rate)
        waveform = waveform[:, skip_samples:]
        time_offset = header_end_time
        print(f"  Skipping {header_end_time:.2f}s audio header")

    romanized = uroman.romanize_string(ref_text)
    orig_words = ref_text.split()
    rom_words = romanized.split()

    dict_keys = set(tokenizer.dictionary.keys())
    clean_rom_words = []
    for w in rom_words:
        cleaned = "".join(c for c in w if c in dict_keys)
        clean_rom_words.append(cleaned if cleaned else "a")

    tokens = tokenizer(clean_rom_words)

    blank_idx = 0
    for i, token_list in enumerate(tokens):
        tokens[i] = [t if t != blank_idx else 1 for t in token_list]

    MAX_CHUNK = 4_800_000
    OVERLAP = 8_000
    total_samples = waveform.shape[1]

    if total_samples <= MAX_CHUNK:
        with torch.no_grad():
            emission, _ = model(waveform)
    else:
        emissions = []
        offset = 0
        chunk_idx = 0
        while offset < total_samples:
            end = min(offset + MAX_CHUNK, total_samples)
            chunk = waveform[:, offset:end]
            with torch.no_grad():
                chunk_emission, _ = model(chunk)
            if chunk_idx == 0:
                emissions.append(chunk_emission)
            else:
                overlap_samples = min(OVERLAP, end - offset)
                overlap_ratio = overlap_samples / (end - offset)
                overlap_frames = int(chunk_emission.shape[1] * overlap_ratio)
                emissions.append(chunk_emission[:, overlap_frames:, :])
            if end >= total_samples:
                break
            offset = end - OVERLAP
            chunk_idx += 1
        emission = torch.cat(emissions, dim=1)

    print(f"  Aligning {len(orig_words)} words against {emission.shape[1]} frames...")
    token_spans = aligner(emission[0], tokens)
    ratio = waveform.shape[1] / emission.shape[1] / bundle.sample_rate

    results = []
    for word_i, word_spans in enumerate(token_spans):
        orig_word = orig_words[word_i] if word_i < len(orig_words) else "?"
        if not word_spans:
            results.append({"text": orig_word, "start": 0.0, "end": 0.0, "score": 0.0})
            continue
        start_sec = word_spans[0].start * ratio + time_offset
        end_sec = word_spans[-1].end * ratio + time_offset
        score = sum(s.score for s in word_spans) / len(word_spans)
        results.append({
            "text": orig_word,
            "start": round(start_sec, 3),
            "end": round(end_sec, 3),
            "score": round(score, 3),
        })

    return results


def main():
    parser = argparse.ArgumentParser(description="Step 2b: MMS forced alignment")
    parser.add_argument("--book", required=True, help="Book directory (e.g. books/PRB)")
    parser.add_argument("--locale", default="eng", help="Locale code")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    timing_dir = os.path.join(args.book, "timing")
    os.makedirs(timing_dir, exist_ok=True)
    out_path = os.path.join(timing_dir, f"{args.locale}_mms_raw.json")

    if os.path.exists(out_path) and not args.force:
        print(f"Already exists: {out_path} (use --force to re-run)")
        return

    text_path = os.path.join(timing_dir, f"{args.locale}.txt")
    if not os.path.exists(text_path):
        print(f"ERROR: Text file not found: {text_path}")
        print(f"Run prepare_alignment_input.py first.")
        sys.exit(1)

    audio_path = find_audio(args.book, args.locale)
    if not audio_path:
        print(f"ERROR: No audio found in {args.book}/source/audio/")
        sys.exit(1)

    segments = load_segments(text_path)
    ref_text_flat = " ".join(segments)
    print(f"Loaded {len(segments)} segments ({len(ref_text_flat.split())} words)")

    # Use Whisper output for header detection if available
    whisper_path = os.path.join(timing_dir, f"{args.locale}_whisper_raw.json")
    header_end = None
    if os.path.exists(whisper_path):
        with open(whisper_path) as f:
            whisper_words = json.load(f)["words"]
        header_end, header_text = detect_audio_header(whisper_words, segments)
        if header_end:
            print(f"  Header detected via Whisper: {header_end:.2f}s — \"{header_text}\"")
    else:
        print(f"  WARNING: No Whisper data found — run step2a_whisper.py first for header detection")

    print(f"Running MMS-FA on {audio_path}...")
    mms_words = run_mms_alignment(audio_path, ref_text_flat, header_end)

    with open(out_path, "w") as f:
        json.dump({
            "words": mms_words,
            "word_count": len(mms_words),
            "header_skipped": header_end,
        }, f, indent=2, ensure_ascii=False)

    avg_score = sum(w.get("score", 0) for w in mms_words) / len(mms_words)
    print(f"MMS-FA: {len(mms_words)} words, avg score={avg_score:.3f}")
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()
