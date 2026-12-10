"""Private, rebuildable source index for the four local books.

Set AIDM_BOOKS_DIR to use another copy of the books. Source text is read on
the DM side; content from campaign and monster entries can disclose secrets.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import unicodedata
from bisect import bisect_right
from contextlib import closing, contextmanager
from fractions import Fraction
from functools import lru_cache
from books import adventure_registry
from books import book_bundle
from books import book_index
from books import source_sections

ROOT = Path(__file__).resolve().parents[1]
BOOKS = Path(os.environ.get("AIDM_BOOKS_DIR", ROOT))
DB = ROOT / ".aidm" / "library.sqlite3"
PATTERNS = {"phb": "*玩家手册*.pdf", "dmg": "*城主指南*.pdf",
            "monster": "怪物手册*.md", "campaign": "凡戴尔的失落矿坑.md"}
LABELS = {"phb": "玩家手册", "dmg": "城主指南", "monster": "怪物手册", "campaign": "凡戴尔的失落矿坑"}
from books.supplements import FILES as OPTIONAL
LABELS.update({kind:Path(file).stem for kind,file in OPTIONAL.items()})
ROUTES={"phb":("tce","xge","mpmm","sac","ftd","bgg","scag"),"dmg":("xge","tce","sac","scag","ftd","bgg"),"monster":("mpmm","ftd","bgg")}
VERSION = 21


def search_kinds(kinds):
    selected=[kinds] if isinstance(kinds,str) else list(PATTERNS if kinds is None else kinds)
    return list(dict.fromkeys(k for kind in selected for k in (kind,*ROUTES.get(kind,())) if k in LABELS))

_lock = threading.Lock()
_ready = None


# These headings and adjoining fragments were checked against the printed pages.
# Only the text through the indicated ending belongs to the named section.
RULE_CONTINUATIONS = {
    "phb:r137-919": ("phb:r137-932", "书记员 scribe"),
    "phb:r195-950": ("phb:r195-976", "并创作其他的类似状况。"),
    "dmg:r47-594": ("dmg:r47-613", "所有的动物。"),
    "dmg:r69-562": ("dmg:r69-592", "但对她的员工却很粗鲁。"),
    "dmg:r105-1801": ("dmg:r105-1817", "金丝象牙角杯 drinking horn"),
    "dmg:r186-734": ("dmg:r186-770", "（比如预备动作）\n。"),
    "dmg:r186-1642": ("dmg:r186-1665", "而猎物这么做时也可能会因此被抓。"),
}


def _terms(text):
    # FTS5's unicode tokenizer considers an entire Chinese clause a word.
    # Bigrams match terms inside unsegmented sentences and preserve English aliases.
    for word in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", unicodedata.normalize("NFKC", text).casefold()):
        if "\u3400" <= word[0] <= "\u9fff":
            if len(word) == 1:
                yield word
            else:
                yield from (word[i:i+2] for i in range(len(word) - 1))
        else:
            yield word


def _parts(text, length=1150):
    """Split at an original line break and retain context around the seam."""
    text = text.strip()
    start = 0
    while start < len(text):
        end = min(start + length, len(text))
        if end < len(text):
            br = text.rfind("\n", start + length // 2, end)
            if br != -1:
                end = br + 1
        yield text[start:end].strip()
        if end == len(text):
            return
        start = end - 85


def _add(db, kind, stem, title, text):
    for part, body in enumerate(_parts(text), 1):
        key = f"{kind}:{stem}:{part}"
        row = db.execute("INSERT INTO passages(id,kind,title,text) VALUES(?,?,?,?)",
                         (key, kind, title, body)).lastrowid
        db.execute("INSERT INTO terms(rowid,heading,body) VALUES(?,?,?)",
                   (row, " ".join(_terms(title)), " ".join(_terms(body))))


def _pdf_pages(path, mode="-raw"):
    exe = shutil.which("pdftotext")
    if not exe:
        raise RuntimeError("规则书首次建库需要 Poppler 的 pdftotext，请安装后重启。")
    proc = subprocess.run([exe, mode, "-enc", "UTF-8", str(path), "-"],
                          capture_output=True, check=True, timeout=240)
    return proc.stdout.decode("utf-8").replace("\r", "").split("\f")


def _index_paged_book(db, kind, raw, layouts, structure, edition=""):
    chapter = ""
    section = ""
    if min(len(raw),len(layouts))<structure["pages"]:
        raise ValueError(f"{LABELS[kind]}的文字层页数与 PDF 物理页数不符。")
    for number, page_text in enumerate(raw[:structure["pages"]], 1):
        page_text = page_text.strip()
        db.execute("INSERT INTO layouts VALUES(?,?,?)",(kind,number,layouts[number-1].strip("\n")))
        db.execute("INSERT INTO pages VALUES(?,?,?)", (kind, number, page_text))
        if not page_text:
            continue
        lines = page_text.splitlines()
        for line in lines[:3]:
            if re.match(r"^(?:第\s*\d+\s*章[：:]|附录\s*[A-Z][：:])", line) and len(line) < 100:
                chapter = line
                break
        boundaries = []
        for i, line in enumerate(lines):
            if not _heading(line):
                continue
            # Spell lists precede the descriptions. Only a spell followed by
            # actual casting data should become its own searchable heading.
            if kind == "phb" and 207 <= number <= 211 and not any(
                "施法时间" in s for s in lines[i+1:i+5]
            ):
                continue
            boundaries.append(i)
        cuts = sorted({0, *boundaries, len(lines)})
        for i, (start, end) in enumerate(zip(cuts, cuts[1:])):
            if start in boundaries:
                section = lines[start].strip()
            body = "\n".join(lines[start:end])
            if len(body.strip()) <= 10:
                continue
            title = f"{LABELS[kind]} · PDF 第 {number} 页"
            title += "".join(f" · {s}" for s in dict.fromkeys([chapter, section]) if s)
            _add(db, kind, f"p{number}" + (f"-s{i}" if i else ""), title, body)
        if kind == "phb":
            _extract_tables(db, number, page_text)
    for rec in book_index.sections(raw,structure):
        ref=f"{kind}:r{rec['start']}-{rec['offset']}"
        loc=f"PDF 第 {rec['start']} 页" if rec['start']==rec['end'] else f"PDF 第 {rec['start']}–{rec['end']} 页"
        title=f"{LABELS[kind]} · {loc} · {rec['name']}"
        text="\n".join(f"〔PDF p{p}〕\n{s}" for p,s in rec["pieces"])
        for n,chart in rec.get("supplements",[]):
            text+=f"\n〔PDF p{n}〕\n"+chart
        row = db.execute("INSERT INTO records VALUES(?,?,?,?,?,?,?,?,?)",(ref,kind,title,text,
            rec["start"],rec["end"],rec['name'],rec['trail'],rec['depth'])).lastrowid
        for alias in book_index.aliases(rec["name"]):
            db.execute("INSERT OR IGNORE INTO aliases VALUES(?,?)",(book_index.compact(alias),ref))
        db.execute("INSERT INTO record_terms(rowid,heading,trail,body) VALUES(?,?,?,?)",
            (row," ".join(_terms(rec["name"]))," ".join(_terms(rec["trail"]))," ".join(_terms(text))))
    if kind=="phb" and edition==book_index.PHB_EDITION:
        for n,(name,description) in book_index.FIGURES.items():
            ref=f"{kind}:i{n}"
            title=f"{LABELS[kind]} · PDF 第 {n} 页 · {name}（图示）"
            row = db.execute("INSERT INTO records VALUES(?,?,?,?,?,?,?,?,?)",
                       (ref,kind,title,description,n,n,name,"原页图示",10)).lastrowid
            for alias in book_index.aliases(name):
                db.execute("INSERT OR IGNORE INTO aliases VALUES(?,?)",(book_index.compact(alias),ref))
            db.execute("INSERT INTO record_terms(rowid,heading,trail,body) VALUES(?,?,?,?)",
                       (row," ".join(_terms(name)),"图示"," ".join(_terms(description))))


def _index_pdf(db, kind, path):
    raw = _pdf_pages(path)
    layouts = _pdf_pages(path,"-layout")
    structure = book_index.pdf_structure(path)
    edition = hashlib.sha256(path.read_bytes()).hexdigest() if kind=="phb" else ""
    _index_paged_book(db, kind, raw, layouts, structure, edition)


def _index_bundle(db, kind, path):
    bundle = book_bundle.read(path)
    _index_paged_book(db, kind, bundle["raw"], bundle["layouts"], bundle["structure"], bundle.get("edition", ""))


def _heading(line):
    return (4 <= len(line) <= 75
            and (line.endswith("职业表") or re.match(r"^[\u3400-\u9fff 0-9]{2,22}\s+[A-Z][a-zA-Z]",line))
            and not re.search(r"[。。，；：]", line))


def _extract_tables(db, number, text):
    if "角色升级表 Character Advancement" in text:
        rows = re.findall(r"^([\d,]+)\s+(\d+)\s+\+([2-6])\s*$", text, re.M)
        if [int(row[1]) for row in rows] == list(range(1, 21)):
            db.execute("INSERT INTO facts VALUES(?,?)", ("xp", json.dumps([int(x.replace(",","")) for x, _, _ in rows])))
    # Keep complete rows including feature names and resource counts. Every
    # row remains linked to the actual page for downstream rule validation.
    for name in re.findall(r"(野蛮人|吟游诗人|牧师|德鲁伊|战士|武僧|圣武士|游侠|游荡[者着]|术士|邪术师|法师)职业表", text):
        name = name.replace("游荡着","游荡者")  # Typo in the local table heading.
        lines = text.splitlines()
        rows = {}
        for i, line in enumerate(lines):
            m = re.match(r"^\s*(\d+)(?:st|nd|rd|th)\s*([+＋]\s*[2-6])", line, re.I)
            if m:
                level = int(m[1])
                row = line.strip()
                # A few long feature names wrap, e.g. cleric 8 and fighter 17.
                for continuation in lines[i+1:]:
                    if level == 20 or re.match(r"^\s*\d+(?:st|nd|rd|th)\s*[+＋]", continuation):
                        break
                    row += continuation.strip()
                rows[level] = row
        if len(rows) == 20:
            db.execute("INSERT OR REPLACE INTO facts VALUES(?,?)", ("class:" + name,
                       json.dumps({"page": number, "rows":[rows[n] for n in range(1,21)]}, ensure_ascii=False)))


def _parse_monster(lines, source):
    text = unicodedata.normalize("NFKC", "\n".join(lines)).replace("暗蚀","黯蚀")
    def match(pattern):
        found = re.search(pattern, text, re.M | re.I)
        return found[1].strip() if found else None
    name = match(r"^>##\s+(.+)")
    en = match(r"^>###\s+([A-Z][^\n]*)")
    xp = match(r"\*\*CR\*\*[^\n]*?\bXP\s+([\d,]+)")
    hp = match(r"\*\*生命值\*\*\s*(\d+)")
    ac = match(r"\*\*护甲等级\*\*[^\n\d]*(\d+)")
    if not xp and re.search(r"\*\*CR\*\*\s+0\s*\(PB",text) and ">### 动作" not in text:
        xp = "0"  # Intro, challenge rating: CR 0 without effective attacks.
    if not all([name, xp, hp, ac]):
        return None
    record = {"name":name,"english":en,"xp":int(xp.rstrip(",").replace(",","")),
              "hp":int(hp),"ac":int(ac),"source":source}
    dice=re.search(r"\*\*生命值\*\*\s*\d+\s*\(\s*(\d+)d(\d+)\s*([+-]\s*\d+)?",text,re.I)
    if dice:record["hit_dice_max"]=max(int(hp),int(dice[1])*int(dice[2])+int((dice[3] or "0").replace(" ","")))
    speed = match(r"\*\*速度\*\*\s*(\d+)")
    stats = match(r"^>\|(\s*\d+\s*\([+-]\d+\)\s*\|.*)")
    if speed is not None:
        record["speed"] = int(speed)
    if stats:
        scores = [int(s) for s in re.findall(r"(\d+)\s*\([+-]\d+\)", stats)]
        record.update(zip(("str","dex","con","int","wis","cha"), scores))
    header=re.search(r"^>\*([^\s*]*型)\s+([^\s,(]+)",text,re.M)
    if header:record.update(size=header[1],creature_type=header[2])
    body=text.split("> #####")[0]
    from books.monster_text import action_name
    record["stat_traits"]={}
    record["charged_actions"]={}
    damages={"钝击","穿刺","挥砍","闪电","雷鸣","强酸","火焰","冷冻","寒冷","力场","死灵","黯蚀","光耀","心灵","毒素"}
    for label,values in re.findall(r"\*\*(免疫|状态免疫|伤害免疫|抗性|伤害抗性|易伤|伤害易伤)\*\*([^\n]+)",body):
        for clause in values.strip().split(";"):
            if "非魔法" in clause:continue
            for word in re.split(r"[,、]",clause):
                word=word.strip()
                field=("damage_immunities" if word in damages else "condition_immunities") if "免疫" in label else "resistances" if "抗性" in label else "vulnerabilities"
                record.setdefault(field,[]).append(word)
    for title,detail in re.findall(r"^>\*\*\*([^*]+?)[.。]\*\*\*\s*([^\n]+)",body,re.M):
        record["stat_traits"][action_name(title)]=detail.strip()
        charged=re.fullmatch(r"(.+?)\s*\(充能\s*(\d)(?:[–—~-](\d))?\)",title)
        if charged:record["charged_actions"][charged[1].strip()]={"low":int(charged[2]),"high":int(charged[3] or charged[2]),"text":detail}
    # Unlabelled continuation paragraphs belong to the preceding printed action.
    for title,extra in re.findall(r"^>\*\*\*([^*]+?)[.。]\*\*\*[^\n]*\n((?:^>(?![#*|>-])[^\n]*\n)+)",body,re.M):
        key=action_name(title)
        if key in record["stat_traits"] and record["stat_traits"][key] and "吞下" in record["stat_traits"][key]:
            record["stat_traits"][key]+=" "+extra.replace(">","").strip()
    from books.monster_text import regeneration,save_profile
    if recovery:=regeneration(record["stat_traits"].get("再生","")):
        record["regeneration"]=recovery
    flight=re.search(r"飞行\s*(\d+)\s*(?:英)?尺",body)
    if flight:record["flight_speed"]=int(flight[1])
    action_section=body.partition(">### 动作")[2].split(">### ")[0]
    bonus_section=body.partition(">### 附赠动作")[2].split(">### ")[0]
    if bonus_section:
        record["bonus_actions"]=[action_name(n) for n in re.findall(r"^>\*\*\*([^*]+?)[.。]\*\*\*",bonus_section,re.M)]
    record["save_actions"]={name:True for name,detail in record["stat_traits"].items()
        if (name in action_section or name in record.get("bonus_actions",())) and "(充能" not in name and "命中" not in detail and save_profile(detail)}
    for action,detail in record["stat_traits"].items():
        if "随机" not in detail:continue
        section=body.partition(detail)[2].split(">***",1)[0]
        entries=re.findall(r"^>\s*-\s*\*(\d+)\.\s*([^*]+)\*\s*(.+)",section,re.M)
        if entries:
            record.setdefault("random_actions",{})[action]=[{"index":int(i),"name":n,"text":v} for i,n,v in entries]
    resistance=re.search(r"传奇抗性\s*\((\d+)/日\)",body)
    if resistance:record["legendary_resistance"]=int(resistance[1])
    legend=body.partition(">### 传奇动作")[2].split(">### ")[0]
    if legend:
        cap=re.search(r"传奇动作次数\s*:\s*(\d+)",legend)
        record["legendary_max"]=int(cap[1]) if cap else 3
        record["legendary_actions"]={}
        for title,detail in re.findall(r"^>\s*-\s*\*\*(.+?)[.。]\*\*\s*(.+)",legend,re.M):
            price=re.search(r"\s*\(\s*(?:消耗|花费)\s*(\d+)\s*(?:次|个)?\s*动作\s*\)\s*$",title)
            label=title[:price.start()] if price else title
            record["legendary_actions"][label.strip()]={"cost":int(price[1]) if price else 1,"text":detail.strip()}
    for name,spec in record["charged_actions"].items():
        if "选择以下选项之一" in spec["text"]:
            section=body.split(spec["text"],1)[1].split(">###",1)[0]
            record.setdefault("charge_options",{})[name]=dict(re.findall(r"^>\*\*\*([^*]+?)[.。]\*\*\*\s*([^\n]+)",section,re.M))
            for option in record["charge_options"][name]:
                record["save_actions"].pop(option,None)
    spells={}
    for rank,slots,line in re.findall(r"^>(戏法|\d+环)\s*\((随意|\d+\s*法术位)\)\s*:\s*([^\n]+)",body,re.M):
        level=0 if rank=="戏法" else int(rank[:-1])
        for spell in re.findall(r"\*([^*]+?)\*(?=[*,\s]|$)",line.strip()):spells[spell.strip()]=level
        if level:record.setdefault("monster_slots",{})[str(level)]=int(slots.split("法")[0])
    uses={}
    for label,line in re.findall(r"^>\s*(随意|(?:每项)?\d+/日)\s*:\s*([^\n]+)",body,re.M):
        for spell in re.findall(r"\*([^*]+)\*",line):
            uses[spell]=None if label=="随意" else int(re.search(r"\d+",label)[0])
            spells.setdefault(spell,0)
    if uses:record["innate_uses"]=uses
    if spells:
        record["monster_spells"]=spells
        record["casting_dc"]=int(match(r"法术豁免DC\s*(\d+)") or 10)
        record["casting_ability"]={"智力":"int","感知":"wis","魅力":"cha"}.get(match(r"(?:施法属性为|使用|采用|以)\s*(智力|感知|魅力)") or match(r"(智力|感知|魅力)(?:是|为)(?:其|该生物的|此法术的|它的)?施法属性"),"int")
    attacks = []
    for line in text.splitlines():
        hit = re.search(r"命中\s*([+-]\s*\d+)", line) or re.search(
            r"([+-]\s*\d+)\s*(?:攻击)?命中", line)
        if hit is None:
            continue
        damage = re.search(r"\((\d+\s*d\s*\d+(?:\s*[+-]\s*\d+)?)\)", line, re.I)
        combined = re.search(r"\((\d+d\d+(?:\s*[+-]\s*\d+)?)\s*(?:外加|加上)\s*(\d+d\d+)\)",line,re.I)
        if combined:damage=combined
        flat = re.search(r"\*命中[:：]\*\s*(?:造成)?\s*(\d+)\s*点",line)
        attack = re.match(r">\*\*\*([^*.。]+)", line)
        if attack and (damage or flat):
            attacks.append({"name":action_name(attack[1]), **({"extra_weapon_dice":combined[2]} if combined else {}), **({"qualifier":attack[1]} if action_name(attack[1])!=attack[1] else {}), "attack_bonus":int(hit[1].replace(" ","")),
                            "damage":(damage or flat)[1].replace(" ","")})
    if attacks:
        record.update(attack_bonus=attacks[0]["attack_bonus"], damage=attacks[0]["damage"], attacks=attacks)
    return record


def _index_md(db, kind, path):
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    levels = {}
    start, i = 0, 0
    label = LABELS[kind]
    def section(end):
        if end > start and any(s.strip(" #_\t") for s in lines[start:end]):
            title = " · ".join([label, *levels.values()]) + f"（第 {start+1} 行）"
            _add(db, kind, f"L{start+1}", title, "\n".join(lines[start:end]))
    seen = set()
    while i < len(lines):
        line = lines[i]
        if line.startswith(">## "):
            section(i)
            end = i+1
            while end < len(lines) and lines[end].startswith(">") and not lines[end].startswith(">## "):
                end += 1
            name = line[4:].strip()
            title = f"{label} · {name}（数据块，第 {i+1} 行）"
            block = lines[i:end]
            digest = hashlib.sha256("\n".join(block).encode()).digest()
            if digest not in seen:
                seen.add(digest)
                _add(db, kind, f"L{i+1}", title, "\n".join(block))
                stat = _parse_monster(block, title)
                if stat:
                    aliases = [name,stat["name"],stat["english"]]
                    nickname = re.fullmatch(r'["“]([^"”]+)["”](.+)',name)
                    if nickname:
                        aliases.extend(nickname.groups())
                    for alias in aliases:
                        if alias:
                            db.execute("INSERT OR IGNORE INTO monsters VALUES(?,?)",
                                       (alias.casefold(), json.dumps(stat,ensure_ascii=False)))
            start = i = end
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading:
            section(i)
            depth = len(heading[1])
            levels = {k:v for k,v in levels.items() if k < depth}
            levels[depth] = heading[2].strip()
            start = i
        i += 1
    section(i)
    if kind=="campaign":
        _named_variants(db,lines)


def _named_variants(db, lines):
    """Read inline NPC adjustments to a base stat block in the adventure.

    Only copy an actual indexed stat block. HP here is a named NPC's normal
    maximum; transient injuries in an individual scene remain scene state.
    """
    named = r"([\u3400-\u9fff·]{2,16})"
    stat = r"\*\*([^*\s，。]+)\*\*"
    kings = re.compile(r"^" + named + r"是[^，。]*?" + stat + r"，拥有(\d+)点?生命值")
    after = re.compile(r"拥有(\d+)点?生命值的" + stat + r"，名叫" + named)
    bracket = re.compile(r"(?:^|由|是|和|与|，)([^是由和与，。 （）]{2,16})（一(?:只|个|名)拥有(\d+)点?生命值的" + stat)
    named_after = re.compile(r"(?:名叫|名为)\*{0,2}" + named + r"\*{0,2}的\*{0,2}([\u3400-\u9fff]{2,8})")
    simple = re.compile(r"这个([\u3400-\u9fff]{2,8})名叫" + named)
    def save(name, species, hp, i):
        row = db.execute("SELECT data FROM monsters WHERE name=?", (species,)).fetchone()
        if not row:
            return
        rec = json.loads(row[0])
        rec.update(name=name,base=species,source=f"{LABELS['campaign']} · 第 {i+1} 行；{rec['source']}")
        if hp:
            rec["hp"] = int(hp)
        db.execute("INSERT OR IGNORE INTO monsters VALUES(?,?)",(name,json.dumps(rec,ensure_ascii=False)))

    for i,line in enumerate(lines):
        for m in kings.finditer(line):
            save(m[1],m[2],m[3],i)
            if m[1].endswith(("君王","国王")):
                stem = m[1][:-2]
                for alias in (stem,stem+"国王",stem+"君王"):
                    save(alias,m[2],m[3],i)
        for m in after.finditer(line):
            save(m[3],m[2],m[1],i)
        for m in bracket.finditer(line):
            save(m[1],m[3],m[2],i)
        for m in named_after.finditer(line):
            save(m[1],m[2],None,i)
        for m in simple.finditer(line):
            save(m[2],m[1],None,i)
        leader = re.search(stat + r".{0,65}拥有(\d+)点?生命值的首领",line)
        if leader:
            context = "\n".join(lines[i+1:i+10])
            for m in re.finditer(re.escape(leader[1])+r"首领"+named+r"是",context):
                save(m[1],leader[1],leader[2],i)


def bind_adventure(key):
    """Called once in a dedicated manuscript worker, before any cached lookup."""
    global DB, _ready
    book=adventure_registry.registry(BOOKS)[key]
    if key!=adventure_registry.LOST:
        DB=ROOT/".aidm"/("library-"+book["path"].stem+".sqlite3")
    PATTERNS["campaign"]=str(adventure_registry.manuscript(book,ROOT/".aidm"/"manuscripts").resolve())
    LABELS["campaign"]=book["path"].stem
    _ready=None


def _files():
    result = {}
    for kind, pattern in PATTERNS.items():
        found = [Path(pattern)] if Path(pattern).is_absolute() else sorted(BOOKS.glob(pattern))
        if not found and pattern.casefold().endswith(".pdf"):
            bundle = book_bundle.find_bundle(BOOKS, kind)
            if bundle:
                found = [bundle]
        if len(found) != 1:
            raise FileNotFoundError(f"{BOOKS} 需要一份匹配 {pattern} 的资料，找到 {len(found)} 份。")
        result[kind] = found[0]
    result.update({kind:BOOKS/file for kind,file in OPTIONAL.items() if (BOOKS/file).is_file()})
    return result


@contextmanager
def _build_lock():
    """A lock owned by SQLite is released by the OS if a builder exits."""
    DB.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(DB.with_suffix(".build-lock.sqlite3"),timeout=600)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        try:
            yield
        finally:
            lock.rollback()


def _current_index(signature):
    if not DB.is_file():
        return False
    try:
        with closing(sqlite3.connect(DB,timeout=30)) as db:
            return db.execute("SELECT value FROM facts WHERE key='signature'").fetchone()==(signature,)
    except sqlite3.DatabaseError:
        return False


def _publish_index(tmp,dest):
    # Windows denies renaming an open database file. SQLite's online backup
    # holds a transaction on the destination, preserves open file handles and
    # publishes the entire new schema and its rows in one commit.
    with closing(sqlite3.connect(tmp)) as source, closing(sqlite3.connect(dest,timeout=120)) as target:
        source.backup(target,pages=512,sleep=.05)


_batch=threading.local()


@contextmanager
def fixed_book_snapshot():
    """Reuse immutable source reads during a single bulk validation."""
    prepare()
    old=getattr(_batch,"reads",None)
    _batch.reads={}
    try:
        yield
    finally:
        _batch.reads=old


def prepare():
    """Build under a private temporary name; parallel readers see a whole index."""
    global _ready
    if getattr(_batch,"reads",None) is not None:return
    files = _files()
    signature = str((VERSION, [(str(p.resolve()), p.stat().st_size, p.stat().st_mtime_ns) for p in files.values()]))
    if _ready == signature and DB.is_file():
        return
    if _current_index(signature):
        _ready=signature
        return
    with _lock, _build_lock():
        if _current_index(signature):
            _ready=signature
            return
        fd, tmp = tempfile.mkstemp(dir=DB.parent,suffix=".sqlite3")
        os.close(fd)
        try:
            with closing(sqlite3.connect(tmp)) as db:
                db.executescript("""
                    CREATE TABLE facts(key TEXT PRIMARY KEY, value TEXT);
                    CREATE TABLE passages(id TEXT UNIQUE,kind TEXT,title TEXT,text TEXT);
                    CREATE INDEX passages_kind ON passages(kind);
                    CREATE VIRTUAL TABLE terms USING fts5(heading,body,content='');
                    CREATE TABLE pages(kind TEXT,number INTEGER,text TEXT,PRIMARY KEY(kind,number));
                    CREATE TABLE layouts(kind TEXT,number INTEGER,text TEXT,PRIMARY KEY(kind,number));
                    CREATE TABLE records(id TEXT PRIMARY KEY,kind TEXT,title TEXT,text TEXT,
                        start INTEGER,end INTEGER,name TEXT,trail TEXT,depth INTEGER);
                    CREATE TABLE aliases(alias TEXT,id TEXT,PRIMARY KEY(alias,id));
                    CREATE VIRTUAL TABLE record_terms USING fts5(heading,trail,body,content='');
                    CREATE TABLE monsters(name TEXT PRIMARY KEY, data TEXT);
                """)
                for kind,path in files.items():
                    if book_bundle.is_bundle(path):
                        _index_bundle(db,kind,path)
                    elif path.suffix.lower() == ".pdf":
                        _index_pdf(db,kind,path)
                    else:
                        _index_md(db,kind,path)
                if db.execute("SELECT count(*) FROM facts WHERE key='xp'").fetchone()[0] != 1:
                    raise ValueError("玩家手册的 20 级经验表无法完整读取。请核查原版 PDF 第 15 页。")
                db.execute("INSERT INTO facts VALUES('signature',?)", (signature,))
                db.commit()
            _publish_index(tmp,DB)
            _ready = signature
        finally:
            Path(tmp).unlink(missing_ok=True)


def _single(query,args):
    cache=getattr(_batch,"reads",None)
    if cache is None:return _query_one(query,args)
    key=(query,args)
    if key not in cache:cache[key]=_query_one(query,args)
    return cache[key]


def _query_one(query, args):
    prepare()
    with closing(sqlite3.connect(DB)) as db:
        row = db.execute(query,args).fetchone()
        return row[0] if row else None


def page(kind, number):
    return _single("SELECT text FROM pages WHERE kind=? AND number=?", (kind, number)) or ""


def monster(name):
    key=unicodedata.normalize("NFKC",name).strip().casefold()
    value = _single("SELECT data FROM monsters WHERE name=?", (key,))
    # The monster manual's creature-type introduction uses these alternate names.
    if not value and key in {"飞马","地狱犬"}:
        return monster({"飞马":"天马","地狱犬":"地狱猎犬"}[key])
    if not value:return None
    record=json.loads(value)
    if "stat_traits" not in record:
        ref=statblock_id(record.get("source"))
        hit=read(ref) if ref else None
        if hit:
            parsed=_parse_monster(hit["text"].splitlines(),record["source"]) or {}
            record={**parsed,**record}
    return record


# General Chinese role aliases mapping improvised everyday NPCs to canonical Monster Manual Appendix B statblocks.
NPC_ARCHETYPE_ALIASES = {
    **dict.fromkeys(("普通人","村民","镇民","市民","乡民","路人","旅人","行旅","过路人","商贩","商人","小贩","行商","货郎","店主","掌柜","伙计","车夫","马夫","农夫","渔夫","樵夫","工匠","铁匠","木匠","学徒","水手","仆人","侍者","酒保","旅店老板","老人","孩子"), "平民"),
    **dict.fromkeys(("守卫","护卫","卫兵","哨兵","城卫","巡卫","士兵","民兵","看守","狱卒","镖师"), "警卫"),
    **dict.fromkeys(("强盗","盗匪","山贼","劫匪","土匪","马贼","毛贼","盗贼","海盗","歹徒"), "匪徒"),
    **dict.fromkeys(("强盗首领","强盗头目","匪首","山贼头目","盗匪首领"), "匪帮队长"),
    **dict.fromkeys(("密探","探子","暗探","细作","线人"), "间谍"),
    **dict.fromkeys(("侦察兵","探路者","猎手","游骑兵"), "斥候"),
    **dict.fromkeys(("法师","施法者","奥术师"), "魔法师"),
    **dict.fromkeys(("牧师","神官","神父","修女"), "祭司"),
    **dict.fromkeys(("打手","恶棍","地痞","混混","帮派成员"), "暴徒"),
    **dict.fromkeys(("野蛮人","狂徒"), "狂战士"),
    **dict.fromkeys(("部落战士","蛮族战士"), "部族武者"),
    **dict.fromkeys(("佣兵","雇佣兵","退伍兵","队长"), "老兵"),
}


def resolve_monster(name):
    """Resolve an exact statblock or a standard MM Appendix B humanoid archetype alias."""
    found = monster(name)
    if found:
        return found
    key = unicodedata.normalize("NFKC", str(name or "")).strip().casefold()
    alias = NPC_ARCHETYPE_ALIASES.get(key)
    return monster(alias) if alias else None


def monster_suggestions(name, limit=5):
    """Return close local monster names to help callers self-correct without blind guessing."""
    import difflib
    prepare()
    key = unicodedata.normalize("NFKC", str(name or "")).strip().casefold()
    with closing(sqlite3.connect(DB)) as db:
        names = [r[0] for r in db.execute("SELECT name FROM monsters")]
    hits = difflib.get_close_matches(key, names, n=limit, cutoff=0.35)
    if not hits and key:
        hits = [n for n in names if key in n or (len(n) >= 2 and n in key)][:limit]
    return hits


def xp_thresholds():
    return json.loads(_single("SELECT value FROM facts WHERE key=?",("xp",)))


def statblock_id(source):
    """Locate the actual stat block, including module originals and module variants."""
    if source and re.fullmatch(r"[a-z]+:L\d+",source) and source.partition(":")[0] in LABELS:return source
    label=(source or "").rsplit("；",1)[-1]
    line=re.search(r"数据块[，,]\s*第\s*(\d+)\s*行",label)
    if line:
        for kind in ("monster","campaign",*OPTIONAL):
            if LABELS[kind] in label:return f"{kind}:L{line[1]}"
    return None


def class_rows(name):
    if name=="奇械师":
        from books.supplements import CLASS_ROWS
        return CLASS_ROWS[:]
    if name == "魔契师":
        name = "邪术师"
    data = _single("SELECT value FROM facts WHERE key=?",("class:" + name,))
    return json.loads(data)["rows"] if data else []


AMMO_ALIASES={"箭矢":"箭","箭支":"箭","弩箭":"弩矢"}


@lru_cache(maxsize=1)
def _items(signature):
    records = {}
    for number in (145,149,150,151,154,157):
        text = page("phb", number)
        lines = text.replace("\n（","（").splitlines()
        for line in lines:
            good = re.match(r"^(\d+) (cp|sp|gp) (1 .+)$",line)
            if number == 157 and good:
                cost, cur, alternatives = good.groups()
                unit = ""
                for part in alternatives.split("或"):
                    row = re.match(r"\s*(?:1\s*(磅|平方码|头|只)\s*)?([\u3400-\u9fff]+)\s+([a-z ]+)",part)
                    if not row:
                        continue
                    unit = row[1] or unit
                    cn, english = row[2], row[3].strip()
                    rec = {"name":cn,"english":english,"price_cp":int(cost)*{"cp":1,"sp":10,"gp":100}[cur],
                           "weight_lb":1 if unit=="磅" else None,"lot_size":1,"description":"1"+unit,
                           "trade_good":True,"source":"玩家手册 · PDF 第 157 页"}
                    records[cn] = records[english] = rec
                continue
            pack = re.match(r"^([\u3400-\u9fff]+套组)\s+(.+?Pack)（(\d+) gp）",line)
            if number == 151:
                if not pack:
                    continue
                cn, english, cost = pack.groups()
                cur, tail, described = "gp", "", english
            else:
                m = re.match(r"^([\u3400-\u9fff]+)\s+([A-Za-z].*?)\s+([\d,]+)\s+([csegp]p)\s+(.+)$",line)
                if not m:
                    continue
                cn, described, cost, cur, tail = m.groups()
                english = re.split(r"[（(]|\s或",described)[0].strip()
            price = int(cost.replace(",","")) * {"cp":1,"sp":10,"ep":50,"gp":100,"pp":1000}[cur]
            weight = None
            w = re.search(r"(?<![\d/])(\d+½|½|\d+/\d+|\d+(?:\.\d+)?)\s*磅", tail)
            if w and not (number==157 and "尺" in tail):
                pounds = w[1]
                weight = float((int(pounds[:-1] or "0") + 0.5) if pounds.endswith("½") else Fraction(pounds))
            count = re.search(r"[（(](\d+)[）)]|[（(]一包\s*(\d+)\s*[粒枚]|[（(](\d+)\s*根",described)
            unit_count = int(next(v for v in count.groups() if v)) if count else 1
            rec = {"name":cn, "english":english,"price_cp":price,"weight_lb":weight,"lot_size":unit_count,
                   "description":described,"source":f"玩家手册 · PDF 第 {number} 页"}
            for alias in [cn,english]:
                records[alias.casefold()] = rec
            alternative = re.search(r"或([\u3400-\u9fff]+)\s+([a-z]+)",described)
            if alternative:
                for alias in alternative.groups():
                    records[alias.casefold()] = rec
    for alias,canonical in AMMO_ALIASES.items():
        if canonical in records:records.setdefault(alias,records[canonical])
    return records


def item(name):
    """Market price and weight refer to an entire listed lot (e.g. 20 arrows)."""
    prepare()
    rec = _items(_ready).get(name.strip().casefold())
    return rec.copy() if rec else None


def market_names():
    """Chinese printed names, including alternatives sharing the same row."""
    prepare()
    return {name:rec["name"] for name,rec in _items(_ready).items() if re.search(r"[\u3400-\u9fff]",name)}


def entry(source_id):
    """Resolve an ID from search to the original text and citation."""
    prepare()
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT id,title,kind,text FROM passages WHERE id=?", (source_id,)).fetchone()
        return dict(row) if row else None


def page_layout(kind, number):
    """Physical rows preserve header-to-cell alignment in wide printed tables."""
    return _single("SELECT text FROM layouts WHERE kind=? AND number=?",(kind,number)) or ""


@lru_cache(maxsize=4)
def _md_lines(path, stamp):
    return Path(path).read_text(encoding="utf-8-sig").splitlines()


@lru_cache(maxsize=4)
def _md_starts(path,stamp):
    return [i+1 for i,s in enumerate(_md_lines(path,stamp)) if re.match(r"^(?:#{1,6}|>##)\s",s)]


@lru_cache(maxsize=1)
def _anchor_titles():
    return json.loads((ROOT / "source_anchor_titles.json").read_text(encoding="utf8"))


def _anchor_record(db,sid):
    columns="rowid AS ordinal,id,title,kind,text,start,end,trail,depth,name"
    rec=db.execute(f"SELECT {columns} FROM records WHERE id=?",(sid,)).fetchone()
    expected=_anchor_titles().get(sid)
    if not expected or rec and book_index.compact(rec["name"])==book_index.compact(expected):
        return rec
    prefix,offset=sid.rsplit("-",1)
    rows=db.execute(f"SELECT {columns} FROM records WHERE id GLOB ?",(prefix+"-[0-9]*",))
    matches=[row for row in rows if book_index.compact(row["name"])==book_index.compact(expected)]
    return min(matches,key=lambda row:abs(int(row["id"].rsplit("-",1)[1])-int(offset)),default=None)


@lru_cache(maxsize=1)
def _anchor_spans():
    return json.loads((ROOT / "source_anchor_spans.json").read_text(encoding="utf8"))


def _read_anchor_spans(db,sid):
    # Some old headings became inline text. Verify the original passage itself
    # before slicing the new extractor's page, keeping its actual whitespace.
    entry=_anchor_spans().get(sid)
    if not entry:return None
    pieces=[]
    for page,start,length,digest in entry["spans"]:
        row=db.execute("SELECT text FROM pages WHERE kind=? AND number=?",(sid[:3],page)).fetchone()
        if not row:return None
        raw=row[0]
        positions=[i for i,char in enumerate(raw) if not char.isspace()]
        if start+length>len(positions):return None
        body=raw[positions[start]:positions[start+length-1]+1]
        if hashlib.sha256("".join(body.split()).encode()).hexdigest()[:20]!=digest:return None
        pieces.append(f"〔PDF p{page}〕\n"+body)
    result={k:entry[k] for k in ("title","trail","depth")}
    return dict(result,id=sid,kind=sid[:3],text="\n".join(pieces),start=entry["spans"][0][0],end=entry["spans"][-1][0])


def read(source_id):
    cache=getattr(_batch,"reads",None)
    if cache is None:return _read(source_id)
    from copy import deepcopy
    if source_id not in cache:cache[source_id]=_read(source_id)
    return deepcopy(cache[source_id])


def _read(source_id):
    """Resolve a section, page, or cited passage to a complete source reading."""
    if isinstance(source_id,str) and re.match(r"^(phb|dmg):t-",source_id):
        from books.book_tables import read as read_table
        return read_table(source_id)
    prepare()
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        rec=_anchor_record(db,source_id)
        if source_id in source_sections.RANGES:
            verified=source_sections.read(db,source_id,rec,LABELS)
            if verified:return {**verified,"id":source_id}
        if rec is None or source_id in source_sections.RANGES:
            if restored:=_read_anchor_spans(db,source_id):return restored
        if rec:
            result=dict(rec)
            result.pop("name",None)
            result["id"]=source_id
            ordinal=result.pop("ordinal")
            if source_id in RULE_CONTINUATIONS:
                child_id, last_words = RULE_CONTINUATIONS[source_id]
                child = db.execute(
                    "SELECT text FROM records WHERE id=? AND rowid=? AND kind=? AND start=?",
                    (child_id, ordinal + 1, rec["kind"], rec["end"]),
                ).fetchone()
                if child:
                    text = child["text"].removeprefix(f"〔PDF p{rec['end']}〕\n")
                    before, ending, _ = text.partition(last_words)
                    if ending:
                        result["text"] += "\n" + before + ending
                        for page in re.findall(r"(?m)^〔PDF p(\d+)〕$", before):
                            result["end"] = max(result["end"], int(page))
            if rec["kind"]=="phb" and 211<=rec["start"]<=289 and "施法时间" in rec["text"][:260]:
                for tail in db.execute("SELECT text,end,start,trail FROM records WHERE kind='phb' AND rowid>? ORDER BY rowid LIMIT 10",(ordinal,)):
                    if tail["start"]>289 or "施法时间" in tail["text"][:260] or "Spell Descriptions" not in tail["trail"]:
                        break
                    result["text"]+="\n"+tail["text"]
                    result["end"]=max(result["end"],tail["end"])
            return result
    page_id=re.fullmatch(r"(phb|dmg):p(\d+)(:layout)?",source_id)
    if page_id:
        kind,n=page_id[1],int(page_id[2])
        layout=bool(page_id[3])
        body=_single(f"SELECT text FROM {'layouts' if layout else 'pages'} WHERE kind=? AND number=?",(kind,n))
        if body is None: return None
        result={"id":source_id,"title":f"{LABELS[kind]} · PDF 第 {n} 页"+(" · 表格版式" if layout else ""),
                "kind":kind,"text":body,"start":n,"end":n}
        if kind=="phb" and n in book_index.FIGURES:
            figure=_single("SELECT text FROM records WHERE id=?",(f"phb:i{n}",))
            if figure:
                result["figure"]={"id":f"phb:i{n}","caption":figure}
        return result
    md_id=re.fullmatch(r"([a-z]+):L(\d+)(?::\d+)?",source_id)
    if md_id:
        kind,n=md_id[1],int(md_id[2])
        path=_files().get(kind)
        if not path or path.suffix.lower()!=".md":return None
        stamp=path.stat().st_mtime_ns
        lines=_md_lines(str(path),stamp)
        if not 1<=n<=len(lines):return None
        starts=_md_starts(str(path),stamp)
        n=starts[max(0,bisect_right(starts,n)-1)]
        first=entry(f"{kind}:L{n}:1") or {"kind":kind,"title":f"{LABELS[kind]} · {lines[n-1].lstrip('># ')}（第 {n} 行）"}
        is_stat=lines[n-1].startswith(">## ")
        end=n
        while end<len(lines):
            s=lines[end]
            if re.match(r"^#{1,6}\s|^>## ",s) or is_stat and not s.startswith(">"):
                break
            end+=1
        return {**first,"text":"\n".join(lines[n-1:end]).strip(),"start":n,"end":end,
                "id":f"{kind}:L{n}"}
    return entry(source_id)


def _subject_terms(query):
    # Language used by players often differs from the book's index. Expand
    # general rule concepts, keeping the original query for entity matching.
    hints=[]
    concepts=[
        (r"年龄|成年|寿命|活.{0,5}岁|活多久","年龄 成年 岁 特质"),
        (r"身高|多高|体重|多重","体型 身高 体重 尺 磅"),
        (r"属性.{0,5}(加|提升)|敏捷加|智力加|力量加|感知加|体质加|魅力加","属性值加成 特质"),
        (r"走多快|步行|移动速度|能走多远","速度 步行 尺"),
        (r"名字|姓氏|取名","姓名 名字"),
        (r"随机.{0,22}地下城|地下城.{0,20}d\d+","地下城 位置 建造者 历史 随机"),
        (r"宝库|库藏|掉落|宝藏表","宝藏 宝库 库藏 钱币"),
        (r"几个.{0,4}怪物|多只怪物|调整后.{0,5}经验","遭遇 经验值 倍率 调整"),
        (r"法术位|已知戏法|几环|哪几环|几次狂暴|熟练加值","职业表 职业等级"),
        (r"年龄|年纪|寿命","种族"),
        (r"专长|前置条件","先决条件 专长"),
    ]
    for pattern,terms in concepts:
        if re.search(pattern,query,re.I): hints.append(terms)
    return " ".join(hints)


@lru_cache(maxsize=1)
def _subjects(signature):
    # Recover meaningful ancestors from this edition rather than guessing
    # who has a feature. Generic "职业特性" breadcrumbs aren't identities.
    with closing(sqlite3.connect(DB)) as db:
        paths=[row[0] for row in db.execute("SELECT DISTINCT trail FROM records WHERE kind='phb'")]
    ancestors={}
    for trail in paths:
        chain=trail.split(" › ")
        if len(chain)<3 or not re.match(r"第[23]章",chain[1]):
            continue
        name=book_index.aliases(chain[2])
        zh=next((s for s in name if re.fullmatch(r"[\u3400-\u9fff]{2,7}",s)),"")
        if zh and zh not in ("选择种族","种族特质","职业特性"):
            ancestors[zh]=chain[2]
    return ancestors


# The adventure and DMG use these translations for the same English headings.
CAMPAIGN_ITEM_NAMES={
    "防护戒指":"防御戒指",
    "跑跳之靴":"跳跑之靴",
    "隐形药水":"隐身药水",
}


def adventure_item_entry(hit):
    return bool(hit and hit.get("kind")=="campaign"
                and re.search(r"附录[A-Z]?[：:]魔法物品 · ",hit["title"])
                and re.match(r"#{2,6} ",hit["text"]) and "物品详述（" not in hit["title"])


def lookup(query,kinds=None,limit=4):
    """Use original-language headings and return full, cross-page records.

    Explicit IDs are lossless. “玩家手册 第149页 表格” yields the physical
    layout for the complete page. Multiple results can share a book heading
    (e.g. spellcasting), so preserve both the chapter trail and page.
    """
    selected=search_kinds(kinds)
    q=str(query).strip()
    for alt,canonical in {"动物交谈术":"动物交谈","植物交谈术":"植物交谈","异界盟誓":"异界誓盟"}.items():
        q=q.replace(alt,canonical)
    if not selected or limit<=0 or not q: return []
    if re.fullmatch(r"[a-z]+:[\w:\-]+",q):
        hit=read(q)
        return [hit] if hit and hit["kind"] in selected else []
    pm=re.search(r"(?:第\s*(\d+)\s*页|\bp(?:age)?\.?\s*(\d+)\b)",q,re.I)
    if pm:
        page_kinds=[k for k in selected if k in ("phb","dmg")]
        hint=next((k for k in page_kinds if LABELS[k] in q or k.lower() in q.lower()),None)
        if hint: page_kinds=[hint]
        suffix=":layout" if "表" in q or "layout" in q.casefold() else ""
        refs=[read(f"{k}:p{pm[1] or pm[2]}{suffix}") for k in page_kinds]
        return [r for r in refs if r][:limit]
    augmented=q+" "+_subject_terms(q)
    pdf_query=q
    if "dmg" in selected:
        for campaign_name,handbook_name in CAMPAIGN_ITEM_NAMES.items():
            pdf_query=pdf_query.replace(campaign_name,handbook_name)
        if pdf_query!=q:augmented+=" "+pdf_query
    words=list(dict.fromkeys(_terms(augmented)))[:75]
    if not words:return []
    prepare()
    rows=[]
    pdf=[k for k in selected if k in ("phb","dmg")]
    if pdf:
        marks=",".join("?" for _ in pdf)
        expr=" OR ".join(f'"{w}"' for w in words)
        norm=book_index.compact(pdf_query)
        named=[(key,ancestor) for key,ancestor in _subjects(_ready).items() if key in q]
        # “半精灵” is a distinct race, not a partial query for “精灵”.
        named=[(k,v) for k,v in named if not any(k!=other and k in other for other,_ in named)]
        with closing(sqlite3.connect(DB)) as db:
            db.row_factory=sqlite3.Row
            for name,table_id in source_sections.TABLE_NAMES.items():
                if table_id[:3] in pdf and name in norm and source_sections.matches_index_page(db,table_id):
                    rows.append((-10001 if name==norm else -200,table_id))
            matches=db.execute(f"""SELECT r.id,r.name,r.trail,r.start,r.kind,r.text,bm25(record_terms,12,2,1) AS s
                FROM record_terms JOIN records r ON r.rowid=record_terms.rowid
                WHERE record_terms MATCH ? AND r.kind IN ({marks}) ORDER BY s LIMIT 80""",(expr,*pdf)).fetchall()
            exact=db.execute(f"""SELECT r.id,r.name,r.trail,r.start,r.kind,r.text,0 AS s FROM aliases a JOIN records r
                ON r.id=a.id WHERE a.alias=? AND r.kind IN ({marks})""",(norm,*pdf)).fetchall()
            for row in [*matches,*exact]:
                aliases=[book_index.compact(a) for a in book_index.aliases(row["name"])]
                strong=max((len(a) for a in aliases if a==norm or (len(a)>=2 and a in norm)),default=0)
                # BM25 includes the enclosing class/race/category breadcrumbs.
                # A short title occurring in a question (e.g. "法师") should
                # not eclipse a more specific referenced mechanism or table.
                score=(-10000 if norm in aliases else -min(28,2.7*strong))+row["s"]
                if row["name"].endswith("职业表") and row["name"][:-3] in q and "职业表" in augmented:
                    score-=42
                if row["name"].endswith("Traits") and any(
                       a.endswith("特质") and a[:-2] in q for a in aliases) and "特质" in augmented:
                    score-=28
                if row["start"]==3 and not re.search(r"目录|哪一章|第几章",q):
                    score+=45
                if row["kind"]=="phb" and any(ancestor in row["trail"].split(" › ") for _,ancestor in named):
                    # Use comparable lexical scores for descriptive siblings,
                    # e.g. height/weight in race lore vs maturity in traits.
                    score-=16
                    if re.search(r"身高|体重|多高|多重",q) and re.search(
                        r"\d+\s*磅|身高|体重",row["text"]):
                        score-=26
                    if re.search(r"寿命|成年|年纪|能活",q) and re.search(
                        r"\d+\s*(?:岁|年)|成年|寿命",row["text"]):
                        score-=12
                rows.append((score,row["id"]))
                if norm not in aliases and row["id"] in source_sections.CUT_OWNERS and source_sections.matches_index_page(db,row["id"]):
                    # Full-text search still indexes the historical fragments.
                    # Cite their verified printed owner before the raw fragment.
                    for owner in source_sections.CUT_OWNERS[row["id"]]:
                        rows.append((score-0.1,owner))
                        if owner in source_sections.COMPANIONS and re.search("表|工钱|费用|报价|多少|几天",q):
                            rows.append((score-0.05,source_sections.COMPANIONS[owner]))
            if re.search(r"目录|哪一章|哪章|第几章|哪一部分|哪里.{0,22}章节",q):
                for k in pdf:
                    toc=db.execute("SELECT number FROM pages WHERE kind=? AND number<=6 AND text LIKE '%目录%' ORDER BY number LIMIT 1",(k,)).fetchone()
                    if toc:rows.append((-9999,f"{k}:p{toc[0]}"))
    md=[k for k in selected if k not in ("phb","dmg")]
    if md:
        # Category-directed requests are the default. Preserve book diversity
        # when the caller asks for both mechanical and adventure sources.
        for h in search(q,md,max(limit,6),_include_score=True):
            leaf=h["title"].rsplit(" · ",1)[-1].split("（")[0].strip()
            norm_leaf=book_index.compact(leaf)
            exact=norm_leaf==book_index.compact(q)
            entity_bonus=min(24,len(norm_leaf)*3) if len(norm_leaf)>=2 and norm_leaf in book_index.compact(q) else 0
            rows.append((h["_score"]-entity_bonus-(9900 if exact else 0),h["id"].rsplit(":",1)[0]))
    answer=[];seen=set()
    for _,sid in sorted(rows,key=lambda row:row[0]):
        if sid not in seen:
            seen.add(sid)
            if (rec:=read(sid)): answer.append(rec)
        if len(answer)>=limit: break
    if not answer:
        return [read(r["id"]) for r in search(q,selected,limit)]
    return answer


def roll_table(source_id, face, subface=None):
    """Resolve a named roll table only after proving its whole die partition.

    Fail explicitly for nested or differently shaped tables; callers can
    examine the full section and page layout without guessing a range.
    """
    src=read(source_id)
    if not src: raise ValueError("无法定位原书表格。")
    header=re.search(r"(?im)^\s*d\s*(100|20|12|10|8|6|4)\b[^\n]*",src["text"])
    if not header:raise ValueError("需从具有骰式列头的完整具名表查值。")
    sides=int(header[1])
    if type(face) is not int or not 1<=face<=sides:
        raise ValueError(f"骰面必须在 1 至 {sides} 之间。")
    groups=[]; expected=1
    nested=[]; nested_sides=0; nested_next=1
    for line in src["text"][header.end():].splitlines():
        row=re.match(r"^\s*(\d{1,3})(?:\s*[~～—–\-]\s*(\d{1,3}))?\s+(.+)",line)
        if row:
            lo=int(row[1]) or (100 if sides==100 else 0)
            hi=(int(row[2]) or (100 if sides==100 else 0)) if row[2] is not None else lo
            if nested_sides and nested_next<=nested_sides:
                if lo!=nested_next or not lo<=hi<=nested_sides:
                    raise ValueError("子表列或范围无法确认，请查阅原页。")
                nested.append((lo,hi,row[3].strip()))
                nested_next=hi+1
                continue
            if lo==expected and lo<=hi<=sides:
                nested=[];nested_next=1
                sub=re.search(r"骰\s*d(4|6|8|10|12|20)\b",row[3],re.I)
                nested_sides=int(sub[1]) if sub else 0
                groups.append([lo,hi,row[3].strip(),nested_sides,nested])
                expected=hi+1
                continue
            if groups:
                raise ValueError("表格包含复合列、子表或连续性缺口，请读取原页列头。")
        if groups and not re.match(r"^〔PDF p\d+〕|^d(?:100|20|12|10|8|6|4)\b|^\d{1,3}$",line):
            groups[-1][2]+=" "+line.strip()
    if expected!=sides+1:
        raise ValueError("此表需要按原页的列标题、子表或条件读取，无法证实骰面范围完整。")
    low,high,value,sides,secondary=next(r for r in groups if r[0]<=face<=r[1])
    result={"id":src["id"],"title":src["title"],"face":face,"range":[low,high],"text":value}
    if sides:
        result["subdie"]=sides
        if subface is not None:
            if type(subface) is not int or not 1<=subface<=sides:
                raise ValueError("子表骰面超出原表范围。")
            result["subface"]=subface
            result["subresult"]=next(v for a,b,v in secondary if a<=subface<=b)
    elif subface is not None:
        raise ValueError("该行无子表。")
    return result


def search(query, kinds=None, limit=6, *, _include_score=False):
    """Return original passages with stable IDs in relevance order."""
    selected = search_kinds(kinds)
    words = list(dict.fromkeys(_terms(str(query))))[:100]
    if not selected or not words or limit <= 0:
        return []
    prepare()
    placeholders = ",".join("?" for _ in selected)
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(f"""SELECT p.id,p.title,p.kind,p.text,bm25(terms,5,1) AS score
            FROM terms JOIN passages p ON p.rowid=terms.rowid
            WHERE terms MATCH ? AND p.kind IN ({placeholders})
            ORDER BY score LIMIT ?""", (" OR ".join(f'"{w}"' for w in words),*selected,max(120,limit*4))).fetchall()
    query_text = str(query).casefold().strip()
    def rank(row):
        leaf = row["title"].rsplit(" · ",1)[-1].split("（")[0].strip().casefold()
        leaf = re.sub(r"^\d+[.、]?\s*", "", leaf)
        aliases = {leaf, *re.split(r"(?<=[\u3400-\u9fff])\s+(?=[a-z])", leaf)}
        exact = any(len(alias) >= 2 and (alias == query_text or alias in query_text)
                    for alias in aliases)
        # A named entity should outrank passing mentions and descendant sections.
        return (not exact, not (exact and "数据块" in row["title"]), row["score"])
    rows.sort(key=rank)
    seen = set()
    results = []
    for row in rows:
        digest = hashlib.sha256(row["text"].encode()).digest()
        if digest not in seen:
            result={k:row[k] for k in ("id","title","kind","text")}
            if _include_score:
                result["_score"]=row["score"]
            results.append(result)
            seen.add(digest)
        if len(results) == limit:
            break
    return results


if __name__ == "__main__":
    prepare()
    with closing(sqlite3.connect(DB)) as db:
        for kind, count in db.execute("SELECT kind,count(*) FROM passages GROUP BY kind"):
            print(f"{LABELS[kind]}：{count} 条")
