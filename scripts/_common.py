"""Shared helpers for the pdf-to-anki-cards scripts (standard library only)."""
import hashlib
import json
import re
import sqlite3
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path

FIELD_SEP = "\x1f"
SOUND_RE = re.compile(r"\[sound:([^\]]+)\]")
IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.I)
IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']", re.I)
TAG_RE = re.compile(r"<[^>]+>")
BAD_NAME_CHARS = re.compile(r'[\\/:*?"<>|\[\]\x00-\x1f]')
GUID_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_-"

NEW_FORMAT_HINT = (
    "this package uses the Anki 2.1.50+ export format (collection.anki21b), which these "
    "scripts cannot read. Re-export it from Anki with 'Support older Anki versions' checked."
)


def read_cards_raw(path):
    """Return (raw_json, cards_list). Accepts a list or an object with a `cards` list."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    cards = raw.get("cards", raw) if isinstance(raw, dict) else raw
    if not isinstance(cards, list):
        raise SystemExit("cards JSON must be a list or an object with a cards list")
    for i, card in enumerate(cards, start=1):
        if not isinstance(card, dict):
            raise SystemExit(f"card {i}: expected an object, got {type(card).__name__}")
    return raw, cards


def read_cards(path):
    return read_cards_raw(path)[1]


def media_refs(text):
    return SOUND_RE.findall(text) + IMG_RE.findall(text)


def safe_media_name(name):
    name = BAD_NAME_CHARS.sub("_", Path(str(name).replace("\\", "/")).name).strip(" .")
    return name or "media"


def strip_html(text):
    """Approximation of Anki's strip_html_preserving_media_filenames used for sfld/csum."""
    def replace_img(match):
        src_match = IMG_RE.search(match.group(0))
        return f" {src_match.group(1)} " if src_match else ""

    text = IMG_TAG_RE.sub(replace_img, text)
    text = TAG_RE.sub("", text)
    for a, b in (("&nbsp;", " "), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&#x27;", "'"), ("&amp;", "&")):
        text = text.replace(a, b)
    return text.strip()


def checksum(text):
    return int(hashlib.sha1(text.encode("utf-8")).hexdigest()[:8], 16)


def guid_for(text):
    n = int(hashlib.sha1(text.encode("utf-8")).hexdigest()[:16], 16)
    out = ""
    while n:
        n, r = divmod(n, len(GUID_ALPHABET))
        out += GUID_ALPHABET[r]
    return out or "0"


def stable_id(text):
    """Deterministic 13-digit id in the same range as Anki's millisecond timestamps."""
    return 10**12 + int(hashlib.sha1(text.encode("utf-8")).hexdigest()[:12], 16) % (9 * 10**11)


def collection_member(names):
    """Pick the SQLite collection inside an .apkg, refusing the zstd-compressed new format."""
    if "collection.anki21b" in names:
        raise ValueError(NEW_FORMAT_HINT)
    for name in ("collection.anki21", "collection.anki2"):
        if name in names:
            return name
    raise ValueError("missing collection.anki21/collection.anki2")


@contextmanager
def open_apkg_collection(zf):
    """Extract the collection to a temp dir and yield a sqlite3 connection.

    The connection is always closed before the temp dir is removed; otherwise
    Windows refuses to delete the open database file (WinError 32).
    """
    member = collection_member(set(zf.namelist()))
    with tempfile.TemporaryDirectory(prefix="pdf-to-anki-") as td:
        zf.extract(member, td)
        con = sqlite3.connect(Path(td) / member)
        try:
            yield con, member
        finally:
            con.close()


def read_media_map(zf):
    if "media" not in zf.namelist():
        return {}
    data = zf.read("media")
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("media map is not JSON; " + NEW_FORMAT_HINT) from exc


def open_apkg(path):
    return zipfile.ZipFile(path)
