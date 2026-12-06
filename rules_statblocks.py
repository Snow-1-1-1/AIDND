"""Read attack vocabulary and saving-throw profiles from a monster's printed actions."""
import re

NUM=dict(zip("一二两三四五六七八九", (1,2,2,3,4,5,6,7,8,9)))
STEMS=("触手 触须","咬击 啃咬","尾巴 尾击","喙击 喙啄","徒手 徒手打击","爪击 爪",
       "噩梦 梦魇","死灵 暗蚀","碎片 碎晶","冰寒之握 颤栗之触","奥术飞弹 奥能箭 魔能矢",
       "心灵 灵能","恐怖接触 恐怖交流","眼射线 眼波射线","冲击 爆","震撼 电击","毒爆 毒液爆发")
def stem(name):
    for group in sorted(STEMS,key=lambda g:max(map(len,g.split())),reverse=True):
        root,*others=group.split()
        for word in others:name=name.replace(word,root) if root not in name else name
    return re.sub("不和谐|不和之","不和",name).removesuffix("攻击")

def weapon(unit,term):
    actions=unit.get("attacks",[])
    for act in actions:
        if act["name"]==term:return term
    key=stem(term)
    for act in actions:
        if key and (stem(act["name"])==key or key in stem(act["name"])):return act["name"]
    if term in {"近战","远程","武器",""}:
        return next((a["name"] for a in actions if not term or term in unit["stat_traits"].get(a["name"],"")),None)
    return None

def combo(unit,option):
    text=unit.get("stat_traits",{}).get("多重攻击","").split("。")[0]
    text=re.sub(r"[一二两三四五六七八九\d]+次攻击[,：:]","",text)
    branches=re.split("或者(?!之后)|或是|或(?!者)",text)
    if not text:return []
    if not 1<=option<=len(branches):raise ValueError("没有这套多重攻击组合")
    last=1
    for branch in branches[:option]:
        seq=[]
        for part in re.split(r"(?:和|以及|并且)(?=[一二两三四五六七八九\d]+次)",branch.split(",并")[0]):
            m=re.search(r"([一二两三四五六七八九\d]+)次(.*)",part)
            if m:
                last=NUM.get(m[1]) or int(m[1]);term=m[2].strip(",， ")
            else:term=part
            name=weapon(unit,term.removesuffix("攻击"))
            if not name:return []
            seq.extend([name]*last)
    return seq

STATS={"力量":"str","敏捷":"dex","体质":"con","体魄":"con","智力":"int","感知":"wis","魅力":"cha"}
DAMAGE=r"(钝击|穿刺|挥砍|劈砍|闪电|雷鸣|强酸|火焰|冷冻|寒冷|力场|死灵|暗蚀|黯蚀|光耀|心灵|毒素)"
def save_profile(text):
    text=re.sub(r"\s+","",text).replace("英尺","尺")
    dc=re.search(r"DC(\d+)",text,re.I)
    stat=re.search("("+"|".join(STATS)+")豁免",text)
    if not dc or not stat:return None
    ranges=[int(v) for v in re.findall(r"(\d+)尺",text)]
    zone="cone" if re.search("锥形|锥状|线形|线状|直线",text) else "sphere" if re.search("半径|周围|每个在|每个位于",text) else "chosen"
    radius=re.search(r"(\d+)尺半径|(?:周围|裂隙)(\d+)尺",text)
    area=int(radius[1] or radius[2]) if radius else ranges[0] if ranges else 0
    damage=re.findall(r"\((\d+d\d+(?:[+-]\d+)?)\)(?:点|的|来自[^。()]{1,10}的)*"+DAMAGE+r"(?:伤害|damage)",text)
    condition=re.search(r"(震慑|麻痹|恐慌|中毒|失能|魅惑)(?:状态|的目标)",text)
    return dict(stat=STATS[stat[1]],dc=int(dc[1]),zone=zone,reach=max(ranges,default=0),radius=area,damage=damage,
                half=bool(re.search("减半|一半",text)),condition=condition[1] if condition else "",
                repeat=bool(re.search("回合结束.{0,6}(?:重复|重新|再次)",text)),text=text)

def resistance(unit,minutes):
    cap=unit.get("legendary_resistance",0)
    day=int(minutes//1440)
    if not cap:return False
    pool=unit.get("legendary_resistance_pool",{})
    left=pool.get("remaining",cap) if pool.get("day")==day else cap
    if not left:return False
    unit["legendary_resistance_pool"]={"day":day,"remaining":left-1}
    return True

def resolve_save_action(state,key,name,body,op,out):
    import rules as r
    spec=save_profile(body)
    if not spec:return False
    pos=state["combat"]["positions"];origin=pos[key]
    target=op.get("target") or next(iter(op.get("targets",[])),None)
    r.require(target in pos,"请指明范围方向或目标")
    text=spec["text"];zone=spec["zone"];point=op.get("point",pos[target])
    if "半径" in text and "球心" in text or "开启一道" in text:
        r.require(abs(point-origin)<=spec["reach"],"中心点超出射程")
        center=point
    else:center=origin
    if zone=="chosen":
        targets=op.get("targets",[target])
        limit=2 if "两个" in text else len(pos) if "选择的生物" in text else 1
        r.require(isinstance(targets,list) and 0<len(targets)<=limit and len(set(targets))==len(targets),"目标数不符")
        r.require(all(t in pos and t!=key and abs(pos[t]-origin)<=spec["reach"] for t in targets),"目标超出射程")
    else:
        direction=1 if pos[target]>=origin else -1
        targets=[t for t,p in pos.items() if (t!=key or center!=origin) and abs(p-center)<=spec["radius"]
                 and (zone!="cone" or (p-origin)*direction>=0)]
        r.require(target in targets,"目标不在模板内")
    if "传送至" in text:
        dest=r.integer(op.get("destination"),origin-spec["reach"],origin+spec["reach"],"传送落点")
        r.require(dest not in pos.values(),"落点已被占据")
        pos[key]=dest
    rolls=[] if "回合开始时受到" in text else [(r.damage_roll(state,d,out,name),kind) for d,kind in spec["damage"]]
    for t in targets:
        c=r.actor(state,t)
        excluded=re.search(r"(?:且不是|且非)([㐀-鿿]+?)(?:的生物|的每个生物)",text)
        if excluded and any(excluded[1] in label for label in (c.get("creature_type",""),c.get("species",""))):continue
        if "可见" in text or "看到" in text:
            if not r.conditions.sees_unit(state,key,t,r.distance(state,key,t)):continue
        ctx={**op,"against_condition":spec["condition"],"breath":"吐息" in name,"source_type":r.actor(state,key).get("creature_type")}
        passed=r.d20(state,out,name+"豁免",r.save_bonus(state,t,spec["stat"]),spec["dc"],actor_key=t,save_ability=spec["stat"],context=ctx)[0]
        for amount,kind in rolls:
            value=amount if not passed else amount//2 if spec["half"] else 0
            if value:r.harm(state,t,value,out,key,damage_type=kind)
        if passed:continue
        if "专注状态将被打破" in text:r.effects.stop_concentration(state,t,out)
        if "被拉至" in text:
            pos[t]=nearest(center,{p for k,p in pos.items() if k!=t})
        condition=spec["condition"]
        fx=None
        if condition:
            before=len(c.get("effects",[]))
            r.conditions.apply_condition(state,t,condition,{"minutes":1,"origin":key,"source":name},out)
            if len(c["effects"])>before:fx=c["effects"][-1]
        elif re.search(r"速度.{0,5}(?:0尺|为0)",text):
            fx={"name":name,"speed_zero":True};c.setdefault("effects",[]).append(fx)
        if fx is not None:
            if spec["repeat"]:fx["monster_repeat_save"]=[spec["stat"],spec["dc"]]
            if "分钟" not in text:
                fx["until"]=state["minutes"]+.2
                fx["turn_limit"]=[t if re.search("其(?:下个|下一个)回合",text) else key,"start" if "回合开始" in text else "end"]
                if fx["turn_limit"]==[key,"end"]:fx["skip_boundary"]=True
            if "速度减半" in text:fx["half_speed"]=True
            if "无法采取反应" in text:fx["no_reaction"]=True
            if "回合开始时受到" in text:fx["turn_damage"]=spec["damage"]
    return True

def nearest(point,occupied):
    for n in range(len(occupied)+1):
        for p in (point+5*n,point-5*n):
            if p not in occupied:return p

def boundary(state,key,phase,out):
    import rules as r
    for t,c in r.effects.all_units(state).items():
        due=[f for f in c.get("effects",[]) if f.get("turn_limit")==[key,phase] and not f.pop("skip_boundary",False)]
        if due:r.effects.remove(state,t,lambda f:f in due)
    if phase=="start":
        card=r.actor(state,key)
        if card.get("legendary_max"):card["legendary_remaining"]=card["legendary_max"]
        for fx in list(card.get("effects",[])):
            for dice,kind in fx.get("turn_damage",[]):
                r.harm(state,key,r.damage_roll(state,dice,out,fx["name"]),out,fx.get("caster_id"),damage_type=kind)

def legendary_end(state,previous,out,choices):
    import rules as r
    combat=state["combat"]
    for key in combat["order"]:
        c=r.actor(state,key);actions=c.get("legendary_actions",{})
        if not actions or key==previous or c["status"]!="alive" or c.get("banished") or key in combat.get("surprised",[]) or r.conditions.all_names(c)&r.conditions.INCAPACITATED:continue
        budget=c.get("legendary_remaining",c["legendary_max"])
        enemies=[t for t in state["party"] if t in combat["positions"] and r.actor(state,t)["status"]=="alive"]
        choice=choices.get(key,{})
        if not enemies or choice is None:continue
        r.require(isinstance(choice,dict),"传奇动作须给出名称与目标")
        target=choice.get("target",min(enemies,key=lambda t:r.distance(state,key,t)))
        r.require(target in combat["positions"],"传奇动作目标不在场上")
        for name,entry in actions.items():
            if choice.get("name",name)!=name or budget<entry["cost"]:continue
            body=entry["text"];reach=re.search(r"(\d+)(?:英)?尺",body)
            if reach and r.distance(state,key,target)>int(reach[1]):continue
            if "不利" in body or "劣势" in body:
                if any(f.get("name")==name for f in r.actor(state,target).get("effects",[])):continue
                r.actor(state,target).setdefault("effects",[]).append({"name":name,"legendary_disadvantage":True,"until":state["minutes"]+.2,"turn_limit":[target,"end"]})
            elif save_profile(body):resolve_save_action(state,key,name,body,{**choice,"target":target},out)
            elif "攻击" in body:
                term=re.search(r"(?:一次|进行)([^。]+?)攻击",body);w=weapon(c,term[1]) if term else None
                if not w:continue
                distance=re.search(r"(?:触及|范围)(?:范围)?\s*(\d+)",c["stat_traits"].get(w,""))
                if r.distance(state,key,target)>int(distance[1] if distance else 5):continue
                r.attack(state,{"actor":key,"target":target,"weapon":w},out,legendary=True)
            elif "移动" in body:
                feet=r.integer(choice.get("feet",0),-r.effects.speed(c),r.effects.speed(c),"传奇移动")
                combat["positions"][key]+=feet
            else:continue
            c["legendary_remaining"]=budget-entry["cost"]
            out.append(f"{c['name']}使用传奇动作{name}，剩余{c['legendary_remaining']}次。");break
