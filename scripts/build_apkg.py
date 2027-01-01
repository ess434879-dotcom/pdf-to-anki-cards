#!/usr/bin/env python3
"""Build an Anki .apkg from structured card JSON."""
import argparse
import hashlib
import html
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    FIELD_SEP,
    checksum,
    collection_member,
    guid_for,
    media_refs,
    read_cards_raw,
    read_media_map,
    safe_media_name,
    stable_id,
    strip_html,
)

BASIC_MODEL_NAME = "PDF to Anki Cards Basic"
CLOZE_MODEL_NAME = "PDF to Anki Cards Cloze"
BASIC_FIELDS = ["Front", "Back", "CardType", "Source", "Extra", "Audio", "Image"]
CLOZE_FIELDS = ["Text", "Extra", "Source", "CardType", "Audio", "Image"]
# Fields whose values are markup by nature and must never be HTML-escaped.
RAW_FIELDS = {"Audio", "Image"}
CLOZE_RE = re.compile(r"\{\{c(\d+)::", re.I)
TEMPLATE_FIELD_RE = re.compile(r"\{\{([^#^/}][^}]*)\}\}")
COND_BLOCK_RE = re.compile(r"\{\{([#^])([^}]+)\}\}((?:(?!\{\{[#^/]).)*?)\{\{/\2\}\}", re.S)
MEDIA_ONLY_RE = re.compile(r"\s*(?:(?:\[sound:[^\]]+\]|<img\b[^>]*>)\s*)+")
VOCAB_EXTRA_FIELDS = (
    ("Phonetic", ("phonetic", "pronunciation"), "Phonetic"),
    ("WordForm", ("word_form", "forms"), "Forms"),
    ("ExampleSentence", ("example_sentence", "example"), "Example"),
    ("Translation", ("translation",), "Translation"),
    ("Level", ("level",), "Level"),
)
LEGACY_STUB_TEXT = "Please update to the latest Anki version, then import the .colpkg/.apkg file again."

CSS = """
.card { font-family: Arial, sans-serif; font-size: 20px; text-align: left; color: #111; background: #fff; padding: 24px; line-height: 1.45; }
.nightMode .card, .card.nightMode { color: #eee; background: #222; }
.front { font-size: 28px; font-weight: 700; margin: 16px 0; }
.back { font-size: 22px; margin: 16px 0; }
.cloze { font-weight: 700; color: #1565c0; }
.source, .extra, .card-type { color: #888; font-size: 14px; margin-top: 16px; }
img { max-width: 100%; height: auto; }
"""


def now_s():
    return int(time.time())


def clean(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "\n".join(clean(v) for v in value)
    return str(value)


def html_text(value):
    return html.escape(clean(value)).replace("\n", "<br>")


def first_of(card, *keys):
    for key in keys:
        if card.get(key) not in (None, ""):
            return clean(card[key])
    return ""


def card_front(card):
    return first_of(card, "front", "question", "prompt", "word", "term", "title")


def card_back(card):
    return first_of(card, "back", "answer", "definition", "meaning", "explanation")


def card_source(card, as_html):
    parts = []
    if card.get("source") not in (None, ""):
        parts.append(clean(card["source"]) if as_html else html_text(card["source"]))
    structured = []
    if card.get("source_page") not in (None, ""):
        structured.append(f"page {card['source_page']}")
    if card.get("source_section"):
        structured.append(str(card["source_section"]))
    if card.get("source_text"):
        structured.append(str(card["source_text"]))
    raw_source = clean(card.get("source"))
    for part in structured:
        if raw_source and part in raw_source:
            continue
        parts.append(html_text(part))
    return "<br>".join(p for p in parts if p)


def card_tags(card, extra_tags=()):
    tags = card.get("tags", [])
    if isinstance(tags, str):
        tags = re.split(r"\s+", tags.strip())
    seen, out = set(), []
    for tag in list(tags) + list(extra_tags):
        tag = str(tag).strip().replace(" ", "_")
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            out.append(tag)
    return f" {' '.join(out)} " if out else ""


def is_cloze_card(card):
    return clean(card.get("type")).lower() == "cloze" or bool(card.get("cloze"))


# ---------------------------------------------------------------- models / decks


def field_defs(names):
    return [
        {
            "name": name,
            "ord": i,
            "sticky": False,
            "rtl": False,
            "font": "Arial",
            "size": 20,
            "description": "",
            "plainText": False,
            "collapsed": False,
            "excludeFromSearch": False,
            "media": [],
        }
        for i, name in enumerate(names)
    ]


def template(name, ord_, qfmt, afmt):
    return {"name": name, "ord": ord_, "qfmt": qfmt, "afmt": afmt, "bqfmt": "", "bafmt": "", "did": None, "bfont": "", "bsize": 0}


def make_model(name, fields, model_type, tmpls):
    mid = stable_id(f"model:{name}:{model_type}:{','.join(fields)}")
    return {
        "id": mid,
        "name": name,
        "type": model_type,
        "mod": now_s(),
        "usn": -1,
        "sortf": 0,
        "did": None,
        "tmpls": tmpls,
        "flds": field_defs(fields),
        "css": CSS,
        "latexPre": "\\documentclass[12pt]{article}\n\\special{papersize=3in,5in}\n\\usepackage[utf8]{inputenc}\n\\usepackage{amssymb,amsmath}\n\\pagestyle{empty}\n\\setlength{\\parindent}{0in}\n\\begin{document}\n",
        "latexPost": "\\end{document}",
        "latexsvg": False,
        "req": [[0, "any", [0]]],
        "tags": [],
        "vers": [],
    }


def basic_model(tts_lang=None):
    lang = tts_lang.strip() if tts_lang else ""
    name = f"{BASIC_MODEL_NAME} (TTS {lang})" if lang else BASIC_MODEL_NAME
    tts_tag = f"{{{{tts {lang}:Front}}}}" if lang else "{{Audio}}"
    return make_model(
        name,
        BASIC_FIELDS,
        0,
        [
            template(
                "Card 1",
                0,
                '<div class="card-type">{{CardType}}</div><div class="front">{{Front}}</div>'
                f'{{{{#Image}}}}<div class="image">{{{{Image}}}}</div>{{{{/Image}}}}{tts_tag}',
                '{{FrontSide}}<hr id="answer"><div class="back">{{Back}}</div>'
                '{{#Source}}<div class="source">{{Source}}</div>{{/Source}}'
                '{{#Extra}}<div class="extra">{{Extra}}</div>{{/Extra}}',
            )
        ],
    )


def cloze_model(tts_lang=None):
    lang = tts_lang.strip() if tts_lang else ""
    name = f"{CLOZE_MODEL_NAME} (TTS {lang})" if lang else CLOZE_MODEL_NAME
    tts_tag = f"{{{{tts {lang}:cloze:Text}}}}" if lang else "{{Audio}}"
    model = make_model(
        name,
        CLOZE_FIELDS,
        1,
        [
            template(
                "Cloze",
                0,
                '<div class="card-type">{{CardType}}</div><div class="front">{{cloze:Text}}</div>'
                f'{{{{#Image}}}}<div class="image">{{{{Image}}}}</div>{{{{/Image}}}}{tts_tag}',
                '<div class="card-type">{{CardType}}</div><div class="front">{{cloze:Text}}</div>'
                '{{#Image}}<div class="image">{{Image}}</div>{{/Image}}'
                '{{#Extra}}<hr id="answer"><div class="extra">{{Extra}}</div>{{/Extra}}'
                '{{#Source}}<div class="source">{{Source}}</div>{{/Source}}',
            )
        ],
    )
    model["req"] = []
    return model


def deck_entry(did, name):
    return {
        "id": did,
        "name": name,
        "mod": now_s(),
        "usn": -1,
        "lrnToday": [0, 0],
        "revToday": [0, 0],
        "newToday": [0, 0],
        "timeToday": [0, 0],
        "collapsed": False,
        "browserCollapsed": False,
        "desc": "",
        "dyn": 0,
        "conf": 1,
        "extendNew": 0,
        "extendRev": 0,
    }


SCHEMA = """
CREATE TABLE col (id integer PRIMARY KEY, crt integer NOT NULL, mod integer NOT NULL, scm integer NOT NULL,
  ver integer NOT NULL, dty integer NOT NULL, usn integer NOT NULL, ls integer NOT NULL, conf text NOT NULL,
  models text NOT NULL, decks text NOT NULL, dconf text NOT NULL, tags text NOT NULL);
CREATE TABLE notes (id integer PRIMARY KEY, guid text NOT NULL, mid integer NOT NULL, mod integer NOT NULL,
  usn integer NOT NULL, tags text NOT NULL, flds text NOT NULL, sfld integer NOT NULL, csum integer NOT NULL,
  flags integer NOT NULL, data text NOT NULL);
CREATE TABLE cards (id integer PRIMARY KEY, nid integer NOT NULL, did integer NOT NULL, ord integer NOT NULL,
  mod integer NOT NULL, usn integer NOT NULL, type integer NOT NULL, queue integer NOT NULL, due integer NOT NULL,
  ivl integer NOT NULL, factor integer NOT NULL, reps integer NOT NULL, lapses integer NOT NULL, left integer NOT NULL,
  odue integer NOT NULL, odid integer NOT NULL, flags integer NOT NULL, data text NOT NULL);
CREATE TABLE revlog (id integer PRIMARY KEY, cid integer NOT NULL, usn integer NOT NULL, ease integer NOT NULL,
  ivl integer NOT NULL, lastIvl integer NOT NULL, factor integer NOT NULL, time integer NOT NULL, type integer NOT NULL);
CREATE TABLE graves (usn integer NOT NULL, oid integer NOT NULL, type integer NOT NULL);
CREATE INDEX ix_notes_usn on notes (usn);
CREATE INDEX ix_cards_usn on cards (usn);
CREATE INDEX ix_revlog_usn on revlog (usn);
CREATE INDEX ix_cards_nid on cards (nid);
CREATE INDEX ix_cards_sched on cards (did, queue, due);
CREATE INDEX ix_revlog_cid on revlog (cid);
CREATE INDEX ix_notes_csum on notes (csum);
"""


def create_empty_db(path, tts_lang=None):
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    models = {}
    for model in (basic_model(tts_lang), cloze_model(tts_lang)):
        models[str(model["id"])] = model
    decks = {"1": deck_entry(1, "Default")}
    dconf = {
        "1": {
            "id": 1,
            "name": "Default",
            "mod": now_s(),
            "usn": -1,
            "maxTaken": 60,
            "autoplay": True,
            "timer": 0,
            "replayq": True,
            "dyn": False,
            "new": {"bury": False, "delays": [1.0, 10.0], "initialFactor": 2500, "ints": [1, 4, 0], "order": 1, "perDay": 20},
            "rev": {"bury": False, "ease4": 1.3, "ivlFct": 1.0, "maxIvl": 36500, "perDay": 200, "hardFactor": 1.2},
            "lapse": {"delays": [10.0], "leechAction": 1, "leechFails": 8, "minInt": 1, "mult": 0.0},
        }
    }
    conf = {"nextPos": 1, "schedVer": 2, "curModel": next(iter(models))}
    con.execute(
        "insert into col values (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (1, now_s() // 86400 * 86400, now_s(), now_s() * 1000, 11, 0, -1, 0, json.dumps(conf), json.dumps(models), json.dumps(decks), json.dumps(dconf), "{}"),
    )
    con.commit()
    return con, []


def prepare_db(reference, build_dir, tts_lang=None):
    """Return (connection, db_path, meta_bytes, preferred_model_ids)."""
    db_path = build_dir / "collection.anki21"
    meta = bytes.fromhex("0802")  # protobuf PackageMetadata{version: LEGACY_2}
    if not reference:
        con, preferred = create_empty_db(db_path, tts_lang=tts_lang)
        return con, db_path, meta, preferred

    if tts_lang:
        print("warning: --tts-lang ignored for reference deck models; reference templates are preserved unmodified", file=sys.stderr)

    with zipfile.ZipFile(reference) as zf:
        names = set(zf.namelist())
        try:
            member = collection_member(names)
        except ValueError as exc:
            raise SystemExit(f"reference {reference}: {exc}")
        db_path.write_bytes(zf.read(member))
        if "meta" in names and zf.read("meta") not in (b"", b"{}"):
            meta = zf.read("meta")
    con = sqlite3.connect(db_path)
    # Prefer the note types the reference deck actually uses, most-used first.
    preferred = [mid for (mid,) in con.execute("select mid from notes group by mid order by count(*) desc")]
    for table in ("notes", "cards", "revlog", "graves"):
        con.execute(f"delete from {table}")
    decks = json.loads(con.execute("select decks from col").fetchone()[0])
    kept = {"1": decks.get("1") or deck_entry(1, "Default")}
    con.execute("update col set decks=? where id=1", (json.dumps(kept, ensure_ascii=False),))
    con.commit()
    return con, db_path, meta, preferred


class ModelPicker:
    def __init__(self, con, preferred, default_name=None, tts_lang=None):
        self.con = con
        self.models = json.loads(con.execute("select models from col").fetchone()[0])
        self.preferred = [str(m) for m in preferred]
        self.default_name = default_name
        self.tts_lang = tts_lang
        self.dirty = False
        if default_name and not self.by_name(default_name):
            raise SystemExit(f"model not found: {default_name} (available: {', '.join(self.names())})")

    def names(self):
        return [m.get("name") for m in self.models.values()]

    def by_name(self, name):
        for model in self.models.values():
            if model.get("name") == name:
                return model
        return None

    def ordered(self):
        seen = [m for m in self.preferred if m in self.models]
        return [self.models[m] for m in seen] + [m for k, m in self.models.items() if k not in seen]

    def pick(self, card, idx):
        name = card.get("model") or card.get("note_type")
        if name:
            model = self.by_name(name)
            if not model:
                raise SystemExit(f"card {idx}: model not found: {name} (available: {', '.join(self.names())})")
            return model
        want_cloze = is_cloze_card(card)
        if self.default_name:
            model = self.by_name(self.default_name)
            if bool(model.get("type") == 1) == want_cloze:
                return model
        for model in self.ordered():
            if bool(model.get("type") == 1) == want_cloze:
                return model
        model = cloze_model(self.tts_lang) if want_cloze else basic_model(self.tts_lang)
        self.models[str(model["id"])] = model
        self.dirty = True
        return model

    def save(self):
        if self.dirty:
            self.con.execute("update col set models=? where id=1", (json.dumps(self.models, ensure_ascii=False),))


def ensure_decks(con, deck_name, cards):
    decks = json.loads(con.execute("select decks from col").fetchone()[0])
    path_to_id = {d.get("name"): int(did) for did, d in decks.items()}
    used_ids = set(path_to_id.values())

    def get(full):
        if full not in path_to_id:
            did = stable_id(f"deck:{full}")
            while did in used_ids:
                did += 1
            used_ids.add(did)
            decks[str(did)] = deck_entry(did, full)
            path_to_id[full] = did
        return path_to_id[full]

    get(deck_name)
    ids = []
    for card in cards:
        raw = clean(card.get("deck_path") or card.get("deck") or deck_name).strip(":")
        full = raw if raw == deck_name or raw.startswith(deck_name + "::") else f"{deck_name}::{raw}"
        ids.append(get(full))
    con.execute("update col set decks=?, mod=?, scm=? where id=1", (json.dumps(decks, ensure_ascii=False), now_s(), now_s() * 1000))
    return ids


# ---------------------------------------------------------------- fields


def format_value(value, name, as_html):
    value = clean(value)
    if as_html or name in RAW_FIELDS or MEDIA_ONLY_RE.fullmatch(value):
        return value
    return html_text(value)


def field_values_for_model(card, field_names, model_type=0):
    """Map a card dict onto the model's field list. Plain text is HTML-escaped unless `html: true`."""
    as_html = bool(card.get("html"))
    aliases = {
        "Word": ["word", "term", "front"],
        "Phonetic": ["phonetic", "pronunciation"],
        "Definition": ["definition", "meaning", "back", "answer"],
        "Audio": ["audio"],
        "Eudic": ["eudic"],
        "MetaInfo": ["meta", "source"],
        "NoteField": ["note", "extra"],
        "Level": ["level"],
        "WordForm": ["word_form", "forms"],
        "SimpleDef": ["simple_def", "definition", "back"],
        "ExampleSentence": ["example_sentence", "example"],
        "CardType": ["type"],
        "Front": ["front"],
        "Back": ["back"],
        "Source": ["source"],
        "Extra": ["extra", "note"],
        "Image": ["image"],
        "Text": ["text"],
    }
    fmt = (lambda v: clean(v)) if as_html else html_text
    computed = {
        "type": clean(card.get("type", "cloze" if model_type == 1 else "qa")),
        "front": fmt(card_front(card)),
        "back": fmt(card_back(card)),
        "text": fmt(first_of(card, "text", "cloze") or card_front(card)),
        "source": card_source(card, as_html),
        "audio": clean(card.get("audio")),
        "image": clean(card.get("image")),
        "extra": fmt(first_of(card, "extra", "note")),
    }
    lower_card = {k.lower(): k for k in card}
    values = []
    for i, name in enumerate(field_names):
        value = ""
        if name in card:
            value = format_value(card[name], name, as_html)
        elif name.lower() in lower_card and name.lower() not in computed:
            value = format_value(card[lower_card[name.lower()]], name, as_html)
        else:
            for alias in aliases.get(name, []):
                if computed.get(alias):
                    value = computed[alias]
                    break
                if card.get(alias) not in (None, ""):
                    value = format_value(card[alias], name, as_html)
                    break
        if not value and model_type == 0:
            if i == 0:
                value = computed["front"]
            elif i == 1:
                value = computed["back"]
        if not value and model_type == 1 and i == 0:
            value = computed["text"]
        values.append(value)

    # Preserve vocab metadata (phonetic, example, word forms, translation, level) when
    # the target model lacks dedicated fields for them.
    lower_fields = {f.lower() for f in field_names}
    vocab_parts = []
    for model_field, aliases_list, label in VOCAB_EXTRA_FIELDS:
        if model_field.lower() in lower_fields:
            continue
        raw_val = first_of(card, *aliases_list)
        if not raw_val:
            continue
        rendered = clean(raw_val) if as_html else html_text(raw_val)
        vocab_parts.append(f"{label}: {rendered}")
    if vocab_parts:
        joined = "<br>".join(vocab_parts)
        for target_name in ("Extra", "NoteField", "Back"):
            if target_name in field_names:
                idx = field_names.index(target_name)
                values[idx] = f"{values[idx]}<br>{joined}" if values[idx] else joined
                break
    return values


def template_fields(qfmt):
    names = set()
    for raw in TEMPLATE_FIELD_RE.findall(qfmt):
        name = raw.strip().split(":")[-1].strip()
        if name and name != "FrontSide":
            names.add(name)
    return names


def field_non_empty(value):
    return bool(strip_html(value) or media_refs(value))


def eval_conditionals(qfmt, by_name):
    """Strip conditional blocks whose condition evaluates to false (supports nesting)."""
    def replace(match):
        kind, field_name, body = match.group(1), match.group(2).strip(), match.group(3)
        present = field_non_empty(by_name.get(field_name, ""))
        keep = present if kind == "#" else not present
        return body if keep else ""

    prev = None
    cur = qfmt
    while cur != prev:
        prev = cur
        cur = COND_BLOCK_RE.sub(replace, cur)
    return cur


def card_ords(model, fields, field_names):
    """Which cards Anki would generate for this note (approximation of Anki's rules)."""
    if model.get("type") == 1:
        nums = set()
        for value in fields:
            nums.update(int(n) for n in CLOZE_RE.findall(value))
        return sorted(n - 1 for n in nums if n > 0)
    by_name = dict(zip(field_names, fields))
    ords = []
    for tmpl in model.get("tmpls", []):
        active_qfmt = eval_conditionals(tmpl.get("qfmt", ""), by_name)
        referenced = template_fields(active_qfmt) - {"CardType", "Tags", "Deck", "Subdeck", "Card", "Type"}
        if any(field_non_empty(by_name.get(name, "")) for name in referenced):
            ords.append(tmpl.get("ord", 0))
    return ords


# ---------------------------------------------------------------- media


class MediaStore:
    def __init__(self, media_dir):
        self.media_dir = media_dir
        self.map = {}  # zip key -> name
        self.hashes = {}  # name -> sha1

    def names(self):
        return set(self.map.values())

    def _write(self, name, data):
        key = str(len(self.map))
        (self.media_dir / key).write_bytes(data)
        self.map[key] = name
        self.hashes[name] = hashlib.sha1(data).hexdigest()

    def add_bytes(self, data, desired):
        name = safe_media_name(desired)
        digest = hashlib.sha1(data).hexdigest()
        if name in self.hashes:
            if self.hashes[name] == digest:
                return name
            stem, dot, ext = name.rpartition(".")
            name = f"{stem}-{digest[:8]}.{ext}" if dot else f"{name}-{digest[:8]}"
            if name in self.hashes:
                return name
        self._write(name, data)
        return name

    def add_file(self, path, desired=None):
        source = Path(path)
        if not source.is_file():
            raise SystemExit(f"media file not found: {source}")
        return self.add_bytes(source.read_bytes(), desired or source.name)


def rename_refs(fields, old, new):
    if old == new:
        return fields
    old_variants = {old, html.escape(old, quote=True)}
    out = []
    for value in fields:
        for variant in old_variants:
            value = value.replace(f"[sound:{variant}]", f"[sound:{new}]")
            value = value.replace(f'src="{variant}"', f'src="{new}"').replace(f"src='{variant}'", f"src='{new}'")
        out.append(value)
    return out


def seed_reference_media(reference, store, needed_names, models=None):
    """Copy media from the reference package that the new deck needs.

    Includes media referenced by fields, `_`-prefixed template assets (Anki's
    convention for fonts/scripts used by templates), .svg/.css files, and any
    media filename referenced in a model's CSS or template markup.
    """
    if not reference:
        return
    template_chunks = []
    for model in (models or {}).values():
        template_chunks.append(model.get("css", ""))
        for tmpl in model.get("tmpls", []):
            template_chunks.append(tmpl.get("qfmt", ""))
            template_chunks.append(tmpl.get("afmt", ""))
    template_text = "\n".join(template_chunks)
    with zipfile.ZipFile(reference) as zf:
        ref_media = read_media_map(zf)
        members = set(zf.namelist())
        for key, name in ref_media.items():
            wanted = (
                name in needed_names
                or name.startswith("_")
                or name.lower().endswith((".svg", ".css"))
                or (bool(name) and name in template_text)
            )
            if wanted and name not in store.names() and key in members:
                store._write(name, zf.read(key))


# ---------------------------------------------------------------- packaging


def create_legacy_stub_db(path):
    """Create a tiny v11 SQLite stub for collection.anki2 (mirrors Anki's legacy=True export)."""
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    try:
        con.executescript(SCHEMA)
        stub_model = make_model(
            "PDF to Anki Cards Stub",
            ["Front", "Back"],
            0,
            [template("Card 1", 0, "{{Front}}", "{{FrontSide}}<hr id=\"answer\">{{Back}}")],
        )
        decks = {"1": deck_entry(1, "Default")}
        dconf = {
            "1": {
                "id": 1,
                "name": "Default",
                "mod": now_s(),
                "usn": -1,
                "maxTaken": 60,
                "autoplay": True,
                "timer": 0,
                "replayq": True,
                "dyn": False,
                "new": {"bury": False, "delays": [1.0, 10.0], "initialFactor": 2500, "ints": [1, 4, 0], "order": 1, "perDay": 20},
                "rev": {"bury": False, "ease4": 1.3, "ivlFct": 1.0, "maxIvl": 36500, "perDay": 200, "hardFactor": 1.2},
                "lapse": {"delays": [10.0], "leechAction": 1, "leechFails": 8, "minInt": 1, "mult": 0.0},
            }
        }
        conf = {"nextPos": 2, "schedVer": 2, "curModel": str(stub_model["id"])}
        con.execute(
            "insert into col values (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (1, now_s() // 86400 * 86400, now_s(), now_s() * 1000, 11, 0, -1, 0, json.dumps(conf), json.dumps({str(stub_model["id"]): stub_model}), json.dumps(decks), json.dumps(dconf), "{}"),
        )
        con.execute(
            "insert into notes values (?,?,?,?,?,?,?,?,?,?,?)",
            (1, guid_for("pdf-to-anki-legacy-stub"), stub_model["id"], now_s(), -1, "", f"{LEGACY_STUB_TEXT}{FIELD_SEP}", LEGACY_STUB_TEXT, checksum(LEGACY_STUB_TEXT), 0, ""),
        )
        con.execute(
            "insert into cards values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (1, 1, 1, 0, now_s(), -1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, "{}"),
        )
        con.commit()
    finally:
        con.close()


def package_apkg(out, build_dir, db_path, meta, store):
    legacy = build_dir / "collection.anki2"
    create_legacy_stub_db(legacy)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out.with_name(out.name + ".tmp")
    with zipfile.ZipFile(tmp_out, "w") as zf:
        zf.writestr("meta", meta, compress_type=zipfile.ZIP_STORED)
        zf.write(db_path, "collection.anki21", compress_type=zipfile.ZIP_DEFLATED)
        zf.write(legacy, "collection.anki2", compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("media", json.dumps(store.map, ensure_ascii=False), compress_type=zipfile.ZIP_STORED)
        for key in store.map:
            zf.write(store.media_dir / key, key, compress_type=zipfile.ZIP_STORED)
    tmp_out.replace(out)


def build(args):
    raw, cards = read_cards_raw(args.cards)
    if not cards:
        raise SystemExit("no cards to build")
    tts_lang = args.tts_lang or (raw.get("anki_tts", {}).get("lang") if isinstance(raw, dict) and isinstance(raw.get("anki_tts"), dict) else None)
    out = Path(args.out)

    if args.workdir:
        build_dir = Path(args.workdir) / "build"
        if build_dir.exists():
            shutil.rmtree(build_dir)
        tmp_ctx = None
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="pdf-to-anki-")
        build_dir = Path(tmp_ctx.name) / "build"
    media_dir = build_dir / "media_files"
    media_dir.mkdir(parents=True, exist_ok=True)

    try:
        con, db_path, meta, preferred = prepare_db(args.reference, build_dir, tts_lang=tts_lang)
        try:
            summary = fill_collection(con, cards, args, media_dir, out, db_path, meta, preferred, build_dir, tts_lang=tts_lang)
        finally:
            con.close()
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()
    return summary


def fill_collection(con, cards, args, media_dir, out, db_path, meta, preferred, build_dir, tts_lang=None):
    picker = ModelPicker(con, preferred, args.model_name, tts_lang=tts_lang)
    deck_ids = ensure_decks(con, args.deck_name, cards)
    store = MediaStore(media_dir)
    errors, warnings = [], []
    notes = []

    for idx, card in enumerate(cards, start=1):
        model = picker.pick(card, idx)
        field_names = [f["name"] for f in model.get("flds", [])]
        fields = field_values_for_model(card, field_names, model.get("type", 0))
        media_items = card.get("media", [])
        if isinstance(media_items, dict):
            media_items = [media_items]
        for item in media_items if isinstance(media_items, list) else []:
            if isinstance(item, str):
                item = {"path": item}
            if not item.get("path"):
                errors.append(f"card {idx}: media item without path")
                continue
            path = Path(item["path"])
            if not path.is_absolute():
                path = Path(args.cards).resolve().parent / path if not path.exists() else path
            desired = item.get("name") or path.name
            name = store.add_file(path, desired)
            fields = rename_refs(fields, desired, name)
            kind = item.get("kind") or ("image" if Path(name).suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"} else "audio")
            target = "Audio" if kind == "audio" else "Image" if kind == "image" else None
            if target in field_names and not fields[field_names.index(target)]:
                fields[field_names.index(target)] = f"[sound:{name}]" if kind == "audio" else f'<img src="{html.escape(name)}">'
        first = strip_html(fields[0]) if fields else ""
        if not first and not media_refs(fields[0] if fields else ""):
            errors.append(f"card {idx}: first field '{field_names[0] if field_names else '?'}' is empty")
            continue
        ords = card_ords(model, fields, field_names)
        if not ords:
            hint = "no {{c1::...}} deletion found" if model.get("type") == 1 else "no template would produce a card"
            errors.append(f"card {idx}: {hint}")
            continue
        if model.get("type", 0) == 0 and len(fields) >= 2:
            back_idx = field_names.index("Back") if "Back" in field_names else 1
            if not field_non_empty(fields[back_idx]):
                warnings.append(f"card {idx}: back field '{field_names[back_idx]}' is empty")
        notes.append((idx, card, model, field_names, fields, ords))

    needed = set()
    for _, _, _, _, fields, _ in notes:
        for value in fields:
            needed.update(media_refs(value))
    seed_reference_media(args.reference, store, needed, picker.models)
    available = store.names()
    for idx, _, _, _, fields, _ in notes:
        missing = sorted({ref for value in fields for ref in media_refs(value)} - available)
        if missing:
            msg = f"card {idx}: media referenced but not provided: {', '.join(missing)}"
            (warnings if args.allow_missing_media else errors).append(msg)

    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    if errors:
        for e in errors[:50]:
            print(f"error: {e}", file=sys.stderr)
        if len(errors) > 50:
            print(f"error: ... and {len(errors) - 50} more", file=sys.stderr)
        raise SystemExit(f"build failed: {len(errors)} problem(s) in {args.cards}")

    picker.save()
    base_id = int(time.time() * 1000)
    card_id = base_id
    seen_guids = {}
    card_count = 0
    for pos, (idx, card, model, field_names, fields, ords) in enumerate(notes, start=1):
        explicit = card.get("guid") or card.get("id")
        guid_src = f"id:{explicit}" if explicit not in (None, "") else f"{model['name']}:{strip_html(fields[0])}"
        guid = card.get("guid") if card.get("guid") else guid_for(guid_src)
        if guid in seen_guids:
            print(f"warning: card {idx} duplicates card {seen_guids[guid]} (same first field); kept as a separate note", file=sys.stderr)
            guid = guid_for(f"{guid_src}#{idx}")
        seen_guids[guid] = idx
        sortf = model.get("sortf", 0) if model.get("sortf", 0) < len(fields) else 0
        nid = base_id + pos
        con.execute(
            "insert into notes values (?,?,?,?,?,?,?,?,?,?,?)",
            (nid, guid, int(model["id"]), now_s(), -1, card_tags(card, args.tag or []), FIELD_SEP.join(fields), strip_html(fields[sortf]), checksum(strip_html(fields[0])), 0, ""),
        )
        for ord_ in ords:
            card_id += 1
            card_count += 1
            con.execute(
                "insert into cards values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (card_id, nid, deck_ids[idx - 1], ord_, now_s(), -1, 0, 0, pos, 0, 0, 0, 0, 0, 0, 0, 0, "{}"),
            )
    conf = json.loads(con.execute("select conf from col").fetchone()[0])
    conf["nextPos"] = len(notes) + 1
    con.execute("update col set conf=? where id=1", (json.dumps(conf),))
    con.commit()

    package_apkg(out, build_dir, db_path, meta, store)
    return {"out": str(out), "notes": len(notes), "cards": card_count, "decks": len(set(deck_ids)), "media": len(store.map)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build an Anki .apkg from structured card JSON.")
    parser.add_argument("--cards", required=True, help="card JSON (list, or object with a `cards` list)")
    parser.add_argument("--out", required=True, help="output .apkg path")
    parser.add_argument("--reference", help="existing .apkg whose note types/CSS/media to reuse")
    parser.add_argument("--deck-name", default="PDF to Anki Cards")
    parser.add_argument("--model-name", help="note type to use by default (cards may override with `model`)")
    parser.add_argument("--tag", action="append", help="extra tag added to every note (repeatable)")
    parser.add_argument("--tts-lang", help="inject Anki-native {{tts <lang>:...}} into built-in templates")
    parser.add_argument("--allow-missing-media", action="store_true", help="warn instead of failing on unresolved media refs")
    parser.add_argument("--workdir", help="keep intermediate files here (default: temp dir, removed afterwards)")
    args = parser.parse_args(argv)

    summary = build(args)
    print(f"created={summary['out']}")
    print(f"notes={summary['notes']} cards={summary['cards']} decks={summary['decks']} media={summary['media']}")


if __name__ == "__main__":
    main()
