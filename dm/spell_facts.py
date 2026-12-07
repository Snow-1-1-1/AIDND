"""Read named spells' printed header fields, with citations to the local edition."""
import re
import unicodedata
from functools import lru_cache

from dm import handbook_service as handbook
from books import library


FIELDS = {
    "施法时间": r"施法时间|施法要多久|施放要多久|施法需(?:要)?多(?:久|长时间)",
    "施法距离": r"施法距离|射程|施法范围有多远|能施放多远|施法有多远|距离",
    "法术成分": r"法术成分|施法成分|成分|施法材料|法术材料|需要(?:什么|哪些)材料",
    "持续时间": r"持续(?:时间|多久|多长时间|多长)|维持(?:时间|多久|多长时间)",
    "专注": r"专注",
    "仪式": r"仪式(?:施法|施放|施展|法术)?",
    "学派": r"(?:法术|魔法)?学派|派系",
    "环阶": r"法术等级|(?:基础)?环阶|(?:第?几|多少|哪一|哪)环|戏法",
    "基础职业法术表": r"(?:基础)?职业(?:法术表|法术列表)",
}
QUERY_FIELDS={**FIELDS,"材料消耗":r"(?:会不会|是否会|会|要)?消耗(?:施法)?材料|材料(?:会不会|是否会|会)被消耗"}
TERMS = re.compile("|".join(f"(?P<f{i}>{pattern})" for i,pattern in enumerate(QUERY_FIELDS.values())))
# All remaining words must belong to the question itself. A second request about a
# target, character sheet, or spell effect belongs with the regular DM.
FILL = re.compile(
    r"请问|请告诉我|帮我查一下|帮我查|查一下|比较一下|比较|对比一下|对比|分别|各自|"
    r"查规则|查手册|查条文|规则咨询|根据|按(?:照)?|玩家手册|规则书|书中|这(?:两|几|个|道)个?|"
    r"有(?:什么|哪些)区别|有什么不同|有何不同|上有何区别|是否|能否|能不能|可不可以|可以|"
    r"需不需要|需要|要不要|必须|作为|作[为]?|进行|以|形式|来|施放|施展|属于|归属|哪个|"
    r"哪些|哪种|什么|多少|多久|多远|多长|多大|几个|分别|差别|不同|区别|方面|"
    r"以及|还有|并且|列入|收录|列在|属于|各|均|都|可|需|要|有|是|为|的|其|在|上|中|里|与|和|及|或|跟|能|吗|呢|啊|请|法术|一览"
)
PUNCT = re.compile(r"""[\s，,。.!！?？、与：:；;《》「」『』【】（）()“”"'·]+""")
LABEL = re.compile(r"^(施法时间|施法距离|法术成分|持续时间)\s*[：:；;]")
END_RULE=re.compile(
    r"永久|永续|终止(?:该|此|其|生物的|你的|法术)|(?:法术|效应|效果|投影)(?:将|会|便|也|立即|随即|提前|就|即|自身|自行|自动|因此|随之)*终止[。；，]|"
    r"解散(?:该|此|法术)|使用一个动作.{0,14}解散|或直至|持续到|持续时间(?:变为|增加|由|延长)|"
    r"持续时间内.{0,12}(?:保持|维持)该法术的专注|存在时间取其中最短"
)


def _duration_notes(body):
    notes=[]
    for match in re.finditer(r"[^。！？]+[。！？]",body):
        quote=match[0].strip()
        compact=quote.replace("\n","")
        if END_RULE.search(compact) and len(compact)<=220:
            notes.append((compact,quote))
    table=re.search(r"材质 持续时间\n(?:[^\n]*(?:小时|分钟|日)\n)+",body)
    if table:notes.append((table[0].strip(),table[0].strip()))
    return notes


@lru_cache(maxsize=512)
def _entry(signature, source):
    hit=library.read(source)
    if not hit:return None
    lines=hit["text"].splitlines()
    positions={}
    for i,line in enumerate(lines):
        match=LABEL.match(line.removeprefix("- **"))
        if match:
            positions[match[1]]=i
            if match[1]=="持续时间":break
    if list(positions)!=["施法时间","施法距离","法术成分","持续时间"]:
        return None
    first=positions["施法时间"]
    if first<2:return None
    markdown=":L" in source
    school=lines[1] if markdown else lines[first-1]
    heads={}
    indices=list(positions.values())
    for i,(field,start) in enumerate(positions.items()):
        stop=indices[i+1] if i+1<len(indices) else start+1
        quote="\n".join(lines[start:stop])
        value=LABEL.sub("",quote.removeprefix("- **"),count=1).removeprefix("**").replace("\n","").strip()
        if not value:return None
        heads[field]=(value,quote)
    rank=re.search(r"(\d+)\s*[环级]",school)
    school_name=re.search(r"防护|咒法|预言|附魔|塑能|幻术|死灵|变化",school)
    if school_name:heads["学派"]=(school_name[0],school)
    if rank:heads["环阶"]=(rank[1]+" 环",school)
    elif "戏法" in school:heads["环阶"]=("戏法",school)
    heads["仪式"]=("有仪式标记" if "仪式" in school else "条目未标为仪式",school)
    duration,proof=heads["持续时间"]
    heads["专注"]=("需要专注" if "专注" in duration else "持续时间栏未列专注",proof)
    notes=_duration_notes("\n".join(lines[indices[-1]+1:]))
    return hit["title"],(lines[0].lstrip("# ") if markdown else lines[first-2]).split()[0].replace("／","/"),heads,notes


@lru_cache(maxsize=512)
def _class_rows(signature,name):
    from books import book_tables
    rows=[]
    from books import catalog
    if info:=catalog.supplements.CANTRIPS.get(name):
        hit=library.read(info["source"])
        quote=next(line for line in hit["text"].splitlines() if line.startswith("**职业:"))
        proof={"id":hit["id"],"title":hit["title"],"quote":quote}
        return [(j,p[name],proof) for j,p in catalog.tables()[0].items() if name in p]
    for job,pool in book_tables.spell_entries().items():
        if name not in pool:continue
        rank=pool[name][0]
        table=book_tables.spell_table([job],rank)
        row=next(r for r in table.rows if r[0]==name)
        hit=table.hit([row])
        quote=next(line for line in hit["text"].splitlines() if line.partition("｜")[0].strip()==name)
        rows.append((job,rank,{"id":hit["id"],"title":hit["title"],"quote":quote}))
    return rows


def answer(question):
    q=unicodedata.normalize("NFKC",question).strip()
    armor=re.fullmatch(r"(?:查规则\s*:\s*|请问)?法师护甲(?:的)?\s*(?:如何计算\s*(?:AC|护甲等级)|(?:AC|护甲等级)\s*(?:如何计算|怎么算))(?:[,、，]\s*(?:持续多久|持续多长时间))?[?？。]?",q,re.I)
    if armor:
        mentions=handbook.spell_mentions(q)
        if len(mentions)!=1:return None
        source=mentions[0][2]
        hit=library.read(source)
        match=re.search(r"持续时间[：:]\s*[^\n]+\n(.+)",hit["text"],re.S) if hit else None
        if not match:return None
        quote=match[0].strip()
        return quote.split("\n",1)[0]+"。"+match[1].strip().replace("\n","")+" [1]",[{"id":source,"title":hit["title"],"quote":quote}]
    if not TERMS.search(q):return None
    if re.search(r"(?:^|[，,。；;])\s*(?:请|帮我|替我|我要|我)?(?:施放|施展|释放|使用|发动)",q):return None
    mentions=handbook.spell_mentions(q)
    if not mentions:return None
    parts=[]
    end=0
    for start,stop,source in mentions:
        if start<end:continue
        parts.append(q[end:start])
        end=stop
    parts.append(q[end:])
    rest=" ".join(parts).replace("用仪式","以仪式")
    fields=list(dict.fromkeys(list(QUERY_FIELDS)[int(m.lastgroup[1:])] for m in TERMS.finditer(rest)))
    if not fields or PUNCT.sub("", FILL.sub("",TERMS.sub("",rest))):return None
    evidence=[]
    notes=[]
    for source in dict.fromkeys(s for _,_,s in mentions):
        entry=_entry(library._ready,source)
        if not entry:return None
        title,name,heads,end_rules=entry
        facts=[]
        cited={}
        for field in fields:
            sid,caption=source,title
            if field=="基础职业法术表":
                rows=_class_rows(library._ready,name)
                if not rows:return None
                listed=[]
                for job,_,ref in rows:
                    evidence.append(dict(ref))
                    listed.append(f"{job} [{len(evidence)}]")
                facts.append("基础职业法术表："+"、".join(listed))
                continue
            if field=="环阶" and field not in heads:
                rows=_class_rows(library._ready,name)
                if len({rank for _,rank,_ in rows})!=1:return None
                _,rank,ref=rows[0]
                value=f"{rank} 环"
                sid,caption,quote=ref["id"],ref["title"],ref["quote"]
            elif field in heads:
                value,quote=heads[field]
            elif field=="材料消耗":
                component,quote=heads["法术成分"]
                conclusions={
                    "鉴定术":"珍珠和猫头鹰羽毛可以重复使用。",
                    "回生术":"施法会消耗这些钻石。",
                    "克隆术":"施法消耗钻石和肉样，密封容器用于存放克隆体。",
                    "拟像术":"制作模型需要雪或冰和模拟对象的身体样本，条目标明撒在分身上的红宝石粉为耗材。",
                    "通晓传奇":"施法消耗熏香，四块象牙板可以重复使用。",
                    "获得魔宠":"木炭、焚香及香草被烧尽，黄铜盆可以重复使用。"}
                detail=conclusions.get(name)
                if not detail and "耗材" in component:detail="会。使用条目中标明的耗材时会将其消耗。"
                if not detail and "M" not in component.upper():detail="本法术不需要物质成分。"
                if not detail:return None
                value=detail+" 成分原文："+component
            else:return None
            key=(sid,quote)
            if key not in cited:
                evidence.append({"id":sid,"title":caption,"quote":quote})
                cited[key]=len(evidence)
            facts.append(f"{field}：{value} [{cited[key]}]")
        if "持续时间" in fields:
            for wording,quote in end_rules:
                evidence.append({"id":source,"title":title,"quote":quote})
                facts.append(f"{wording} [{len(evidence)}]")
        notes.append(f"{name}\n"+"\n".join(facts))
    return "\n\n".join(notes),evidence
