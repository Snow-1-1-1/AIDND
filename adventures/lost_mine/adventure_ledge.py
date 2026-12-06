"""Western passage of Cragmaw Hideout, local campaign lines 341–345."""
from engine import attacks
from engine import barbarian_instinct
from engine import checks
from engine import damage as damage_module
from engine import initiative
from engine import rules_conditions
from engine import rules_divination
from engine import rules_effects
from engine import rules_feat_support
from engine import rules_forms
import re
from decimal import Decimal

from engine import rules_physique as weight

FOOT="克拉摩窝点 · 西岔坡脚"
RIM="克拉摩窝点 · 西岔岩架近沿"
SHELF="克拉摩窝点 · 西岔岩架上"
FAR="克拉摩窝点 · 西岔岩架远沿"
PLACES={FOOT,RIM,SHELF,FAR}
SOURCE="campaign:L341"
LIMIT=Decimal(100)
GROUP=re.compile(r"我们|全队|全体|和同伴一起|我和同伴|大家一起")
SOLO=re.compile(r"我独自|我单独|我自己|我一个人|同伴留")
EDGE=r"(?:岩架|石架)(?:的)?(?:近沿|近端|近侧|边沿|边缘|边上|跟前|旁边)"
ON=r"(?:踏上|走上|踩上|登上|站上|爬上|迈上|跳上|走到|站到)(?:那段|那块|这段|这块|这座|那个|这处|那处|眼前的)?(?:岩架|石架)(?:上面|上)?"
CROSS=r"(?:走过|通过|跨过|踏过|穿过|越过|走到对面|走到另一侧|走到远沿)"
COND=re.compile(r"如果|假如|假设|要是|万一|可否|能否|可以吗|会不会|能不能|听说|据说|[?？]|假装|声称|自称|打算|计划|准备|先不|暂不|别踩|不走|不踏|不踩|别上|不站|不动|留在|不要|不把|不放|不想|想象|幻象")
COMPLEX=re.compile(r"然后|接着|顺便|等到|施法|施放|施展|变形|回忆|扔|丢|击碎|抛|攻击|拖|吊|绑|系|支撑|撑住|垫上|借助|架桥|搭桥|跳过|跃过|攀墙|壁虎|抓住|沿绳|号称|据我|我只有|磅|公斤|斤|用.{0,8}(?:探|敲|测)|叫同伴|让同伴")


def _state(s):
    from adventures.lost_mine import adventure_bridge as bridge
    return bridge.site(s).get("western_ledge",{})


def _people(s):
    return [k for k,c in s["party"].items() if c.get("travel_location")==SHELF]+[
        k for k,c in s.get("enemies",{}).items() if c.get("location")==SHELF and c.get("status")!="escaped"]


def _load(s,entrants=()):
    """Quantities on the ledge now; an unknown upper bound does not erase a known lower bound."""
    people=list(dict.fromkeys([*_people(s),*entrants]))
    total=Decimal(0);unknown=[]
    for key in people:
        card=checks.actor(s,key);mass=weight.body_weight(card);gear=weight.carried(card)
        if mass is None:unknown.append(card["name"]+"的当前体重")
        total+=Decimal(str(mass or 0))+Decimal(str(gear["known_lb"]))
        unknown.extend(card["name"]+"的"+name for name in gear["unknown"])
    for row in s.get("ground_items",[]):
        if row.get("location")!=SHELF or not row.get("quantity"):continue
        unit=row.get("ledge_unit_lb")
        if unit is None:
            name=row["item"];v=weight.quantity_weight({"inventory":{name:row["quantity"]}},name,row["quantity"])
            if v is None:unknown.append(name);continue
            total+=Decimal(str(v))
        else:total+=Decimal(unit)*row["quantity"]
    return total,unknown


def _move(s,old,dest,keys):
    from adventures.lost_mine import adventure_bridge as b
    party=[k for k in keys if k in s["party"]]
    if "hero" in party:b._move(s,old,dest,party)
    else:
        for k in party:
            c=s["party"][k];c.update(travel_location=dest,travel_separated=dest!=s.get("scene_location"))
            visits=b.site(s)["visits"].setdefault(c["id"],{});visits[dest]=visits.get(dest,0)+1
    for k in keys:
        if k in s["enemies"]:s["enemies"][k]["location"]=dest


def _collapse(s,total,unknown,out):
    from adventures.lost_mine import adventure_bridge as b
    event={"collapsed":True,"source":SOURCE,"at":s["minutes"],"confirmed_lb":float(total),
           "unknown":unknown,"affected":[]}
    b.site(s)["western_ledge"]=event
    people=_people(s)
    victims=[k for k in people if checks.actor(s,k).get("status") not in {"dead","escaped"}]
    amount=attacks.damage_roll(s,"2d6",out,"岩架向东坍塌的钝击") if victims else 0
    event["rolled_damage"]=amount
    # The book specifies east. Use the already visited eastern foot as the landing landmark.
    if people:_move(s,SHELF,FOOT,people)
    for item in s.get("ground_items",[]):
        if item.get("location")==SHELF:item.update(location=FOOT,position=None)
    for k in victims:
        card=checks.actor(s,k)
        visible=b._sees(s,FOOT,k) if k in s["party"] else bool(card.get("darkvision"))
        passed=b._skill(s,k,"dex","避开坍塌的岩架",out,dc=10,save=True,hidden=False,**barbarian_instinct.witnessed(visible))["success"]
        damage=rules_feat_support.half_damage(s,k,passed,amount,out,area=True)
        before_ground=len(s.get("ground_items",[]))
        damage_module.harm(s,k,damage,out,damage_type="钝击")
        for item in s.get("ground_items",[])[before_ground:]:
            if item.get("owner")==card["name"]:item.update(location=FOOT,position=None)
        if not passed:rules_conditions.apply_condition(s,k,"倒地",{},out)
        event["affected"].append({"id":card["id"],"saved":passed,"incoming_damage":damage})
    desc="整段岩架突然向东坍塌，坡脚堆起一片碎岩。"
    if "hero" in people:
        desc+="你随碎石落到了东侧坡脚。"
        if "倒地" in rules_conditions.all_names(s["party"]["hero"]):desc+="你倒在了碎石间。"
    elif victims:desc+="原先在岩架上的人随它落向坡脚。"
    return desc


def _walk(s,here,keys,cross,out):
    from adventures.lost_mine import adventure_bridge as b
    if _state(s).get("collapsed"):return "岩架已经塌落。这条路中间是缺口。"
    total,unknown=_load(s,keys)
    if total<=LIMIT and unknown:
        return "你暂时停住。还需核对"+"、".join(unknown)+"，才能确定这一脚压上去的后果。角色的身高体重可以按手册登记。"
    origins=[checks.actor(s,k).get("ledge_entered_from") if here==SHELF else here for k in keys]
    if cross and here==SHELF and (len(set(origins))!=1 or origins[0] not in {RIM,FAR}):
        return "先说清要走到近沿还是远沿。目前还在岩架上。"
    if here!=SHELF:
        _move(s,here,SHELF,keys)
        for k in keys:checks.actor(s,k)["ledge_entered_from"]=here
    if total>LIMIT:return _collapse(s,total,unknown,out)
    if cross:
        dest=RIM if origins[0]==FAR else FAR
        _move(s,SHELF,dest,keys)
        return "你走过两处陡坡之间的岩架，停在"+dest.split(" · ")[-1]+"。"
    return "脚下响起零碎的石声。你仍站在岩架上。"


def _can_fly(s,key):
    from adventures.lost_mine import adventure_bridge as b
    c=checks.actor(s,key);form=rules_forms.active(c)
    if not rules_effects.speed(c) or not b._sees(s,c.get("travel_location",RIM),key):return False
    if form and re.search(r"飞行\s*[1-9]\d*\s*尺",form["movement"]):return True
    for effect in s.get("book_bindings",{}).values():
        if effect.get("name")!="飞行术" or effect.get("subject") not in {key,c["id"],c["name"]}:continue
        if not isinstance(effect.get("until"),(int,float)) or effect["until"]<=s["minutes"]+.2:continue
        caster=rules_effects.all_units(s).get(effect.get("caster"),{})
        if effect.get("concentration_spell")!="飞行术" or caster.get("concentration")!="飞行术":continue
        from dm import handbook_service as handbook
        if any(x["id"]==effect.get("source") for x in handbook.spell_references("飞行术")):return True
    return False


def _item(text):
    put=re.fullmatch(r"(?:我)?(?:把|将)(?:我自己的|我带的|自己的|我的)?(?:(\d+|[一二两三四五六七八九十])(?:枚|支|根|个|把|块|捆|磅|件|份|瓶|本|双|面|只|包|盏))?([\u3400-\u9fff]{1,13}?)(?:放|搁|摆)(?:到|在|上)(?:了)?(?:近沿的|眼前的)?(?:岩架|石架)(?:的近沿|的边上|上面|上)?",text)
    if not put:return
    n=put[1] or "一";qty=int(n) if n.isdigit() else ("一二三四五六七八九十".index(n.replace("两","二"))+1)
    return {"item":put[2],"qty":qty}


def intent(text,s,w):
    from adventures.lost_mine import adventure_bridge as b
    here=w["location"]
    if here not in PLACES or not b.site(s) or b.site(s).get("legacy") or s["combat"].get("active"):return
    if "hero" not in b.lookout.present(s,here) or not rules_feat_support.awake(s["party"]["hero"]):return
    t=text.strip().strip("。！! ");group=bool(GROUP.search(t) and not SOLO.search(t))
    if COND.search(t) or COMPLEX.search(t) or len(t)>85:return
    mode=None;extra={}
    if here==RIM and (obj:=_item(t)):
        mode="place";extra=obj
    elif here==RIM and (take:=re.fullmatch(r"(?:我)?(?:从岩架近沿|从岩架上|从岩架近端)?(?:取回|拿回|拾回)(?:我的|那根|那枚|那把|那件|那支)?([\u3400-\u9fff]{1,13})",t)):
        mode="retrieve";extra={"item":take[1]}
    elif here in {FOOT,RIM} and re.fullmatch(r"(?:我)?(?:看看|看一眼|观察|打量|查看)(?:眼前的|西岔的|这段|那段)?(?:岩架|岩架的缺口|岩架近沿|碎岩)(?:的状况)?",t):mode="look"
    elif here in {RIM,SHELF} and re.search(r"返回|退回|折回|折返|退到|走回|撤回|回到",t) and re.search("近沿|近侧|坡脚",t):
        mode="back_foot" if "坡脚" in t else "back_rim"
    elif here==FOOT and re.search(EDGE,t) and re.search("走|爬|上|靠近|来到|前往|去|抵达",t):mode="near"
    elif here in {RIM,FAR} and re.search("飞过|飞越|飞到",t) and re.search("岩架|缺口|对面|远沿|近沿",t):mode="fly"
    elif here in {RIM,FAR,SHELF} and re.search("岩架|石架|对面|远沿",t):
        if re.search("挨个|一个个|逐个|依次|分开|一个一个|一个接一个|轮流",t):
            if re.search(CROSS,t) and re.search("我先走|我先过|我在前|我第一个",t) and group:mode="queue"
            else:return
        elif re.search(CROSS,t):mode="cross"
        elif re.search(ON,t):mode="step"
    if mode:return {"mode":"ledge","act":mode,"group":group,**extra}


def _put(s,op,out):
    card=s["party"]["hero"];name=op["item"];qty=op["qty"]
    inv=card.get("inventory",{});held=sum(v==name for v in card.get("hands",{}).values())+int(card.get("armor")==name)
    if name in {"盾牌","木盾"} and card.get("shield"):held=max(1,held)
    if qty<1 or inv.get(name,0)-held<qty:return "你没有这么多能直接放下的"+name+"。穿戴或持用中的装备得先卸下。"
    if _state(s).get("collapsed"):return "眼前的岩架已经坍塌。"
    if (name in {"水袋","背包","神莓"} or card.get("water_containers",{}).get(name) or
            rules_divination.item_key(card["id"],name) in s.get("arcane_items",{}) or
            any(e.get("name")==name and e.get("holder")=="hero" for e in s.get("light_objects",{}).values()) or rules_forms.active(card)):
        return "这件物品的内容、形态或附着效果需要单独核实。"
    mass=weight.quantity_weight(card,name,qty)
    if mass is None:return name+"的重量尚未确定，东西仍在你手里。"
    mass=Decimal(str(mass))
    total,unknown=_load(s)
    if unknown and total+mass<=LIMIT:
        return "岩架上还有重量不明的负载，需要先核实"+"、".join(unknown)+"。东西仍在你手里。"
    inv[name]-=qty
    if not inv[name]:del inv[name]
    row={"item":name,"quantity":qty,"owner":card["name"],"location":SHELF,"position":None,
         "ledge_unit_lb":str(mass/qty)}
    s.setdefault("ground_items",[]).append(row)
    rules_divination.transfer(s,card["id"],SHELF,name)
    desc=f"你把{name} × {qty}搁在岩架近端，自己仍在坡边。"
    total,unknown=_load(s)
    return desc+(_collapse(s,total,unknown,out) if total>LIMIT else "")


def _take(s,name):
    card=s["party"]["hero"]
    row=next((p for p in s.get("ground_items",[]) if p["location"]==SHELF and p.get("ledge_unit_lb") is not None
              and p["item"]==name and p.get("quantity",0)>0),None)
    if not row:return "在岩架近沿伸手可及的地方，没有这件已放下的东西。"
    row["quantity"]-=1
    if not row["quantity"]:s["ground_items"].remove(row)
    card["inventory"][name]=card["inventory"].get(name,0)+1
    return "你从近沿取回一件"+name+"，脚还在原处。"


def execute(op,s,w):
    from adventures.lost_mine import adventure_bridge as b
    here=w["location"];mode=op["act"];out=[];start=s["minutes"];segments=1
    party=b.kennel._party(s,here) if op["group"] else ["hero"]
    if not all(rules_effects.speed(s["party"][k])>0 for k in party) and mode not in {"look","place","retrieve"}:
        scene="有人当前无法自行移动，需要先处理。"
    elif mode=="look":
        scene=("碎岩已滑向东侧，旧岩架中间留着缺口。" if _state(s).get("collapsed") else "两处陡坡之间夹着一段岩架。") if b._sees(s,here,"hero") else "黑暗里辨不清上方的岩面。"
    elif mode in {"near","back_rim","back_foot"}:
        dest=FOOT if mode=="back_foot" else RIM
        _move(s,here,dest,party)
        scene="你踩过难行的碎石，停在"+dest.split(" · ")[-1]+"。"
        if dest==RIM and b._sees(s,RIM,"hero"):
            scene+=("岩架原处留下缺口。" if _state(s).get("collapsed") else "前方的岩架就在两处陡坡之间。")
    elif mode=="fly":
        if all(_can_fly(s,k) for k in party):
            _move(s,here,RIM if here==FAR else FAR,party);scene="你凭当前的飞行能力离开岩面，从空中飞到对面落脚。"
        else:scene="从这里飞越要有实际可用的飞行能力，并看得见落脚处。你仍在原处。"
    elif mode=="place":scene=_put(s,op,out)
    elif mode=="retrieve":scene=_take(s,op["item"])
    elif mode=="queue":
        receipts=[];segments=0
        for k in sorted(party,key=lambda key:key!="hero"):
            msg=_walk(s,here,[k],True,out);receipts.append(s["party"][k]["name"]+"："+msg.replace("你","其"))
            if s["party"][k].get("travel_location")!=here:segments+=1
            if s["party"][k].get("travel_location")==here or _state(s).get("collapsed"):break
        scene="按你指定的先后，前一人离开岩架才轮到下一人。"+" ".join(receipts)
    else:scene=_walk(s,here,party,mode=="cross",out)
    dest=s.get("scene_location",here)
    if dest!=here or mode in {"place","retrieve"} and scene.startswith(("你把","你从近沿")):
        initiative.clock(s,.2*segments);b.tick(s,out)
    return b._draft(w,dest,scene,party,s,SOURCE,start),out


def context(s,here):
    if here not in PLACES:return {}
    return {"岩架现状":"整段已向东塌落" if _state(s).get("collapsed") else "完整",
            "本人实际位置":here,"岩架上已有生物":[checks.actor(s,k)["name"] for k in _people(s)],
            "现场裁定":"坡脚至近沿是困难地形。察看或杖尖轻触与本人踏上不同。轻触可描述石屑、触感和声音。具体承重、尚未发生的滑落方向及内部构造是幕后信息，写实际观察。崩塌、伤害与跨越由现场结算。原文没有两坡间距、固定绳锚或另一路尽头；只使用已实证的支撑和飞行能力。"}


def validate(s,here,draft):
    if here not in PLACES:return
    scene=draft.get("observations","");dest=draft.get("location") or here
    if re.search(r"(?:^|\n)\s*P[1-9]\d?\s*(?:$|\n)",scene):
        raise ValueError("段落见证编号只在日志 witness 字段使用，正文写实际所见。")
    if not _state(s).get("collapsed") and re.search(r"(?:向|往|朝)东(?:边|侧)?[^。！？\n]{0,8}(?:塌|崩|垮|坠落)",scene):
        raise ValueError("岩架还未坍塌，敲击也无法知道坍塌方向。只写声音、触感和仍待确认的承重。")
    if here!=dest and (dest in {RIM,FAR,SHELF} or re.search("岩架|远沿|西岔上段|另一侧|对面",dest)):
        raise ValueError("在西岔的近沿、岩架和远沿之间移动需要实际现场结算。当前只写已完成的勘察或仍待确认的尝试。")
    if here!=SHELF and re.search(r"(?:你们?|队伍).{0,7}(?:已经|顺利|成功|稳稳地|终于)?(?:踏上了岩架|走上了岩架|走过了岩架|越过了岩架|落在对面|抵达了对面|站在岩架上)",scene):
        raise ValueError("角色仍在已登记位置，不能仅靠叙述越过岩架。")
    if re.search(r"(?:岩架|石架).{0,9}(?:整段|整个|彻底|向东|突然).{0,5}(?:塌了|崩落|塌落|坍塌)",scene) and not _state(s).get("collapsed"):
        raise ValueError("岩架尚未发生负重坍塌。")
    if _state(s).get("collapsed") and re.search(r"(?:那段|这段|原先的|眼前的)岩架.{0,6}(?:依然完整|仍然完整|完好无损)",scene):raise ValueError("先前的岩架已向东坍塌。")
    if re.search(r"(?:说明|证明|确认|确定|发现|肯定|表明).{0,16}(?:不是实心|并非实心|下方是空|底下是空|内部中空|下面有空洞)",scene):
        raise ValueError("敲击只证实听到的声音和触感，不能证实岩架内部构造。可以指出这种响声使角色怀疑下面有空隙。")
    if re.search(r"(?:岩架|承受|承重|承载|限重|重达|超过).{0,12}(?:100|一百|百来)\s*磅",scene):
        raise ValueError("观察岩石不能给出精确承重数值，写实际可见的裂纹、石屑或当轮真实后果。")


def guard(ops,here):
    if here not in PLACES:return
    for op in ops:
        if op.get("op")!="ruling" or op.get("kind") not in {"damage","condition","displacement"}:continue
        reason=" ".join(str(op.get(k,"")) for k in ("reason","source","rule","evidence","description"))
        if SOURCE in reason or re.search(r"岩架|岩棚|岩台|西岔坍塌",reason):
            raise ValueError("这段岩架的坍塌和受伤要在实际重量落上后结算，不能另行预扣。")


def reconcile(s,draft,out):
    """Things can also change while a creature is on the ledge (e.g. picking up gear)."""
    if _state(s).get("collapsed") or not (_people(s) or any(row.get("location")==SHELF and row.get("quantity") for row in s.get("ground_items",[]))):return
    total,unknown=_load(s)
    if total<=LIMIT:return
    scene=_collapse(s,total,unknown,out)
    if s.get("scene_location") in PLACES:
        draft["observations"]+="\n"+scene;draft["location"]=s["scene_location"]
