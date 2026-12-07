from engine import checks
from engine import rules_conditions
from engine import rules_divination
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_images
from engine import campaign_hooks as adventure_hooks
"""PHB 251, Hex. A curse belongs to this caster and this incarnation of its target."""
import re

NAME="脆弱诅咒"
REF="phb:r251-0"
REMOVE="移除诅咒"
REMOVE_REF="phb:r271-1533"
ABILITIES={"str":"力量","dex":"敏捷","con":"体质","int":"智力","wis":"感知","cha":"魅力"}
SCHEMA="""脆弱诅咒 PHB251 以cast,spell:脆弱诅咒,target:场上可见生物ID,ability:str/dex/con/int/wis/cha选目标哪类属性检定劣势。本人攻击命中的每一击附带1d6黯蚀，与武器或攻击法术同次结算；不额外提交伤害、condition、check、book_binding。契约位/法术位及一次附赠动作由cast扣。先前确已归零的标记才可在后续本人回合用 {op:'hex_transfer',actor:'hero',target:'另一个可见目标'}，不另施法，不换所选属性。结束专注用end_concentration；对现有受术目标施放移除诅咒会清除这个法术。"""
CAST=re.compile(r"(?:施放|施展|用|施加|下|释放|施法).{0,10}(?:脆弱诅咒|脆弱咒)|(?:脆弱诅咒|脆弱咒).{0,10}(?:诅咒|标记)")
MOVE=re.compile(r"转(?:移|给|到|咒)|换(?:个|一个|到|给|成|目标)|移到|移给|重新标记")
HEX_WORD=re.compile(r"脆弱诅咒|脆弱咒|转咒")


def active(s,key):
    owner=s.get("party",{}).get(key,{})
    mark=s.get("hex_marks",{}).get(key)
    if mark and mark["owner_id"]==owner.get("id") and owner.get("concentration")==NAME and mark["until"]>s["minutes"]+1e-8:return mark
    return None


def owners(s,target):
    unit=rules_effects.all_units(s).get(target,{})
    return [k for k in s.get("hex_marks",{}) if (m:=active(s,k)) and m["target"]==target and m["target_id"]==unit.get("id")]


def effective(s,target):
    candidates=owners(s,target)
    return max(candidates,key=lambda k:s["hex_marks"][k]["order"],default=None)


def clear(s,key):
    s.get("hex_marks",{}).pop(key,None)


def disadvantage(s,target,ability):
    owner=effective(s,target)
    return owner is not None and active(s,owner)["ability"]==ability


def duration(rank):
    return 60 if rank<3 else 480 if rank<5 else 1440


def _validate_target(s,key,target):
    unit=rules_effects.all_units(s).get(target)
    checks.require(unit and unit.get("status") not in {"dead","escaped"},"脆弱诅咒须指定仍在场的生物。")
    here=rules_divination.where(s,key);there=rules_divination.where(s,target)
    checks.require(here is not None and there is not None,"需要本地点实际在场、已定位的受术目标。")
    dist=rules_exploration_magic.separation(here,there);checks.require(dist<=90,"诅咒目标超过90尺。")
    c=checks.actor(s,key);cn=rules_conditions.all_names(c);tn=rules_conditions.all_names(unit)
    true=rules_images.truesight(c)
    blind=rules_conditions.blindsight(c,cn)
    independent=bool(blind and dist<=blind)
    path=s.get("arcane_paths",{}).get(s.get("scene_location","")+"/"+c["id"],{}).get(target,{})
    if path.get("origin")==here and path.get("point")==there:
        barriers=path.get("path",{})
        checks.require(barriers.get("visible",True) and not any(b.get("inches",0)>0 for b in barriers.get("barriers",[])),"已有现场遮挡阻隔这一条施法路径。")
    hidden=unit.get("hidden_from") or ()
    checks.require(not unit.get("concealed") and key not in hidden,"无法锁定尚未发现的生物。")

    place=s.get("scene_location","")
    if not (independent or true and dist<=true):
        checks.require(adventure_hooks.for_campaign(s).allows_sight(s,key,place),"当前洞室里看不见目标。")
    checks.require(independent or "目盲" not in cn and not ({"隐形","隐形术","高等隐形术"}&tn and "妖火" not in tn and not (true and dist<=true or "识破隐形" in cn))
              and (true and dist<=true or not rules_exploration_magic.dark_line(s,key,target)),"脆弱诅咒须实际看见目标。")
    rules_conditions.check_hostility(s,key,[target])
    return unit


def chosen(op):
    raw=op.get("ability",op.get("hex_ability"))
    return next((k for k,v in ABILITIES.items() if raw in {k,v}),None) if isinstance(raw,str) else None


def cast(s,key,op,out,rank):
    target=op.get("target")
    checks.require(not op.get("targets") or op["targets"]==[target],"一次脆弱诅咒只选择一个目标。")
    who=_validate_target(s,key,target)
    ability=chosen(op);checks.require(ability,"施放时须选一种具有劣势的属性检定。")
    owner=checks.actor(s,key);s["hex_cast_order"]=s.get("hex_cast_order",0)+1
    until=round(s["minutes"]+duration(rank),2)
    owner["concentration_until"]=until
    s.setdefault("hex_marks",{})[key]={"owner_id":owner["id"],"target":target,"target_id":who["id"],
        "ability":ability,"rank":rank,"order":s["hex_cast_order"],"until":until,"source":REF}
    out.append(f"{owner['name']}诅咒了{who['name']}，选择{ABILITIES[ability]}属性检定；专注至多 {duration(rank)//60} 小时。")


def turn(s):
    if s.get("hex_marks"):s["hex_turn"]=s.get("hex_turn",0)+1


def reached_zero(s,target):
    for owner in owners(s,target):
        m=s["hex_marks"][owner]
        m.setdefault("zero",{"turn":s.get("hex_turn",0),"at":s["minutes"],"target_id":m["target_id"]})


def ready(s):
    return {k:(m["order"],m["target_id"]) for k,m in s.get("hex_marks",{}).items() if m.get("zero") and active(s,k)}


def transfer(s,op,out,at_start):
    key=op.get("actor","hero");target=op.get("target")
    m=active(s,key);checks.require(m and m.get("zero"),"先前目标尚无归零记录，或专注已结束。")
    checks.require(not any(k in op for k in ("ability","hex_ability","dc","damage","rank","minutes")),"转咒保留原先所选属性及持续时间。")
    unit=_validate_target(s,key,target)
    checks.require(m["target_id"]!=unit["id"],"转咒需要另一个生物。")
    checks.require(s.get("hex_turn",0)>m["zero"]["turn"] or not s["combat"].get("active") and
              (s["minutes"]>=m["zero"]["at"]+.09999 or at_start.get(key)==(m["order"],m["target_id"])),
              "目标归零以后，须等到后续的施法者回合。")
    initiative.spend(s,key,"bonus")
    if not s["combat"].get("active") and s["minutes"]<m["zero"]["at"]+.09999:initiative.clock(s,.1)
    checks.require(active(s,key),"原诅咒的专注已经到期。")
    m.pop("zero");m.update(target=target,target_id=unit["id"])
    out.append(f"{checks.actor(s,key)['name']}将脆弱诅咒转给{unit['name']}；仍选择{ABILITIES[m['ability']]}，继续原先的专注。")


def remove(s,target,key,out):
    a,b=rules_divination.where(s,key),rules_divination.where(s,target)
    checks.require(a is not None and b is not None and rules_exploration_magic.separation(a,b)<=5,"移除诅咒需要实际触及目标。")
    for owner in owners(s,target):rules_effects.stop_concentration(s,owner,out)
    out.append(checks.actor(s,target)["name"]+"身上的脆弱诅咒已被移除。")


def rider(s,key,target,out,critical):
    if not key or not s.get("hex_marks") or key!=effective(s,target):return 0
    return attacks.damage_roll(s,"1d6",out,NAME+"附加黯蚀",critical)


def guard(ops):
    for o in ops:
        if o.get("op") in {"ruling","effect","book_binding","book_progress","check","resource"}:
            checks.require(o.get("source") not in {NAME,REF} and o.get("name")!=NAME and not
                      (any(a.get("op")=="hex_transfer" or a.get("spell")==NAME for a in ops) and NAME in str(o.get("reason",""))),
                      "脆弱诅咒须由施法、实际攻击命中、属性检定或转咒来结算。")


def context(s):
    result={}
    for key in s.get("party",{}):
        if m:=active(s,key):
            unit=rules_effects.all_units(s).get(m["target"],{})
            result[key]={"目标":unit.get("name",m["target"]),"目标编号":m["target"],"检定属性":ABILITIES[m["ability"]],
                         "可在后续回合转咒":bool(m.get("zero")),"结束于分钟":m["until"]}
    return result


def relevant(s,text):
    return bool(HEX_WORD.search(text) or s.get("hex_marks") and ("诅咒" in text or "标记" in text and MOVE.search(text)))


def references(s,text):
    from books import library
    if not relevant(s,text):return []
    return [library.read(REF)]+([library.read(REMOVE_REF)] if REMOVE in text else [])


def scene(ctx,plan,public,s):
    ops=plan.get("ops",[])
    if not ops or not public:return None
    only=all(o.get("spell")==NAME or o.get("op")=="hex_transfer" for o in ops)
    if not only or re.search(r"顺便|然后|再问|观察|查看",ctx.get("输入","")):return None
    line="\n".join(public)
    return {"observations":line,"minutes":0,"location":ctx["当前地点"],"canonical_scene":True,
            "memories":[{"kind":"event","topic":"本次诅咒","text":line,"witness":line,"source":"现场","audience":"hero"}]}


ASK="这次诅咒要削弱哪一种属性检定？可选力量、敏捷、体质、智力、感知或魅力。"
ABILITY_CHOICE="|".join(ABILITIES.values())
def declared(text):
    explicit=re.findall(r"(?:选(?:择|定)?|削弱|针对|压制|指定|降低)(?:目标的|它的|他的|她的|其)?("+ABILITY_CHOICE+r")|("+ABILITY_CHOICE+r")(?:属性)?检定(?:具有|有|时具有|时有|受|吃)?(?:劣势|不利)",text)
    found={a or b for a,b in explicit}
    if len(found)==1:return next(k for k,v in ABILITIES.items() if v in found)
    return None


def question(text,state):
    if not CAST.search(text) or re.search(r"[？?]|如果|能否|可以.{0,8}[吗么]|如何|怎么|规则|介绍|为什么|暂不|不要|先不|施放过|上次|前次|哪一种|哪一项|什么时候",text):return False
    if declared(text) or re.search(ABILITY_CHOICE+"|代选|你选|替我选|你决定|随便",text):return False
    return any(NAME in c.get("spells",[]) for c in state["party"].values())


def followup(text,recent):
    if len(recent)<2 or recent[-1].get("text")!=ASK:return text
    answer=re.fullmatch(r"(?:就|那就|我)?(?:选|选定|选择)?("+ABILITY_CHOICE+r")(?:检定|属性)?[。！! ]*",text.strip())
    if answer and recent[-2].get("role")=="user":return recent[-2]["text"]+"，选"+answer[1]+"。"
    return text


def verify_choice(text,op):
    if text and (ability:=declared(text)):
        checks.require(chosen(op)==ability,"选择的属性必须与玩家指定的"+ABILITIES[ability]+"一致。")


def sheet(s,key):
    m=active(s,key)
    if not m:return None
    target=m["target"];known=s["party"].get(target) or s.get("enemies",{}).get(target,{})
    return {"name":NAME+" · "+known.get("name",target)+" · "+ABILITIES[m["ability"]]+(" · 可在后续回合转咒" if m.get("zero") else ""),"until":m["until"]}


def bind_rule_extensions(
    *, attacks_provider, initiative_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, initiative
    attacks = attacks_provider
    initiative = initiative_provider
