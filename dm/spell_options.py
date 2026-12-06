"""Resolve a spell's named options against the bilingual subheads in the local PHB."""
import re
import sqlite3
import unicodedata
from collections import defaultdict
from contextlib import closing
from functools import lru_cache

from books import library


SUBHEAD=re.compile(r"(?m)^[ \t]*([\u3400-\u9fff]{2,14})[ \t]*([A-Z][\w’'-]*(?:[ \t]+[A-Za-z][\w’'-]*){0,4})[ \t]*[。.:：]")
LAYOUT=re.compile(r"(?m)^\s*(?:〔PDF p\d+〕|\d{1,3})\s*$")
QUESTION=re.compile(r"[？?]|多少|多大|哪(?:个|种|些|一|道)|区别|有什么|规则(?:是|怎样)|怎么(?:算|结算)|是否|能否|^(?:查规则|查手册|查条文|规则咨询)")
CHOICE=re.compile(r"(?:下列|以下|下述).{0,14}(?:选项|选择|之一|其一|效应中的|效应之一)|选择.{1,24}(?:作为|之一|其中).{0,10}(?:效应|效果|选项)|选项(?:中|间)切换")
NEXT_ACTION=re.compile(r"(?:然后|随后|接着|那就|现在就|并且|顺便|再)(?:请|也|立即|我|替我|帮我|给我|对[^。，；]{0,8}){0,3}(?:施放|施展|施法|攻击|投掷|扣|掷|结算)|(?:我要|我决定|我现在|请你|请立即)(?:对.{0,12})?(?:施放|施展|攻击)|帮我(?:施法|掷|攻击)")


def folded(value):
    return unicodedata.normalize("NFKC",value).replace("’","'").casefold()


@lru_cache(maxsize=2)
def subheads(signature):
    from dm import handbook_service as handbook
    spells=set(handbook._spell_index(signature).values()); options=defaultdict(list)
    with closing(sqlite3.connect(library.DB)) as db:
        for sid,body in db.execute("SELECT id,text FROM records WHERE kind='phb' AND start BETWEEN 211 AND 289"):
            if sid not in spells:continue
            matches=list(SUBHEAD.finditer(body))
            if not matches or not CHOICE.search(re.sub(r"\s+","",body[:matches[0].start()])):continue
            for i,m in enumerate(matches):
                stop=matches[i+1].start() if i+1<len(matches) else len(body)
                # Higher-slot rules apply to the whole spell. Keep them a separate subject.
                up=re.search(r"(?m)^[ \t]*升环施法",body[m.end():stop])
                if up:stop=m.end()+up.start()
                for label in m.groups():
                    options[folded(label)].append((sid,m.start(),stop,m[1]))
    return options


def match(question):
    from dm import handbook_service as handbook
    query=folded(question)
    if not QUESTION.search(query) or NEXT_ACTION.search(query):return None
    if "phb" not in handbook.requested_books(question) or re.search(r"只查.{0,12}页",query):return None
    if re.search(r"(?:后|然后|并|接着|顺便|，|。)\s*(?:我|现在|立刻|立即|请|进行一次|向.{1,9}){0,3}(?:发动攻击|攻击(?:他|它|地精|守卫|敌人)|掷骰|咬向)",query):return None
    if not re.search(r"选择|选项|选用|选了|选的|子项|选取|option|choose|select|用的是|的|里的|'s",query):return None
    mentions=handbook.spell_mentions(query)
    named=list(dict.fromkeys(s for _,_,s in mentions))
    if not named or len(named)>2:return None
    found=set()
    for label,rows in subheads(library._ready).items():
        if label not in query or len(rows)!=1:continue
        marker=re.escape(label)
        if label.isascii():marker=r"(?<![a-z])"+marker+r"(?![a-z])"
        close=r"[“‘「『《\"']?"
        spelled=(r"(?:(?:选择|选用|选了|选的|选取|choose|select)(?:的是|了|一个|一项)?\s*"+close+marker+r"|"+marker+
                 r"[”’」』》\"']?\s*(?:这个|那个|这一|这项|这|的)?\s*(?:选项|子项|option))")
        possessive=any(re.match(r"\s*(?:术?里(?:面)?的|中的|的|'s\s+)\s*"+close+marker,query[end:]) for _,end,_ in mentions)
        if not possessive and not re.search(spelled,query):continue
        if len(label)<3 and not re.search(marker+r"[”」』》]?\s*(?:这个|这项)?(?:选项|子项)",query):continue
        found.add(rows[0])
    if len(found)!=1:return None
    sid,start,stop,label=found.pop()
    others=[source for source in named if source!=sid]
    if len(others)!=1:return None
    return sid,start,stop,label,others[0]


def references(question):
    result=match(question)
    if not result:return []
    return [library.read(result[0]),library.read(result[-1])]


def answer(question):
    if re.search(r"我对[^。，；]{1,20}施放|请对[^。，；]{1,20}施[放展]",question):return None
    lead=re.split(r"[，,。；;]",question,maxsplit=1)[0]
    if re.match(r"\s*(?:我|我们)(?:施放|施展|释放|使用)",lead) and not re.search(r"时|的话|是否|能否|可以.{0,2}吗",lead):return None
    result=match(question)
    if not result:return None
    sid,start,stop,label,other=result
    owner,stated=library.read(sid),library.read(other)
    if label in stated["text"]:return None
    section=owner["text"][start:stop].strip()
    # Leave compound, personalized or hypothetical rulings to the regular DM.
    if len(section)>650 or re.search(r"只看原文|查看原文|打开原文|另外|还想|同时|我(?:的|现在|这个角色)|我能否学|兼(?:职|修)|我的法术位|然后|(?:持续时间|施法距离|几环|材料|成分|豁免DC)",question,re.I):return None
    body=re.split(r"(?m)^持续时间\s*[：:].*\n",stated["text"],maxsplit=1)
    if len(body)!=2:return None
    sentences=[s.strip() for s in re.findall(r"[^。！？]+[。！？]",body[1]) if s.strip() and not LAYOUT.search(s)]
    if not sentences:return None
    def title(h):
        return next((line.strip() for line in h["text"].splitlines() if line.strip() and not line.startswith("〔")),h["title"])
    def prose(raw):
        return LAYOUT.sub("",raw).replace("\n","").strip()
    refs=[{"id":sid,"title":owner["title"],"quote":section}]
    chosen=[sentences[0]]
    use_beast_attacks=False
    if re.search(r"伤害|攻击|打击|武器|属性|数值|能力|damage|attack|weapon|bonus",question,re.I):
        replaced=next((s for s in sentences if re.search(r"(?:属性|资料|数据).*(?:取代|替换|代替)",prose(s))),None)
        if replaced and replaced not in chosen:chosen.append(replaced)
        use_beast_attacks=bool(replaced and "野兽" in prose(replaced) and re.search(r"攻击|打击|武器|伤害|weapon|attack|damage",question,re.I))
    lines=[]
    for s in chosen:
        refs.append({"id":other,"title":stated["title"],"quote":s})
        lines.append(prose(s)+f" [{len(refs)}]")
    heading=SUBHEAD.match(section)
    explanation=section[heading.end():] if heading else section
    pages=re.findall(r"〔PDF p(\d+)〕",owner["text"][:start])
    page=pages[-1] if pages else str(owner["start"])
    ruling=f"施放《{title(stated)}》（PDF 第 {stated['start']} 页）时，不能选择「{label}」。"+" ".join(lines)
    if use_beast_attacks:ruling+=" 这次的攻击加值和伤害应查所选野兽的数据块，需先确定兽形及其使用的攻击。"
    return (ruling+f"\n\n「{label}」是《{title(owner)}》（PDF 第 {page} 页）的选项。{prose(explanation)} [1]",refs)
