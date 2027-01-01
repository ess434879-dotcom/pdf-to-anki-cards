#!/usr/bin/env python3
"""Extract text, structure, tables, images, and vocabulary from a PDF."""
import argparse
import json
import re
import statistics
from pathlib import Path

WORD_HEADERS = {"word", "term", "vocabulary", "vocab", "phrase", "expression", "单词", "词汇", "术语"}
DEF_HEADERS = {"meaning", "definition", "gloss", "translation", "answer", "释义", "定义", "中文", "翻译"}
SEP_LINE_RE = re.compile(r"^([^\t:—–]{1,80}?)\s*(?:\t|[—–]|:\s+)\s*(.+)$")
URL_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
NON_VOCAB_PREFIX_RE = re.compile(r"^(?:\d+[.)]\s+|\d{1,2}:\d{2}\b)")
NON_VOCAB_LABELS = {
    "note", "notes", "example", "examples", "warning", "tip", "important",
    "caution", "figure", "fig", "table", "source", "see", "summary",
    "chapter", "section", "page", "hint", "answer", "question", "todo",
    "http", "https", "ftp", "mailto", "file",
}


def parse_pages_spec(spec, page_count):
    """Parse a 1-indexed page spec like '1-5,8,10-12' into a sorted list of 1-indexed page numbers."""
    if not spec:
        return list(range(1, page_count + 1))
    pages = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_s, end_s = part.split("-", 1)
            if not (start_s.strip().isdigit() and end_s.strip().isdigit()):
                raise SystemExit(f"invalid page range: {part!r}")
            start, end = int(start_s.strip()), int(end_s.strip())
            if start < 1 or end < start or end > page_count:
                raise SystemExit(f"page range {part!r} out of bounds (1-{page_count})")
            pages.update(range(start, end + 1))
        else:
            if not part.isdigit():
                raise SystemExit(f"invalid page number: {part!r}")
            num = int(part)
            if num < 1 or num > page_count:
                raise SystemExit(f"page number {num} out of bounds (1-{page_count})")
            pages.add(num)
    if not pages:
        raise SystemExit(f"empty --pages specification: {spec!r}")
    return sorted(pages)


def extract_vocab_from_lines(lines):
    """Best-effort parser for repeated Word/Meaning two-column exports."""
    idxs = [i for i, line in enumerate(lines) if line.strip().lower() == "word"]
    if len(idxs) < 2:
        return []

    first, second = idxs[0], idxs[1]
    nums, words = [], []
    i = first + 2
    while i < second:
        if re.fullmatch(r"\d+", lines[i].strip()) and i + 1 < second:
            nums.append(int(lines[i].strip()))
            words.append(lines[i + 1].strip())
            i += 2
        else:
            i += 1

    meanings = []
    cur, buf = None, []
    for raw in lines[second + 2 :]:
        line = raw.strip()
        if not line:
            continue
        if line.startswith(("系统词书", "扫描", "下载")) or re.match(r"^共\s*\d+", line):
            break
        if re.fullmatch(r"\d+", line):
            if cur is not None:
                meanings.append((cur, " ".join(buf).strip()))
            cur, buf = int(line), []
        else:
            buf.append(line)
    if cur is not None:
        meanings.append((cur, " ".join(buf).strip()))

    meaning_by_num = dict(meanings)
    return [
        {"index": n, "word": w, "definition": meaning_by_num.get(n, "")}
        for n, w in zip(nums, words)
    ]


def extract_vocab_from_tables(tables, require_header=True):
    """Extract word/definition pairs from 2-column tables."""
    items = []
    for table in tables:
        if not table or len(table[0]) != 2:
            continue
        header_a = (table[0][0] or "").strip().lower()
        header_b = (table[0][1] or "").strip().lower()
        has_header = header_a in WORD_HEADERS and header_b in DEF_HEADERS
        if require_header and not has_header:
            continue
        rows = table[1:] if has_header else table
        for row in rows:
            if len(row) < 2:
                continue
            word = (row[0] or "").strip()
            defn = (row[1] or "").strip()
            if word and defn:
                items.append({"word": word, "definition": defn})
    return items


def extract_vocab_from_delimited_lines(lines):
    """Parse explicit 'term — definition', 'term: definition', or tab-separated lines."""
    items = []
    for line in lines:
        line = line.strip()
        if not line or len(line) > 300:
            continue
        if URL_SCHEME_RE.match(line) or NON_VOCAB_PREFIX_RE.match(line):
            continue
        match = SEP_LINE_RE.match(line)
        if not match:
            continue
        word, defn = match.group(1).strip(), match.group(2).strip()
        if (
            not word
            or not defn
            or re.fullmatch(r"\d+", word)
            or word.lower() in NON_VOCAB_LABELS
            or defn.startswith("//")
        ):
            continue
        items.append({"word": word, "definition": defn})
    return items


def extract_headings(page):
    """Infer headings from font size relative to page median, or standalone bold lines."""
    headings = []
    try:
        data = page.get_text("dict")
    except Exception:
        return headings
    sizes = []
    candidates = []
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            if not spans:
                continue
            text = "".join(s.get("text", "") for s in spans).strip()
            if not text:
                continue
            non_empty = [s for s in spans if s.get("text", "").strip()]
            if not non_empty:
                continue
            line_max = max(s.get("size", 0) for s in non_empty)
            all_bold = all(bool(s.get("flags", 0) & 16) or "bold" in str(s.get("font", "")).lower() for s in non_empty)
            for s in non_empty:
                if s.get("size", 0) > 0:
                    sizes.append(s["size"])
            candidates.append((text, line_max, all_bold))
    if not sizes:
        return headings
    median = statistics.median(sizes)
    seen = set()
    for text, line_max, all_bold in candidates:
        if len(text) > 120:
            continue
        if (median > 0 and line_max >= median * 1.2) or (all_bold and len(text) <= 80):
            if text not in seen:
                seen.add(text)
                headings.append({"text": text, "size": round(line_max, 1), "bold": all_bold})
    return headings


def extract_tables(page):
    """Extract tables via PyMuPDF find_tables(), cleaning None cells."""
    cleaned = []
    if not hasattr(page, "find_tables"):
        return cleaned
    try:
        finder = page.find_tables()
        for table in getattr(finder, "tables", []):
            rows = table.extract() or []
            norm_rows = []
            for row in rows:
                norm_rows.append(["" if cell is None else re.sub(r"\s+", " ", str(cell)).strip() for cell in row])
            if norm_rows:
                cleaned.append(norm_rows)
    except Exception:
        return []
    return cleaned


def export_page_images(doc, page, page_index, export_dir, min_size):
    """Export embedded images for a single page, deduplicating by xref."""
    export_dir.mkdir(parents=True, exist_ok=True)
    exported = []
    seen_xrefs = set()
    idx = 0
    for info in page.get_images(full=True):
        xref = info[0]
        if xref in seen_xrefs:
            continue
        seen_xrefs.add(xref)
        try:
            img = doc.extract_image(xref)
        except Exception:
            continue
        if not img or not img.get("image"):
            continue
        width, height = int(img.get("width", 0)), int(img.get("height", 0))
        if width < min_size or height < min_size:
            continue
        idx += 1
        ext = img.get("ext", "png")
        name = f"p{page_index:03d}_img{idx:02d}.{ext}"
        path = export_dir / name
        path.write_bytes(img["image"])
        bbox = None
        try:
            rects = page.get_image_rects(xref)
            if rects:
                r = rects[0]
                bbox = [round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)]
        except Exception:
            bbox = None
        exported.append(
            {
                "path": str(path),
                "name": name,
                "width": width,
                "height": height,
                "bbox": bbox,
            }
        )
    return exported


def format_gfm_table(rows):
    if not rows:
        return ""
    col_count = max(len(r) for r in rows)
    padded = [r + [""] * (col_count - len(r)) for r in rows]
    escaped = [[c.replace("|", "\\|") for c in r] for r in padded]
    lines = [
        "| " + " | ".join(escaped[0]) + " |",
        "| " + " | ".join(["---"] * col_count) + " |",
    ]
    for row in escaped[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def render_markdown(pages, source, toc=None):
    out = [f"# {Path(source).name}", ""]
    if toc:
        out.append("## Table of Contents")
        for item in toc:
            indent = "  " * max(0, int(item.get("level", 1)) - 1)
            out.append(f"{indent}- {item.get('title', '')} (p. {item.get('page', '')})")
        out.append("")
    for page in pages:
        out.append(f"<!-- page {page['page']} -->")
        out.append(f"## Page {page['page']}")
        if page.get("is_scanned_likely"):
            note = "> Scanned page likely"
            if page.get("ocr_used"):
                note += " (OCR applied)"
            elif page.get("rendered_image"):
                note += f" (rendered to `{page['rendered_image']}`)"
            out.append(note)
            out.append("")
        if page.get("headings"):
            for h in page["headings"]:
                out.append(f"### {h['text']}")
            out.append("")
        text = page.get("text", "").strip()
        if text:
            out.append(text)
            out.append("")
        for table in page.get("tables", []):
            out.append(format_gfm_table(table))
            out.append("")
        for img in page.get("images", []):
            out.append(f"![{img['name']}]({img['path']})")
        if page.get("images"):
            out.append("")
    return "\n".join(out).rstrip() + "\n"


def write_chunks(pages, chunks_dir, chunk_size, fmt, source, toc):
    chunks_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for i in range(0, len(pages), chunk_size):
        slice_pages = pages[i : i + chunk_size]
        p_start = slice_pages[0]["page"]
        p_end = slice_pages[-1]["page"]
        chunk_idx = i // chunk_size + 1
        ext = "md" if fmt == "markdown" else "json"
        name = f"chunk_{chunk_idx:03d}_p{p_start:03d}-{p_end:03d}.{ext}"
        path = chunks_dir / name
        if fmt == "markdown":
            path.write_text(render_markdown(slice_pages, source, toc if chunk_idx == 1 else None), encoding="utf-8")
        else:
            payload = {
                "source": source,
                "chunk": chunk_idx,
                "page_start": p_start,
                "page_end": p_end,
                "page_count": len(slice_pages),
                "pages": slice_pages,
            }
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        written.append(str(path))
    return written


def main():
    parser = argparse.ArgumentParser(description="Extract text, structure, tables, images, and vocab from a PDF.")
    parser.add_argument("pdf")
    parser.add_argument("--out", help="output file path (JSON or Markdown)")
    parser.add_argument("--pages", help="1-indexed page ranges, e.g. 1-5,8,10-12")
    parser.add_argument("--mode", choices=["auto", "text", "vocab"], default="auto")
    parser.add_argument("--format", dest="out_format", choices=["json", "markdown"], default="json")
    parser.add_argument("--chunk-pages", type=int, default=0, help="pages per chunk file when --chunks-dir is set")
    parser.add_argument("--chunks-dir", help="directory to write chunked page outputs")
    parser.add_argument("--export-images", help="directory to export embedded images")
    parser.add_argument("--min-image-size", type=int, default=32, help="skip images smaller than this in px")
    parser.add_argument("--render-scanned", help="directory to render likely-scanned pages as PNG")
    parser.add_argument("--dpi", type=int, default=150, help="DPI for --render-scanned")
    parser.add_argument("--ocr", action="store_true", help="attempt PyMuPDF Tesseract OCR on likely-scanned pages")
    parser.add_argument("--ocr-lang", default="eng", help="OCR language code(s), e.g. eng or eng+chi_sim")
    args = parser.parse_args()

    if not args.out and not args.chunks_dir:
        raise SystemExit("provide --out and/or --chunks-dir")

    try:
        import fitz
    except ImportError as exc:
        raise SystemExit("PyMuPDF/fitz is required: python -m pip install pymupdf") from exc

    pdf = Path(args.pdf)
    doc = fitz.open(str(pdf))
    warnings = []
    ocr_warned = False
    try:
        selected_pages = parse_pages_spec(args.pages, len(doc))
        toc = [
            {"level": item[0], "title": item[1], "page": item[2]}
            for item in (doc.get_toc() or [])
            if len(item) >= 3
        ]
        pages, vocab = [], []
        export_dir = Path(args.export_images) if args.export_images else None
        render_dir = Path(args.render_scanned) if args.render_scanned else None
        if render_dir:
            render_dir.mkdir(parents=True, exist_ok=True)

        for page_index in selected_pages:
            page = doc[page_index - 1]
            text = page.get_text("text")
            image_count = len(page.get_images(full=True))
            is_scanned_likely = len(text.strip()) < 30 and image_count > 0
            ocr_used = False
            if is_scanned_likely and args.ocr:
                try:
                    tp = page.get_textpage_ocr(language=args.ocr_lang, full=True)
                    ocr_text = page.get_text("text", textpage=tp)
                    if ocr_text.strip():
                        text = ocr_text
                        ocr_used = True
                except Exception as exc:
                    if not ocr_warned:
                        warnings.append(
                            f"OCR unavailable ({exc}). Install Tesseract or use --render-scanned DIR to export page PNGs."
                        )
                        ocr_warned = True

            rendered_image = None
            if is_scanned_likely and render_dir:
                pix = page.get_pixmap(dpi=args.dpi)
                out_png = render_dir / f"p{page_index:03d}.png"
                pix.save(str(out_png))
                rendered_image = str(out_png)

            lines = [line.strip() for line in text.splitlines() if line.strip()]
            headings = extract_headings(page)
            tables = extract_tables(page)
            images = export_page_images(doc, page, page_index, export_dir, args.min_image_size) if export_dir else []

            page_vocab = []
            if args.mode in ("auto", "vocab"):
                page_vocab = extract_vocab_from_lines(lines)
                if not page_vocab and tables:
                    page_vocab = extract_vocab_from_tables(tables, require_header=(args.mode == "auto"))
                if not page_vocab and args.mode == "vocab":
                    page_vocab = extract_vocab_from_delimited_lines(lines)
                for item in page_vocab:
                    item["source_page"] = page_index
                vocab.extend(page_vocab)

            page_entry = {
                "page": page_index,
                "text": text,
                "line_count": len(lines),
                "image_count": image_count,
                "is_scanned_likely": is_scanned_likely,
                "ocr_used": ocr_used,
                "headings": headings,
                "tables": tables,
                "images": images,
            }
            if rendered_image:
                page_entry["rendered_image"] = rendered_image
            pages.append(page_entry)

        total_pages = len(doc)
    finally:
        doc.close()

    chunks = []
    if args.chunks_dir:
        chunk_size = args.chunk_pages if args.chunk_pages > 0 else 10
        chunks = write_chunks(pages, Path(args.chunks_dir), chunk_size, args.out_format, str(pdf), toc)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if args.out_format == "markdown":
            out_path.write_text(render_markdown(pages, str(pdf), toc), encoding="utf-8")
        else:
            result = {
                "source": str(pdf),
                "total_pdf_pages": total_pages,
                "page_count": len(pages),
                "toc": toc,
                "pages": pages,
                "vocab": vocab,
                "vocab_count": len(vocab),
                "warnings": warnings,
            }
            if chunks:
                result["chunks"] = chunks
            out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    for w in warnings:
        print(f"warning: {w}")
    summary = f"pages={len(pages)} vocab={len(vocab)}"
    if chunks:
        summary += f" chunks={len(chunks)}"
    if args.out:
        summary += f" out={args.out}"
    print(summary)


if __name__ == "__main__":
    main()
