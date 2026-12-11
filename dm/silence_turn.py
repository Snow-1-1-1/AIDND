import re
from dm import text_match
from engine import rules_conditions
from engine import transactions
from engine.rules_silence import NAME, REF, active, contains, location, sound_reaches

_HAND_PARTS = ("指尖", "手指", "指腹", "手掌", "掌心", "手心")
_TAP_VERBS = ("敲", "踏", "跺", "拍", "叩")
_FLOOR_TERMS = ("地面", "石地", "石面", "地板", "石板")
_SOUND_TERMS = ("听", "声音", "声响")
_TOUCH_BLOCKS = ("有人", "敌", "门后", "门外", "远处", "脚步", "守卫", "暗门", "开门", "鉴别", "陷阱", "施法", "摧毁", "同伴", "移动", "走向")
_STONE_FACTS = ("石廊", "石地", "石板", "石面", "地板")


def checkpoint(text,s,world,recent):
    """Only a single, fully stated act at a quiet table can bypass the DM."""
    from dm.simple_cast import quiet_scene
    from books import library
    from dm import spell_case
    from books import spell_clauses
    card=s.get("party",{}).get("hero")
    if not card or not quiet_scene(s,world,recent) or card.get("travel_separated"):return None
    query=text.strip().strip("。！!")
    cast_match=re.fullmatch(r"我(?:要|想)?(?:以(?:自己|我自己|自身)为(?:圆心|中心)[，,]?)?(?:用(?:一枚|一个)?(?:二|2)环法术位|(?:以|用)?仪式(?:的方式)?)?(?:施放|施展|释放)沉默术(?:[，,]?(?:以(?:自己|自身)为(?:中心|圆心)|中心(?:选|定)在(?:我)?脚下))?",query)
    step=re.fullmatch(r"我(?:沿(?:原来的)?(?:战线|通道))?向(前|后)(?:走|退|移动)(\d+)尺",query)
    sound=re.fullmatch(r"我(?:在原地|原地)?(?:拍一下手|拍手|打个响指)[，,]?(?:只)?(?:听听|听)(?:我)?自己(?:能不能|能否|是否能)听(?:见|到)(?:声音|响声|掌声)?[？?]?",query)
    touch_trial=(not step and not sound and len(query)<220 and "我" in query
                 and text_match.has_any(query,_HAND_PARTS) and text_match.has_any(query,_TAP_VERBS)
                 and text_match.has_any(query,_FLOOR_TERMS) and text_match.has_any(query,_SOUND_TERMS)
                 and not text_match.has_any(query,_TOUCH_BLOCKS))
    facts=[m["text"] for m in world.get("memories",[]) if m.get("visible") and m.get("kind")=="event"
           and m.get("source")=="本次亲历 · "+world["location"] and m.get("epoch")==world.get("epoch")]
    if cast_match:
        op={"op":"cast","spell":NAME,"ritual":"仪式" in query}
    elif not any(row["place"]==world["location"] for row in active(s)):
        return None
    elif re.fullmatch(r"我(?:主动)?(?:结束|停止|放弃)(?:对)?沉默术(?:的)?专注",query):
        if card.get("concentration")!=NAME:return None
        op={"op":"end_concentration"}
    elif step:
        # A distance alone does not establish a safe route through an unexplored room.
        if not any(re.search(r"空旷|笔直.{0,6}通道|平直.{0,6}(?:走廊|石廊)|通畅可走",fact) for fact in facts):return None
        op={"op":"silence_walk","feet":int(step[2])*(1 if step[1]=="前" else -1)}
    elif sound:
        if location(s,"hero")[1] is None:return None
        op=None
    elif touch_trial and contains(s,*location(s,"hero")) and any(text_match.has_any(fact,_STONE_FACTS) for fact in facts):
        op=None
    else:return None
    ref=library.read(REF)
    if not ref:return None
    proof=[spell_case.exact_clause(ref,part["quote"]) for row in spell_clauses.clauses_for(NAME) for part in row["parts"]][:4]
    if not proof:return None
    plan={"ops":[op] if op else [],"verified":proof,"citations":[REF],"intrinsic_time_only":True}
    base={"sources":[ref],"recall":"","plan":plan,"state":s}
    if op:
        try:out=transactions.apply(s,[op],[ref],user_request=text,travel_context={"origin":world["location"]})
        except ValueError as exc:
            return {**base,"plan":{"ops":[]},"world":world,"fixed_reply":str(exc),"outcomes":[],"evidence":proof}
    elif touch_trial:
        from llm import deepseek
        experiment=deepseek.ask("把玩家描述的个人感官试验转为 JSON。foot_tap 表示玩家亲自用脚或靴跟敲地；hand_tap 表示用手敲地；contact 表示自己的手确实贴到身旁地面；other 表示还有未处理的行动、要推断远处的人或事、假设、隔着障碍或有其他参与者。四项布尔值。只判断输入语义。",
            {"玩家":text,"当地事实":"已亲历的石质或铺板通道","已核对的条文":ref["text"]},stage="现场感官试验",temperature=0,max_tokens=100)
        if (not isinstance(experiment,dict) or experiment.get("other") is not False or experiment.get("contact") is not True
                or not any(experiment.get(v) is True for v in ("foot_tap","hand_tap"))):return None
        action="靴跟敲下" if experiment.get("foot_tap") is True and "靴" in text else "脚落下" if experiment.get("foot_tap") is True else "手敲下去"
        out=[f"{action}时，你听不见敲击声。贴着地面的手指能感到坚硬的表面和按压的力道。"]
    else:
        if not sound_reaches(s,"hero","hero"):out=["双掌相触。你感觉到掌心的碰撞，耳边没有掌声。"]
        elif "耳聋" in rules_conditions.all_names(card):out=["双掌相触，你现在无法听见掌声。"]
        else:out=["双掌相触，你听见了自己的掌声。"]
    line="".join(out)
    plan["road_scene"]={"observations":line,"minutes":0,"location":world["location"],"canonical_scene":True,
                        "trail_witnesses":{"hero":card["id"]},"memories":[{"kind":"event","topic":NAME,
                        "text":line,"witness":line,"source":"现场","audience":"hero"}]}
    return {**base,"outcomes":out,"rolls":[]}
