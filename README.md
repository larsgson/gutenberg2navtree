# Illustrated Book Reader

A format and toolchain for building illustrated book reading experiences with synchronized audio, text, and images.

Given a book's text, illustrations, and narration audio, this system produces page-by-page timing data that a client can use to highlight text as it's read aloud, display illustrations at the right moment, and let users navigate by page.

## Example: The Tale of Peter Rabbit

The repo uses *The Tale of Peter Rabbit* by Beatrix Potter (1902) as a complete working example. The source material (text and audio) is not checked in — fetch it with:

```bash
python scripts/fetch_prb.py
```

This downloads the text from Project Gutenberg and the audio from Internet Archive into `books/PRB/source/`. All source material is public domain.

| Asset | Source |
|---|---|
| Text | [Project Gutenberg eBook #14838](https://www.gutenberg.org/ebooks/14838) |
| Illustrations (26) | [Project Gutenberg](https://www.gutenberg.org/ebooks/14838) / [Internet Archive](https://archive.org/details/taleofpeterrabbipott) |
| Audio (dramatic cast) | [LibriVox via Internet Archive](https://archive.org/details/beatrixpotterstories_1705_librivox) |

## Book layout

Each book lives under `books/{BOOK_ID}/` with a short uppercase ID (e.g. `PRB` for Peter Rabbit).

```
books/{BOOK_ID}/
    source/
        text/{locale}.md        # Source text with image placement markers
        audio/{locale}.mp3      # Narration audio
    template/                   # Derived: page structure, locale text, metadata
    timing/                     # Generated: alignment data + final export
        export/                 # Per-page timing files for client consumption
```

### Source text format

The source of truth is `source/text/{locale}.md` — a markdown file with the book's full text and image placement:

```markdown
Once upon a time there were four little Rabbits, and their
names were—Flopsy, Mopsy, Cotton-tail, and Peter.

![peter08.jpg]

They lived with their Mother in a sand-bank, underneath the
root of a very big fir-tree.

![peter11.jpg]

'Now my dears,' said old Mrs. Rabbit one morning...
```

Rules:
- Each text paragraph is one or more lines, separated by blank lines
- `![filename]` on its own line marks an image placement
- Text paragraphs are the spoken content (matched to audio)
- Images are display-only (no audio timing)
- Reading order is top to bottom, as the book flows

### Source audio

Place the narration audio as `source/audio/{locale}.mp3` (or `.wav`, `.m4a`, `.ogg`). The audio may contain a header (title announcement, narrator credits) — the pipeline detects and skips it automatically.

## Alignment pipeline

The pipeline produces word-level and paragraph-level timing data by aligning the known text against the audio using two independent methods, then fusing them.

### Requirements

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install mlx-whisper                # Whisper transcription (Apple Silicon)
pip install torch torchaudio uroman    # MMS forced alignment
```

On non-Apple-Silicon machines, use `pip install openai-whisper` instead of `mlx-whisper`.

### Running the pipeline

All-in-one:

```bash
./scripts/align_book.sh books/PRB eng
```

Or step by step:

```bash
# Step 1: Parse source .md, extract text segments, verify audio
python scripts/prepare_alignment_input.py --book books/PRB --locale eng

# Step 2a: Whisper transcription (word-level timestamps)
python scripts/step2a_whisper.py --book books/PRB --locale eng

# Step 2b: MMS forced alignment (known text against audio)
#          Requires step 2a first (uses Whisper data for header detection)
python scripts/step2b_mms.py --book books/PRB --locale eng

# Step 2c: Fuse Whisper + MMS into final timing
python scripts/step2c_fuse.py --book books/PRB --locale eng

# Step 3: Export to per-page timing files
python scripts/export_timing.py --book books/PRB --locale eng
```

Each step caches its output and skips if already done. Pass `--force` to regenerate.

### How alignment works

- **Whisper** transcribes the audio freely and produces word timestamps. Used for header detection (finding where the story text begins) and as a fallback source.
- **MMS-FA** (Meta's forced alignment) aligns the known reference text directly against the audio waveform. More accurate timing since it matches expected words rather than transcribing.
- **Header detection** uses Whisper's transcript to find where the first paragraph's words begin as a consecutive match. Everything before that point (title, credits, cast list) is skipped for MMS.
- **Fusion** uses MMS as primary and Whisper as fallback for low-confidence segments. Both sources typically agree within 0.5 seconds.

Step 2a must run before step 2b (MMS uses Whisper output for header detection). Step 2c reads both cached outputs.

## Output format

### Timing files

Exported to `books/{BOOK_ID}/timing/export/{cat}/{page}.json`:

```json
[100.301, 109.162]
```

A JSON array of start timestamps (seconds) — one per spoken paragraph on that page. Index 0 is the first `p{N}` text block, index 1 is the second, etc. No null values.

### Word-level timing

Exported to `books/{BOOK_ID}/timing/export/{cat}/{page}_words.json`:

```json
[
  [100.3, 100.5, 100.9, 101.1, ...],
  [109.2, 109.4, 109.5, ...]
]
```

Array of arrays — one sub-array per paragraph, containing per-word start timestamps matching the words of that paragraph in order.

### Book metadata

`books/{BOOK_ID}/timing/export/_book.toml`:

```toml
canonical_id = "prb"
language = "eng"
distinct_id = "PRB"
title = "The Tale of Peter Rabbit"
is_original = true
```

## Adding a new book

1. Choose a short uppercase ID (e.g. `ALW` for Alice in Wonderland)
2. Create the source files:
   ```
   books/ALW/source/text/eng.md    # Text + image markers
   books/ALW/source/audio/eng.mp3  # Narration audio
   ```
3. Create the template (page structure, locale, metadata) in `books/ALW/template/`
4. Run the pipeline: `./scripts/align_book.sh books/ALW eng`

### Importing from Project Gutenberg

For illustrated books available on Project Gutenberg, a helper script can generate the source `.md` file from the Gutenberg HTML:

```bash
python scripts/import_gutenberg.py \
    --url "https://www.gutenberg.org/files/11/11-h/11-h.htm" \
    --book books/ALW --locale eng
```

**Use with caution.** Gutenberg HTML has no formal schema — formatting varies by era, producer, and tooling. The script handles the common post-2004 patterns (`<div class="fig">` + `<img>` for illustrations, `<p>` for text) but the output should be reviewed and may need manual cleanup. Title pages, decorative images, and unusual paragraph splits may require editing before running the alignment pipeline.

If the audio is hosted online, the prepare step can download it:

```bash
python scripts/prepare_alignment_input.py --book books/ALW --locale eng \
    --audio-url "https://archive.org/download/.../audio.mp3"
```

## Documentation

See [docs/template-format.md](docs/template-format.md) for the full template format specification and client implementation guide.

## Legal

The Peter Rabbit example uses exclusively public domain material (US). The Peter Rabbit character name carries a trademark in some commercial contexts. This project is for non-commercial format demonstration only. See [books/PRB/template/ATTRIBUTION.md](books/PRB/template/ATTRIBUTION.md) for full source attribution.
