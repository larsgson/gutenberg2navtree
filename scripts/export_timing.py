#!/usr/bin/env python3
"""
Step 3: Export alignment results to per-page timing files.

Reads the fused timing data and the template page structure, then exports
timing files that map 1:1 to the p{N} text segments on each page.

Usage:
    python scripts/export_timing.py --book books/PRB --locale eng

Produces:
    books/{BOOK_ID}/timing/export/_book.toml
    books/{BOOK_ID}/timing/export/{cat}/{page}.json       — segment timing
    books/{BOOK_ID}/timing/export/{cat}/{page}_words.json  — word timing
"""

import argparse
import json
import os
import re
import sys

try:
    import tomllib
except ImportError:
    try:
        import tomli as tomllib
    except ImportError:
        print("Python 3.11+ required (for tomllib), or install tomli: pip install tomli")
        sys.exit(1)


def load_json(path):
    with open(path) as f:
        return json.load(f)


def collect_text_keys_per_page(template_dir):
    """Return {cat: {story_id: [text_keys]}} for p{N} text keys only."""
    pages = {}
    category_dirs = sorted(
        d for d in os.listdir(template_dir)
        if os.path.isdir(os.path.join(template_dir, d)) and d != "locales"
    )

    for cat_dir in category_dirs:
        cat_path = os.path.join(template_dir, cat_dir)
        md_files = sorted(f for f in os.listdir(cat_path) if f.endswith(".md"))
        cat_pages = {}

        for md_file in md_files:
            story_id = os.path.splitext(md_file)[0]
            md_path = os.path.join(cat_path, md_file)
            with open(md_path) as f:
                content = f.read()

            keys = []
            for match in re.finditer(r'\[\[t:([^\]]+)\]\]', content):
                key = match.group(1)
                last = key.split(".")[-1]
                if last not in ("title", "description", "longTitle"):
                    keys.append(key)
            cat_pages[story_id] = keys

        pages[cat_dir] = cat_pages

    return pages


def main():
    parser = argparse.ArgumentParser(description="Export timing to per-page files")
    parser.add_argument("--book", required=True, help="Book directory (e.g. books/PRB)")
    parser.add_argument("--locale", default="eng", help="Locale code")
    parser.add_argument("--book-id", help="Book ID for _book.toml (default: dir name)")
    parser.add_argument("--title", help="Book title for _book.toml")
    args = parser.parse_args()

    timing_dir = os.path.join(args.book, "timing")
    template_dir = os.path.join(args.book, "template")
    out_dir = os.path.join(timing_dir, "export")
    os.makedirs(out_dir, exist_ok=True)

    segments_path = os.path.join(timing_dir, f"{args.locale}_segments.json")
    timing_path = os.path.join(timing_dir, f"{args.locale}_timing.json")
    words_path = os.path.join(timing_dir, f"{args.locale}_words.json")

    segments = load_json(segments_path)
    seg_timings = load_json(timing_path)
    word_timings = load_json(words_path)

    text_keys_per_page = collect_text_keys_per_page(template_dir)

    seg_by_key = {}
    for i, seg in enumerate(segments):
        key = seg.get("key")
        if key:
            seg_by_key[key] = {
                "index": i,
                "timing": seg_timings[i] if i < len(seg_timings) else None,
                "words": word_timings[i] if i < len(word_timings) else None,
            }

    # If segments don't have keys (source-based flow), map by index
    use_index = not any(seg.get("key") for seg in segments)

    for cat_id, cat_pages in text_keys_per_page.items():
        cat_out = os.path.join(out_dir, cat_id)
        os.makedirs(cat_out, exist_ok=True)

        if use_index:
            seg_idx = 0

        for story_id, story_keys in cat_pages.items():
            section_timing = []
            section_words = []

            if use_index:
                for _ in story_keys:
                    if seg_idx < len(seg_timings):
                        section_timing.append(seg_timings[seg_idx])
                        section_words.append(word_timings[seg_idx] if seg_idx < len(word_timings) else None)
                    else:
                        section_timing.append(None)
                        section_words.append(None)
                    seg_idx += 1
            else:
                for key in story_keys:
                    info = seg_by_key.get(key)
                    if info:
                        section_timing.append(info["timing"])
                        section_words.append(info["words"])
                    else:
                        section_timing.append(None)
                        section_words.append(None)

            timing_out = os.path.join(cat_out, f"{story_id}.json")
            with open(timing_out, "w") as f:
                json.dump(section_timing, f)

            words_out = os.path.join(cat_out, f"{story_id}_words.json")
            with open(words_out, "w") as f:
                json.dump(section_words, f)

    book_id = args.book_id or os.path.basename(os.path.normpath(args.book))
    locale_path = os.path.join(template_dir, "locales", f"{args.locale}.toml")
    title = args.title
    if not title:
        try:
            with open(locale_path, "rb") as f:
                locale_data = tomllib.load(f)
            title = locale_data.get("title", book_id)
        except Exception:
            title = book_id

    book_toml = os.path.join(out_dir, "_book.toml")
    with open(book_toml, "w") as f:
        f.write(f'canonical_id = "{book_id.lower()}"\n')
        f.write(f'language = "{args.locale}"\n')
        f.write(f'distinct_id = "{book_id}"\n')
        f.write(f'title = "{title}"\n')
        f.write('is_original = true\n')
    print(f"Wrote {book_toml}")

    total_pages = sum(len(p) for p in text_keys_per_page.values())
    print(f"Exported timing for {total_pages} pages to {out_dir}")


if __name__ == "__main__":
    main()
