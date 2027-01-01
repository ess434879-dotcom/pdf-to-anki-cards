#!/usr/bin/env python3
"""Validate an Anki .apkg package."""
import argparse
import json
import sys
import zipfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    FIELD_SEP,
    checksum,
    media_refs,
    open_apkg_collection,
    read_media_map,
    strip_html,
)


def validate(apkg):
    report = {"apkg": str(apkg), "ok": True, "errors": [], "warnings": []}

    try:
        with zipfile.ZipFile(apkg) as zf:
            bad = zf.testzip()
            if bad:
                report["ok"] = False
                report["errors"].append(f"zip member failed CRC: {bad}")
            names = set(zf.namelist())
            report["meta_hex"] = zf.read("meta").hex() if "meta" in names else None
            if "meta" not in names:
                report["warnings"].append("missing meta")
            elif report["meta_hex"] in ("7b7d", ""):
                report["warnings"].append("meta looks like JSON/empty; modern Anki may expect protobuf")

            media = read_media_map(zf)
            report["media_count"] = len(media)
            missing_media_files = [key for key in media if key not in names]
            report["missing_media_files"] = missing_media_files
            if missing_media_files:
                report["ok"] = False
                report["errors"].append(f"{len(missing_media_files)} media keys missing from zip")

            with open_apkg_collection(zf) as (con, member):
                cur = con.cursor()
                if member == "collection.anki21" and "collection.anki2" not in names and report["meta_hex"] == "0802":
                    report["warnings"].append("collection.anki2 compatibility stub is missing")
                models = json.loads(cur.execute("select models from col").fetchone()[0])
                decks = json.loads(cur.execute("select decks from col").fetchone()[0])
                dconf = json.loads(cur.execute("select dconf from col").fetchone()[0])
                report["deck_count"] = len(decks)

                if "1" in dconf:
                    missing_dconf = [k for k in ("new", "rev", "lapse") if k not in dconf["1"]]
                    if missing_dconf:
                        report["warnings"].append(f"default deck config missing keys: {', '.join(missing_dconf)}")

                notes = cur.execute("select id, guid, mid, flds, csum from notes").fetchall()
                cards = cur.execute("select id, nid, did, ord from cards").fetchall()
                report["notes"] = len(notes)
                report["cards"] = len(cards)

                note_ids = set()
                card_counts_by_nid = Counter()
                guid_counts = Counter()
                media_values = set(media.values())
                missing_refs = []
                referenced = set()
                field_mismatches = 0
                missing_models = set()
                empty_first_fields = 0
                csum_mismatches = 0

                for nid, guid, mid, flds, csum in notes:
                    note_ids.add(nid)
                    guid_counts[guid] += 1
                    model = models.get(str(mid))
                    parts = flds.split(FIELD_SEP)
                    if model is None:
                        missing_models.add(mid)
                    elif len(parts) != len(model.get("flds", [])):
                        field_mismatches += 1
                    first = parts[0] if parts else ""
                    stripped_first = strip_html(first)
                    if not stripped_first and not media_refs(first):
                        empty_first_fields += 1
                    elif csum != checksum(stripped_first):
                        csum_mismatches += 1
                    for ref in media_refs(flds):
                        referenced.add(ref)
                        if ref not in media_values:
                            missing_refs.append(ref)

                if missing_models:
                    report["ok"] = False
                    report["errors"].append(f"{len(missing_models)} note model id(s) missing from col.models: {sorted(missing_models)}")
                if field_mismatches:
                    report["ok"] = False
                    report["errors"].append(f"{field_mismatches} note(s) have field count mismatch against their model")

                orphan_cards = 0
                missing_decks = set()
                bad_ords = 0
                note_mid = {nid: mid for nid, _, mid, _, _ in notes}
                for _, nid, did, ord_ in cards:
                    card_counts_by_nid[nid] += 1
                    if nid not in note_ids:
                        orphan_cards += 1
                        continue
                    if str(did) not in decks:
                        missing_decks.add(did)
                    model = models.get(str(note_mid.get(nid)))
                    if model is not None and model.get("type", 0) == 0:
                        if ord_ < 0 or ord_ >= len(model.get("tmpls", [])):
                            bad_ords += 1

                if orphan_cards:
                    report["ok"] = False
                    report["errors"].append(f"{orphan_cards} card(s) reference missing note ids")
                if missing_decks:
                    report["ok"] = False
                    report["errors"].append(f"{len(missing_decks)} card deck id(s) missing from col.decks: {sorted(missing_decks)}")
                if bad_ords:
                    report["ok"] = False
                    report["errors"].append(f"{bad_ords} non-cloze card(s) have ord out of range for model templates")

                report["referenced_media_count"] = len(referenced)
                report["missing_media_refs"] = sorted(set(missing_refs))
                if missing_refs:
                    report["ok"] = False
                    report["errors"].append(f"{len(set(missing_refs))} field media refs missing from media map")

                template_text = "\n".join(
                    [m.get("css", "") for m in models.values()]
                    + [t.get("qfmt", "") + "\n" + t.get("afmt", "") for m in models.values() for t in m.get("tmpls", [])]
                )
                unused_media = sorted(
                    name
                    for name in media_values - referenced
                    if not name.startswith("_") and not name.lower().endswith((".svg", ".css")) and name not in template_text
                )
                report["unused_media_files"] = unused_media
                if unused_media:
                    report["warnings"].append(f"{len(unused_media)} unused media file(s): {', '.join(unused_media[:10])}")

                if empty_first_fields:
                    report["warnings"].append(f"{empty_first_fields} note(s) have an empty first field")
                if csum_mismatches:
                    report["warnings"].append(f"{csum_mismatches} note(s) have csum mismatch against first field")
                dup_guids = [g for g, count in guid_counts.items() if count > 1]
                if dup_guids:
                    report["warnings"].append(f"{len(dup_guids)} duplicate note guid(s)")
                zero_card_notes = sum(1 for nid in note_ids if card_counts_by_nid[nid] == 0)
                if zero_card_notes:
                    report["warnings"].append(f"{zero_card_notes} note(s) have 0 cards")
    except Exception as exc:
        report["ok"] = False
        report["errors"].append(str(exc))

    return report


def main():
    parser = argparse.ArgumentParser(description="Validate an Anki .apkg package.")
    parser.add_argument("apkg")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    report = validate(Path(args.apkg))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "OK" if report["ok"] else "FAILED"
        print(f"{status}: {report['apkg']}")
        for key in ("notes", "cards", "deck_count", "media_count", "referenced_media_count", "meta_hex"):
            if key in report:
                print(f"{key}: {report[key]}")
        for warning in report["warnings"]:
            print(f"warning: {warning}")
        for error in report["errors"]:
            print(f"error: {error}")
    raise SystemExit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
