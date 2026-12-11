"""Simple PHB 240 actions from player chat, with spell choice and evidence."""
from engine import rules_effects
from engine import transactions
import re
from books import library
from engine import rules_familiar as f
from dm import interaction_protocol as proto
from dm import simple_cast, text_match

_SCENE_INVESTIGATE_TERMS = ("有没有", "是否", "藏着", "找出", "发现什么", "偷听", "听到什么", "看看里面")

DIST=r"([0-9一二两三四五六七八九十百]+)"
FORM="|".join(sorted((*f.SHAPES,*f.SPECIAL,*f.ALIASES),key=len,reverse=True))
SPIRIT="|".join(sorted(f.KINDS,key=len,reverse=True))


def parse(text):
    from engine.trade import _number
    sentence=text.strip().rstrip("。！!").replace("「获得魔宠」",f.NAME)
    role="companion" if sentence.startswith("让同伴") else "hero"
    body=re.sub(r"^(?:让同伴|我(?:想要|想|要)?)","",sentence)
    placement=r"(?:[，,]\s*(?:让它)?(?:出现在|在)(?:我)?(?:前方|身前)"+DIST+r"尺(?:的)?(?:空地|空位|空处|处)?)?"
    casting=re.fullmatch(r"(?:用|以)?(仪式)?(?:方式)?(?:施放|施展|重施|重新施放)(?:获得|寻找)魔宠(?:[，,]\s*(?:选择|选|形态选)?("+FORM+r")(?:形态)?(?:[，,]\s*(?:类型|种类|精魄)?(?:选|为)?("+SPIRIT+r"))?)?"+placement,body)
    if casting:
        return {"op":"cast","actor":role,"spell":f.NAME,"ritual":bool(casting[1]),"form":casting[2],"spirit":casting[3],
                **({"point_offset":_number(casting[4])} if casting[4] else {})}
    base={"op":"familiar","actor":role}
    strike=re.fullmatch(r"(?:在)?攻击动作(?:中|时)放弃(?:其中)?一次攻击[，,](?:让|使)(?:我的)?魔宠(?:用|使用)反应(?:对|向)([^，。！？]{1,24}?)(?:发动|使用|施展)([^，。！？]{1,25})",body)
    if strike:return {**base,"mode":"chain_attack","named_target":strike[1],"weapon":strike[2]}
    voiced=re.fullmatch(r"(?:通过|借)(?:我的)?魔宠(?:用我的声音)?(?:说|说道)[：:]?[「“]([^」”]{1,200})[」”]",body)
    if voiced:return {**base,"mode":"voice","message":voiced[1]}
    modes={"senses":r"(?:用|通过|借用|切换到)(?:我的)?魔宠(?:的)?(?:感官|眼睛和耳朵|视听)(?:观察周围)?",
           "pocket":r"(?:用一个动作)?(?:暂时解散|暂时收回|暂时遣散)(?:我的)?魔宠",
           "release":r"(?:用一个动作)?(?:永久解散|永久遣散)(?:我的)?魔宠",
           "return":r"(?:用一个动作)?(?:召回|唤回|重新召回)(?:我的)?魔宠"+placement,
           "telepathy":r"(?:与|和)(?:我的)?魔宠(?:心灵交流|进行心灵交流|建立心灵交流)"}
    for mode,pattern in modes.items():
        if m:=re.fullmatch(pattern,body):
            return {**base,"mode":mode,**({"permanent":True} if mode=="release" else {}),
                    **({"point_offset":_number(m[1])} if mode=="return" and m[1] else {})}
    movement=re.fullmatch(r"(?:命令|让|叫)(?:我的)?魔宠(?:向|往)?(前|后)(飞|走|游|爬)(?:行)?"+DIST+r"尺",body)
    if movement:return {**base,"mode":"order","order":{"action":"move","mode":{"飞":"fly","走":"walk","游":"swim","爬":"climb"}[movement[2]],"feet":_number(movement[3])*(1 if movement[1]=="前" else -1)}}
    if re.fullmatch(r"(?:指挥|命令|让|叫)(?:我的)?魔宠(?:在(?:它)?自己的回合)?(?:执行|采取|使用)?(?:回避|闪避)(?:动作)?",body):
        return {**base,"mode":"order","order":{"action":"dodge"}}
    return None


def evidence(op):
    hit=library.read(f.REF);body=hit["text"]
    mode=op.get("mode")
    start,end={"pocket":("你可以用一个动作暂时","你不能同时"),"release":("你可以用一个动作暂时","你不能同时"),
               "return":("暂时解散时","你不能同时"),"senses":("此外，你还可以用一个动作","你可以用一个动作暂时"),
               "telepathy":("你的魔宠在你身边","此外，你还可以"),"order":("你的魔宠可脱离","魔宠的 HP")}.get(mode,("法术成分","你的魔宠可脱离"))
    a=body.index(start);quote=body[a:body.index(end,a)].strip()
    return hit,{"id":f.REF,"title":hit["title"],"quote":quote}


def checkpoint(text,state,world,recent):
    if "魔宠" not in text:return None
    op=parse(text)
    if not op:return None
    combat=state["combat"]
    dodge_order=op.get("order",{}).get("action")=="dodge"
    if dodge_order and not combat.get("active"):return None
    combat_order=dodge_order and combat["order"][combat["index"]]==op["actor"]
    if not combat_order and op.get("mode")!="chain_attack" and not simple_cast.quiet_scene(state,world,recent):return None
    if op["actor"] not in state["party"]:return None
    if not state.get("scene_location"):state["scene_location"]=world["location"]
    hit,proof=evidence(op);start=len(state["rolls"])
    if name:=op.pop("named_target",None):
        matches=[uid for uid,c in rules_effects.all_units(state).items() if c["name"]==name and not c.get("concealed") and f.point(state,uid) is not None]
        if len(matches)!=1:return None
        op["target"]=matches[0]
    sources=[hit];evidence_rows=[proof]
    role=state["party"][op["actor"]];mode=op.get("mode")
    if mode=="chain_attack" or op.get("form") in (*f.SPECIAL,"小仙灵","小恶魔"):
        source=library.read(f.CHAIN_REF);sources.append(source)
        a=source["text"].index("此外，当") if mode=="chain_attack" else source["text"].index("施展该法术时")
        evidence_rows.append({"id":f.CHAIN_REF,"title":source["title"],"quote":source["text"][a:].strip()})
    if mode=="voice" or mode in {"telepathy","senses"} and f.voice(role):
        source=library.read(f.VOICE_REF);sources.append(source)
        evidence_rows.append({"id":f.VOICE_REF,"title":source["title"],"quote":source["text"][source["text"].index("只要你与你的魔宠"):].strip()})
    if "point_offset" in op:op["point"]=(f.point(state,op["actor"]) or 0)+op.pop("point_offset")
    plan={"ops":[op],"verified":evidence_rows,"citations":[h["id"] for h in sources],"intrinsic_time_only":True}
    base={"sources":sources,"recall":"","state":state,"world":world,"plan":plan,"evidence":evidence_rows}
    history=[m["text"] for m in recent if m.get("role")=="assistant" and m.get("scene_place")]
    try:out=transactions.apply(state,[op],sources,user_request=text,travel_context={"origin":world["location"],"witnessed_transfers":history})
    except ValueError as exc:return {**base,"plan":{"ops":[]},"fixed_reply":str(exc),"outcomes":[]}
    return {**base,"outcomes":out,"rolls":state["rolls"][start:]}


def scene(ctx,plan,lines,state):
    ops=plan.get("ops",[])
    if not ops or not all(o.get("op")=="familiar" or o.get("op")=="cast" and o.get("spell")==f.NAME for o in ops):return None
    if text_match.has_any(ctx.get("输入",""),_SCENE_INVESTIGATE_TERMS):return None
    return proto.make_road_scene("\n".join(lines),ctx.get("当前地点",state.get("scene_location","")),memories=[])


def vantage(ctx,plan,state):
    """Scope narration of a borrowed view to the familiar's own location."""
    checks=[o for o in plan.get("ops",[]) if o.get("op")=="check" and o.get("via_familiar")]
    if not checks:return ctx
    owner=checks[0].get("actor","hero");card=state["party"].get(owner,{})
    p=card.get("familiar",{});place=p.get("location")
    if not place:return ctx
    new={**ctx,"魔宠借感官":{"观察者":card["name"],"观察位置":place,"形态":p["form"],"实际感官":p["senses"],
        "范围":"仅叙述这个位置实际可见或可听的事物，不能读心、穿墙或识破没有外在迹象的秘密。"}}
    if place!=ctx.get("当前地点"):
        new.pop("此处原模组与实际变化",None)
        new["世界档案"]=[v for v in ctx.get("世界档案",[]) if v.get("visible") and v.get("location",v.get("place"))==place]
        new["主线与人物"]={};new["_prior_secrets"]={}
        new["资料摘录"]=[h for h in ctx.get("资料摘录",[]) if h.get("kind")!="campaign"]
        new["魔宠借感官"]["地点资料"]="如观察位置没有独立的现场记录，只交代能确认的感官和位置；主人的现场内容不能移用。"
    return new


SPEC = proto.InteractionSpec(
    name="familiar", category="spell", checkpoint=checkpoint, uses_history=True,
    triggers=("魔宠",),
    scene_override=lambda ctx, plan, public, rolls, state: scene(ctx, plan, public, state),
    scene_phase="post_world", context_adapter=vantage,
)
