"""Plain speech for measuring jumps and practising a single move in a quiet scene."""
from engine import checks
from engine import initiative
from engine import rules_conditions
from engine import rules_divination
from engine import rules_silence
from engine import transactions
import re
from copy import deepcopy

from engine import rules_mobility as m
from engine.rules_mobility import NUM, number
from dm import interaction_protocol as proto


def _targets(label,state):
    if not label:return ["hero"]
    names={"自己":"hero","我自己":"hero","自身":"hero","我":"hero","主角":"hero"}
    if "companion" in state["party"]:names["同伴"]="companion"
    for key,c in state["party"].items():
        if c["name"] in names and names[c["name"]]!=key:return None
        names[c["name"]]=key
    parts=re.split(r"和|与|、",label)
    return [names[p] for p in parts] if all(p in names for p in parts) else None


def parse(text,state):
    q=text.strip().strip("。！？?!").replace(" ","").replace("，",",")
    prior=re.fullmatch(rf"我?(?:沿|顺着)(?:刚才的助跑方向|刚才的方向|原方向)(?:直接)?(?:起跳[,，]?)?(跳远|跳高)({NUM})尺",q)
    if prior:
        approach=state.get("combat",{}).get("budgets",{}).get("hero",{}).get("jump_approach",0)
        return {"op":"jump","kind":"long" if prior[1]=="跳远" else "high","feet":number(prior[2]),
                "prior_run":True,"direction":-1 if approach<0 else 1}
    if v:=re.fullmatch(rf"我?(?:现在)?(?:(?:用|消耗)(?:一个)?(?P<rank>{NUM})环(?:法术位)?)?(?:(?:对|给|为)(?P<who>[^,]{{1,35}}?))?(?:施放|施展|释放)(?:一次)?(?P<spell>跳跃术|大步奔行)(?:给(?P<after>[^,]{{1,35}}))?",q):
        ids=_targets(v["after"] or v["who"],state)
        if ids is None:return
        return {"op":"cast","spell":v["spell"],"targets":ids,**({"rank":number(v["rank"])} if v["rank"] else {})}
    v=re.fullmatch(rf"我?(?:(?:想|要|来)?(?:在平地(?:上)?|在空地(?:上)?)?(?:试着|试试|练习|实测)?(?:一次)?)"
                   rf"(?:(?:用|使用|发动)飞檐走壁(?:选择|选)?(?P<wind>疾走|撤离)[,再然后]*)?"
                   rf"(?:(?P<dash>先疾走)[,再]*)?(?:(?:先)?助跑(?P<run>{NUM})尺[,再然后立刻]*)?"
                   rf"(?P<stand>立定|原地)?(?P<dir>向前|向后)?(?P<kind>跳远|跳高)(?P<feet>{NUM})尺",q)
    if v:
        if v["stand"] and v["run"]:return
        return {"op":"jump","kind":"long" if v["kind"]=="跳远" else "high","feet":number(v["feet"]),**({"wind":"dash" if v["wind"]=="疾走" else "disengage"} if v["wind"] else {}),
                "runup":number(v["run"]) if v["run"] else 0,"direction":-1 if v["dir"]=="向后" else 1,"dash":bool(v["dash"])}
    if v:=re.fullmatch(r"我?(?:用|使用|发动)飞檐走壁[,选用执行]*(疾走|撤离)",q):
        return {"op":"step_wind","mode":"dash" if v[1]=="疾走" else "disengage"}


def jump_and_gesture(text,state):
    from dm import party_witnesses
    companion=state["party"].get("companion")
    if not companion or companion.get("status")!="alive" or rules_divination.where(state,"companion") is None:return
    place=state.get("scene_location","")
    if not all(party_witnesses.senses(state,key,place,{"sight"}) for key in ("hero","companion")):return
    if any(rules_conditions.all_names(state["party"][key])&{"隐形","隐形术","高等隐形术"} for key in ("hero","companion")):return
    if rules_conditions.all_names(companion)&(rules_conditions.INCAPACITATED|{"目盲"}):return
    named="(?:"+re.escape(companion["name"])+"|同伴)"
    q=text.strip("。！？?! ").replace("，",",")
    q=re.sub(rf"^我(?:想|要)?(?:和|跟){named}(?:玩个|做个|试个)(?:默契)?(?:游戏|练习|暗号)[。,]", "",q)
    parts=re.fullmatch(rf"(.+?)[,。](?:(?:落地|站稳)(?:后|时))?(?:然后|再|回头|转身|我|轻轻)*"
                       rf"(?:向|朝|冲|对){named}(?:挥挥手|挥手|招招手|招手|微笑|点点头|点头|眨眨眼)"
                       rf"(?:[,。](?:想)?看看?(?:她|他|同伴|{named})(?:会)?(?:如何|怎么)(?:回应|反应))?",q)
    if parts:
        op=parse(parts[1],state)
        if op and op["op"]=="jump":return op


def gesture_scene(ctx,plan,public,state):
    from llm import deepseek
    from dm import party_witnesses
    from dm import player_languages
    ops=plan.get("ops",[])
    if not plan.get("jump_gesture") or len(ops)!=1 or ops[0].get("op")!="jump":return
    if not jump_and_gesture(ctx.get("输入",""),state):return
    hero,other=(state["party"][k] for k in ("hero","companion"))
    place=ctx["当前地点"]
    shared={player_languages.family(v) for v in hero.get("languages",[])} & {player_languages.family(v) for v in other.get("languages",[])}
    speaks=bool(shared and party_witnesses.senses(state,"hero",place,{"hearing"}) and rules_silence.sound_reaches(state,"companion","hero"))
    gestures={"点头":"点了点头","挥手":"挥手回应","挑眉":"挑了挑眉","微笑":"朝你笑了笑","耸肩":"耸了耸肩","摇头":"轻轻摇了摇头"}
    payload={"玩家原话":ctx["输入"],"在场地点":place,"玩家":hero["name"],"已发生":public,"同伴":other["name"],
             "同伴的性格":other.get("roleplay",{}),"同伴亲历":party_witnesses.dialogue(ctx.get("近期对话",[]),state,"companion"),
             "手势选项":list(gestures),"能听懂台词":speaks}
    answer=deepseek.ask("你扮演场上的队友，回应玩家刚做的手势。返回 JSON，gesture 选一项手势；line 是你此刻想亲口对玩家说的一句自然中文，可留空。可以有自己的趣味和态度。只写当下回应；实际位移、道具、剧情和其他人的行为由游戏结算。",
                        payload,stage="同伴回应手势",max_tokens=240)
    hand=gestures.get(answer.get("gesture"),gestures["点头"])
    spoken=answer.get("line")
    line=spoken.strip().strip("“”「」\"") if speaks and isinstance(spoken,str) else ""
    if len(line)>140 or re.search(r"[\n\r“”「」*（）]",line):line=""
    reaction=f"{other['name']}{hand}"+(f"：“{line}”" if line else "。")
    scene="\n".join(public)+"\n\n"+reaction
    minutes=round(max(0,state["minutes"]-ctx.get("权威角色与战局",{}).get("minutes",state["minutes"])),2)
    return {"observations":scene,"minutes":minutes,"location":place,"canonical_scene":True,
            "memories":[{"kind":"event","audience":"hero","topic":"和"+other["name"]+"的跳跃练习","text":reaction,"source":"现场","witness":reaction}]}


def checkpoint(text,state,world,recent):
    hero=state.get("party",{}).get("hero")
    if not hero:return
    q=text.strip().strip("？?！!。").replace(" ","")
    from books.library import AMMO_ALIASES
    ammo_name=r"(?:箭矢|箭支|箭|弩箭|弩矢|吹矢|投石索弹丸)"
    quantity=re.fullmatch(rf"(?:战斗结束后|战后)?我?(?:现在|这里)?(?:可以|还能|能)?(?:回收|找回|捡回)(?:多少|几)(?:支|枚|发)?(弹药|{ammo_name})",q)
    if quantity:
        source,quote=m.evidence("phb:r146-790")
        reply="按《玩家手册》，战斗结束后可以花一分钟搜索战场，回收一半消耗的弹药。"
        stock=state.get("battlefield_ammo",{}).get(state.get("scene_location",""),{}).get(hero["id"],{})
        name=quantity[1]
        name=AMMO_ALIASES.get(name,name)
        count=sum(stock.values()) if name=="弹药" else stock.get(name,0)
        reply+=f"按此地目前的消耗与回收记录，你尚可找回{name} × {count}。"
        if state["combat"].get("active"):reply+="当前仍在战斗中，结束后才能搜寻。"
        return {"state":state,"world":world,"sources":[source],"evidence":[quote],"plan":{},"outcomes":[],"fixed_reply":reply}
    recovery=re.fullmatch(r"我?(?:花(?:费)?一?分钟)?(?:搜索|搜寻|打扫)?(?:战场)?[，,]?(?:回收|找回|捡回)(?:我|自己)?(?:刚才|战斗中)?(?:用掉|消耗|射出)?的?(全部弹药|弹药|"+ammo_name+r"(?:(?:和|及|、)"+ammo_name+r")*)",q)
    if recovery and not text.strip().endswith(("？","?")):
        source,quote=m.evidence("phb:r146-790")
        base={"state":state,"sources":[source],"evidence":[quote],"plan":{},"outcomes":[],"rolls":[]}
        names=recovery[1]
        items=None if names.endswith("弹药") else [AMMO_ALIASES.get(name,name) for name in re.split("和|及|、",names)]
        try:lines=transactions.apply(state,[{"op":"recover_ammo","items":items}])
        except ValueError as exc:return {**base,"world":world,"fixed_reply":str(exc)}
        draft={"observations":lines[0],"location":world["location"],"minutes":1,"canonical_scene":True,"memories":[]}
        return {**base,"plan":{"ops":[],"road_scene":draft,"intrinsic_time_only":True},"outcomes":lines}
    fall=re.fullmatch(rf"(?:如果|假如)?(?P<who>我|主角|同伴)?(?:从(?P<height>{NUM})尺(?:高|高处)?(?:坠落|掉下去|摔下来)|(?:坠落|下坠)(?P<distance>{NUM})尺)[，,]?(?:会|要|通常会)?(?:受到|受|有|掷)?(?:多少伤害|多少点伤害|几颗伤害骰|几个伤害骰)",q)
    if fall:
        height=number(fall["height"] or fall["distance"])
        count=min(20,height//10)
        source,quote=m.evidence("phb:r183-705")
        damage=f"{count}d6 钝击伤害" if count else "0 点坠落伤害"
        reply=f"按普通坠落规则，从 {height} 尺高处落地的基础伤害为 {damage}。每满 10 尺计 1d6，上限 20d6。承受坠落伤害的生物着地时倒地。"
        sources,proof=[source],[quote]
        key="companion" if fall["who"]=="同伴" else "hero"
        card=state["party"].get(key,{})
        level=card.get("class_levels",{}).get("武僧",card.get("level",0) if card.get("class")=="武僧" else 0)
        if fall["who"] and count and level>=4:
            feature,citation=m.evidence("phb:r78-1676")
            sources.append(feature)
            proof.append(citation)
            reply+=f" {card['name']}有 {level} 级武僧职业等级，可在承受坠地伤害时用反应发动轻身坠，减少 {5*level} 点伤害。"
            try:
                initiative.spend(deepcopy(state),key,"reaction")
            except ValueError as exc:
                reply+=f" 按当前状态无法使用这次反应（{exc}）。"
        return {"sources":sources,"evidence":proof,"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":reply}
    breath=re.fullmatch(
        r"(我|主角|同伴)(?:现在|目前)?(?:最多|通常|一般)?(?:能|可以)?"
        r"(?P<water>在水下|在水中|潜水时)?(?:通常|最多|一般)?(?:能|可以)?"
        r"(?:憋气|闭气|屏息)(?:多久|多长时间|几分钟)",q)
    if breath:
        card=state["party"].get("companion" if breath[1]=="同伴" else "hero")
        if not card:return
        source,quote=m.evidence("phb:r183-817")
        modifier=checks.mod(card,"con")
        duration=f"{1+modifier} 分钟" if modifier>=0 else "30 秒"
        reply=(f"按通常的闭气规则，{card['name']}的体质调整值为 {modifier:+d}，可以闭气 {duration}。"
               f"空气耗尽后还能坚持 {max(1,modifier)} 轮，随后一回合开始时生命值降为 0，陷入濒死。"
               "恢复呼吸前无法回复生命值，也无法稳定伤势。")
        sources,proof=[source],[quote]
        if breath["water"] and "水生适应" in rules_conditions.all_names(card):
            from dm import simple_cast
            spell,spell_proof=simple_cast.evidence("变身术",{"op":"cast"})
            sources.append(spell)
            proof.extend(spell_proof)
            reply=f"{card['name']}当前的水生适应允许在水下正常呼吸。若主动闭气，或效果结束后需要闭气：\n"+reply
        return {"sources":sources,"evidence":proof,"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":reply}
    if not m.related(text):return
    if re.fullmatch(r"(?:我|我的|主角|同伴)(?:现在|目前|通常|助跑|立定|原地|的|能|可以|最远|最高|能够|实际)*(?:跳多远|跳多高|跳多远[、，和又能]*跳多高|跳远距离是多少|跳高高度是多少|跳跃距离是多少|跳远和跳高各是多少|助跑和立定能跳多远)",q):
        key="companion" if q.startswith("同伴") else "hero"
        if key not in state["party"]:return
        refs=[m.evidence(sid) for sid in m.references(state,key)]
        return {"sources":[v for v,_ in refs],"evidence":[v for _,v in refs],"state":state,"world":world,
                "plan":{},"outcomes":[],"fixed_reply":m.description(state,key)}
    op=parse(q,state)
    gesture=False
    if not op and not state["combat"].get("active"):
        op=jump_and_gesture(q,state)
        gesture=op is not None
    if not op or hero.get("travel_separated") or state.get("bardic_pending") or state.get("spell_die_pending"):return
    from dm import simple_cast
    if not state["combat"].get("active") and not simple_cast.quiet_scene(state,world,recent):return
    if world["location"]=="冒险启程前" and op["op"]!="cast":return
    name=op.get("spell")
    ids=[m.REF[name]] if name else [m.MONK] if op["op"]=="step_wind" else m.references(state,"hero")
    if op.get("wind") and m.MONK not in ids:ids.append(m.MONK)
    refs=[m.evidence(sid) for sid in ids]
    sources=[v for v,_ in refs];proof=[v for _,v in refs]
    before=len(state["rolls"]);start=state["minutes"];previous_jump=hero.get("last_jump")
    base={"sources":sources,"state":state,"recall":""}
    try:
        out=transactions.apply(state,[op],sources,user_request=text)
    except ValueError as e:
        return {**base,"world":world,"plan":{},"evidence":proof,"outcomes":[],"fixed_reply":str(e)}
    line="\n".join(out)
    landed=state["party"]["hero"].get("last_jump")
    if gesture and landed and landed!=previous_jump and landed.get("success"):
        # Keep the physical receipt at the normal initiative checkpoint. The
        # scene director handles the companion's unscripted reply and memories.
        return {**base,"plan":{"ops":[op],"verified":proof,"citations":[s["id"] for s in sources],
                             "intrinsic_time_only":True,"jump_gesture":True},
                "outcomes":out,"rolls":state["rolls"][before:]}
    draft=proto.make_road_scene(
        line, world["location"], minutes=round(state["minutes"]-start,2),
        topic=name or ("跳跃" if op["op"]=="jump" else m.WIND),
    )
    return {**base,"plan":{"ops":[op],"verified":proof,"citations":[s["id"] for s in sources],"road_scene":draft,
                         "intrinsic_time_only":True},"outcomes":out,"rolls":state["rolls"][before:]}


def _scene_override(ctx, plan, public, rolls, state):
    if plan.get("jump_gesture"):
        return gesture_scene(ctx, plan, public, state)
    return None


SPEC = proto.InteractionSpec(
    name="mobility", category="tactic", checkpoint=checkpoint, uses_history=True,
    scene_override=_scene_override, scene_phase="pre_world",
)
