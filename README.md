# PDF to Anki Cards

[English](README.en.md) | [简体中文](README.zh-CN.md)

Convert PDFs, vocabulary lists, lecture notes, textbook pages, formulas, and image-heavy study materials into validated Anki `.apkg` packages.

## Demo Videos

- **English (`yc-parody` Demo Day cut, 21s):** [assets/demo-en.mp4](assets/demo-en.mp4)
- **中文版（产品介绍版，22s）：** [assets/demo-zh.mp4](assets/demo-zh.mp4)

| English Demo (`demo-en.mp4`) | 中文演示 (`demo-zh.mp4`) |
| :---: | :---: |
| [![English Demo](assets/demo-en-poster.jpg)](assets/demo-en.mp4) | [![中文演示](assets/demo-zh-poster.jpg)](assets/demo-zh.mp4) |

This repository packages a reusable AI-agent skill plus deterministic helper scripts. It combines agent-guided card generation with reliable `.apkg` building, inspection, and validation scripts.

## What It Does

- Extracts text, TOC, headings, tables, embedded images, scanned-page PNGs/OCR, and vocabulary lists from PDFs (with page ranges, Markdown output, and chunking for large books).
- Builds Anki `.apkg` files from structured card JSON with deterministic model IDs, content-based GUIDs, consistent HTML escaping (`html: true` opt-in), and content-hashed media deduplication.
- Supports both Basic and native Anki Cloze note types (`{{c1::...}}`, `{{c2::...}}`) in the same deck.
- Reuses existing `.apkg` note models, multi-template conditional cards, CSS, `_`-prefixed/CSS-referenced media, and `meta` bytes (rejecting Anki 2.1.50+ `collection.anki21b` with a clear hint).
- Provides cross-platform audio helpers: `none`, `reuse`, `anki-tts` (template-injected), `macos-say`, `windows-sapi`, and `linux-tts` (auto-converting to MP3 when `ffmpeg` is available).
- Validates zip CRC, `meta`, media mappings/refs, model/field counts, deck refs, and card ordinals before import.
- Includes a `SKILL.md` compatible with Claude Code, Codex, `~/.agents/skills`, and Cursor, plus a `doctor` environment check.

## Repository Layout

```text
.
├── SKILL.md                         # Agent skill instructions & card schema
├── package.json                     # npm/npx install metadata
├── bin/
│   └── pdf-to-anki-cards.js         # Installer CLI + `doctor` command
├── scripts/
│   ├── _common.py                   # Shared stdlib helpers
│   ├── inspect_apkg.py              # Inspect reference Anki packages
│   ├── extract_pdf_content.py       # Extract text, structure, tables, images, OCR, vocab
│   ├── build_apkg.py                # Build .apkg (Basic + native Cloze + reference reuse)
│   ├── generate_audio.py            # Audio reuse / OS TTS / Anki-native TTS helper
│   └── validate_apkg.py             # Validate final .apkg integrity
├── tests/
│   └── test_suite.py                # Standard-library unittest suite
├── references/
│   ├── anki-apkg-format.md          # APKG implementation notes
│   ├── card-design-rules.md         # Flashcard design rules
│   └── content-modes.md             # Supported content modes
├── docs/
│   ├── INSTALL.md                   # Installation guide
│   ├── INSTALL.zh-CN.md             # Chinese installation guide
│   └── USAGE.md                     # Command examples
├── examples/
│   └── cards.sample.json            # Minimal card JSON example
└── assets/
    ├── demo-en.mp4                  # English demo video (yc-parody cut)
    ├── demo-en-poster.jpg           # English video poster
    ├── demo-zh.mp4                  # Chinese demo video
    └── demo-zh-poster.jpg           # Chinese video poster
```

## Quick Start

Install as an agent skill with npm/npx:

```bash
npx github:ess434879-dotcom/pdf-to-anki-cards install --target claude
npx github:ess434879-dotcom/pdf-to-anki-cards doctor
```

See [docs/INSTALL.md](docs/INSTALL.md) for `claude`, `codex`, `agents`, `cursor`, `all`, and manual installation options.

Create and validate an example deck (on Windows, use `python` instead of `python3` if needed):

```bash
python3 scripts/build_apkg.py \
  --cards examples/cards.sample.json \
  --out example.apkg \
  --deck-name "Example PDF Cards"

python3 scripts/validate_apkg.py example.apkg
```

Extract a PDF (install PyMuPDF first with `python3 -m pip install -r requirements.txt`):

```bash
python3 scripts/extract_pdf_content.py source.pdf \
  --pages 1-10 --format markdown --export-images assets --out extracted.md
```

Run tests (cross-platform):

```bash
npm test
# or
python3 -m unittest discover -s tests -v
```

## Card JSON Format

The builder accepts either a list of cards or `{"cards": [...], "anki_tts": {"lang": "en_US"}}`.

```json
[
  {
    "type": "qa",
    "front": "What is active recall?",
    "back": "A study method where you retrieve an answer from memory before checking it.",
    "source_page": 1,
    "tags": ["study", "memory"]
  },
  {
    "type": "cloze",
    "text": "{{c1::Mitochondria}} produce {{c2::ATP}}.",
    "source_page": 2,
    "tags": ["biology"]
  }
]
```

See [docs/USAGE.md](docs/USAGE.md) for the full field table, audio backends, and reference deck options.

## License

MIT License. See [LICENSE](LICENSE).
