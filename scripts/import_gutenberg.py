#!/usr/bin/env python3
"""
Import a Project Gutenberg illustrated HTML ebook into the source format.

Parses the Gutenberg HTML, extracts text paragraphs and image placements
in reading order, and writes a source .md file ready for the alignment
pipeline.

NOTE: Gutenberg HTML has no formal schema — formatting varies by era,
producer, and tooling. This script handles the common post-2004 patterns
(div.fig > img for illustrations, <p> for text) but may need manual
review or adjustment for books with unusual markup.

Usage:
    # From a URL:
    python scripts/import_gutenberg.py \\
        --url "https://www.gutenberg.org/files/14838/14838-h/14838-h.htm" \\
        --book books/PRB --locale eng

    # From a local file:
    python scripts/import_gutenberg.py \\
        --file /path/to/14838-h.htm \\
        --book books/PRB --locale eng

Produces:
    books/{BOOK_ID}/source/text/{locale}.md
"""

import argparse
import os
import re
import sys
import urllib.request
from html.parser import HTMLParser


class GutenbergParser(HTMLParser):
    """Extract text paragraphs and image placements from Gutenberg HTML."""

    def __init__(self):
        super().__init__()
        self.blocks = []
        self.in_body = False
        self.in_p = False
        self.in_heading = False
        self.skip = False
        self.current_text = []
        self.tag_stack = []

    def handle_starttag(self, tag, attrs):
        attr_dict = dict(attrs)

        if tag == "img":
            src = attr_dict.get("src", "")
            filename = os.path.basename(src)
            if filename and not filename.startswith("__"):
                self.blocks.append({"type": "image", "file": filename})
            return

        if tag == "p":
            self.in_p = True
            self.current_text = []

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.in_heading = True
            self.current_text = []

        if tag in ("style", "script"):
            self.skip = True

        self.tag_stack.append(tag)

    def handle_endtag(self, tag):
        if tag == "p" and self.in_p:
            self.in_p = False
            text = self._flush_text()
            if text:
                self.blocks.append({"type": "text", "text": text})

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self.in_heading:
            self.in_heading = False
            text = self._flush_text()
            if text:
                self.blocks.append({"type": "heading", "text": text})

        if tag in ("style", "script"):
            self.skip = False

        if self.tag_stack and self.tag_stack[-1] == tag:
            self.tag_stack.pop()

    def handle_data(self, data):
        if self.skip:
            return
        if self.in_p or self.in_heading:
            self.current_text.append(data)

    def handle_entityref(self, name):
        entities = {
            "mdash": "\u2014", "ndash": "\u2013", "lsquo": "\u2018",
            "rsquo": "\u2019", "ldquo": "\u201C", "rdquo": "\u201D",
            "amp": "&", "lt": "<", "gt": ">", "nbsp": " ",
            "hellip": "\u2026", "eacute": "\u00E9", "egrave": "\u00E8",
        }
        char = entities.get(name, f"&{name};")
        if self.in_p or self.in_heading:
            self.current_text.append(char)

    def handle_charref(self, name):
        try:
            if name.startswith("x"):
                char = chr(int(name[1:], 16))
            else:
                char = chr(int(name))
        except ValueError:
            char = f"&#{name};"
        if self.in_p or self.in_heading:
            self.current_text.append(char)

    def _flush_text(self):
        raw = "".join(self.current_text)
        text = re.sub(r'\s+', ' ', raw).strip()
        self.current_text = []
        return text


def extract_body(html):
    """Extract content between Gutenberg START/END markers."""
    start_match = re.search(
        r'\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK[^*]*\*\*\*',
        html, re.IGNORECASE
    )
    end_match = re.search(
        r'\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK[^*]*\*\*\*',
        html, re.IGNORECASE
    )

    if start_match and end_match:
        return html[start_match.end():end_match.start()]
    elif start_match:
        return html[start_match.end():]
    return html


def blocks_to_md(blocks):
    """Convert parsed blocks to source .md format."""
    lines = []
    prev_type = None

    for block in blocks:
        if block["type"] == "image":
            if prev_type is not None:
                lines.append("")
            lines.append(f"![{block['file']}]")
            prev_type = "image"

        elif block["type"] == "text":
            text = block["text"]
            if not text:
                continue
            if prev_type is not None:
                lines.append("")
            lines.append(text)
            prev_type = "text"

    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(
        description="Import a Gutenberg illustrated HTML ebook into source .md format"
    )
    parser.add_argument("--url", help="URL of the Gutenberg HTML file")
    parser.add_argument("--file", help="Path to a local Gutenberg HTML file")
    parser.add_argument("--book", required=True, help="Book directory (e.g. books/PRB)")
    parser.add_argument("--locale", default="eng", help="Locale code (default: eng)")
    parser.add_argument("--keep-headings", action="store_true",
                        help="Include chapter headings as text paragraphs")
    args = parser.parse_args()

    if not args.url and not args.file:
        print("ERROR: Provide --url or --file")
        sys.exit(1)

    if args.url:
        print(f"Downloading: {args.url}")
        req = urllib.request.Request(args.url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req) as resp:
            html = resp.read().decode("utf-8", errors="replace")
    else:
        with open(args.file, encoding="utf-8", errors="replace") as f:
            html = f.read()

    print("Extracting content between Gutenberg markers...")
    body = extract_body(html)

    print("Parsing HTML...")
    gp = GutenbergParser()
    gp.feed(body)

    # Filter to text + image blocks only (skip headings unless requested)
    blocks = []
    for b in gp.blocks:
        if b["type"] == "text":
            blocks.append(b)
        elif b["type"] == "image":
            blocks.append(b)
        elif b["type"] == "heading" and args.keep_headings:
            blocks.append({"type": "text", "text": b["text"]})

    # Merge consecutive text paragraphs when the first ends with an em-dash
    # (Gutenberg sometimes splits a sentence across <p> tags for visual layout)
    merged = []
    for b in blocks:
        if (b["type"] == "text" and merged and merged[-1]["type"] == "text"
                and merged[-1]["text"].endswith("\u2014")):
            merged[-1] = {"type": "text",
                          "text": merged[-1]["text"] + b["text"]}
        else:
            merged.append(b)
    blocks = merged

    text_count = sum(1 for b in blocks if b["type"] == "text")
    image_count = sum(1 for b in blocks if b["type"] == "image")
    print(f"Found {text_count} paragraphs, {image_count} images")

    md_content = blocks_to_md(blocks)

    out_dir = os.path.join(args.book, "source", "text")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{args.locale}.md")

    with open(out_path, "w") as f:
        f.write(md_content)
    print(f"Wrote {out_path}")
    print(f"\nReview the output — Gutenberg HTML varies and may need manual cleanup.")


if __name__ == "__main__":
    main()
