"""Character-specific observation receipts and a restricted view for NPC turns."""
from view.witnesses import OBSERVE, OBS_SKILLS, player_messages
from engine.witnesses import account_text, accounts, present
from engine import checks as checks_module
from engine import rules_conditions
from engine import rules_exploration_magic
from engine import rules_help
from engine import rules_message
from engine import rules_silence
from adventures import hooks as adventure_hooks
from dm import text_match
import re

HEARING_TERMS=("听","响动","辨音","交谈","喊话","问话","谈话","当面复述","当众复述","大声复述","开口复述","出声复述","向我们复述","给我们复述")
SIGHT_TERMS=("看","视","辨认","刻痕","颜色","目睹","光线","望","观察")
GROUP_TERMS=("我们","咱们","大家","全队","一起","一同","共同","两人","两个人","你们")
_SOLO_TERMS=("瞒着","不告诉","悄悄","独自","我一个人","只有我","只有你")
_TOUCH_REQ_TERMS=("触摸","触感","感觉","感受","指尖","手指","指腹","触到","摸")
_TOUCH_BLOCK_TERMS=("敌","对方","他们","他人","有人","暗门","陷阱","门后","远处","身后","脚步","暗号","地精","某人")
_TOUCH_MUTED_TERMS=("没听到","没听见","没有听到","没有听见","听不到","听不见","无法听见","耳边无声")
_TOUCH_BODY_TERMS=("指尖","手指","指腹","手掌","掌心","皮肤","感觉","感受","摸","触")
_TOUCH_SENS_TERMS=("接触","触感","按压","坚硬","粗糙","平滑","冰凉","振动","震动","轻颤","抵住","碰撞")
_TOUCH_INFER_TERMS=("看到","看见","意味着","推断","说明","显然")
_FAILED_OBS_TERMS=("没看清","没有看清","没能看清","未能看清","无法看清","不能看清","看不清","没听清","没有听清","没能听清","未能听清","无法听清","不能听清","听不清","没看见","没有看见","没能看见","未能看见","无法看见","不能看见","看不见","没听见","没有听见","没能听见","未能听见","无法听见","不能听见","听不见","没看到","没有看到","没能看到","未能看到","无法看到","不能看到","没听到","没有听到","没能听到","未能听到","无法听到","不能听到","没辨认","未能辨认","无法辨认","不能辨认","没辨出","未能辨出","无法辨出")
_TELEPATHY_TERMS=("传讯术","传讯回话","传讯低语","传讯私语","唤醒心灵")


def _is_solo(text):
    if text_match.has_any(text,_SOLO_TERMS):return True
    return any(p in text and text_match.has_any(text[text.find(p):text.find(p)+12],("听见","看见","知道")) for p in ("只有","只让"))


def senses(state,key,place,channels):
    card=state["party"][key]
    if not present(card,place):return False
    conditions=rules_conditions.all_names(card)
    if "hearing" in channels and ("耳聋" in conditions or not rules_silence.sound_reaches(state,None,key)):return False
    if "sight" in channels:
        if "目盲" in conditions:return False

        if not adventure_hooks.for_campaign(state).allows_sight(state,key,place):return False
        if rules_exploration_magic.illumination(state,0,place)=="魔法黑暗":return False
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
    if not text_match.has_any(text,_TOUCH_REQ_TERMS):return ""
    lines=[]
    for line in text_match.split_clauses(scene):
        line=line.strip()
        if not line or text_match.has_any(line,_TOUCH_BLOCK_TERMS):continue
        muted=text_match.has_any(line,_TOUCH_MUTED_TERMS) or ("耳边" in line and "无声" in line)
        touch=(text_match.has_any(line,_TOUCH_BODY_TERMS)
               and text_match.has_any(line,_TOUCH_SENS_TERMS)
               and not text_match.has_any(line,HEARING_TERMS) and not text_match.has_any(line,_TOUCH_INFER_TERMS))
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
        if text_match.has_any(text,HEARING_TERMS):channels.add("hearing")
        if text_match.has_any(text,SIGHT_TERMS):channels.add("sight")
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
        elif not _is_solo(text+scene) and text_match.has_any(text,GROUP_TERMS) and (not OBSERVE.search(text) or text_match.has_any(scene,GROUP_TERMS)):
            roles=set(party)
        else:roles={personal}
        # The primary observer can witness their own failure. Being asked to
        # investigate does not teleport an absent actor or give them a sense.
        roles={k for k in roles if k in party and senses(state,k,place,channels)}
        if not roles and personal=="hero" and present(party.get("hero"),place) and "hearing" in channels and "耳聋" in rules_conditions.all_names(party["hero"]):
            accessible=touch_account(text,scene)
            if accessible:
                roles={"hero"};scene=draft["observations"]=accessible
                draft["memories"]=[m for m in draft.get("memories",[]) if m.get("kind")=="secret"]
                draft["memories"].append({"kind":"event","topic":"个人观察","text":scene,"witness":scene,"audience":"hero","source":"现场"})
        failed=text_match.has_any(scene,_FAILED_OBS_TERMS)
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
                h.get("actor","hero")=="hero" and h.get("ally")=="companion" for h in rules_help.request_ops(ops)):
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


def dialogue(recent,state,key):
    card=state["party"].get(key)
    if not card:return []
    return [{"role":"assistant","text":account_text(m,key)[-700:]} for m in accounts(recent,card,key)[-4:]]


def npc_request(ctx,state,key,feedback):
    own=checks_module.actor(state,key)
    public_fields=("name","species","level","hp","max_hp","status","conditions","armor","shield","hands","size")
    def combatant(row,actor):
        if actor==key:return {k:v for k,v in row.items() if k not in {"downtime","inventory_history","arcane_history","book_history","oath_atonement","research","roleplay","inspiration_reason","inspiration_plan"}}
        return {f:row[f] for f in public_fields if f in row}
    combat=state["combat"]
    active=set(combat["order"])
    disposition=ctx.get("主线与人物",{}).get("相关人物档案",{}).get(own.get("name"),{})
    target=re.escape(own.get("name","")) if key!="companion" else "(?:"+re.escape(own["name"])+"|同伴|队友)"
    order=re.search(r"(?:对|向|告诉|吩咐|命令|喊给|叫|让)"+target+r"(?:说|喊道|喊|道)?[：:，,、\s“「]*([^。！？；\n”」]{1,120})",ctx.get("输入",""))
    if order and ctx["输入"][:order.start()].endswith(("不","别","不要","没有","并未")):order=None
    if text_match.has_any(ctx.get("输入",""),_TELEPATHY_TERMS):order=None
    fields=("active","round","order","index","positions","budget","surprised")
    refs=[h for h in ctx.get("资料摘录",[]) if h.get("kind") in {"phb","dmg"} or h.get("kind")=="monster" and own.get("species",own.get("name")) in h.get("title","")]
    return {"当前单位":key,"战局":{k:combat[k] for k in fields if k in combat},
            "本回合可用行动":combat.get("budgets",{}).get(key,{}),
            "参战角色":{k:combatant(c,k) for k,c in state["party"].items() if k in active},
            "友方坐骑":{k:combatant(c,k) for k,c in state["enemies"].items() if k in active and c.get("allied_mount")},
            "敌方数据":{k:combatant(c,k) for k,c in state["enemies"].items() if k in active and not c.get("allied_mount")},
            "条文":refs,"人物处境":disposition,"现场":ctx.get("本单位亲历",[]),
            **({"本人传讯私语":private} if (private:=rules_message.personal_history(state,key)) else {}),
            "玩家的安排":order[1] if order and "耳聋" not in rules_conditions.all_names(own) else "",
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
    if not all(present(party[k],place) for k in (src,dst)) or not rules_silence.sound_reaches(state,src,dst):
        return {**base,"fixed_reply":"你们需要能在同一地点交谈，才可以转告这条见闻。"}
    exchanges=[("hero","companion"),("companion","hero")] if receiving else [(src,dst)]
    for speaker,listener in exchanges:
        conditions=rules_conditions.all_names(party[speaker])
        if conditions&{"麻痹","沉默"}:
            return {**base,"fixed_reply":f"{party[speaker]['name']}此刻无法开口。"}
        if "耳聋" in rules_conditions.all_names(party[listener]):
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
