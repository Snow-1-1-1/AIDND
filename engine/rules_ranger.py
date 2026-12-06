"""PHB 91 ranger choices and the facts supporting exploration checks."""
from contextlib import closing
from functools import lru_cache
import re
import sqlite3

from books import library

ENEMY="phb:r91-0"
EXPLORER="phb:r91-344"
TERRAINS="极地 海岸 荒漠 森林 草原 山地 沼泽 幽暗地域".split()
CLASSES="异怪 野兽 天界生物 构装体 龙类 元素生物 精类 邪魔 巨人 怪兽 泥怪 植物 亡灵".split()
ALIASES={"天族":"天界生物","构装":"构装体","构装生物":"构装体","龙":"龙类","元素":"元素生物","妖精":"精类","精类生物":"精类","不死":"亡灵","不死生物":"亡灵","鬣狗人":"豺狼人"}
TERRAIN_WORDS={"极地":("极地","冻原","雪原"),"海岸":("海岸","海滨"),"荒漠":("荒漠","沙漠"),"森林":("森林","丛林","林地","密林"),"草原":("草原","大草原"),"山地":("山地","山脉","山峦"),"沼泽":("沼泽","湿地"),"幽暗地域":("幽暗地域",)}
RACES={"人类":31,"矮人":20,"精灵":23,"半身人":28,"龙裔":34,"侏儒":37,"半精灵":39,"半兽人":41,"提夫林":43}
INTENT_TRACK=r"追踪|循迹|跟踪|追查.{0,5}(?:足迹|脚印)"
INTENT_RECALL=r"回忆|回想|想起|忆起|回顾|忆及|记得"
UNCERTAIN=r"可能|也许|好像|猜测|猜想|听说|据说|如果|假装|自称|假设|看不清|无法辨认|不像|并非|未见|没有.{0,8}(?:足迹|脚印)|[？?]"
SCHEMA="游侠的create/level.choices接受偏好地形、宿敌、宿敌语言的名单；宿敌选一个生物类型或两个实际类人种族，语言只选其中生物确知的一门。ranger_choice可补旧卡未定的类人种族或补尚未选过的宿敌语言，传level和choices。追踪用travel.tracking.species；回想相关知识用check,ability:int,ranger_enemy:具体物种。地形相关的智力或感知技能检定用check.terrain和terrain_task说明与地形的实际关系；旅行的terrain须符合现场。别把这些特性写成普通advantage或ruling。"
def require(ok,why):
    if not ok:raise ValueError(why)


def norm(value):
    return ALIASES.get(value,value)


def terrain_name(value):
    return next((k for k,words in TERRAIN_WORDS.items() if value in words),value)


@lru_cache(maxsize=2)
def profiles(signature):
    """Species/subtypes and positively named languages are taken from the same stat block."""
    result={}
    with closing(sqlite3.connect(library.DB)) as db:
        blocks=db.execute("SELECT id,text FROM passages WHERE kind='monster' AND text LIKE '>## %'")
        for sid,text in blocks:
            lines=text.splitlines()
            if len(lines)<3:continue
            head=re.search(r"型\s*([\u4e00-\u9fff]+)(?:\s*[（(]([^()（）]+)[）)])?",lines[2])
            if not head:continue
            name=norm(lines[0].removeprefix(">## ").strip());kind=norm(head[1])
            subtype=norm(re.split(r"[,，]",head[2] or "")[0].strip())
            if subtype=="类地精":subtype=next((s for s in ("熊地精","大地精","地精") if name.startswith(s)),"")
            if subtype in {"任意种族","变形生物"}:subtype=""
            row=next((line for line in lines if "**语言**" in line),"")
            langs=re.split(r"[;；（(]|但|能理解|不能|以及|可以|心灵感应",row.partition("**语言**")[2])[0]
            languages=[w for w in re.findall(r"(?:^|[,，、或\s])([\u4e00-\u9fff]{1,7}语)(?=\s*[,，、或]|\s*$)",langs)
                       if not re.search("懂|理解|所有|任意|掌握|会说|能说|生前|和",w)]
            result[name]=(kind,subtype,dict.fromkeys(languages,sid))
    return result


def catalog():
    library.prepare()
    return profiles(library._ready)


def known_races():
    return set(RACES)|{sub for kind,sub,_ in catalog().values() if kind=="类人生物" and sub}


def subject(name):
    name=norm(name)
    if name in CLASSES:return name,""
    if name in known_races():return "类人生物",name
    kind,sub,_=catalog().get(name,("","",{}))
    return kind,sub


@lru_cache(maxsize=2)
def names_pattern(signature):
    names=set(profiles(signature))|known_races()|set(CLASSES)|set(ALIASES)
    return re.compile("|".join(map(re.escape,sorted(names,key=len,reverse=True))))


def mentions(name,line):
    """Do not treat a bugbear or hobgoblin as a goblin just because of its spelling."""
    library.prepare()
    return any(norm(m[0])==norm(name) for m in names_pattern(library._ready).finditer(line))


def languages(enemy):
    result={}
    for kind,sub,langs in catalog().values():
        if kind in enemy or kind=="类人生物" and sub in enemy:
            for lang,sid in langs.items():result.setdefault(lang,sid)
    for race in set(enemy)&RACES.keys():
        # The race can have optional additional languages; only use explicitly named ones.
        raw=library.page("phb",RACES[race])
        for match in re.finditer(r"语言\s*Languages?\s*[。.]([^。]{1,140})",raw,re.I):
            names=re.findall(r"(?:通用|矮人|精灵|半身人|龙|侏儒|兽人|炼狱)语",match[1])
            for lang in names:result.setdefault(lang,"phb:p"+str(RACES[race]))
    return result


def enemy_group(raw):
    require(isinstance(raw,list) and 1<=len(raw)<=2 and all(isinstance(v,str) for v in raw),"请选一种宿敌类型，或两种不同的类人种族。")
    values=list(map(norm,raw))
    require((len(values)==1 and values[0] in CLASSES) or
            (len(values)==2 and len(set(values))==2 and set(values)<=known_races()),"请按 PHB 91 选择一种宿敌类型，或两种具体且不同的类人种族。")
    return values


def rows(card):
    """Read old saved choices without granting blanket advantage against humanoids."""
    if "ranger_enemies" in card:return card["ranger_enemies"]
    old=card.get("choices",{}).get("宿敌",[])
    return [{"level":lv,"group":[norm(v)],"language":""} for lv,v in zip((1,6,14),old)]


def give_language(card,row,values):
    require(isinstance(values,list) and len(values)==1 and isinstance(values[0],str),"每次宿敌选择最多一门宿敌所知的语言。")
    name=values[0]
    require(not row.get("language") and name not in card["languages"],"该宿敌名额已选语言，或角色已经会这种语言。")
    ref=languages(row["group"]).get(name)
    require(ref,"找不到这些宿敌确知该语言的原书条目。")
    row.update(language=name,language_source=ref)
    card["languages"].append(name)
    card["choices"].setdefault("宿敌语言",[]).append(name)


def grant(card,level,op):
    from engine import rules_build
    chosen=op.get("choices",{})
    if level not in (1,6,14):require(not ({"宿敌","宿敌语言"}&chosen.keys()),"本次游侠等级没有新增宿敌选择。")
    if level not in (1,6,10):require("偏好地形" not in chosen,"本次游侠等级没有新增偏好地形。")
    if level in (1,6,10):
        value=chosen.get("偏好地形")
        if value is not None:
            require(isinstance(value,list) and all(isinstance(v,str) for v in value),"偏好地形须为一项。")
            value=[terrain_name(v) for v in value]
        old=card["choices"].get("偏好地形",[])
        card["choices"]["偏好地形"]=old+rules_build.select(value,1,TERRAINS,"偏好地形",old)
    if level not in (1,6,14):return
    entries=rows(card);prior={v for row in entries for v in row["group"]}
    group=enemy_group(chosen.get("宿敌",[next(v for v in CLASSES if v not in prior)]))
    require(not set(group)&prior,"新增宿敌不能与已选择的宿敌重复。")
    row={"level":level,"group":group,"language":""}
    if "宿敌语言" in chosen:give_language(card,row,chosen["宿敌语言"])
    card["ranger_enemies"]=[*entries,row]
    card["choices"]["宿敌"]=[v for entry in card["ranger_enemies"] for v in entry["group"]]


def finish_choice(card,op,request=None):
    entries=rows(card);level=op.get("level");choices=op.get("choices",{})
    require(isinstance(choices,dict) and bool(choices) and set(choices)<={"宿敌","宿敌语言"},"只能补真实未选的宿敌种族或语言。")
    if request is not None:
        require(re.search(r"选|补|学",request) and not re.search(r"假设|假如|如果|假装|不想学|不选|能不能|吗[？?]?$",request.strip()) and
                all(isinstance(vals,list) and all(isinstance(v,str) and v in request for v in vals) for vals in choices.values()),
                "请按玩家明确点名的宿敌种族或语言填写。")
    row=next((r for r in entries if r["level"]==level),None)
    require(row and card.get("class_levels",{}).get("游侠",0)>=level,"找不到此游侠职业等级的宿敌名额。")
    if "宿敌" in choices:
        require(row["group"]==["类人生物"],"已有合法的宿敌选择，不能在探索途中更换。")
        pair=enemy_group(choices["宿敌"])
        require(len(pair)==2 and not set(pair)&{s for r in entries if r is not row for s in r["group"]},"原有类人选择应补两种不同的类人种族。")
        row["group"]=pair
    if "宿敌语言" in choices:give_language(card,row,choices["宿敌语言"])
    card["ranger_enemies"]=entries
    card["choices"]["宿敌"]=[v for r in entries for v in r["group"]]


def favored(card,name):
    kind,sub=subject(name)
    selected={v for row in rows(card) for v in row["group"] if v!="类人生物"}
    return bool((kind and kind in selected) or (sub and sub in selected))


def scene_context(ctx):
    here=ctx.get("当前地点","")
    rows=[m for m in ctx.get("世界档案",[]) if here and m.get("source","").endswith(" · "+here) and
          m.get("kind") in {"event","clue","secret","ruling"}]
    rows.extend(m for m in ctx.get("近期对话",[])[-4:] if m.get("role")=="assistant" and m.get("scene_place")==here)
    return [{"text":r["text"],"time":r.get("time"),"place":here} for r in rows if isinstance(r.get("text"),str)]


def here_lines(ctx):
    if not ctx:return []
    here=ctx.get("origin","")
    result=[]
    for row in ctx.get("ranger_scene",[]):
        if row.get("place")==here:
            for line in re.split(r"[。！？?!；;\n]",row["text"]):
                if line and not re.search(UNCERTAIN,line):result.append((line,row.get("time")))
    return result


def ground(card,terrain,ctx):
    terrain=terrain_name(terrain)
    if terrain not in card.get("choices",{}).get("偏好地形",[]):return False
    if not ctx or "request" not in ctx:return True # a direct rules/GM call without a player request
    words=TERRAIN_WORDS.get(terrain,(terrain,))
    here=ctx.get("origin","")
    if not re.search(r"往|通往|以[东南西北]|外的|外面|边缘外",here) and any(w in here for w in words):return True
    pattern="(?:"+"|".join(words)+")"
    return any(re.search(r"(?:这里是|此地是|所在(?:的地方)?是|(?:你们?|队伍)(?:正|目前)?(?:身处|置身|位于|进入|穿行在|走进)|四周(?:皆是|都是))[^，,。]{0,8}"+pattern,line) for line,_ in here_lines(ctx))


def footprints(name,ctx):
    if not isinstance(name,str) or not name:return []
    aliases={name,norm(name)}
    if norm(name)=="豺狼人":aliases.update(("鬣狗人","豺狼人"))
    creature="(?:"+"|".join(map(re.escape,aliases))+")"
    evidence=rf"{creature}[^，,]{{0,16}}(?:留下|留下的|足迹|踪迹|脚印|爪印|蹄印|拖痕)|(?:足迹|踪迹|脚印|爪印|蹄印)[^，,]{{0,8}}(?:属于|来自|出自|是){creature}"
    return [(line,when) for line,when in here_lines(ctx) if mentions(name,line) and re.search(evidence,line)]


def recall_subject(name,ctx):
    if not isinstance(name,str) or not name:return False
    if ctx is None:return False
    q=ctx.get("request","")
    if re.search(r"假设|如果|假装|认定|我猜|猜(?:测|想)|就当|我声称",q):return False
    # General lore is a legitimate subject without a present creature. A claim
    # that these marks/a disguise are that species still needs a prior witness.
    if mentions(name,q) and re.search(INTENT_RECALL,q) and not re.search(r"这(?:群|些|只|个|道|种)|眼前|如果|假设|认定|假装|猜",q):return True
    return mentions(name,q) and any(mentions(name,line) and not re.search(r"足迹|脚印|踪迹|传闻|笔记",line) for line,_ in here_lines(ctx))


def check(card,state,op,ctx,skill,ability):
    if op.get("save") or not card.get("class_levels",{}).get("游侠"):return False,False
    data=ctx or {};q=data.get("request","");reason=op.get("reason","")
    name=op.get("ranger_enemy","")
    if not name and re.search(INTENT_RECALL+"|"+INTENT_TRACK,q):
        library.prepare()
        name=next((m[0] for m in names_pattern(library._ready).finditer(q) if favored(card,m[0])),"")
    advantage=False
    if name:
        if skill=="求生" and ability=="wis" and re.search(INTENT_TRACK,q+" "+reason):
            advantage=bool(footprints(name,data))
        elif ability=="int" and re.search(INTENT_RECALL,q+" "+reason):
            advantage=recall_subject(name,data)
        advantage=advantage and favored(card,name)
    terrain=terrain_name(op.get("terrain",""));task=op.get("terrain_task","")
    if not terrain and q:
        terrain=next((v for v in card.get("choices",{}).get("偏好地形",[]) if ground(card,v,data)),"")
    work=r"植被|辨路|寻路|导航|觅食|循迹|追踪|兽径|土壤|水源|地貌|足迹|脚印|辨认.{0,4}方向|判断.{0,5}地势"
    related=bool(terrain and ability in ("int","wis") and skill and ground(card,terrain,data) and
                 re.search(work,reason) and (not q or re.search(work,q) or isinstance(task,str) and task in q and re.search(work,task)))
    return advantage,related


def details(species,ctx,now):
    """Reveal only source-backed fields about the trail, not the identity/location of hidden creatures."""
    from books.book_tables import integer
    found=[set(),set(),set()]
    for line,when in footprints(species,ctx):
        who=re.escape(species)
        count=re.search(r"([一二两三四五六七八九十百\d]+)(?:只|头|条|名|个)(?:(?:超巨|巨|大|中|小|微)型(?:的)?)?"+who,line)
        size=re.search(r"(超巨型|巨型|大型|中型|小型|微型)(?:的)?"+who,line)
        age=re.search(r"([一二两三四五六七八九十百\d]+)(分钟|小时|天)前",line)
        if count:found[0].add(f"{integer(count[1])}个")
        if size:found[1].add(size[1])
        if age and when is not None:
            minutes=integer(age[1])*{"分钟":1,"小时":60,"天":1440}[age[2]]+max(0,now-when)
            found[2].add(f"开始追踪时痕迹已有{minutes:g}分钟")
    if not found[1] and species:
        m=library.monster(species);sid=library.statblock_id(m["source"]) if m else None
        h=library.read(sid) if sid else None
        size=re.search(r"^>\*\s*(超巨型|巨型|大型|中型|小型|微型)",h["text"],re.M) if h else None
        if size:found[1].add(size[1])
    facts=[next(iter(values)) for values in found if len(values)==1]
    if not facts:return "现场尚缺确切数目、体型或留痕时间的依据，请主持核实。"
    return "、".join(facts)+("。其余踪迹细节需主持核实。" if len(facts)<3 else "。")


def timed_tracking(text):
    if re.search(r"假设|假如|如果|不(?:再|去)?追踪|原地|只查|只问|规则|放弃追踪|能不能|是否能|可不可以",text):return False
    return bool(re.search(INTENT_TRACK,text) and re.search(r"[零一二两三四五六七八九十半\d]+(?:个)?(?:小时|分钟|英里|里路)",text)
                and re.search(r"沿|跟|步调|步行|赶路|前进|行进|旅行|一路",text))


def guard_tracking(ops,request):
    if timed_tracking(request):
        travel=[o for o in ops if o.get("op")=="travel" and o.get("mode","walk")=="walk" and isinstance(o.get("tracking"),dict)]
        require(travel,"按玩家给出的时长循迹前进须用一段 travel(mode:walk,hours/minutes,terrain,pace,tracking:{actor,species,surface})，由它同时判迹、计时、更新位置。")


def level_intent(state,ops,request):
    if not re.search(r"升(?:级|至|到)|升.{0,4}级",request):return
    for op in ops:
        if not isinstance(op,dict) or op.get("op") not in {"level_up","level"} or op.get("class")!="游侠":continue
        card=state.get("party",{}).get(op.get("actor","hero"),{})
        current=card.get("class_levels",{}).get("游侠",0)
        if not current:continue
        require(not re.search(r"假设|假如|暂不升级|不(?:想|打算)?升级|如果.{0,10}升级",request),"本轮玩家尚未选择升级。")
        require(op.get("to_level",current+1)==current+1,"每次只提升实际游侠职业一级，并核对当前经验。")
        op["op"]="level"


def pace_proof(ops,request,sources):
    from engine.rules_travel import PACE,PACE_ALIAS
    if not timed_tracking(request):return []
    hit=next((h for h in sources if h["id"]==PACE),None)
    if not hit:return []
    refs=[]
    for op in ops:
        if op.get("op")!="travel" or not op.get("tracking"):continue
        value=op.get("pace","正常");pace=PACE_ALIAS.get(value,value)
        line=next((ln for ln in hit["text"].splitlines() if ln.startswith(str(pace)+" ") and re.search(r"\d+ 尺 \d+ 里 \d+ 里",ln)),"")
        if line:refs.append({"id":PACE,"title":hit["title"],"quote":line})
    return refs


def trace_scene(ctx,plan,state,public):
    ops=plan.get("ops",[])
    if (not timed_tracking(ctx.get("输入","")) or len(ops)!=1 or ops[0].get("op")!="travel"
        or not ops[0].get("tracking") or re.search(r"施法|交谈|然后|顺便|觅食|采集|诱捕|制作|设伏",ctx.get("输入",""))):return None
    leg=state.get("travel",{}).get("hero_last",{})
    if not leg.get("ranger_trail"):return None
    scene=f"你在这段路上实际前进了{leg['distance_miles']:g}里，经过{leg['elapsed']:g}分钟。"+leg["ranger_trail"]
    if leg.get("stopped"):scene+=" "+leg["stopped"]+"。"
    return {"observations":scene,"location":leg["location"],"minutes":leg["elapsed"],"canonical_scene":True,
            "memories":[{"kind":"event","topic":"游侠辨迹","text":scene,"source":"现场","audience":"hero","witness":scene}]}

def lore_hits(question,state):
    if not re.search(INTENT_RECALL,question) or not any(rows(c) for c in (state or {}).get("party",{}).values()):return []
    library.prepare()
    subjects=[m[0] for m in names_pattern(library._ready).finditer(question)]
    hits=[library.read(ENEMY)]
    for name in dict.fromkeys(subjects):
        start=next((alias for alias in (name,*[k for k,v in ALIASES.items() if v==name]) if library.monster(alias)),None)
        if not start:continue
        beast=library.monster(start);ref=library.statblock_id(beast["source"])
        hit=library.read(ref) if ref else None
        with closing(sqlite3.connect(library.DB)) as db:
            intro=db.execute("SELECT id FROM passages WHERE kind='monster' AND text LIKE ? AND id LIKE '%:1' AND length(text)>80 ORDER BY length(title) LIMIT 1",("## "+beast["name"]+" %",)).fetchone()
        if intro:hits.append(library.read(intro[0]))
        if hit:hits.append(hit)
        break
    return [h for h in hits if h]


def ordinary_lore(ctx,plan,state):
    # Plain questions about habits have a directly useful overview in the MM.
    # More specific questions and improvised experiments remain ordinary DM turns.
    q=ctx.get("输入","")
    if not re.search(r"通常.{0,4}(?:生活|栖息|习性)|一般.{0,3}(?:生活|习性)|生活习性",q) or not re.search(INTENT_RECALL,q):return None
    ops=plan.get("ops",[])
    if len(ops)!=1 or ops[0].get("op")!="check":return None
    last=state.get("rolls",[])[-1:] or [{}]
    if not last[0].get("success") or not last[0].get("ranger_enemy_source") or last[0].get("hidden"):return None
    if len({norm(m[0]) for m in names_pattern(library._ready).finditer(q)})!=1:return None
    named=lore_hits(q,state)
    for hit in named:
        if hit.get("kind")!="monster" or hit["text"].startswith(">"):continue
        paragraph=next((v.strip() for v in hit["text"].split("\n\n") if v.strip() and not v.lstrip().startswith(("#",">","*","!"))),"")
        facts="。".join(paragraph.split("。")[:2]).rstrip("。")
        if not facts or len(facts)>280:continue
        facts+="。"
        if facts not in hit["text"]:continue
        line="你回想起有关它们的一段知识。"+facts
        return {"observations":line,"location":ctx.get("当前地点",""),"minutes":0,"canonical_scene":True,
                "ranger_lore_evidence":{"id":hit["id"],"title":hit["title"],"quote":facts},
                "memories":[{"kind":"event","topic":"回想宿敌习性","text":line,"witness":line,"source":"现场","audience":"hero"}]}
    return None
