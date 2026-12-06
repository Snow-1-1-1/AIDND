"""Validate open-ended uses of granted abilities before a turn is committed."""
import re

import deepseek
import feature_rules


# These names dispatch to an executor through rules.apply / rules_paths.feature.
NATIVE = {"唤醒心灵","武器联结","奥术回想","自然恢复","吐息武器","狂暴","灵活施法","术法点","神圣感知","圣疗","回气","动作如潮","混元体","知识祝福","岁月知识",
          "维持生命","游侠伴侣","特殊训练","兽性狂怒","坚强防御","震慑拳","心如止水",
          "防御式决斗","医疗师","领袖之证","骑乘战斗","盾牌大师","冲锋手","荒野形态","战斗荒野形态","元素荒野形态",
          "控制亡灵","恐怖显现","恐惧之王","驱散不死生物"}
ATTACK_ONLY = {"疾风连击":"每拳用 attack(action:flurry,weapon:徒手,target:目标) 分别结算","法师之手诈术":"cast.spell=法师之手 或 mage_hand 操控真实幽灵手","万能诡术":"mage_hand(mode=distract,target=生物)",
               "偷袭":"attack（由命中、优势和武器结算）","巨像屠夫":"attack（命中受伤目标时自动结算）",
               "至圣斩":"attack.smite_rank","精通至圣斩":"attack（命中近战武器自动结算）","凶蛮攻击":"attack（近战重击时自动结算）"}
TYPES = {"check":{"check","social_request"}, "roll":{"ruling","attack","cast","book_table"},
         "change":{"ruling","effect","book_progress","cast"}, "lasting":{"book_binding","effect"},
         "cost":{"resource","item","use","advance"}}
SPECIAL = {"ruling","effect","book_binding","book_progress"}


def _flat(s):
    return "".join(s.split())


def _minimum(body):
    """Reject an empty execution even if the remote reviewer approves it.

    A conditional check for a future observer (e.g. Druidic) is not a check
    made by the current speaker. Alternative uses are assessed individually.
    """
    text=_flat(body)
    if re.search(r"选择下列|以下选项|以下效果之一|也可以选择",text):
        return set()
    needs=set()
    if re.search(r"(?:造成|恢复|承受|减少)(?:额外|等同于|相当于|等于)?\d*d\d+.{0,12}(?:伤害|生命值)",text,re.I):
        needs.add("roll")
    if re.search(r"在接下来的\d+(?:分钟|小时|轮)内[，,]该生物|直到你下回合结束前[，,]你可以",text):
        needs.add("lasting")
    return needs


def _action(body):
    text=_flat(body)
    options={"bonus":r"(?:一个|使用|用掉|消耗|用|以)附赠动作","action":r"(?:一个动作|使用动作)",
             "reaction":r"(?:一个|你的|使用|用掉|消耗|用|以)反应"}
    kinds=[kind for kind,pattern in options.items() if re.search(pattern,text)]
    return kinds[0] if len(kinds)==1 else None


def hit_trigger(body):
    return bool(re.search(r"攻击命中.{0,16}额外造成",_flat(body)))


def confirmed_weapon_hit(state,actor,target,name):
    battle=state.get("combat",{})
    event=battle.get("last_weapon_attack",{})
    return (event.get("hit") and event.get("actor")==actor and event.get("target")==target and
            event.get("at")==state["minutes"] and event.get("round")==battle.get("round") and
            event.get("index")==battle.get("index") and name not in event.get("spent",[]))


def _printed_rider(state,actor,op,follow,ref):
    """When the ability prints a single damage formula, bind that exact roll to its confirmed target."""
    body=_flat(ref.get("feature_text",ref["text"]))
    printed=re.search(r"额外造成(\d+)d(\d+)的([\u3400-\u9fff]{2})伤害",body,re.I)
    if not printed:return
    count,sides=map(int,printed.group(1,2))
    card=state["party"][actor]
    jobs=[job for job,members in card.get("subclass_features",{}).items() if op["name"] in members]
    level=card["class_levels"].get(jobs[0],0) if len(jobs)==1 else None
    for unlock,number,die in re.findall(r"(\d+)级时[，,]该伤害提升到(\d+)d(\d+)",body,re.I):
        if level is None:return
        if level>=int(unlock):count,sides=int(number),int(die)
    if state["combat"]["last_weapon_attack"].get("critical"):count*=2
    damage=[o for o in follow if o.get("op")=="ruling" and o.get("source")==ref["id"] and o.get("kind")=="damage"]
    if (len(damage)!=1 or damage[0].get("target")!=op.get("target") or damage[0].get("damage_type")!=printed[3] or
            str(damage[0].get("dice","")).strip().lower()!=f"{count}d{sides}"):
        raise ValueError(f"{op['name']} 的本次命中需要对同一目标追加 {count}d{sides} {printed[3]}伤害。")


def _timed_grant(state,actor,op,follow,ref):
    body=_flat(ref.get("feature_text",ref["text"]))
    timed=re.search(r"在接下来的(\d+)(分钟|小时|轮)内[，,]该生物",body)
    if not timed:return
    minutes=int(timed[1])*{"分钟":1,"小时":60,"轮":.1}[timed[2]]
    units={**state.get("party",{}),**state.get("enemies",{})}
    lasting=[v for v in follow if v.get("op") in TYPES["lasting"] and v.get("source")==ref["id"]]
    if len(lasting)!=1 or lasting[0].get("minutes")!=minutes:
        raise ValueError(f"{op['name']}此次须为指定生物登记一次 {minutes:g} 分钟的来源效果。")
    applied=lasting[0]
    subject=applied.get("subject") if applied["op"]=="book_binding" else applied.get("target",actor)
    target=op.get("target",subject)
    if target not in units or subject not in {target,units[target].get("name")}:
        raise ValueError(f"{op['name']}的授予对象须与真实受益角色一致。")
    op.setdefault("target",target)


def recipient_ready(state,actor,op,ref):
    body=_flat(ref.get("feature_text",ref["text"]))
    if not re.search(r"在接下来的\d+(分钟|小时|轮)内[，,]该生物",body):return
    units={**state.get("party",{}),**state.get("enemies",{})}
    target=op.get("target")
    if target not in units:raise ValueError("须指定本能力的真实受益角色。")
    if target==actor and "不能指定你自身" in body:raise ValueError("该能力不能指定使用者自身。")
    import rules
    reach=re.search(r"指定身边(\d+)尺内",body)
    if reach and rules.distance(state,actor,target)>int(reach[1]):
        raise ValueError(f"{op['name']} 的受益者超出来源规定的范围。")
    if "能听到你声音" in body and "耳聋" in rules.conditions.all_names(units[target]):
        raise ValueError("受益者当前无法听见使用者。")
    if re.search(r"同一时间.{0,5}只能(?:保有|具有|拥有)",body):
        existing=any(e.get("source")==ref["id"] and e.get("until",0)>state["minutes"] for e in units[target].get("effects",[]))
        existing|=any(b.get("subject") in {target,units[target].get("name")} and b.get("source")==ref["id"]
                      for b in state.get("book_bindings",{}).values())
        if existing:raise ValueError(f"{target}已经持有这项尚未使用的效果。")


def _cases(state,plan):
    party=state.get("party",{})
    proofs=plan.get("verified",[])
    result=[]
    for step,op in enumerate(plan["ops"]):
        if not isinstance(op,dict) or op.get("op") not in {"feature","resource"}:
            continue
        name=op.get("name")
        if op["op"]=="feature" and name in ("引导神力：驱散不死生物","引导神力:驱散不死生物","摧毁不死生物"):
            name=op["name"]="驱散不死生物"
        if name in {"野兽伙伴","野兽伴侣"} and op["op"]=="feature":
            name=op["name"]="游侠伴侣"
        actor=op.get("actor","hero")
        card=party.get(actor,{})
        if op["op"]=="resource":
            # A cost pool may support another choice, but consuming an activated
            # ability itself cannot substitute for executing it.
            if name not in NATIVE and name in card.get("resources",{}) and not any(
                    p.get("op")=="feature" and p.get("actor","hero")==actor for p in plan["ops"]):
                refs=feature_rules.sources(card,name)
                if len(refs)==1 and _minimum(refs[0].get("feature_text",refs[0]["text"])):
                    follow=plan["ops"][step+1:step+2]
                    if (not follow or op.get("amount",1)!=1 or follow[0].get("op") not in SPECIAL
                           or follow[0].get("source")!=refs[0]["id"]):
                        raise ValueError(f"{name}须用 feature 连同实际后果一起结算。保留 feature，再添加实际 check、ruling、effect 或 book_binding。")
                    # A spend paired with the same ability's explicit consequence
                    # is an activation; route that cost through its actual executor.
                    op["op"]="feature"
                    recipient=follow[0].get("subject") if follow[0]["op"]=="book_binding" else follow[0].get("target",follow[0].get("actor",actor))
                    if recipient in party:op.setdefault("target",recipient)
            if op["op"]=="resource":continue
        if not isinstance(name,str) or name not in feature_rules.owned(card):
            raise ValueError(f"{actor} 尚未获得能力 {name}。")
        if name in NATIVE:
            continue
        if name in ATTACK_ONLY:
            raise ValueError(f"{name}已由武器攻击结算，请用 {ATTACK_ONLY[name]}。")
        refs=feature_rules.sources(card,name)
        if op.get("source"):
            refs=[h for h in refs if h["id"]==op["source"]]
        if op.get("page") is not None:
            refs=[h for h in refs if type(op["page"]) is int and h["start"]<=op["page"]<=h["end"]]
        refs=[h for h in refs if any(p.get("id")==h["id"] and p.get("quote")
                                      and _flat(p["quote"]) in _flat(h.get("feature_text",h["text"])) for p in proofs)]
        if len(refs)!=1:
            raise ValueError(f"{actor} 的{name}需要其职业、子职或种族自己的完整条文和原句，若同名须指定 source。")
        ref=refs[0]
        op["source"]=ref["id"]
        op.setdefault("page",ref["start"])
        body=ref.get("feature_text",ref["text"])
        action=_action(body)
        if action:
            if op.get("action",action)!=action:raise ValueError(f"{name} 使用的动作须为 {action}。")
            op["action"]=action
        next_feature=next((j for j in range(step+1,len(plan["ops"])) if plan["ops"][j].get("op") in {"feature","cast"}),len(plan["ops"]))
        follow=plan["ops"][step+1:next_feature]
        for after in follow:
            if (after.get("op")=="effect" and after.get("source")==ref["id"] and "target" not in after and
                    op.get("target") and after.get("actor")==op["target"]):
                after["target"]=op["target"];after["actor"]=actor
        needs=_minimum(body)
        if "lasting" in needs and not any(o.get("op") in TYPES["lasting"] for o in follow):
            raise ValueError(f"{name}在本轮后仍会生效。保留feature，在它之后添加effect(actor=发起者,target=接受者,source={ref['id']},name,reason,minutes)，或book_binding(subject=接受者,source,quote,trigger,consequence,end_condition,reason,minutes)。")
        if "lasting" in needs:_timed_grant(state,actor,op,follow,ref)
        if "roll" in needs and not any(o.get("op") in TYPES["roll"] for o in follow):
            raise ValueError(f"{name}尚未提交实际数值结算。请依原文将ruling(kind=damage/heal,dice,source,target,reason)等操作列在feature之后，并确认触发条件。")
        if hit_trigger(body):
            if any(v.get("op")=="attack" and v.get("actor","hero")==actor for v in plan["ops"]):
                raise ValueError(f"{name}要求已命中。先结算武器攻击，命中后再提交此特性和额外伤害；普通检定的when不代表武器命中。")
            if not any(v.get("op")=="ruling" and v.get("kind")=="damage" and v.get("source")==ref["id"] for v in follow):
                raise ValueError(f"{name}的额外伤害须单独由本条来源的ruling结算。")
            if not confirmed_weapon_hit(state,actor,op.get("target"),name):
                raise ValueError(f"{name}缺少本回合已结算、目标相符且尚未用于此能力的武器命中。")
            _printed_rider(state,actor,op,follow,ref)
        result.append((step,actor,name,card,ref))
    return result


PROMPT="""你是2014版桌游特性裁判。只返回 JSON。只验证下列本次 feature，逐项通读其所属职业/子职/种族的完整原文。核对现场确有条件、合法对象与先后顺序、动作和资源成本。feature 本身仅自动花同名资源1次及 action 所列动作，不会掷骰、改变HP或留下其他状态。若其他资源/再度获得资格取决于休息/既有事实，应查上下文或操作。
区分本次必做与将来才触发的步骤。即时单纯叙事应给具体可观察的结果和限制。应有的检定、豁免、数值、骰式、条件伤害、持续效果或场景记号必须由真实、按序且匹配角色/对象的后续操作执行；检查公式、DC、目标、种类、距离、持续/提前解除、重复限制。书中明确需要的动作须在 feature.action 上标出。用书表裁定需要相符的原句。禁止空壳操作，禁止把尚未掷出的成功当事实；attack 的命中不是后续 when 的依据，当前引擎的 when 只接独立 check/social_request/ram_ring。仅宣告使用已有持续效果、费用重复、行动重复也应拒绝。
若不完整/引擎无法表达本次结果，返回 {"ok":false,"issue":"给规则规划者的具体改法，或说明须分步查明的事实"}，不要代为虚构执行。通过时返回 {"ok":true,"decisions":[{"step":实际feature操作下标,"source":"精确id","resolution":"本次适用条件、对象和可叙述结果；待骰时按分支描述","narrative_only":false,"needs":[{"kind":"check/roll/change/lasting/cost之一","step":对应后续操作下标,"when":"always/success/failure之一"}]}]}。每个 feature 按顺序各一项。即时纯叙事才可 narrative_only=true,needs=[]，且在该项 immediate_quote 填证明本次不用掷骰和记录持续状态的逐字原句。持续或延迟可触发的优势、额外骰、传讯标记等用 lasting；将来才可能掷骰的效果当前保存触发条件。若有即时数值/骰子，用 roll 或 check；仅支付成本不能替代实际效果。条件性后果的 when 精确匹配相应分支。"""


def _validate_step(plan,step,end,requirement,source,actor,name,units):
    if not isinstance(requirement,dict):
        raise ValueError("缺少结构化后续步骤")
    index=requirement.get("step")
    kind=requirement.get("kind")
    if kind=="cost" and type(index) is int and index==step and plan["ops"][step].get("action") and requirement.get("when")==plan["ops"][step].get("when","always"):
        return None  # The activation itself already spends this action.
    if type(index) is not int or not step<index<end or kind not in TYPES:
        raise ValueError(f"{name} 的后续结算步骤或次序不正确。")
    op=plan["ops"][index]
    typ=op.get("op")
    gate=requirement.get("when")
    if typ not in TYPES[kind] or gate not in {"always","success","failure"} or op.get("when","always")!=gate:
        raise ValueError(f"{name} 的后续操作类型或条件门控不匹配。")
    if plan["ops"][step].get("when") and (gate!=plan["ops"][step]["when"] or any(
        v.get("op") in {"check","social_request","ram_ring"} for v in plan["ops"][step+1:index])):
        raise ValueError(f"{name} 的后果须保留与其激活相同的检定分支。")
    if typ in SPECIAL and (op.get("source")!=source or op.get("actor","hero")!=actor):
        raise ValueError(f"{name} 的后果必须与实际使用者和本条来源一致。")
    origin=plan["ops"][step]
    targets=origin.get("targets") or ([origin["target"]] if isinstance(origin.get("target"),str) else [])
    if isinstance(targets,list) and targets and kind=="lasting":
        eligible={v for v in targets if isinstance(v,str)}
        eligible.update(units[v].get("name",v) for v in targets if isinstance(v,str) and v in units)
        recipient=op.get("subject") if typ=="book_binding" else op.get("target",actor)
        if recipient not in eligible:
            raise ValueError(f"{name} 的持续结果未登记到指定对象。")
    if typ=="ruling" and kind=="roll" and (op.get("kind") not in {"damage","heal"} or not op.get("dice")):
        raise ValueError(f"{name} 的数值后果需要实际骰式。")
    if typ=="book_binding" and op.get("mode")=="end":
        raise ValueError(f"结束旧的持续状态不能建立本次{name}的效果。")
    if typ=="resource" and op.get("actor","hero")==actor and op.get("name")==name:
        raise ValueError(f"{name} 已由 feature 消耗，不应再次扣除。")
    return id(op) if typ in SPECIAL else None


def adjudicate(ctx,state,plan):
    """Return IDs of bespoke ops already checked here, so the caller reviews each only once."""
    cases=_cases(state,plan)
    if not cases:return set()
    docs={h["id"]:h.get("feature_text",h["text"]) for _,_,_,_,h in cases}
    selected={a for _,a,_,_,_ in cases}
    for op in plan["ops"]:
        for k in ("actor","target","subject"):
            if isinstance(op.get(k),str):selected.add(op[k])
        if isinstance(op.get("targets"),list):selected.update(t for t in op["targets"] if isinstance(t,str))
    combat=state.get("combat",{})
    fields=("name","class_levels","subclasses","race","level","abilities","hp","max_hp","status","conditions","hands",
            "skills","saves","choices","resources","speed","armor","effects","location","source")
    units={**state.get("party",{}),**state.get("enemies",{})}
    payload={"玩家":ctx.get("输入",""),"地点":ctx.get("当前地点",""),"近期对话":ctx.get("近期对话",[])[-3:],
             "现场事实":[{k:m.get(k) for k in ("topic","text")} for m in ctx.get("世界档案",[])[-6:] if isinstance(m,dict)],
             "角色与对象":{k:{f:c[f] for f in fields if f in c} for k,c in units.items() if k in selected},
             "战局":{k:combat[k] for k in ("active","order","index","positions","round","budgets","last_weapon_attack") if k in combat},
             "已结算结果":[{k:v[k] for k in ("text","success") if k in v} for v in state.get("rolls",[])[-5:]],
             "既有效果":[{k:b.get(k) for k in ("subject","name","until","trigger")} for b in state.get("book_bindings",{}).values()
                      if b.get("subject") in selected or b.get("name") in {n for _,_,n,_,_ in cases}],
             "原文":docs,"顺序":[{"step":i,"actor":a,"name":n,"source":h["id"]} for i,a,n,c,h in cases],
             "操作":[{**o,"step":i} for i,o in enumerate(plan["ops"])]}
    review=deepseek.ask(PROMPT,payload,stage="开放特性裁定",temperature=0,max_tokens=min(1800,500+230*len(cases)))
    if review.get("ok") is not True:raise ValueError(str(review.get("issue","开放特性缺少本轮实际结算"))[:480])
    rows=review.get("decisions")
    if not isinstance(rows,list) or len(rows)!=len(cases):raise ValueError("每个开放特性必须按实际使用次序核对。")
    decisions=[];covered=set()
    for (step,actor,name,card,ref),row in zip(cases,rows):
        if (not isinstance(row,dict) or type(row.get("step")) is not int or row["step"]!=step or row.get("source")!=ref["id"]
                or not isinstance(row.get("resolution"),str) or not row["resolution"].strip()):
            raise ValueError("开放特性裁定需要匹配实际步骤、所属原文与本次结果。")
        needs=row.get("needs")
        if not isinstance(needs,list) or type(row.get("narrative_only")) is not bool or row["narrative_only"]!= (not needs):
            raise ValueError(f"{name} 须逐项绑定后续操作，纯叙事须写明适用结果。")
        end=next((i for i in range(step+1,len(plan["ops"])) if plan["ops"][i].get("op")=="feature"),len(plan["ops"]))
        if any(v.get("op")=="resource" and v.get("actor","hero")==actor and v.get("name")==name for v in plan["ops"]):
            raise ValueError(f"{name} 的使用次数已在 feature 扣除。")
        kinds=set()
        for need in needs:
            special=_validate_step(plan,step,end,need,ref["id"],actor,name,units)
            kinds.add(need["kind"])
            if special:covered.add(special)
        unreviewed=[op for op in plan["ops"][step+1:end] if op.get("op") in SPECIAL and op.get("source")==ref["id"] and id(op) not in covered]
        if unreviewed:raise ValueError(f"{name}同一条文下的每项数值或持续后果都须列入本次裁定。")
        text=ref.get("feature_text",ref["text"])
        if not _minimum(text)<=kinds or kinds=={"cost"}:
            raise ValueError(f"{name} 的原文还有须掷骰或持续记录的实际后果。")
        if row["narrative_only"]:
            quote=row.get("immediate_quote")
            if not isinstance(quote,str) or len(_flat(quote))<6 or _flat(quote) not in _flat(text):
                raise ValueError(f"{name} 的即时叙事必须引用允许这一用途的实际原句。")
            if (re.search(r"尝试执行躲藏|(?:需要|成功通过|进行)(?:一次)?.{0,15}(?:检定|豁免)",_flat(quote))
                    and not re.search(r"自动|无需|不必",quote)):
                raise ValueError(f"{name} 所引条款仍须实际检定。")
        decisions.append({"step":step,"actor":actor,"name":name,"source":ref["id"],"when":plan["ops"][step].get("when"),
                          "resolution":row["resolution"][:700],"steps":[s["step"] for s in needs]})
    plan["feature_decisions"]=decisions
    return covered
