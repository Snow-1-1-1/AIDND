"""Player atlas declarations. Only assets explicitly marked for players are servable."""
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re

from books import adventure_registry, library

ROOT = Path(__file__).resolve().parents[1]
IMAGE = re.compile(r"!\[([^\]\n]*)\]\(\s*<?((?:[^()<>\n]|\([^()\n]*\))+?)>?\s*\)")
PLAYER = re.compile(r"(?:\(player\)|[-_ ]player(?:s)?|[-_ ]unmarked)$", re.I)
PLAYER_ALT = {"玩家版本", "玩家版", "未标记版本", "未标记版", "player version", "unmarked version"}
MAP_TITLE = re.compile(r"地图|区域图|地区图|\bmap\b", re.I)
WORLD = re.compile(r"剑湾|区域图|地区图|世界地图|区域地图|大地图|\b(?:region|world|sword coast)\b", re.I)
EXTENSIONS = {".webp", ".png", ".jpg", ".jpeg"}


@dataclass(frozen=True)
class Map:
    id: str
    title: str
    kind: str
    asset: PurePosixPath

    def file(self):
        folder = ROOT.joinpath(*self.asset.parts[:3]).resolve()
        path = ROOT.joinpath(*self.asset.parts)
        resolved = path.resolve()
        if path.is_symlink() or not resolved.is_relative_to(folder) or not resolved.is_file():
            return None
        return resolved

    @property
    def exists(self):
        return self.file() is not None


@lru_cache(maxsize=32)
def _parse(path, stamp, size):
    body = path.read_text(encoding="utf-8-sig")
    maps = {}
    previous = None
    for image in IMAGE.finditer(body):
        alt, raw = image.groups()
        asset = PurePosixPath(raw)
        paired = (previous is not None and not body[previous.end():image.start()].strip()
                  and previous[1].casefold() not in PLAYER_ALT and alt.casefold() in PLAYER_ALT
                  and PurePosixPath(previous[2]).parent == asset.parent)
        previous_image, previous = previous, image
        if (len(asset.parts) < 4 or asset.parts[:2] != ("img", "adventure")
                or ".." in asset.parts or any(c in raw for c in "\\:%?#")
                or asset.suffix.lower() not in EXTENSIONS):
            continue
        title = previous_image[1] if paired else alt
        marked = PLAYER.search(asset.stem) or alt.casefold() in PLAYER_ALT
        if not marked or not (paired or MAP_TITLE.search(title) or "map" in asset.stem.lower()):
            continue
        key = sha256(asset.as_posix().encode()).hexdigest()[:20]
        maps[key] = Map(key, title, "world" if WORLD.search(title+" "+asset.stem) else "local", asset)
    return tuple(maps.values())


def catalog(book_id):
    book = adventure_registry.registry(library.BOOKS).get(book_id)
    if not book or book["path"].suffix.lower() != ".md":
        return ()
    path = book["path"]
    stamp = path.stat()
    return _parse(path, stamp.st_mtime_ns, stamp.st_size)


def player_file(book_id, map_id):
    return next((m.file() for m in catalog(book_id) if m.id == map_id), None)
