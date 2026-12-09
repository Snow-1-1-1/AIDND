"""Pre-extracted gzip JSON rulebook bundles for zero-PDF/zero-Poppler runtime."""
from __future__ import annotations

from functools import lru_cache
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(__file__).resolve().parent / "data"
SUFFIX = ".book.json.gz"
FORMAT = 1


def is_bundle(path) -> bool:
    return str(path).casefold().endswith(SUFFIX)


def find_bundle(books_dir, kind: str) -> Path | None:
    """Locate a pre-extracted bundle matching kind inside books_dir or repo defaults."""
    base = Path(books_dir)
    candidates = [base / "books" / "data" / f"{kind}{SUFFIX}", base / f"{kind}{SUFFIX}"]
    try:
        if base.resolve() == ROOT.resolve():
            candidates.append(DATA_DIR / f"{kind}{SUFFIX}")
    except OSError:
        pass
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


@lru_cache(maxsize=4)
def load(path_str: str, mtime_ns: int, size: int) -> dict:
    with gzip.open(path_str, "rt", encoding="utf-8") as fp:
        data = json.load(fp)
    if data.get("format") != FORMAT:
        raise ValueError(f"不支持的规则语料包版本：{data.get('format')} ({path_str})")
    return data


def read(path) -> dict:
    p = Path(path)
    st = p.stat()
    return load(str(p), st.st_mtime_ns, st.st_size)


def write(path, payload: dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with p.open("wb") as fh:
        with gzip.GzipFile(filename="", mode="wb", fileobj=fh, compresslevel=9, mtime=0) as gz:
            gz.write(raw)
