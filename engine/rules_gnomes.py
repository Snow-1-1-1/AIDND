"""PHB 37: rock gnome clockwork and simple forest gnome communication."""
from engine import scene_coordinates as geo
from engine import checks
from engine import initiative
from engine import rules_beasts
from engine import rules_dragonborn
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_familiar
from engine import rules_forms
from engine import rules_minor_magic
from engine import rules_silence
import re
from uuid import uuid4

from books import library

ROCK="phb:r37-961"
FOREST="phb:r37-538"
MATERIAL="发条材料（价值10金币）"
KINDS=("发条玩具","打火机","音乐盒")
SCHEMA=f""" 岩侏儒修补匠用 tinker,actor,mode:build/maintain/dismantle/place/take/open/close/ignite/restart/rebuild/collect/watch/strike。build.kind为发条玩具、打火机或音乐盒；可填design（玩具外形或盒内固定曲名）、song_minutes（曲长，分钟）。其余操作用device为已登记编号或能唯一确定的类型，ignite.subject为实际火把/蜡烛/小营火。工具须为可用的修理工具；制作消耗实际{MATERIAL}一份和1小时。材料可用真实商人报价及trade成交（品名{MATERIAL}）。每人同时三个；24小时到期归还实物材料，提前维修再花一小时。collect收回手边实际停转装置的原料，rebuild用原料重做。strike仅为对手边地上装置的徒手一击。不要另计同一时间、物品或效果。森林侏儒和小型或更小野兽能用声音和手势简单交流，用 gnome_speech:actor,target,message（玩家自己的一个短句）。目标的亲历、意愿依现场。"""

def capable(s,k):
    c=s.get("party",{}).get(k)
    checks.require(c and c.get("status")=="alive" and not rules_effects.effect_names(c)&rules_effects.INCAPACITATED
              and rules_dragonborn.present(s,k,c),"需要在场且清醒、能够行动的队员。")
    checks.require(not rules_forms.active(c),"当前兽形不能使用这项需要修理工具或侏儒手势的动作。")
    return c

def devices(s):
    return s.get("gnome_devices",[])

def owned(s,c):
    return [d for d in devices(s) if d["creator"]==c["id"] and d["active"]]

def locate(s,d):
    for k,c in s["party"].items():
        if c["inventory"].get(d["item"],0)>0:return k,c,None
    for c in s.get("fallen",[]):
        if c.get("inventory",{}).get(d["item"],0)>0:return c["id"],c,None
    ground=next((g for g in s.get("ground_items",[]) if g.get("item")==d["item"] and g.get("quantity",0)>0),None)
    return None,None,ground

def change_inventory(c,name,amount,source):
    inv=c["inventory"];left=inv.get(name,0)+amount
    checks.require(left>=0,"背包没有足够的"+name+"。")
    if left:inv[name]=left
    else:inv.pop(name,None)
    c.setdefault("inventory_history",[]).append({"item":name,"quantity":amount,"source":source})

def stop(s,d,reason):
    if not d["active"]:return
    _,holder,ground=locate(s,d)
    d.update(active=False,reason=reason,playing=False)
    if holder:
        change_inventory(holder,d["item"],-1,reason)
        change_inventory(holder,MATERIAL,1,"修补匠收回原材料 · PHB37")
    elif ground:
        ground.update(item=MATERIAL,source="修补匠收回原材料 · PHB37",tinker_origin=d["id"])
    d["materials_returned"]=bool(holder or ground)

def service(s):
    for d in devices(s):
        if d["active"] and s["minutes"]>=d["until"]:stop(s,d,"24小时到期停转")
        elif d.get("playing") and s["minutes"]>=d["song_end"]:d["playing"]=False

def lore(c,ability,skill,op,ctx):
    if c.get("race")!="岩侏儒" or rules_forms.active(c) or ability!="int" or skill!="历史" or op.get("save"):return False
    context=(ctx or {}).get("request","")
    topic=r"魔法物品|炼金(?:物品|制品)|工艺元件|机械元件|发条装置"
    reason=op.get("reason","")
    return bool(isinstance(reason,str) and re.search(topic,reason) and (not context or re.search(topic,context)))

def toy_step(s,k,out):
    owner=s["party"].get(k)
    if not owner:return
    for d in owned(s,owner):
        _,_,ground=locate(s,d)
        if d["kind"]!="发条玩具" or not ground or ground["location"]!=s.get("scene_location"):continue
        toy_step_one(s,d,out)

def local(s,k,op):
    c=checks.actor(s,k);ident=op.get("device")
    candidates=[d for d in devices(s) if d["active"] and ident in (d["id"],d["item"],d["kind"])]
    here,pos=rules_minor_magic.actor_point(s,k)
    matches=[]
    for d in candidates:
        holder,_,ground=locate(s,d)
        if holder==k or ground and ground["location"]==here and geo.distance(ground["position"],pos)<=5:matches.append(d)
    checks.require(len(matches)==1,"请选择手边的一个实际运转装置；同款有多个时请给出编号。")
    return matches[0]

def crafted(s,k,c,op,out):
    kind=op.get("kind");checks.require(kind in KINDS,"可制作发条玩具、打火机或音乐盒。")
    checks.require(sum(d["until"]>s["minutes"]+60 for d in owned(s,c))<3,"同一侏儒最多同时激活三个装置。")
    checks.require(c["inventory"].get(MATERIAL,0)>0,"需要背包中有一份价值10金币的发条材料。可先向当地有货的商人询价。")
    design=op.get("design") or {"发条玩具":"老鼠","音乐盒":"一首短曲","打火机":"打火机"}[kind]
    checks.require(isinstance(design,str) and 1<=len(design)<=30,"请给出简短的玩具外形或固定曲名。")
    minutes=op.get("song_minutes",1)
    checks.require(type(minutes) in (int,float) and 0<minutes<=1440,"曲长需为可以在装置运转期间奏完的分钟数。")
    change_inventory(c,MATERIAL,-1,"制作发条装置 · PHB37")
    initiative.clock(s,60);ident=uuid4().hex[:8];name=f"{kind}〔{ident}〕"
    d={"id":ident,"item":name,"creator":c["id"],"kind":kind,"design":design,"size":"超小型","ac":5,"hp":1,
       "active":True,"playing":False,"built_at":s["minutes"],"until":s["minutes"]+1440,"source":ROCK}
    if kind=="音乐盒":d["song_minutes"]=minutes
    s.setdefault("gnome_devices",[]).append(d);change_inventory(c,name,1,"修补匠制成 · PHB37")
    out.append(f"{c['name']}用修理工具工作1小时，消耗一份价值10金币的材料，制成{name}（超小型，AC 5，HP 1）。从现在起运转24小时。")
    if kind=="发条玩具":out.append("玩具外形："+design+"。")
    if kind=="音乐盒":out.append(f"盒内固定曲目《{design}》，这段旋律长{minutes:g}分钟。")

def action(s,op,out,ctx):
    k=op.get("actor","hero");c=capable(s,k);mode=op.get("mode")
    if mode=="collect":
        here,pos=rules_minor_magic.actor_point(s,k)
        piles=[g for g in s.get("ground_items",[]) if g.get("tinker_origin") and g["item"]==MATERIAL and g["quantity"]>0
               and g["location"]==here and geo.distance(pos,g["position"])<=5 and (not op.get("device") or op["device"]==g["tinker_origin"])]
        checks.require(len(piles)==1,"请选择手边一份确实留在现场的发条材料；多份时请指明原装置编号。")
        piles[0]["quantity"]-=1;change_inventory(c,MATERIAL,1,"取回地面的发条材料 · PHB37")
        out.append("已捡回一份价值10金币的发条材料。");return
    if mode in {"restart","rebuild"}:
        ident=op.get("device")
        matches=[d for d in devices(s) if d["creator"]==c["id"] and ident in (d["kind"],d["id"],d["item"])]
        checks.require(len(matches)==1,"请选择一个已记录的装置，若同款不止一件请指明编号。")
        old=matches[0]
        if mode=="rebuild":
            checks.require(not old["active"],"这件装置仍然在运转。")
            op={"op":"tinker","mode":"build","actor":k,"kind":old["kind"],"design":old["design"],"song_minutes":old.get("song_minutes",1)}
            mode="build"
        else:
            checks.require(old["active"],"该装置已停转，材料已脱离机芯；若要用收回的材料重做同款，需要修理工具和1小时。")
            if old["kind"]!="音乐盒":local(s,k,op);out.append("这个发条装置仍在运转。");return
            mode="open"
    if mode in {"build","maintain","dismantle"}:checks.require(c["race"]=="岩侏儒","制作、维修、主动停转是岩侏儒的修补匠特性。")
    if mode in {"build","maintain"}:
        checks.require(c["inventory"].get("修理工具",0)>0,"需要实际持有工匠工具中的修理工具；工具熟练本身不提供实物。")
        checks.require(not s["combat"].get("active"),"制作或维修需要完整1小时；先攻中的本回合不足以完成。")
    if mode=="build":return crafted(s,k,c,op,out)
    d=local(s,k,op);holder,_,ground=locate(s,d);here,pos=rules_minor_magic.actor_point(s,k)
    if mode in {"take","place","open","close"} and s["combat"].get("active"):
        checks.require(rules_beasts.on_turn(s,k),"请在自己的回合与物件互动。")
        b=initiative.turn_budget(s,k)
        if b.get("drawn"):initiative.spend(s,k,"action")
        b["drawn"]=True
    if mode in {"maintain","dismantle"}:checks.require(d["creator"]==c["id"],"须由制造这个装置的侏儒维护或主动停转。")
    if mode=="maintain":
        d["until"]=s["minutes"]+60+1440;initiative.clock(s,60)
        out.append(f"{c['name']}花1小时维修{d['item']}，从修好起再运转24小时。")
    elif mode=="dismantle":
        initiative.spend(s,k,"action");stop(s,d,"制造者主动停转")
        if ground:
            ground["quantity"]=0;change_inventory(c,MATERIAL,1,"从手边停转的装置取回材料 · PHB37")
        out.append(f"{d['item']}停止运转，已取回价值10金币的原材料。")
    elif mode=="strike":
        checks.require(ground,"请指定触及范围内放在地上的装置。")
        initiative.spend(s,k,"action");hit,face=checks.d20(s,out,c["name"]+" 徒手攻击"+d["item"],checks.mod(c,"str")+checks.proficiency(c),5,actor_key=k,attack=True,ability="str")
        if face==20 or hit and face!=1:
            loss=max(0,1+checks.mod(c,"str"));d["hp"]=max(0,d["hp"]-loss)
            out.append(f"徒手击中，造成{loss}点钝击伤害；装置剩余{d['hp']} HP。")
            if not d["hp"]:stop(s,d,"装置受损停转")
    elif mode=="place":
        checks.require(holder==k,"先取起或持有这个装置。")
        change_inventory(c,d["item"],-1,"放在地上")
        s.setdefault("ground_items",[]).append({"item":d["item"],"quantity":1,"location":here,"position":pos,"source":ROCK})
        out.append(f"{d['item']}放在{here}脚下。")
        if d["kind"]=="发条玩具" and not s["combat"].get("active"):toy_step_one(s,d,out)
    elif mode=="take":
        checks.require(ground,"只能捡起地上的这个装置。");ground["quantity"]=0
        change_inventory(c,d["item"],1,"取起实际发条装置");out.append("已收起"+d["item"]+"。")
    elif mode=="watch":
        checks.require(d["kind"]=="发条玩具" and ground,"只能观察已放在地上的发条玩具随回合移动。")
        checks.require(not s["combat"].get("active"),"先攻中玩具会在制造者的回合自动走一步。")
        initiative.clock(s,.1)
        if d["active"]:toy_step_one(s,d,out)
    elif mode in {"open","close","song_end"}:
        checks.require(d["kind"]=="音乐盒","只有音乐盒可以开合奏乐。")
        if mode=="song_end":checks.require(s["minutes"]>=d.get("song_end",float("inf")),"曲目尚未奏完，可以主动合上盒盖。")
        if mode=="open":
            checks.require(not d["playing"],"这首固定曲目正在播放。")
            d.update(playing=True,song_end=s["minutes"]+d["song_minutes"])
            out.append(f"音乐盒以适中音量奏响《{d['design']}》，曲终或合盖时停止。")
        else:d["playing"]=False;out.append("音乐盒停止发声。")
    elif mode=="ignite":
        checks.require(d["kind"]=="打火机","需要使用发条打火机。")
        subject=op.get("subject");checks.require(isinstance(subject,str) and 0<len(subject)<=60,"请指出实际要点燃的火把、蜡烛或小营火。")
        proxy={"spell":"德鲁伊伎俩","utility":{"mode":"ignite","subject":subject}}
        bound=rules_minor_magic.observed(s,proxy,k,ctx)["utility"];obj=s["light_objects"][bound["object_id"]]
        pl,pt=rules_minor_magic.object_location(s,obj);checks.require(pl==here and pt is not None and geo.distance(pt,pos)<=5,"打火机的小火焰必须能触及引火物。")
        initiative.spend(s,k,"action");rules_minor_magic.fire(s,obj,"ignite",k,out)
        out.append("打火机的微小火焰点着了"+subject+"。")
    else:raise ValueError("未知的修补匠装置动作。")

def toy_step_one(s,d,out):
    _,_,g=locate(s,d)
    delta=5 if checks.dice(2)==2 else -5
    g["position"]+=delta;d["steps"]=d.get("steps",0)+1
    out.append(f"{d['design']}发条玩具在地上随机向战线{'正' if delta>0 else '负'}向走5尺，模仿{d['design']}发声。")

def visible(s,k):
    c=checks.actor(s,k)
    return [{"id":d["id"],"kind":d["kind"],"design":d["design"],"ac":d["ac"],"hp":d["hp"],"remaining_minutes":max(0,d["until"]-s["minutes"]),
             "playing":d.get("playing",False),"source":ROCK} for d in owned(s,c)]


EXAMPLES=("松鼠","獾","兔子","鼹鼠","啄木鸟")

def scene_animal(name,clues):
    # Named PHB examples can exist in an observed scene without a combat record.
    if name not in EXAMPLES:return False
    for line in reversed(clues):
        for clause in reversed(re.split("[。！？；\n]",line)):
            if name not in clause:continue
            if re.search(r"离开|消失|跑远|逃走|死去|死了|尸体|不见|如果|假如|据说|想象|没有|并无|打算|传说|提起|告诉你",clause):return False
            if re.search(r"(?:眼前|手边|旁边|身旁|身边|脚边|面前|近旁|近处).{0,12}"+name,clause) or re.search(name+r".{0,15}(?:凑到|停在|蹲在|走到|飞到).{0,6}(?:手边|旁边|身旁|身边|脚边|面前|手上|近旁)",clause):return True
    return False

def speak(s,op,out,ctx):
    k=op.get("actor","hero");c=capable(s,k);target=op.get("target")
    checks.require(c["race"]=="森林侏儒","小型野兽交谈是森林侏儒的种族特质。")
    clues=(ctx or {}).get("web_terrain",[]) if (ctx or {}).get("origin")==s.get("scene_location") and (ctx or {}).get("gnome_witness_role","hero")==k else []
    target_card=rules_effects.all_units(s).get(target);tracked=target_card is not None
    if tracked:
        checks.require(rules_dragonborn.present(s,target,target_card) and not target_card.get("concealed")
                  and target_card.get("status")=="alive","需要一只在当前现场、能感知彼此的实际生物。")
        form=rules_forms.active(target_card)
        parsed=rules_forms.block(form["name"] if form else target_card.get("species") or target_card.get("name",""))
        checks.require(not rules_familiar.own(s,target) and parsed and re.match(r"(?:微型|超小型|小型)\s*野兽",parsed[2]) and not re.search(r"群集|集群",parsed[2]),"只能对小型或更小的野兽使用；中型野兽与动物外形的精魄不符合。")
        checks.require(not rules_exploration_magic.dark_line(s,k,target) and not rules_exploration_magic.dark_line(s,target,k),"现有黑暗阻隔手势。")
    else:
        checks.require(scene_animal(target,clues),"未在自己实际观察到的现场找到这只靠近的小动物。")
        checks.require(not s.get("silence_areas") and not s.get("combat",{}).get("active"),"需要确定这只动物在现场的实际位置。")
        target_card={"id":target,"name":target,"conditions":[],"effects":[]}
    states=rules_effects.effect_names(c)|rules_effects.effect_names(target_card)
    checks.require(not states&{"目盲","耳聋","昏迷","石化","隐形"} and (not tracked or rules_silence.sound_reaches(s,k,target)),"需要能彼此感知的声音和手势。")
    checks.require(not s["combat"].get("active") or rules_beasts.on_turn(s,k),"请在自己的回合用简短声音与手势交流。")
    message=checks.string(op.get("message"),"一个简单的词意或问句",110)
    request=(ctx or {}).get("request","")
    if request:
        clean=lambda text:re.sub(r"[^\w]+","",text)
        checks.require(clean(message) in clean(request),"请保留玩家实际想向小动物表达的那句话。")
    target_name=target_card["name"]
    if re.search(r"密码|逐字|翻译|全文|暗号|战术部署|详细计划|所有秘密|咒语|契约|绘制.{0,4}地图",message):
        raise ValueError("这种声音与手势只足以沟通简单意思；可给出一个具体的方向、事物、危险或感觉。")
    # The previous scene has to explicitly attribute the perception to this animal.
    # Nearby people, DM notes and the player's own assertion cannot supply its memory.
    senses={"看":"看到|看见","听":"听到|听见","闻":"闻到|嗅到"}
    perception=None
    for sense,verbs in senses.items():
        if sense not in message:continue
        pattern=rf"(?:^|[。！？；，,\n])\s*(?:这只|那只)?{re.escape(target_name)}(?:刚才|先前|曾经|刚刚)?(?:{verbs})([^。！？，,；\n]{{1,32}})"
        for line in reversed(clues):
            if hit:=re.search(pattern,line):
                perception=hit[1];break
        if perception:break
    contact=s.get("social_contacts",{}).get(target,{})
    session=contact.get("session",{})
    attitude=session.get("current",contact.get("baseline")) if session.get("location")==s.get("scene_location") else contact.get("baseline")
    cooperative=(rules_beasts.owner_of(s,target)==k or attitude=="友善")
    if not cooperative and not s["combat"].get("active"):
        cooperative=any(re.search(re.escape(target_name)+r"(?:愿意回应|愿意交流|主动回应|友好地回应)",line) for line in clues)
    result=f"{c['name']}借声音与手势向{target_name}表达：「{message}」。"
    if cooperative and perception:result+=f"它以简单动作回应自己的见闻：{perception}。"
    elif cooperative and tracked and re.search("受伤|疼不疼|疼吗",message):
        result+="它表达了"+("疼痛" if target_card["hp"]<target_card["max_hp"] else "现在不疼")+"。"
    elif cooperative and re.search(r"逃开|别怕|停下|危险|谢谢|友好",message):result+="它留意到了这个信号。"
    else:result+="这次没有得到可以辨明的答复。"
    s.setdefault("gnome_signals",[]).append({"actor":c["id"],"target":target_card["id"],"place":s.get("scene_location"),"minutes":s["minutes"],"message":message,"result":result,"source":FOREST})
    out.append(result)

def requested(text):
    if re.search(r"查规则|是什么|专长|先决条件|怎么做|要多久|如何制作|如果|假如",text):return False
    return bool(re.search(r"(?:制作|组装|重做|维修|保养|拆解|点燃|启动).{0,16}(?:发条玩具|发条装置|音乐盒|打火机)|(?:用声音.{0,3}手势|用手势.{0,3}声音|小型野兽交谈).{0,25}(?:问|告诉|比划|表示|打听)",text))

def guard(ops):
    for op in ops:
        if op.get("op")=="feature" and op.get("name") in {"修补匠","小型野兽交谈","与小型野兽交谈"}:
            raise ValueError("请通过 tinker 或 gnome_speech 结算侏儒的实际装置或交流。")
    if not any(op.get("op")=="tinker" for op in ops):return
    checks.require(not any(op.get("op") in {"advance","item","ruling","book_binding","effect","resource"} for op in ops),
              "发条装置的时间、材料、点火与停转由同一个制作或使用动作结算。")
