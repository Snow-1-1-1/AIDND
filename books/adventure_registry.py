"""Adventure identities and manuscript discovery, independent of player saves."""
import hashlib
import os
import re
from pathlib import Path

LOST="lost_mine"
FULL="shattered_obelisk_full"
PART="shattered_obelisk_part2"
BUILTINS={
    LOST:("凡戴尔的失落矿坑.md","凡戴尔的失落矿坑",1,5,"从一趟护送补给的差事开始，寻找失落的矿坑。","在凡达林见我","无冬城"),
    FULL:("凡戴尔之下_破碎方尖碑.md","凡戴尔之下：破碎方尖碑",1,12,"从第一章踏上旅程，经历全八章战役。","第1章：危险的旅程","无冬城"),
    PART:("凡戴尔之下_破碎方尖碑.md","破碎方尖碑：后篇",5,12,"从第五章回到凡达林，调查接连发生的怪事。","镇长的困扰","凡达林"),
}


def is_lost(record):
    return record.get("campaign_id",LOST)==LOST


def registry(root):
    paths={p.name:p for folder in (root,root/"adventures") if folder.is_dir()
           for p in folder.iterdir() if p.is_file() and p.suffix.lower() in (".md",".pdf")}
    books={}
    for key,(file,title,low,high,description,anchor,place) in BUILTINS.items():
        if file in paths:
            books[key]=dict(id=key,path=paths[file],title=title,low=low,high=high,description=description,anchor=anchor,place=place)
    known={v[0] for v in BUILTINS.values()}
    for name,path in paths.items():
        if name in known or path.parent!=root/"adventures":continue
        key="book_"+hashlib.sha256(name.encode()).hexdigest()[:16]
        books[key]=dict(id=key,path=path,title=path.stem,low=None,high=None,description="自定义战役",anchor="",place=path.stem)
    return books


def manuscript(book,cache):
    path=book["path"]
    if path.suffix.lower()!=".pdf":return path
    from books import library
    dest=cache/(book["id"]+str(path.stat().st_mtime_ns)+".md")
    if not dest.exists():
        pages=library._pdf_pages(path)
        dest.parent.mkdir(parents=True,exist_ok=True)
        tmp=dest.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text("\n".join(f"# 第{i}页\n{text}" for i,text in enumerate(pages,1) if text.strip()),encoding="utf8")
        os.replace(tmp,dest)
    return dest
