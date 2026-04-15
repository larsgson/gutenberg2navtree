#!/bin/bash
# align_book.sh — End-to-end alignment pipeline for illustrated books.
#
# Runs all steps:
#   1.  prepare_alignment_input.py  — parse source .md, produce text-only segments
#   2a. step2a_whisper.py           — Whisper transcription (word timestamps)
#   2b. step2b_mms.py               — MMS forced alignment (reference text)
#   2c. step2c_fuse.py              — fuse both into final timing
#   3.  export_timing.py            — export to per-page timing files
#
# Each step caches its output; re-run with individual scripts + --force to regenerate.
# Step 2a (Whisper) must run before step 2b (MMS) for header detection.
#
# Usage:
#   ./scripts/align_book.sh books/PRB eng
#
#   # With audio download:
#   ./scripts/align_book.sh books/PRB eng \
#       "https://archive.org/download/.../audio.mp3"
#
# Arguments:
#   $1 — book directory    (e.g. books/PRB)
#   $2 — locale code       (e.g. eng)
#   $3 — audio URL         (optional, downloads if no local audio)
#   $4 — Whisper language  (optional, default: en)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

BOOK="${1:?Usage: align_book.sh <book-dir> <locale> [audio-url] [whisper-lang]}"
LOCALE="${2:-eng}"
AUDIO_URL="${3:-}"
WHISPER_LANG="${4:-en}"

BOOK_ID="$(basename "$BOOK")"

echo "=== Alignment pipeline for ${BOOK_ID} (${LOCALE}) ==="
echo ""

# Step 1: Prepare input
echo "--- Step 1: Parse source and prepare alignment input ---"
PREPARE_ARGS=(--book "$BOOK" --locale "$LOCALE")
if [ -n "$AUDIO_URL" ]; then
    PREPARE_ARGS+=(--audio-url "$AUDIO_URL")
fi
python3 "${SCRIPT_DIR}/prepare_alignment_input.py" "${PREPARE_ARGS[@]}"
echo ""

# Step 2a: Whisper transcription
echo "--- Step 2a: Whisper transcription ---"
python3 "${SCRIPT_DIR}/step2a_whisper.py" \
    --book "$BOOK" --locale "$LOCALE" --language "$WHISPER_LANG"
echo ""

# Step 2b: MMS forced alignment
echo "--- Step 2b: MMS forced alignment ---"
python3 "${SCRIPT_DIR}/step2b_mms.py" \
    --book "$BOOK" --locale "$LOCALE" \
    || echo "  (MMS skipped — install torch torchaudio uroman to enable)"
echo ""

# Step 2c: Fuse results
echo "--- Step 2c: Fuse Whisper + MMS ---"
python3 "${SCRIPT_DIR}/step2c_fuse.py" \
    --book "$BOOK" --locale "$LOCALE"
echo ""

# Step 3: Export to per-page timing
echo "--- Step 3: Export timing ---"
python3 "${SCRIPT_DIR}/export_timing.py" \
    --book "$BOOK" --locale "$LOCALE"
echo ""

echo "=== Done! ==="
echo "Source:   ${BOOK}/source/"
echo "Timing:   ${BOOK}/timing/"
echo "Export:   ${BOOK}/timing/export/"
