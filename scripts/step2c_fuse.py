#!/usr/bin/env python3
"""
Step 2c: Fuse Whisper + MMS alignment into final timing.

Reads cached outputs from step2a (Whisper) and step2b (MMS), fuses them
with MMS as primary and Whisper as fallback, and writes final segment-level
and word-level timing files.

Works with either source alone if only one is available.

Usage:
    python scripts/step2c_fuse.py \\
        --text timing/PRB/eng.txt \\
        --out-dir timing/PRB
"""

import argparse
import json
import os
import re
import sys
from difflib import SequenceMatcher

MMS_FALLBACK_THRESHOLD = 0.3


# ─── Shared helpers ───────────────────────────────────────────────────────

def normalize(text):
    text = text.lower()
    text = re.sub(r'[^\w\s]', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def load_segments(txt_path):
    with open(txt_path) as f:
        return [line.strip() for line in f if line.strip()]


# ─── Anchor-based Whisper→segment alignment ───────────────────────────────

def _find_anchor(ref_words, whisper_words, wi_start, window=200):
    if not ref_words:
        return None
    anchor_len = min(3, len(ref_words))
    best_pos = None
    best_score = 0
    end = min(wi_start + window, len(whisper_words))

    for wi in range(wi_start, end):
        score = 0
        for j in range(min(anchor_len, len(ref_words))):
            if wi + j >= len(whisper_words):
                break
            w_norm = normalize(whisper_words[wi + j]["text"])
            r_norm = ref_words[j]
            if w_norm == r_norm or (len(w_norm) > 2 and len(r_norm) > 2 and
                                     SequenceMatcher(None, w_norm, r_norm).ratio() >= 0.6):
                score += 1
        if score > best_score:
            best_score = score
            best_pos = wi
        if score >= anchor_len:
            return wi
    return best_pos if best_score >= 2 else None


def align_whisper_to_segments(ref_segments, whisper_words):
    ref_word_lists = [normalize(seg).split() for seg in ref_segments]
    segment_timings = []
    word_timings = []
    wi = 0

    for ref_words in ref_word_lists:
        if not ref_words:
            segment_timings.append(None)
            word_timings.append(None)
            continue

        anchor = _find_anchor(ref_words, whisper_words, wi)
        if anchor is None:
            segment_timings.append(None)
            word_timings.append(None)
            continue

        seg_start = whisper_words[anchor]["start"]
        seg_word_starts = []
        matched = 0
        target = len(ref_words)
        scan = anchor
        skips = 0

        while matched < target and scan < len(whisper_words) and skips <= 5:
            w_norm = normalize(whisper_words[scan]["text"])
            if not w_norm:
                scan += 1
                continue
            r_norm = ref_words[matched]
            if w_norm == r_norm or SequenceMatcher(None, w_norm, r_norm).ratio() >= 0.6:
                seg_word_starts.append(whisper_words[scan]["start"])
                matched += 1
                scan += 1
                skips = 0
            else:
                scan += 1
                skips += 1

        if matched < target:
            last_time = seg_word_starts[-1] if seg_word_starts else seg_start
            for _ in range(target - matched):
                last_time += 0.3
                seg_word_starts.append(round(last_time, 3))

        segment_timings.append(round(seg_start, 3))
        word_timings.append([round(t, 3) for t in seg_word_starts])
        wi = scan

    return segment_timings, word_timings


# ─── MMS→segment mapping (by word count) ─────────────────────────────────

def map_mms_to_segments(ref_segments, mms_words):
    segment_timings = []
    word_timings = []
    word_idx = 0

    for seg in ref_segments:
        word_count = len(normalize(seg).split())
        seg_mms = mms_words[word_idx:word_idx + word_count]

        seg_start = None
        seg_word_starts = []
        for w in seg_mms:
            if w["start"] is not None:
                if seg_start is None:
                    seg_start = w["start"]
                seg_word_starts.append(round(w["start"], 3))
            else:
                seg_word_starts.append(None)

        segment_timings.append(round(seg_start, 3) if seg_start is not None else None)
        word_timings.append(seg_word_starts if seg_word_starts else None)
        word_idx += word_count

    return segment_timings, word_timings


# ─── Per-word fusion ──────────────────────────────────────────────────────

def fuse_timings(ref_segments, mms_seg_t, mms_word_t, mms_words,
                 whisper_seg_t, whisper_word_t):
    fused_seg_t = []
    fused_word_t = []
    stats = {"mms": 0, "whisper": 0, "interpolated": 0}

    word_idx = 0
    for si, seg in enumerate(ref_segments):
        seg_word_count = len(normalize(seg).split())
        seg_mms = mms_words[word_idx:word_idx + seg_word_count] if mms_words else []

        mms_t = mms_seg_t[si] if si < len(mms_seg_t) else None
        wh_t = whisper_seg_t[si] if si < len(whisper_seg_t) else None
        mms_wt = mms_word_t[si] if si < len(mms_word_t) else None
        wh_wt = whisper_word_t[si] if si < len(whisper_word_t) else None

        if mms_t is not None and wh_t is not None:
            avg_score = 0.0
            if seg_mms:
                scores = [w.get("score", 0) for w in seg_mms if w.get("score")]
                avg_score = sum(scores) / len(scores) if scores else 0

            if avg_score >= MMS_FALLBACK_THRESHOLD:
                fused_seg_t.append(mms_t)
                fused_word_t.append(_fuse_word_lists(seg_mms, mms_wt, wh_wt))
                stats["mms"] += 1
            else:
                fused_seg_t.append(wh_t)
                fused_word_t.append(wh_wt)
                stats["whisper"] += 1
        elif mms_t is not None:
            fused_seg_t.append(mms_t)
            fused_word_t.append(mms_wt)
            stats["mms"] += 1
        elif wh_t is not None:
            fused_seg_t.append(wh_t)
            fused_word_t.append(wh_wt)
            stats["whisper"] += 1
        else:
            fused_seg_t.append(None)
            fused_word_t.append(None)
            stats["interpolated"] += 1

        word_idx += seg_word_count

    _interpolate_gaps(fused_seg_t)
    return fused_seg_t, fused_word_t, stats


def _fuse_word_lists(seg_mms, mms_wt, wh_wt):
    if not mms_wt:
        return wh_wt
    result = list(mms_wt)
    if not wh_wt or len(wh_wt) != len(mms_wt):
        return result
    for i, mms_w in enumerate(seg_mms):
        if i >= len(result):
            break
        if mms_w.get("score", 1.0) < MMS_FALLBACK_THRESHOLD and wh_wt[i] is not None:
            result[i] = wh_wt[i]
    return result


def _interpolate_gaps(timings):
    n = len(timings)
    i = 0
    while i < n:
        if timings[i] is None:
            start_i = i
            while i < n and timings[i] is None:
                i += 1
            prev_t = timings[start_i - 1] if start_i > 0 else 0.0
            next_t = timings[i] if i < n else prev_t + 5.0
            gap_count = i - start_i
            for j in range(gap_count):
                frac = (j + 1) / (gap_count + 1)
                timings[start_i + j] = round(prev_t + frac * (next_t - prev_t), 3)
        else:
            i += 1


# ─── Main ─────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Step 2c: Fuse Whisper + MMS into final timing")
    parser.add_argument("--book", required=True, help="Book directory (e.g. books/PRB)")
    parser.add_argument("--locale", default="eng", help="Locale prefix")
    args = parser.parse_args()

    timing_dir = os.path.join(args.book, "timing")
    text_path = os.path.join(timing_dir, f"{args.locale}.txt")

    segments = load_segments(text_path)
    print(f"Loaded {len(segments)} text segments")

    whisper_path = os.path.join(timing_dir, f"{args.locale}_whisper_raw.json")
    mms_path = os.path.join(timing_dir, f"{args.locale}_mms_raw.json")

    whisper_words = None
    if os.path.exists(whisper_path):
        with open(whisper_path) as f:
            whisper_words = json.load(f)["words"]
        print(f"Loaded Whisper: {len(whisper_words)} words from {whisper_path}")

    mms_words = None
    if os.path.exists(mms_path):
        with open(mms_path) as f:
            mms_words = json.load(f)["words"]
        avg_score = sum(w.get("score", 0) for w in mms_words) / len(mms_words)
        print(f"Loaded MMS: {len(mms_words)} words (avg score={avg_score:.3f}) from {mms_path}")

    if not whisper_words and not mms_words:
        print("ERROR: No alignment data found. Run step2a_whisper.py and/or step2b_mms.py first.")
        sys.exit(1)

    # Align each source to segments
    whisper_seg_t, whisper_word_t = [], []
    if whisper_words:
        whisper_seg_t, whisper_word_t = align_whisper_to_segments(segments, whisper_words)

    mms_seg_t, mms_word_t = [], []
    if mms_words:
        mms_seg_t, mms_word_t = map_mms_to_segments(segments, mms_words)

    # Fuse or use single source
    if mms_words and whisper_words:
        print("\nFusing MMS (primary) + Whisper (fallback)...")
        seg_timings, word_timings, stats = fuse_timings(
            segments, mms_seg_t, mms_word_t, mms_words,
            whisper_seg_t, whisper_word_t,
        )
        print(f"  Result: {stats['mms']} from MMS, {stats['whisper']} from Whisper, "
              f"{stats['interpolated']} interpolated")
    elif mms_words:
        print("\nUsing MMS-FA only")
        seg_timings, word_timings = mms_seg_t, mms_word_t
        _interpolate_gaps(seg_timings)
    else:
        print("\nUsing Whisper only")
        seg_timings, word_timings = whisper_seg_t, whisper_word_t
        _interpolate_gaps(seg_timings)

    # Write output
    timing_path = os.path.join(timing_dir, f"{args.locale}_timing.json")
    words_path = os.path.join(timing_dir, f"{args.locale}_words.json")

    with open(timing_path, "w") as f:
        json.dump(seg_timings, f, indent=2)
    with open(words_path, "w") as f:
        json.dump(word_timings, f, indent=2)

    print(f"\nWrote {timing_path}")
    print(f"Wrote {words_path}")

    # Summary with cross-source comparison
    print(f"\nAlignment summary:")
    for i, (seg, t) in enumerate(zip(segments, seg_timings)):
        src = ""
        if mms_words and whisper_words:
            m = mms_seg_t[i] if i < len(mms_seg_t) else None
            w = whisper_seg_t[i] if i < len(whisper_seg_t) else None
            if m is not None and w is not None:
                diff = abs(m - w)
                flag = " ***" if diff > 2.0 else ""
                src = f" [MMS={m:.1f} Wh={w:.1f} Δ={diff:.1f}s{flag}]"
            elif m is not None:
                src = f" [MMS only]"
            elif w is not None:
                src = f" [Wh only]"
        status = f"{t:7.2f}s" if t is not None else "   None"
        print(f"  [{i+1:2d}] {status}{src}  {seg[:55]}...")


if __name__ == "__main__":
    main()
