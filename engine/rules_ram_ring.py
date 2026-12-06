"""Ring of the Ram, DMG p144. Activation owns its roll, charge cost, and result."""
from engine import item_actions as book_actions
from engine import attacks
from engine import checks
from engine import damage as damage_module
from engine import initiative
from engine import rules_conditions
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_forms
from engine import rules_images
import hashlib
import re
import unicodedata

from books import library


ITEM="公羊戒指"
SOURCE="dmg:r144-321"
SCHEMA="""
ram_ring 激活已持有、同调并着装的公羊戒指。actor、source:dmg:r144-321、amount:1至3，任选 target:在场生物ID 或
object:场上物件名称。破物还需cr_source:该物件破坏条文id、quote:含力量DC和破开方式的原句。现有光源物件可传object_id。
冒险书固定设施需与当前房间或已描述场景相符。point是目标在场景中的坐标，也可用distance说明相距几尺；战斗沿用已登记坐标；同格推开时用direction:1/-1。
一次激活自带动作、检定、消耗、伤害和推移；不要附加charges、check或ruling。结果可用when:success/failure。黎明恢复仍用charges(mode:dawn)。
公羊戒指来自场上掉落物用pickup。已叙述的实际交付或现场宝藏表真实掷出的戒指可用item登记，系统核对领取记录。
"""


def source(sources,key,allowed):
    h=next((s for s in sources if s.get("id")==key),None)
    canonical=library.read(key) if h and isinstance(key,str) else None
    checks.require(canonical and canonical["kind"] in allowed,"本次须查到对应的完整本地条文")
    return canonical


def inventory_receipt(state,op,context):
    """A handbook description or a player's claim does not put a ring in a pack."""
    c=checks.actor(state,op.get("actor","hero"));scene=(context or {}).get("last_scene","")
    checks.require(op.get("quantity")==1,"逐枚领取已经取得的公羊戒指")
    recipient=checks.string(c["name"],"领取者",90)
    who="(?:" + ("你|" if op.get("actor","hero")=="hero" else "")+"队伍|"+re.escape(recipient)+")"
    lines=re.split(r"[。！？\n]",scene)
    actual=next((s for s in lines if ITEM in s and
                 (re.search(who+r"[^。]{0,12}(?:获得|取得|捡起|收下|领取|找到了)[^。]{0,18}公羊戒指",s)
                  or re.search(r"(?:把|将)[^。]{0,10}公羊戒指[^。]{0,10}(?:交给|递给|送给|授予)"+who,s)
                  or re.search(r"(?:交给|递给|授予|奖励)"+who+r"[^。]{0,10}公羊戒指",s))
                 and not re.search("如果|假如|可能|愿意|打算|将会|尚未|没有|未能|并未|没能|并非|拒绝",s)),None)
    receipts=state.setdefault("ring_receipts",[])
    in_treasure=bool(re.search("宝藏|宝箱|战利品|财宝|藏宝|奖励",scene))
    def is_award(row):
        return bool(re.fullmatch(r"公羊戒指(?:\s+ring of the ram)?",str(row.get("result","")).strip(),re.I)
                    and row.get("source") and row.get("place")==state.get("scene_location",""))
    if "loot_roll" in op or not actual and in_treasure:
        if "loot_roll" in op:i=checks.integer(op["loot_roll"],0,len(state["rolls"])-1,"战利品掷骰序号")
        else:i=next((i for i in range(len(state["rolls"])-1,-1,-1) if is_award(state["rolls"][i]) and
                     f"roll/{i}/{state['rolls'][i]['source']}" not in receipts),None)
        checks.require(i is not None,"没有本地已经掷出且尚未领取的公羊戒指")
        row=state["rolls"][i]
        checks.require(is_award(row) and in_treasure,"没有当前位置已经确认可领取且抽到该戒指的宝藏")
        table=library.read(row["source"])
        checks.require(table and re.search(r"魔法物品表\s*[A-I]\b|Magic Item Table [A-I]\b",table["title"],re.I),"须来自已结算的魔法物品掉落表")
        token=f"roll/{i}/{row['source']}"
    else:
        checks.require(actual,"须有上一场已发生的交付或领取；地上已登记的物品请用pickup")
        token=hashlib.sha256((state.get("scene_location","")+"\n"+actual).encode()).hexdigest()
    checks.require(token not in receipts,"这次取得的公羊戒指已经入账")
    receipts.append(token)


def validate_batch(ops):
    rings=[o for o in ops if isinstance(o,dict) and o.get("op")=="ram_ring"]
    for o in ops:
        if not isinstance(o,dict):continue
        kind=o.get("op")
        if kind in ("ruling","effect") and o.get("source")==SOURCE or kind=="use" and ITEM in str(o.get("name","")):
            raise ValueError("公羊戒指的伤害和推移由同一次激活结算")
        if not rings:continue
        if kind=="check" and o.get("actor","hero") in {rr.get("actor","hero") for rr in rings}:
            why=str(o.get("reason",""))
            if ITEM in why or any(rr.get("object") and (rr["object"] in why or o.get("target")==rr["object"] or not why)
                                  for rr in rings if isinstance(rr.get("object"),str)):
                raise ValueError("破物检定由公羊戒指自身完成，无需再掷检定")


def _sight(state,key,point,target=None):
    user=checks.actor(state,key);loc=state.get("scene_location","")
    pos=rules_exploration_magic.pos(state,key);distance=rules_exploration_magic.separation(point,pos)
    checks.require(distance<=60,"公羊戒指的目标超过60尺")
    names=rules_conditions.all_names(user)
    blind=rules_conditions.blindsight(user,names);true=rules_images.truesight(user)
    by_blind=bool(blind and distance<=blind)
    checks.require("目盲" not in names or by_blind,"公羊戒指须能看见目标")
    checks.require(not rules_exploration_magic.dark_line(state,key,point=point),"魔法黑暗阻隔了视线")
    if target:
        enemy=checks.actor(state,target);tags=rules_effects.effect_names(enemy)
        checks.require(rules_exploration_magic.place(state,target,loc)==loc,"该目标不在当前地点")
        checks.require(not tags&{"隐形术","高等隐形术","隐形"} or "妖火" in tags or "识破隐形" in names or
                  by_blind or true and distance<=true,"公羊戒指不能瞄准未看见的隐形目标")


def _point(state,key,op,known,default=None):
    origin=rules_exploration_magic.pos(state,key)
    distance=op.get("distance")
    if distance is not None:
        distance=checks.integer(distance,0,20000,"与目标相距尺数")
        if known is None and "point" not in op:
            x,y,z=rules_exploration_magic.coords(origin)
            default=[x+distance,y,z]
    if known is None:known=rules_exploration_magic.location_point(op.get("point",default))
    checks.require("point" not in op or rules_exploration_magic.separation(known,op["point"])==0,"目标实际位置与所报不符")
    checks.require(distance is None or rules_exploration_magic.separation(known,origin)==distance,"所报距离与目标实际位置不符")
    return known


def _creature(state,op,key,amount,out):
    target=op["target"];unit=checks.actor(state,target)
    checks.require(unit["status"] not in {"dead","escaped"},"须指定仍在场的生物")
    combat=state["combat"];scene=state.get("scene_location","")
    active=combat.get("active")
    places=combat.get("positions",{}) if active else state.setdefault("scene_positions",{}).setdefault(scene,{})
    if active:checks.require(target in combat["order"],"目标未加入本次战斗")
    pos=places.get(key,0)
    x,y,z=rules_exploration_magic.coords(pos)
    point=_point(state,key,op,pos if key==target else places.get(target),[x+5,y,z])
    _sight(state,key,point,target)
    rules_conditions.check_hostility(state,key,[target])
    distance=rules_exploration_magic.separation(point,pos)
    if not distance:
        direction=op.get("direction")
        checks.require(type(direction) is int and direction in (-1,1),"同格时请指定向哪侧推离")
    if not active:places.update({key:pos,target:point})
    hit,face=checks.d20(state,out,f"{ITEM}攻击{unit['name']}",7,unit["ac"],attack=True,actor_key=key,target_key=target,
                   context={"magic_item":ITEM,"cover":op.get("cover","none")})
    if hit:
        critical=face==20 or rules_conditions.critical_near(state,key,target)
        damage=attacks.damage_roll(state,f"{2*amount}d10",out,ITEM,critical)
        damage_module.harm(state,target,damage,out,key,critical,damage_type="力场",attack_hit=True)
        feet=5*amount
        if active:
            direction=(1 if point>pos else -1) if distance else direction
            rules_conditions.move(state,target,{"feet":direction*feet},out,forced=True)
            state.setdefault("scene_positions",{}).setdefault(scene,{}).update(places)
        elif type(point) in (int,float) and type(pos) in (int,float):
            sign=(1 if point>pos else -1) if distance else direction
            places[target]=point+sign*feet
        else:
            dest=rules_exploration_magic.coords(point)
            away=[(b-a)/distance for a,b in zip((x,y,z),dest)] if distance else [direction,0,0]
            places[target]=rules_exploration_magic.location_point([b+d*feet for b,d in zip(dest,away)])
        if not active:out.append(f"{unit['name']}被公羊戒指推远 {feet} 尺。")
    return hit


def _norm(s):return re.sub(r"[\s*]", "",unicodedata.normalize("NFKC",s))


def _object(state,op,key,amount,out,sources,context):
    name=checks.string(op["object"],"已在场的物件",90);loc=state.get("scene_location","")
    h=source(sources,op.get("cr_source"),{"campaign","phb","dmg"})
    quote=_norm(checks.string(op.get("quote"),"物件破坏DC原句",500))
    checks.require(quote in _norm(h["text"]),"破物门槛须逐字见于当前本地条文")
    title=re.sub(r"[（(]第\s*\d+\s*行[）)]$","",h["title"].rsplit(" · ",1)[-1])
    checks.require(_norm(name) in quote or _norm(name)==_norm(title),"破物门槛须属于同一物件")
    found=[]
    for sentence in re.split(r"[。；;\n]",quote):
        action=re.search(r"破开|破坏|撞开|撞破|打碎|砸碎|折断|扯断|挣断|扳开|掰弯|强行(?:拉开|打开|撬开|扭断|弄断|破开)|拉断|扭断",sentence)
        if not action:continue
        for m in re.finditer(r"(?:DC(\d+)(?:的)?力量(?:\([^)]*\))?检定|力量(?:\([^)]*\))?检定(?:的DC(?:为)?|DC)(\d+))",sentence,re.I):
            found.append((int(m[1] or m[2]),action[0]))
    checks.require(len(found)==1,"需唯一对应破物尝试的力量检定DC；开锁、攀爬或豁免不能代替")
    dc,verb=found[0];checks.require(op.get("dc",dc)==dc,"破物DC与条文不符")
    lights=state.get("light_objects",{})
    if op.get("object_id"):
        obj=lights.get(op["object_id"])
        checks.require(obj and obj["name"]==name,"指定物件不存在或名称不符")
    else:
        candidates=[v for v in lights.values() if v["name"]==name and rules_exploration_magic.anchor_position(state,{"object_id":v["id"]})[0]==loc]
        checks.require(len(candidates)<=1,"同名物件请用object_id区分")
        obj=candidates[0] if candidates else None
    grounds=[d for d in state.get("ground_items",[]) if d.get("item")==name and d.get("location")==loc and d.get("quantity",0)>0
             and (not obj or d.get("light_object")==obj["id"])]
    checks.require(len(grounds)<=1,"须明确场上同名物件的位置")
    ground=grounds[0] if grounds else None
    hierarchy=h["title"].split(" · ")[2:-1]
    rooms=[re.sub(r"^\d+\.\s*","",part) for part in hierarchy]
    public=(context or {}).get("last_scene","")
    present=any(len(z)>=2 and (z in loc or name in public and z in public) for z in rooms)
    if h["kind"]=="campaign":
        checks.require(present or (ground or {}).get("source")==h["id"] or (obj or {}).get("source")==h["id"],
                  "该冒险条文的设施不在现场")
    if obj:
        checks.require(not obj.get("holder") and obj.get("place")==loc,"目标不在现场或正被携带、着装")
        checks.require(not obj.get("covered") and obj.get("visible",True),"物件被遮挡，无法看见")
        point=obj["point"];object_key=obj["id"]
    elif ground:
        checks.require(ground.get("visible",True),"看不见这件物品")
        point=ground.get("position");object_key="地面/"+name+"/"+str(point)
        if ground.get("quantity",0)>1:object_key+="/"+str(ground["quantity"])
        point=_point(state,key,op,point,rules_exploration_magic.pos(state,key))
    else:
        # A map feature can be addressed from its actual room. Portable equipment
        # needs a ground/object record so a carried copy cannot be silently targeted.
        checks.require(h["kind"]=="campaign" and loc and present and
                  any(w in name for w in ("门","闸","栏","墙","栅","门闩","吊桥","支柱")),"现场没有登记该无人着装或携带的物件")
        object_key=h["id"]+"/"+name
        fixtures=state.setdefault("known_fixtures",{}).setdefault(loc,{})
        point=fixtures.get(object_key)
        if point is None:
            point=_point(state,key,op,None)
            fixtures[object_key]=point
    _point(state,key,op,point)
    _sight(state,key,point)
    records=state.setdefault("broken_objects",{}).setdefault(loc,{})
    checks.require(object_key not in records,"此物件已经被破开")
    passed,_=checks.d20(state,out,f"{ITEM}破开{name}",5*amount,dc)
    if passed:
        opened="开" in verb
        status="已破开" if opened else "已毁坏"
        records[object_key]={"name":name,"result":status,"action":verb,"source":h["id"],"dc":dc,"point":point,"minute":state["minutes"]}
        if ground and not opened:
            ground["quantity"]-=1
            if not ground["quantity"]:state["ground_items"].remove(ground)
        if obj and not opened:
            for fx in list(state.get("light_sources",[])):
                if fx.get("object_id")==obj["id"]:rules_exploration_magic.finish(state,fx,"附着物被摧毁")
            lights.pop(obj["id"],None)
        out.append(f"{name}{status}。")
    return passed


def activate(state,op,out,sources,context):
    key=op.get("actor","hero");card=checks.actor(state,key)
    checks.require(key in state["party"] and (not rules_forms.active(card) or rules_forms.wild(card)),"须由能使用装备的持有者启动")
    h=source(sources,op.get("source"),{"dmg"})
    checks.require(h["id"]==SOURCE and op.get("item",ITEM)==ITEM,"须引用公羊戒指自己的条文")
    checks.require(card["inventory"].get(ITEM,0)>0 and ITEM in card.get("attuned",[]) and ITEM in card.get("worn_magic",{}),
              "须实际持有、同调并着装公羊戒指")
    checks.require(op.get("visible",True) is True,"公羊戒指的目标必须能够看见")
    amount=checks.integer(op.get("amount"),1,3,"本次消耗充能")
    checks.require(bool(op.get("target"))!=bool(op.get("object")),"选择一名生物或一个物件")
    initiative.spend(state,key,"action")
    book_actions.update_charges(state,{"amount":amount},card,ITEM,book_actions.norm(h["text"]),out)
    if op.get("target"):return _creature(state,op,key,amount,out)
    return _object(state,op,key,amount,out,sources,context)
