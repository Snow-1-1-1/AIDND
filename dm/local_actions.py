from dm import narration
from engine import ability_generation
from engine import characters
from engine import encounters
from engine import initiative
from engine import recovery
from engine import rules_build
from engine import rules_conditions
from engine import rules_downtime
from engine import rules_effects
from engine import rules_mage_armor
from engine import rules_mage_hand
from engine import rules_primal
from engine import transactions
from adventures import hooks as adventure_hooks

from dm import check_request
import copy
from dm import handbook_service as handbook
from dm import identity_facts
from books import library
from engine import trade as library_trade
from builder import quick_build
import re
from dm import text_match
from dm import worldbook
from storage import persistence

_JOURNEY_EXCLUDES = ("之前", "以前", "之后", "以后", "要先", "需要", "能否", "能不能", "可以吗", "怎么办", "的原因", "的理由", "的动机", "的背景", "是原因", "是理由", "是动机", "是背景")
_DEPARTURE_BACKSTORY = ("原因", "理由", "动机", "经历", "身世", "背景")
_DEPARTURE_DELAY = ("为什么", "为何", "当年", "当初", "曾经", "不急着", "暂不", "先不", "不要")


def plain_short_rest(text):
    return bool(re.fullmatch(r"(?:我们|我和同伴|我与同伴|全队|队伍|大家|我)?(?:一起)?(?:在这里|在原地|就地)?(?:进行|开始|完成|来)?(?:一次|一个小时的?|一小时的?|1小时的?)?短休(?:息)?(?:一个小时|一小时|1小时)?",text.strip(" 。！!")))


def affinity_duration_reply(text,state,world):
    match=re.fullmatch(r"(我|主角|同伴|队友)?(?:的)?元素亲和(?:的)?(?:抗性)?(?:现在)?(?:还能持续多久|还剩(?:多长时间|多久|多少分钟)|还在吗|到期了吗)",text.strip(" 。？！!?"))
    if not match:return
    from engine.rules_spells import active_affinity
    key="companion" if match[1] in ("同伴","队友") else "hero"
    card=state["party"].get(key)
    hit=library.read("phb:r103-0")
    quote=next(line for line in hit["text"].splitlines() if "1 小时" in line)
    if not card:reply="当前还没有这个位置的角色卡。"
    elif effect:=active_affinity(card,state["minutes"]):
        remaining=round(effect["until"]-state["minutes"],3)
        reply=f"{card['name']}的元素亲和仍在生效，{effect['element']}抗性还剩 {remaining:g} 分钟。"
    else:reply=f"{card['name']}当前没有生效的元素亲和抗性。"
    return {"sources":[hit],"state":state,"world":world,"plan":{},"outcomes":[],
            "evidence":[{"id":hit["id"],"title":hit["title"],"quote":quote}],"fixed_reply":reply}


def dragon_ancestor_reply(text,state,world):
    question=text.strip(" 。？！!?")
    match=re.fullmatch(r"(我|同伴|队友)的巨龙先祖(?:是什么(?:龙)?|是哪(?:种|条)龙)?(?:[，,、 ]*(?:对应|关联)(?:的)?(?:是什么|什么|哪种)伤害(?:类型)?)?",question)
    if not match:return
    card=state["party"].get("hero" if match[1]=="我" else "companion")
    hit=library.read("phb:r102-1563")
    table=hit["text"].splitlines()
    rows={parts[0]+"龙":line for line in table if len(parts:=line.split())==3 and parts[1].isascii()}
    quote="龙种 伤害类型"
    if not card:reply="当前没有对应的角色卡。"
    elif card.get("subclasses",{}).get("术士")!="龙族血脉":
        reply=f"{card['name']}尚未取得术士的巨龙先祖特性。"
    else:
        chosen=card.get("choices",{}).get("巨龙先祖",[])
        if len(chosen)==1 and chosen[0] in rows:
            quote=rows[chosen[0]]
            reply=f"{card['name']}的巨龙先祖是{chosen[0]}，对应的伤害类型是{quote.split()[-1]}。"
        else:reply=f"{card['name']}的角色卡尚未记录可核对的龙种。"
    return {"sources":[hit],"state":state,"world":world,"plan":{},"outcomes":[],
            "evidence":[{"id":hit["id"],"title":hit["title"],"quote":quote}],"fixed_reply":reply}


def draconic_resilience_reply(text,state,world):
    match=re.fullmatch(r"(我|同伴|队友)?(?:现在)?(?:的)?龙族体魄(?:是什么|有什么效果|怎么计算|加了多少生命值|解锁了吗)?",text.strip(" 。？！!?"))
    if not match:return
    card=state["party"].get("companion" if match[1] in ("同伴","队友") else "hero")
    hit=library.read("phb:r102-1756")
    quote=hit["text"].split("\n",2)[2].rsplit("。",1)[0]+"。"
    reply=quote
    if card:
        levels=card.get("class_levels",{})
        if card.get("subclasses",{}).get("术士")=="龙族血脉":
            reply+=f"\n{card['name']}有 {levels['术士']} 个术士等级，龙族体魄共增加 {levels['术士']} 点生命值上限。"
            reply+=f"当前 AC 为 {sum(v for _,v in characters.ac_components(card))}。"
        else:reply+=f"\n{card['name']}尚未取得龙族体魄。"
    return {"sources":[hit],"state":state,"world":world,"plan":{},"outcomes":[],
            "evidence":[{"id":hit["id"],"title":hit["title"],"quote":quote}],"fixed_reply":reply}


def dragon_wings_reply(text,state,world):
    match=re.fullmatch(r"(?:让)?(我|主角|同伴|队友)?(?:用(?:一个)?附赠动作)?(展开|张开|收起|解散)(?:我的|自己的)?龙翼",text.strip(" 。！!"))
    if not match:return
    actor="companion" if match[1] in ("同伴","队友") else "hero"
    hit=library.read("phb:r103-114")
    proof={"id":hit["id"],"title":hit["title"],"quote":hit["text"].split("\n",2)[2].strip()}
    op={"op":"feature","name":"龙翼","actor":actor,"mode":"extend" if match[2] in ("展开","张开") else "dismiss"}
    try:out=transactions.apply(state,[op],[hit],user_request=text)
    except ValueError as exc:out=[str(exc)]
    return {"sources":[hit],"state":state,"world":world,"plan":{},"outcomes":out,"evidence":[proof],"fixed_reply":"\n".join(out)}


def flexible_casting_reply(text,state,world):
    if state["combat"].get("active"):return
    line=text.strip(" 。！!")
    subject=r"(我|同伴|队友)?(?:使用灵活施法[，, ]*)?"
    slot=r"(?:一个|一枚)?([一二两三四五六七八九1-9])环(法术位|契约位)"
    create=re.fullmatch(subject+r"(?:用术法点(?:来)?(?:创造|生成|换取|换成)|把术法点换成)"+slot,line)
    convert=re.fullmatch(subject+r"(?:把|将|消耗)"+slot+r"(?:换成|转为|转换为|换取)术法点",line)
    match=create or convert
    if not match or (create and match[3]=="契约位"):return
    rank=match[2].replace("两","二")
    rank=int(rank) if rank.isdigit() else "一二三四五六七八九".index(rank)+1
    actor="companion" if match[1] in ("同伴","队友") else "hero"
    op={"op":"feature","actor":actor,"name":"灵活施法","mode":"create" if create else "convert","rank":rank,"pact":match[3]=="契约位"}
    sources=[library.read(sid) for sid in ("phb:r101-1316","phb:r101-1534")]
    proofs=[{"id":h["id"],"title":h["title"],"quote":h["text"].split("\n",2)[2].strip()} for h in sources]
    try:out=transactions.apply(state,[op],sources,user_request=text)
    except ValueError as exc:out=[str(exc)]
    return {"sources":sources,"state":state,"world":world,"plan":{},"outcomes":out,"evidence":proofs,"fixed_reply":"\n".join(out)}


def potion_reply(text,state,world):
    potion=r"(?P<item>(?:普通|高等|强效|极效)?治疗药水)"
    match=re.fullmatch(r"(我|主角|同伴|队友)?(?:喝下|喝掉|饮用|喝)(?:背包里?的|我的)?(?:一瓶|一份)?"+potion,text.strip(" 。！!"))
    feed=re.fullmatch(r"(我|主角|同伴|队友)?(?:给|向)?(我|主角|同伴|队友)喂(?:下|服)?(?:一瓶)?"+potion,text.strip(" 。！!"))
    if not (match or feed):return
    actor="companion" if (match or feed)[1] in ("同伴","队友") else "hero"
    item=(match or feed)["item"].removeprefix("普通")
    if item=="治疗药水":
        hit=library.lookup(item,["campaign"],1)[0]
        quote=next(line for line in hit["text"].splitlines() if "饮用此药水" in line)
    else:
        hit=library.read("dmg:r140-923")
        quote=next(line for line in hit["text"].splitlines() if line.startswith(item+" "))
    op=dict(op="drink_healing_potion",actor=actor,item=item,source=hit["id"])
    if feed:op["target"]="companion" if feed[2] in ("同伴","队友") else "hero"
    try:out=transactions.apply(state,[op],[hit],user_request=text)
    except ValueError as exc:out=[str(exc)]
    sources=[hit]
    evidence=[{"id":hit["id"],"title":hit["title"],"quote":quote}]
    if feed:
        page=library.read("phb:p153")
        timing=re.search(r"喝药或者喂人喝药需要使用一\s*个\s*动作。",page["text"])
        if timing:
            sources.append(page)
            evidence.append({"id":page["id"],"title":page["title"],"quote":timing[0]})
    return {"sources":sources,"state":state,"world":world,"plan":{},"outcomes":out,
            "evidence":evidence,"fixed_reply":"\n".join(out)}


def staff_armor_reply(text,state,world):
    match=re.fullmatch(r"(我|同伴|队友)?(?:使用|用|举起)防护法杖[，, ]*(?:给自己|为自己|对自己)?施[放展]法师护甲",text.strip(" 。！!"))
    request=re.fullmatch(r"我(?:请|让|拜托)(?:同伴|队友)(?:使用|用|举起)防护法杖[，, ]*(?:给我|为我|对我)施[放展]法师护甲",text.strip(" 。！!"))
    shield=re.fullmatch(r"(我|同伴|队友)?(?:使用|用|举起)防护法杖[，, ]*(?:给自己|为自己|对自己)?施[放展]护盾术",text.strip(" 。！!"))
    if not (match or request or shield):return
    key="companion" if request or (match or shield)[1] in ("同伴","队友") else "hero"
    hit=library.lookup("防护法杖",["campaign"],1)[0]
    spell=handbook.spell_references("护盾术")[0] if shield else library.read(rules_mage_armor.REF)
    op=dict(op="staff_shield" if shield else "staff_mage_armor",actor=key,item="防护法杖",source=hit["id"])
    if request:op.update(target="hero",willing_targets=["hero"])
    try:out=transactions.apply(state,[op],[hit,spell],user_request=text)
    except ValueError as exc:out=[str(exc)]
    quote=next(line for line in hit["text"].splitlines() if "法师护甲" in line and "充能" in line)
    quotes=[quote]
    if any(line.startswith("充能耗尽：") for line in out):
        quotes.extend(line for line in hit["text"].splitlines() if "最后一次充能" in line)
    return {"sources":[hit,spell],"state":state,"world":world,"plan":{},"outcomes":out,
            "evidence":[{"id":hit["id"],"title":hit["title"],"quote":line} for line in quotes],"fixed_reply":"\n".join(out)}


def pearl_reply(text,state,world):
    match=re.fullmatch(r"(我|同伴|队友)?(?:使用|用|启动|激活)法力再生珍珠[，, ]*(?:来)?恢复(?:一个)?(?:已消耗的)?([一二三四五六七八九1-9])环(契约位|契约法术位|法术位)",text.strip(" 。！!"))
    if not match or state["combat"].get("active"):return
    key="companion" if match[1] in ("同伴","队友") else "hero"
    rank=int(match[2]) if match[2].isdigit() else "一二三四五六七八九".index(match[2])+1
    hit=library.read("dmg:p138-s5:1")
    proof={"id":hit["id"],"title":hit["title"],"quote":hit["text"].split("\n",2)[2].strip()}
    op={"op":"pearl_of_power","item":"法力再生珍珠","actor":key,"rank":rank,"source":hit["id"],"pact":"契约" in match[3]}
    try:out=transactions.apply(state,[op],[hit],user_request=text)
    except ValueError as exc:out=[str(exc)]
    return {"sources":[hit],"state":state,"world":world,"plan":{},"outcomes":out,"evidence":[proof],"fixed_reply":"\n".join(out)}


def hit_die_reply(text,state,world):
    match=re.fullmatch(r"(我|同伴|队友)?(?:再)?(?:花费|使用|花|用|掷)(?:一|1)(?:颗|粒|个|枚)(?:\s*[dD](6|8|10|12)\s*)?生命骰(?:恢复生命值|回血)?",text.strip(" 。！!"))
    if not match:return
    card=state["party"].get("companion" if match[1] in ("同伴","队友") else "hero")
    sid="phb:r186-1215"
    evidence=[rules_primal.evidence(sid)]
    out=[]
    start=len(state["rolls"])
    if not card or card.get("last_short_rest_at")!=state["minutes"] or card["status"]!="alive" or state["combat"].get("active"):
        out.append("角色可以在完成短休时花费生命骰。")
    else:
        available=[d for d,pool in card["hit_pool"].items() if pool["remaining"]]
        die=match[2] or (available[0] if len(available)==1 else None)
        if die in available:
            if card.get("rest_song",{}).get("minute")==state["minutes"]:
                evidence.append(rules_primal.evidence("phb:r54-88"))
            recovery.spend_hit_die(state,card,die,out)
            out.append(f"{card['name']}当前 HP {card['hp']}/{card['max_hp']}，剩余 {card['hit_dice']} 粒生命骰。")
        elif available:
            options="、".join(f"d{d}（剩余 {card['hit_pool'][d]['remaining']} 粒）" for d in available)
            out.append(f"{card['name']}可用的生命骰有 {options}。可以回复“用一粒 d{available[0]} 生命骰”。")
        else:out.append("角色的生命骰已用尽。")
    return {"sources":[],"state":state,"world":world,"plan":{},"outcomes":out,"rolls":state["rolls"][start:],"evidence":evidence,"fixed_reply":"\n".join(out)}


BUILD_FIRST = "主角卡尚未保存，冒险还没有开始。可以继续讨论角色设定，或打开「角色卡」，补齐选项后点击「创建角色（其余按手册推荐）」。主角建好后就可以独自出发。"


def waiting_for_hero(state, world):
    return {"sources": [], "plan": {}, "outcomes": [], "state": state, "world": world, "fixed_reply": BUILD_FIRST, "open_hero_builder": True}


def departure_before_creation(text,recent):
    line=text.strip()
    # A named destination may belong to a side quest the player just invented.
    journey=re.fullmatch(
        r"(?:那就|好[，,])?(?:我们?)?(?:现在|这就|决定|打算|要)?(?:独自|一个人|单独)?"
        r"(?:赶着(?:那辆|这辆)?(?:马车|货车)|驾着(?:马车|货车)|驾车|赶车|骑马|步行)?"
        r"(?:出发去|启程去|动身去|前往|赶往|向着)([^，,。！？!?；;]{1,36}?)(?:出发|启程|上路)?[。！!]*",line)
    if journey and not text_match.has_any(journey[1],_JOURNEY_EXCLUDES) and not journey[1].endswith(("吗","呢")):return True
    if re.fullmatch(
        r"(?:那(?:就)?|好[的啊]?[，,]?)?(?:我(?:们)?(?:是|想|要|决定)?|现在|直接|先)*"
        r"(?:一个人|独自|单独|自己)?(?:赶着马车|赶车|驾车|骑马|步行)?"
        r"(?:上路|出发|动身|启程|开始冒险|开始战役)(?:去|前往)?(?:凡达林|无冬城)?[吧了。！!\s]*",line
    ):return True
    # Older transcripts can end in a departure choice even with an empty hero slot.
    last=next((m["text"] for m in reversed(recent) if m.get("role")=="assistant"),"")
    last=last.rstrip()
    if not last.endswith(("？","?")):return False
    question=text_match.split_sentences(last.rstrip("？? "))[-1]
    # A departure mentioned only as the time of a build choice is not an offer to leave.
    def offers_departure(option):
        # A quoted motto or a question about the hero's past belongs to the sheet.
        option=text_match.strip_quotes(option)
        option=re.sub(r"(?:上路|出发|启程|动身)(?:之|以)?前","",option)
        for match in re.finditer(r"上路|出发|启程|动身",option):
            before,after=option[:match.start()],option[match.end():]
            if text_match.has_any(after,_DEPARTURE_BACKSTORY):continue
            clause_before=before.rsplit("，",1)[-1].rsplit(",",1)[-1]
            if text_match.has_any(clause_before,_DEPARTURE_DELAY):continue
            return True
        return False
    # Resolve a positional answer against the option the player actually chose.
    choice=re.fullmatch(r"(?:那就|那我选|我选|选)?(前者|后者|第一[个项]|第二[个项]|选项[一二]|[12１２])[吧。！!\s]*",line)
    if choice and question.count("还是")==1:
        options=question.split("还是")
        selected=options[int(choice[1] in ("后者","第二个","第二项","选项二","2","２"))]
        return offers_departure(selected)
    if not any(offers_departure(option) for option in question.split("还是")):return False
    return bool(re.fullmatch(r"(?:那就|那我|我选|我|就)?(?:一个人|独自|单独|自己|不带同伴|不用搭伴|不用了|可以|好的?|走吧)[吧了。！!\s]*",line))


def road_checkpoint(choice,state,world,request=None):
    ck=adventure_hooks.for_campaign(state).adventure_road.checkpoint(choice,state,world,request)
    entry=adventure_hooks.for_campaign(state).adventure_road.record(state)
    if not entry.get("active_ambush") or ck["plan"]["road_scene"]["location"]!=adventure_hooks.for_campaign(state).adventure_road.SITE:return ck
    key="三猪小径伏击"
    if key in state.get("concealed_threats",{}):return ck
    _,row=encounters.open_threat(state,{"key":key,"place":adventure_hooks.for_campaign(state).adventure_road.SITE,"owner":"伏击者","object":"马尸两侧的路肩灌木",
        "surface":"林缘的枝叶挨在一起。","sign":"你分辨出路旁灌木后潜伏的身影。","inference":"两侧灌木遮住了能同时封住弯道的射位。",
        "truth":"枝叶后面藏着持械的地精。","consequence":"失去掩护的伏击者冲了出来。","dc":adventure_hooks.for_campaign(state).adventure_road._stealth(state,entry)})
    row["road"]=True
    found=encounters.notice_concealed(state,row,"passive",ck["outcomes"])
    if found:
        entry["spotted_by"].append(state["party"]["hero"]["id"])
        ck["plan"]["road_scene"]["observations"]+="\n\n"+found
    return ck


def inspect_scene(text,state,world,turn,recent=()):
    here=world["location"]
    active={k:v for k,v in state.get("concealed_threats",{}).items() if v["place"]==here and not v.get("exposed")
            and (not v.get("road") or adventure_hooks.for_campaign(world).route_record(state).get("active_ambush"))}
    if not active:return None
    decision=narration.observe_intent(text,active)
    method=decision.get("method")
    if method not in ("perceive","insight","investigate","physical"):return None
    key=decision.get("key")
    if key not in active:return None
    row=active[key]
    out=[]
    clue=encounters.notice_concealed(state,row,method,out)
    if clue and row.get("road"):
        entry=adventure_hooks.for_campaign(state).adventure_road.record(state)
        hero_id=state["party"]["hero"]["id"]
        if hero_id not in entry["spotted_by"]:entry["spotted_by"].append(hero_id)
        if method=="physical":
            ck=adventure_hooks.for_campaign(state).adventure_road.checkpoint("approach",state,world)
            scene=ck["plan"]["road_scene"]
            facts=narration.public_scene(text,recent,here,row["owner"],{})
            facts["可见事实"]=clue+" "+scene["observations"]
            scene["observations"]=narration.resolve({},{},[],[],{},observation=facts)["observations"]
            return "initiative",ck
    line=clue or row["surface"]
    actors=[]
    if method=="physical":
        line+=" "+row["consequence"]
        actors=[{"name":row["owner"],"field":"变化","subject":"秘密暴露","fact":line,"source":"现场","cause":text}] if row["owner"]!="现场" else []
    memory={"kind":"clue","topic":row["place"],"text":line,"witness":line,"source":"现场","audience":"hero","anchor":"隐蔽现场·"+key}
    profile=world.get("people",{}).get(row["owner"],{}).get("interest",{})
    facts=narration.public_scene(text,recent,here,row["owner"],profile)
    facts["可见事实"]=line
    draft=narration.resolve({},{},out,[],{},observation=facts)
    draft.update(memories=[memory] if clue else [],npc_updates=actors)
    narration.remember(world,draft,0,turn)
    return "resolved",{"state":state,"world":world,"plan":{},"sources":[],"outcomes":out,"draft":draft}


def known_answer(text,state,world,recent,*,consult_book=True):
    """Recognize an existing sheet, witnessed roll or source-backed rules question."""
    from dm import feature_rules
    from dm import stonework_scene
    from engine import rules_contests
    from engine import rules_group_checks
    if check_request.intent(text)=="current" or rules_downtime.research.undertaking(text):return None
    barrier_query=re.fullmatch(r"(?:我(?:的|维持的|施放的))?(?:剑刃护壁|刃墙)(?:现在|目前)?(?:在哪里|在哪儿|还剩多久|还有多久|是什么形状|有多大|有多高|有多厚|还在吗)[？?。]?",text.strip())
    if barrier_query and (hero:=state["party"].get("hero")):
        if hero.get("concentration")!="剑刃护壁":
            reply="你目前没有维持剑刃护壁。"
        else:
            left=max(0,hero["concentration_until"]-state["minutes"])
            reply=f"你的剑刃护壁还可维持 {left:g} 分钟。"
            if wall:=hero.get("blade_barrier"):
                span=(f"环心在 {wall['point']}，直径 {wall['diameter']} 尺" if wall["shape"]=="环形墙"
                      else f"从 {wall['point']} 延伸到 {wall['end']}")
                reply+=f"{wall['shape']}位于{wall['place']}，{span}，高 {wall['height']} 尺、厚 {wall['thickness']} 尺。"
            else:reply+="这份存档没有记录墙的位置和尺寸。"
        return {"state":state,"world":world,"plan":{},"sources":[],"evidence":[],"outcomes":[],"fixed_reply":reply}
    dispatch=re.fullmatch(r"我在([^，,。？！!?]{1,48})派出(?:过)?的(?:动物)?信使(?:叫什么(?:名字)?|有哪些)[？?。]?",text.strip())
    if dispatch and (hero:=state["party"].get("hero")):
        place=world["location"] if dispatch[1] in ("这里","此地","当地") else dispatch[1]
        records=hero.get("animal_messengers",[]) or ([hero["last_animal_messenger"]] if hero.get("last_animal_messenger") else [])
        names=list(dict.fromkeys(row["name"] for row in records if row.get("origin")==place))
        reply=f"你在{place}派出过的动物信使有："+ "、".join(names)+"。" if names else f"你的施法记录中没有标注从{place}出发的动物信使。"
        return {"state":state,"world":world,"plan":{},"sources":[],"evidence":[],"outcomes":[],"fixed_reply":reply}
    passage_question=re.fullmatch(
        r"(?:这里的|眼前的|这条|那条)?(?:干涸的|曲折的)?(?:通道|水渠|渠道)(?:到底|大约)?"
        r"(?:(?P<width>有多宽|多宽|宽几尺|宽多少尺)|(?P<depth>有多深|多深|底部比地面低多少尺)|"
        r"(?P<height>(?:离开房间后|出房间后|在房间内|在房间里)?(?:的)?(?:天花板|净高)(?:有多高|多高|是多少|有几尺)))[？?。]?",text.strip())
    if consult_book and state["party"].get("hero") and passage_question:
        path=[part.strip() for part in re.split(r"[·/／]",world["location"])]
        place=path[-1]
        sites=adventure_hooks.for_campaign(world).passage_sites
        parents={"营房废墟":{"峭壁堡","克拉摩堡"},"冶炼洞窟":{"回声洞","回声洞穴","回声洞窟"}}
        anchor=(world.get("story") or [{}])[-1]
        anchored=(len(path)==1 and place in sites and world.get("route","主线")=="主线"
                  and anchor.get("location")==place and anchor.get("id") in
                  (sites[place][0],sites[place][0].rsplit(":",1)[0]))
        if place in sites and (anchored or len(path)>1 and path[-2] in parents[place]):
            source,quote=sites[place]
            extra_sources=[]
            reply=quote if place=="冶炼洞窟" else quote+"从眼前的描述还不能确定它有几尺宽。"
            if not passage_question["width"]:
                if place=="营房废墟":
                    reply=quote+"现场描述没有给出这个尺寸。"
                elif passage_question["depth"]:
                    quote=reply="通道底部比地面低5尺，进出无需进行属性检定。"
                else:
                    quote="通道离开这个房间后天花板只有5尺高。"
                    reply=quote
                    if not text_match.has_any(text,("离开房间后","出房间后")):
                        ceiling=library.read("campaign:L1978:1")
                        if not ceiling or "房间有20尺高的天花板" not in ceiling["text"]:return None
                        extra_sources.append(ceiling)
                        reply="按回声洞的通用尺寸，房间地面到顶是20尺。水渠凿在地板上，渠底比地面低5尺，按这两项尺寸推算，室内渠底到顶约25尺。"+quote
            entry=library.read(source)
            if entry and quote in entry["text"]:
                return {"sources":[entry,*extra_sources],"evidence":[],"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":reply}
    quick=handbook.sheet_answer_with_evidence(text,state)
    if quick and not state["party"].get("hero") and "同伴" not in text and quick[0].startswith("这张角色卡尚未建立"):
        return waiting_for_hero(state,world)
    fixed=(stonework_scene.recall(text,state,recent)
           or rules_contests.recall(text,state,lambda hero,left,right:persistence.saw_contest(world["epoch"],hero,left,right))
           or rules_group_checks.recall(text,state,lambda hero,verdict,line:persistence.saw_contest(world["epoch"],hero,verdict,line))
           or rules_downtime.sheet_answer(text,state)
           or quick or feature_rules.sheet_answer(text,state) or identity_facts.sheet_answer(text,state))
    if fixed is None and consult_book:fixed=handbook.local_facts(text,state)
    if fixed is None and consult_book and handbook.consultation(text) and not handbook.explicit_action(text):
        fixed=handbook.answer(text,state,recent)
    if fixed is not None:
        reply,evidence=fixed
        return {"sources":[],"evidence":evidence,"recall":"","state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":reply}


def carried_container(text,state,world):
    hero=state["party"].get("hero")
    if not hero or state["combat"].get("active"):
        return None
    match=re.fullmatch(r"(?:我(?:现在)?)?(打开|合上|关上)(?:我背包里的|背包里的|我的)?([^，。！？!?、]{1,32})[。！!]?",text.strip())
    if not match:
        return None
    action,name=match.groups()
    pack=hero.get("hand_packs",{}).get(name)
    if not pack or hero["inventory"].get(name)!=1 or not (
            pack.get("container") or "contents" in pack or rules_mage_hand.CONTAINER.search(name)):
        return None
    if pack.get("locked") is True:
        reply=f"{name}已上锁。"
    elif pack.get("armed") or ("trap_dc" in pack and pack.get("armed") is not False):
        return None
    elif action=="打开" and pack.get("locked") is not False and not pack.get("opened"):
        return None
    else:
        pack["opened"]=action=="打开"
        reply=f"你{action}了{name}。"
    return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],"fixed_reply":reply}


def preparation_request(text,state,world,*,overflow_only=False):
    match=re.fullmatch(r"(?:我(?:第一次)?准备(法师|圣武士|牧师|德鲁伊)法术[，,。])?(?:我)?(?:今天)?(?:想|要)?准备(.+?)[。！!]?",text.strip())
    if not match:return None
    card=state["party"].get("hero") or {}
    jobs=set(card.get("spellbooks",{})) & characters.PREPARED
    job=match[1] or (next(iter(jobs)) if len(jobs)==1 else None)
    if job not in jobs:return None
    view=rules_build.book_view(card,job)
    pool=characters.spells_for(view)
    legal_names=set(pool)|set(view["domain_spells"])
    legal_names.update(alias for alias,canonical in characters.SPELL_ALIAS.items() if canonical in legal_names)
    spell_pattern="|".join(re.escape(name) for name in sorted(legal_names,key=len,reverse=True))
    separator=r"\s*(?:[、，,]|以及|和|与)\s*"
    items=match[2].strip()
    token=re.compile(f"({spell_pattern})(?:{separator}(?=.)|$)")
    names=[]
    position=0
    while position<len(items):
        item=token.match(items,position)
        if not item:return None
        names.append(item[1])
        position=item.end()
    choices=dict.fromkeys(characters.SPELL_ALIAS.get(s,s) for s in names)
    selected=[s for s in choices if s not in view["domain_spells"]]
    if any(not pool.get(s) for s in selected):return None
    limit=rules_build.preparation_limit(view)
    if not limit:return None
    if len(selected)<=limit:
        if overflow_only or not selected or not (match[1] or "今天" in text):return None
        hit,proof=rules_build.preparation_source(card,{"class":job})
        op={"op":"prepare","class":job,"prepared":selected}
        try:
            outcomes=transactions.apply(state,[op],[hit],user_request=text)
        except ValueError as exc:
            if job=="法师" and "尚未收录" in str(exc):
                proof={**proof,"quote":hit["text"].split("例如",1)[0].strip()}
            return {"state":state,"world":world,"sources":[hit],"evidence":[proof],"plan":{},"outcomes":[],"fixed_reply":str(exc)}
        reply=" ".join(outcomes)+"今日自选："+"、".join(selected)+"。"
        return {"state":state,"world":world,"sources":[hit],"evidence":[proof],"plan":{"ops":[op]},"outcomes":outcomes,"fixed_reply":reply}
    hit,proof=rules_build.preparation_source(card,{"class":job})
    proof={**proof,"quote":hit["text"].split("例如",1)[0].strip()}
    automatic=[s for s in choices if s in view["domain_spells"]]
    extra="其中"+"、".join(automatic)+"属于始终准备法术，不占自选名额。" if automatic else ""
    reply=f"你的{job}每日自选上限是 {limit} 项，这份清单占 {len(selected)} 项。{extra}请从{'、'.join(selected)}中删去 {len(selected)-limit} 项，再开始准备。"
    return {"state":state,"world":world,"sources":[hit],"evidence":[proof],"plan":{},"outcomes":[],"fixed_reply":reply,
            "preparation_choices":{"class":job,"selected":selected,"limit":limit}}


def finish_preparation_trim(text,state,world,recent):
    match=re.fullmatch(r"(?:那就|那我|我)?(?:删掉|去掉|删去)([^，,。！!？?]{1,30})(?:[，,](?:其余|剩下)的?都准备)?[。！!]?",text.strip())
    if not match or len(recent)<2:return None
    while len(recent)>=4 and recent[-1]["text"].startswith("请从刚才列出的自选法术中选一项。"):
        recent=recent[:-2]
    prior=preparation_request(recent[-2]["text"],state,world,overflow_only=True)
    if not prior or recent[-1]["text"]!=prior["fixed_reply"]:return None
    choices=prior["preparation_choices"]
    if len(choices["selected"])!=choices["limit"]+1:return None
    selected=choices["selected"]
    pick=match[1].strip("「」《》")
    ordinal=re.fullmatch(r"第(\d{1,3}|[一二三四五六七八九十两]{1,3})(?:个|项)",pick)
    if pick in {"最后一个","最后一项"}:pick=selected[-1]
    elif ordinal:
        from engine.trade import _number
        position=_number(ordinal[1])
        pick=selected[position-1] if 1<=position<=len(selected) else None
    else:
        pick=characters.SPELL_ALIAS.get(pick,pick)
        from books.catalog import spell_details
        if pick not in selected and pick not in spell_details():return None
    if pick not in selected:
        prior["fixed_reply"]="请从刚才列出的自选法术中选一项。可删的是："+"、".join(selected)+"。"
        return prior
    op={"op":"prepare","class":choices["class"],"prepared":[s for s in selected if s!=pick]}
    try:
        outcomes=transactions.apply(state,[op],prior["sources"],user_request=text)
    except ValueError as exc:
        prior["fixed_reply"]=str(exc)
        return prior
    prior.update(plan={"ops":[op]},outcomes=outcomes,fixed_reply=" ".join(outcomes)+"今日自选："+"、".join(op["prepared"])+"。")
    return prior


def release_held_target(text,state,world,recent=()):
    match=re.fullmatch(r"(?:我(?:现在)?)?(?:松手|(?:松开|放开)([^，。！？!?]{1,32}))[。！!]?",text.strip())
    previous=next((m for m in reversed(recent) if m.get("role")=="assistant"),{})
    choices=previous.get("release_targets",[])
    if not match and not choices:return None
    held=[(key,card) for key,card in rules_effects.all_units(state).items()
          if any(fx["caster_id"]=="hero" for fx in rules_conditions.origins(card,"擒抱"))]
    named=match[1] if match else text.strip(" 。！!")
    invalid_selection=False
    if not match:
        if named in ("算了","不放了","取消"):
            return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],"fixed_reply":"你继续抓着对方。"}
        held=[entry for entry in held if entry[0] in choices]
    if choices and named and (ordinal:=re.fullmatch(r"(?:我选|选)?第?(\d{1,6}|[一二两三四五六七八九]|十[一二三四五六七八九]?)(?:个|号|位)?",named)):
        from engine.trade import _number
        index=_number(ordinal[1])-1
        current=dict(held)
        held=[(key,current[key]) for key in choices if key in current]
        if 0<=index<len(choices) and choices[index] in current:
            held=[(choices[index],current[choices[index]])]
        else:
            invalid_selection=True
        named=None
    if named not in (None,"他","她","它","对方","手","擒抱"):
        held=[entry for entry in held if entry[1]["name"]==named]
    if not held:return None
    if len(held)>1 or invalid_selection:
        options="、".join(f"{i}. {card['name']}" for i,(_,card) in enumerate(held,1))
        return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],
                "release_targets":[key for key,_ in held],"fixed_reply":
                ("这个编号没有对应的目标。" if invalid_selection else "")+f"你要放开谁？{options}。回复名字或编号即可。"}
    target,card=held[0]
    source=library.read("phb:p195-s8:1")
    reply=f"你松开了{card['name']}。"
    op={"op":"ruling","kind":"clear","target":target,"name":"擒抱","origin":"hero","reason":reply,"source":source["id"]}
    outcomes=transactions.apply(state,[op],[source],user_request=text)
    return {"state":state,"world":world,"sources":[source],"plan":{"ops":[op]},"outcomes":outcomes,"fixed_reply":reply,
            "evidence":[{"id":source["id"],"title":source["title"],"quote":"你也可以随时放开目标（不需要动作）"}]}


def ground_pickup(text,state,world,recent=()):
    if state["combat"].get("active") or not state["party"].get("hero"):return None
    last=next((m for m in reversed(recent) if m.get("role")=="assistant"),{})
    pending=last.get("pickup_quantity_item")
    if not pending:
        asked=re.fullmatch(r"你想拾取多少(.+?)？可以告诉我具体数量，或说「拾起所有的\1」。",last.get("text",""))
        pending=asked[1] if asked else None
    if pending and re.fullmatch(r"(?:算了|不捡了|不拾取了|取消)[。！!]?",text.strip()):
        return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],"fixed_reply":f"你把{pending}留在了原处。"}
    number=r"(?:\d{1,6}|[零一二两三四五六七八九十百千几]{1,12})"
    quantity_phrase=rf"(?:大约|大概|约)?{number}(?:(?:到|至|[-~～]){number})?"
    answer=re.fullmatch(rf"(?:那就|那我捡|改成)?({quantity_phrase}|全部|所有)(?:枚|件|支|根|个|颗|把)?(?:吧)?[。！!]?",text.strip()) if pending else None
    if answer:
        qty=answer[1]
        text="拾起"+("所有的" if qty in ("全部","所有") else qty+"个")+pending
    match=re.fullmatch(r"(?:我(?:现在)?)?(?:再)?(?:捡起|拾起|捡回|拾回)(?:脚边的?|地上的?|地面上的?)?"
                       rf"(剩下的|余下的|全部的?|所有的?)?(?:({quantity_phrase})(?:枚|件|支|根|个|颗|把))?"
                       r"([^，。！？!?、]{1,32})[。！!]?",text.strip())
    if not match:return None
    from engine.trade import _number
    item=match[3]
    if not any(row.get("item")==item and row.get("location")==world["location"] for row in state.get("ground_items",[])):return None
    count=match[2] or ""
    if count and (not re.fullmatch(number,count) or "几" in count or re.search(r"[一二两三四五六七八九]{2}",count)):
        return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],
                "pickup_quantity_item":item,"fixed_reply":f"你想拾取多少{item}？可以告诉我具体数量，或说「拾起所有的{item}」。"}
    candidate=copy.deepcopy(state)
    candidate["scene_location"]=world["location"]
    try:
        quantity=_number(match[2]) if match[2] else "all" if match[1] else 1
        rows=transactions.apply(candidate,[{"op":"pickup","item":item,"quantity":quantity}],user_request=text)
    except rules_conditions.PickupShortfall as exc:
        reply={"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],"fixed_reply":str(exc)}
        if exc.available:
            reply["pickup_quantity_item"]=item
            reply["fixed_reply"]+="你想拾取多少？"
        return reply
    except ValueError as exc:
        return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],"fixed_reply":str(exc)}
    inventory=candidate["party"]["hero"]["inventory"]
    reply=f"{rows[-1]}背包里现在有{item} × {inventory[item]}。"
    if item in library_trade.COINS:
        reply+=f"钱袋合计折合 {library_trade.balance(inventory)} 铜币。"
    return {"state":candidate,"world":world,"sources":[],"plan":{},"outcomes":rows,
            "fixed_reply":reply}


def fighter_activation(text,state,world):
    match=re.fullmatch(r"(?:我(?:现在|想)?|现在)?(?:用|使用|发动|启动)(?:一下|一次)?(?:战士的?)?"
                       r"(?:(回气)(?:恢复体力|恢复生命值)?|(动作如潮))[。！!]*",text.strip())
    if not state["party"].get("hero") or not match:
        return None
    name=match[1] or match[2]
    source=library.read({"回气":"phb:r72-604","动作如潮":"phb:r72-708"}[name])
    evidence={"id":source["id"],"title":source["title"],"quote":source["text"].strip()}
    candidate=copy.deepcopy(state)
    try:
        outcomes=transactions.apply(candidate,[{"op":"feature","actor":"hero","name":name}],[source],user_request=text)
    except ValueError as error:
        reply=str(error)
        outcomes=[]
    else:
        state=candidate
        hero=state["party"]["hero"]
        if name=="动作如潮":
            actions=initiative.turn_budget(state,"hero")["action"]
            reply=f"{hero['name']}发动动作如潮，本回合还有 {actions} 个动作。你想怎么用？"
        else:
            reply=f"{hero['name']}使用了回气，当前生命值为 {hero['hp']}/{hero['max_hp']}。"
    return {"state":state,"world":world,"sources":[source],"evidence":[evidence],"plan":{},"outcomes":outcomes,"fixed_reply":reply}


def creation_checkpoint(text,state,world,recent):
    from engine import rules_physique
    from builder import growth_drafts
    from dm import player_languages
    created=(ability_generation.checkpoint(text,state,world) or growth_drafts.checkpoint(text,state,world) or player_languages.checkpoint(text,state,world) or rules_physique.checkpoint(text,state,world) or
             quick_build.resume_background_item(text,state,world,recent) or quick_build.resume_patron_spell(text,state,world,recent) or quick_build.resume_subclass(text,state,world,recent) or quick_build.checkpoint(text,state,world))
    if created is None and quick_build.guidance_only(text):
        return quick_build.guided_checkpoint(text,state,world)
    return created

def difficulty_setting(text,state):
    from engine.encounter_difficulty import MODES, set_mode
    if not re.fullmatch(r"(?:请|帮我|把|将|战斗|难度|设置|调成|调为|换成|改成|改为|切换到|切回|切到|恢复|模式|\s)*(?:"+"|".join(MODES.values())+r")(?:模式|难度|吧|[。！!\s])*",text):
        return None
    for mode,label in MODES.items():
        if label in text:
            set_mode(state,mode)
            return f"本桌战斗难度已设为「{label}」。"


_END_TURN_EXPLICIT = re.compile(
    r"^(?:(?:好的?|行|嗯|那|那就)[，,\s]*)?"
    r"(?:我(?:这边|这(?:一下|一轮|回合)?)?)?"
    r"(?:结束(?:我的|本)?回合|回合结束|过(?:了|吧)?|跳过(?:本回合|回合)?|先这样|就这样(?:吧)?|打完了|出完手了|完事了|好了|没别的(?:动作|事)了|不动了|不行动了|交出回合|(?:让|轮到|交给|换)(?:下一位|他们|它们|对方|敌人)(?:吧|行动)?)"
    r"(?:[，,\s]*(?:让下一位|轮到下一位|下一位|该他们了?|轮到他们了?|该它们了?|轮到它们了?|该对方了?|轮到对方了?|接下来该谁了?|该谁了?|轮到谁了?|走吧|继续))?[。！!？?]*$"
)
_WHOSE_TURN_QUERY = re.compile(
    r"^(?:那|现在|目前)?(?:接下来)?(?:该谁(?:行动)?了?|轮到谁(?:行动)?了?|是不是该别人了?)[？?。！!]*$"
)
_STABLE_WAIT_RE = re.compile(
    r"^(?:(?:那|好|行|嗯)[，,\s]*)?"
    r"(?:我(?:就|先)?)?"
    r"(?:(?:彻底)?不动了[，,\s]*|放弃挣扎[，,\s]*|不再挣扎[，,\s]*|什么都不做[，,\s]*)?"
    r"(?:就这么|先|继续|安心|老实|静静)?(?:静躺等待苏醒|等待苏醒|跳过(?:等待|昏迷(?:时间)?)|"
    r"(?:静躺|躺着|趴着|熬着|挨着|等着|等待|昏睡|休息|撑着)(?:等(?:待|着|到)?(?:自己)?(?:苏醒|醒来|醒过来|自然醒|恢复)?|熬时间|过去)?|"
    r"(?:等|等到|一直等到)(?:自己)?(?:苏醒|醒来|醒过来|自然醒))(?:吧|了)?[。！!]*$"
)


def execute_end_turn(text, state, world, *, check_unused_action=False):
    """Commit the player's combat turn pass cleanly without requiring rules-book citations."""
    combat = state.get("combat") or {}
    if not combat.get("active") or not combat.get("order"):
        return None
    if combat["order"][combat.get("index", 0)] != "hero":
        return None
    budget = combat.get("budgets", {}).get("hero", {})
    if check_unused_action and budget.get("action", 0) > 0:
        return {
            "state": state, "world": world, "sources": [], "evidence": [], "plan": {}, "outcomes": [],
            "reply_options": ["结束回合", "先看看局势"],
            "fixed_reply": "现在正轮到你行动（你还可以出手攻击、施法或移动）。如果这轮不打算做别的，直接说「过」或「结束回合」就轮到其他人了。",
        }
    roll_start = len(state.get("rolls", []))
    candidate = copy.deepcopy(state)
    op = {"op": "turn"}
    try:
        outcomes = transactions.apply(candidate, [op], user_request=text)
    except ValueError:
        return None
    return {
        "state": candidate, "sources": [], "recall": "", "outcomes": outcomes,
        "rolls": candidate.get("rolls", [])[roll_start:],
        "plan": {"ops": [op], "guidance": "玩家结束了本回合，按已结算的先攻轮转和敌方/同伴行动自然演出接下来发生的事。"},
    }


def natural_end_turn(text, state, world):
    """Fast path for common turn-ending expressions; novel phrasings are caught semantically in retrieval."""
    combat = state.get("combat") or {}
    if not combat.get("active") or not combat.get("order"):
        return None
    if combat["order"][combat.get("index", 0)] != "hero":
        return None
    line = text.strip()
    if not line:
        return None
    explicit_end = bool(_END_TURN_EXPLICIT.fullmatch(line))
    whose_turn = bool(_WHOSE_TURN_QUERY.fullmatch(line))
    if not explicit_end and not whose_turn:
        return None
    return execute_end_turn(text, state, world, check_unused_action=whose_turn and not explicit_end)


def stable_recovery_wait(text, state, world):
    """Advance the PHB clock to natural 1d4-hour wake-up when a stable 0-HP hero chooses to wait out unconsciousness."""
    if (state.get("combat") or {}).get("active"):
        return None
    hero = (state.get("party") or {}).get("hero")
    if not hero or hero.get("status") != "stable" or hero.get("hp", 1) > 0:
        return None
    line = text.strip()
    if not line or not _STABLE_WAIT_RE.fullmatch(line):
        return None
    candidate = copy.deepcopy(state)
    cand_hero = candidate["party"]["hero"]
    now = candidate.get("minutes", 0)
    wakes_at = cand_hero.get("wakes_at")
    if not isinstance(wakes_at, (int, float)):
        from engine import rules_stabilizing
        rules_stabilizing.mark_stable(candidate, cand_hero)
        wakes_at = cand_hero["wakes_at"]
    delta = round(max(0.1, wakes_at - now + 0.01), 2)
    roll_start = len(candidate.get("rolls", []))
    outcomes = []
    initiative.clock(candidate, delta, outcomes)
    hours_txt = (f"约 {delta / 60:.1f}".rstrip("0").rstrip(".") + " 小时") if delta >= 60 else f"约 {max(1, int(round(delta)))} 分钟"
    hp_now = cand_hero.get("hp", 0)
    max_hp = cand_hero.get("max_hp", 1)
    if cand_hero.get("status") == "alive" and hp_now > 0:
        guidance = (
            f"主角在伤势稳定后静躺熬过了昏迷，时间流逝{hours_txt}（请严格按当前世界时间写新的天色与时辰）。"
            f"此刻主角终于悠悠转醒，恢复至 {hp_now}/{max_hp} 点生命（仍倒在地上、伤处隐痛虚弱）。"
            "请先简要交代昏迷期间周围的自然收尾（若先前还有敌人逗留，按其立场自然离去或留痕，不得凭空扣减未结算的背包物品），"
            "再描写主角醒来后的眼前景象，把接下来的选择交还玩家。"
        )
    else:
        guidance = f"时间流逝了{hours_txt}，按结算后的最新伤势与状态推进场景，不要重复上一轮句式。"
    return {
        "state": candidate, "sources": [], "recall": "", "outcomes": outcomes,
        "rolls": candidate.get("rolls", [])[roll_start:],
        "plan": {"ops": [{"op": "advance", "minutes": delta}], "intrinsic_time_only": True, "guidance": guidance},
    }
