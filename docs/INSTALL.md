# Installation

This repository can be used as plain scripts or installed as an AI-agent skill.

## npm / npx from GitHub

You can install directly from GitHub without publishing to the npm registry.

Supported targets:

- `claude` -> `~/.claude/skills/pdf-to-anki-cards`
- `codex` -> `~/.codex/skills/pdf-to-anki-cards`
- `agents` -> `~/.agents/skills/pdf-to-anki-cards`
- `cursor` -> `~/.cursor/skills/pdf-to-anki-cards`
- `all` -> installs to `claude`, `codex`, and `agents`

```bash
npx github:ess434879-dotcom/pdf-to-anki-cards install --target claude
npx github:ess434879-dotcom/pdf-to-anki-cards install --target codex
npx github:ess434879-dotcom/pdf-to-anki-cards install --target agents
npx github:ess434879-dotcom/pdf-to-anki-cards install --target cursor
npx github:ess434879-dotcom/pdf-to-anki-cards install --target all
```

Add `--force` to replace an existing installation:

```bash
npx github:ess434879-dotcom/pdf-to-anki-cards install --target claude --force
```

Or install globally:

```bash
npm install -g github:ess434879-dotcom/pdf-to-anki-cards
pdf-to-anki-cards install --target claude
pdf-to-anki-cards doctor
```

Install to a custom skills directory:

```bash
pdf-to-anki-cards install --dir /path/to/skills --force
```

## Check Environment (`doctor`)

Run `doctor` to verify Python (>= 3.9), PyMuPDF, `ffmpeg`, `tesseract`, and OS TTS availability:

```bash
npx github:ess434879-dotcom/pdf-to-anki-cards doctor
```

## Python Dependencies

APKG building, inspecting, and validating use only the Python standard library. PDF extraction requires PyMuPDF:

```bash
python3 -m pip install -r requirements.txt
# On Windows, use `python` instead of `python3` if needed:
python -m pip install -r requirements.txt
```

## Optional Audio Backends

- `none`: no audio.
- `reuse`: copy matching `[sound:...]` media from a reference `.apkg`.
- `anki-tts`: inject Anki-native `{{tts <lang>:...}}` into built-in card templates.
- `macos-say`: macOS `say` (auto-converts to `.mp3` when `ffmpeg` is available).
- `windows-sapi`: Windows PowerShell `System.Speech` (auto-converts to `.mp3` when `ffmpeg` is available).
- `linux-tts`: `espeak-ng`, `espeak`, or `piper` with an `.onnx` `--voice` model (auto-converts to `.mp3` when `ffmpeg` is available).
