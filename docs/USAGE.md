# Usage

On Windows, use `python` instead of `python3` if `python3` points to the Microsoft Store alias.

## 1. Inspect a Reference Deck

```bash
python3 scripts/inspect_apkg.py reference.apkg --out inspect.json
```

This reports note models (including `type`: `basic`/`cloze`, `sortf`, `note_count`), field names, templates, deck names, note/card counts, media count, and `meta` bytes.

## 2. Extract PDF Content

Basic extraction (includes TOC, headings, tables, and `is_scanned_likely` flags):

```bash
python3 scripts/extract_pdf_content.py source.pdf --out extracted.json
```

Select pages, export as Markdown, chunk for large books, and export images:

```bash
python3 scripts/extract_pdf_content.py source.pdf \
  --pages 1-20 \
  --format markdown \
  --chunks-dir chunks --chunk-pages 5 \
  --export-images assets \
  --out extracted.md
```

Handle scanned PDFs (OCR if Tesseract is installed, and/or render page PNGs for vision review):

```bash
python3 scripts/extract_pdf_content.py scanned.pdf \
  --ocr --ocr-lang eng \
  --render-scanned scanned_pages --dpi 150 \
  --out scanned.json
```

For vocabulary-style PDFs (repeated `Word`/`Meaning` exports, 2-column vocab tables, or `term — definition` / `term: definition` / TSV lines):

```bash
python3 scripts/extract_pdf_content.py source.pdf --mode vocab --out extracted.json
```

## 3. Add Optional Audio

```bash
# Anki-native TTS (injects {{tts ...}} into built-in templates during build)
python3 scripts/generate_audio.py --cards cards.json --backend anki-tts --tts-lang en_US --out cards.tts.json

# Reuse matching [sound:...] media from a reference .apkg
python3 scripts/generate_audio.py --cards cards.json --backend reuse --reference reference.apkg --audio-dir audio --out cards.audio.json

# OS TTS (auto-converts to .mp3 if ffmpeg is on PATH)
python3 scripts/generate_audio.py --cards cards.json --backend macos-say --audio-dir generated-audio --out cards.audio.json
python3 scripts/generate_audio.py --cards cards.json --backend windows-sapi --audio-dir generated-audio --out cards.audio.json
python3 scripts/generate_audio.py --cards cards.json --backend linux-tts --audio-dir generated-audio --out cards.audio.json
```

## 4. Build a Deck

Basic + native Cloze deck:

```bash
python3 scripts/build_apkg.py \
  --cards examples/cards.sample.json \
  --out example.apkg \
  --deck-name "Example Deck"
```

Useful flags:

- `--reference reference.apkg`: reuse note models, templates, CSS, `_`-prefixed/CSS-referenced media, and `meta`. (Anki 2.1.50+ `collection.anki21b` exports are rejected; re-export with "Support older Anki versions" checked.)
- `--model-name "Model Name"`: default note type when using a reference deck.
- `--tag TAG`: add a tag to every note (repeatable).
- `--tts-lang en_US`: inject Anki-native `{{tts en_US:...}}` into a distinct built-in TTS note type (so normal and TTS decks don't collide).
- `--allow-missing-media`: warn instead of failing on unresolved media refs.
- `--workdir DIR`: keep intermediate build files (safe to reuse across runs).

## 5. Validate Before Import

```bash
python3 scripts/validate_apkg.py generated.apkg
```

Checks zip CRC, `meta` bytes, media key existence, field media references, model/field count consistency, card note/deck references, and non-cloze card ordinals. Warns on unused media files, missing `collection.anki2` stub, incomplete `dconf`, `csum` mismatches, empty first fields, duplicate GUIDs, and notes with 0 cards.

## Card JSON Fields

| Field | Purpose |
| --- | --- |
| `id` / `guid` | Optional stable identifier for idempotent re-imports |
| `type` | `qa`, `vocab`, `term`, `cloze`, `formula`, or `image` |
| `model` / `note_type` | Optional note type override |
| `front` | Front-side prompt (aliases: `question`, `prompt`, `word`, `term`, `title`) |
| `back` | Back-side answer (aliases: `answer`, `definition`, `meaning`, `explanation`) |
| `text` / `cloze` | Native Cloze text with `{{c1::...}}`, `{{c2::...}}` |
| `html` | Set `true` to treat text fields as raw HTML (default escapes HTML) |
| `word` | Vocabulary word |
| `term` | Term for definition cards |
| `definition` | Definition or meaning |
| `source_page` | Page number from source PDF |
| `source_section` | Optional section/heading |
| `source_text` | Short source excerpt |
| `extra` / `note` | Additional context or hint |
| `deck_path` / `deck` | Optional subdeck name |
| `tags` | List of Anki tags (deduplicated) |
| `audio` | `[sound:file.mp3]` |
| `image` | `<img src="file.png">` |
| `media` | List of media items to embed |

Media item example:

```json
{
  "path": "assets/aggressive.mp3",
  "name": "aggressive.mp3",
  "kind": "audio"
}
```
