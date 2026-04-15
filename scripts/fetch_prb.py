#!/usr/bin/env python3
"""
Fetch the source material for The Tale of Peter Rabbit (PRB).

Downloads the text from Project Gutenberg and the audio from Internet Archive
into books/PRB/source/. The template and timing directories are generated
by the alignment pipeline (see scripts/align_book.sh).

Usage:
    python scripts/fetch_prb.py
    python scripts/fetch_prb.py --force   # re-download even if files exist
"""

import argparse
import os
import subprocess
import sys
import urllib.request

BOOK_DIR = os.path.join(os.path.dirname(__file__), "..", "books", "PRB")
GUTENBERG_URL = "https://www.gutenberg.org/files/14838/14838-h/14838-h.htm"
AUDIO_URL = ("https://archive.org/download/beatrixpotterstories_1705_librivox/"
             "collectionbeatrixpotter_01_potter_128kb.mp3")


def fetch_text(force=False):
    out_path = os.path.join(BOOK_DIR, "source", "text", "eng.md")
    if os.path.exists(out_path) and not force:
        print(f"Text already exists: {out_path}")
        return

    import_script = os.path.join(os.path.dirname(__file__), "import_gutenberg.py")
    subprocess.run(
        [sys.executable, import_script,
         "--url", GUTENBERG_URL,
         "--book", BOOK_DIR,
         "--locale", "eng"],
        check=True,
    )


def fetch_audio(force=False):
    out_dir = os.path.join(BOOK_DIR, "source", "audio")
    out_path = os.path.join(out_dir, "eng.mp3")
    if os.path.exists(out_path) and not force:
        print(f"Audio already exists: {out_path}")
        return

    os.makedirs(out_dir, exist_ok=True)
    print(f"Downloading audio: {AUDIO_URL}")
    req = urllib.request.Request(AUDIO_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req) as resp, open(out_path, "wb") as f:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            f.write(chunk)
    size_mb = os.path.getsize(out_path) / (1024 * 1024)
    print(f"Wrote {out_path} ({size_mb:.1f} MB)")


def main():
    parser = argparse.ArgumentParser(description="Fetch PRB source material")
    parser.add_argument("--force", action="store_true",
                        help="Re-download even if files exist")
    args = parser.parse_args()

    fetch_text(force=args.force)
    fetch_audio(force=args.force)
    print("\nDone. Run the alignment pipeline next:")
    print("  ./scripts/align_book.sh books/PRB eng")


if __name__ == "__main__":
    main()
