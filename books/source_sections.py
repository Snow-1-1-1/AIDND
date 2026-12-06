"""Read a verified printed section without joining neighboring columns or tables."""
from hashlib import sha256
import re

from books.book_section_data import CUTS, PAGE_DIGESTS, RANGES, TABLES
from books import book_index


TABLE_NAMES = {book_index.compact(name): sid for sid, (_, _, names) in TABLES.items() for name in names}
EXISTING_TABLES = {
    "dmg:r38-1708": ("dmg:r38-1545", ("星界彩池表", "彩池表")),
    "dmg:r41-940": ("dmg:r41-676", ("妖精荒野时间扭曲表", "时间扭曲表")),
    "dmg:r159-623": ("dmg:r159-0", ("月刃属性表",)),
    "dmg:r215-887": ("dmg:r215-198", ("法术值消耗表",)),
    "dmg:r215-985": ("dmg:r215-198", ("等级对应法术值表",)),
    "dmg:r218-495": ("dmg:r218-369", ("房间表", "房间尺寸表")),
}
TABLE_NAMES.update({book_index.compact(a):sid for sid,(_,names) in EXISTING_TABLES.items() for a in names})
COMPANIONS = {parent:sid for sid,(parent, _, _) in TABLES.items()}
CUT_OWNERS = {child:(parent,) for parent,children in CUTS.items() for child in children}
# These two former records span a paragraph and a separately captioned table;
# the NPC-race record, by contrast, starts in the first data row.
CUT_OWNERS.update({
    "dmg:r99-130": ("dmg:r99-0", "dmg:r99-187"),
    "dmg:r217-408": ("dmg:r217-386", "dmg:r217-612"),
    "dmg:r210-471": ("dmg:r210-438",),
})


def _matches_page(kind, number, text):
    return sha256(text.encode("utf8")).hexdigest() == PAGE_DIGESTS[kind,number]


def matches_index_page(db, sid):
    number = int(sid.split(":r",1)[1].split("-",1)[0])
    row = db.execute("SELECT text FROM pages WHERE kind=? AND number=?", (sid[:3],number)).fetchone()
    return bool(row and _matches_page(sid[:3],number,row[0]))


def valid_catalog(db):
    """Validate once when building the named-heading catalogue for this edition."""
    pages = set()
    for kind, number, text in db.execute("SELECT kind,number,text FROM pages WHERE kind IN ('phb','dmg')"):
        if (kind,number) in PAGE_DIGESTS and _matches_page(kind,number,text):
            pages.add((kind,number))
    return {sid for sid,parts in RANGES.items() if all((sid[:3],n) in pages for n,_,_ in parts)}


def read(db, sid, record, labels):
    kind = sid[:3]
    if sid not in RANGES or (record is None) != (sid in TABLES):
        return None
    pieces = []
    pages = {}
    for n,start,end in RANGES[sid]:
        if n not in pages:
            row = db.execute("SELECT text FROM pages WHERE kind=? AND number=?", (kind,n)).fetchone()
            if not row or not _matches_page(kind,n,row[0]):
                return None
            pages[n] = row[0]
        pieces.append(f"〔PDF p{n}〕\n" + pages[n][start:end])
    first,last = min(pages),max(pages)
    span = str(first) if first == last else f"{first}–{last}"
    if record is None:
        parent, name, _ = TABLES[sid]
        record = {"id":sid,"kind":kind,"title":f"{labels[kind]} · PDF 第 {span} 页 · {name}（表）",
                  "trail":name,"depth":10,"parent":parent}
    else:
        record = dict(record)
        record.pop("ordinal",None)
        record["title"] = re.sub(r"PDF 第 \d+(?:[–-]\d+)? 页",f"PDF 第 {span} 页",record["title"],count=1)
    record.update(text="\n".join(pieces),start=first,end=last)
    if related:=COMPANIONS.get(sid):
        record["table_source"] = related
    return record
