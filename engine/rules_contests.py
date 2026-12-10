"""PHB 174, competing ability checks on the same uncertain outcome."""
from engine import checks
from engine import initiative
from books import catalog as rules_catalog
from engine import rules_conditions
from engine import rules_effects
from engine import rules_feat_support
import re

from engine import ability_sources
from books.catalog import SKILL_ALIAS

SCHEMA=("contest: actor为发起者ID，ability及可选skill为这一方使用的属性和技能；"
        "opponent:{actor:对手ID,ability:对手属性,skill:可选技能}，reason为双方具体争什么。"
        "可以为双方分别传advantage、tool、sense；整个对抗暗掷时用外层hidden:true。技能只在描述的动作实际涉及该项训练时填写。"
        "双方都须在现场并各自有角色数据。双方各掷一次，直接比较总值，平手维持现状。"
        '格式示例 {"op":"contest","actor":"hero","ability":"dex","opponent":{"actor":"companion","ability":"dex"},"reason":"争先取得同一物件"}。'
        "后续操作可用when:success/failure/tie，分别对应发起者赢、输、平局。")


def requested(text):
    if not ability_sources.OPPOSE.search(text):return False
    return not re.search(r"查规则|假如|如果|怎么判|规则是|规则怎么|上次|刚才的骰|回顾|(?:不做|不进行|取消|不用)(?:这次|这场)?对抗检定",text)


def monster_escape_source(state):
    from books import library
    holds=rules_conditions.origins(state["party"].get("hero") or {},"擒抱")
    if len(holds)!=1:return None
    hold=holds[0]
    unit=rules_effects.all_units(state).get(hold["caster_id"],{})
    ref=library.statblock_id(unit.get("source"))
    if ref and hold.get("source")==ref:return ref


def escape_plan(text,state,sources):
    match=ability_sources.ESCAPE.fullmatch(text.strip())
    if not match or not match["skill"]:return None
    skill=SKILL_ALIAS.get(match["skill"],match["skill"])
    holds=rules_conditions.origins(state["party"].get("hero") or {},"擒抱")
    if len(holds)!=1:return None
    hold=holds[0]
    monster_ref=monster_escape_source(state)
    if monster_ref:
        hit=next((s for s in sources if s["id"]==monster_ref),None)
        if not hit:return None
        lines=[line for line in hit["text"].splitlines() if re.search(r"逃脱\s*DC\s*\d+",line)]
        if len(lines)!=1 or re.search(r"束缚|目盲|窒息|吞咽",lines[0]):return None
        dc=int(re.search(r"逃脱\s*DC\s*(\d+)",lines[0])[1])
        ops=[{"op":"use","name":"尝试挣脱擒抱"}] if state["combat"].get("active") else []
        ops.extend([{"op":"check","ability":"dex" if skill=="体操" else "str","skill":skill,"dc":dc,"reason":"挣脱擒抱"},
                    {"op":"ruling","kind":"clear","when":"success","target":"hero","name":"擒抱",
                     "origin":hold["caster_id"],"source":monster_ref,"reason":"成功挣脱怪物的擒抱。"}])
        return {"ops":ops,"citations":[monster_ref],"evidence":[{"id":monster_ref,"quote":lines[0].strip()}]}
    if hold.get("source") not in {"phb:p195-s8:1","phb:r195-1440"}:return None
    holder=hold["caster_id"]
    ref="phb:p195-s8:1"
    hit=next((s for s in sources if s["id"]==ref),None)
    if not hit:return None
    quote=hit["text"].partition("逃脱擒抱 Escaping a Grapple。")[2].partition("擒抱中移动")[0].strip()
    if not quote:return None
    return {"ops":[{"op":"contest","actor":"hero","ability":"dex" if skill=="体操" else "str","skill":skill,
                    "reason":"挣脱擒抱","opponent":{"actor":holder,"ability":"str","skill":"运动"}},
                   {"op":"ruling","kind":"clear","when":"success","target":"hero","name":"擒抱","origin":holder,
                    "source":ref,"reason":"挣脱成功，解除这名擒抱者造成的擒抱。"}],
            "citations":[ref],"evidence":[{"id":ref,"quote":quote}]}


def require_plan(text,ops,state=None):
    if state and ops and (match:=ability_sources.ESCAPE.fullmatch(text.strip())):
        held_by={fx["caster_id"] for fx in rules_conditions.origins(state["party"].get("hero") or {},"擒抱")}
        special=monster_escape_source(state)
        if special and any(o.get("op")=="contest" for o in ops):
            raise ValueError("请按造成擒抱的怪物动作条目核对逃脱 DC，使用角色的力量（运动）或敏捷（体操）检定。")
        if held_by and not special:
            contests=[(i,o) for i,o in enumerate(ops) if o.get("op")=="contest"]
            if len(contests)!=1:
                raise ValueError("挣脱擒抱须由主角与实际擒抱者进行一次 contest；不确定要挣脱谁时先询问。")
            i,contest=contests[0]
            hero,holder=participants(state,contest)
            opponent=contest.get("opponent",{})
            chosen=SKILL_ALIAS.get(contest.get("skill"),contest.get("skill"))
            clears=[(j,o) for j,o in enumerate(ops) if o.get("kind")=="clear" and o.get("name")=="擒抱"]
            if (hero!="hero" or holder not in held_by or
                (contest.get("ability"),chosen) not in {("dex","体操"),("str","运动")} or
                (opponent.get("ability"),opponent.get("skill"))!=("str","运动") or
                (match["skill"] and chosen!=SKILL_ALIAS.get(match["skill"],match["skill"]))):
                raise ValueError("逃脱时主角任选力量（运动）或敏捷（体操），擒抱者使用力量（运动）。")
            if len(clears)!=1 or not (clears[0][0]==i+1 and clears[0][1].get("op")=="ruling" and
                    clears[0][1].get("when")=="success" and clears[0][1].get("target","hero")=="hero" and
                    clears[0][1].get("origin")==holder):
                raise ValueError("在逃脱 contest 后紧接 ruling，kind:clear、name:擒抱、target:hero、origin:实际擒抱者、when:success，引用已读的逃脱条文。")
    if re.search(r"(?:我|我要|我想)(?:用.{0,10}手)?(?:抓住|抱住|按住|擒抱(?!藤|者))",text) and ability_sources.GRAPPLE.search(text):
        for index,op in enumerate(ops):
            if op.get("op")!="contest" or op.get("actor","hero")!="hero":continue
            opponent=op.get("opponent",{})
            if not isinstance(opponent,dict):continue
            if not any(step.get("op")=="ruling" and step.get("kind")=="condition" and step.get("name")=="擒抱"
                       and step.get("target")==opponent.get("actor") and step.get("when")=="success"
                       for step in ops[index+1:]):
                raise ValueError("擒抱对抗胜出后须实际施加状态。在 contest 后添加 ruling，kind:condition，name:擒抱，when:success，target 为对手，origin 为擒抱者，source 引用已读的擒抱条文。")
    if not requested(text):return
    if state is not None and len(rules_effects.all_units(state))<2:return
    if any(o.get("op")=="check" for o in ops) and not any(o.get("op")=="contest" for o in ops):
        raise ValueError("双方对同一结果竞争时要用 contest 比较实际检定总值，不能给两人独立设置 DC。")


def role(state,key):
    if not isinstance(key,str):return key
    return next((k for k,c in state.get("party",{}).items() if c.get("id")==key),key)


def participants(state,op):
    other=op.get("opponent",{})
    return role(state,op.get("actor","hero")),role(state,other.get("actor") if isinstance(other,dict) else None)


def apply(state,op,out,context):
    from engine import witnesses as party_witnesses
    other=op.get("opponent")
    checks.require(isinstance(other,dict) and isinstance(other.get("actor"),str),"请指定实际对手与其检定属性。")
    a,b=participants(state,op);checks.require(a!=b,"对抗需要两个不同的参与者。")
    checks.require(isinstance(a,str) and isinstance(b,str),"对抗双方须是已登记的角色。")
    place=state.get("scene_location","")
    units=rules_effects.all_units(state)
    for key,side in ((a,op),(b,other)):
        checks.require(key in units,"对抗（contest）需要双方均为已登记的队伍或在场机制单位；若对手是未登记的叙事NPC，敌对冲突请先 spawn 并 start_combat，日常较量请改用主角自身的普通属性检定（check）。")
        card=checks.actor(state,key)
        checks.require(party_witnesses.present(card,place) and (not card.get("location") or card["location"]==place),
                  "对抗双方须在场且能参与这项活动。")
        checks.require(isinstance(side.get("ability"),str) and side["ability"] in rules_catalog.ABILITIES,"请分别给出实际参与双方的属性。")
        checks.require(not any(k in side for k in ("dc","save","passive")),"对抗比较双方主动属性检定的总值。")
    reason=checks.string(op.get("reason"),"双方争夺的事项",180)
    kind=op.get("contest_kind")
    if not kind and not any(word in reason for word in ("挣脱","逃脱","解除","抵抗")):
        if "擒抱" in reason:kind="grapple"
        elif "推撞" in reason or "推倒" in reason:kind="shove"
    if kind in ("grapple","shove"):
        attacker,defender=checks.actor(state,a),checks.actor(state,b)
        checks.require(rules_feat_support.size(defender)<=rules_feat_support.size(attacker)+1,"目标体型最多比自身大一级")
        if kind=="grapple":
            hands=attacker.get("hands",{})
            checks.require(not hands.get("main") or not hands.get("off"),"擒抱需要一只空手")
    if state["combat"].get("active"):
        checks.require({a,b}<=set(state["combat"]["actors"]),"对抗双方须在本场战斗中。")
        initiative.spend(state,a,"action")
    hidden=op.get("hidden",False)
    checks.require(isinstance(hidden,bool),"对抗是否公开须为布尔值。")
    rows=[]
    for key,target,side in ((a,b,op),(b,a,other)):
        check={k:v for k,v in side.items() if k in ("ability","skill","tool","advantage","sense","social","impersonating","use_effect","terrain","terrain_task","ranger_enemy")}
        check.update(actor=key,target=target,reason=reason,hidden=hidden)
        rows.append(checks.resolve_check(state,check,out,context,opposed=True))
    scores=[row.get("total") for row in rows]
    winner=None
    if scores[0]!=scores[1]:
        first_wins=scores[1] is None or scores[0] is not None and scores[0]>scores[1]
        winner=a if first_wins else b
    names={k:checks.actor(state,k)["name"] for k in (a,b)}
    ids={k:checks.actor(state,k).get("id",k) for k in (a,b)}
    for key,row,side in zip((a,b),rows,(op,other)):
        row["check_skill"]=side.get("skill")
        row.update(contest_actor=a,contest_opponent=b,contest_winner=winner,contest_outcome="tie" if winner is None else "win" if winner==key else "loss")
        row.update(contest_names=names,contest_ids=ids)
        row["success"]=key==winner
    if not hidden:
        out.append("双方打平，维持对抗前的情况。" if winner is None else checks.actor(state,winner)["name"]+"的检定总值胜出。")
    return "tie" if winner is None else "success" if winner==a else "failure"


def pairs(rolls):
    for left,right in zip(rolls,rolls[1:]):
        a,b=left.get("contest_actor"),left.get("contest_opponent")
        if (a and b and right.get("contest_actor")==a and right.get("contest_opponent")==b
                and left.get("check_actor")==a and right.get("check_actor")==b
                and not left.get("hidden") and not right.get("hidden")):
            yield left,right


def voice_verdict(listener):
    key=listener["check_actor"]
    winner=listener["contest_winner"]
    if winner is None:
        return "双方平手，听者对这段声音的判断维持原状"
    return listener["contest_names"][key]+("听出了声音是模仿的" if winner==key else "当时没能辨出模仿")


def recall(text,state,visible):
    from books import library
    voice=re.fullmatch(r"(?:刚才|刚刚|方才|上次|上一次)(?:那次|那段|的)?(?:声音模仿|模仿声音|模仿)[，, ]*(?:被识破了吗|被听出来了吗|有人听出来了吗)[？?。]*",text.strip())
    if not voice and not re.fullmatch(r"(?:我想知道|请告诉我|回顾一下)?(?:刚才|方才|刚刚|上次|上一次|最近)(?:那|这|的|一|场|次|轮|局|我们|的)*(?:对抗(?:检定)?|比赛|比试|较量)(?:的|里|中)?[，, ]*(?:是谁赢了?|谁赢了?|谁先抢到(?:了)?|双方(?:各|分别)?掷了多少|结果(?:如何|怎样|是什么)|(?:是|有)平局吗|骰面(?:是多少|如何))[？?。！!]*",text.strip()):return None
    hero=state.get("party",{}).get("hero",{})
    if hero.get("id"):
        for left,right in reversed(list(pairs(state.get("rolls",[])))):
            roles=(left["contest_actor"],left["contest_opponent"])
            if "hero" not in roles or left.get("contest_ids",{}).get("hero",hero["id"])!=hero["id"]:continue
            if not visible(hero["id"],left["text"],right["text"]):continue
            if voice and ({left.get("check_skill"),right.get("check_skill")}!={"洞悉","欺瞒"} or
                          not re.search(ability_sources.VOICE_MIMIC,left.get("check_reason",""))):
                if "声音" not in voice[0]:return None
                continue
            names=left.get("contest_names",{})
            names={k:names.get(k) or row["text"].split(" ",1)[0] for k,row in zip(roles,(left,right))}
            score="，".join(f"{names[k]}掷出 {row.get('faces',[])}，总计 {row.get('total')}" if row.get("faces") else names[k]+"未能掷骰" for k,row in zip(roles,(left,right)))
            winner=left.get("contest_winner")
            if voice:
                listener=left if left["check_skill"]=="洞悉" else right
                contest={"op":"contest","reason":left["check_reason"]}
                hits=[library.read(ref) for ref in (ability_sources.CONTEST,ability_sources.ACTOR)]
                return f"{voice_verdict(listener)}。{score}。",ability_sources.proof(contest,hits)
            verdict=names[winner]+"胜出" if winner in roles else "双方打平，维持当时的局面"
            ref=ability_sources.CONTEST
            return f"你亲自参加且有公开骰据的最近一次对抗中，{score}。{verdict}。",ability_sources.proof({"op":"contest"},[library.read(ref)])
    return ("你的见闻里还没有可核对的声音模仿对抗。" if voice else "你的见闻里还没有一场可核对双方公开骰据的对抗。"),[]


def verify_scene(draft,rolls):
    games=list(pairs(rolls))
    if len(games)!=1:return
    row=games[0][0];names=row.get("contest_names",{})
    winner=row.get("contest_winner")
    for line in re.split(r"[。！？!?；;，,\n]",draft.get("observations","")):
        if re.search(r"假如|如果|要是|下次|上次|原以为|差点|似乎|以为|未能|没有|并未|没能|谁|[“「]",line):continue
        tie=bool(re.search(r"(?:这场|双方|比赛|两人|结果|你们)(?:对抗|较量|竟|最后|最终|是|打成|打了个|打了|成了|为)*平(?:局|手)|双方打平",line))
        wrongful=[n for k,n in names.items() if k!=winner]+(["你"] if row.get("contest_actor")=="hero" and winner!="hero" or row.get("contest_opponent")=="hero" and winner!="hero" else [])
        declares=lambda n:re.search(re.escape(n)+r"(?:最后|抢先|最先|率先|首先|先|最终|成功|抢得先机|赢得了这场比赛)*(?:胜出|获胜|赢了|赢得比赛|抢到了|抢到手|第一个抓住|先抓住|率先抓住|先摘下)",line)
        if (winner and tie) or any(declares(n) for n in wrongful):
            raise ValueError("按本轮两人的检定总值叙述比赛。"+(names.get(winner,"胜者")+"胜出。" if winner else "双方平手，维持对抗前的状态。"))
