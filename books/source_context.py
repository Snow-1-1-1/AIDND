"""Select citable handbook passages for multi-part and source-dependent questions."""
from collections import Counter, defaultdict
from contextlib import closing
from functools import lru_cache
import math
import re
import sqlite3
import unicodedata

from books import library
from books.catalog import BACKGROUND, CLASS, SPELL_NAMES, SUBCLASS


def _norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())


def _zh(heading):
    return re.split(r"[A-Za-z]", heading, maxsplit=1)[0].strip()


def _mentioned(text, names):
    """Prefer the longest overlapping name at a position (e.g. 半精灵)."""
    found = []
    for name in names:
        if not name:
            continue
        pattern = re.escape(name)
        if name.isascii():
            pattern = r"(?<![a-z])" + pattern + r"(?![a-z])"
        found.extend((m.start(), m.end(), name) for m in re.finditer(pattern, text, re.I))
    return list(dict.fromkeys(n for a,b,n in sorted(found)
        if not any(c <= a and b <= d and d-c > b-a for c,d,_ in found)))


# Concept equivalences expand the question only. Facts and thresholds always
# come from the source passage, including for ambiguous descriptions.
CONCEPTS = (
    (r"吓|惊恐|恐惧|恐慌|惊慌", ("恐慌", "惊慌", "恐惧")),
    (r"听得懂|能听懂|听明白|听懂|理解.{0,4}(?:话|意思)", ("理解", "意思")),
    (r"命令|下令|指令|吩咐", ("命令", "指令")),
    (r"违背|违抗|违反|不服从|不遵守|相悖", ("相悖", "违背", "违抗")),
    (r"每天|每日|一天|一日", ("每日", "一日")),
    (r"次数|几次|上限|最多|至多", ("最多", "至多")),
    (r"不见|视线|看不到|不可见", ("看不见", "看见")),
    (r"终止|消失|解除|失效|结束", ("终止", "结束")),
    (r"赤手|空手|徒手", ("徒手",)),
    (r"击昏|昏过去|失去意识", ("昏迷",)),
    (r"低到|特别低|差很多|以下|等于或低于", ("及以下",)),
)
NUMERALS = {c:i for i,c in enumerate("零一二三四五六七八九")}
RANK = re.compile(r"(?:第\s*)?([0-9零一二三四五六七八九])\s*环")
RANK_LINE = re.compile(r"(?m)^([0-9])\s*环[^\S\n]*(?:戏法)?[^\S\n]*$")
OPTION = re.compile(r"(?m)^([\u3400-\u9fff·／/]{2,14})\s+[A-Z][A-Za-z ,’'\-]{1,40}[。.]")
LIST_ITEM = re.compile(r"(?m)^([\u3400-\u9fff/／·]+)\s+(?=[A-Z])")
SCOPE_ALIAS = {"圣骑士":"圣武士", "贤者":"智者", "魔契师":"邪术师", "盗贼职业":"游荡者职业"}


def _rank(question):
    if m := RANK.search(question):
        v = m[1]
        return int(v) if v.isdigit() else NUMERALS[v]
    return 0 if "戏法" in question or "cantrip" in question.casefold() else None


def _catalogue():
    library.prepare()
    return _build(str(library.DB), library._ready, library.DB.stat().st_mtime_ns)


@lru_cache(maxsize=1)
def _build(path, signature, modified):
    """Reconstruct scopes from original headings, including unbookmarked rank changes."""
    result = {k:{} for k in ("classes", "backgrounds", "races", "lists", "spells", "options", "creatures", "names")}
    result["features"] = defaultdict(list)
    result["spell_words"] = {}
    df = Counter()
    current_class = None
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT id,title,kind,text,start,end,trail,name FROM records WHERE kind='phb' ORDER BY rowid")
        for row in rows:
            h = dict(row)
            name = _zh(h.pop("name"))
            trail, body = h["trail"], h["text"]
            if "第3章：职业" in trail:
                if name in CLASS:
                    current_class = name
                if current_class:
                    result["features"][current_class].append((name,h))
                if current_class and name in ("生命值","熟练项","装备"):
                    result["classes"][current_class, name] = h
            if "背景Backgrounds" in trail and name in BACKGROUND:
                result["backgrounds"][name] = h
            if "第2章：种族" in trail:
                lineage = trail.split(" › ")
                if len(lineage) >= 3:
                    owner = _zh(lineage[2])
                    for option in OPTION.finditer(body):
                        result["races"][owner, option[1]] = h
            if "Creature Statistics" in trail and name and "AC：" in body and "挑战等级" in body:
                result["creatures"][name] = h
            if "第11章：法术" not in trail:
                continue
            if "Spell Descriptions" in trail:
                if "施法时间" not in body[:260]:
                    continue
                rest = h["title"].rsplit(" · ",1)[-1].removeprefix(name)
                english = re.split(r"[\d\u3400-\u9fff（(]", rest)[0].strip().casefold()
                result["spells"][name] = h
                result["names"][name] = name
                if english:
                    result["names"][english] = name
                for option in OPTION.finditer(body):
                    result["options"].setdefault(option[1], []).append(name)
                # Strip casting metadata and line wrapping before tokenizing prose.
                prose = body.partition("持续时间")[2].partition("\n")[2]
                words = set(library._terms(_norm(prose)))
                result["spell_words"][name] = words
                df.update(words)
                continue
            owner = next((job for job in CLASS if job+"法术" in trail), None)
            if not owner:
                continue
            marks = list(RANK_LINE.finditer(body))
            for i, mark in enumerate(marks):
                part = body[mark.start():marks[i+1].start() if i+1 < len(marks) else len(body)].strip()
                if LIST_ITEM.search(part):
                    result["lists"][owner, int(mark[1])] = {**h, "text":part}
    result["names"].update({alias:target for alias,target in SPELL_NAMES.items() if target in result["spells"]})
    total = len(result["spell_words"])
    result["weights"] = {w:math.log((total+1)/(n+.5)) for w,n in df.items()}
    return result


def _spell_list_query(q, cat):
    jobs = _mentioned(q, CLASS)
    rank = _rank(q)
    if not jobs or rank is None or not re.search(r"法术|戏法|清单|列表|cantrip",q,re.I):
        return []
    # Casting or damage questions with an incidental class and spell level
    # do not require a list of everything that class can learn.
    if not re.search(r"法术[表列里中]|清单|列表|哪些|哪几|共有|相同|有没有|可.{0,4}(?:学习|选|学)|能.{0,3}(?:学|选)",q):
        return []
    return [(job,cat["lists"][job,rank]) for job in jobs if (job,rank) in cat["lists"]]


def _spell_candidates(q, cat):
    direct = list(dict.fromkeys(cat["names"][a] for a in _mentioned(q,cat["names"])))
    options = _mentioned(q, cat["options"])
    # A bilingual subheading such as "生物 Creatures" or "法术 Spells"
    # also occurs in hundreds of unrelated spells. Distinctive labels can
    # identify an effect independently of a mistaken spell name.
    options = [opt for opt in options if len(cat["options"][opt]) <= 4 and
               min((cat["weights"].get(t,0) for t in library._terms(opt)),default=0)>1.8]
    candidates = list(dict.fromkeys([*direct, *(n for opt in options for n in cat["options"][opt])]))
    if candidates or not re.search(r"法术|施展|施放|咒语|魔法|下令|命令|指令",q):
        return candidates[:4]
    base = set(library._terms(_norm(q)))
    expansions = {term for patt, terms in CONCEPTS if re.search(patt,q) for term in terms}
    expanded_words = {word for term in expansions for word in library._terms(term)}
    scored = []
    for name, words in cat["spell_words"].items():
        weights = cat["weights"]
        match = base & words
        score = sum(min(5,weights[t]) for t in match)
        score += .85*sum(min(5,weights[t]) for t in expanded_words & words - match)
        if "恐慌" in expansions:
            if not {"恐慌","惊慌","恐惧"} & words:
                continue
            if "恐惧" in name or "惊慌" in words:
                score += 7
        if len(match) >= 3 and score >= 10:
            scored.append((score, name))
    scored.sort(reverse=True)
    return [name for score,name in scored[:4] if score >= .65*scored[0][0]]


def _related_class_features(q, job, cat):
    """Select a named specialization's actual list and both sides of conversion rules."""
    features = cat["features"].get(job,())
    specific = [name for name,_ in features if len(name)>=3 and name in q]
    subclasses = _mentioned(q, SUBCLASS[job][1].split())
    conversion = bool(re.search(r"兑换|换取|换成|想用.{1,15}换|生成|转化|转换",q))
    if not specific and not conversion:
        return []
    tokens = set(library._terms(q))
    ranked = []
    for name,h in features:
        trail, body = h["trail"],h["text"]
        if subclasses and not any(s in trail for s in subclasses):
            continue
        owner = [n for n in specific if n in trail]
        if not owner and not conversion:
            continue
        score = sum(1 for t in tokens if t in name)
        if name in q:
            score += 3
        if any(n != name for n in owner):
            score += 3
        if re.search("法术|列表",q) and re.search(r"(?m)^\d+(?:st|nd|rd|th|\s*级)\s",body):
            score += 6
        if conversion and len(tokens.intersection(library._terms(_norm(body))))>=4 and re.search(r"换取|生成|转换|转化|换成",body):
            score += 9
        if score >= 4:
            ranked.append((score,h))
    return [h for _,h in sorted(ranked,key=lambda row:-row[0])[:3]]


def _option_excerpt(h, wanted):
    options = list(OPTION.finditer(h["text"]))
    for i,match in enumerate(options):
        if match[1] == wanted:
            end = options[i+1].start() if i+1<len(options) else len(h["text"])
            return {**h,"text":h["text"][match.start():end].strip(),"scope":wanted}
    return h


def supplement(q, hits=()):
    """Return source-backed, verbatim passages. Prefer these excerpts for duplicate IDs."""
    if not isinstance(q,str) or not q.strip() or re.search(r"第\s*\d+\s*页",q):
        return []
    explicit = {k for k in library.LABELS if library.LABELS[k] in q or
                re.search(r"(?<![a-z])"+k+r"(?![a-z])",q,re.I)}
    if explicit and "phb" not in explicit:
        return []
    for alt, real in SCOPE_ALIAS.items():
        q = q.replace(alt, real)
    cat = _catalogue()
    result = {}
    def add(h):
        if h:
            result.setdefault(h["id"],h.copy())
    lists = _spell_list_query(q,cat)
    for _,h in lists:
        add(h)
    jobs = _mentioned(q,CLASS)
    if not jobs and re.search(r"兑换|换取|换成|想用.{1,15}换|生成|转化|转换",q):
        # A player can name their resource or feature without writing the class.
        owners = {j for j, fs in cat["features"].items() if any(
            len(name)>=3 and name in q and name not in ("生命值","法术位","职业特性") for name,_ in fs)}
        if len(owners)==1:
            jobs=list(owners)
    for job in jobs:
        for field,pattern in (("生命值", r"生命|血量|血骰|\bhp\b"), ("熟练项", r"熟练|擅长|哪些豁免|哪两种豁免|会用哪些"), ("装备", r"初始装备|起[始步]装备|开局装备|开始.{0,4}装备")):
            if re.search(pattern,q,re.I) and not re.search(r"兼职|多职业",q):
                h=cat["classes"].get((job,field))
                if h:
                    add({**h,"scope":job+"职业的"+field})
        if not lists:
            for h in _related_class_features(q,job,cat):
                add(h)
    if re.search(r"背景|来历|工具熟练|技能熟练",q):
        for bg in _mentioned(q,cat["backgrounds"]):
            add(cat["backgrounds"][bg])
    if re.search(r"看待|怎么想|怎么看|印象|态度|评价|眼中|相处|看法|认为",q):
        races = _mentioned(q,{n for pair in cat["races"] for n in pair})
        if len(races)==2 and not re.search(r"互相|相互|彼此|双方",q):
            owner,target=races
            if re.search(re.escape(target)+r"(?:的)?(?:眼中|眼里|看来)",q):
                owner,target=target,owner
            if h:=cat["races"].get((owner,target)):
                add({**_option_excerpt(h,target),"scope":owner+"谈"+target})
        else:
            for owner in races:
                for target in races:
                    if owner != target:
                        add(cat["races"].get((owner,target)))
    creatures = _mentioned(q,cat["creatures"])
    if not lists and (not result and not creatures or _mentioned(q,cat["names"]) or "施放" in q or "施展" in q):
        for name in _spell_candidates(q, cat):
            # library.read joins the spell's continuation records under this ID.
            h = library.read(cat["spells"][name]["id"])
            add(h)
    for creature in creatures:
        h=cat["creatures"][creature]
        action=_mentioned(q,[m[1] for m in OPTION.finditer(h["text"])])
        if len(action)==1:
            add({**_option_excerpt(h,action[0]),"scope":creature+"的"+action[0]})
        else:
            add(h)
    return list(result.values())[:8]


def question_advice(q, hits=()):
    """Evidence-reading instructions; all generated comparisons are derived from supplied records."""
    hints = []
    supplied = {h["id"]: h for h in hits if isinstance(h,dict) and "id" in h}
    scopes=[f"{h['scope']}（{h['id']}）" for h in supplied.values() if h.get("scope")]
    if scopes:
        hints.append("原书中这些段落的所属对象为"+"、".join(scopes)+"。")
    if re.search(r"第\s*\d+\s*页",q):
        return "未指明书名时，分别核对各本书的同页；如有图示与页码，分书说明。" if not any(
            library.LABELS[k] in q or re.search(r"\b"+k+r"\b",q,re.I) for k in ("phb","dmg")) else ""
    if re.search(r"熟练|建卡|初始|背景",q):
        hints.append("逐个核对玩家点名的字段。把所选职业或背景的原始熟练栏、生命值栏、装备栏分开；选择项保留数量和范围。")
    if re.search(r"看待|怎么看|印象|态度|评价|眼中|看法",q):
        hints.append("区分说话者和被评价者，在说话者所属的章节里读取被评价者的引语。")
    if re.search(r"失败|豁免|阈值|特别低|触发|(?:几|多少)次|终止|解除|结束|消失",q):
        hints.append("在同一能力或动作内依次核对触发、阈值或失败档位、持续与提前终止。若缺少效果来源，请给有原文支持的条件答案。")
    if re.search(r"兑换|换|转化|转换|生成",q):
        hints.append("先辨明玩家持有和要换取的各是什么；分别核对消耗、获得、动作和效期。逆向兑换需另读条文。")
    if re.search(r"施法|施展|施放|法术|命令|魔法|咒语",q):
        hints.append("若表述同时点名一个法术和另一个法术的选项，依据原书双语标题分别说明。法术的跨页续文与同页的相邻法术须按标题分辨。")
    if re.search(r"列表|清单|共同|相同|共有|有没有|法术[表里]",q):
        cat = _catalogue()
        for alt,real in SCOPE_ALIAS.items():
            q=q.replace(alt,real)
        lists = _spell_list_query(q,cat)
        if lists:
            groups = []
            for job,h in lists:
                # Only describe a comparison if the caller actually supplied
                # the whole rank slice used for the calculation.
                if h["text"] not in supplied.get(h["id"],{}).get("text",""):
                    break
                items = list(dict.fromkeys(m[1].replace("／","/") for m in LIST_ITEM.finditer(h["text"])))
                groups.append(items)
            if len(groups)==len(lists):
                labels = "、".join(f"{job}（{h['id']}）" for job,h in lists)
                hints.append(f"对应职业与环阶的原书列表为{labels}。用列表证明可学性，法术描述用于证明施放效果。")
                if len(groups)>1 and re.search(r"都|共有|相同|共同|重合|交集",q):
                    shared = [n for n in groups[0] if all(n in other for other in groups[1:])]
                    hints.append("逐项对照列表所得交集为"+("、".join(shared) or "空集")+"；请从各列表分别引用支持。")
    return "\n".join(hints)
