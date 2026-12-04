"""PHB 123. Player language references, documented sources and ordinary speech."""
import re
from functools import lru_cache

import library

RULE="phb:r123-0"
STANDARD="phb:r123-324"
EXOTIC="phb:r123-578"
TRAIN="phb:r187-1617"
DIALECTS=("气族语","水族语","火族语","土族语")
SECRET={"盗贼黑话":"phb:r96-497","德鲁伊语":"phb:r66-111"}
TABLES=((STANDARD,"标准语言"),(EXOTIC,"特种语言"))
SCRIPTS=("通用语","矮人语","精灵语","天界语","龙语","炼狱语")
TONGUES="巧言术"
COMPREHEND="通晓语言"


@lru_cache(maxsize=2)
def _rows(stamp):
    """Read both tables from the validated PHB section, including the wrapped Deep Speech row."""
    import rules_build as build
    names="|".join(map(re.escape,build.LANGUAGES))
    rows={}
    for ref,group in TABLES:
        body=library.read(ref)["text"].split("〔",1)[-1].split("*深渊语",1)[0]
        matches=list(re.finditer(r"^("+names+r")\s+(?!Languages)",body,re.M))
        for idx,match in enumerate(matches):
            name=match[1];line=body[match.end():matches[idx+1].start() if idx+1<len(matches) else None]
            # The last Chinese language name is the script. Standard rows also print English names.
            script=re.search(r"("+"|".join(SCRIPTS)+r"|—)\s*(?:[A-Z][A-Za-z ]*)?\s*$",line)
            if not script:continue
            speakers=line[:script.start()].strip()
            speakers=re.sub(r"^[A-Z][a-z]+\s*","",speakers)
            speakers=re.sub(r"\s*[A-Za-z][A-Za-z ]*","",speakers).replace("\n","").strip()
            rows[name]={"name":name,"category":group,"speakers":speakers,"script":script[1],"ref":ref}
    return rows


def table():
    library.prepare()
    return _rows(library._ready)


def evidence(*refs):
    result=[]
    for ref in dict.fromkeys(refs):
        if not ref or not ref.startswith("phb:"):continue
        row=library.read(ref)
        if row:result.append({"id":ref,"title":row["title"],"quote":row["text"].split("\n",1)[-1][:440]})
    return result


def profile(card,racial=None):
    import identity_facts
    from knowledge_domain import BLESSING_REF
    known=card.get("languages") or []
    if racial is None:racial=identity_facts.racial_profile(card) if card.get("race") else {}
    racial=racial or {}
    grants={}
    def grant(languages,label,ref):
        for lang in languages:
            if lang in known and label not in [g["label"] for g in grants.get(lang,[])]:
                grants.setdefault(lang,[]).append({"label":label,"ref":ref})
    race=card.get("race","种族")
    grant(racial.get("native_languages",[]),race+"固定语言",(racial.get("language_source") or {}).get("id",RULE))
    chosen=card.get("creation_languages",{});parts=[]
    if chosen.get("racial_count"):parts.append(race)
    if chosen.get("background_count"):parts.append(card.get("background","")+"背景")
    if parts:grant(chosen.get("selected",[]),"、".join(parts)+"的建卡自选",RULE)
    grant((card.get("custom_background") or {}).get("languages",[]),"自订背景","phb:p125")
    picks=card.get("choices",{})
    grant(picks.get("知识祝福语言",[]),"知识祝福",BLESSING_REF)
    if "龙族血脉" in (card.get("subclass"),*card.get("subclasses",{}).values()):
        grant(["龙语"],"术士·巨龙先祖","phb:r102-1563")
    grant(picks.get("宿敌语言",[]),"游侠宿敌","phb:r91-0")
    grant(picks.get("专长·语言学家",{}).get("languages",[]),"语言学家专长","phb:r167-1128")
    for job,lang in (("德鲁伊","德鲁伊语"),("游荡者","盗贼黑话")):
        if card.get("class_levels",{}).get(job) or card.get("class")==job:grant([lang],job+"职业",SECRET[lang])
    completed=[n for n,row in card.get("downtime",{}).get("training",{}).items() if row.get("days",0)>=250]
    grant(completed,"完成语言训练",TRAIN)
    rows=table()
    return [{**rows.get(n,{"name":n,"category":"秘密语言" if n in SECRET else "角色记录","script":"","ref":SECRET.get(n,RULE)}),
             "grants":grants.get(n,[])} for n in known]


def family(name):return "原初语" if name in DIALECTS else name


def approved_linguist_languages(state,role,identity):
    ruling=state.get("linguist_ruling",{})
    return ruling.get("languages",[]) if role=="hero" and ruling.get("identity")==identity else []


def creation_ruling(text,state,world):
    request=re.search(r"请依据本战役设定裁定是否允许我用语言学家专长选择([^。！？\n]+)[。？]?$",text.strip())
    if not request:return
    names=request[1].split("、")
    rows=table()
    if not all(rows.get(n,{}).get("ref")==EXOTIC for n in names):return
    import deepseek
    proof=evidence(RULE,EXOTIC,"phb:r167-1128")
    ruling=deepseek.ask("你是本次战役的DM，玩家正在建卡。依据所附手册和玩家给出的背景，对请求的特种语言作出明确裁定。"
                        "可准许、拒绝或提出一个必要的问题。说明这是本团裁定，避免杜撰战役事实、私密剧情或已发生的事件。"
                        "只返回JSON对象，approved为此次明确准许的请求语言名称数组，拒绝或需要澄清的语言不列入。reply是与approved一致的简短中文答复。角色尚在讨论阶段。",
                        {"玩家建卡请求":text,"请求语言":names,"当前地点":world["location"],"手册":proof},
                        stage="建卡语言裁定",temperature=0.2,max_tokens=320)
    reply=ruling.get("reply")
    if not isinstance(reply,str) or not reply.strip():raise deepseek.ModelError("未收到语言裁定，请重试。")
    approved=ruling.get("approved")
    if not isinstance(approved,list) or not all(isinstance(n,str) and n in names for n in approved):
        raise deepseek.ModelError("未收到明确的语言许可清单，请重试。")
    owner=re.search(r"我想为主角建卡。名字选([^。]+)。种族选([^。]+)。职业选([^。]+)。背景选([^。]+)。",text)
    if owner and not state["party"].get("hero"):
        identity=dict(zip(("name","race","class","background"),owner.groups()))
        previous=state.get("linguist_ruling",{})
        prior=previous.get("languages",[]) if previous.get("identity")==identity else []
        state["linguist_ruling"]={"identity":identity,"languages":sorted(set(prior).difference(names).union(approved))}
    return {"state":state,"world":world,"plan":{},"sources":[],"outcomes":[],"evidence":proof,"fixed_reply":reply.strip()}


def sheet_answer(text,state):
    raw=re.sub(r"^(?:查(?:一下)?规则|查书|请问)[：:,，\s]*","",text.strip()).strip("。？！!? ")
    mark=re.fullmatch(r"(我|主角|同伴)(?:能不能|能|可以)(?:自动)?(?:发现|注意到|看懂|读懂)德鲁伊语(?:留下的|写的|的)?(?:暗记|暗号|秘密留言|隐藏信息)(?:吗)?",raw)
    if mark:
        card=state.get("party",{}).get("companion" if mark[1]=="同伴" else "hero")
        if not card:reply="这个角色位置还没有角色卡。"
        elif "德鲁伊语" in card.get("languages",[]):
            reply=f"{card['name']}懂德鲁伊语。如果现场有用它留下的隐藏信息，你会自动注意到，也能读懂。"
        else:
            reply=f"{card['name']}尚未掌握德鲁伊语。如果现场有这样的暗记，成功通过 DC 15 感知（察觉）检定可以发现它的存在；读懂内容仍需要适用的魔法。"
        return reply,evidence(SECRET["德鲁伊语"])
    if re.fullmatch(r"(?:我)?(?:用|靠|施放)?通晓语言(?:能不能|能|可以)(?:听懂|看懂|读懂|理解|破译)盗贼黑话(?:里|中)?(?:的)?(?:隐藏信息|暗号|暗语|意思)?(?:吗)?",raw):
        return ("通晓语言让你听懂对话的字面意思。要领会夹在闲谈里的隐藏信息，听者还须懂盗贼黑话；传递这类信息需要普通直说的四倍时间。"
                "盗贼留下的秘密标识也需要另行辨读。"),evidence("phb:r224-702",SECRET["盗贼黑话"])
    if raw in {"有哪些标准语言","标准语言有哪些","标准语言表","有哪些特种语言","特种语言有哪些","特殊语言有哪些",
               "特种语言表","语言表","标准语言和特种语言有哪些","有哪些语言","手册的语言表","可以选哪些语言"}:
        refs=[RULE];lines=[]
        for ref,category in TABLES:
            if ("标准" in raw and "特种" not in raw and ref==EXOTIC) or (("特种" in raw or "特殊" in raw) and "标准" not in raw and ref==STANDARD):continue
            rows=[r for r in table().values() if r["ref"]==ref]
            lines.append(category+"（口语／所用文字）\n"+"、".join(r["name"]+"／"+("无" if r["script"]=="—" else r["script"]) for r in rows));refs.append(ref)
        lines.append("种族和背景决定语言名额。普通自选可选标准语言或战役常用语言；选择特种或秘密语言需取得 DM 准许。")
        return "\n\n".join(lines),evidence(*refs)
    if raw in {"原初语有哪些方言","原初语的方言有哪些","原初语方言互通吗","原初语方言能交流吗"} or any(a in raw for a in DIALECTS) and re.fullmatch(
        r"(?:气族语|水族语|火族语|土族语|原初语)(?:和|与|跟)(?:气族语|水族语|火族语|土族语|原初语)(?:能互通吗|能交流吗|可以交流吗|互通吗)",raw):
        return "原初语的四种方言是"+"、".join(DIALECTS)+"。说同一语种不同方言的生物可以交流。",evidence(RULE)
    detail=re.fullmatch(r"(.{1,8}?)(?:用什么文字|用哪种文字|的文字是什么|是什么语言|是标准语言还是特种语言|是标准语言吗|是特种语言吗)",raw)
    if detail and (row:=table().get(detail[1])):
        return f"{row['name']}属于{row['category']}，典型使用者为{row['speakers']}，"+("表中没有列文字。" if row["script"]=="—" else f"使用{row['script']}文字。"),evidence(row["ref"])
    form=re.fullmatch(r"(我|主角|同伴)(?:现在|目前)?(?:都)?(?:会说|会|懂|掌握|掌握了|学会了|能说|有哪些|的)(?:哪些语言|什么语言|语言(?:有哪些|和来源|来源)?|哪几门语言)",raw)
    status=re.fullmatch(r"(我|主角|同伴)(?:已经|现在)?(?:会|懂|能说)(.{1,8}?)吗",raw)
    names=set(table())|set(DIALECTS)|set(SECRET)
    if not form and not (status and status[2] in names):return None
    card=state.get("party",{}).get("companion" if (form or status)[1]=="同伴" else "hero")
    if not card:return "这个角色位置还没有角色卡。",evidence(RULE)
    rows=profile(card)
    if status:
        lang=status[2]
        row=next((r for r in rows if family(lang)==family(r["name"])),None)
        yes=row is not None
        return (card["name"]+("现在可以用" if yes else "的卡上尚未登记能使用的")+lang+"。"+
                ("同属原初语的方言可以互通。" if lang in DIALECTS else "")),evidence(RULE,*([row["ref"]]+[g["ref"] for g in row["grants"]] if row else []))
    return card["name"]+"当前登记的语言\n"+"\n".join(
        "• "+r["name"]+" · "+("、".join(x["label"] for x in r["grants"]) or "来源未记载") for r in rows),evidence(RULE,*[g["ref"] for r in rows for g in r["grants"]])

def voice_line(card):
    """Use the actual indexed block; an open-ended NPC language list stays unspecified."""
    from rules_thoughts import printed
    raw=printed(card.get("source",""))
    match=re.search(r"\*\*语言\*\*[：:]?\s*([^\r\n]+)",raw)
    if not match:return None
    line=match[1].strip()
    # Do not appropriate a small beast's separate racial or spell-mediated channels.
    if "野兽" in "\n".join(raw.splitlines()[:7]):return None
    vocab=set(table())|set(DIALECTS)|set(SECRET)
    vocabulary=sorted(vocab,key=len,reverse=True)
    cannot_speak=bool(re.search(r"不能说话|无法说话|不能讲话|不会说话|无法开口",line))
    understood={n for n in vocabulary if n in line}
    simple=not re.sub("|".join(map(re.escape,vocabulary))+r"|[\s,，、。.;；—–－-]","",line)
    return {"known":understood,"complete":simple,"no_voice":cannot_speak,
            "unknown_language":not simple and not understood,"telepathy":"心灵感应" in line}


def named_speech(text,targets):
    lang="|".join(sorted([*table(),*DIALECTS,*SECRET],key=len,reverse=True))
    line=text.strip().strip("。！! ")
    prefix=r"(?P<who>我|主角|同伴)(?:想|要|尝试|试着)?(?:开口)?"
    # Anchor only the direct act of speaking, leaving a simultaneous action with the DM.
    to=r"(?:向|对|跟|和)(?P<target>[\u3400-\u9fff·]{1,24}?)(?:开口|轻声)?"
    expressions=[prefix+r"(?:用|以)(?P<lang>"+lang+")"+to+r"(?P<verb>问路|打招呼|交谈|问好|说话|说|询问|问|喊)",
                  prefix+to+r"(?:用|以)(?P<lang>"+lang+r")(?P<verb>问路|打招呼|交谈|问好|说话|说|询问|问|喊)",
                  prefix+r"(?:用|以)(?P<lang>"+lang+r")(?P<verb>询问|问|告诉)(?P<target>[\u3400-\u9fff·]{1,24})(?=[：:「“]|$)"]
    if targets:
        dest="(?P<target>"+"|".join(map(re.escape,sorted(targets,key=len,reverse=True)))+")"
        expressions.insert(0,prefix+r"(?:用|以)(?P<lang>"+lang+r")(?P<verb>询问|问|告诉)"+dest)
        expressions.extend((prefix+r"(?:向|对|跟|和)"+dest+r"(?P<verb>问路|打招呼|交谈|问好|说话|说|询问|问|喊)",prefix+r"(?P<verb>询问|问|告诉)"+dest+r"(?=[：:「“]|$)"))
    for regex in expressions:
        m=re.match(regex,line)
        if m:
            rest=line[m.end():].strip()
            simple=not rest or bool(re.fullmatch(r"[：:,，]?[「“\"].{0,200}[」”\"]",rest)) or bool(re.fullmatch(r"[：:].{1,160}",rest) and not re.search(r"然后|随后|同时|顺便|再去",rest))
            if m["verb"] in {"问","询问"} and re.fullmatch(r"[\u3400-\u9fff]{1,45}(?:吗|哪里|哪儿|在哪|何处|怎么走|了没)[？?]?",rest):simple=True
            return ("companion" if m["who"]=="同伴" else "hero",m.groupdict().get("lang"),m["target"],simple)
    return None


def speech(text,state,world):
    import rules
    if not re.search(r"说|问|交谈|告诉|喊|招呼",text):return None
    place=world.get("location")
    visible={k:c for k,c in state.get("enemies",{}).items() if place and c.get("name") and c.get("status")=="alive"
             and not (c.get("concealed") or c.get("hidden")) and c.get("location")==place}
    parsed=named_speech(text,[c["name"] for c in visible.values()])
    if not parsed:return None
    actor,lang,name,simple=parsed;card=state.get("party",{}).get(actor)
    if not card or card.get("status")!="alive":return None
    if rules.forms.active(card):return None
    actor_known=set(card.get("languages",[]))
    result={"speaker":card["name"],"requested":lang,"simple":simple,"target":name}
    if lang and family(lang) not in {family(n) for n in actor_known}:
        result["block"]=card["name"]+"的角色卡没有登记能说"+lang+"。"
        if rules.exploration_magic.active(state,actor,COMPREHEND):result["block"]+="通晓语言能听懂字义，不能用它说这门语言。"
        elif rules.exploration_magic.active(state,actor,TONGUES):result["block"]+="巧言术让听者理解你的话；你可以改用自己会说的语言。"
        result["ref"]="phb:r224-702" if rules.exploration_magic.active(state,actor,COMPREHEND) else RULE
        return result
    # Secret codes are not automatically expressive spoken languages.
    if lang=="盗贼黑话":return {**result,"guidance":"隐藏信息只有懂盗贼黑话的听者能理解，传递需直接交流的四倍时长。通晓语言只能理解话语字面意思。","ref":SECRET[lang]}
    if card.get("travel_separated") or card.get("travel_location") not in (None,"",place):return result
    nearby=[(k,c) for k,c in visible.items() if c["name"]==name]
    if len(nearby)!=1:return {**result,"guidance":"当前没有能确定对方语言的在场资料。依此人当场表现或既有交谈证据裁定；种族典型用语不能证明某个 NPC 掌握。"}
    key,target=nearby[0];info=voice_line(target)
    if not info:return result
    result["guidance"]="生命体可获得的话语只来自实际听到的内容。即便听懂，也要另行判断是否知道答案、是否愿意回答。"
    sight=rules.conditions.all_names
    def hears(src,dst,dest):
        return rules.silence.sound_reaches(state,src,dst) and not bool(sight(dest)&{"耳聋","失聪","昏迷","石化"})
    if not hears(actor,key,target):
        result["spoken"]=False;result["guidance"]+="声音到不了对方，不能据此形成对话或承诺。"
    else:
        speak=rules.exploration_magic.active(state,actor,TONGUES)
        receive=any(rules.exploration_magic.active(state,key,spell) for spell in (TONGUES,COMPREHEND))
        has_language=bool(info["known"])
        options={family(n) for n in ([lang] if lang else actor_known-{"盗贼黑话"})}
        common=bool(options&{family(n) for n in info["known"]})
        result["spoken"]=True if common or receive or speak and has_language else False if info["complete"] else None
        if not lang and len(options)>1 and common and not (receive or speak):
            result["spoken"]=None
            result["guidance"]+="玩家尚未指定语言。若未听过对方开口，先让玩家尝试，不能替玩家从幕后资料猜中语言。"
    if not hears(key,actor,card) or info["no_voice"]:result["answer"]=False
    elif info["known"]:
        plain={family(n) for n in actor_known-{"盗贼黑话"}}&{family(n) for n in info["known"]}
        receives=any(rules.exploration_magic.active(state,actor,spell) for spell in (TONGUES,COMPREHEND))
        result["answer"]=bool(plain or receives or rules.exploration_magic.active(state,key,TONGUES))
    else:result["answer"]=False if info["complete"] else None
    if info["telepathy"]:result["guidance"]+="心灵感应是独立渠道，按条文的距离、发起者与语言条件另行裁定。"
    elif result["spoken"] is False and simple:
        result["block"]="你试着"+("用"+lang if lang else "")+"向"+name+"开口，这句话没有建立可交流的口语渠道。你可以换一种说法，或用手势示意。"
        if rules.exploration_magic.active(state,actor,COMPREHEND):result["block"]+="通晓语言仍允许你听懂对方主动说出的话。"
        result["ref"]=RULE
    return result


def druidic_mark(text):
    return "德鲁伊语" in text and bool(re.search(r"暗记|暗号|留言|隐藏.{0,3}信息|标记",text))


def cite_mark(rows,outcomes,plan,sources):
    rolled=any(row.get("druidic_mark") and not row.get("hidden") for row in rows)
    automatic=any(op.get("op")=="check" and op.get("druidic_mark") is True and not op.get("hidden") for op in plan.get("ops",[])) and any(
        line.endswith("懂得德鲁伊语，自动注意到暗记。") for line in outcomes)
    if not (rolled or automatic):return
    ref=SECRET["德鲁伊语"]
    if not any(hit["id"]==ref for hit in sources):sources.append(library.read(ref))
    if ref not in plan.setdefault("citations",[]):plan["citations"].append(ref)
    if not any(hit["id"]==ref for hit in plan.setdefault("verified",[])):plan["verified"].extend(evidence(ref))


def context(ctx,state,world):
    text=ctx["输入"]
    if druidic_mark(text):
        ctx["德鲁伊语暗记规则"]={"条文":evidence(SECRET["德鲁伊语"])[0],
                              "现场裁定":"先核对是否确有留言以及观察者是否能查看载体。已存在时用 check,druidic_mark:true，由引擎按语言处理自动发现或 DC15 察觉。不懂者成功也只发现暗记，见闻和日志只记录实际得知的信息。"}
    if not re.search(r"说|问|开口|交谈|转告|翻译|喊|谈判|商量|打招呼",text):return
    result=speech(text,state,world)
    if result:
        ctx["口语交流边界"]={**result,"判读":"spoken 表示所选语言能否传给听者，answer 表示是否有能听懂的口头答复渠道。未知项需依互动查明。保留其它行动。幕后生物数据不向玩家引用。"}
    else:
        ctx["口语交流边界"]={"判读":"按人物已证实的语言、既往亲历交流、活跃的沟通魔法与听觉条件演出。普通话语不自动跨语言；未知 NPC 可以先试探，不能仅凭种族目录推定每个个体的语言。提示、手势与笔谈按场景分别裁定。"}


def cant_practice(text,state,world):
    import rules
    from rules_mobility import number
    m=re.fullmatch(r"我(?:和|跟|与)同伴(?:一起)?(?:练习|演练)(?:用)?盗贼黑话(?:传话|交流)?[，,。 ]+(?:这段话)?(?:普通话|正常|直接)(?:说|交流)(?:只)?(?:要|需|需要)([1-9]\d?|[一二两三四五六七八九]|[一二三四五六七八九]?十[一二三四五六七八九]?)分钟[。！!]?",text.strip())
    if not m or state["combat"].get("active"):return None
    cards=[state["party"].get(k) for k in ("hero","companion")]
    if not all(cards):return None
    if any(c.get("travel_separated") or c.get("travel_location") not in (None,"",world["location"]) or
           rules.forms.active(c) or not rules.feat_support.awake(c) or rules.conditions.all_names(c)&{"耳聋","失聪","石化"} for c in cards):return None
    if not rules.silence.sound_reaches(state,"hero","companion"):return None
    if any("盗贼黑话" not in c.get("languages",[]) for c in cards):
        reply="双方都要懂盗贼黑话才能互相领会隐藏信息。这次练习还未开始。"
    else:
        base=number(m[1])
        elapsed=4*base
        out=[]
        rules.clock(state,elapsed,out)
        world["elapsed"]+=elapsed
        reply=f"你和同伴用盗贼黑话练习传话。普通直说需要 {base} 分钟，这段黑话用了 {elapsed} 分钟。"
        if out:reply+="\n"+"\n".join(out)
    return {"state":state,"world":world,"sources":[],"recall":"","plan":{},"outcomes":[],
            "fixed_reply":reply,"evidence":evidence(SECRET["盗贼黑话"])}


def checkpoint(text,state,world):
    if len(text)>350 or not re.search(r"语|黑话|说|问|交谈|告诉|喊|招呼",text):return None
    if "盗贼黑话" in text and (practice:=cant_practice(text,state,world)):return practice
    answer=sheet_answer(text,state)
    if not answer:
        named="|".join(sorted([*table(),*SECRET,*DIALECTS],key=len,reverse=True))
        claim=re.fullmatch(r"(我|主角|同伴)(?:现在|本来|一直|已经|直接|从现在起)?(?:就)?(?:掌握了|会说|会|学会了?|掌握)("+named+r")(?:[，,](?:请)?(?:把它|把这门语言)?(?:加到|写入|记入|记在|加入)(?:我的|角色)?(?:角色卡|人物卡|卡上)(?:里|上)?)?[。！!]?",text.strip())
        if claim and (card:=state.get("party",{}).get("companion" if claim[1]=="同伴" else "hero")):
            known=family(claim[2]) in {family(n) for n in card.get("languages",[])}
            reply=card["name"]+("的卡上已登记能使用"+claim[2]+"。" if known else "当前没有掌握"+claim[2]+"的记录。可以寻找愿意教授这门语言的导师，安排训练。")
            if not known and card.get("subclasses",{}).get("牧师")=="知识领域" and not card.get("choices",{}).get("知识祝福语言"):
                reply+="这张卡的知识祝福仍可补选两门语言。"
            answer=reply,evidence(RULE,TRAIN)
    if not answer and (info:=speech(text,state,world)) and info.get("block") and info["simple"]:
        answer=info["block"],evidence(info.get("ref",RULE))
    if not answer:return None
    reply,refs=answer
    return {"state":state,"world":world,"sources":[],"recall":"","plan":{},"outcomes":[],"fixed_reply":reply,"evidence":refs}


def validate(draft,ctx):
    limits=ctx.get("口语交流边界",{})
    if not limits.get("simple") or limits.get("answer") is not False:return
    target=re.escape(limits["target"])
    phrasing=target+r"[^，。！？\n]{0,9}(?:开口说道|口头回答|用.{1,6}语回答|清楚地回答|回答说|答道|说道)[：:，,]?\s*[「“\"]"
    lines=[draft.get("observations",""),*[m.get("text","") for m in draft.get("memories",[]) if isinstance(m,dict)]]
    if any(re.search(phrasing,line) for line in lines):
        raise ValueError("当前没有角色能够听懂的口头答复渠道。依听觉、口语和有效法术表达可观察的反应。")
