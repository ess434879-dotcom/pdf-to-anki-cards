# Contributing

Contributions are welcome, especially in these areas:

- better PDF table and layout extraction
- richer OCR fallback options
- image occlusion workflows
- richer card mode classifiers
- more APKG compatibility tests (including Anki 2.1.50+ `collection.anki21b` support)

## Development Checks

Run syntax checks and the unit test suite (cross-platform):

```bash
npm test
```

or directly with Python:

```bash
python3 -m unittest discover -s tests -v
# On Windows, use `python` instead of `python3` if needed.
```

Check environment tooling:

```bash
node bin/pdf-to-anki-cards.js doctor
```

Do not commit generated `.apkg`, `.anki2`, `.anki21`, extracted PDF JSON, or audio output.
