from engine import scene_coordinates as geo
from engine import rules_conditions
from engine import rules_sleep
from engine import transactions
from adventures import hooks as adventure_hooks
"""Resolve unambiguous, witnessed berry handoffs and meals between nearby party members."""
import re

from books import library
from engine.trade import _number
from engine import rules_goodberry as berry
from dm import interaction_protocol as proto
from dm import simple_cast, text_match

_NEGATIVE_TERMS = (
    "不想", "不愿", "不同意", "拒绝", "不肯", "不收", "别给", "别吃", "不要给", "不要吃",
    "不吃", "先别", "先放着", "等会儿再", "以后再", "还没答应", "还没同意", "没有同意", "没同意",
)
_BERRY_NOUNS = ("神莓", "浆果", "莓果")
_HEDGE_TERMS = ("也许", "如果", "除非", "可能", "才考虑", "要是", "是否", "问")
_TENSION_TERMS = (
    "正在争执", "正争执", "正在争吵", "正争吵", "正在对峙", "正对峙", "正在谈判", "正谈判",
    "正在威胁", "正威胁", "正在逼问", "正逼问", "正在追杀", "正追杀", "正在交战", "正交战",
    "剑拔弩张", "突然闯入", "突然遇袭", "拔剑相向", "兵刃相向",
)


NUM=r"(?:[0-9]{1,3}|[零一二两三四五六七八九十百]{1,4})"
UNIT=r"[枚颗粒个]"
FRUIT=r"(?:神莓|魔法浆果|那种浆果|浆果|莓果|果子)"
QTY=rf"(?P<qty>{NUM}){UNIT}(?P<fruit>{FRUIT})?"
NEAR=r"(?:在)?(?:身旁的|旁边的|身边的|面前的)?"
POCKET=rf"(?:从(?:我的|自己的)?(?:行囊|背包|袋子|口袋)里?|从(?:刚收好的|刚做好的)?(?:那|这)(?P<batch>{NUM}){UNIT}(?:{FRUIT})?里)"
HAND=r"(?:递给|交给|送给|分给|给)"
STORE=r"(?:[，,]?(?:让|请)[她他]先收(?:好|着)|[，,]?请[她他]收下)?"
MEAL=r"(?:现在)?(?:花一个动作|用一个动作)?(?:亲自|自己)?(?:吃下|吃掉|咽下|服用|吃)"
KEEP=rf"(?:[，,。]?(?:[她他我]|把|将)?(?:留好另(?P<keep>{NUM}){UNIT}|另(?P<saved>{NUM}){UNIT}留好|留下另(?P<left>{NUM}){UNIT}))?"
AGENT_QUOTE=re.compile(r"(?:你|玩家|我)(?:曾经?|刚才|坚持|反复)?(?:说|声称|谎称|宣称|转述|保证|猜测|认为)|听说|据说|假装|假设|骗|冒充")


def parse(text,state):
    party=state.get("party",{});partner=party.get("companion",{}).get("name")
    if len(text)>110:return None
    name=r"(?:"+re.escape(partner)+r"|我的同伴|同伴)" if partner else None
    line=text.strip().rstrip("。！!").replace(" ","")
    dst=f"{NEAR}{name}"
    for pattern in (
        rf"我(?:{POCKET})?(?:取出|拿出|把|将|分出)?{QTY}[，,]?{HAND}{dst}{STORE}",
        rf"我{HAND}{dst}{QTY}{STORE}"):
        m=re.fullmatch(pattern,line)
        if partner and m:
            return ({"op":"berry","mode":"give","actor":"hero","target":"companion","quantity":_number(m["qty"])},
                    m["fruit"],_number(m.groupdict()["batch"]) if m.groupdict().get("batch") else None,0)
    source=r"(?:我手里(?:的)?|自己手里(?:的)?|她手里(?:的)?|他手里(?:的)?|其中(?:的)?|手里(?:的)?)?"
    for start,actor in (("我","hero"),(rf"我(?:示意|提醒){name}","companion")):
        if actor=="companion" and not partner:continue
        m=re.fullmatch(rf"{start}{MEAL}{source}{QTY}{KEEP}",line)
        if m and _number(m["qty"])==1:
            reserve=_number(m["keep"] or m["saved"] or m["left"] or "0")
            return ({"op":"berry","mode":"eat","actor":actor},m["fruit"],None,reserve)
    return None


def recent_fruit(recent,state,actor,place):
    """A pronoun must point to the last visible physical transfer or creation, not player dialogue."""
    m=next((m for m in reversed(recent) if m.get("role")=="assistant"),{})
    if m.get("scene_place")!=place or not any(h.get("id")==berry.REF for h in m.get("evidence",[])):return False
    c=state["party"][actor]
    if m.get("witness_version") and m.get("witnessed_for",{}).get("hero")!=state["party"]["hero"]["id"]:return False
    lines=m.get("rolls",[])
    if not lines or not all(isinstance(line,str) and berry.ITEM in line for line in lines):return False
    who=re.escape(c["name"])
    if not any(re.search(who+r"手中出现\d+枚神莓|交给"+who+r"\d+枚神莓",line) for line in lines):return False
    # If the same message also introduced other counted objects, the demonstrative needs a DM.
    for token in re.findall(NUM+r"(?:颗|枚|粒)([\u4e00-\u9fff]{1,14})",m.get("text","")):
        if not re.match(r"(?:[\u4e00-\u9fff]{1,7}的)?(?:神莓|浆果|莓果|果子)|(?:不(?:多|少|差|漏|剩)|没(?:有)?(?:多|少|剩)|枚|颗|粒|都|里|中|已经|还|给|在|收|留|放|递|进|是|就|被|捏|拿|吃|能|可|够|顶)",token):
            return False
    return True


def permitted(world,recent,state,mode):
    """Read the partner's latest clear assent or refusal at this scene."""
    p=state["party"]["companion"]["name"];hero=state["party"]["hero"]["name"]
    place=world["location"];epoch=world.get("epoch",0);now=state["minutes"]
    here=all(m.get("scene_place",place)==place for m in recent[-6:] if m.get("role")=="assistant")
    lines=[]
    for m in world.get("memories",[]):
        if (m.get("kind") not in {"event","npc"} or not m.get("visible") or m.get("epoch",epoch)!=epoch or
                m.get("audience") in {"companion","dm","private"}):continue
        local=m.get("location",m.get("place"))==place or m.get("source")=="本次亲历 · "+place
        # Very recent public scene setup may precede the first chat turn's location-tagged receipt.
        setup=(here and not m.get("action") and not m.get("location") and not m.get("place") and
               0<=now-m.get("time",-100000)<=5 and hero in m.get("text","") and p in m.get("text",""))
        if local or setup:lines.append(m["text"])
    lines.extend(m.get("text","") for m in recent if m.get("role")=="assistant" and m.get("scene_place")==place and
                 (not m.get("witness_version") or m.get("witnessed_for",{}).get("hero")==state["party"]["hero"]["id"]))
    decision=False
    accept=re.compile(re.escape(p)+r"(?:点头)?(?:说|表示|答道|说道|答应|同意|愿意|主动接过|点头同意)")
    for text in lines:
        for scene in text_match.split_sentences(text):
            if p not in scene:continue
            if text_match.has_any(scene,_NEGATIVE_TERMS):decision=False;continue
            if AGENT_QUOTE.search(scene) or not accept.search(scene) or not text_match.has_any(scene,_BERRY_NOUNS):continue
            if text_match.has_any(scene,_HEDGE_TERMS):continue
            if mode=="give":
                if re.search(r"愿(?:意)?(?:接过|收下|接)|答应(?:接过|收下)|同意(?:接过|收下)|我(?:会|来|愿意)(?:收下|接过)",scene):decision=True
            elif re.search(r"(?:愿意|同意|答应|我会|我愿意)(?:自己|亲自)?(?:吃|服用)|等.{1,12}示意再(?:自己|亲自)?吃",scene):decision=True
    return decision


def quiet(state,world,recent):
    party=state.get("party",{})
    if set(party) not in ({"hero"},{"hero","companion"}):return False
    if any(c.get("travel_separated") or c.get("beast_companion") or c.get("effects") or
           c.get("status")!="alive" or rules_conditions.all_names(c)&rules_conditions.INCAPACITATED for c in party.values()):return False
    place=world["location"]
    if state.get("scene_location")!=place:return False
    positions=[rules_sleep.position(state,k) for k in party]
    if len(positions)>1 and (None in positions or geo.distance(positions[0],positions[1])>5):return False

    if adventure_hooks.for_campaign(state).has_encounter_context(state,place):return False
    names={c["name"] for c in party.values()}
    if any(text_match.has_any(m.get("text",""),_TENSION_TERMS) for m in recent[-2:] if m.get("role")=="assistant"):return False
    people={n:p for n,p in world.get("people",{}).items() if n not in names}
    mem=[m for m in world.get("memories",[]) if not (m.get("kind")=="npc" and any(m.get("topic","").startswith(n) for n in names)
         and not any(who in m.get("text","") for who in people) and not text_match.has_any(m.get("text",""),_TENSION_TERMS))]
    return simple_cast.quiet_scene(state,{**world,"people":people,"memories":mem},recent)


def checkpoint(text,state,world,recent):
    parsed=parse(text,state)
    last=recent[-1] if recent else {}
    pending=last.get("berry_meal_choice") if last.get("role")=="assistant" else None
    answer=text.strip().rstrip("。！!")
    if pending and pending["place"]==world["location"]:
        actor=pending["actor"]
        card=state.get("party",{}).get(actor,{})
        if card.get("id")==pending["id"]:
            if answer in {"不吃","先不吃","算了"}:
                return {"state":state,"world":world,"sources":[],"plan":{"ops":[]},"outcomes":[],
                        "fixed_reply":"这次先不吃，神莓仍在行囊里。"}
            if answer in {"吃","吃一枚","确认吃一枚","好"}:
                parsed=({"op":"berry","mode":"eat","actor":actor},berry.ITEM,None,0)
    if not parsed or not quiet(state,world,recent):return None
    op,noun,batch,reserve=parsed
    c=state["party"][op["actor"]];p=world["location"];stock=c.get("inventory",{}).get(berry.ITEM,0)
    if stock<op.get("quantity",1) or (batch is not None and stock!=batch):return None
    lots=c.get("goodberry_batches",[])
    if not lots or any(b["expires"]<=state["minutes"] for b in lots):return None
    if noun not in (berry.ITEM,"魔法浆果") and (len(lots)!=1 or not recent_fruit(recent,state,op["actor"],p)):return None
    if op["mode"]=="give" or op["actor"]=="companion":
        if not permitted(world,recent,state,op["mode"]):return None
    if reserve and stock-1<reserve:
        return {"state":state,"world":world,"sources":[],"evidence":[],"recall":"","plan":{"ops":[]},"outcomes":[],
                "berry_meal_choice":{"actor":op["actor"],"id":c["id"],"place":p},
                "fixed_reply":f"{c['name']}手里有{stock}枚有效神莓。吃一枚后只剩{stock-1}枚，无法留下{reserve}枚。这次还要吃一枚吗？"}
    h=library.read(berry.REF)
    clause=re.search(r"持有浆果的生物可用其动作吃下其中之一[^。]+。",h["text"])
    if not clause:return None
    sources=[h];proof=[{"id":h["id"],"title":h["title"],"quote":clause[0]}]
    if op["mode"]=="give":
        ref=library.read("phb:r190-519");quote="将一件物品递给另一名角色"
        if not ref or quote not in ref["text"]:return None
        sources.append(ref);proof.append({"id":ref["id"],"title":ref["title"],"quote":quote})
    plan={"ops":[op],"citations":[s["id"] for s in sources],"verified":proof,"intrinsic_time_only":True}
    start=len(state["rolls"]);minutes=state["minutes"]
    try:lines=transactions.apply(state,[op],sources,user_request=text,travel_context={"origin":p})
    except ValueError:return None
    line="\n".join(lines)
    plan["road_scene"]=proto.make_road_scene(
        line, p, minutes=round(state["minutes"]-minutes,2),
        topic="神莓的交接" if op["mode"]=="give" else "食用神莓",
        witnesses={k:c["id"] for k,c in state["party"].items()},
    )
    return {"sources":sources,"recall":"","state":state,"plan":plan,"outcomes":lines,"rolls":state["rolls"][start:]}


SPEC = proto.InteractionSpec(name="goodberry", category="spell", checkpoint=checkpoint, uses_history=True, phase="early_goodberry")
