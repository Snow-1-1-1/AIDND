"""Published kennel at Cragmaw Hideout. The stair is beyond the chains' reach."""
from engine import scene_coordinates as geo
from engine import attacks
from engine import checks
from engine import damage
from engine import initiative
from books import catalog as rules_catalog
from engine import rules_conditions
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_feat_support
from engine import rules_forms
from engine import rules_silence
from engine import rules_supplies
from engine import transactions
import copy
import re
from functools import lru_cache

from adventures.lost_mine import adventure_lookout as lookout
from books import library

KEY="cragmaw-kennel"
DOOR=lookout.INSIDE
STEPS="克拉摩窝点 · 东侧石阶"
ROOM="克拉摩窝点 · 东侧小室"
HALL="克拉摩窝点 · 主通道下段"
TOP="克拉摩窝点 · 竖井上口"
PLACES={DOOR,STEPS,ROOM,HALL,TOP}
IDS=("cragmaw-wolf-a","cragmaw-wolf-b","cragmaw-wolf-c")
LABELS=("靠门的狼","石笋旁的狼","岩壁边的狼")
UNKNOWN=("未辨认的对手一","未辨认的对手二","未辨认的对手三")
AMBIENT="campaign:L251"
ROOM_REF="campaign:L304"
SHAFT="campaign:L315"
CHAIN="campaign:L319"
WOLF="monster:L23270"
SCHEMA="""在克拉摩犬舍特殊创意仍按当场的实际法术、物件或能力处理。原生操作 kennel 提供 mode:calm/feed/tug/release/divert。calm:actor 可传已落账的食物 item；喂食只降低驯兽 DC。feed:actor,item,parts(口粮每份1/8日份，默认8)；mode:divert 仅接紧前已成功的相关主动检定、when:success，附 reason 与 targets（在场听到/见到诱因的狼编号）；短暂转移注意，仅为潜行提供机会。release:actor(在场地精或熊地精),target(一头仍拴着的狼)，战斗中须有动作。已获准通过的是角色本人。"""

@lru_cache(maxsize=2)
def _sources(stamp):
    refs=tuple(library.read(x) for x in (AMBIENT,ROOM_REF,SHAFT,CHAIN,WOLF))
    return refs if all(refs) and all(token in h["text"] for token,h in zip(("DC 15","三只","30尺","第二次成功","集群战术"),refs)) else ()

def sources():
    files=library._files()
    return _sources(tuple(files[k].stat().st_mtime_ns for k in ("campaign","monster")))

def record(s):
    return s.get("adventure_sites",{}).get(KEY,{})

def prepare(s,place):
    if place not in PLACES or record(s) or not s.get("party",{}).get("hero") or not sources():return
    rosters=[k for k,v in s["enemies"].items() if v.get("location") in {ROOM,STEPS} and v.get("species")=="狼" and not v.get("allied_mount")]
    if rosters:
        s.setdefault("adventure_sites",{})[KEY]={"legacy":True,"roster":rosters,"source":ROOM_REF}
        return
    if any(k in s["enemies"] for k in IDS):return
    transactions.apply(s,[{"op":"spawn","monster":"狼","id":k,"name":UNKNOWN[i],"hidden":True} for i,k in enumerate(IDS)])
    s.setdefault("adventure_sites",{})[KEY]={"roster":list(IDS),"wolves":{},"seen":{},"heard":{},"attempts":{},"source":ROOM_REF,"shaft":{},"rod":0}
    for k in IDS:
        s["enemies"][k].update(location=ROOM,adventure_site=KEY,attacks=copy.deepcopy(rules_forms.profile("狼")["attacks"]))
        record(s)["wolves"][k]={"chained":True,"allows":[]}

def live(s):
    return [k for k in record(s).get("roster",[]) if s["enemies"].get(k,{}).get("status")=="alive" and s["enemies"][k].get("location") in PLACES]

def sees(s,key,place):
    c=checks.actor(s,key)
    if c.get("status")!="alive" or rules_effects.effect_names(c)&{"目盲","昏迷","石化"}:return False
    light=rules_exploration_magic.illumination(s,0,place)
    if light=="魔法黑暗":return False
    return light in {"明亮","微光"} or bool(c.get("darkvision")) or any(e.get("name") in {"点燃的火把","点亮的提灯"} and (e.get("until") is None or e["until"]>s["minutes"]) for e in c.get("effects",[]))

def _move(s,here,dest,party):
    lookout._move(s,here,dest,party)
    if dest not in {STEPS,ROOM} and not any(c.get("travel_location") in {STEPS,ROOM} for c in s["party"].values()):
        for row in record(s).get("wolves",{}).values():
            row.pop("distracted_until",None);row["fed"]=False

def awake(s,k):
    return rules_feat_support.awake(checks.actor(s,k))

def _active(s):
    return [k for k in live(s) if awake(s,k)]

def _aware(s,actor,place,focus=None):
    card=checks.actor(s,actor)
    if card.get("status")!="alive" or rules_effects.effect_names(card)&{"昏迷","石化"}:
        return "你无法感知周围的情况。"
    visible=sees(s,actor,place);known=record(s)["seen"];wolves=live(s)
    if not visible:
        if actor=="hero":
            previous=known.get(s["party"][actor]["id"],[])
            for i,k in enumerate(IDS):
                if k in s["enemies"] and k not in previous:s["enemies"][k]["name"]=UNKNOWN[i]
        return "你看不清小室。石阶旁有浓烈的动物气味。"+_audible(s,actor,ROOM,[])
    bodies=[k for k in record(s)["roster"] if s["enemies"][k].get("location") in PLACES and s["enemies"][k]["status"] in {"dead","stable","dying"}]
    known[s["party"][actor]["id"]]=wolves+bodies
    if actor=="hero":
        for k in wolves:s["enemies"][k]["name"]=LABELS[IDS.index(k)]
    if focus in IDS:
        if focus in bodies:
            return LABELS[IDS.index(focus)]+"倒在原来的位置，没有站起来。"+("它的铁链还在。" if chained(s,focus) else "铁链已经脱开。")
        if focus not in wolves:return "你查看了原来的位置，那头狼此刻不在那里。"
        row=record(s)["wolves"][focus];unit=s["enemies"][focus]
        return LABELS[IDS.index(focus)]+("仍拴在铁杆上。" if row["chained"] else "已经脱了链。")+("身上可见伤口。" if unit["hp"]<unit["max_hp"] else "")
    if not wolves:return "你看清湿漉漉的小室，眼前没有还在走动的狼。"+("倒在地上的身影仍在原处。" if bodies else "")
    attached=sum(record(s)["wolves"][k]["chained"] for k in wolves)
    count={1:"一",2:"两",3:"三"}.get(len(wolves),str(len(wolves)))
    detail=("它们的铁链都连着石笋根部的铁杆。" if attached==len(wolves) else f"其中{attached}头还拴着，其余已经脱链。" if attached else "它们都已脱离了铁链。")
    return f"你看清小室里有{count}头狼。"+("另外还有倒在地上的身影。" if bodies else "")+"、".join(LABELS[IDS.index(k)] for k in wolves)+"在各自的位置上。"+detail+"房间远处收窄成一道岩缝。"

def _audible(s,actor,here,out,reroll=False):
    card=checks.actor(s,actor)
    names=rules_effects.effect_names(card)
    if card.get("status")!="alive" or names&{"石化","昏迷"}:return "你无法感知周围的情况。"
    if "耳聋" in names or not rules_silence.sound_reaches(s,None,actor):return "你现在听不见周围的声音。"
    audible=[k for k in _active(s) if rules_silence.sound_reaches(s,k,actor)]
    if not audible:return "溪水在旁边流过。你没辨出小室里有活动声。"
    chains=any(record(s)["wolves"][k]["chained"] for k in audible)
    if here in (ROOM,STEPS):return "你听见近处的低吼"+("和铁链碰撞的响动。" if chains else "。")
    key=s["party"][actor]["id"];tag=here+"|"+",".join(audible)
    known=record(s)["heard"].get(key,{})
    if tag in known and reroll:return "你已经从这个位置仔细听过，现场声音还没有变化；本次没有重新掷骰。"
    if tag not in known:
        ok=_check(s,actor,"察觉",15,"隔着水声听附近小室",out,hidden=True)["success"]
        record(s)["heard"].setdefault(key,{})[tag]=ok
    if record(s)["heard"][key][tag]:return "流水声之间，你分辨出东侧传来的低吼"+("和金属拖动的声音。" if chains else "。")
    return "你停下来仔细听，耳边尽是流水声，没能辨清东侧的动静。"

def _check(s,key,skill,dc,reason,out,hidden=False):
    op={"op":"check","actor":key,"ability":rules_catalog.SKILL[skill],"skill":skill,"dc":dc,"reason":reason,"hidden":hidden}
    out.extend(transactions.apply(s,[op]));return s["rolls"][-1]

def _party(s,here,solo=False):
    return ["hero"] if solo else [k for k in lookout.present(s,here) if awake(s,k)]

def _permitted(s,wolf,actor):
    c=checks.actor(s,actor)
    return (c.get("species",c.get("race"))=="地精" or c["id"] in record(s)["wolves"][wolf]["allows"]
            or any(e["caster_id"]==actor for e in rules_conditions.origins(s["enemies"][wolf],"魅惑")))

def food(s,op,out):
    c=checks.actor(s,op.get("actor","hero"));item=op.get("item");inv=c["inventory"]
    checks.require(item in ("口粮","肉干","肉块","鲜肉","干肉",rules_supplies.FOOD_ITEM),"请说明背包中实际拿出的食物。")
    if item=="口粮":
        parts=checks.integer(op.get("parts",8),1,80,"口粮份数");rules_supplies.use_ration(c,parts)
        desc=f"{parts}/8日份口粮"
    else:
        checks.require(inv.get(item,0)>0,"背包里没有可分给狼的"+item+"。")
        inv[item]-=1;desc="一份"+item
    group=op.get("targets",_active(s))
    checks.require(isinstance(group,list) and group and all(k in _active(s) for k in group),"只能给现场能进食的狼分食。")
    for k in group:record(s)["wolves"][k].update(fed_at=s["minutes"],fed=True)
    out.append(c["name"]+"分给"+(s["enemies"][group[0]]["name"] if len(group)==1 else "狼群")+desc+"。")
    return group

def calm(s,op,out):
    key=op.get("actor","hero");c=checks.actor(s,key)
    targets=[k for k in _active(s) if not _permitted(s,k,key)]
    if not targets:return "眼前的狼没有阻拦你。"
    if op.get("item"):food(s,op,out)
    dc=10 if all(record(s)["wolves"][k].get("fed") and s["minutes"]-record(s)["wolves"][k].get("fed_at",0)<=10 for k in targets) else 15
    attempt=record(s)["attempts"].get(c["id"],{})
    if attempt.get("dc")==dc and attempt.get("targets")==targets:
        return "它们仍对你保持警戒。本次没有重新检定；你可以改变接近的条件，或者留在石阶上另想办法。"
    if s["combat"].get("active"):initiative.spend(s,key,"action")
    check=_check(s,key,"驯兽",dc,"安抚犬舍中的狼",out)
    record(s)["attempts"][c["id"]]={"dc":dc,"targets":targets}
    if not check["success"]:return "狼仍冲着你低吼。你没有取得进入小室的许可。"
    for k in targets:record(s)["wolves"][k]["allows"].append(c["id"])
    return c["name"]+"安抚住了面前的狼。它们允许这个人穿过小室。"

def _danger(s,party):
    return [k for k in _active(s) if any(not _permitted(s,k,a) for a in party)]

def _battle(s,party,foes,here,out):
    if not foes:return
    seen=record(s)["seen"].get(s["party"]["hero"]["id"],[])
    for k in foes:
        s["enemies"][k].pop("concealed",None)
        if k in IDS and k not in seen:s["enemies"][k]["name"]=UNKNOWN[IDS.index(k)]
    pos={**{k:15 if here==ROOM else 0 for k in party},**{k:20 for k in foes}}
    out.extend(transactions.apply(s,[{"op":"start_combat","actors":party+foes,"positions":pos}]))
    return True

def _loc(s):
    return s.get("scene_location","")

def _active_field(s):return bool(s["combat"].get("active") and s["combat"].get("kennel"))

def mark_field(s):
    c=s["combat"]
    if _loc(s) in PLACES and set(c["actors"]).intersection(record(s).get("wolves",{})):c["kennel"]=True

def chained(s,k):return record(s).get("wolves",{}).get(k,{}).get("chained",False)

def permitted_target(s,wolf,target):
    return target not in s["party"] or not _permitted(s,wolf,target)

def combat_move(s,key,end,forced=False):
    if _active_field(s) and chained(s,key):
        if forced:return max(10,min(30,end))
        checks.require(10<=end<=30,"这头狼仍被铁链固定，够不到台阶或更远的目标。")
    return end

def combat_attack(s,key,target):
    if not _active_field(s):return
    if chained(s,key):checks.require(geo.to_xyz(s["combat"]["positions"].get(target,-10))[0]>=10,"链长够不到石阶上的目标。")
    if key in s["party"] and target in record(s)["wolves"]:
        row=record(s)["wolves"][target];id_=s["party"][key]["id"]
        if id_ in row["allows"]:row["allows"].remove(id_)
        if chained(s,target) and geo.to_xyz(s["combat"]["positions"].get(key,0))[0]<10:record(s)["furious"]=True

def pack(s,key,target):
    if not _active_field(s) or key not in record(s)["wolves"] or not target:return False
    return any(v!=key and awake(s,v) and v in s["combat"]["positions"] and attacks.distance(s,v,target)<=5 for v in live(s))

def _sight(s,wolves):
    if not wolves:return False
    positions=s["combat"]["positions"]
    for k in s["combat"]["actors"]:
        if k not in s["party"] or not awake(s,k) or geo.to_xyz(positions[k])[0]<0 or "隐形" in rules_effects.effect_names(s["party"][k]):continue
        light=rules_exploration_magic.illumination(s,positions[k],_loc(s))
        lit=geo.to_xyz(positions[k])[0]<10 or light in {"明亮","微光"} or any(e.get("name") in {"点燃的火把","点亮的提灯"} for e in s["party"][k].get("effects",[]))
        if lit and any(not ({"目盲","昏迷","石化"} & rules_effects.effect_names(checks.actor(s,w))) and not rules_exploration_magic.dark_line(s,w,point=positions[k]) for w in wolves):
            return True
    return False


def tug(s,key,out):
    e=record(s);c=s["combat"];available=[w for w in _active(s) if chained(s,w) and w in c.get("actors",[])]
    checks.require(_active_field(s) and key in available and e.get("furious") and _sight(s,available),"只有被触及范围外的敌人激怒并仍能看见角色时才能扯链。")
    checks.require(c.get("tug_round")!=c["round"],"本轮狼群已合力扯过铁杆。")
    initiative.spend(s,key,"action");c["tug_round"]=c["round"];dc=15 if not e["rod"] else 10
    visible=sees(s,"hero",_loc(s))
    passed,_=checks.d20(s,out,"锁链上的野兽扯动铁杆",checks.mod(checks.actor(s,key),"str"),dc,actor_key=key,ability="str",hidden=not visible)
    if passed:
        e["rod"]+=1
        if e["rod"]>=2:
            for row in e["wolves"].values():row["chained"]=False
            out.append("铁杆弯折离地，仍挂在这根杆上的铁链都松脱了。" if visible else "金属砸在石面上，随后响起沉重的拖动声。")
        else:out.append("铁杆的根部松动了。" if visible else "黑暗里传来一声金属摩擦岩石的响动。")

def release(s,op,out):
    key=op.get("actor");k=op.get("target");unit=checks.actor(s,key)
    checks.require(unit.get("species",unit.get("race")) in ("地精","熊地精") and awake(s,key),"需要能动手的地精或熊地精。")
    checks.require(k in live(s) and chained(s,k),"该狼不在现场或已脱链。")
    if s["combat"].get("active"):checks.require(key in s["combat"]["actors"] and k in s["combat"]["actors"] and attacks.distance(s,key,k)<=5,"解链须能触及目标。")
    else:checks.require(unit.get("location",unit.get("travel_location"))==ROOM,"解链者必须确实在犬舍内。")
    initiative.spend(s,key,"action");record(s)["wolves"][k]["chained"]=False;out.append(unit["name"]+"解开了一头狼的铁链。")

def tactics(s,key):
    if not _active_field(s) or key not in record(s)["wolves"]:return None
    c=s["combat"];pos=c["positions"];targets=[k for k in c["actors"] if k in s["party"] and awake(s,k) and permitted_target(s,key,k)]
    targets.sort(key=lambda a:attacks.distance(s,key,a))
    for target in targets:
        start,goal=pos[key],pos[target]
        if chained(s,key) and geo.to_xyz(goal)[0]<10:continue
        gap=geo.distance(start,goal)
        attack={"op":"attack","actor":key,"target":target,"weapon":"啃咬"}
        if gap<=5:return [attack]
        dest=geo.lerp(start,goal,(gap-5)/gap)
        if chained(s,key) and not 10<=geo.to_xyz(dest)[0]<=30:continue
        if gap-5<=rules_effects.speed(checks.actor(s,key)):
            move={"to":dest} if isinstance(dest,list) else {"feet":dest-start}
            return [{"op":"move","actor":key,**move},attack]
    if chained(s,key) and record(s).get("furious") and _sight(s,[key]) and c.get("tug_round")!=c["round"]:
        return [{"op":"kennel","mode":"tug","actor":key}]
    return []

def operation(s,op,out):
    mode=op.get("mode");key=op.get("actor","hero");site=record(s)
    checks.require(site and not site.get("legacy") and _loc(s) in PLACES,"这项操作需要已到达的克拉摩犬舍。")
    if mode=="tug":return tug(s,key,out)
    if mode=="release":return release(s,op,out)
    checks.require(key in s["party"] and key in lookout.present(s,_loc(s)) and _loc(s) in {STEPS,ROOM} and awake(s,key),"行动者必须在犬舍或石阶上。")
    if mode=="feed":
        if s["combat"].get("active"):initiative.spend(s,key,"action")
        food(s,op,out)
    elif mode=="calm":out.append(calm(s,op,out))
    elif mode=="divert":
        checks.require(op.get("when")=="success" and len(op.get("reason","").strip())>=4,"分散注意须有本批已成功的具体诱因。")
        targets=op.get("targets")
        checks.require(isinstance(targets,list) and targets and all(k in _active(s) for k in targets),"只能分散现场尚有感知的狼的注意。")
        for k in set(targets):site["wolves"][k]["distracted_until"]=s["minutes"]+.1
        out.append("诱因短暂吸引了野兽的注意。")
    else:raise ValueError("未知的犬舍行动。")
def guard_plan(s,ops,ctx):
    here=ctx.get("当前地点",_loc(s));e=record(s)
    if here not in PLACES or not e or e.get("legacy"):return
    for i,o in enumerate(ops):
        tag=o.get("op")
        if tag=="spawn" and o.get("monster") in ("狼","Wolf"):
            raise ValueError("这间犬舍已有固定的狼与伤亡，请沿用它们的编号。")
        if tag=="kennel" and o.get("mode") in {"feed","calm"} and o.get("targets"):
            if not set(o["targets"]).issubset(e["seen"].get(s["party"][o.get("actor","hero")]["id"],[])):raise ValueError("只能指定已经在现场辨认的狼。")
        if tag=="kennel" and o.get("mode")=="divert":
            prev=ops[i-1] if i else {}
            if prev.get("op")!="check" or prev.get("actor","hero")!=o.get("actor","hero") or prev.get("passive"):
                raise ValueError("短暂转移注意必须紧接实际行动者为该办法做的主动检定。")
        if tag=="kennel" and o.get("mode")=="calm" and o.get("new_basis"):
            # A second bare check cannot erase an earlier failed attempt.
            o.pop("new_basis",None)
        if tag=="start_combat" and set(o.get("actors",[])).intersection(e["roster"]):
            party=[k for k in o["actors"] if k in s["party"]]
            checks.require(all(k in lookout.present(s,here) for k in party),"不能把留在别处的人加入犬舍战斗。")
            o.setdefault("positions",{k:20 if k in e["roster"] else 15 if here==ROOM else 0 for k in o["actors"]})
        if tag=="attack" and o.get("target") in e["roster"] and not s["combat"].get("active") and not any(x.get("op")=="start_combat" for x in ops[:i]):
            raise ValueError("向现场的狼出手须先结算先攻。")

def _food_item(text):
    return next((v for v in ("口粮","肉干","肉块","鲜肉","干肉") if v in text),None)

def local_intent(text,s,w):
    here=w["location"];e=record(s)
    if here not in PLACES or not e or e.get("legacy") or "hero" not in lookout.present(s,here) or len(text)>165:return
    if re.search(r"[？?]|如果|假如|倘若|能不能|规则|是否可以|一旦|试图骗|命令|施法|施展|动物交谈|隐身|幻象|幻影|变形|召唤|用绳|击落|砍断|击碎|模仿|吹口哨|敲|打响指|拍手|挂上|系在|拴在|捆住|撬开|解开|攀爬工具|下令|俘虏|不想|不打算|提前投|别让|不确定|有危险就|等到",text):return
    if re.search(r"(?:让|派|叫)(?:同伴|队友|.{1,5})(?:独自|单独|先去|前去|试着|安抚|去喂)|我(?:留守|留在).{0,8}(?:同伴|队友)",text):return
    no_move=bool(re.search(r"不(?:进去|进屋|进入|进房|靠近|接近|下台阶)|留在(?:原地|石阶|台阶|门边)|站在原处|只听|只观察",text))
    solo=bool(re.search(r"我独自|我自己|我一个人|我单独|同伴.{0,8}(?:留下|等着|等候|留在)",text))
    quiet=bool(re.search(r"悄悄|蹑手|潜行|放轻脚步|趁.{0,9}吃|偷偷",text))
    if re.search(r"(?:别|不要|暂不|不再|不去|不会|不)(?:安抚|驯|喂|爬|攀|退|绕|挑衅|扔|靠近狼|侧耳)",text):return
    if re.search(r"先.{0,12}(?:再|然后).{0,8}(?:进去|进屋|进入|退回|下台阶)",text):return
    mode=None
    wants_stealth=bool(re.search(r"溜进|潜入|摸进|蹑手蹑脚",text))
    if here in {DOOR,HALL} and re.search(r"侧耳|听一听|听听|仔细听|倾听|辨听|静听|贴耳",text) and not re.search(r"进洞|走上|登上|走进",text):mode="listen"
    elif here in {DOOR,HALL} and re.search(r"东侧|东边|台阶|石阶|石级|声音传来|传来.{0,3}(?:响声|声音)",text) and re.search(r"走|靠近|前往|登|上去|跟|踏|来到|过去|查看|爬上",text) and not no_move:mode="steps"
    elif here in {DOOR,STEPS,ROOM} and re.search(r"主通道|主路|主隧道|通道深处",text) and re.search(r"绕|沿|走|回|撤|前进|前往|退|继续",text) and not no_move:mode="bypass"
    elif here!=DOOR and here!=TOP and re.search(r"(?:撤|退|折|返|走)回.{0,7}(?:洞口|洞门|入口)|退出.{0,5}(?:犬舍|小室)",text):mode="withdraw"
    elif here in {STEPS,ROOM} and re.search(r"侧耳|听一听|仔细听|倾听",text):mode="listen"
    elif here in {STEPS,ROOM} and re.search(r"看清|观察|打量|看看里面|查看小室|看看.{0,5}(?:狼|动物|锁链)",text) and not re.search(r"引开|喂|安抚|驯兽",text):mode="look"
    elif here in {STEPS,ROOM} and re.search(r"安抚|平息|安定|示好|驯兽",text):mode="calm"
    elif here in {STEPS,ROOM} and re.search(r"喂|投喂|分给|扔.{0,10}(?:口粮|肉)|(?:口粮|肉干|肉块|鲜肉).{0,8}(?:扔|抛|吸引|引开)",text):mode="feed"
    elif here==STEPS and re.search(r"惹怒|激怒|挑衅",text):mode="provoke"
    elif here==STEPS and not no_move and re.search(r"进入|进到|进屋|走进|迈进|踏入|走下.{0,5}(?:台阶|石阶)|绕过.{0,5}狼|穿过.{0,5}(?:犬舍|小室)|溜进|潜入|摸进",text):mode="enter"
    elif here==ROOM and re.search(r"(?:退|撤|走|折|爬)回.{0,7}(?:台阶|石阶)",text):mode="stairs_back"
    elif here in {ROOM,TOP} and re.search(r"攀|爬|下到|下降",text) and re.search(r"井|狭缝|岩缝|上口|吊上|底部",text):mode="shaft"
    if not mode:return
    if s["combat"].get("active") and (mode not in {"stairs_back","withdraw","bypass"} or "kennel" not in s["combat"]):return
    if here==ROOM and e.get("shaft",{}).get(s["party"]["hero"]["id"],0)>0 and mode!="shaft":return
    item=_food_item(text)
    if mode in {"calm","feed"} and re.search(r"我的|食物|背包|口粮|肉|喂",text) and not item and re.search("喂|扔|抛",text):return
    if item and re.search(r"[两二三四五六七八九十\d]+(?:份|包|块)|半份",text):return
    if mode=="calm" and item and re.search(r"不(?:给|喂|用)|不动.{0,4}口粮",text):return
    focus=next((k for k,pat in zip(IDS,(r"靠门|门边|第一(?:头|只)|狼甲",r"石笋旁|中间|第二(?:头|只)|狼乙",r"岩壁边|墙边|第三(?:头|只)|狼丙")) if re.search(pat,text)),None)
    if mode in {"feed","calm"} and re.search(r"(?:一头|一只|其中一|那只|这只)",text) and not focus:return
    return {"mode":mode,"focus":focus,"solo":solo,"quiet":quiet or wants_stealth,"item":item,"parts":1 if re.search(r"一点|一小块|一小口",text) else 8,
            "distraction":bool(re.search(r"引开|移开|吸引|分散|扔向|扔到.{0,6}(?:远|另一)",text)),"text":text}

def _climb(s,actor,here,text,out):
    c=checks.actor(s,actor);id_=c["id"];prior=record(s)["shaft"].get(id_,30 if here==TOP else 0)
    delta=-1 if re.search(r"下来|下去|往下|下降|下爬|爬下|下到|降到",text) else 1
    if prior==0 and delta<0:return "你已经站在岩缝底部。",here
    if prior==30 and delta>0:return "你已经在竖井上口。",here
    if not prior and not sees(s,actor,ROOM):return "黑暗中还没摸清岩壁上的落脚点。",here
    roll=_check(s,actor,"运动",10,"攀爬竖井",out)
    if roll["success"]:
        m=re.search(r"(?:只|先|上|下|爬)\s*(\d+)\s*尺",text)
        dest=max(0,min(30,prior+delta*(int(m[1]) if m else 30)))
        speed=max(1,rules_effects.speed(c));initiative.clock(s,abs(dest-prior)*2/speed*.1)
        scene="你借力沿竖井爬到上口，停在边缘。" if dest==30 else "你沿岩壁回到竖井底部。" if not dest else f"你在距井底{dest}尺处停住。"
    elif roll["total"]>=6:return "这一段没找到稳当的落脚点，你没有升高或滑落。",here
    else:
        if prior>=10:damage.harm(s,actor,attacks.damage_roll(s,f"{prior//10}d6",out,"竖井坠落"),out,damage_type="钝击")
        rules_conditions.apply_condition(s,actor,"倒地",{},out);dest=0;scene="脚下一滑，你落到竖井底部，倒在地上。"
    record(s)["shaft"][id_]=dest
    loc=TOP if dest==30 else ROOM
    if loc!=here:_move(s,here,loc,[actor])
    return scene,loc

def _withdraw(s,here,dest,party,out):
    c=s["combat"]
    if c.get("active"):
        if c["order"][c["index"]]!="hero":return "先攻中还没轮到你行动。",here
        aim=0 if dest==STEPS else -10;old=c["positions"]["hero"]
        if aim!=old:
            try:out.extend(transactions.apply(s,[{"op":"move","actor":"hero","feet":aim-old}]))
            except ValueError as exc:return str(exc),here
            if s["combat"]["positions"]["hero"]!=aim:return "你在退路上被拦住了。",here
        party=["hero"]
        pos=s["combat"]["positions"];foes=_active(s)
        others=[k for k in s["combat"]["actors"] if k in s["party"] and k!="hero" and pos[k]>=0 and _danger(s,[k])]
        safe=not others and all(chained(s,k) for k in foes) and (aim<0 or not record(s).get("furious"))
        if safe:out.extend(transactions.apply(s,[{"op":"end_combat"}]))
        elif dest not in {STEPS,ROOM}:return "你退到通道一侧，战斗仍在进行。",here
    _move(s,here,dest,party)
    return ("你退出小室，停在台阶上。" if dest==STEPS else "你回到洞门内侧。" if dest==DOOR else "你绕过东侧小室，沿溪边的主通道走到斜坡脚下。"),dest

def execute(op,s,world):
    here=world["location"];mode=op["mode"];party=_party(s,here,op["solo"]);out=[];start=s["minutes"];e=record(s)
    if mode=="listen":
        from adventures import hosting
        scene=_audible(s,"hero",here,out,reroll=hosting.host.current_check(op["text"]));party=["hero"]
    elif mode=="look":scene=_aware(s,"hero",here,op.get("focus"));party=["hero"]
    elif mode in {"steps","stairs_back","withdraw","bypass"}:
        dest={"steps":STEPS,"stairs_back":STEPS,"withdraw":DOOR,"bypass":HALL}[mode]
        if mode=="steps":
            _move(s,here,dest,party);here=dest;scene="几级不平的石阶停在小室边缘。"+_aware(s,"hero",here)
            if any(not chained(s,k) for k in _danger(s,party)):
                _battle(s,party,[k for k in _danger(s,party) if not chained(s,k)],here,out);scene+="有脱链的野兽扑向台阶。"
        else:scene,here=_withdraw(s,here,dest,party,out)
    elif mode=="shaft":scene,here=_climb(s,"hero",here,op["text"],out);party=["hero"]
    elif mode=="provoke":
        for row in e["wolves"].values():
            if s["party"]["hero"]["id"] in row["allows"]:row["allows"].remove(s["party"]["hero"]["id"])
        foes=_danger(s,party)
        if foes:
            e["furious"]=True;_battle(s,party,foes,here,out);scene="挑衅引来一片狂怒的低吼，铁链绷紧。"
        else:scene="只听到你自己的声音。"
    elif mode in {"feed","calm"}:
        key="hero";data={"op":"kennel","mode":mode,"actor":key,"parts":op["parts"]}
        if op["item"]:data["item"]=op["item"]
        if op.get("focus"):data["targets"]=[op["focus"]]

        try:
            if op.get("focus") not in (None,*record(s)["seen"].get(s["party"]["hero"]["id"],[])):raise ValueError("你还没有辨认出要投喂的那一头。")
            receipts=transactions.apply(s,[data]);out+=receipts
            if mode=="feed":
                scene="你把食物分给室内能进食的野兽。"
                if op["distraction"]:
                    for k in data.get("targets",_active(s)):record(s)["wolves"][k]["distracted_until"]=s["minutes"]+.1
                    scene+="食物落在另一侧，它们一时转过头去。"
            else:scene=receipts[-1]
        except ValueError as exc:scene=str(exc)
    else:
        danger=_danger(s,party);bypass=False
        if op["quiet"] and danger and all(record(s)["wolves"][k].get("distracted_until",-1)>s["minutes"] for k in danger):
            # Smell and hearing remain useful to a distracted wolf (passive 13 + advantage).
            stealth=[_check(s,k,"隐匿",18,"趁野兽分心穿过小室",out,hidden=True)["success"] for k in party]
            bypass=all(stealth)
            for k in danger:record(s)["wolves"][k].pop("distracted_until",None)
        _move(s,here,ROOM,party);here=ROOM
        scene="你越过石阶，走进潮湿的小室。"+_aware(s,"hero",here)
        if danger and not bypass:_battle(s,party,danger,here,out);scene+="野兽冲向越过台阶的人，双方进入先攻。"
        elif bypass:scene+="你趁它们分心，安静地通过了这段地面。"
        else:scene+="你可以在这里移动。"
    private_accounts={}
    if mode in {"steps","look","enter"}:
        if sees(s,"hero",here):
            party=[k for k in party if sees(s,k,here)]
            for k in party:record(s)["seen"][s["party"][k]["id"]]=record(s)["seen"][s["party"]["hero"]["id"]][:]
        else:
            for k in party:
                if k!="hero" and sees(s,k,here):
                    private_accounts[k]={"id":s["party"][k]["id"],"text":_aware(s,k,here)}
    if mode in {"calm","feed"} and not record(s)["seen"].get(s["party"]["hero"]["id"]):
        scene=scene.replace("狼群","野兽").replace("狼","野兽")
        out=[line.replace("狼群","野兽").replace("狼","野兽") for line in out]
    ref=SHAFT if mode=="shaft" else AMBIENT if mode=="listen" else CHAIN if mode=="provoke" else ROOM_REF
    return {**({"_kennel_accounts":private_accounts} if private_accounts else {}),"observations":scene,"location":here,"minutes":max(0,s["minutes"]-start),"canonical_scene":True,
            "trail_witnesses":{k:s["party"][k]["id"] for k in party},"memories":[{"kind":"event","topic":"洞内的现场见闻","text":scene,"witness":scene,"source":"现场","audience":"hero"}],
            "storyline":{"route":world.get("route","主线"),"id":ref,"cause":scene}},out

def context(s,place):
    e=record(s)
    if place not in PLACES or not e:return {}
    return {"非公开的犬舍状态":e,"现场":place,"目前在场":lookout.present(s,place),
            "行动者本人知情":e.get("seen",{}).get(s.get("party",{}).get("hero",{}).get("id"),[]),
            "结算":SCHEMA,"叙事":"从洞门和主通道听邻室需要DC15察觉，不能只凭声响透露物种、数量、井口或去处。石阶不在链长内。尚未进室可自由绕开。不能因为狼叫就让别室地精警戒。允许用自己的办法；未取得本人许可、没有有效分心与隐匿时，直接进室将遭攻击。井上口去向和其他房间的信息需实际进一步探索。"}


def validate_scene(ctx,draft,s,ops,rolls):
    here=ctx.get("当前地点","")
    if here not in PLACES or not record(s) or record(s).get("legacy") or draft.get("canonical_scene"):return
    label=draft.get("location","")
    if not isinstance(label,str):return
    # Canonicalise only unmistakable local rooms. A new destination or a place
    # beyond the fissure belongs to the next scene.
    short=re.sub(r"^克拉摩(?:窝点|洞穴)[\s·：:/-]*","",label).strip()
    dest={**dict.fromkeys(("犬舍","东侧犬舍","狼窝","犬舍内部","东侧小室"),ROOM),
          **dict.fromkeys(("犬舍门口石阶","东侧石阶","犬舍石阶","小室外的石阶"),STEPS),
          **dict.fromkeys(("竖井上口","岩缝上口"),TOP)}.get(short,label)
    draft["location"]=dest
    if dest!=ROOM or here==ROOM or s["combat"].get("active") or not _danger(s,["hero"]):return
    meaningful=any(x.get("op") in {"cast","wild_shape","feature","ruling","image_interact","book_binding"} for x in ops)
    passed=any(v.get("success") and v.get("faces") for v in rolls)
    if not meaningful and not passed:
        raise ValueError("角色尚未获准在仍有敌意的狼之间行走。本次无成功的绕行行动或先攻；按已发生的动作留在现有位置，再由玩家决定。")


def observe(s,ctx,draft):
    here=ctx.get("当前地点","");dest=draft.get("location","")
    if here in PLACES and dest in PLACES and dest!=here and record(s) and not record(s).get("legacy"):
        solo=bool(re.search(r"我独自|我自己|我一个人|让同伴.{0,5}(?:留下|等)",ctx.get("输入","")))
        party=_party(s,here,solo)
        if "hero" in party:_move(s,here,dest,party)
