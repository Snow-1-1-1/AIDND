"""PHB 256. A willing unarmored creature gains an alternative base AC."""
from engine import rules_familiar
from engine import characters
from engine import checks
from engine import initiative
from engine import rules_conditions
from engine import rules_divination
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_vigor
import re
from uuid import uuid4

from books import library

NAME="法师护甲"
REF="phb:r256-973"
SCHEMA="法师护甲 cast.target 是一个可接触的未着甲自愿生物，给他人施放时写 willing_targets，自己默认自愿。施法者用一个动作解散自己施放的法师护甲用 dismiss_mage_armor，target 是当初受术者，actor 是原施法者。"


def armor_line(card):
    ref=library.statblock_id(card.get("source",""))
    if not ref:return ""
    hit=library.read(ref+":1") or {}
    line=re.search(r"\*\*护甲等级\*\*([^\n]+)",hit.get("text",""))
    return line[1] if line else ""


def verify(state,op,request,ctx,spell=NAME):
    caster=op.get("actor","hero")
    target=op.get("target") or next(iter(op.get("targets") or []),caster)
    if spell==NAME and NAME in rules_effects.effect_names(checks.actor(state,target)):
        raise checks.ActionUnavailable("目标已在法师护甲保护下，未消耗法术位",caster,final=True)
    if target==caster:return
    agreed=checks.names(op.get("willing_targets",[]),"自愿目标")
    checks.require(target in agreed,"需要受术者本人愿意。")
    if target=="hero":
        decision=re.compile(r"我(?:现在|已经|还是|后来|最后|又)?(?P<no>不愿意|不同意|不接受|不允许|反悔|撤回同意|拒绝)|我(?:现在|最后)?(?:愿意|同意|接受|允许)|我(?:请|让|拜托)[^。！？]{0,15}(?:给我|对我|为我)")
        # A quoted line belongs to its speaker, including when the player
        # writes both sides of a conversation in a single message.
        speech=re.compile(r'(我(?:回答|答道|说|表示)[：:]?\s*)?(?:“([^”]*)”|「([^」]*)」|"([^"]*)")')
        direct=speech.sub(lambda m: (m[2] or m[3] or m[4] or "") if m[1] else " ",request)
        if re.search(r"[？?]\s*$|(?:吗|么)[。！\s]*$",direct):
            checks.require(False,f"请确认这次是否实际接受{spell}。")
        statements=list(decision.finditer(direct))
        if statements:
            checks.require(not statements[-1]["no"],f"你已明确拒绝接受这次{spell}。")
            return
    subject=checks.actor(state,target)
    if target in state["party"]:
        rows=[m["text"] for m in (ctx or {}).get("routes",[]) if isinstance(m.get("text"),str)]
        rows.append((ctx or {}).get("last_scene",""))
        relevant=[]
        refusal=r"拒绝|不愿|不肯|不同意|不答应|反悔|改口拒绝|撤回同意"
        for row in rows:
            previous=False
            for sentence in re.split(r"[。！？；\n]+",row):
                sentence=sentence.strip()
                explicit=subject["name"] in sentence and spell in sentence
                followup=previous and re.match(r"(?:随后|但|不过|接着|然后|可)?(?:她|他|"+re.escape(subject["name"])+r")",sentence)
                if explicit or followup and re.search(refusal,sentence):
                    relevant.append(sentence)
                previous=bool(explicit or followup)
        checks.require(relevant and re.search(r"愿意|同意|答应|点头|伸(?:出)?手|请你",relevant[-1])
                  and not re.search(refusal+r"|若|如果|除非|你(?:问|声称|假装)",relevant[-1]),
                  f"请先确认{subject['name']}在场并愿意接受{spell}。")
    else:rules_vigor.verify_willing(state,op,request,ctx,spell)


def protection(state,key,op,out,share):
    targets=op.get("targets") or []
    target=op.get("target") or (targets[0] if targets else key)
    checks.require(not targets or targets==[target],"法师护甲每次接触一个自愿目标。")
    subject=checks.actor(state,target)
    checks.require(subject.get("status")=="alive" and "昏迷" not in rules_conditions.all_names(subject),"这次接触需要一名能够自愿接受的生物。")
    checks.require(op.get("willing") is not False and (target==key or target in checks.names(op.get("willing_targets",[]),"自愿目标")),"请先确认受术者愿意接受法师护甲。")
    if target!=key:
        a,b=rules_divination.where(state,rules_familiar.origin(key,op)),rules_divination.where(state,target)
        checks.require(a is not None and b is not None and rules_exploration_magic.separation(a,b)<=5,"施法者需要能够实际触碰受术者。")
    uid=checks.actor(state,key)["id"]
    cast_id=uuid4().hex
    recipients=[target]+([share] if share and op.get("share") is True else [])
    for who in recipients:
        unit=checks.actor(state,who)
        line=armor_line(unit) if "armor" not in unit else ""
        if "armor" not in unit:
            checks.require(line,"需要查明这个生物的实际护甲。")
        checks.require(not unit.get("armor") and not any(n in line for n in characters.ARMOR),"目标正着甲。")
        fx={"name":NAME,"source":"PHB 256","ref":REF,"caster":key,"caster_id":uid,
            "cast_id":cast_id,"until":state["minutes"]+480}
        if "盾" in line:fx["shield_bonus"]=2
        unit["effects"].append(fx)
        rules_effects.refresh(unit)
        out.append(f"{unit['name']}受到法师护甲保护，当前 AC {unit['ac']}，持续 8 小时。")


def dismiss(state,op,out):
    actor=op.get("actor","hero")
    target=op.get("target",actor)
    owner=checks.actor(state,actor)
    unit=checks.actor(state,target)
    owned=[fx for fx in unit.get("effects",[]) if fx["name"]==NAME and fx.get("caster_id")==owner["id"] and fx.get("cast_id")]
    if op.get("cast_id"):owned=[fx for fx in owned if fx["cast_id"]==op["cast_id"]]
    checks.require(owned,"这个目标身上没有能够核实为你施放的法师护甲。")
    selected=owned[-1]["cast_id"]
    initiative.spend(state,actor,"action")
    if not state["combat"].get("active"):initiative.clock(state,.1)
    for who,card in rules_effects.all_units(state).items():
        if any(fx.get("cast_id")==selected for fx in card.get("effects",[])):
            rules_effects.remove(state,who,lambda fx:fx.get("cast_id")==selected)
    out.append(f"{owner['name']}解散了自己施放的法师护甲。{unit['name']}当前 AC {unit['ac']}。")
