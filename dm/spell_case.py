"""Resolve the open-ended effects of spells using their complete local rules."""
from dm.spell_decisions import Unavailable, declined_text
from books.handbook import exact_clause
from engine import scene_coordinates as geo
from engine import casting
from engine import rules_conditions
from engine import rules_forms
from engine import rules_spell_hits
from llm import deepseek
import re
import unicodedata
from difflib import SequenceMatcher
from books.catalog import spell_details
from engine import rules_effects
from engine import rules_spells
from engine import rules_exploration_magic
from engine import rules_divination
from engine import rules_images
from engine import rules_vigor
from engine import rules_restoration
from engine import rules_sleep
from engine import rules_goodberry


def rule_sentences(ref):
    body=ref["text"].partition("持续时间")[2]
    body=body.partition("\n")[2]
    return [m[0].strip() for m in re.finditer(r"[^。；！？]+[。；！？]?",body) if len("".join(m[0].split()))>=6]


def decision_clause(ref,row,question):
    supplied=row.get("rule_quote")
    if supplied:
        try:return exact_clause(ref,supplied)
        except ValueError:pass
    if row.get("clause_id"):
        from books import spell_clauses
        clause=spell_clauses.read(row["clause_id"])
        if clause and clause["source"]==ref["id"] and len(clause["parts"])==1:
            candidate=clause["parts"][0]["quote"]
            if 5<=len("".join(candidate.split()))<=550:return exact_clause(ref,candidate)
    sentences=rule_sentences(ref)
    words="".join(str(row.get("resolution") or row.get("issue") or "").split())
    scores=[SequenceMatcher(None,words,"".join(v.split()),autojunk=False).find_longest_match().size for v in sentences]
    if not supplied and scores and max(scores)>=10 and scores.count(max(scores))==1:
        return exact_clause(ref,sentences[scores.index(max(scores))][:500])
    if not sentences:raise ValueError("未能从该法术原文定位具体效果。")
    choice=deepseek.ask('只核对给出的这项裁定。选择能直接支持此用途或限制的连续原句，返回 JSON {"index":从1开始的编号}。若规则与裁定冲突或没有一句支持就返回0。',
        {"玩家":question,"裁定":words,"法术":row.get("spell"),"实际原句":[f"{i}. {s}" for i,s in enumerate(sentences,1)]},
        stage="补核法术原句",temperature=0,max_tokens=70).get("index")
    if type(choice) is not int or not 1<=choice<=len(sentences):raise ValueError("本次法术裁定缺少对应原句。")
    return exact_clause(ref,sentences[choice-1][:500])


def clause_hints(name,question):
    from books import spell_clauses
    result=[]
    for row in spell_clauses.focus(name,question,limit=4):
        if len(row["parts"])==1:
            part=row["parts"][0]
            result.append({"clause_id":row["id"],"页":part["page"],"所属段落或表头":row["context"],"原句开头":"".join(part["quote"].split())[:56]})
    return result


def nearby_units(state,casts):
    keys={k for op in casts for k in [op.get("target"),*(op.get("targets") or [])] if isinstance(k,str)}
    origin=casts[0].get("actor","hero")
    result={}
    for key,c in state.get("enemies",{}).items():
        if keys and not {key,c.get("name")} & keys:continue
        if len(result)>=16:break
        category,metal,immune=rules_spell_hits.monster_traits(c.get("source",""))
        form=rules_forms.active(c)
        result[key]={"名称":c.get("name",key),"原书来源":form["ref"] if form else c.get("source",""),
                     "当前生物":form["name"] if form else c.get("species",""),"类别":form.get("type","") if form else category,
                     "金属护甲":rules_spell_hits.metal_armor(c) if form else metal,"状态":sorted(rules_conditions.all_names(c)),
                     "体型":c.get("size",""),"生命值":c.get("hp"),"抗性":c.get("resistances",[]),
                     "免疫":list(c.get("immunities",[]))+(list(immune) if not form else [])}
        positions=state.get("combat",{}).get("positions",{}) if state.get("combat",{}).get("active") else state.get("scene_positions",{}).get(state.get("scene_location",""),{})
        if origin in positions and key in positions:result[key]["距施法者尺"]=geo.distance(positions[key],positions[origin])
    return result


def requested_spell(ctx,state):
    from books import handbook
    text=ctx.get("输入","")
    if ctx.get("mode")=="查规则" or any(mark in text for mark in ("吗","？","?","什么效果","怎么用","如何")):return None
    refs=handbook.spell_references(text)
    if len(refs)!=1:return None
    ref=refs[0]
    lines=ref["text"].splitlines()
    name=(lines[0].lstrip("# ") if ":L" in ref["id"] else lines[1]).split()[0]
    hero=state.get("party",{}).get("hero",{})
    if name not in hero.get("spells",[]) and name not in hero.get("gift_spells",{}) and not any(name in b.get("spells",[]) or name in b.get("domain_spells",{}) for b in hero.get("spellbooks",{}).values()):return None
    return name,ref


def castable_summary(hero):
    """Build a short plain-Chinese list of spells and cantrips the hero can cast right now."""
    from engine import characters
    details = spell_details()
    pool = characters.spells_for(hero)
    def _rank(name):
        if name in pool:
            return pool[name]
        school = (details.get(name) or {}).get("school", "")
        if "戏法" in school:
            return 0
        m = re.search(r"(\d+)\s*环", school)
        return int(m[1]) if m else 1
    cantrips = []
    ready = []
    seen = set()
    for name in hero.get("spells", []):
        if name in seen:
            continue
        if _rank(name) == 0:
            cantrips.append(name)
            seen.add(name)
    has_slots = any(v > 0 for v in hero.get("slots", [])) or (hero.get("pact_slots") or 0) > 0
    if has_slots:
        leveled = list(hero.get("prepared", []))
        for book in hero.get("spellbooks", {}).values():
            for name in book.get("prepared", []) + list((book.get("domain_spells") or {}).keys()):
                if name not in leveled:
                    leveled.append(name)
        if not leveled:
            leveled = [s for s in hero.get("spells", []) if _rank(s) > 0]
        for name in leveled:
            if name not in seen and _rank(name) > 0:
                ready.append(name)
                seen.add(name)
    parts = []
    if ready:
        parts.append("眼下准备好的法术有：" + "、".join(ready[:8]))
    if cantrips:
        parts.append("可随意施放的戏法有：" + "、".join(cantrips[:8]))
    return "；".join(parts) + "。" if parts else ""


def hero_cast_block(state, text, *, spell_name=None):
    """Pre-check whether the hero can actually cast the requested spell before asking for targets or burning retries."""
    from books import handbook
    from engine import characters, rules_build, checks
    from copy import deepcopy
    hero = (state.get("party") or {}).get("hero")
    if not hero or not hero.get("spellbooks"):
        return None
    if any(c.get("name") and c["name"] in text for k, c in state.get("party", {}).items() if k != "hero"):
        return None
    if any(word in text for word in ("卷轴", "法杖", "魔杖", "仪式", "物品")):
        return None
    name = spell_name
    if not name:
        req = requested_spell({"输入": text}, state)
        if not req:
            return None
        name = req[0]
    name = handbook.resolve_spell_name(name, characters.SPELL_ALIAS)
    bound = [b for b in state.get("book_bindings", {}).values() if b.get("name") == name]
    active = bool(bound) or any(
        any(e.get("name") == name for e in c.get("effects", [])) or c.get("concentration") == name
        for c in state.get("party", {}).values()
    )
    if active:
        return None
    try:
        rank, _, _, _, gift = rules_build.spell_context(hero, {}, name)
        if rank and not gift:
            rules_build.spend_slot(deepcopy(hero), rank, {})
    except checks.ActionUnavailable as exc:
        summary = castable_summary(hero)
        return name, f"「{name}」现在放不出来（{exc}）。{summary}要改用戏法、武器，还是先调整位置？"
    except ValueError as exc:
        msg = str(exc)
        if "尚未准备法术" in msg:
            summary = castable_summary(hero)
            return name, f"「{name}」写在你的法术书里，但今天还没准备，现在施放不出来。{summary}你要改放别的法术，还是换个做法？"
        if "法术位" in msg:
            summary = castable_summary(hero)
            return name, f"施放「{name}」所需的法术位已经用完了，暂时放不出来。{summary}要改用戏法、武器，还是先调整位置？"
    return None


def empty_cast(ctx,state):
    """Resolve an unexecuted, named spell request without narrating a cast."""
    request=requested_spell(ctx,state)
    if not request:return None
    name,ref=request
    text=ctx.get("输入","")
    bound=[{"对象":b.get("subject"),"到期":b.get("until")} for b in state.get("book_bindings",{}).values() if b.get("name")==name]
    bound.extend({"对象":image["name"],"到期":image["until"],"编号":image["id"]} for image in rules_images.context(state,state.get("scene_location","")) if image["spell"]==name)
    active=bool(bound) or any(any(e.get("name")==name for e in c.get("effects",[])) or c.get("concentration")==name for c in state["party"].values())
    if not active and (blocked := hero_cast_block(state, text, spell_name=name)):
        return {"ops": [], "unrolled": blocked[1]}
    actors={k:{f:c.get(f) for f in ("name","spells","prepared","slots","hands","inventory","status","resources")} for k,c in state["party"].items()}
    result=deepseek.ask('本轮引擎尚未施法。只核查当前玩家明确要求的用途。若已具备条件且明确决定要新施法，返回 JSON {"status":"execute"}。'
        '若已有该持续效果且本次仅要求一个原文准许的用途，返回 {"status":"ongoing","requires_action":原书是否要求动作}。即便已有法术，超出原文限制也应选 blocked，不得重演召唤、解除或替换现存效果。'
        '若条文明文不允许该用途、或角色卡缺必需物件/法术位等，返回 {"status":"blocked","rule_quote":"连续原句","issue":"给玩家说明具体限制或缺少的条件"}。'
        '若确实需要玩家在未定目标等选项中选择，返回 {"status":"choose","rule_quote":"连续原句","issue":"向玩家询问的具体问题"}。'
        'issue 只解释规则和现状，不演出尝试、施法、物件移动、交涉或时间流逝。',
        {"玩家":text,"法术":name,"法术原文":ref["text"],"本轮开始时已生效":active,"既有对象":bound,"角色卡":actors,"现场见闻":[m["text"] for m in ctx.get("世界档案",[]) if m.get("visible")][-4:]},
        stage="施法前提核对",temperature=0,max_tokens=300)
    if result.get("status")=="execute":raise ValueError(f"本轮尚未执行{name}。按实际条文结算玩家已决定的施法。")
    if result.get("status")=="ongoing" and active:
        if state.get("combat",{}).get("active") and result.get("requires_action") is not False:
            raise ValueError("请按原文核对此次操控既有效果所需的动作并结算；原有施法仍在。")
        return None
    if result.get("status") not in ("choose","blocked") or not isinstance(result.get("issue"),str) or not result["issue"].strip():
        raise ValueError("请明确施法的条件或要玩家决定的事项。")
    quote=decision_clause(ref,{**result,"spell":name},text)
    return {"ops":[],"verified":[quote],"citations":[quote["id"]],"declined_spell":declined_text(name,quote,result["status"],result["issue"],ref,text)}


from engine import high_magic


def has_resolver(name):
    if name in high_magic.SPELLS:return True
    if name in {"传讯术","放逐术","迷宫术","任意门"}:return True
    if name=="法师之手":return True
    if name=="维生术":return True
    if name in {"剑刃防护","克敌机先","剑刃护壁"}:return True
    if name=="橡棍术":return True
    if name in {"跳跃术","大步奔行"}:return True
    if name=="援助术":return True
    if name in {"德鲁伊伎俩","魔法伎俩","奇术"}:return True
    if name=="沉默术":return True
    if name in {"获得魔宠","警报术"}:return True
    if name==rules_goodberry.NAME:return True
    if name in {"侦测思想","脆弱诅咒","修复术","交友术","魅惑人类"}:return True
    return (name==rules_sleep.NAME or name in rules_restoration.ALL_REF or name in rules_vigor.REF or name in rules_images.SPELLS or name in rules_divination.SPELLS or name in rules_exploration_magic.SPELLS or name in {"变形术","虚假生命","蛛网术"} or
            name in rules_effects.TARGETS or name in rules_spells.SAVE_DAMAGE or
            name in rules_spells.ROLL_ATTACK or name in rules_spells.SAVE_CONDITIONS or
            name in {"治愈真言","疗伤术","魔法飞弹","火焰箭","冷冻射线","电爪","冻寒之触","魔能爆",
                     "曳光弹","致伤术","致病射线","圣火术","法师护甲","护盾术","治疗祷言","群体疗伤术","群体治愈真言"})


def adjudicate(ctx,plan,spells):
    if any(name=="法师之手" for name,ref in spells):
        from dm import mage_hand_chat
        mage_hand_chat.require_control(ctx,plan,spells)
    # A native cast already writes its own effect. Preserve other objects'
    # consequences as well as explicit dismissals of prior effects.
    managed=rules_images.SPELLS|rules_divination.SPELLS|rules_exploration_magic.SPELLS|set(rules_vigor.REF)|set(rules_restoration.ALL_REF)|{"任意门","迷宫术","放逐术","虚假生命","变形术","蛛网术",rules_sleep.NAME}
    managed.update({"侦测思想","脆弱诅咒","修复术","交友术","魅惑人类"})
    managed.add(rules_goodberry.NAME)
    managed.update(high_magic.SPELLS)
    managed.add("橡棍术")
    managed.update({"跳跃术","大步奔行"})
    managed.update({"沉默术","警报术"})
    managed.add("援助术")
    managed.add("维生术")
    managed.add("传讯术")
    managed.update({"德鲁伊伎俩","魔法伎俩","奇术"})
    managed.add("获得魔宠")
    direct={n:h["id"] for n,h in spells if n in managed}
    if direct:
        kept=[]
        current=None
        for op in plan["ops"]:
            if op.get("op")=="cast":current=op
            if current and op.get("op")=="book_binding" and op.get("mode")!="end":
                name=current.get("duplicate_spell") if current.get("spell")=="祈愿术" and current.get("duplicate_spell") else current.get("spell")
                utility=current.get("utility")
                if (name in {"魔法伎俩","德鲁伊伎俩","奇术"} and name in direct and isinstance(utility,dict)
                        and op.get("source")==direct[name] and op.get("name")==name and op.get("actor","hero")==current.get("actor","hero")):
                    continue
                anchor=current.get("object") or {}
                anchor=anchor if isinstance(anchor,dict) else {}
                subjects=[anchor.get("name"),anchor.get("id"),current.get("target"),current.get("scene_subject")]
                if name in {"跳跃术","大步奔行"}:
                    subjects.extend(current.get("targets") or [current.get("target") or current.get("actor","hero")])
                if name in rules_images.SPELLS and isinstance(current.get("illusion"),dict):subjects.append(current["illusion"].get("name"))
                if name=="虚假生命" or name in rules_exploration_magic.SPEECH or name in rules_divination.SENSE:
                    subjects.append(current.get("target") or current.get("actor","hero"))
                if (name in direct and not high_magic.object_transformation(name,current) and op.get("source")==direct[name] and op.get("name")==name
                        and op.get("subject") and op["subject"] in subjects
                        and op.get("actor","hero")==current.get("actor","hero")):
                    continue
            kept.append(op)
        plan["ops"]=kept
    refs=dict(spells)
    initial=list(plan["ops"])
    open_cases=[]
    for i,operation in enumerate(initial):
        if operation.get("op")!="cast":continue
        name=operation.get("spell")
        if name=="祈愿术" and operation.get("duplicate_spell"):name=operation["duplicate_spell"]
        if name in refs and (not has_resolver(name) or high_magic.object_transformation(name,operation)) and not (name==rules_images.DISPEL and operation.get("illusion_id")):
            open_cases.append((i,operation if name==operation.get("spell") else {**operation,"spell":name},refs[name]))
    if not open_cases:return
    party=ctx["权威角色与战局"]["party"]
    actors={k:{f:c.get(f) for f in ("name","level","class","abilities","conditions","concentration","inventory","resources","slots","hp")} for k,c in party.items()}
    verdict=deepseek.ask("""你是2014版桌游的法术裁判。按术名逐一通读附上的原文，核对这次实际用途、对象、距离、豁免、时长、消耗和可能的豁免后果。
cast 已由程序负责成分、施法位、已有专注、距离与时钟。对于这里列出的法术，需要另行核查具体效果。纯粹的观察、幻象、问答或影响NPC的行动，写出给叙事主持的裁定，区分玩家所见和主持秘密。涉及数值、骰子、物品时检查 ops 是否记全，可以使用 check + when、ruling、effect 等。改变人物想法应结合其知识立场。选择未定或对象不合法时，应在消耗前停下。持续的世界或物体改变由程序按照你接下来给的 lasting、subject 等字段自动记账。无需因为 ops 缺少 book_binding 拒绝。施法涉及敌对目标的攻击、豁免、伤害时，必须使用真实角色位或敌人编号。
返回 JSON {"ok":true,"decisions":[{"spell":"本次法术名","rule_quote":"从该法术正文逐字复制直接允许或限制本次用途的连续短原句（必填）","resolution":"按明示意图和条文给主持的执行说明","subject":"效果所附的具体物件名/地点/角色位","trigger":"何时适用","end":"按原文何时提前解除或过期","lasting":true}]}。持续到下一刻的对象、隐形传感器、变形、光源和区域等必须标 lasting=true；即时结果或豁免成功后不留下效果的标 false。持续规则由服务器保存。若需要骰子才能决定持续状态，则要求带 when 的 book_binding 或 effect，不要提前宣判成功。若规划缺失返回 {"ok":false,"status":"repair","issue":"需要更改的具体操作或缺失的前提"}。若原文明文排除玩家唯一要求的用途，返回 {"ok":false,"status":"forbidden","spell":"法术名","rule_quote":"原文中的明确限制","issue":"给玩家的具体说明"}。""",
        {"输入":ctx["输入"],"上下文":ctx["近期对话"][-3:],"场景":ctx["当前地点"],"队员":actors,
         "参战顺序":ctx["权威角色与战局"].get("combat",{}).get("order",[]),
         "实际目标数据":nearby_units(ctx["权威角色与战局"],[op for _,op,_ in open_cases]),
         "已见证的现场":list(dict.fromkeys(m.get("text","") for m in ctx.get("世界档案",[]) if m.get("visible") and m.get("kind") in ("event","clue")))[-5:],
         "法术原文":[{"spell":s,"source":h["id"],"text":h["text"],"相关条款":clause_hints(s,ctx["输入"])} for s,h in refs.items()],
         "裁定顺序":[{"step":i,"actor":o.get("actor","hero"),"spell":o["spell"]} for i,o,h in open_cases],
         "格式提示":"decisions 按裁定顺序逐项给出，同名法术的不同施法分别填写。各项附 rule_quote，复制本次用途的连续原句；同时可填写实际匹配的 clause_id。若玩家要求的唯一用途被原文明文排除，在消耗前回答 ok:false,status:forbidden,spell,rule_quote,issue（给玩家说明限制与原因）。如果只是规划遗漏动作或检定，返回 ok:false,status:repair 和具体 issue。",
         "操作":plan["ops"]},stage="特殊法术裁定",temperature=0,max_tokens=min(2700,750+250*len(open_cases)))
    if verdict.get("ok") is not True:
        issue=str(verdict.get("issue") or "法术效果缺少依据或本轮结算")[:500]
        if verdict.get("status")=="forbidden" and len(open_cases)==1 and verdict.get("spell")==open_cases[0][1]["spell"]:
            quote=decision_clause(open_cases[0][2],verdict,ctx["输入"])
            raise Unavailable(declined_text(verdict["spell"],quote,"blocked",issue,open_cases[0][2],ctx["输入"]),quote)
        raise ValueError(issue)
    rows=verdict.get("decisions")
    if not isinstance(rows,list):raise ValueError("缺少法术效果裁定")
    if len(rows)!=len(open_cases):raise ValueError("每次施法都须有本次结果或条件")
    plan["spell_decisions"]=[]
    additions={}
    for (step,cast,ref),row in zip(open_cases,rows):
        name=cast["spell"]
        if not isinstance(row,dict) or row.get("spell")!=name or not isinstance(row.get("resolution"),str) or not row["resolution"].strip():
            raise ValueError("法术裁定须按实际操作顺序逐一给出")
        resolution=row["resolution"][:900]
        source=decision_clause(ref,row,ctx["输入"])
        verified=plan.setdefault("verified",[])
        if source not in verified:verified.append(source)
        plan["spell_decisions"].append({"name":name,"actor":cast.get("actor","hero"),"source":ref["id"],"rule_quote":source["quote"],"resolution":resolution})
        units={**ctx["权威角色与战局"].get("enemies",{}),**party}
        target=cast.get("target")
        if isinstance(target,str) and target not in units:
            known=next((k for k,c in units.items() if c.get("name")==target),None)
            if known:cast["target"]=initial[step]["target"]=known
            else:
                if cast.get("harmful") and ctx["权威角色与战局"].get("combat",{}).get("active"):
                    raise ValueError("战斗中的敌对施法需要真实参战目标")
                cast["scene_subject"]=cast.pop("target")
        next_cast=next((j for j in range(step+1,len(initial)) if initial[j].get("op")=="cast"),len(initial))
        related=[o for o in initial[step+1:next_cast] if o.get("source")==ref["id"]]
        subject=row.get("subject")
        has_state=any((o.get("op")=="book_binding" and o.get("mode")!="end" and o.get("subject")==subject)
                      or (o.get("op")=="effect" and o.get("target","hero")==subject) for o in related)
        if row.get("lasting") and not has_state and any(o.get("op")=="check" and o.get("save") for o in initial[step+1:next_cast]):
            raise ValueError(f"{name}涉及豁免，请明确哪些对象无条件受区域影响，哪些状态只在豁免失败时生效，并分别登记。")
        duration=spell_details().get(name,{}).get("duration","")
        timed=casting.duration_minutes(duration)
        if has_state or not row.get("lasting"):continue
        subject=row.get("subject")
        if not all(isinstance(v,str) and v.strip() for v in (subject,row.get("trigger"),row.get("end"))):
            raise ValueError(f"{name}的持续效果须明确对象、触发与终止条件")
        quote=source["quote"]
        op={"op":"book_binding","actor":cast.get("actor","hero"),"name":name,"subject":subject[:90],"source":ref["id"],
            "quote":quote[:440],"trigger":row["trigger"][:200],"consequence":resolution[:300],"end_condition":row["end"][:200],
            "reason":f"本轮施放{name}","hidden":True,"cast_label":name}
        if timed:op["minutes"]=timed
        if "专注" in duration:op["concentration_spell"]=name
        if "when" in cast:op["when"]=cast["when"]
        additions[step]=op
    if additions:
        plan["ops"]=[]
        for i,original in enumerate(initial):
            plan["ops"].append(original)
            if i in additions:plan["ops"].append(additions[i])
