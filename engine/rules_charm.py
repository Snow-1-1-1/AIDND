"""PHB 221/244. Social magic changes one creature's relation to one caster."""
from engine import characters
from engine import checks
from engine import rules_conditions
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_feat_support
from engine import rules_forms
from engine import rules_images
from engine import rules_sleep
from engine import rules_spell_hits
from engine import rules_thoughts
from functools import lru_cache
import re

from books import library

PERSON="魅惑人类"
FRIENDS="交友术"
REF={PERSON:"phb:r221-645",FRIENDS:"phb:r244-433"}
SCHEMA="""魅惑人类使用cast的target或targets列出实际可见类人生物。每环至多一个目标，每个距施法者及彼此不超过30尺；不可代选旁人。交友术在施法者自身维持专注，另用friend_target指定对其非敌对的具体生物；须有既存态度依据。城镇NPC可用已确证在场、具数据块及位置的姓名。法术及其结束不会代替请求对话、解锁秘密或保证成功。按书魔法结束后知情者为该目标；交友术使之针对施法者转为敌对，按既有性格在能行动时选择袭击或其他报复。在场观察不到的态度和发现请只用于该NPC。"""


def _unit(state,key):
    return rules_effects.all_units(state).get(key)


def grounded(state,ops,travel):
    """Materialize only an encounter counterpart with a previously documented stat block and position."""
    if not any(o.get("op")=="cast" and o.get("spell") in REF for o in ops):return ops
    people=(travel or {}).get("thought_people",{})
    locals_=rules_thoughts.locals_here(state,people)
    lookup={c["name"]:k for k,c in locals_.items()}
    def resolve(ref):
        if not isinstance(ref,str):return ref
        if _unit(state,ref):return ref
        known=[k for k,c in rules_effects.all_units(state).items() if c["name"]==ref]
        if len(known)==1:return known[0]
        key=lookup.get(ref,ref);person=locals_.get(key)
        if not person:return ref
        if key not in state["enemies"]:
            creature={**person,"species":person["name"],"max_hp":person["hp"],"awarded":False}
            original=library.statblock_id(creature["source"])
            if original:
                name=library.read(original)["title"].split(" · ")[-1].split("（")[0]
                if library.monster(name):creature["species"]=name
            state["enemies"][key]=creature
            state.setdefault("scene_positions",{}).setdefault(person["location"],{})[key]=person["point"]
            contacts=state.get("social_contacts",{})
            if ref in contacts and key not in contacts:contacts[key]=contacts.pop(ref)
        return key
    result=[]
    for op in ops:
        if op.get("op")=="cast" and op.get("spell") in REF:
            op=dict(op)
            op.pop("_social_temper",None)
            for name in ("target","friend_target"):
                if op.get(name):op[name]=resolve(op[name])
            if isinstance(op.get("targets"),list):op["targets"]=[resolve(t) for t in op["targets"]]
            if op["spell"]==FRIENDS and not op.get("friend_target"):
                ids=op.get("targets") or []
                if len(ids)==1 and op.get("target") in (None,ids[0]):
                    op["friend_target"]=ids[0];op.pop("targets",None);op.pop("target",None)
                elif not ids and op.get("target"):op["friend_target"]=op.pop("target")
            if op["spell"]==FRIENDS and (key:=op.get("friend_target")):
                name=(_unit(state,key) or {}).get("name",key)
                dossier=people.get(name,{})
                rows=dossier.get("当前事实") or list(dossier.get("facts",{}).values())
                for row in reversed(rows):
                    if row.get("field")!="性格" or not row.get("source") or not row.get("cause"):continue
                    if row.get("subject") not in ("暴力倾向","冲突反应","冲突时的反应"):continue
                    fact=row.get("fact","").strip("。 ")
                    if re.search("避免暴力|不诉诸暴力|不喜欢暴力|非暴力|不会攻击|不主动攻击",fact):mode="nonviolent"
                    elif re.search("有暴力倾向|倾向于暴力|惯以暴力|立即攻击|直接攻击|当场动手|立刻动手",fact):mode="violent"
                    else:continue
                    op["_social_temper"]={"mode":mode,"basis":fact,"source":row["source"]};break
        result.append(op)
    return result


def relation_key(s,key):
    unit=_unit(s,key)
    return unit.get("id",key) if unit else key


def current(s,caster,target,base=None):
    u=_unit(s,target);cid=relation_key(s,caster);tid=relation_key(s,target)
    if u and any(fx.get("name")=="魅惑" and fx.get("source")==PERSON and fx.get("caster_id")==caster and fx.get("social_caster",cid)==cid for fx in u.get("effects",[])):return "友善"
    relation=s.get("social_magic_memory",{}).get(tid,{}).get(cid,{})
    if relation.get("attitude"):
        session=s.get("social_contacts",{}).get(target,{}).get("session",{})
        changed=session.get("personal",{}).get(cid)
        return changed or relation["attitude"]
    if base is not None:return base
    contact=s.get("social_contacts",{}).get(target) or s.get("social_contacts",{}).get((u or {}).get("name")) or {}
    session=contact.get("session",{})
    if session.get("location")==s.get("scene_location","") and session.get("current"):return session["current"]
    if contact.get("baseline"):return contact["baseline"]
    if u and rules_feat_support.friendly(s,target) and rules_feat_support.friendly(s,caster):return "友善"
    if fighting(s,caster,target):return "敌对"
    return None


def fighting(s,caster,target):
    combat=s.get("combat",{})
    if not combat.get("active") or target not in combat.get("actors",[]):return False
    side=rules_feat_support.friendly(s,caster)
    return rules_feat_support.friendly(s,target)!=side and any(rules_feat_support.friendly(s,k)==side for k in combat["actors"] if _unit(s,k))


def _humanoid(s,key):
    kind=rules_spell_hits.current_creature_type(checks.actor(s,key))
    if kind:return kind in ("类人生物","类人")
    return key in s.get("party",{})


def _immune(s,t):
    u=checks.actor(s,t);features={f for fs in u.get("subclass_features",{}).values() for f in fs}
    return rules_spell_hits.immunity(u,"魅惑") or rules_sleep.devotion(s,t) or ("无我狂暴" in features and "狂暴" in rules_conditions.all_names(u)) or "斗转星移" in features


@lru_cache(maxsize=384)
def resistant(source):
    sid=library.statblock_id(source)
    text=(library.read(sid) or {}).get("text","") if sid else ""
    return bool(re.search(r"\*\*(?:精类血统|妖精血统|魔法抗性|魔法抗力)",text))


def cast(s,op,out,a,name,rank,dc):
    c=checks.actor(s,a)
    if name==FRIENDS:
        ids=op.get("targets") or []
        if op.get("friend_target"):
            checks.require(not ids and op.get("target") in (None,a,op["friend_target"]),"交友术的专注在自己身上，只选一个交涉对象。")
            t=op["friend_target"]
        else:
            checks.require(not (ids and op.get("target") and ids!=[op["target"]]) and len(ids)<=1,"交友术只选一个生物。")
            t=op.get("target") or (ids[0] if ids else None)
        u=_unit(s,t)
        contact=s.get("social_contacts",{}).get(t,{})
        checks.require(t and (u and u.get("status") not in {"dead","escaped"} or contact.get("requests")),"须指明一个真实的交涉对象。")
        attitude=current(s,a,t)
        checks.require(attitude in ("冷漠","友善"),"交友术需要对你非敌对的生物；请先从实际交往确认该目标的态度。")
        c["effects"].append({"name":name,"source":name,"caster_id":a,"social_caster":c["id"],"social_target":relation_key(s,t),
                             "target_key":t,"target_name":u["name"] if u else contact.get("name",t),"caster_name":c["name"],
                             "concentration":True,"until":s["minutes"]+1})
        if op.get("_social_temper"):c["effects"][-1]["temper"]=op["_social_temper"]
        out.append(f"{c['name']}专注于与{u['name'] if u else contact.get('name',t)}的交往。")
        return
    ids=op.get("targets") or ([op["target"]] if op.get("target") else [])
    checks.require(isinstance(ids,list) and all(isinstance(k,str) for k in ids) and 1<=len(ids)<=rank and len(ids)==len(set(ids)) and
              (not op.get("target") or op["target"]==ids[0]),"请指定本次法术位允许的不同类人生物。")
    origin=rules_sleep.position(s,a)
    checks.require(origin is not None and "目盲" not in rules_effects.effect_names(c),"需要能够看见目标及已有的施法者位置。")
    points=[]
    for t in ids:
        u=checks.actor(s,t);point=rules_sleep.position(s,t)
        checks.require(_humanoid(s,t),"魅惑人类只能对类人生物施放。")
        distance=rules_exploration_magic.known_distance(point,origin)
        checks.require(distance is not None and distance<=30,"目标须实际在场并在30尺内。")
        unseen=rules_effects.effect_names(u)&{"隐形","隐形术","高等隐形术"} and "妖火" not in rules_effects.effect_names(u)
        sight=rules_images.truesight(c)
        special=sight>0 and distance<=sight
        checks.require(not (u.get("concealed") or u.get("unknown_barrier") or not special and (unseen or rules_exploration_magic.dark_line(s,a,t))),"魅惑人类须看见所选择的每一个目标。")
        points.append(point)
    checks.require(all(rules_exploration_magic.separation(p,q)<=30 for i,p in enumerate(points) for q in points[:i]),
              "所选类人生物彼此不能超过30尺。")
    for t in ids:
        u=checks.actor(s,t)
        if _immune(s,t):continue
        bonus=checks.save_bonus(s,t,"wis")
        advantage=fighting(s,a,t) or bool({"精类血统","妖精血统"}&set(u.get("traits",[]))) or resistant(u.get("source",""))
        passed,_=checks.d20(s,out,u["name"]+"抵抗魅惑人类",bonus,dc,int(advantage),True,actor_key=t,save_ability="wis",context={"spell_caster":a})
        if not passed:
            u["effects"].append({"name":"魅惑","source":name,"caster_id":a,"social_caster":c["id"],"caster_name":c["name"],
                                 "social_target":relation_key(s,t),"target_key":t,"target_name":u["name"],"until":s["minutes"]+60})


def harmed(s,who,targets,out,*,damage=False):
    if not who or not _unit(s,who):return
    for t in set(targets):
        u=_unit(s,t)
        if not u:continue
        def ends(fx):
            a=fx.get("caster_id")
            if not a or not (fx.get("source")==PERSON or damage and fx.get("source")=="化兽为友"):return False
            if who==a:return True
            return bool(a in s["party"] and rules_feat_support.friendly(s,who))
        ending = [fx for fx in u.get("effects", []) if ends(fx)]
        if ending:
            rules_effects.remove(s,t,ends)
            for fx in ending:
                caster = checks.actor(s, fx["caster_id"])
                out.append(f"{caster['name']}对{u['name']}施放的{fx['source']}结束。")


def removed(s,who,effects,ended_at=None):
    for fx in effects:
        if fx.get("source") not in REF or not fx.get("social_caster"):continue
        tid,cid=fx["social_target"],fx["social_caster"]
        info=s.setdefault("social_magic_memory",{}).setdefault(tid,{}).setdefault(cid,{"events":[]})
        info["events"].append({"spell":fx["source"],"source":REF[fx["source"]],"target_name":fx["target_name"],"caster_name":fx["caster_name"],
                               "time":min(fx["until"],s["minutes"] if ended_at is None else ended_at),"knows":True})
        if fx["source"]==FRIENDS:
            info["attitude"]="敌对"
            s.get("social_contacts",{}).get(fx["target_key"],{}).get("session",{}).get("personal",{}).pop(cid,None)
            if temper:=fx.get("temper"):
                info["events"][-1]["temper"]=temper
                if temper["mode"]=="violent":
                    info["events"][-1]["reprisal"]="waiting"
                    s.setdefault("social_reprisals",[]).append({"target":fx["caster_id"],"caster_identity":cid,"npc":fx["target_key"],"identity":tid})


def reactions(s,out):
    pending=s.pop("social_reprisals",[])
    for row in pending:
        t,a=row["npc"],row["target"]
        if t not in s["enemies"] or a not in s["party"] or relation_key(s,a)!=row["caster_identity"]:continue
        event=s["social_magic_memory"][row["identity"]][row["caster_identity"]]["events"][-1]
        c=checks.actor(s,t);pos=rules_sleep.position(s,t);other=rules_sleep.position(s,a)
        if not rules_feat_support.awake(c) or pos is None or other is None:
            event["reprisal"]="现场暂不能出手";continue
        combat=s["combat"]
        if not combat.get("active"):
            initiative.start_combat(s,{"actors":[a,t],"positions":{a:other,t:pos}},out)
        if t not in s["combat"]["actors"] or a not in s["combat"]["actors"]:
            event["reprisal"]="应在当前冲突中处理";continue
        event["reprisal"]="已进入先攻"
        s["combat"].setdefault("social_reprisals",{})[t]=a
        out.append(f"{c['name']}向{checks.actor(s,a)['name']}摆出攻击架势。")


def immediate_attack(s,key):
    t=s.get("combat",{}).get("social_reprisals",{}).get(key)
    if not t or not rules_feat_support.awake(checks.actor(s,key)) or checks.actor(s,t)["status"]=="dead":return None
    if attacks.distance(s,key,t)>5:return None
    npc=checks.actor(s,key)
    for act in npc.get("attacks",[]):
        label=act["name"];detail=act.get("text") or rules_forms.attack_detail(npc.get("species"),label)
        if "近战" in detail or "近战" in characters.weapon_data(label).get("category",""):
            return [{"op":"attack","actor":key,"target":t,"weapon":label}]
    return None


def advantages(s,a,target,ability,context):
    if ability!="cha" or not target:return False
    c=_unit(s,a)
    return any(fx.get("source")==FRIENDS and fx.get("social_caster")==c["id"] and fx.get("social_target")==relation_key(s,target)
               for fx in (c or {}).get("effects",[]))


def guard(s,ops,request):
    for op in ops:
        if op.get("op") in ("effect","ruling","book_binding") and (op.get("source") in REF.values() or op.get("name") in REF):
            raise ValueError("社交法术的状态、受术者知情和态度须由真实施法、检定与时钟结算。")
        if request and op.get("op")=="cast" and op.get("spell")==PERSON:
            ids=op.get("targets") or ([op["target"]] if op.get("target") else [])
            if len(ids)>1 and not re.search("所有|全部|都|两名|两人|三人|两只|两位|三位|三个|几个|每个|每位|一群|一队",request):
                checks.require(all((_unit(s,t) or {}).get("name","\x00") in request or isinstance(t,str) and t in request for t in ids),"升环只扩大可选上限，请指定实际要魅惑的每一名目标。")


def npc_memory(s,key):
    tid=relation_key(s,key);memory=s.get("social_magic_memory",{}).get(tid,{})
    if not memory:return None
    return {"自身知道的施法经历":[e for m in memory.values() for e in m.get("events",[])[-3:]],
            "反应":"交友术结束时对相应施法者敌对。已有暴力倾向且当场能够行动时会袭击；其他人依性格、互动及现场选择报复方式。魅惑人类结束使你知情，未规定必然敌对。以上经历只属于你。"}


def here_memory(s,place):
    if not s.get("social_magic_memory"):return {}
    keys=[k for k,c in s["enemies"].items() if c.get("location")==place and not c.get("concealed") and c.get("status") not in {"escaped","dead"}]
    keys.extend(k for k,v in s.get("social_contacts",{}).items() if v.get("session",{}).get("location")==place and k not in keys)
    return {(_unit(s,k) or {}).get("name",k):data for k in keys if (data:=npc_memory(s,k))}


def bind_rule_extensions(
    *, attacks_provider, initiative_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, initiative
    attacks = attacks_provider
    initiative = initiative_provider
