"""One-time offline extractor turning local PHB/DMG PDFs into compact .book.json.gz bundles.

Requires Poppler (pdftotext) and PyMuPDF only when re-running this build tool;
normal app execution reads books/data/*.book.json.gz with pure Python stdlib.
"""
from __future__ import annotations

from collections import Counter
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from books import book_bundle, book_index, book_tables, catalog, library, page_overview


def _display_heads_for_page(page) -> list[str]:
    blocks = page.get_text("dict", flags=0)["blocks"]
    lines = [line["spans"] for block in blocks for line in block.get("lines", []) if line["spans"]]
    weights = Counter()
    for line in lines:
        for span in line:
            weights[round(span["size"], 1)] += len(span["text"].strip())
    normal = weights.most_common(1)[0][0] if weights else 0
    out = set()
    for spans in lines:
        actual = [s for s in spans if s["text"].strip()]
        if actual and all(s["size"] > 1.07 * normal or s["flags"] & 16 or "Hei" in s["font"] for s in actual):
            out.add(page_overview.compact("".join(s["text"] for s in spans)))
    return sorted(out)


def _footer_for_page(page, fitz_mod, number: int) -> str | None:
    area = page.rect
    words = page.get_text("words")
    if len(words) != 1 or words[0][4] != str(number) or words[0][1] < area.height * 0.9:
        return None
    if page.get_image_info() or list(page.annots() or ()):
        return None
    body = fitz_mod.Rect(area.x0, area.y0, area.x1, area.y0 + 0.9 * area.height)
    raster = page.get_pixmap(matrix=fitz_mod.Matrix(0.75, 0.75), colorspace=fitz_mod.csGRAY, clip=body)
    if min(raster.samples) < 254:
        return None
    paths = [d["rect"] for d in page.get_drawings() if d["rect"].intersects(area)]
    if any(p.y0 < body.y1 for p in paths):
        return None
    side = words[0][0] / area.width
    location = "左下角" if side < 0.3 else "右下角" if side > 0.7 else "下方"
    decoration = "，旁边是页脚装饰线" if paths else ""
    return f"正文区域空白。页面{location}印着页码 {number}{decoration}"


def extract_book(kind: str, pdf_path: Path) -> dict:
    import pymupdf as fitz

    edition = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    raw = library._pdf_pages(pdf_path, "-raw")
    layouts = library._pdf_pages(pdf_path, "-layout")
    structure = book_index.pdf_structure(pdf_path)
    pages = int(structure["pages"])
    if min(len(raw), len(layouts)) < pages:
        raise ValueError(f"{kind} 文字层页数与物理页数不符。")

    raw = raw[:pages]
    layouts = layouts[:pages]

    display_heads = {}
    footers = {}
    with fitz.open(pdf_path) as doc:
        for number in range(1, pages + 1):
            page = doc[number - 1]
            heads = _display_heads_for_page(page)
            if heads:
                display_heads[str(number)] = heads
            if raw[number - 1].strip() == str(number):
                visual = _footer_for_page(page, fitz, number)
                if visual:
                    footers[str(number)] = visual

    payload = {
        "format": book_bundle.FORMAT,
        "kind": kind,
        "source_name": pdf_path.name,
        "edition": edition,
        "pages": pages,
        "raw": raw,
        "layouts": layouts,
        "structure": structure,
        "display_heads": display_heads,
        "footers": footers,
    }

    if kind == "phb":
        entries = book_tables._spell_entries_from_pdf(pdf_path) if hasattr(book_tables, "_spell_entries_from_pdf") else book_tables.spell_entries()
        payload["spell_entries"] = {
            owner: {name: list(meta) for name, meta in pool.items()}
            for owner, pool in entries.items()
        }
        base_spells, weapons = catalog._tables_from_pdf(pdf_path) if hasattr(catalog, "_tables_from_pdf") else catalog.tables()
        # Store raw weapon table; verify spell_entries covers every PHB class spell identically
        payload["weapons"] = weapons
        rebuilt = {
            owner: {name: meta[0] for name, meta in pool.items()}
            for owner, pool in entries.items()
        }
        for owner, pool in rebuilt.items():
            for spell, rank in pool.items():
                if base_spells.get(owner, {}).get(spell) != rank:
                    raise ValueError(f"PHB 法术表校验不一致：{owner} / {spell}")

    return payload


def main() -> int:
    src_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else library.BOOKS
    out_dir = book_bundle.DATA_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    total_before = 0
    total_after = 0
    for kind in ("phb", "dmg"):
        pattern = library.PATTERNS[kind]
        found = sorted(src_dir.glob(pattern))
        if len(found) != 1:
            raise FileNotFoundError(f"未在 {src_dir} 找到唯一匹配的 {pattern}，找到 {len(found)} 份。")
        pdf_path = found[0]
        payload = extract_book(kind, pdf_path)
        dest = out_dir / f"{kind}{book_bundle.SUFFIX}"
        book_bundle.write(dest, payload)
        before_mb = pdf_path.stat().st_size / 1048576
        after_mb = dest.stat().st_size / 1048576
        total_before += before_mb
        total_after += after_mb
        print(f"[{kind}] {pdf_path.name} ({before_mb:.2f} MB) -> {dest.relative_to(ROOT)} ({after_mb:.2f} MB) | pages={payload['pages']} footers={len(payload['footers'])}")
    print(f"Total: {total_before:.2f} MB -> {total_after:.2f} MB (saved {total_before - total_after:.2f} MB, {(1 - total_after / total_before) * 100:.1f}% smaller)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
