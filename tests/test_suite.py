import hashlib
import importlib.util
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from _common import FIELD_SEP, checksum, open_apkg_collection, read_media_map, strip_html  # noqa: E402

HAS_FITZ = importlib.util.find_spec("fitz") is not None
HAS_NODE = shutil.which("node") is not None

PNG_1X1_A = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)
PNG_1X1_B = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c63f8cfc0f01f00050001ff8999411d0000000049454e44ae426082"
)


def run_py(script, *args, check=True):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *map(str, args)],
        capture_output=True,
        text=True,
        check=check,
    )


def read_apkg(path):
    with zipfile.ZipFile(path) as zf:
        meta = zf.read("meta").hex() if "meta" in zf.namelist() else None
        media = read_media_map(zf)
        with open_apkg_collection(zf) as (con, _member):
            col = con.execute("select models, decks, dconf from col").fetchone()
            models = json.loads(col[0])
            decks = json.loads(col[1])
            dconf = json.loads(col[2])
            notes = con.execute("select id, guid, mid, tags, flds, sfld, csum from notes order by id").fetchall()
            cards = con.execute("select id, nid, did, ord, due from cards order by id").fetchall()
    return {"meta": meta, "media": media, "models": models, "decks": decks, "dconf": dconf, "notes": notes, "cards": cards}


def make_reference_apkg(path):
    """Create a reference .apkg with an optional-reverse model and CSS/template media."""
    with tempfile.TemporaryDirectory() as td:
        db_path = Path(td) / "collection.anki21"
        con = sqlite3.connect(db_path)
        con.executescript(
            """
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
            """
        )
        mid = 1234567890123
        model = {
            "id": mid,
            "name": "Optional Reverse Custom",
            "type": 0,
            "mod": 0,
            "usn": -1,
            "sortf": 0,
            "did": None,
            "flds": [
                {"name": n, "ord": i, "sticky": False, "rtl": False, "font": "Arial", "size": 20, "description": "", "plainText": False, "collapsed": False, "excludeFromSearch": False, "media": []}
                for i, n in enumerate(["Front", "Back", "Add Reverse", "Audio"])
            ],
            "tmpls": [
                {"name": "Forward", "ord": 0, "qfmt": "{{Front}}{{Audio}}", "afmt": "{{FrontSide}}<hr>{{Back}}", "bqfmt": "", "bafmt": "", "did": None, "bfont": "", "bsize": 0},
                {"name": "Reverse", "ord": 1, "qfmt": "{{Back}}", "afmt": "{{FrontSide}}<hr>{{Front}}", "bqfmt": "", "bafmt": "", "did": None, "bfont": "", "bsize": 0},
                {"name": "Optional", "ord": 2, "qfmt": "{{#Add Reverse}}{{Back}} (opt){{/Add Reverse}}", "afmt": "{{FrontSide}}<hr>{{Front}}", "bqfmt": "", "bafmt": "", "did": None, "bfont": "", "bsize": 0},
            ],
            "css": ".card { background-image: url('bgref.png'); }",
            "req": [[0, "any", [0]], [1, "any", [1]], [2, "all", [1, 2]]],
            "tags": [],
            "vers": [],
        }
        decks = {"1": {"id": 1, "name": "Default", "mod": 0, "usn": -1, "lrnToday": [0, 0], "revToday": [0, 0], "newToday": [0, 0], "timeToday": [0, 0], "collapsed": False, "browserCollapsed": False, "desc": "", "dyn": 0, "conf": 1, "extendNew": 0, "extendRev": 0}}
        dconf = {"1": {"id": 1, "name": "Default", "mod": 0, "usn": -1, "maxTaken": 60, "autoplay": True, "timer": 0, "replayq": True, "dyn": False}}
        con.execute("insert into col values (1,0,0,0,11,0,-1,0,?,?,?,?,?)", (json.dumps({"nextPos": 1, "schedVer": 2}), json.dumps({str(mid): model}), json.dumps(decks), json.dumps(dconf), "{}"))
        con.execute(
            "insert into notes values (1,'refg1',?,0,-1,' ','hello\x1fworld\x1f\x1f[sound:hello.wav]','hello',?,0,'')",
            (mid, checksum("hello")),
        )
        con.execute("insert into cards values (2,1,1,0,0,-1,0,0,1,0,0,0,0,0,0,0,0,'{}')")
        con.commit()
        con.close()

        media = {"0": "_custom_font.ttf", "1": "bgref.png", "2": "hello.wav", "3": "unused.bin"}
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("meta", bytes.fromhex("0802"))
            zf.write(db_path, "collection.anki21")
            zf.write(db_path, "collection.anki2")
            zf.writestr("media", json.dumps(media))
            zf.writestr("0", b"FONTDATA")
            zf.writestr("1", PNG_1X1_A)
            zf.writestr("2", b"RIFFFAKEWAVE")
            zf.writestr("3", b"UNUSED")


class PdfToAnkiTests(unittest.TestCase):
    def test_sample_build_and_validate(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "sample.apkg"
            res = run_py("build_apkg.py", "--cards", ROOT / "examples" / "cards.sample.json", "--out", out, "--deck-name", "Ex")
            self.assertIn("notes=2 cards=2", res.stdout)
            val = run_py("validate_apkg.py", out, "--json")
            report = json.loads(val.stdout)
            self.assertTrue(report["ok"], report)
            self.assertEqual(report["meta_hex"], "0802")

            data = read_apkg(out)
            self.assertEqual([n[5] for n in data["notes"]], ["What is active recall?", "osmotic pressure"])
            self.assertEqual(data["notes"][0][6], checksum("What is active recall?"))
            self.assertIn("new", data["dconf"]["1"])
            self.assertIn("rev", data["dconf"]["1"])
            self.assertIn("lapse", data["dconf"]["1"])

    def test_deterministic_ids_and_guids_and_duplicates(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            c1 = [{"front": "Alpha", "back": "A", "id": "alpha-1"}, {"front": "Beta", "back": "B"}]
            c2 = [{"front": "Beta", "back": "B"}, {"front": "Alpha", "back": "A", "id": "alpha-1"}]
            (t / "c1.json").write_text(json.dumps(c1), encoding="utf-8")
            (t / "c2.json").write_text(json.dumps(c2), encoding="utf-8")
            run_py("build_apkg.py", "--cards", t / "c1.json", "--out", t / "a.apkg", "--deck-name", "D")
            run_py("build_apkg.py", "--cards", t / "c2.json", "--out", t / "b.apkg", "--deck-name", "D")
            da, db = read_apkg(t / "a.apkg"), read_apkg(t / "b.apkg")
            self.assertEqual(set(da["models"].keys()), set(db["models"].keys()))
            guids_a = {n[5]: n[1] for n in da["notes"]}
            guids_b = {n[5]: n[1] for n in db["notes"]}
            self.assertEqual(guids_a, guids_b)

            dup = [{"front": "Same", "back": "1"}, {"front": "Same", "back": "2"}]
            (t / "dup.json").write_text(json.dumps(dup), encoding="utf-8")
            res = run_py("build_apkg.py", "--cards", t / "dup.json", "--out", t / "dup.apkg", "--deck-name", "D")
            self.assertIn("duplicates", res.stderr.lower())
            self.assertEqual(len(read_apkg(t / "dup.apkg")["notes"]), 2)

    def test_native_cloze_and_mixed_deck(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            cards = [
                {"type": "qa", "front": "Q1", "back": "A1"},
                {"type": "cloze", "text": "{{c1::Paris}} is the capital of {{c2::France}}."},
            ]
            (t / "cards.json").write_text(json.dumps(cards), encoding="utf-8")
            run_py("build_apkg.py", "--cards", t / "cards.json", "--out", t / "mix.apkg", "--deck-name", "Mix")
            data = read_apkg(t / "mix.apkg")
            self.assertEqual(len(data["notes"]), 2)
            self.assertEqual(len(data["cards"]), 3)
            cloze_models = [m for m in data["models"].values() if m.get("type") == 1]
            self.assertEqual(len(cloze_models), 1)
            self.assertEqual(cloze_models[0].get("req"), [])
            cloze_ords = sorted(c[3] for c in data["cards"] if c[1] == data["notes"][1][0])
            self.assertEqual(cloze_ords, [0, 1])

            run_py("validate_apkg.py", t / "mix.apkg")

            bad = [{"type": "cloze", "text": "No deletion here"}]
            (t / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
            res = run_py("build_apkg.py", "--cards", t / "bad.json", "--out", t / "bad.apkg", check=False)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("no {{c1::...}}", res.stderr)

    def test_reference_multi_template_media_and_anki21b_refusal(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            ref = t / "ref.apkg"
            make_reference_apkg(ref)

            cards = [
                {"Front": "one", "Back": "uno"},
                {"Front": "two", "Back": "dos", "Add Reverse": "y"},
            ]
            (t / "cards.json").write_text(json.dumps(cards), encoding="utf-8")
            out = t / "out.apkg"
            run_py("build_apkg.py", "--cards", t / "cards.json", "--reference", ref, "--out", out, "--deck-name", "RefTest")
            data = read_apkg(out)
            self.assertEqual(len(data["notes"]), 2)
            n1_ords = sorted(c[3] for c in data["cards"] if c[1] == data["notes"][0][0])
            n2_ords = sorted(c[3] for c in data["cards"] if c[1] == data["notes"][1][0])
            self.assertEqual(n1_ords, [0, 1])
            self.assertEqual(n2_ords, [0, 1, 2])
            media_names = set(data["media"].values())
            self.assertIn("_custom_font.ttf", media_names)
            self.assertIn("bgref.png", media_names)
            self.assertNotIn("unused.bin", media_names)
            run_py("validate_apkg.py", out)

            bad_ref = t / "newfmt.apkg"
            with zipfile.ZipFile(bad_ref, "w") as zf:
                zf.writestr("collection.anki21b", b"fakezstd")
            res = run_py("build_apkg.py", "--cards", t / "cards.json", "--reference", bad_ref, "--out", t / "fail.apkg", check=False)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("Support older Anki versions", res.stderr)

    def test_html_escaping_consistency(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            img = t / "pic.png"
            img.write_bytes(PNG_1X1_A)
            cards = [
                {"front": "<b>x</b>", "back": "a & b"},
                {"Front": "<b>y</b>", "Back": "c < d"},
                {"front": "<b>z</b>", "back": "<i>ok</i>", "html": True, "image": '<img src="pic.png">', "media": [{"path": str(img), "name": "pic.png", "kind": "image"}]},
            ]
            (t / "cards.json").write_text(json.dumps(cards), encoding="utf-8")
            run_py("build_apkg.py", "--cards", t / "cards.json", "--out", t / "esc.apkg")
            data = read_apkg(t / "esc.apkg")
            f0 = data["notes"][0][4].split(FIELD_SEP)
            f1 = data["notes"][1][4].split(FIELD_SEP)
            f2 = data["notes"][2][4].split(FIELD_SEP)
            self.assertEqual(f0[0], "&lt;b&gt;x&lt;/b&gt;")
            self.assertEqual(f1[0], "&lt;b&gt;y&lt;/b&gt;")
            self.assertEqual(f2[0], "<b>z</b>")
            self.assertEqual(f2[6], '<img src="pic.png">')

    def test_media_dedup_collision_missing_and_workdir_reuse(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            d1, d2 = t / "d1", t / "d2"
            d1.mkdir()
            d2.mkdir()
            (d1 / "same.png").write_bytes(PNG_1X1_A)
            (d2 / "same.png").write_bytes(PNG_1X1_B)
            (d1 / "dup.png").write_bytes(PNG_1X1_A)
            cards = [
                {"front": "A", "back": "1", "image": '<img src="same.png">', "media": [{"path": str(d1 / "same.png"), "name": "same.png"}]},
                {"front": "B", "back": "2", "image": '<img src="same.png">', "media": [{"path": str(d2 / "same.png"), "name": "same.png"}]},
                {"front": "C", "back": "3", "media": [{"path": str(d1 / "dup.png"), "name": "same.png"}]},
            ]
            (t / "cards.json").write_text(json.dumps(cards), encoding="utf-8")
            wd = t / "wd"
            run_py("build_apkg.py", "--cards", t / "cards.json", "--out", t / "m1.apkg", "--workdir", wd)
            run_py("build_apkg.py", "--cards", t / "cards.json", "--out", t / "m2.apkg", "--workdir", wd)
            data = read_apkg(t / "m2.apkg")
            self.assertEqual(len(data["media"]), 2)
            expected_renamed = f"same-{hashlib.sha1(PNG_1X1_B).hexdigest()[:8]}.png"
            self.assertIn("same.png", data["media"].values())
            self.assertIn(expected_renamed, data["media"].values())
            self.assertIn(expected_renamed, data["notes"][1][4])
            run_py("validate_apkg.py", t / "m2.apkg")

            missing = [{"front": "Q", "back": "A", "audio": "[sound:ghost.mp3]"}]
            (t / "miss.json").write_text(json.dumps(missing), encoding="utf-8")
            fail = run_py("build_apkg.py", "--cards", t / "miss.json", "--out", t / "miss.apkg", check=False)
            self.assertNotEqual(fail.returncode, 0)
            warn = run_py("build_apkg.py", "--cards", t / "miss.json", "--out", t / "miss.apkg", "--allow-missing-media")
            self.assertIn("ghost.mp3", warn.stderr)
            vfail = run_py("validate_apkg.py", t / "miss.apkg", check=False)
            self.assertNotEqual(vfail.returncode, 0)

    def test_validate_negative_cases(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            corrupt = t / "corrupt.apkg"
            corrupt.write_bytes(b"not a zip")
            self.assertNotEqual(run_py("validate_apkg.py", corrupt, check=False).returncode, 0)

            base = t / "base.apkg"
            run_py("build_apkg.py", "--cards", ROOT / "examples" / "cards.sample.json", "--out", base)

            missing_zip_key = t / "missing_key.apkg"
            with zipfile.ZipFile(base) as src, zipfile.ZipFile(missing_zip_key, "w") as dst:
                for name in src.namelist():
                    data = json.dumps({"0": "gone.mp3"}).encode() if name == "media" else src.read(name)
                    dst.writestr(name, data)
            self.assertNotEqual(run_py("validate_apkg.py", missing_zip_key, check=False).returncode, 0)

            bad_flds = t / "bad_flds.apkg"
            db_tmp = t / "tmp.anki21"
            with zipfile.ZipFile(base) as src:
                db_tmp.write_bytes(src.read("collection.anki21"))
                con = sqlite3.connect(db_tmp)
                con.execute("update notes set flds='only_one_field'")
                con.commit()
                con.close()
                with zipfile.ZipFile(bad_flds, "w") as dst:
                    for name in src.namelist():
                        dst.writestr(name, db_tmp.read_bytes() if name == "collection.anki21" else src.read(name))
            v = run_py("validate_apkg.py", bad_flds, "--json", check=False)
            self.assertNotEqual(v.returncode, 0)
            self.assertTrue(any("field count mismatch" in e for e in json.loads(v.stdout)["errors"]))

    def test_inspect_apkg(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            cards = [
                {"type": "qa", "front": "Q", "back": "A"},
                {"type": "cloze", "text": "{{c1::Cloze}} item"},
            ]
            (t / "cards.json").write_text(json.dumps(cards), encoding="utf-8")
            apkg = t / "deck.apkg"
            run_py("build_apkg.py", "--cards", t / "cards.json", "--out", apkg)
            res = run_py("inspect_apkg.py", apkg)
            info = json.loads(res.stdout)
            self.assertTrue(info["ok"])
            by_type = {m["type"]: m for m in info["models"]}
            self.assertEqual(by_type["basic"]["note_count"], 1)
            self.assertEqual(by_type["basic"]["sortf"], 0)
            self.assertEqual(by_type["cloze"]["note_count"], 1)

    def test_generate_audio_backends(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            cards = [{"word": "hello", "definition": "greeting"}]
            src = t / "cards.json"
            src.write_text(json.dumps(cards), encoding="utf-8")

            # none
            run_py("generate_audio.py", "--cards", src, "--backend", "none", "--out", t / "none.json")
            self.assertEqual(json.loads((t / "none.json").read_text(encoding="utf-8")), cards)

            # anki-tts -> build_apkg uses a distinct TTS model with {{tts ...}} in qfmt
            run_py("generate_audio.py", "--cards", src, "--backend", "anki-tts", "--tts-lang", "en_US", "--out", t / "tts.json")
            tts_apkg = t / "tts.apkg"
            run_py("build_apkg.py", "--cards", t / "tts.json", "--out", tts_apkg)
            data = read_apkg(tts_apkg)
            basic_model = next(m for m in data["models"].values() if m["type"] == 0)
            self.assertEqual(basic_model["name"], "PDF to Anki Cards Basic (TTS en_US)")
            self.assertIn("{{tts en_US:Front}}", basic_model["tmpls"][0]["qfmt"])
            self.assertNotIn("{{tts", data["notes"][0][4])

            # Ensure TTS and non-TTS models have distinct IDs and names
            plain_apkg = t / "plain.apkg"
            run_py("build_apkg.py", "--cards", src, "--out", plain_apkg)
            plain_data = read_apkg(plain_apkg)
            plain_model = next(m for m in plain_data["models"].values() if m["type"] == 0)
            self.assertNotEqual(basic_model["id"], plain_model["id"])
            self.assertNotEqual(basic_model["name"], plain_model["name"])

            # reuse from reference .apkg
            ref = t / "ref.apkg"
            make_reference_apkg(ref)
            out_reuse = t / "reuse.json"
            res = run_py("generate_audio.py", "--cards", src, "--backend", "reuse", "--reference", ref, "--audio-dir", t / "audio", "--out", out_reuse)
            self.assertIn("matched=1/1", res.stdout)
            reused = json.loads(out_reuse.read_text(encoding="utf-8"))
            self.assertEqual(reused[0]["audio"], "[sound:hello.wav]")
            self.assertTrue((t / "audio" / "hello.wav").exists())

            if platform.system() == "Windows":
                sapi_out = t / "sapi.json"
                res = run_py(
                    "generate_audio.py",
                    "--cards",
                    src,
                    "--backend",
                    "windows-sapi",
                    "--format",
                    "wav",
                    "--audio-dir",
                    t / "sapi_audio",
                    "--out",
                    sapi_out,
                    check=False,
                )
                if res.returncode != 0:
                    self.skipTest(f"windows-sapi unavailable: {res.stderr.strip()}")
                sapi_cards = json.loads(sapi_out.read_text(encoding="utf-8"))
                self.assertTrue(sapi_cards[0]["audio"].startswith("[sound:"))
                wav_path = Path(sapi_cards[0]["media"][0]["path"])
                self.assertTrue(wav_path.exists() and wav_path.stat().st_size > 100)

    @unittest.skipUnless(HAS_FITZ, "PyMuPDF (fitz) not installed")
    def test_extract_pdf_content(self):
        import fitz

        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            pdf = t / "synthetic.pdf"
            doc = fitz.open()

            # Page 1: big heading + paragraph + 2x3 table
            p1 = doc.new_page()
            p1.insert_text((50, 60), "Chapter 1 Overview", fontsize=22)
            p1.insert_text((50, 100), "Body text explaining osmosis across a membrane.", fontsize=11)
            x0, y0, col_w, row_h = 50, 140, 140, 28
            for r in range(4):
                p1.draw_line((x0, y0 + r * row_h), (x0 + 2 * col_w, y0 + r * row_h))
            for c in range(3):
                p1.draw_line((x0 + c * col_w, y0), (x0 + c * col_w, y0 + 3 * row_h))
            rows = [("Word", "Meaning"), ("osmosis", "solvent diffusion"), ("diffusion", "net movement")]
            for r_idx, (a, b) in enumerate(rows):
                p1.insert_text((x0 + 6, y0 + r_idx * row_h + 18), a, fontsize=11)
                p1.insert_text((x0 + col_w + 6, y0 + r_idx * row_h + 18), b, fontsize=11)

            # Page 2: embedded PNG image (>32px) + caption
            p2 = doc.new_page()
            pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 64, 64), False)
            pix.clear_with(200)
            p2.insert_image(fitz.Rect(50, 50, 200, 200), stream=pix.tobytes("png"))
            p2.insert_text((50, 230), "Figure 1: Sample diagram with caption text.", fontsize=11)

            # Page 3: image-only (scanned-likely)
            p3 = doc.new_page()
            p3.insert_image(fitz.Rect(0, 0, 400, 400), stream=pix.tobytes("png"))

            doc.set_toc([[1, "Chapter 1 Overview", 1], [1, "Diagrams", 2]])
            doc.save(str(pdf))
            doc.close()

            out_json = t / "out.json"
            run_py(
                "extract_pdf_content.py",
                pdf,
                "--out",
                out_json,
                "--export-images",
                t / "imgs",
                "--render-scanned",
                t / "scans",
                "--chunks-dir",
                t / "chunks",
                "--chunk-pages",
                "2",
            )
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["page_count"], 3)
            self.assertEqual(len(data["toc"]), 2)
            self.assertTrue(any("Chapter 1 Overview" in h["text"] for h in data["pages"][0]["headings"]))
            self.assertTrue(data["pages"][0]["tables"])
            self.assertGreaterEqual(data["vocab_count"], 2)
            self.assertEqual(len(data["pages"][1]["images"]), 1)
            self.assertTrue(Path(data["pages"][1]["images"][0]["path"]).exists())
            self.assertTrue(data["pages"][2]["is_scanned_likely"])
            self.assertTrue(Path(data["pages"][2]["rendered_image"]).exists())
            self.assertEqual(len(data["chunks"]), 2)

            out_md = t / "out.md"
            run_py("extract_pdf_content.py", pdf, "--pages", "1,3", "--format", "markdown", "--out", out_md)
            md = out_md.read_text(encoding="utf-8")
            self.assertIn("<!-- page 1 -->", md)
            self.assertNotIn("<!-- page 2 -->", md)
            self.assertIn("<!-- page 3 -->", md)
            self.assertIn("Scanned page likely", md)

    @unittest.skipUnless(HAS_NODE, "node not installed")
    def test_cli_installer_and_doctor(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            cli = ROOT / "bin" / "pdf-to-anki-cards.js"
            doc_res = subprocess.run(["node", str(cli), "doctor"], capture_output=True, text=True, check=True)
            self.assertIn("pdf-to-anki-cards doctor", doc_res.stdout)

            path_res = subprocess.run(["node", str(cli), "path"], capture_output=True, text=True, check=True)
            self.assertEqual(Path(path_res.stdout.strip()).resolve(), ROOT.resolve())

            skills_dir = t / "skills"
            subprocess.run(["node", str(cli), "install", "--dir", str(skills_dir)], check=True, capture_output=True)
            installed = skills_dir / "pdf-to-anki-cards"
            self.assertTrue((installed / "SKILL.md").exists())
            self.assertFalse(any(p.name == "__pycache__" for p in installed.rglob("*")))

            no_force = subprocess.run(["node", str(cli), "install", "--dir", str(skills_dir)], capture_output=True, text=True)
            self.assertNotEqual(no_force.returncode, 0)
            subprocess.run(["node", str(cli), "install", "--dir", str(skills_dir), "--force"], check=True, capture_output=True)

    def test_strip_html_img_and_media_rename_and_source_merge(self):
        self.assertEqual(strip_html('foo<img src="a.png">bar'), "foo a.png bar")
        self.assertEqual(strip_html('foo<img src="a.png" />bar'), "foo a.png bar")
        self.assertEqual(strip_html('foo<img alt="x">bar'), "foobar")

        import build_apkg as ba

        self.assertEqual(
            ba.rename_refs(['<img src="a&amp;b.png">'], "a&b.png", "a_b.png"),
            ['<img src="a_b.png">'],
        )
        merged = ba.card_source({"source": "Ch1", "source_page": 5, "source_section": "Intro"}, False)
        self.assertIn("Ch1", merged)
        self.assertIn("page 5", merged)
        self.assertIn("Intro", merged)

    def test_vocab_metadata_preservation_and_empty_back_warning(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            cards = [
                {
                    "type": "vocab",
                    "word": "ephemeral",
                    "phonetic": "/ɪˈfɛmərəl/",
                    "definition": "lasting for a very short time",
                    "example": "ephemeral blossoms",
                    "word_form": "ephemerally (adv.)",
                    "translation": "短暂的",
                    "level": "GRE",
                    "source_page": 3,
                },
                {"type": "qa", "front": "No back question"},
            ]
            (t / "v.json").write_text(json.dumps(cards, ensure_ascii=False), encoding="utf-8")
            out = t / "v.apkg"
            res = run_py("build_apkg.py", "--cards", t / "v.json", "--out", out)
            self.assertIn("back field 'Back' is empty", res.stderr)
            data = read_apkg(out)
            fields = data["notes"][0][4].split(FIELD_SEP)
            extra = fields[4]
            self.assertIn("Phonetic: /ɪˈfɛmərəl/", extra)
            self.assertIn("Example: ephemeral blossoms", extra)
            self.assertIn("Forms: ephemerally (adv.)", extra)
            self.assertIn("Translation: 短暂的", extra)
            self.assertIn("Level: GRE", extra)
            run_py("validate_apkg.py", out)

    def test_vocab_delimited_line_filtering(self):
        import extract_pdf_content as epc

        lines = [
            "Note: This is a sentence explaining something.",
            "https://example.com/page",
            "12:30 Lunch break",
            "1. First item: explanation",
            "a:b",
            "ubiquitous — present everywhere",
            "ephemeral: lasting a short time",
            "dog\t狗",
        ]
        got = epc.extract_vocab_from_delimited_lines(lines)
        self.assertEqual(
            got,
            [
                {"word": "ubiquitous", "definition": "present everywhere"},
                {"word": "ephemeral", "definition": "lasting a short time"},
                {"word": "dog", "definition": "狗"},
            ],
        )

    def test_reuse_audio_path_traversal_sanitized(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            ref = t / "trav.apkg"
            db_path = t / "collection.anki21"
            con = sqlite3.connect(db_path)
            con.executescript(
                """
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
                """
            )
            mid = 111
            model = {"id": mid, "name": "Basic", "type": 0, "flds": [{"name": "Front"}, {"name": "Back"}], "tmpls": [{"name": "C1", "ord": 0, "qfmt": "{{Front}}", "afmt": "{{Back}}"}]}
            con.execute("insert into col values (1,0,0,0,11,0,-1,0,'{}',?,'{}','{}','{}')", (json.dumps({str(mid): model}),))
            con.execute("insert into notes values (1,'g1',?,0,-1,'','hello\x1f[sound:../../evil.wav]','hello',0,0,'')", (mid,))
            con.commit()
            con.close()
            with zipfile.ZipFile(ref, "w") as zf:
                zf.writestr("meta", bytes.fromhex("0802"))
                zf.write(db_path, "collection.anki21")
                zf.writestr("media", json.dumps({"0": "../../evil.wav"}))
                zf.writestr("0", b"RIFFFAKE")

            audio_dir = t / "audio"
            src = t / "c.json"
            src.write_text(json.dumps([{"word": "hello", "definition": "hi"}]), encoding="utf-8")
            out = t / "out.json"
            run_py("generate_audio.py", "--cards", src, "--backend", "reuse", "--reference", ref, "--audio-dir", audio_dir, "--out", out)
            reused = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(reused[0]["audio"], "[sound:evil.wav]")
            self.assertTrue((audio_dir / "evil.wav").exists())
            self.assertFalse((t.parent / "evil.wav").exists())

    def test_legacy_stub_and_validate_unused_media_warning(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            apkg = t / "deck.apkg"
            run_py("build_apkg.py", "--cards", ROOT / "examples" / "cards.sample.json", "--out", apkg)
            with zipfile.ZipFile(apkg) as zf:
                info_21 = zf.getinfo("collection.anki21")
                info_2 = zf.getinfo("collection.anki2")
                self.assertGreater(info_21.file_size, 0)
                self.assertGreater(info_2.file_size, 0)
                self.assertLess(info_2.file_size, info_21.file_size)

            bloated = t / "bloated.apkg"
            with zipfile.ZipFile(apkg) as src, zipfile.ZipFile(bloated, "w") as dst:
                for name in src.namelist():
                    data = json.dumps({"0": "orphan.mp3"}).encode() if name == "media" else src.read(name)
                    dst.writestr(name, data)
                dst.writestr("0", b"UNUSED")
            v = run_py("validate_apkg.py", bloated, "--json")
            report = json.loads(v.stdout)
            self.assertTrue(report["ok"])
            self.assertEqual(report["unused_media_files"], ["orphan.mp3"])
            self.assertTrue(any("unused media" in w for w in report["warnings"]))


if __name__ == "__main__":
    unittest.main()
