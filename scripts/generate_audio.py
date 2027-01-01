#!/usr/bin/env python3
"""Add optional audio files or Anki-native TTS config to card JSON."""
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    FIELD_SEP,
    SOUND_RE,
    open_apkg_collection,
    read_cards_raw,
    read_media_map,
    safe_media_name,
    strip_html,
)


def write_cards(path, raw, cards):
    if isinstance(raw, dict):
        raw["cards"] = cards
        data = raw
    else:
        data = cards
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def safe_name(text):
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")
    return base[:80] or "audio"


def norm_key(text):
    return re.sub(r"\s+", " ", strip_html(str(text or ""))).strip().lower()


def card_text(card):
    return card.get("tts_text") or card.get("word") or card.get("term") or card.get("front")


def maybe_convert_mp3(src_path, fmt):
    """Convert audio file to mp3 when ffmpeg is available and format is auto/mp3."""
    if fmt not in ("auto", "mp3"):
        return src_path
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        if fmt == "mp3":
            raise SystemExit("--format mp3 requires ffmpeg on PATH")
        return src_path
    mp3_path = src_path.with_suffix(".mp3")
    subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", str(src_path), "-codec:a", "libmp3lame", "-q:a", "4", str(mp3_path)],
        check=True,
    )
    if mp3_path.exists() and mp3_path != src_path:
        src_path.unlink(missing_ok=True)
        return mp3_path
    return src_path


def attach_audio(card, path):
    name = path.name
    card["audio"] = f"[sound:{name}]"
    card.setdefault("media", []).append({"path": str(path), "name": name, "kind": "audio"})


def backend_reuse(cards, reference, out_dir):
    if not reference:
        raise SystemExit("reuse backend requires --reference <deck.apkg>")
    out_dir.mkdir(parents=True, exist_ok=True)
    ref_path = Path(reference)
    with zipfile.ZipFile(ref_path) as zf:
        media_map = read_media_map(zf)
        name_to_key = {v: k for k, v in media_map.items()}
        members = set(zf.namelist())
        sound_index = {}
        with open_apkg_collection(zf) as (con, _member):
            models = json.loads(con.execute("select models from col").fetchone()[0])
            for mid, flds in con.execute("select mid, flds from notes"):
                sounds = SOUND_RE.findall(flds)
                if not sounds:
                    continue
                sound_name = sounds[0]
                parts = flds.split(FIELD_SEP)
                model = models.get(str(mid), {})
                field_names = [f.get("name", "") for f in model.get("flds", [])]
                keys = [parts[0]] if parts else []
                for fname in ("Word", "Front"):
                    if fname in field_names:
                        i = field_names.index(fname)
                        if i < len(parts):
                            keys.append(parts[i])
                for raw_key in keys:
                    k = norm_key(raw_key)
                    if k and k not in sound_index:
                        sound_index[k] = sound_name

        matched = 0
        for card in cards:
            if card.get("audio"):
                continue
            text = card_text(card)
            k = norm_key(text)
            sound_name = sound_index.get(k)
            if not sound_name:
                continue
            zip_key = name_to_key.get(sound_name)
            if not zip_key or zip_key not in members:
                continue
            safe_out_name = safe_media_name(sound_name)
            dest = (out_dir / safe_out_name).resolve()
            if out_dir.resolve() not in dest.parents:
                continue
            dest.write_bytes(zf.read(zip_key))
            attach_audio(card, dest)
            matched += 1
    return matched


def backend_macos_say(cards, out_dir, voice, fmt):
    if platform.system() != "Darwin":
        raise SystemExit("macos-say backend requires macOS")
    out_dir.mkdir(parents=True, exist_ok=True)
    generated = 0
    for idx, card in enumerate(cards, start=1):
        text = card_text(card)
        if not text or card.get("audio"):
            continue
        raw_path = out_dir / f"{safe_name(str(text))}-{idx}.aiff"
        cmd = ["say"]
        if voice:
            cmd += ["-v", voice]
        cmd += ["-o", str(raw_path), str(text)]
        subprocess.run(cmd, check=True)
        if not raw_path.exists() and Path(str(raw_path) + ".aiff").exists():
            Path(str(raw_path) + ".aiff").rename(raw_path)
        final_path = maybe_convert_mp3(raw_path, fmt)
        attach_audio(card, final_path)
        generated += 1
    return generated


def backend_windows_sapi(cards, out_dir, voice, fmt):
    if platform.system() != "Windows":
        raise SystemExit("windows-sapi backend requires Windows")
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        raise SystemExit("windows-sapi backend requires PowerShell")
    out_dir.mkdir(parents=True, exist_ok=True)
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "if ($env:ANKI_TTS_VOICE) { $s.SelectVoice($env:ANKI_TTS_VOICE) }; "
        "$s.SetOutputToWaveFile($env:ANKI_TTS_OUT); "
        "$s.Speak($env:ANKI_TTS_TEXT); "
        "$s.Dispose()"
    )
    generated = 0
    for idx, card in enumerate(cards, start=1):
        text = card_text(card)
        if not text or card.get("audio"):
            continue
        raw_path = out_dir / f"{safe_name(str(text))}-{idx}.wav"
        env = os.environ.copy()
        env["ANKI_TTS_TEXT"] = str(text)
        env["ANKI_TTS_OUT"] = str(raw_path.resolve())
        env["ANKI_TTS_VOICE"] = voice or ""
        subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", script], check=True, env=env)
        final_path = maybe_convert_mp3(raw_path, fmt)
        attach_audio(card, final_path)
        generated += 1
    return generated


def backend_linux_tts(cards, out_dir, voice, fmt):
    piper = shutil.which("piper") if voice and voice.endswith(".onnx") else None
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if not piper and not espeak:
        raise SystemExit("linux-tts requires espeak-ng, espeak, or piper (with an .onnx --voice model) on PATH")
    out_dir.mkdir(parents=True, exist_ok=True)
    generated = 0
    for idx, card in enumerate(cards, start=1):
        text = card_text(card)
        if not text or card.get("audio"):
            continue
        raw_path = out_dir / f"{safe_name(str(text))}-{idx}.wav"
        if piper:
            subprocess.run([piper, "--model", voice, "--output_file", str(raw_path)], input=str(text), text=True, check=True)
        else:
            cmd = [espeak]
            if voice:
                cmd += ["-v", voice]
            cmd += ["-w", str(raw_path), str(text)]
            subprocess.run(cmd, check=True)
        final_path = maybe_convert_mp3(raw_path, fmt)
        attach_audio(card, final_path)
        generated += 1
    return generated


def backend_anki_tts(raw, cards, lang):
    if isinstance(raw, dict):
        raw["anki_tts"] = {"lang": lang}
        return raw
    return {"anki_tts": {"lang": lang}, "cards": cards}


def main():
    parser = argparse.ArgumentParser(description="Add optional audio files or Anki-native TTS config to card JSON.")
    parser.add_argument("--cards", required=True)
    parser.add_argument(
        "--backend",
        choices=["none", "reuse", "anki-tts", "macos-say", "windows-sapi", "linux-tts"],
        default="none",
    )
    parser.add_argument("--reference", help="reference .apkg for --backend reuse")
    parser.add_argument("--out")
    parser.add_argument("--audio-dir", default="audio")
    parser.add_argument("--format", dest="audio_format", choices=["auto", "mp3", "wav", "aiff"], default="auto")
    parser.add_argument("--voice", default="")
    parser.add_argument("--tts-lang", default="en_US")
    args = parser.parse_args()

    raw, cards = read_cards_raw(args.cards)
    out = args.out or args.cards
    if args.backend == "reuse":
        matched = backend_reuse(cards, args.reference, Path(args.audio_dir))
        print(f"backend=reuse matched={matched}/{len(cards)} out={out}")
    elif args.backend == "macos-say":
        count = backend_macos_say(cards, Path(args.audio_dir), args.voice or "Samantha", args.audio_format)
        print(f"backend=macos-say generated={count}/{len(cards)} out={out}")
    elif args.backend == "windows-sapi":
        count = backend_windows_sapi(cards, Path(args.audio_dir), args.voice, args.audio_format)
        print(f"backend=windows-sapi generated={count}/{len(cards)} out={out}")
    elif args.backend == "linux-tts":
        count = backend_linux_tts(cards, Path(args.audio_dir), args.voice, args.audio_format)
        print(f"backend=linux-tts generated={count}/{len(cards)} out={out}")
    elif args.backend == "anki-tts":
        raw = backend_anki_tts(raw, cards, args.tts_lang)
        print(f"backend=anki-tts lang={args.tts_lang} cards={len(cards)} out={out}")
    else:
        print(f"backend=none cards={len(cards)} out={out}")

    write_cards(out, raw, cards)


if __name__ == "__main__":
    main()
