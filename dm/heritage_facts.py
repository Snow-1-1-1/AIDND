"""Read-only PHB race names, naming traditions, languages and culture for character creation."""
from view.creation_catalog import PARENTS
from functools import lru_cache
import re

from books import library
from books.catalog import RACE_ALIAS
from dm import text_match


# Page numbers refer to the local edition. Some name lists continue after a sidebar or page break.
NAMES={
    "矮人":("20-0",),"精灵":("22-597","23-0"),"半身人":("27-888",),"人类":("30-384",),
    "龙裔":("33-378","33-891"),"侏儒":("36-391","36-622"),"半精灵":("39-345",),"半兽人":("41-381",),"提夫林":("43-127",),
}
ETHNIC={"卡林珊":"30-846","琼达斯":"30-1224","达马拉":"30-1720","伊路斯坎":"30-2142","穆兰":"31-109",
        "莱瑟曼":"31-560","受国":"31-983","泰瑟尔":"31-1333","图拉米":"31-1467"}
LANG={"矮人":20,"精灵":23,"半身人":28,"人类":31,"龙裔":34,"侏儒":37,"半精灵":39,"半兽人":41,"提夫林":43}
ALIGN={**LANG,"侏儒":36}
TRADITION={
    "矮人":"依族中传统，长老授予代代沿用的名字。名字归氏族；使名字蒙羞者可能被剥夺其使用权。",
    "精灵":"小时候使用幼名，通常在百岁生日后宣告成年并自选正式名。家族姓氏常由精灵词汇组合，有人在旅行时使用通用语译名。书中男女分组只表示一般倾向。",
    "半身人":"通常有名字和家族姓氏，有时还有昵称。不少家族的姓原是某位祖先深入人心的昵称。",
    "人类":"主要依地方或先祖的传统命名，也有父母选用其他语言的名字。费伦列出九种地域传统，可依角色的家乡挑选。",
    "龙裔":"出生时得名，正式介绍时把氏族名称放在本名前。同期孵化的亲属间也用乳名或绰号，有的记下往事或个人习惯。",
    "侏儒":"父母、亲族和长老都可能取名，旁人也会起绰号。侏儒常有约半打名字，对外通常报本名、氏族名和绰号。只能选一个时，常挑听起来最有趣的。",
    "半精灵":"沿用人类或精灵的取名传统。在人类社会长大的半精灵常选精灵名，在精灵社会长大的则常选人类名。两套名单都可提供灵感。",
    "半兽人":"往往依成长环境命名。想融入人类社群的人可能改用人类名，也有人选用带喉音的兽人名。",
    "提夫林":"可以沿用成长地的姓名传统、世代相传的炼狱语名字，或自行选择代表信念和追求的“美德”化名。",
}
CULTURE={
    "矮人":("19-0","矮人王国延伸在群山之下","矮人王国常深入山腹，出产宝石和金属。氏族维系着族人的身份与传统。"),
    "精灵":("22-132","精灵大多隐居","许多精灵在林间的小村落生活，居所与自然相融。"),
    "半身人":("27-206","半身人大都","许多半身人喜欢乡间的小聚落和农耕生活，也有四处游历的家族。"),
    "人类":("30-0","人类","人类会建立寺庙、政府和组织，让传统跨越个人的一生；不同地方的习俗差异很大。"),
    "龙裔":("33-0","每个龙裔都将氏族","传统龙裔社会高度重视氏族荣誉，个人的行为会影响整个氏族。"),
    "侏儒":("36-114","侏儒","侏儒常在丘陵林地的地下安家，既享受自然，也喜欢手艺、发明和玩笑。"),
    "半精灵":("39-0","半精灵没有自己的领地","没有共同的半精灵领地。在两族接触频繁的城市可能形成社群，有人选择荒野，有人喜欢与人交往。"),
    "半兽人":("41-219","半兽人大多","有人在兽人部族中长大，也有人在人类领地生活。成长环境会影响其文化和取名。"),
    "提夫林":("42-805","由于没有祖国后盾","书中写到散居人类城镇的提夫林如何争取立足之地，也写到信任如何在交往中形成。"),
}
SUBCULTURE={
    "丘陵矮人":("20-1852","费伦","费伦的金矮人属于这一类。"),"山地矮人":("20-2083","费伦","费伦北部的盾矮人属于这一类。"),
    "高等精灵":("23-2248","高等精灵","高等精灵的传统中有基础魔法教育；书中描绘了对外人态度有差异的群体。"),
    "木精灵":("24-178","在费伦","在费伦，他们也称野精灵、绿精灵或森林精灵，多生活在自己的社群中。"),
    "卓尔":("24-675","卓尔传承","书中描述了幽暗地域的卓尔文明及罗丝的影响。"),
    "轻足半身人":("28-622","轻足半身人比","书中说轻足半身人比其他半身人更常游历，或在其他种族附近定居。"),
    "敦实半身人":("28-622","被称为强心半身人","在费伦，敦实半身人也称强心半身人，在南方较为常见。"),
    "森林侏儒":("37-538","他们在偏僻森林","森林侏儒会在偏僻森林中建立隐秘聚落，并以幻术和诡计保护它们。"),
    "岩侏儒":("37-961","大部分侏儒","本书把龙枪设定中的修补匠侏儒归在岩侏儒一类。"),
}

ALIASES={**{n:n for n in (*NAMES,*PARENTS)},**RACE_ALIAS,
         "盾矮人":"山地矮人","金矮人":"丘陵矮人","强心半身人":"敦实半身人","铁弗林":"提夫林",
         "wood elf":"木精灵","high elf":"高等精灵","drow":"卓尔","half-elf":"半精灵","half-orc":"半兽人",
         "halfling":"半身人","dragonborn":"龙裔","tiefling":"提夫林","dwarf":"矮人","gnome":"侏儒"}
RACES=re.compile("|".join(map(re.escape,sorted(ALIASES,key=len,reverse=True))),re.I)
NAMING_TERMS=("姓氏","姓什么","姓在","姓怎么","取姓","家族姓","先报","氏族名","宗族名","家族名","家名","命名","名字","名姓","姓名","姓和","叫什么","叫啥","称呼","幼名","乳名","小名","本名","真名","成名","化名","绰名","别名","教名","艺名","女名","男名","全名","德名","名号","昵称","外号","绰号","名表","名录","取名","起名","取个名","起个名","取个","起个")
LANGUAGE_TERMS=("语言","方言","母语","文字","语种","通用语","矮人语","半身人语","侏儒语","兽人语","精灵语","炼狱语","龙语","深渊语","读写")
CULTURAL_TERMS=("文化","习俗","风俗","传统","性格","个性","社会","社群","聚居","家乡","居住","住在","住哪","故乡","归属","氏族","信仰","罗丝","阵营","善良","邪恶","守序","混乱","典型","怎样生活","生活习惯")
PERSONALITY_TERMS=("性格","个性","阵营","善良","邪恶","守序","混乱","一定","天生","必须","强制")
PERSON_TERMS=("我的角色","我的主角","我的人物","我的同伴","我角色","我主角","我人物","我同伴","我的种族","我的名字","我的姓名","我的母语","同伴现在","同伴当前","同伴的","我现在叫","我现在会","我目前叫","我目前会","我已经会","我到底叫","我到底会")
ACTION_TERMS=("为主角","为同伴","我创建","我要创建","我决定创建","我建立","我要建立","我新建","更名","改名","改叫","改成","决定叫","就叫","取名叫","记入角色卡","记到角色卡","施放","施展")
_NON_HERITAGE_TERMS=("城主指南","dmg","只看原文","打开原文","原文页面","逐字展示","地底侏儒","灰矮人","怪物","法术","怎么发音")
_DIALOGUE_EXCLUDES=("我问","我们问","上前问","问问","打听","假称","假扮","冒充","试探","搭讪","请教")
_SCRIPT_TERMS=("文字","字母","哪种字","哪套字","书写系统","什么字")
_SELECT_LANG_TERMS=("自选","额外","任选","能选","可选")
_EXOTIC_LANG_TERMS=("地底通用语","深渊语","特种语言","秘密语言","德鲁伊语","盗贼黑话")
_LOOKUP_TERMS=("哪种","哪一类","哪类","属于","算是","是否","是不是","有没有","列为","列在","列入","名单","还是","是氏族","是姓氏","是家族","是男名","是女名","是幼名","是美德","作氏族","作姓氏","作家族","作男名","作女名","作幼名","作美德")
_ALL_REGION_TERMS=("各地区","各族","各地","每个地区","九种","九个","全部","所有","全表")
_ALL_NAME_TERMS=("全部","全表","完整名单","完整清单","全列","所有")
_FORM_TERMS=("推荐","生成","候选","组合","起名","取名","起个","取个","想几个","全名","名字")
_FAMILY_TERMS=("家族名","家族姓","家名","姓氏","姓什么","氏族名","宗族名","姓和名")
_NAME_CATS=(
    (("女性","女孩","女名","女名字"),["女名"]),
    (("男性","男孩","男名","男名字"),["男名"]),
    (_FAMILY_TERMS,["氏族名","姓氏"]),
    (("小名","幼名","乳名","童名","小时候","儿童"),["幼名"]),
    (("绰号","外号","昵称"),["绰号","幼名"]),
    (("美德","德名","化名"),["美德化名"]),
)
GROUPS=re.compile(r"(?P<男名>(?:成年男性名字|男性名字|男性兽人名字|男性地狱名)\s+[A-Za-z ]+[:：]|（\s*男\s*性\s*male\s*）)|"
                  r"(?P<女名>(?:成年女性名字|女性名字|女性兽人名|女性地狱名)\s+[A-Za-z ]+[:：]|（\s*女\s*性\s*female\s*）)|"
                  r"(?P<氏族名>氏族名称\s+Clan Names\s*[:：])|(?P<姓氏>家族姓氏\s+Family Names\s*(?:（通用语译名）\s*)?[:：]|（\s*姓\s*氏\s*surnames\s*）)|"
                  r"(?P<幼名>(?:小名|乳名)\s+(?:Child|Childhood) Names\s*[:：])|(?P<绰号>绰号\s+Nicknames\s*[:：])|"
                  r"(?P<美德化名>“美德”化名\s+“Virtue” Names\s*[:：])",re.I)

def clean(text):
    return re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])","",re.sub(r"\s+"," ",text)).strip()


def hit(code):
    return library.read("phb:r"+code)


def clip(h,needle=None,limit=125):
    """Preserve a literal span from the clickable local record, including PDF line breaks."""
    raw=h["text"]
    if needle:
        pattern=r"\s*".join(map(re.escape,re.sub(r"\s+","",needle)))
        m=re.search(pattern,raw,re.I)
        if not m:raise ValueError(f"{h['id']} missing {needle}")
        begin=m.start()
        if raw[m.end()-1]=="。":return {"id":h["id"],"title":h["title"],"quote":raw[begin:m.end()]}
        minimum=max(begin+18,m.end())
    else:
        begin=raw.find("\n",raw.find("\n")+1)+1
        minimum=begin+18
    end=raw.find("。",minimum,begin+limit)
    quote=raw[begin:end+1 if end!=-1 else begin+limit].strip()
    return {"id":h["id"],"title":h["title"],"quote":quote}


@lru_cache(maxsize=96)
def _groups(version,codes):
    result={}
    for code in codes:
        h=hit(code);raw=h["text"];matches=list(GROUPS.finditer(raw))
        for i,m in enumerate(matches):
            block=raw[m.end():matches[i+1].start() if i+1<len(matches) else len(raw)]
            block=re.split(r"\n\d{1,3}\s*(?:\n|$)|〔PDF p\d+〕",block)[0]
            names=[clean(p).strip("。．. ") for p in re.split("[、，]",block) if p.strip()]
            names=[n for n in names if n and re.search("[A-Za-z]",n)]
            if not names:continue
            number=int(re.findall(r"〔PDF p(\d+)〕",raw[:m.start()])[-1])
            page=library.read(f"phb:p{number}")
            # Several human cultures on one page reuse exactly the same headings.
            # Matching the first entry as well ties the quotation to this list.
            evidence=clip(page,m[0]+re.split("[、，]",block,maxsplit=1)[0],130)
            result[m.lastgroup]=(names,evidence)
    return result


def choices(base,region=None):
    library.prepare()
    code=ETHNIC["琼达斯" if region=="泰瑟尔" else region] if region else None
    return _groups(library._ready,(code,) if code else NAMES[base])


def _is_action_request(q):
    if text_match.has_any(q,ACTION_TERMS):
        if "建卡" in q or not text_match.has_any(q,("为主角","为同伴")):
            return True
    if "把" in q and ("名改" in q or "名字改" in q):return True
    if ("替我登" in q or "替我改" in q):return True
    if text_match.has_any(q,("打听","询问","问问")) and text_match.has_any(q,("那位","眼前","这个")):return True
    if re.search(r"我(?:用|改用).{0,12}(?:语|话)(?:向|对|跟|问|喊|说)|(?:对|朝|跟|向).{0,10}(?:说|喊|搭话)",q):return True
    return False


def answer(question,state=None):
    if (not isinstance(question,str) or len(question)>300 or _is_action_request(question)
            or text_match.has_any(question,_NON_HERITAGE_TERMS,ci=True)
            or re.search(r"译.{0,5}(?:成|为)|翻译(?:这|成)|用.{0,9}语(?:怎么说|说[「“])|有个.{0,5}(?:叫|名叫)",question)):return
    q=question.strip()
    if text_match.has_any(q,("我","我们")) and text_match.has_any(q,_DIALOGUE_EXCLUDES) and not text_match.has_any(q,("规则","手册","取名习俗")):return
    if text_match.has_any(q,("那位","这位","眼前的","面前的","刚才遇到的")) and text_match.has_any(q,("叫什么","叫啥","名字是","实际名字","实际姓氏","他叫","他姓","她叫","她姓")) and not text_match.has_any(q,("传统","手册","例子","习俗","推荐")):return
    name=text_match.has_any(q,NAMING_TERMS) or bool(re.search(r"(?:起|取).{0,6}名",q))
    lang=text_match.has_any(q,LANGUAGE_TERMS) or bool(re.search(r"(?:说|会).{0,5}(?:什么|哪|几).{0,4}(?:话|语)",q))
    social=text_match.has_any(q,CULTURAL_TERMS) or ("必须" in q and text_match.has_any(q,("像","遵守")))
    if not (name or lang or social):return
    regions=[reg for reg in ETHNIC if reg in q]
    hits=list(RACES.finditer(q))
    subjects=[m for m in hits if q[m.end():m.end()+1]!="语"]
    races=list(dict.fromkeys(ALIASES[m[0].lower()] for m in subjects or hits))
    if name:
        for mixed,parents in (("半精灵",("人类","精灵")),("半兽人",("人类",))):
            if mixed in races and not any(f"{mixed}{sep}{p}" in q or f"{p}{sep}{mixed}" in q for p in parents for sep in ("和","与","对比","跟","、")):
                races=[r for r in races if r not in parents]
    if regions and not races:races=["人类"]
    personal=text_match.has_any(q,PERSON_TERMS) or bool(races and any("我的"+m[0] in q for m in hits));card=(state or {}).get("party",{}).get("companion" if "同伴" in q else "hero",{})
    if not races and personal and card.get("race"):races=[card["race"]]
    if not races or any(PARENTS.get(r,r) not in NAMES for r in races):return
    if name and not lang and not text_match.has_any(q,PERSONALITY_TERMS) and not text_match.has_any(q,("社会","文化","风俗","习俗","生活习惯")):social=False
    if lang and not name and personal and text_match.has_any(q,("现在","目前","已经","卡上","会说","掌握")) and card and races==[card.get("race")] and not text_match.has_any(q,("建卡","天生","种族赋予","血统")):
        return card["name"]+"的角色卡登记了"+"、".join(card.get("languages",[]))+"。",[]
    if name and personal and text_match.has_any(q,("叫什么","叫啥","我的名字是","我的姓名是","同伴的名字是")) and not text_match.has_any(q,("通常","习俗","取","起","推荐","例","一般","手册")):
        return (("角色卡登记的名字是"+card["name"]+"。",[]) if card else None)
    if text_match.has_any(q,("法术","技能","检定","伤害","职业","交易","买卖")) and not text_match.has_any(q,("取名","命名","姓氏")):return
    if text_match.has_any(q,("哪些种族","所有种族","各个种族","每个种族")) and len(races)==1:return
    refs=[];lines=[]
    def cite(e):
        if e not in refs:refs.append(e)
        return f" [{refs.index(e)+1}]"
    for race in races:
        base=PARENTS.get(race,race);parts=[]
        if name:
            parts+=naming(q,base,race,regions,cite)
        if lang:
            page=library.read(f"phb:p{LANG[base]}")
            m=re.search(r"(?:^|\n)(语言\s*(?:languages?)?\s*。\s*你[^。]+。)",page["text"],re.I)
            if m:
                parts.append(clean(m[1]).partition("。")[2].replace("你能够","能够").replace("你可以","能够")+cite(clip(page,m[1])))
                if text_match.has_any(q,_SCRIPT_TERMS):
                    script_page=library.read("phb:p123")
                    native=re.findall(r"(通用语|矮人语|精灵语|半身人语|龙语|侏儒语|兽人语|炼狱语)",clean(m[1]))
                    for language in dict.fromkeys(native):
                        row=next((row for row in script_page["text"].splitlines() if row.startswith(language+" ")),None)
                        if row and (words:=re.findall(r"[\u3400-\u9fff]+语",row)):
                            e={"id":script_page["id"],"title":script_page["title"],"quote":row}
                            parts.append(f"{language}采用{words[-1]}文字。"+cite(e))
            if race=="高等精灵":
                h=hit("23-2248");parts.append("高等精灵另选一门语言。"+cite(clip(h,"额外语言 Extra Language")))
            selecting=text_match.has_any(q,_SELECT_LANG_TERMS) and text_match.has_any(q,("哪些","选择","什么","语言")) and (race=="高等精灵" or base in ("人类","半精灵"))
            if selecting:
                p=library.read("phb:p123");start=p["text"].index("标准语言 Standard Languages");end=p["text"].index("特种语言 Exotic Languages",start)
                options=re.findall(r"^([\u3400-\u9fff]+语) [A-Za-z]",p["text"][start:end],re.M)
                parts.append("一般可选战役中的常用语言，也可从标准语言表选取："+"、".join(options)+"。"+cite(clip(p,"标准语言 Standard Languages")))
            if selecting or text_match.has_any(q,_EXOTIC_LANG_TERMS):
                h=library.read("phb:p123");parts.append("角色若有额外的自选语言名额，选特种语言或秘密语言需要 DM 准许。"+cite(clip(h,"通过 DM 准许")))
                if race=="卓尔" and "地底通用语" in q:parts.append("《玩家手册》的卓尔亚种条目没有额外授予地底通用语。"+cite(clip(hit("24-675"),"卓尔传承")))
        if social:
            if text_match.has_any(q,PERSONALITY_TERMS):
                page=library.read(f"phb:p{ALIGN[base]}");e=clip(page,"阵营 Alignment")
                body=clean(e["quote"]).partition("。")[2]
                parts.append(body+cite(e))
                if race=="卓尔":
                    h=hit("23-1169")
                    parts.append("在精灵的阵营条文中，卓尔被单独写为通常倾向邪恶。"+cite(clip(h,"卓尔显得险恶而危险")))
                    h=hit("24-1343");parts.append("卓尔篇也写到了走出这种社会、选择另一条道路的人物。"+cite(clip(h,"崔斯特")))
            else:
                code,needle,description=CULTURE[base];parts.append(description+cite(clip(hit(code),needle)))
            if race in SUBCULTURE:
                code,needle,description=SUBCULTURE[race];parts.append(description+cite(clip(hit(code),needle)))
            parts.append("你可以另选个人的价值观、性格和经历，书中也邀请玩家构思角色与族群传统不同的缘由。"+cite(clip(hit("17-490"),"这些说明")))
        lines.append(race+"\n"+"\n".join(parts))
    return "\n\n".join(lines),refs


def naming(q,base,race,regions,cite):
    parts=[TRADITION[base]+cite(clip(hit(NAMES[base][0])))]
    if race!=base:parts.append(f"本书的{race}沿用{base}姓名条目。")
    lookup=re.search(r"[「『“‘\"]([^」』”’\"]{1,55})[」』”’\"]",q)
    if lookup and text_match.has_any(q,_LOOKUP_TERMS):
        key=lookup[1].strip().casefold()
        sets=[(base,None)] if base not in ("人类","半精灵") else [("人类",area) for area in regions or ETHNIC]
        if base=="半精灵":sets.insert(0,("精灵",None))
        if base=="半兽人" and "人类" in q:sets.extend(("人类",area) for area in regions or ETHNIC)
        matches=[]
        for which,area in sets:
            for kind,(items,e) in choices(which,area).items():
                for item in items:
                    tokens=re.findall(r"[\u3400-\u9fff]+|[A-Za-z][A-Za-z’'-]*",item)
                    if key not in [t.casefold() for t in [item,*tokens]]:continue
                    source=library.read(e["id"])
                    matches.append((area+"人" if area else which)+f"的示例里，“{item}”列在{kind}。"+cite(clip(source,item)))
        return [*parts,*(matches or ["在上述传统的本地示例名单里未找到这个写法。你仍然可以为自己的角色选用它。"])]
    if base=="人类" and not regions:parts.append("费伦例举的传统有"+"、".join(ETHNIC)+"。")
    if base=="人类" and not regions and text_match.has_any(q,_ALL_REGION_TERMS):regions=list(ETHNIC)
    human_example=regions[0] if regions else "琼达斯"
    sources=([("精灵传统","精灵",None),("人类传统（"+human_example+"人）","人类",human_example)] if base=="半精灵" else
             [(reg+"人","人类",reg) for reg in regions or ["琼达斯"]] if base=="人类" else [("",base,None)])
    if base=="半兽人" and text_match.has_any(q,("人类名","人类姓","人类传统")):sources=[("人类传统","人类",regions[0] if regions else "琼达斯")]
    for label,which,reg in sources:
        if reg=="泰瑟尔":parts.append("泰瑟尔人大多采用琼达斯命名法。"+cite(clip(hit(ETHNIC[reg]),"泰瑟尔人大多")))
        if reg=="受国":parts.append("受国人通常姓在名前。"+cite(clip(hit(ETHNIC[reg]),"受国人的姓氏")))
        groups=choices(which,reg)
        wanted=[]
        for terms,keys in _NAME_CATS:
            if text_match.has_any(q,terms):wanted.extend(keys)
        full=text_match.has_any(q,("全名","组合","名和姓","姓和名"))
        if full:wanted.extend(("男名","女名","氏族名","姓氏"))
        show=[k for k in groups if not wanted or k in wanted]
        if not show:
            parts.append((label or base)+"的这一节没有单列所问类别的示例。");continue
        all_names=text_match.has_any(q,_ALL_NAME_TERMS)
        counts=re.findall(r"([一二两三四五六七八九十\d]+)\s*(?:组|例|个)(?!人(?:物|类)|角色|族|地区)",q)
        n=3
        if counts:
            from books.book_tables import integer
            n=min(max(integer(counts[-1]) or n,1),30)
        if full and not all_names:
            family=groups.get("氏族名") or groups.get("姓氏")
            if family:
                firsts=[groups[k] for k in ("男名","女名") if k in groups and not (k=="女名" and "男" in q or k=="男名" and "女" in q)]
                if firsts:
                    def cn(x):return re.split("[A-Za-z]",x,maxsplit=1)[0].strip()
                    combined=[]
                    for i in range(min(n,min(len(first[0]) for first in firsts),len(family[0]))):
                        first=firsts[i%len(firsts)]
                        personal,clan=cn(first[0][i//len(firsts)]),cn(family[0][i])
                        combined.append("·".join((clan,personal) if which=="龙裔" or reg=="受国" else (personal,clan)))
                    parts.append((label+" " if label else "")+"可选的全名组合有"+"、".join(combined)+"。"+"".join(cite(first[1]) for first in firsts)+cite(family[1]));continue
            else:parts.append("这一姓名条目没有提供姓氏表，下面列出书中的个人名。")
        rows=[key+"："+"、".join(groups[key][0] if all_names else groups[key][0][:n])+cite(groups[key][1]) for key in show]
        parts.append((label+"\n" if label else "")+"\n".join(rows))
    if text_match.has_any(q,_FORM_TERMS):parts.append("这些都是备选，角色最后使用哪个名字由你决定。")
    return parts
