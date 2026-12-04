"""Character-specific observation receipts and a restricted view for NPC turns."""
import re

import rules


OBSERVE = re.compile(r"观察|看清|看见|看到|辨认|辨出|留意|察看|仔细看|听清|听见|听到|辨听|倾听|细听|侧耳|察觉|搜寻|搜查|查看|检查|勘察|认出|窥|发现|侦察|察探")
HEARING = re.compile(r"听|响动|辨音|交谈|喊话|问话|谈话|(?:当面|当众|大声|开口|出声|向我们|给我们)复述")
SIGHT = re.compile(r"看|视|辨认|刻痕|颜色|目睹|光线|望|观察")
GROUP = re.compile(r"我们|咱们|大家|全队|一起|一同|共同|两人|两个人|你们")
SOLO = re.compile(r"瞒着|不告诉|悄悄|独自|我一个人|只有(?:我|你)|只(?:有|让).{0,6}(?:听见|看见|知道)")
OBS_SKILLS = {"调查","察觉","洞悉","求生","自然","历史","奥秘","宗教"}


def present(card, place):
    if not card or card.get("status")!="alive" or rules.conditions.all_names(card)&{"石化","昏迷"}:
        return False
    loc=card.get("travel_location")
    return loc==place if loc else not card.get("travel_separated")


def senses(state,key,place,channels):
    card=state["party"][key]
    if not present(card,place):return False
    conditions=rules.conditions.all_names(card)
    if "hearing" in channels and ("耳聋" in conditions or not rules.silence.sound_reaches(state,None,key)):return False
    if "sight" in channels:
        if "目盲" in conditions:return False
        import adventure_kennel
        if place in adventure_kennel.PLACES and not adventure_kennel.sees(state,key,place):return False
        if rules.exploration_magic.illumination(state,0,place)=="魔法黑暗":return False
    return True


def observation_request(text,party):
    """A recipient hearing the player's words is not being sent to investigate."""
    companion=party.get("companion")
    if not companion or "听" not in text:
        return text
    person="(?:"+re.escape(companion["name"])+"|同伴|队友)"
    return re.sub(r"(?:好让|让|使)"+person+r"(?:能|能够)?听(?:见|到|清)我(?:小声|轻声|大声|低声)?(?:说|喊|念)", "", text)


def observer(text,party):
    text=observation_request(text,party)
    c=party.get("companion",{})
    if c:
        person="(?:"+re.escape(c["name"])+"|同伴|队友)"
        if re.search(r"(?:让|请|叫|由|派)?"+person+r"(?:独自|自己|一个人|仔细|去|先|来|负责|单独|在旁边){0,4}(?:"+OBSERVE.pattern+")",text):
            return "companion"
    return "hero"


def touch_account(text,scene):
    """Retain the actor's own contact in a mixed auditory/tactile observation."""
    if not re.search(r"触摸|触感|感觉|感受|指尖|手指|指腹|触到|摸",text):return ""
    lines=[]
    for line in re.split(r"[。！？；，,;!?\n]",scene):
        line=line.strip()
        if not line or re.search(r"敌|对方|他们|他人|有人|暗门|陷阱|门后|远处|身后|脚步|暗号|地精|某人",line):continue
        muted=re.search(r"(?:你)?(?:没(?:有)?听(?:到|见)|听不(?:到|见)|听不到|无法听见|耳边.{0,3}无声)",line)
        touch=(re.search(r"(?:指尖|手指|指腹|手掌|掌心|皮肤|你(?:能)?(?:感觉|感受|摸|触))",line)
               and re.search(r"接触|触感|按压|坚硬|粗糙|平滑|冰凉|振动|震动|轻颤|抵住|碰撞",line)
               and not HEARING.search(line) and not re.search(r"看到|看见|意味着|推断|说明|显然",line))
        if muted or touch:lines.append(line+"。")
    return "".join(lines)


def mixed_checks(state,checks,draft,place):
    """One transcript may contain several independent private discoveries."""
    party=state["party"]
    labels={k:("(?:你(?!们)|"+re.escape(c["name"])+")" if k=="hero" else "(?:同伴|"+re.escape(c["name"])+")")
            for k,c in party.items()}
    channels={k:{o["sense"] for o in checks if o.get("actor","hero")==k and o.get("sense")} for k in party}
    pieces={k:[] for k in party}
    for sentence in re.split(r"(?<=[。！？；!?;])|[，,](?=(?:只有|而|随后)?(?:"+"|".join(labels.values())+"))",draft["observations"]):
        sentence=sentence.strip()
        for k,subject in labels.items():
            if not re.match(r"^(?:只有|而|随后)?"+subject,sentence) or not senses(state,k,place,channels[k]):continue
            # Another observer mentioned in the same clause is ambiguous.
            if any(re.search(other,sentence[re.match(r"^(?:只有|而|随后)?"+subject,sentence).end():])
                   for role,other in labels.items() if role!=k):continue
            pieces[k].append(sentence)
    accounts={k:{"id":party[k]["id"],"text":"".join(lines)} for k,lines in pieces.items() if lines}
    line=accounts.get("hero",{}).get("text") or "你没有取得可以独立确认的观察结果。"
    draft["observations"]=line
    draft["memories"]=[m for m in draft.get("memories",[]) if m.get("kind")=="secret"]
    if "hero" in accounts:draft["memories"].append({"kind":"event","topic":"个人观察","text":line,"witness":line,"audience":"hero","source":"现场"})
    if draft.get("storyline"):draft["storyline"]={**draft["storyline"],"cause":line}
    if draft.get("npc_updates"):draft["npc_updates"]=[r for r in draft["npc_updates"] if r.get("field")!="知识"]
    return {"witness_version":1,"witnessed_for":{"hero":party["hero"]["id"]} if "hero" in accounts else {},
            "individual_accounts":accounts,"observation":bool(accounts),"withheld":True}


def settle(state,plan,draft,text):
    """Write the audience while the narration, checks and site are still available."""
    party=state["party"]
    if not party:return {}
    if "_whispers" in draft:
        accounts=draft.pop("_whispers")
        return {"witness_version":1,"individual_accounts":accounts,"private_spell":True,
                "witnessed_for":{k:v["id"] for k,v in accounts.items()},"withheld":"hero" not in accounts}
    text=observation_request(text,party)
    place=draft.get("location") or state.get("scene_location","")
    scene=draft["observations"]
    ops=plan.get("ops",[])
    checks=[{**o,"sense":"sight"} if o.get("druidic_mark") is True else o for o in ops
            if o.get("op")=="check" and (o.get("druidic_mark") is True or o.get("hidden") or o.get("skill") in OBS_SKILLS or o.get("sense"))]
    native=draft.get("trail_witnesses")
    if native is None and not checks and any(o.get("op") in {"group_check","group_join"} for o in ops):
        row=next((r for r in reversed(state.get("rolls",[])) if r.get("group_check")),None)
        if row:
            native={k:party[k]["id"] for k in row["group_members"] if k in party and present(party[k],place)}
    if native is None and checks and all(o.get("via_familiar") and o.get("actor","hero") in party for o in checks):
        owners={o.get("actor","hero") for o in checks}
        if len(owners)==1:
            reader=owners.pop();native={reader:party[reader]["id"]};draft["personal_observer"]=reader
    if native is None and len({o.get("actor","hero") for o in checks})>1:return mixed_checks(state,checks,draft,place)
    personal=draft.get("personal_observer")
    channels={o["sense"] for o in checks if o.get("sense") in {"sight","hearing"}}
    if not channels:
        if HEARING.search(text):channels.add("hearing")
        if SIGHT.search(text):channels.add("sight")
    if isinstance(native,dict):
        # Native scenes know which actor obtained the result. Some report a
        # player's inability to see/hear, which itself belongs to that player.
        roles={k for k,c in party.items() if native.get(k)==c["id"]}
        # A separated researcher can work at a different site; the native
        # research handler supplies a public receipt with its own audience.
    else:
        personal=personal or observer(text,party)
        if checks:
            roles={o.get("actor","hero") for o in checks}
        elif not SOLO.search(text+scene) and GROUP.search(text) and (not OBSERVE.search(text) or GROUP.search(scene)):
            roles=set(party)
        else:roles={personal}
        # The primary observer can witness their own failure. Being asked to
        # investigate does not teleport an absent actor or give them a sense.
        roles={k for k in roles if k in party and senses(state,k,place,channels)}
        if not roles and personal=="hero" and present(party.get("hero"),place) and "hearing" in channels and "耳聋" in rules.conditions.all_names(party["hero"]):
            accessible=touch_account(text,scene)
            if accessible:
                roles={"hero"};scene=draft["observations"]=accessible
                draft["memories"]=[m for m in draft.get("memories",[]) if m.get("kind")=="secret"]
                draft["memories"].append({"kind":"event","topic":"个人观察","text":scene,"witness":scene,"audience":"hero","source":"现场"})
        failed=re.search(r"(?:没(?:有|能)?|未能|无法|不能|看不|听不)(?:看清|听清|看见|听见|看到|听到|辨认|辨出|清|见)",scene)
        if not roles and failed and personal=="hero" and present(party.get("hero"),place):roles={"hero"}
    witnesses={k:party[k]["id"] for k in roles}
    receipt={"witness_version":1,"witnessed_for":witnesses}
    observational=bool(checks or OBSERVE.search(text) or draft.get("personal_observer"))
    if not draft.get("relayed") and observational and roles:receipt["observation"]=True
    if "hero" not in roles and observational and (native is None or draft.get("personal_observer")):
        if roles:receipt["private_observation"]=scene
        receipt["withheld"]=True
        draft["observations"]="同伴完成了这次观察。你还没有听到对方的见闻。" if roles else "指定的观察者在当前地点和感官条件下没有取得可确认的见闻。"
        if "companion" in roles and present(party.get("hero"),place) and any(
                h.get("actor","hero")=="hero" and h.get("ally")=="companion" for h in rules.cooperation.request_ops(ops)):
            name=party["companion"]["name"]
            draft["observations"]=f"{name}完成了这次观察。你可以问：「{name}，刚才发现了什么？」"
        for m in draft.get("memories",[]):
            if m.get("audience")=="hero":m["audience"]="dm"
            if m.get("audience")=="dm" and receipt.get("private_observation"):
                m["witness_ids"]=witnesses
        recipients={party[k]["name"] for k in roles}
        if draft.get("npc_updates"):
            draft["npc_updates"]=[row for row in draft["npc_updates"] if row.get("field")!="知识" or row.get("name") in recipients]
        if draft.get("storyline"):draft["storyline"]={**draft["storyline"],"cause":draft["observations"]}
    return receipt


def accounts(recent,card,key):
    return [m for m in recent if m.get("role")=="assistant" and m.get("witness_version")==1
            and (m.get("witnessed_for",{}).get(key)==card.get("id") or m.get("individual_accounts",{}).get(key,{}).get("id")==card.get("id"))]


def account_text(message,role):
    return message.get("individual_accounts",{}).get(role,{}).get("text") or message.get("private_observation") or message["text"]


def dialogue(recent,state,key):
    card=state["party"].get(key)
    if not card:return []
    return [{"role":"assistant","text":account_text(m,key)[-700:]} for m in accounts(recent,card,key)[-4:]]


def npc_request(ctx,state,key,feedback):
    own=rules.actor(state,key)
    public_fields=("name","species","level","hp","max_hp","status","conditions","armor","shield","hands","size")
    def combatant(row,actor):
        if actor==key:return {k:v for k,v in row.items() if k not in {"downtime","inventory_history","arcane_history","book_history","oath_atonement","research","roleplay","inspiration_reason","inspiration_plan"}}
        return {f:row[f] for f in public_fields if f in row}
    combat=state["combat"]
    active=set(combat["order"])
    disposition=ctx.get("主线与人物",{}).get("相关人物档案",{}).get(own.get("name"),{})
    target=re.escape(own.get("name","")) if key!="companion" else "(?:"+re.escape(own["name"])+"|同伴|队友)"
    order=re.search(r"(?:对|向|告诉|吩咐|命令|喊给|叫|让)"+target+r"(?:说|喊道|喊|道)?[：:，,、\s“「]*([^。！？；\n”」]{1,120})",ctx.get("输入",""))
    if order and re.search(r"(?:不|别|不要|没有|并未)$",ctx["输入"][:order.start()]):order=None
    if re.search(r"传讯(?:术|回话|低语|私语)|唤醒心灵",ctx.get("输入","")):order=None
    fields=("active","round","order","index","positions","budget","surprised")
    refs=[h for h in ctx.get("资料摘录",[]) if h.get("kind") in {"phb","dmg"} or h.get("kind")=="monster" and own.get("species",own.get("name")) in h.get("title","")]
    return {"当前单位":key,"战局":{k:combat[k] for k in fields if k in combat},
            "本回合可用行动":combat.get("budgets",{}).get(key,{}),
            "参战角色":{k:combatant(c,k) for k,c in state["party"].items() if k in active},
            "友方坐骑":{k:combatant(c,k) for k,c in state["enemies"].items() if k in active and c.get("allied_mount")},
            "敌方数据":{k:combatant(c,k) for k,c in state["enemies"].items() if k in active and not c.get("allied_mount")},
            "条文":refs,"人物处境":disposition,"现场":ctx.get("本单位亲历",[]),
            **({"本人传讯私语":private} if (private:=rules.message_spell.personal_history(state,key)) else {}),
            "玩家的安排":order[1] if order and "耳聋" not in rules.conditions.all_names(own) else "",
            "修正提示":feedback}


def report(text,state,world,recent,older=None):
    """Relay the last established observation on an explicit, unambiguous request."""
    c=state["party"].get("companion")
    hero=state["party"].get("hero")
    if not c or not hero:return None
    person="(?:"+re.escape(c["name"])+"|同伴|队友)"
    subject=r"(?:刚才|先前|方才|刚刚|刚|上次)?(?:所见所闻|所见|听到的|看到的|看见的|听见的|见闻|观察结果|侦察结果|发现的)"
    tail=r"(?:情况|东西|线索|事情|内容)?[。！!？?]?"
    sending=re.fullmatch(r"(?:我)?(?:把|将|再把)"+subject+r"(?:情况|线索)?(?:告诉|转告|讲给|说给|报告给|汇报给)"+person+r"(?:听)?[。！!？?]?",text)
    receiving=re.fullmatch(r"(?:我)?(?:请|让|问问|询问)"+person+r"(?:把|将)?"+subject+r"(?:告诉我|说给我听|讲给我听|转告我)"+tail,text) or re.fullmatch(r"(?:我)?(?:请|让|问问|询问)"+person+r"(?:告诉我|讲讲|说说)"+subject+tail,text)
    if not receiving:
        addressed=rf"(?:{person}[，,、：: ]+|(?:我)?(?:问|问问|询问){person}[，,、：: ]*)"
        receiving=re.fullmatch(addressed+r"(?:你)?(?:刚才|方才|刚刚)?(?:发现|看到|看见|看出|听到|听见|查出)了?(?:什么|些什么)[？?。]?",text)
    if not (sending or receiving):return None
    src,dst=("hero","companion") if sending else ("companion","hero")
    place=world["location"];party=state["party"]
    base={"sources":[],"recall":"","plan":{},"outcomes":[],"state":state,"world":world}
    if not all(present(party[k],place) for k in (src,dst)) or not rules.silence.sound_reaches(state,src,dst):
        return {**base,"fixed_reply":"你们需要能在同一地点交谈，才可以转告这条见闻。"}
    exchanges=[("hero","companion"),("companion","hero")] if receiving else [(src,dst)]
    for speaker,listener in exchanges:
        conditions=rules.conditions.all_names(party[speaker])
        if conditions&{"麻痹","沉默"}:
            return {**base,"fixed_reply":f"{party[speaker]['name']}此刻无法开口。"}
        if "耳聋" in rules.conditions.all_names(party[listener]):
            return {**base,"fixed_reply":f"{party[listener]['name']}此刻听不见{party[speaker]['name']}说的话。"}
        if "震慑" in conditions:
            return {**base,"fixed_reply":f"{party[speaker]['name']}试着开口，话音断断续续。你们还没说清这条见闻。"}
    prev=next((m for m in reversed(accounts(recent,party[src],src)) if m.get("observation")),None)
    if not prev and older:prev=older(src,party[src]["id"])
    if not prev:return {**base,"fixed_reply":"眼下没有能确认属于这名观察者的见闻。请说明想转告的具体内容。"}
    line=party[src]["name"]+"向"+party[dst]["name"]+"转述了当时的见闻：“"+account_text(prev,src)+"”"
    draft={"relayed":True,"observations":line,"minutes":0,"location":place,"canonical_scene":True,
           "trail_witnesses":{k:party[k]["id"] for k in (src,dst)},
           "memories":[{"kind":"event","topic":"当面转告的见闻","text":line,"witness":line,"source":"现场","audience":"hero"}]}
    return {**base,"draft":draft}


def player_messages(rows):
    return [{k:v for k,v in m.items() if k not in {"private_observation","individual_accounts"}} for m in rows]
