#!/usr/bin/env python3
"""Inspect an Anki .apkg package."""
import argparse
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import open_apkg_collection, read_media_map  # noqa: E402


def inspect(apkg):
    result = {"apkg": str(apkg), "ok": True}
    try:
        with zipfile.ZipFile(apkg) as zf:
            names = set(zf.namelist())
            result["members"] = sorted(names)[:20]
            result["member_count"] = len(names)
            result["meta_hex"] = zf.read("meta").hex() if "meta" in names else None
            result["media"] = read_media_map(zf)
            result["media_count"] = len(result["media"])

            with open_apkg_collection(zf) as (con, member):
                result["collection"] = member
                cur = con.cursor()
                result["notes"] = cur.execute("select count(*) from notes").fetchone()[0]
                result["cards"] = cur.execute("select count(*) from cards").fetchone()[0]
                note_counts = dict(cur.execute("select mid, count(*) from notes group by mid").fetchall())
                col = cur.execute("select models, decks from col").fetchone()
                models = json.loads(col[0])
                decks = json.loads(col[1])
                result["models"] = [
                    {
                        "id": mid,
                        "name": model.get("name"),
                        "type": "cloze" if model.get("type") == 1 else "basic",
                        "sortf": model.get("sortf", 0),
                        "note_count": note_counts.get(int(mid), 0),
                        "fields": [f.get("name") for f in model.get("flds", [])],
                        "templates": [t.get("name") for t in model.get("tmpls", [])],
                    }
                    for mid, model in models.items()
                ]
                result["deck_count"] = len(decks)
                result["decks"] = [deck.get("name") for deck in decks.values()][:50]
    except Exception as exc:
        result["ok"] = False
        result["error"] = str(exc)
    return result


def main():
    parser = argparse.ArgumentParser(description="Inspect an Anki .apkg package.")
    parser.add_argument("apkg")
    parser.add_argument("--out")
    args = parser.parse_args()

    result = inspect(Path(args.apkg))
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        print(text)
    if not result["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
