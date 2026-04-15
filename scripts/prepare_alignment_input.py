#!/usr/bin/env python3
"""
Step 1: Prepare alignment input — parse source .md and produce text-only
segments for the alignment pipeline.

Reads the source markdown file (text paragraphs + image markers) and
produces a plain-text file (one paragraph per line, images stripped)
for use by the alignment scripts.

Expected source layout:
    books/{BOOK_ID}/source/text/{locale}.md     — text + image markers
    books/{BOOK_ID}/source/audio/{locale}.mp3   — narration audio

Usage:
    python scripts/prepare_alignment_input.py --book books/PRB --locale eng

    # With audio download:
    python scripts/prepare_alignment_input.py --book books/PRB --locale eng \\
        --audio-url "https://archive.org/download/.../audio.mp3"

Produces:
    books/{BOOK_ID}/timing/{locale}.txt            — text only, one paragraph per line
    books/{BOOK_ID}/timing/{locale}_segments.json  — segment metadata
"""

import argparse
import json
import os
import re
import sys
import urllib.request


def parse_source_md(md_path):
    """Parse a source .md file into a list of content blocks.

    Returns list of dicts:
        {"type": "text", "text": "paragraph..."}
        {"type": "image", "file": "peter08.jpg"}
    """
    with open(md_path) as f:
        content = f.read()

    blocks = []
    current_para = []

    for line in content.split("\n"):
        stripped = line.strip()

        if re.match(r'^!\[.*\]$', stripped):
            # Flush pending paragraph
            if current_para:
                blocks.append({"type": "text", "text": " ".join(current_para)})
                current_para = []
            # Image marker: ![filename]
            filename = re.match(r'^\!\[(.+)\]$', stripped).group(1)
            blocks.append({"type": "image", "file": filename})
        elif stripped == "":
            # Blank line: flush paragraph
            if current_para:
                blocks.append({"type": "text", "text": " ".join(current_para)})
                current_para = []
        else:
            current_para.append(stripped)

    if current_para:
        blocks.append({"type": "text", "text": " ".join(current_para)})

    return blocks


def main():
    parser = argparse.ArgumentParser(description="Prepare alignment input from book source .md")
    parser.add_argument("--book", required=True, help="Path to book directory (e.g. books/PRB)")
    parser.add_argument("--locale", default="eng", help="Locale code (default: eng)")
    parser.add_argument("--audio-url", help="URL to download audio from (if not already local)")
    args = parser.parse_args()

    source_dir = os.path.join(args.book, "source")
    md_path = os.path.join(source_dir, "text", f"{args.locale}.md")
    audio_dir = os.path.join(source_dir, "audio")
    timing_dir = os.path.join(args.book, "timing")

    if not os.path.exists(md_path):
        print(f"ERROR: Source file not found: {md_path}")
        sys.exit(1)

    blocks = parse_source_md(md_path)
    text_blocks = [b for b in blocks if b["type"] == "text"]
    image_blocks = [b for b in blocks if b["type"] == "image"]
    print(f"Source: {len(text_blocks)} paragraphs, {len(image_blocks)} images from {md_path}")

    # Handle audio
    audio_path = None
    for ext in ("mp3", "wav", "m4a", "ogg"):
        candidate = os.path.join(audio_dir, f"{args.locale}.{ext}")
        if os.path.exists(candidate):
            audio_path = candidate
            break

    if audio_path:
        size_mb = os.path.getsize(audio_path) / (1024 * 1024)
        print(f"Audio: {audio_path} ({size_mb:.1f} MB)")
    elif args.audio_url:
        os.makedirs(audio_dir, exist_ok=True)
        ext = os.path.splitext(args.audio_url.split("?")[0])[1] or ".mp3"
        audio_path = os.path.join(audio_dir, f"{args.locale}{ext}")
        print(f"Downloading audio: {args.audio_url}")
        urllib.request.urlretrieve(args.audio_url, audio_path)
        size_mb = os.path.getsize(audio_path) / (1024 * 1024)
        print(f"Downloaded: {audio_path} ({size_mb:.1f} MB)")
    else:
        print(f"WARNING: No audio found in {audio_dir}/")
        print(f"  Place audio as {audio_dir}/{args.locale}.mp3")
        print(f"  Or provide --audio-url to download")

    # Write text-only file (for alignment scripts)
    os.makedirs(timing_dir, exist_ok=True)
    txt_path = os.path.join(timing_dir, f"{args.locale}.txt")
    with open(txt_path, "w") as f:
        for b in text_blocks:
            f.write(b["text"] + "\n")
    print(f"Wrote {len(text_blocks)} text segments to {txt_path}")

    # Write segment metadata
    segments = []
    for i, b in enumerate(text_blocks):
        segments.append({"index": i, "text": b["text"]})

    seg_path = os.path.join(timing_dir, f"{args.locale}_segments.json")
    with open(seg_path, "w") as f:
        json.dump(segments, f, indent=2, ensure_ascii=False)
    print(f"Wrote segment metadata to {seg_path}")

    # Write full block structure (for template generation)
    blocks_path = os.path.join(timing_dir, f"{args.locale}_blocks.json")
    with open(blocks_path, "w") as f:
        json.dump(blocks, f, indent=2, ensure_ascii=False)
    print(f"Wrote block structure to {blocks_path}")


if __name__ == "__main__":
    main()
