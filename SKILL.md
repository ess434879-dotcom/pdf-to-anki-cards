---
name: pdf-to-anki-cards
description: Convert PDFs, scanned study materials, vocabulary lists, lecture notes, textbooks, formulas, and image-heavy references into validated Anki .apkg card packages. Use when asked to make Anki cards/decks from PDF or document content, reuse an existing .apkg as a template, extract vocabulary or knowledge points, generate QA/cloze/term/formula/image cards, handle media/audio, or debug Anki package import errors.
---

# PDF to Anki Cards

## Workflow

Use this skill to turn source material into a real Anki package, not just a CSV. Prefer deterministic scripts for extraction, package creation, and validation. (On Windows, use `python` instead of `python3` if needed.)

1. Identify inputs: source PDF(s), optional reference `.apkg`, target deck name, card mode, audio policy, output path.
2. Inspect any reference `.apkg` with `scripts/inspect_apkg.py`; reuse its note model, fields, CSS, templates, media, and `meta` whenever appropriate. (If the reference uses Anki 2.1.50+ `collection.anki21b`, ask the user to re-export with "Support older Anki versions" checked.)
3. Extract PDF content with `scripts/extract_pdf_content.py`:
   - For large PDFs, use `--pages 1-10` or `--chunks-dir chunks --chunk-pages 10 --format markdown` to stay within context limits.
   - For diagrams/figures, pass `--export-images imgs`.
   - For scanned PDFs, pass `--ocr` (requires Tesseract) and/or `--render-scanned scans` so you can inspect rendered PNGs visually.
4. Choose card mode:
   - `vocab`: vocabulary, phrase lists, language cards.
   - `qa`: atomic knowledge question/answer cards.
   - `cloze`: native Anki Cloze notes (`{{c1::...}}`, `{{c2::...}}`) for definitions, laws, dates, processes.
   - `term`: term-to-definition cards for medicine, law, science, humanities, and technical subjects.
   - `formula`: formulas, theorems, units, derivations.
   - `image`: image-backed cards referencing exported media files.
5. Quality gate before bulk generation:
   - Target roughly **3–8 atomic cards per dense page** (adjust for vocab tables where each row becomes a card).
   - Generate a **5-card sample** for user approval before producing a large deck (e.g. >30 cards).
   - Tag uncertain, distorted-OCR, or inferred cards with `needs_review`.
6. Build the `.apkg` with `scripts/build_apkg.py` (which uses deterministic model IDs, content-based GUIDs, native Cloze support, conditional template evaluation, and HTML-escaping by default).
7. Validate the final package with `scripts/validate_apkg.py` before handing it to the user.

## End-to-End Example

```bash
# 1. Extract pages 1-5 as Markdown with images exported
python3 scripts/extract_pdf_content.py textbook.pdf \
  --pages 1-5 --format markdown --export-images assets --out ch1.md

# 2. (Optional) Add Anki-native TTS config or OS audio
python3 scripts/generate_audio.py --cards cards.json --backend anki-tts --tts-lang en_US --out cards.tts.json

# 3. Build and validate
python3 scripts/build_apkg.py --cards cards.tts.json --out ch1.apkg --deck-name "Textbook::Ch1"
python3 scripts/validate_apkg.py ch1.apkg
```

## Card JSON Schema

Input may be a JSON array of cards or `{"cards": [...], "anki_tts": {"lang": "en_US"}}`.

| Field | Purpose |
| --- | --- |
| `id` / `guid` | Optional stable identifier so re-imports update the same note |
| `type` | `qa`, `vocab`, `term`, `cloze`, `formula`, or `image` |
| `model` / `note_type` | Optional note type name (overrides default / reference model) |
| `front` | Front prompt (aliases: `question`, `prompt`, `word`, `term`, `title`) |
| `back` | Back answer (aliases: `answer`, `definition`, `meaning`, `explanation`) |
| `text` / `cloze` | Cloze note text using `{{c1::...}}`, `{{c2::...}}` (auto-selects native Cloze model) |
| `html` | Set `true` to pass raw HTML in text fields (default `false`: plain text is HTML-escaped) |
| `source_page` | 1-indexed PDF page number |
| `source_section` | Optional section/heading name |
| `source_text` | Short source excerpt |
| `extra` / `note` | Optional extra context or hint |
| `deck_path` / `deck` | Optional subdeck name (joined under `--deck-name`) |
| `tags` | List of Anki tags (or whitespace-separated string; deduplicated automatically) |
| `audio` | `[sound:file.mp3]` (never put `{{tts ...}}` here; use `--tts-lang` or `generate_audio.py --backend anki-tts`) |
| `image` | `<img src="file.png">` |
| `media` | List of `{"path": "...", "name": "...", "kind": "audio"|"image"}` items |

Reference models also accept exact field names (case-insensitive) directly in the card object (e.g. `Phonetic`, `ExampleSentence`, `Add Reverse`). On models without dedicated vocab fields, `phonetic`, `word_form`, `example`, `translation`, and `level` are preserved automatically in `Extra` (or `NoteField`/`Back`).

## Card Design Rules

- Do not paste full pages into card backs.
- Prefer many small cards over one broad card.
- Make the front prompt answerable from memory without seeing the source.
- Keep the back concise, with optional source context below the answer.
- Use tags/fields for fine-grained organization; reserve decks for broad sections or lessons.
- Preserve source page/section metadata so the user can audit cards later.
- For language decks, include word/phrase, pronunciation, definition, examples, audio, source, and level when available.
- For formulas, preserve symbols, units, assumptions, and a minimal worked cue.
- For image-heavy PDFs, export images as media and reference them from fields; validate every image reference.

## Audio Policy

Do not hard-code macOS audio. Choose an audio backend explicitly:

- `none`: no audio.
- `reuse`: copy matching `[sound:...]` audio from a reference `.apkg` (`--reference`).
- `anki-tts`: writes top-level `anki_tts` config so `build_apkg.py` injects `{{tts <lang>:...}}` into a distinct built-in TTS note type (`PDF to Anki Cards Basic (TTS <lang>)` / `Cloze (TTS <lang>)`), keeping non-TTS decks unaffected.
- `macos-say`: macOS `say` (auto-converts `.aiff` to `.mp3` when `ffmpeg` is available).
- `windows-sapi`: Windows PowerShell `System.Speech` (auto-converts `.wav` to `.mp3` when `ffmpeg` is available).
- `linux-tts`: `espeak-ng`, `espeak`, or `piper` with an `.onnx` `--voice` model (auto-converts to `.mp3` when `ffmpeg` is available).
- External/online TTS APIs are not built in and require explicit user approval before use.

For cross-device reliability, real MP3 media files plus Anki media sync are most predictable. Anki-native TTS is lighter but client behavior varies.

## APKG Rules

Read `references/anki-apkg-format.md` before editing low-level package code.

Critical invariants:

- `.apkg` is a zip archive with Anki-specific layout.
- `media` maps zip-internal numeric filenames to user-facing media names.
- Every `[sound:name]` or `<img src="name">` reference in note fields must appear as a value in `media`.
- Every key in `media` must exist as a file in the zip.
- Do not write `meta` as `{}` for modern packages. Reuse reference-package `meta` when possible; malformed `meta` can cause `ProtoError: buffer underflow`.
- Prefer `collection.anki21` for modern Anki (Anki 2.1.50+ `collection.anki21b` is rejected with an actionable hint).
- Default Basic model puts `Front` first so `sfld` and duplicate checks work correctly.

## Scripts

- `scripts/inspect_apkg.py <deck.apkg> [--out inspect.json]`
  Inspect note models (including `type`, `sortf`, `note_count`), fields, templates, decks, counts, media, and `meta`.

- `scripts/extract_pdf_content.py <source.pdf> [--out OUT] [--pages SPEC] [--mode auto|text|vocab] [--format json|markdown] [--chunks-dir DIR --chunk-pages N] [--export-images DIR] [--min-image-size PX] [--render-scanned DIR --dpi DPI] [--ocr --ocr-lang LANG]`
  Extract text, TOC, headings, tables, embedded images, scanned-page PNGs/OCR, and vocabulary rows.

- `scripts/generate_audio.py --cards cards.json --backend none|reuse|anki-tts|macos-say|windows-sapi|linux-tts [--reference ref.apkg] [--audio-dir audio] [--format auto|mp3|wav|aiff] [--voice VOICE] [--tts-lang en_US] [--out out.json]`
  Attach media audio or configure Anki-native TTS.

- `scripts/build_apkg.py --cards cards.json --out deck.apkg [--reference template.apkg] [--deck-name NAME] [--model-name MODEL] [--tag TAG] [--tts-lang LANG] [--allow-missing-media] [--workdir DIR]`
  Build a validated Anki package with Basic and native Cloze support.

- `scripts/validate_apkg.py deck.apkg [--json]`
  Validate zip CRC, `meta`, media mappings/refs, model/field counts, deck refs, card ordinals, and warn on unused media, missing `collection.anki2` stub, incomplete `dconf`, `csum` mismatches, empty first fields, duplicate GUIDs, or 0-card notes.

## Output Expectations

Return the final `.apkg` path, summarize counts, and report validation results:

- note count
- card count
- deck count
- media count
- missing media references
- any skipped, scanned, or low-confidence extraction areas

If validation fails, fix the package before final delivery unless the failure is caused by an unavailable user-provided file or missing external dependency.
