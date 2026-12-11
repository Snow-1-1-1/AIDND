"""Consult the current character's witnessed campaign history without advancing play."""
import re

from dm import text_match
from view import player_journal


RECALL_TERMS=("回想","回忆","回顾","想起","翻看日志","翻看笔记","翻看我的日志","翻看我的笔记","翻看冒险日志","翻看冒险笔记","翻看之前的日志","翻看之前的笔记","查看日志","查看笔记","查看我的日志","查看我的笔记","查看冒险日志","查看冒险笔记","查看之前的日志","查看之前的笔记")
RECALL=re.compile("|".join(map(re.escape,sorted(RECALL_TERMS,key=len,reverse=True))))
QUEST_TERMS=("委托","托付","差事","护送","受托","交付","报酬","雇主","交货","货车","定金","赏金")
TERMS_VOCAB=("约定","约好","相认","认出","口令","暗号","接头","挑句话")
VISIT_TERMS=("拜访","那位","那人","那次交谈","那间","那家","刚才谈","刚才聊","刚才说","跟他","跟她","刚认识","最近一次见面")
PERSON_TERMS=("称呼","人名","名字","叫什么","是谁","怎么叫")
KNOWN_TERMS=("能力","技能","宗教","历史检定","奥秘检定","自然检定","知识检定","能否辨认","知识储备","失忆","恢复记忆","记忆法术","教义","古代传说")
_BOOK_EXCLUDES=("查书","规则书","玩家手册","地下城主指南")
_OTHER_RECALL_ACTORS=("同伴","队友","路人","老板","店主","手艺人","她","他")
_SEQ_JOINERS=("顺便","接着","随后","随即","并且","同时","然后")
_PAST_CUES=("当时","后来","那时","发生了什么","说了什么","是谁","怎么说","做了什么")
_CLAUSE_PAST_HEADS=("当时","那时","之前","当初","原本","原来","过去","曾经")
_RECALL_META_TERMS=("口令","暗号","名字","约定","报酬","当时","当初","那时","之前","原来","上回","以前","先前","曾经","当年","刚才","回头再说","后来","什么","谁","哪","多少","为何","怎么","了吗","过吗","的话","说过","没透露","不清楚","若","如果","照实","照说","只看记录","先别推进","不要往前演","只查日志")
_RECOG_TERMS=("认出","辨认","认得","识别","刻的是谁","画的是谁")
_IDENTIFIED_TERMS=("认出","辨认","认得","名字","名叫","英雄","没能对上","说不清")
_INTRO_CUES=("叫我","自称","人称","名叫","我叫","名字也是我的")
_SELF_SUBJ_TERMS=("刚才","上次","当时","以前","我们","他们","店主","对方")
_UNFINISHED_Q=("未完成","没完成","还要","还剩","交付了吗","完成了吗")
_DELIVERED_TERMS=("已经交货","已交付","收下了补给","报酬已到账","已结清","交货","支付了报酬")
PRESENT=re.compile(r"(?:也|现在|当场|自己|亲自|马上|立即|立刻|就|仍然|先|顺便|准备|开始|要|想要|想|试着|试试|尝试|打算|决定){0,3}(?:去|出发|动身|走|返回|回到|回车旁|向.{0,8}(?:打听|喊|核实|问|说)|拜访|核实|询问|问|告诉|交给|递给|给|付款|支付|攻击|拿|买|施放|施展|翻找|翻开|打开|搜|检查|察看|查看|调查|握|驱|驾|动手|掷|找|靠近|跟上|跟踪|进去|进入|退出|记下|记录|登记|留下|扔|冲|推|敲|开口|喊|说|站起|坐下|等候|等待)")
NEXT=re.compile(r"(?:然后|接着|之后|此后|随即|随后|顺便|同时还要|同时我|一边.{0,30}一边|并且|并|再)(?:我|我们)?"+PRESENT.pattern)
CLAUSE_ACT=re.compile(r"(?:^|[，,；;。！？!?：:\n])\s*(?:请替我|请帮我|让(?:同伴|队友)|咱们|我们|我|现在|先)?"+PRESENT.pattern)
IGNORED=(r"(?:告诉我|给我|说清楚|说一下|重复一下)(?:当时|那时|之前|到底)?(?:什么|说过|看到|听到)?",
         r"(?:我|我们)?(?:自己|稍后|之后|再)?(?:会)?(?:来)?决定(?:什么时候|要不要|是否|何时).{0,9}(?:走|去|出发|动身)",
         r"(?:我|我们)?(?:先|现在|眼下|目前)?(?:尚未|还没|没有|不要|不必|暂不|先不|不)(?:要|用)?(?:去|给|回到|回|出发|动身|行动|推进|离开|移动|做).{0,9}(?=[，,。；;？?！!]|$)",
         r"(?:我|我们)?(?:还在|仍在|留在)(?:原地|这里|此地|屋内|车旁)")


ROLE_GROUPS=("铺主 店主 掌柜 老板","工匠 匠人 手艺人","守卫 卫兵","商人 商贩","顾客 客人")
ROLE_WORDS="|".join(word for group in ROLE_GROUPS for word in group.split())
RECENT_NAME=re.compile(r"(?:刚才|上次|之前)(?:我|我们)?(?:在(?P<place>[^，。！？?]{1,18}?))?(?:见到|见过|遇见|碰到|拜访过)的(?:那位|那个)?(?P<role>"+ROLE_WORDS+r")(?:叫(?:什么|啥)(?:名字)?|怎么称呼)[？?。]?")
INTRO_SPEECH=re.compile(r"(?P<role>"+ROLE_WORDS+r")(?:说(?:道)?|答道|回答|自我介绍(?:道)?)?[：:]?\s*“[^”]*(?:叫我|我叫|我名叫|我的名字是)[^”]*”")


OBSERVATION_QUESTION=re.compile(
    r"(?:刚才|上次|之前|先前|当时)(?:我|我们)?(?:在)?[一-鿿·]{0,20}?(?:看到|看见|见到|观察到|发现)的"
    r"[^，。；！？?！]{1,24}?(?:是什么形状|是什么颜色|朝哪边|指向哪里|在哪里|在哪一侧|是什么样子|还有什么细节)[？?]?"
)
RECENT_RECOGNITION=re.compile(r"(?:刚才|上次|之前)(?:我|我们)?(?:认出|辨认出)(?:来)?的(?:是|那位是)(?:谁|哪位英雄)[？?。]?")
DEPICTED_PERSON=re.compile(
    r"(?:刚才|上次|之前|先前)(?:我(?:们)?(?:见过|看过|辨认过)的)?(?:在)?"
    r"(?:(?P<place>[一-鿿·]{1,16}?)(?:上|里|中)?的)?(?:那幅|那座|那张|这幅|这座)?"
    r"(?P<object>雕像|画像|肖像|壁画)(?:上|中|里)?(?:刻|画|描绘)的(?:人)?是(?:谁|哪位英雄)[？?。]?"
)


def wants(text):
    # Retelling someone's quoted instruction never executes it. Current action
    # clauses on either side of that quotation are still the player's choice.
    q=text_match.strip_quotes(text.strip(),"引语")
    if RECENT_RECOGNITION.fullmatch(q) or DEPICTED_PERSON.fullmatch(q) or RECENT_NAME.fullmatch(q) or (OBSERVATION_QUESTION.fullmatch(q) and not NEXT.search(q)):
        return True
    hit=RECALL.search(q)
    if not hit or text_match.has_any(q,KNOWN_TERMS):return False
    if not re.search(r"(?:^|[。！？，,；;：:\n])\s*(?:DM[，, ]*)?(?:我(?:们)?|请(?:帮我|让我)?|现在|只|先|想|要|再|只想|先想|仔细|静静|独自|试着|想要|在心里|只在心里|在脑海里){0,4}(?:"+RECALL.pattern+")",q):return False
    if text_match.has_any(q,("问","询问","请求","请","让","叫")) and text_match.has_any(q,_OTHER_RECALL_ACTORS) and any(q.find(a)<hit.start() for a in _OTHER_RECALL_ACTORS if a in q):
        if any(q.find(v)<q.find(a)<hit.start() for v in ("问","询问","请求","请","让","叫") if v in q for a in _OTHER_RECALL_ACTORS if a in q):
            return False
    if text_match.has_any(q,_BOOK_EXCLUDES):return False
    sequence=re.sub(r"后(?:来)?(?:我|他|她)?(?:去|给|问|拿|买|付|送到)(?:了|过)?(?:谁|哪[里家处个]|几[个枚次]|多少|什么)", "",q[hit.end():])
    if re.search(r"(?:完.{0,18}(?:就|便|再)|(?<!以)后(?:便|就|我)?|便|接下来|接着|随即)(?:把|将|我|自己|由我|并|就|再|立刻|随即)*(?:"+PRESENT.pattern+r"|.{0,12}(?:敲门|递给|交给|放下|拿起|打开|扶起|敲响))",sequence):return False
    cleaned=q
    for expr in IGNORED:cleaned=re.sub(expr,"",cleaned)
    # Questions about what was said, done, or promised are scoped to the past.
    for p in text_match.split_sentences(cleaned):
        if NEXT.search(p):return False
        for clause in re.split(r"[,，:：]",p):
            clause=clause.strip()
            if not clause:continue
            if text_match.has_any(clause,_SEQ_JOINERS) and not text_match.has_any(clause,_PAST_CUES):return False
            if CLAUSE_ACT.search(clause):
                stripped=clause.removeprefix("我们").removeprefix("我")
                if text_match.starts_with_any(stripped,_CLAUSE_PAST_HEADS) or (text_match.has_any(clause,("去过","去了","给过","给了","问过","问了","买过","买了","拿过","拿了","付过","付了")) and text_match.has_any(clause,("谁","什么","哪","几","多少"))):
                    continue
                return False
            if not RECALL.search(clause) and not (clause.startswith(("关于","有关")) or clause.endswith(("吗","眼下","目前")) or ("没有" in clause and "录" in clause) or text_match.has_any(clause,_RECALL_META_TERMS)):
                return False
    return True


def corpus(state,world,history):
    hero=state["party"].get("hero") or {}
    if not hero.get("id"):return []
    # Only narrations actually delivered to this incarnation can prove a fact.
    inputs={m["action_id"]:m["text"] for m in history if m.get("role")=="user" and m.get("action_id")}
    personal=[m for m in world.get("memories",[]) if m.get("visible") is True and m.get("kind")!="secret"
              and m.get("epoch")==world.get("epoch") and (not m.get("witness_ids") or m["witness_ids"].get("hero")==hero["id"])]
    legacy={m.get("action"):m.get("source","")[len("本次亲历 · "):] for m in personal if m.get("source","").startswith("本次亲历 · ")}
    allowed={}
    for m in history:
        turn=m.get("action_id")
        if not turn or m.get("role")!="assistant" or m.get("private_spell") or not (m.get("scene_place") or turn in legacy):continue
        if wants(inputs.get(turn,"")):continue  # old saves may have narrated a recall as a new event
        if m.get("witness_version"):
            direct=m.get("individual_accounts",{}).get("hero",{})
            if direct.get("id")==hero["id"]:
                line=direct["text"]
            elif m.get("witnessed_for",{}).get("hero")==hero["id"]:
                line=m["text"][m.get("scene_offset",0):]
            else:continue
        else:line=m["text"][m.get("scene_offset",0):]
        if line.strip():allowed[turn]={**m,"text":line,"scene_offset":0,"scene_place":m.get("scene_place") or legacy[turn]}
    memories=[m for m in personal if m.get("action") in allowed]
    indexed=player_journal.notebook({**world,"memories":memories},list(allowed.values()),include_turn=True)
    by_turn={}
    for row in indexed:by_turn.setdefault(row.pop("turn"),[]).append(row)
    notes=[]
    # Also retain publicly attested observations without a named NPC or a
    # separate journal entry. Never consult an NPC's private dossier text.
    for turn,m in allowed.items():
        visit=by_turn.get(turn,[])
        moment=m.get("scene_moment") or []
        for p in m["text"].split("\n\n"):
            p=p.strip()
            if not p or p.endswith(("？","?")) or any(p in row["text"] for row in visit):continue
            visit.append({"text":p,"place":m["scene_place"],"minutes":moment[0] if moment else None,"people":[],"agreement":False})
        for row in sorted(visit,key=lambda row:m["text"].find(row["text"])):
            notes.append({**row,"turn":turn})
    return notes


def pairs(text):
    return {word[i:i+2] for word in re.findall(r"[\u3400-\u9fff]{2,}",text) for i in range(len(word)-1)}


VISIT_ORDER=re.compile(r"(第一次|头一次|最近一次|最后一次)(?=去|到|在|来到|拜访|见到|遇到)")


def followup(text,recent):
    if not recent:return None
    menu=recent[-1].get("personal_recall_menu")
    if not menu:
        previous=recent[-1].get("personal_recall_question","")
        order=re.fullmatch(r"(?:那|那么)?(第一次|头一次|最近一次|最后一次)(?:呢|的时候呢)?[？?。]?",text.strip())
        if order and len(VISIT_ORDER.findall(previous))==1:
            return VISIT_ORDER.sub(order[1],previous,count=1)
        return None
    label=re.sub(r"^(?:我是说|我指的是|我说的是|我选|是指)", "",text.strip()).strip(" 。？?！!")
    sites=menu["sites"]
    matches=[site for site in sites if label==site or label in re.split(r"[· /，、]+",site)]
    if not matches:
        shorthand=re.fullmatch(r"([\u3400-\u9fff]{2,16}?)(?:的)?(?:那家|那间|那一处|那边的那家)",label)
        if shorthand:
            matches=[site for site in sites if shorthand[1] in site]
    if len(matches)==1:return menu["question"]+"。所指地点为"+matches[0]


def lookup(q,state,world,history,options=None):
    notes=corpus(state,world,history)
    no="你的已见记录中没有能核实这件事的原话或见闻。"
    question,_,selected_site=q.partition("。所指地点为")
    depicted=DEPICTED_PERSON.fullmatch(question.strip())
    if depicted or RECENT_RECOGNITION.fullmatch(question.strip()):
        by_turn={}
        for row in notes:
            if selected_site and row["place"]!=selected_site:continue
            if depicted and depicted["place"] and depicted["place"] not in row["place"]:continue
            by_turn.setdefault(row["turn"],[]).append(row)
        matches={}
        for msg in reversed(history):
            turn=msg.get("action_id")
            if msg.get("role")!="user" or turn not in by_turn:continue
            if not text_match.has_any(msg.get("text",""),_RECOG_TERMS):continue
            rows=by_turn[turn]
            passages=list(dict.fromkeys(row["text"] for row in rows))
            if depicted:
                context=msg["text"]+" "+" ".join(passages)
                if depicted["object"] not in context:continue
            matches.setdefault(rows[0]["place"],passages)
            if not depicted or not depicted["place"] or selected_site:break
        if not matches:return no
        if len(matches)>1:
            sites=sorted(matches)
            if options is not None:options.extend(sites)
            return "你在"+"、".join(sites)+"都有这类辨认记录。你指的是哪一处？"
        passages=next(iter(matches.values()))
        identified=[p for p in passages if text_match.has_any(p,_IDENTIFIED_TERMS)]
        if identified:passages=[p for p in identified if not any(other!=p and other in p for other in identified)]
        return "你当时的见闻是：\n\n"+"\n\n".join(passages)
    recent=RECENT_NAME.fullmatch(question.strip())
    if recent and recent["place"]:
        site=recent["place"]
        notes=[row for row in notes if site in row["place"] and (not selected_site or row["place"]==selected_site)]
        sites=sorted({row["place"] for row in notes})
        if len(sites)>1:
            if options is not None:options.extend(sites)
            return "你在"+"、".join(sites)+"都有见闻。你想回忆哪一处？"
    if not notes:return no
    vocabulary=set.union(set(),*(set(v["people"]) for v in notes))
    named={n for n in vocabulary if n in q}
    contract=text_match.has_any(q,QUEST_TERMS);person=text_match.has_any(q,PERSON_TERMS);terms=text_match.has_any(q,TERMS_VOCAB) or ("再来" in q and "说" in q)
    visit=text_match.has_any(q,VISIT_TERMS) or ("刚才" in q and text_match.has_any(q,("谈","聊","说")))
    keywords=pairs(RECALL.sub(" ",q))-pairs("我回想刚才那件事情之前当时什么我想知道有没有没有还有他们我们这个那个原来那人我自己记得已经只想看看内容说过什么记下什么谁说过")
    pointed=bool(named or visit)
    specific=re.search(r"(?:关于|有关)\s*([^，。；！？、：:\s]{2,16})",q)
    if specific and not any(any(p in v["text"] for p in pairs(specific[1])) for v in notes):return no
    subject=re.search(r"(?:回想|回忆|回顾|想起)(?:一下|一下子)?([\u3400-\u9fff·]{2,18}?)(?:的(?:名字|真名|口令|暗号)|叫什么名字)",q)
    if subject and not (named or text_match.has_any(subject[1],VISIT_TERMS) or text_match.has_any(subject[1],_SELF_SUBJ_TERMS)):
        if not any(pairs(subject[1])&pairs(r["text"]+r["place"]) for r in notes):return no
    if not pointed and not contract and not terms and not keywords:return no
    place=world.get("location","")
    places={v["place"] for v in notes if v["place"]}
    specified={p for p in places if p in q or any(part in q for part in re.split(r"[· /，、·]+",p) if len(part)>=2 and
               sum(part in other for other in places)==1)}
    visits=VISIT_ORDER.findall(question)
    if len(visits)==1 and (specified or named):
        witnessed=[row for row in notes if (not specified or row["place"] in specified)
                   and (not named or named.intersection(row["people"]))]
        if not witnessed:return no
        turn=witnessed[0 if visits[0] in ("第一次","头一次") else -1]["turn"]
        if specified and not named:
            index=next(i for i,row in enumerate(notes) if row["turn"]==turn)
            start=end=index
            while start and notes[start-1]["place"]==notes[index]["place"]:start-=1
            while end+1<len(notes) and notes[end+1]["place"]==notes[index]["place"]:end+=1
            notes=notes[start:end+1]
        else:notes=[row for row in notes if row["turn"]==turn]
    if visit and not named:
        candidates=[row for row in notes if row["people"] and (not specified or row["place"] in specified)]
        near=candidates if specified else [row for row in candidates if row["place"]==place]
        if near or candidates:named=set((near or candidates)[-1]["people"])
    # A shared personal name by itself doesn't identify which meeting is meant.
    if named and not specified and not visit:
        sites={v["place"] for v in notes if v["place"] and named&set(v["people"])}
        if len(sites)>1:
            if options is not None:options.extend(sorted(sites))
            return "你在"+"、".join(sorted(sites))+"都记下过与这个名字有关的交谈。你想回忆哪一处？"
    ranked=[]
    for order,row in enumerate(notes):
        line=row["text"];tags=set(row["people"])
        if specified and row["place"] not in specified:continue
        entity=bool(named and (named&tags or any(n in line for n in named)))
        overlap=len(keywords & pairs(line))
        if person and (specified or keywords & pairs(row["place"])) and text_match.has_any(line,_INTRO_CUES):
            overlap+=1
        is_quest=text_match.has_any(line,QUEST_TERMS)
        has_terms=text_match.has_any(line,TERMS_VOCAB) or ("再来" in line and "说" in line)
        if named and not entity:continue
        if contract and not is_quest and not entity:continue
        if not (entity or overlap>=1 or contract and is_quest or terms and has_terms):continue
        score=overlap + 10*int(entity)+7*int(contract and is_quest)+6*int(terms and has_terms)+3*int(person and text_match.has_any(line,("叫我","名字","自称","人称","名叫")))
        ranked.append((score,order,row))
    if not ranked:return no
    if recent:
        site=recent["place"]
        aliases=next(group.split() for group in ROLE_GROUPS if recent["role"] in group.split())
        attributed=[m for _,_,row in ranked for m in INTRO_SPEECH.finditer(row["text"])]
        quotes=list(dict.fromkeys(m[0] for m in attributed if m["role"] in aliases))
        if quotes:return "你当时听到的是：\n\n"+"\n\n".join(quotes)
        mentions=[]
        for _,_,row in ranked:
            if site and site not in row["place"]:continue
            # A paragraph may contain both an identified speaker and another voice.
            remainder=INTRO_SPEECH.sub("",row["text"])
            if text_match.has_any(remainder,_INTRO_CUES):
                mentions.append(row["text"])
        if mentions:
            return "你记得下面的原话，但单凭这段见闻还无法确认"+recent["role"]+"的姓名。\n\n"+max(mentions,key=lambda line:len(keywords & pairs(line)))
        return no
    chosen=[]
    for _,_,row in sorted(ranked,key=lambda val:(val[0],val[1]),reverse=True):
        if any(row["place"]==r["place"] and row.get("minutes")==r.get("minutes") and
               (row["text"] in r["text"] or r["text"] in row["text"]) for r in chosen):continue
        chosen.append(row)
        if len(chosen)>=3:break
    lines=[]
    for row in reversed(chosen):
        label=row["place"]
        if row.get("minutes") is not None and any(r is not row and r["place"]==label and r["text"]==row["text"] for r in chosen):
            label+=f" · 战役第 {row['minutes']:g} 分钟"
        lines.append((label+" · " if label else "")+row["text"])
    if contract and text_match.has_any(q,_UNFINISHED_Q) and not any(
            text_match.has_any(r["text"],_DELIVERED_TERMS) or ("支付了" in r["text"] and "报酬" in r["text"]) for _,_,r in ranked):
        lines.append("你目前的亲历记录里没有这项委托已经交付结清的凭据。")
    return "你记得这些原话和见闻。\n\n"+"\n\n".join(lines)
