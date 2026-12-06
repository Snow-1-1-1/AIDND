"""PHB 275, measured point and registered objects for Shatter."""
from engine import checks
from engine import rules_divination
from engine import rules_effects
from engine import rules_silence
import math

from books import library

NAME="粉碎音波"
REF="phb:r275-664"
SCHEMA="粉碎音波选择固定point，半径10尺，源点在60尺内；不要指定排除名单。未登记位置、完全掩护和复杂空间要先确认场景。物件须来自现场记录；只有无人携带的非魔法物件受伤。"


def area(s,key,op):
    place,origin=rules_silence.location(s,key)
    if origin is None and key=="hero":origin=0
    checks.require(place==s.get("scene_location") and place and origin is not None,"先确定施法者当前地点和位置。")
    checks.require(op.get("clear_path",True) is True,"源点与施法者之间有完全掩护。")
    p=rules_silence.coordinates(op["point"])
    checks.require(math.dist(rules_silence.coordinates(origin),p)<=60,"粉碎音波的源点必须在60尺内。")
    keys=[]
    for k,c in rules_effects.all_units(s).items():
        if c.get("status") in {"dead","escaped"} or c.get("presence","present")!="present":continue
        where,pos=rules_silence.location(s,k)
        if where!=place:continue
        if k==key:pos=origin
        checks.require(pos is not None,"先确定同场生物的位置，再裁定粉碎音波的范围。")
        if math.dist(rules_silence.coordinates(pos),p)<=10:keys.append(k)
    given=op.get("targets") or ([op["target"]] if op.get("target") else [])
    checks.require(not given or set(given)==set(keys),"粉碎音波必须包括范围内所有生物。")
    return keys,place,p


def damage_objects(s,place,p,amount,out):
    linked={obj.get("light_object"):obj for obj in s.get("ground_items",[]) if obj.get("light_object")}
    objects=[(obj,linked.get(obj["id"])) for obj in s.get("light_objects",{}).values()]
    objects.extend((row,row) for row in s.get("ground_items",[]) if not row.get("light_object"))
    for obj,ground in objects:
        if obj.get("holder") or obj.get("place",obj.get("location"))!=place or ground is not None and ground.get("quantity",0)<=0:continue
        pos=obj.get("point",obj.get("position"));name=obj.get("name") or obj.get("item")
        if not name or pos is None or math.dist(rules_silence.coordinates(pos),p)>10:continue
        if obj.get("magical") or (ground or {}).get("magical") or rules_divination.item_source(name,library.DB.stat().st_mtime_ns):continue
        if not library.item(name) and (ground or obj).get("magical") is not False:
            out.append(f"{name}的魔法性质尚未确认，物件伤害待裁定。")
            continue
        protected=rules_silence.object_protected(s,{**(ground or {}),**obj})
        damage=0 if protected else amount
        ledger=ground if ground is not None else obj
        if damage:
            ledger["thunder_damage_taken"]=ledger.get("thunder_damage_taken",0)+damage
            if type(ledger.get("hp")) is int:
                ledger["hp"]=max(0,ledger["hp"]-damage)
                if ledger["hp"]==0:
                    ledger["broken"]=True
        out.append(f"{name}完全位于沉默术内，免疫雷鸣伤害。" if protected else f"无人携带的{name}受到{damage}点雷鸣伤害。")
