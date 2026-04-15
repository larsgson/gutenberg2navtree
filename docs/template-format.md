# Illustrated Book Template Format

This document describes the template format used to build an illustrated book reading experience with synchronized audio, text, and images. It covers the template structure, the timing data format, and how a client should consume both.

The first book using this format is *The Tale of Peter Rabbit* by Beatrix Potter (`books/PRB`).

---

## Project layout

```
books/{BOOK_ID}/
    source/
        text/{locale}.md       # Source text with image placement markers
        audio/{locale}.mp3     # Narration audio
    template/
        index.toml             # Collection metadata (image URLs, categories)
        {cat}/
            index.toml         # Category metadata (stories, audio URLs)
            01.md ... NN.md    # Story pages (content structure)
        locales/
            eng.toml           # Locale file (all text content)
        ATTRIBUTION.md         # Source attribution
        manifest.json          # File inventory
    timing/
        export/
            _book.toml         # Book metadata
            {cat}/
                01.json        # Segment-level timing per page
                01_words.json  # Word-level timing per page
```

---

## Template files

### Collection index: `index.toml`

Top-level metadata for the book. Defines where images are hosted and lists the categories (chapters/parts).

```toml
level = "collection"

[images]
base_url = "https://www.gutenberg.org/files/14838/14838-h/images"

[image]
filename = "peter04.jpg"        # Cover/title image

[[categories]]
id = "01"
image = "peter08.jpg"           # Category thumbnail
```

To resolve an image URL: `{base_url}/{filename}` — e.g. `https://www.gutenberg.org/files/14838/14838-h/images/peter08.jpg`.

### Category index: `{cat}/index.toml`

Lists all story pages within a category, with their thumbnail images and audio source URLs.

```toml
level = "category"
id = "01"
beg = 1
count = 14                      # Number of story pages

[image]
filename = "peter08.jpg"

[audio]
dramatic_url = "https://archive.org/download/.../collectionbeatrixpotter_01_potter_128kb.mp3"
dramatic_hq_url = "https://archive.org/download/.../collectionbeatrixpotter_01_potter.mp3"

[[stories]]
id = "01"
image = "peter08.jpg"

[[stories]]
id = "02"
image = "peter11.jpg"
# ... one entry per page
```

The `[audio]` section provides direct download URLs for the narration audio. A single audio file covers the entire story; the timing data (see below) maps pages and paragraphs to positions within this file.

### Story pages: `{cat}/NN.md`

Each `.md` file defines the content structure of one page. It contains three types of elements:

| Element | Syntax | Purpose |
|---|---|---|
| Heading | `## [[t:01.06.title]]` | Page title (resolved from locale) |
| Description | `[[t:01.06.description]]` | Page summary (resolved from locale) |
| Text | `[[t:01.06.p1]]` | Spoken narrative paragraph (resolved from locale) |
| Image | `![Image](peter27.jpg)` | Illustration (resolved via `base_url`) |

Example — page 06:

```markdown
## [[t:01.06.title]]

[[t:01.06.description]]

![Image](peter27.jpg)

[[t:01.06.p1]]

![Image](peter28.jpg)

[[t:01.06.p2]]
```

The `[[t:KEY]]` references are resolved against the locale file. The key's last segment determines its role:

| Last segment | Role | Has audio timing |
|---|---|---|
| `title` | Page title (heading) | No |
| `description` | Editorial summary | No |
| `p1`, `p2`, `p3` ... | Spoken narrative text | **Yes** |

**Only `p{N}` keys correspond to spoken audio.** Titles and descriptions are display-only metadata not present in the narration. The timing arrays (see below) map 1:1 to the `p{N}` keys in page order.

### Locale files: `locales/{iso}.toml`

Contains all text content for one language. Structured as nested TOML sections matching the key paths used in the `.md` files.

```toml
title = "The Tale of Peter Rabbit"
longTitle = "The Tale of Peter Rabbit by Beatrix Potter"
description = "A classic illustrated children's story..."

[01]
title = "The Tale of Peter Rabbit"

[01.06]
title = "Mr. McGregor!"
description = "Mr. McGregor spots Peter and chases him through the garden."
p1 = "Mr. McGregor was on his hands and knees planting out young cabbages, but he jumped up and ran after Peter, waving a rake and calling out, 'Stop thief!'"
p2 = "Peter was most dreadfully frightened; he rushed all over the garden, for he had forgotten the way back to the gate."
```

To resolve `[[t:01.06.p1]]`: navigate TOML sections `01` → `06` → key `p1`.

---

## Timing data

Timing files live in `books/{BOOK_ID}/timing/export/` and provide audio synchronization data for the narration. They sit alongside a `_book.toml` metadata file.

### Book metadata: `_book.toml`

```toml
canonical_id = "prb"
language = "eng"
distinct_id = "PRB"
title = "The Tale of Peter Rabbit"
is_original = true
```

### Segment-level timing: `{cat}/{page}.json`

A JSON array of start timestamps (in seconds) — one entry per `p{N}` text segment on that page.

Example — page 06 has two spoken paragraphs (`p1`, `p2`):

```json
[100.301, 109.162]
```

| Index | Locale key | Starts at |
|---|---|---|
| 0 | `01.06.p1` | 100.3s |
| 1 | `01.06.p2` | 109.2s |

Example — page 09 has three spoken paragraphs:

```json
[152.902, 160.623, 170.003]
```

The array length always equals the number of `p{N}` keys on that page. There are no null values.

### Word-level timing: `{cat}/{page}_words.json`

A JSON array of arrays — one sub-array per `p{N}` segment, containing word start timestamps.

Example — page 01 (`p1` has 17 words, `p2` has 16 words):

```json
[
  [31.46, 31.6, 31.88, 32.0, 32.56, 32.7, 32.9, 33.22, 33.54, 34.14, 34.24, 34.46, 35.24, 36.24, 36.96, 37.68, 37.9],
  [39.06, 39.18, 39.44, 39.56, 39.76, 40.0, 40.12, 40.22, 41.02, 41.46, 41.6, 41.86, 41.98, 42.08, 42.38, 42.62]
]
```

Each sub-array's timestamps correspond to the words of that paragraph in order. To highlight word N of paragraph M: use `words[M][N]` as the start time and `words[M][N+1]` (or the segment end) as the end time.

---

## Client implementation guide

### Loading a book

1. **Parse `index.toml`** — get `base_url` for images and the list of categories.
2. **Parse `{cat}/index.toml`** — get the story list, audio URLs, and thumbnail images.
3. **Parse `locales/{iso}.toml`** — load all text content for the chosen language.
4. **For each page** — parse the `.md` file to get the content block sequence. Resolve `[[t:KEY]]` references against the locale data and `![Image](file)` references against the image `base_url`.

### Playing audio with page sync

1. **Load audio** from the URL in `{cat}/index.toml` `[audio]`.
2. **Load timing** from `books/{BOOK_ID}/timing/export/{cat}/{page}.json`.
3. The timing array maps 1:1 to the `p{N}` segments on that page.
4. **To navigate to a page**: seek the audio to `timing[0]` (the first paragraph's start time).
5. **To auto-advance pages**: when audio playback passes the first timestamp of the next page, transition to it.

### Word-level highlighting

1. **Load word timing** from `books/{BOOK_ID}/timing/export/{cat}/{page}_words.json`.
2. Split the paragraph text (from the locale file) into words.
3. During playback, compare the current audio position against the word timestamps to determine which word to highlight.

### Determining the end time of a segment

The timing files only store **start** times. To determine when a segment ends:

- For the last `p{N}` on a page: use the first timestamp of the next page, or the audio duration for the final page.
- For word timing: the end of word N is the start of word N+1 within the same paragraph.

### Image display

Images are interspersed with text on each page (as defined by the `.md` structure). The client can display them inline between paragraphs, or as a full-page illustration — the `.md` file defines the intended reading order.

---

## Generating timing data for a new book

The `scripts/` directory contains a reusable pipeline for aligning any book's audio to its text. Each step caches its output; re-running skips completed work.

### Prerequisites

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install mlx-whisper              # Step 2a (Apple Silicon)
pip install torch torchaudio uroman  # Step 2b (MMS forced alignment)
```

### Pipeline steps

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

Or run all steps at once:

```bash
./scripts/align_book.sh books/PRB eng
```

### How the alignment works

- **Whisper** transcribes the audio and produces word-level timestamps. Good for detecting audio headers (title announcements, narrator credits) and as a fallback.
- **MMS-FA** (Meta's Multilingual forced alignment) aligns the known reference text directly against the audio waveform. More accurate for timing since it matches against the expected words rather than transcribing.
- **Header detection** uses Whisper's transcript to find where the actual story text begins (by searching for the first segment's opening words). The audio before that point is skipped for MMS alignment.
- **Fusion** uses MMS as primary (avg confidence score ~0.8 for English) and falls back to Whisper for segments where MMS confidence is low. Both sources typically agree within 0.5 seconds.

Step 2a must run before step 2b (MMS uses Whisper output for header detection). Step 2c reads both cached outputs.
