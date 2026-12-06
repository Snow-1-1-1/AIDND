"""Generate the 361-row Chinese PHB spell audit from local books and actual rolls."""
import argparse
import copy
import csv
from collections import Counter
from pathlib import Path
import re
from unittest.mock import patch

from dm import handbook_service as handbook
from books import library
from engine import rules
from engine import rules_spells
from dm import spell_case
from books.catalog import spell_details, tables


OUTPUT=Path(__file__).parents[1]/"审计"/"法术逐项能力.csv"
REVIVE={"回生术","死者复活","复生术","完全复生术"}
HEAL={"治愈真言","疗伤术","治疗祷言","群体疗伤术","群体治愈真言"}
ATTACK={"火焰箭","冷冻射线","电爪","冻寒之触","魔能爆","曳光弹","致伤术","致病射线"}
RITUAL_JOBS={"法师","德鲁伊","牧师","吟游诗人"}

# Named valuable components used in separate sandbox inventories. A multi-part
# set denotes the actual listed objects, never a focus substituting for them.
MATERIAL={
 "异界之门":"5000gp钻石","禁锢术":"1生命骰目标的相似小雕像与500gp玉制监牢微缩模型",
 "形体变化":"1500gp玉环","秘法锁":"25gp金粉","星界投影":"1000gp红锆石与100gp银棒（每人一套）",
 "启蒙术":"1000gp玛瑙","繁彩球":"50gp钻石","死亡法阵":"500gp黑珍珠粉末","鹰眼术":"100gp镶珠号角",
 "克隆术":"1000gp钻石、一立方寸目标肉和2000gp带盖水晶棺","触发术":"1500gp饰有宝石的本人象牙塑像",
 "不灭明焰":"50gp红宝石粉末","唤起死灵":"装坟土、苦水的陶壶各一与150gp黑玛瑙（一具尸体）",
 "卓姆吉瞬间召唤":"1000gp蓝宝石","高等复原术":"100gp钻石粉","获得魔宠":"10gp木炭焚香香草与黄铜盆",
 "寻路术":"100gp象牙占卜骨和来自目的地的物件","禁制术":"圣水稀有焚香与1000gp红宝石粉末",
 "魔力监牢":"1500gp红宝石尘","守卫刻文":"熏香与200gp钻石粉","铜墙铁壁":"熏香、硫磺、油、绳、土巨怪血与10gp银权杖",
 "圣居":"1000gp草药、油与熏香","英雄宴":"1000gp镶嵌宝石的碗","圣洁灵光":"1000gp圣物箱（含圣者长袍碎片）",
 "鉴定术":"100gp珍珠与猫头鹰羽毛","迷幻手稿":"10gp铅料墨水","通晓传奇":"250gp熏香与每块50gp的四块象牙板",
 "李欧蒙秘藏箱":"5000gp精致箱与50gp同材质微缩模型","防护法阵":"100gp圣水","魔魂壶":"500gp水晶",
 "魔嘴术":"蜂窝与10gp翡翠粉","摩登肯豪宅术":"每件5gp的象牙拱门模型、磨光大理石、微型银匙",
 "摩登肯之剑":"250gp微缩铂金剑（铜锌剑柄）","回避侦测":"25gp钻石粉","异界誓缚":"1000gp宝石",
 "异界传送":"250gp已与目的地位面同调的分叉金属短棒","预置幻影":"羊毛与25gp翡翠粉","投影术":"5gp本人微缩模型",
 "死者复活":"500gp钻石","转生术":"1000gp稀有油和软膏","复生术":"1000gp钻石","回生术":"300gp钻石",
 "探知":"1000gp银镜","隔离术":"5000gp钻石、绿宝石、红宝石与蓝宝石粉末",
 "拟像术":"真人大小冰雪模型、目标头发与1500gp红宝石粉","石肤术":"100gp钻石粉尘",
 "魔法徽记":"水银、磷与1000gp钻石及蛋白石粉末","传送法阵":"稀有粉笔和50gp珍稀宝石墨水",
 "完全复生术":"圣水与25000gp钻石","真知术":"25gp蘑菇粉藏红花与油制成的眼药膏",
 "守护之链":"两枚单价50gp的铂金戒指","卜筮术":"25gp有标记的占卜短棒","预言术":"25gp香与符合信仰的祭品",
 "防护善恶":"圣水",
}
FIELDS=["法术真名","PHB页","条文ID","职业与环阶","学派","施法时间","距离","持续时间","成分与价值原文","结算方式","已编程效果","验证角色与模式","验证材料实例","入口回放","规则资源前后","真实效果验证或待验"]
MIXED={
 "获得魔宠":{"10gp木炭焚香与香草":1,"黄铜盆":1},
 "通晓传奇":{"250gp熏香":1,"50gp象牙板":4},
 "克隆术":{"1000gp钻石":1,"目标的一立方寸肉样":1,"2000gp带盖水晶棺":1},
}


def level(state,opts=None):
    c=state["party"]["hero"];c["xp"]=library.xp_thresholds()[c["level"]]
    rules.apply(state,[{"op":"level","asi":sorted(c["abilities"],key=c["abilities"].get)[:2],**(opts or {})}])


def fresh(job,spells=None):
    s=rules.initial()
    equipment={"equipment":["长棍","短棒","皮甲","探索套组","德鲁伊法器"]} if spells==[rules.shillelagh.NAME] else {}
    rules.apply(s,[{"op":"create","name":"审计施法者","race":"人类","class":job,"background":"智者",**equipment,**({"spells":spells} if spells else {})}])
    return s


def base_levels(classes):
    before={}
    for job in classes:
        s=fresh(job)
        for n in range(2,21):
            before[job,n]=copy.deepcopy(s)
            level(s)
    return before


def build(before,job,rank,name):
    target=max(2,rank*4-3) if job in {"游侠","圣武士"} else max(1,rank*2-1)
    if target==1:s=fresh(job,[name])
    else:
        s=copy.deepcopy(before[job,target])
        if job=="邪术师" and rank>5:
            choices={"choices":{"玄奥秘法"+str(rank):[name]}}
        elif rank and job in rules.PREPARED-{"法师"}:
            choices={}
        else:
            choices={"spells":[name]}
        level(s,choices)
    c=s["party"]["hero"]
    book=c["spellbooks"][job]
    if job=="法师":
        assert name in book["spells"],f"{name}未从建卡或升级记入法术书"
    if rank and job in rules.PREPARED and name not in book["prepared"] and name not in book["domain_spells"]:
        rules.apply(s,[{"op":"rest","kind":"long"},{"op":"prepare","class":job,"prepared":[name]}])
    rules.apply(s,[{"op":"equip","main":"","off":"","shield":False}])
    c=s["party"]["hero"];c["inventory"]["材料包"]=1
    if name in MIXED:c["inventory"].update(MIXED[name])
    elif name in MATERIAL:c["inventory"][MATERIAL[name]]=1
    return s


def entry_test(s,job,name,rank,meta):
    c=s["party"]["hero"];item=MATERIAL.get(name);op={"op":"cast","spell":name}
    if name=="防护善恶":op.update(ward_type="不死生物",target="hero")
    if name in MIXED:op["materials"]=list(MIXED[name])
    elif item:op["item"]=item
    ritual="仪式" in meta["school"] and job in RITUAL_JOBS
    if ritual:op["ritual"]=True
    c["hp"]=max(1,c["hp"]-6)
    if name in {rules.exploration_magic.dancing.NAME,rules.mage_hand.NAME,rules.message_spell.NAME}:
        assert name in c["spellbooks"][job]["spells"] and rank==0
        s["scene_location"]="法术核查室"
        s["scene_positions"]={s["scene_location"]:{"hero":0,"companion":15}}
        if name==rules.exploration_magic.dancing.NAME:
            op["lights"]={"form":"灯笼","points":[0,10,30,40]}
        elif name==rules.mage_hand.NAME:
            op["point"]=10
            s.setdefault("ground_items",[]).append({"item":"岩钉","quantity":1,"location":s["scene_location"],"position":10})
        else:
            rules.apply(s,[dict(op="create",actor="companion",name="收信队员",race="人类",background="士兵",**{"class":"战士"})])
            op.update(target="companion",message="听得到吗？")
    elif name in REVIVE:
        rules.apply(s,[{"op":"create","actor":"companion","name":"待救援队员","race":"人类","class":"战士","background":"士兵"}])
        if name=="完全复生术":
            s["scene_location"]="法术核查室"
            s["scene_positions"]={"法术核查室":{"hero":0,"companion":20}}
            with patch.object(rules,"dice",return_value=1):
                rules_spells.effect(s,{"target":"companion"},[],"hero","解离术",6,6,6)
            assert s["party"]["companion"]["disintegrated"]
            op.update(spoken_name="待救援队员",point=5,space=15)
        else:s["party"]["companion"].update(status="dead",hp=0,died_at=s["minutes"])
        op.update(op="revive",target="companion")
    elif name==rules.stabilization.NAME:
        s["scene_location"]="法术核查室";s["scene_positions"]={s["scene_location"]:{"hero":0,"companion":5}}
        rules.apply(s,[{"op":"create","actor":"companion","name":"需要急救的队员","race":"人类","class":"战士","background":"士兵"}])
        rules.harm(s,"companion",s["party"]["companion"]["hp"],[])
        assert s["party"]["companion"]["status"]=="dying"
        op["target"]="companion"
    elif name in {*rules.tactical_cantrips.REF,rules.shillelagh.NAME}:
        s["scene_location"]="法术核查室";s["scene_positions"]={s["scene_location"]:{"hero":0,"g":5}}
        rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        if name==rules.tactical_cantrips.STRIKE:op["target"]="g"
        if name==rules.shillelagh.NAME:
            rules.apply(s,[{"op":"equip","main":"长棍","off":""}]);op.update(weapon="长棍",item="材料包")
    elif name in rules.minor_magic.REF:
        s["scene_location"]="法术核查室";s["scene_positions"]={s["scene_location"]:{"hero":0}}
        op["utility"]={"德鲁伊伎俩":{"mode":"forecast"},"魔法伎俩":{"mode":"trinket","detail":"带花纹的小铃"},
                       "奇术":{"mode":"eyes","detail":"金色"}}[name]
    elif name in {"沉默术","睡眠术"}:
        s["scene_location"]="法术核查室"
        s.setdefault("scene_positions",{})[s["scene_location"]]={"hero":0}
        op["point"]=0
    elif name=="蛛网术":
        s["scene_location"]="法术核查室"
        s.setdefault("scene_positions",{})[s["scene_location"]]={"hero":0}
        op.update(point=5,anchor="free")
    elif name=="侦测思想":op["mode"]="ready"
    elif name in rules.social_magic.REF:
        rules.apply(s,[{"op":"spawn","id":"g","monster":"地精","name":"林地巡哨"}])
        s.setdefault("scene_positions",{}).setdefault(s.get("scene_location",""),{}).update(hero=0,g=10)
        if name==rules.social_magic.PERSON:op["target"]="g"
        else:
            rules.apply(s,[{"op":"social_request","target":"g","request":"借道","attitude":"友善","attitude_reason":"双方已在林地互助",
                            "skill":"游说","risk":"none","approach":"说明借道来意"}])
            op["friend_target"]="g"
    elif name=="获得魔宠":
        s["scene_location"]="法术核查室"
        s.setdefault("scene_positions",{})[s["scene_location"]]={"hero":0}
        op.update(form="猫头鹰",spirit="精类",point=5)
    elif name==rules.mending.NAME:
        s["scene_location"]="法术核查室"
        c["inventory"]["旧布袋"]=1
        rules.mending.record_visible(s,[{"text":c["name"]+"的旧布袋有一处三寸长裂口。","action":"验收现场",
                                          "source":"本次亲历 · 法术核查室","time":s["minutes"]}])
        op["object"]="旧布袋"
    elif name=="脆弱诅咒":
        s["scene_location"]="法术核查室"
        rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        s.setdefault("scene_positions",{})[s["scene_location"]]={"hero":0,"g":15}
        op.update(target="g",ability="wis")
    elif name=="神莓术":op["quantity"]=10
    elif name=="虚假生命":op["target"]="hero"
    elif name in rules.restoration.REF:
        op["target"]="hero"
        if name==rules.restoration.ENERGY:op["element"]="强酸"
        else:
            condition="耳聋" if name==rules.restoration.LESSER else "中毒"
            rules.conditions.apply_condition(s,"hero",condition,{"source":"回放现场的状态"},[])
            if name==rules.restoration.LESSER:op["cure"]=condition
    elif name in rules.mobility.REF or name==rules.aid.NAME:op["target"]="hero"
    elif name==rules.alarm.NAME:
        s["scene_location"]="法术核查室"
        s["scene_positions"]={s["scene_location"]:{"hero":0,"companion":-5}}
        rules.apply(s,[{"op":"create","actor":"companion","name":"巡营同伴","race":"人类","class":"战士","background":"士兵"}])
        op["alarm"]={"kind":"cube","side":10,"mode":"mental"}
    elif name in rules.vigor.REF:op["target"]="hero"
    elif name in rules.images.SPELLS:
        op["illusion"]={"name":"幻象木箱","form":"object","extent":3,"point":5,"visible":True}
    elif name in rules.divination.SPELLS:
        if name==rules.divination.IDENTIFY:
            c["inventory"]["引弹盾"]=1
            op.update(object={"name":"引弹盾","holder":"hero"},touch_throughout=True)
        elif name==rules.divination.MAGIC:
            c["inventory"]["引弹盾"]=1
        else:
            rules.apply(s,[{"op":"spawn","id":"侦察目标","monster":"食尸鬼"}])
            s.setdefault("scene_positions",{}).setdefault(s.get("scene_location",""),{})["侦察目标"]=30
    elif name in rules.exploration_magic.SPELLS:
        if name=="光亮术":op["object"]={"name":"路边石子","extent":1}
    elif name in {"法师护甲","护盾术"}:
        if name=="法师护甲":rules.apply(s,[{"op":"equip","armor":""}])
    elif name in rules.spell_d4.REF:
        target="g" if name==rules.spell_d4.BANE else "hero"
        if target=="g":rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        op["targets"]=[target];op["target"]=target
        s.setdefault("scene_positions",{}).setdefault(s.get("scene_location",""),{}).update(hero=0,g=15)
    elif name in HEAL or name in rules.effects.TARGETS and name!="灾祸术":op["target"]="hero"
    elif name=="变身术":op.update(target="hero",option="水生适应")
    elif name=="剑刃护壁":
        s["scene_location"]="法术核查室"
        s.setdefault("scene_positions",{})[s["scene_location"]]={"hero":0}
        op.update(point=[90,0,0],shape="直墙",end=[90,100,0])
    elif name=="树肤术":
        op["target"]="hero"
        unprotected_ac=c["ac"]
    elif name=="动物形态":
        rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        s["scene_location"]="法术核查室"
        s.setdefault("scene_positions",{})[s["scene_location"]]={"hero":0,"g":30}
        mental={a:rules.actor(s,"g")["abilities"][a] for a in ("int","wis","cha")}
        op.update(targets=["g"],willing_targets=["g"],forms={"g":"狼"})
    elif name=="变形术":
        rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        op.update(target="g",form="狼",willing=False)
    elif name!="防护善恶" and spell_case.has_resolver(name):
        rules.apply(s,[{"op":"spawn","id":"g","monster":"狼" if name=="化兽为友" else "地精"}])
        s["enemies"]["g"].update(hp=250,max_hp=250)
        s["scene_location"]="法术核查室"
        s.setdefault("scene_positions",{})[s["scene_location"]]={"hero":0,"g":5}
        op["target"]="g"
    c=s["party"]["hero"];slots0=sum(c["slots"]);qty0=c["inventory"].get(item,0)
    minutes=s["minutes"];hp_before=(s["enemies"].get("g") or c)["hp"]
    def die(n):return (1 if name==rules.spell_d4.BANE else 12) if n==20 else min(n,3)
    with patch.object(rules,"dice",side_effect=die):
        out=rules.apply(s,[op])
        if name=="护盾术":
            # The normal cast preauthorizes a reaction. Trigger an actual missile.
            rules.effects.try_shield(s,"hero",out)
    c=s["party"]["hero"];target=s["enemies"].get("g") or c
    if name in REVIVE:assert s["party"]["companion"]["status"]=="alive"
    if name=="完全复生术":
        revived=s["party"]["companion"]
        assert revived["hp"]==revived["max_hp"] and not revived.get("disintegrated")
        assert s["scene_positions"]["法术核查室"]["companion"]==15
        assert c["inventory"][item]==qty0-1 and s["minutes"]-minutes>=60
    if ritual:assert slots0==sum(c["slots"]) and s["minutes"]-minutes>=10
    elif name in c.get("gift_spells",{}) and rank>5:assert c["resources"][c["gift_spells"][name]["resource"]]["remaining"]==0
    elif rank:assert sum(c["slots"])==slots0-1
    if "专注" in meta["duration"]:assert c["concentration"]==name
    if name in MIXED:
        retained={"获得魔宠":"黄铜盆","通晓传奇":"50gp象牙板","克隆术":"2000gp带盖水晶棺"}[name]
        for piece,count in MIXED[name].items():assert c["inventory"][piece]==(count if piece==retained else 0)
    elif item and any(x in meta["components"] for x in ("耗材","消耗","烧尽")):assert c["inventory"].get(item,0)==qty0-1
    facts=f"法术位总数 {slots0}→{sum(c['slots'])}；耗时 {s['minutes']-minutes:g} 分钟"
    if name in MIXED:facts+="；"+"，".join(f"{i} {q}→{c['inventory'][i]}" for i,q in MIXED[name].items())
    elif item:facts+=f"；材料组数 {qty0}→{c['inventory'].get(item,0)}"
    if c.get("concentration"):facts+="；专注 "+c["concentration"]
    outcome=[]
    if name=="雷鸣波":
        assert s["scene_positions"][s["scene_location"]]["g"]==15
        assert target["thunder_witness"]["听见巨响"] and c["thunder_witness"]["听见巨响"]
        outcome.append("地精豁免失败，从5尺被推至15尺；地精与施法者均留有听闻记录")
    if name=="防护善恶":
        ward=next(e for e in c["effects"] if e["name"]==name)
        assert ward["ward_type"]=="不死生物" and ward["caster_id"]=="hero"
        assert c["inventory"].get(item,0)==qty0-1
        outcome.append("对自身施法，实际消耗一份圣水，角色获得针对不死生物的防护")
    if name=="变身术":
        sample=copy.deepcopy(s)
        deadline=c["concentration_until"]
        assert "水生适应" in rules.conditions.all_names(c)
        for choice,params in (("改变外貌",{"appearance":{"发色":"银白色"}}),("天生武器",{"damage_type":"挥砍"})):
            rules.apply(sample,[dict(op="switch_alter_self",option=choice,**params)])
            current=sample["party"]["hero"]
            assert [e["name"] for e in current["effects"] if e.get("source")==name]==[choice]
            assert current["slots"]==c["slots"] and current["concentration_until"]==deadline
        rules.apply(sample,[{"op":"end_concentration"}])
        assert not any(e.get("source")==name for e in sample["party"]["hero"]["effects"])
        outcome.append("自身施法获得水生适应，随后切换银白发色与挥砍天生武器，两次切换保留原截止时间与法术位，解除后效果清除")
    if name in {rules.exploration_magic.dancing.NAME,rules.mage_hand.NAME,rules.message_spell.NAME}:
        assert slots0==sum(c["slots"]) and not s["rolls"] and abs(s["minutes"]-minutes-.1)<1e-6
        sample=copy.deepcopy(s)
        if name==rules.exploration_magic.dancing.NAME:
            owned=rules.exploration_magic.dancing.owned
            assert [v["point"] for v in owned(sample,"hero")]==[0,10,30,40]
            assert rules.exploration_magic.illumination(sample,50)=="微光" and rules.exploration_magic.illumination(sample,51)=="环境光"
            rules.apply(sample,[dict(op="dancing_lights",delta=20)])
            assert [v["point"] for v in owned(sample,"hero")]==[20,30,50,60]
            rules.clock(sample,1);assert not owned(sample,"hero") and not sample["party"]["hero"]["concentration"]
            outcome.append("四盏真实灯笼照至各自十尺处；整体移动20尺，到期移除光源并结束专注")
        elif name==rules.mage_hand.NAME:
            h=s["mage_hands"]["hero"]
            assert h["point"]==10 and not h["invisible"] and abs(h["until"]-s["minutes"]-1)<1e-6
            before=c["inventory"].get("岩钉",0)
            rules.apply(sample,[dict(op="mage_hand",mode="lift",item="岩钉")]);assert sample["mage_hands"]["hero"]["cargo"]["item"]=="岩钉"
            rules.apply(sample,[dict(op="mage_hand",mode="receive")])
            assert sample["party"]["hero"]["inventory"]["岩钉"]==before+1 and not sample["mage_hands"]["hero"].get("cargo")
            assert not any(i["item"]=="岩钉" and i["quantity"] for i in sample.get("ground_items",[]))
            outcome.append("实际操纵十尺外的幽灵手拾起地面岩钉，再送回行囊；地上与手中均无副本")
        else:
            wire=s["message_threads"][-1]
            assert wire["message"]==op["message"] and wire["delivered"] and wire["understood"] and not wire["answered"]
            assert [wire[k] for k in ("sender_id","target_id")]==[rules.message_spell.identity(s["party"][k],k) for k in ("hero","companion")]
            assert rules.message_spell.pending(sample,receiver="companion") and not rules.message_spell.pending(sample,receiver="hero")
            rules.clock(sample,.1);assert not rules.message_spell.pending(sample) and not c.get("concentration")
            outcome.append("十五尺内指定同伴收到原话，只有收信者获得回复机会；一轮后机会到期")
    if name==rules.stabilization.NAME:
        patient=s["party"]["companion"]
        assert (patient["status"],patient["hp"],patient["death_success"],patient["death_fail"])==("stable",0,0,0)
        delay=patient["wakes_at"]-s["minutes"];assert delay in {60,120,180,240}
        sample=copy.deepcopy(s);rules.clock(sample,delay)
        assert (sample["party"]["companion"]["status"],sample["party"]["companion"]["hp"])==("alive",1)
        outcome.append(f"触及5尺内实际受伤至0 HP的队员；稳定时仍为0 HP，过{delay/60:g}小时自行恢复1 HP")
    if name==rules.tactical_cantrips.WARD:
        sample=copy.deepcopy(s);hero=sample["party"]["hero"];rules.heal(hero,hero["max_hp"],[]);hp=hero["hp"]
        with patch.object(rules,"dice",side_effect=lambda n:18 if n==20 else 3):
            lines=rules.apply(sample,[{"op":"attack","actor":"g","weapon":"弯刀","target":"hero"}])
        assert hp-sample["party"]["hero"]["hp"]==2 and any("剑刃防护" in line for line in lines)
        outcome.append("实际地精弯刀命中，5点挥砍因剑刃防护减为2点")
    if name==rules.tactical_cantrips.STRIKE:
        sample=copy.deepcopy(s);attack={"op":"attack","target":"g","weapon":"徒手"}
        with patch.object(rules,"dice",return_value=1):
            rules.apply(sample,[attack]);rules.apply(sample,[attack])
        strikes=[row for row in sample["rolls"] if "以徒手攻击" in row["text"]]
        assert [row["advantage"] for row in strikes[-2:]]==[1,0] and not strikes[-2]["success"]
        outcome.append("下一实际行动对指定目标的首次攻击掷双骰、未命中；随后再次攻击仅掷一枚")
    if name==rules.shillelagh.NAME:
        sample=copy.deepcopy(s);fx=rules.shillelagh.current(sample["party"]["hero"])
        assert (fx["weapon"],fx["ability"],fx["hand"])==("长棍","wis","main")
        with patch.object(rules,"dice",side_effect=lambda n:18 if n==20 else min(3,n)):
            lines=rules.apply(sample,[{"op":"attack","target":"g","weapon":"长棍","shillelagh_ability":"wis"}])
        assert any("1d8" in line for line in lines)
        rules.apply(sample,[{"op":"release_shillelagh","weapon":"长棍"}])
        assert not rules.shillelagh.current(sample["party"]["hero"]) and any(x.get("item")=="长棍" for x in sample["ground_items"])
        outcome.append("开卡领取的主手长棍以感知攻击并实际掷1d8；松手后棍落地，附魔结束")
    if name in rules.mobility.REF:
        effect=next(e for e in c["effects"] if e["name"]==name)
        sample=copy.deepcopy(s)
        before_value=rules.effects.speed(sample["party"]["hero"]) if name==rules.mobility.STRIDE else rules.mobility.limits(sample,"hero","long",True)
        rules.clock(sample,effect["until"]-sample["minutes"])
        after_value=rules.effects.speed(sample["party"]["hero"]) if name==rules.mobility.STRIDE else rules.mobility.limits(sample,"hero","long",True)
        assert before_value==(after_value+10 if name==rules.mobility.STRIDE else after_value*3)
        outcome.append(f"实际{'速度' if name==rules.mobility.STRIDE else '助跑跳远'}生效时{before_value}尺，到期后{after_value}尺")
    if name==rules.aid.NAME:
        e=next(e for e in c["effects"] if e["name"]==name)
        sample=copy.deepcopy(s);hp,maximum=c["hp"],c["max_hp"]
        rules.clock(sample,e["until"]-sample["minutes"])
        after=sample["party"]["hero"]
        assert hp-after["hp"]==maximum-after["max_hp"]==5*(int(op.get("rank",rank))-1)
        outcome.append(f"当前及最高生命均增益{maximum-after['max_hp']}，8小时到期后回落")
    if name==rules.alarm.NAME:
        active=rules.alarm.active(s);assert len(active)==1 and active[0]["until"]-active[0]["since"]==480
        sample=copy.deepcopy(s)
        rules.apply(sample,[{"op":"alarm_action","actor":"companion","mode":"walk","feet":10}])
        assert any("乒" in row["text"] for row in sample.get("alarm_receipts",[]))
        rules.clock(sample,480);assert not rules.alarm.active(sample)
        outcome.append("10尺区域实际有同伴走入，施法者收到精神乒声，八小时后区域结束")
    if name in rules.social_magic.REF:
        if name==rules.social_magic.PERSON:
            assert any(x["source"]==name and x["caster_id"]=="hero" for x in s["enemies"]["g"]["effects"])
            assert rules.social_magic.current(s,"hero","g","冷漠")=="友善"
            rules.clock(s,60)
        else:
            assert rules.social_magic.advantages(s,"hero","g","cha",{})
            rules.apply(s,[{"op":"end_concentration"}])
            assert rules.social_magic.current(s,"hero","g","冷漠")=="敌对"
        assert rules.social_magic.npc_memory(s,"g")["自身知道的施法经历"][-1]["spell"]==name
        outcome.append("实际施法生效，结束后目标记得施法者；仅交友术强制转为对施法者敌对")
    if name in rules.spell_d4.REF:
        who=op["target"]
        assert rules.spell_d4.active(rules.actor(s,who),name)
        with patch.object(rules,"dice",side_effect=die):
            rules.d20(s,[],"实际加骰核查",0,10,actor_key=who,attack=name==rules.spell_d4.BLESS,
                      save_ability="cha" if name in {rules.spell_d4.BANE,rules.spell_d4.RESIST} else None,
                      one_shot=name in rules.spell_d4.SINGLE)
        assert (name,-3 if name==rules.spell_d4.BANE else 3) in s["rolls"][-1]["extra"]
        assert bool(rules.spell_d4.active(rules.actor(s,who),name))==(name not in rules.spell_d4.SINGLE)
        outcome.append("已验证实际投骰调整及"+("用后消失" if name in rules.spell_d4.SINGLE else "持续生效")+"；多人、范围与叠加另见 test_spell_dice")
    if name==rules.mending.NAME:
        assert s["minutes"]==minutes+1 and c["inventory"]["旧布袋"]==1
        assert rules.mending.sheet(c)[0]["status"]=="已修复"
        outcome.append("一分钟修复所持布袋上经过检查的一处三寸裂口，物品数量与归属保持原值")
    if name=="剑刃护壁":
        assert c["blade_barrier"]["end"]==[90,100,0]
        restored=copy.deepcopy(s)
        rules.apply(restored,[{"op":"end_concentration"}])
        assert "blade_barrier" not in restored["party"]["hero"]
        outcome.append("在90尺处定位100尺直墙，专注结束时移除墙体；战斗移动、困难地形和掩护另见 test_blade_barrier")
    if name=="树肤术":
        assert unprotected_ac<16 and c["ac"]==16
        restored=copy.deepcopy(s)
        rules.apply(restored,[{"op":"end_concentration"}])
        assert restored["party"]["hero"]["ac"]==unprotected_ac
        outcome.append(f"自身AC由{unprotected_ac}提高至16，结束专注后恢复至{unprotected_ac}")
    if name=="动物形态":
        assert rules.forms.active(target)["name"]=="狼"
        assert all(target["abilities"][a]==v for a,v in mental.items())
        follow=copy.deepcopy(s)
        rules.apply(follow,[{"op":"switch_animal_shapes","targets":["g"],"forms":{"g":"棕熊"}}])
        assert rules.forms.active(rules.actor(follow,"g"))["name"]=="棕熊"
        assert rules.actor(follow,"hero")["slots"]==c["slots"]
        outcome.append("30尺处自愿地精变为狼并保留心智属性，再变棕熊且无需额外法术位")
    if name=="变形术":
        assert rules.forms.active(target)["name"]=="狼" and target["hp"]==11 and target["abilities"]["int"]==3
        restored=copy.deepcopy(s)
        rules.apply(restored,[{"op":"end_concentration"}])
        assert restored["enemies"]["g"]["hp"]==hp_before and not rules.forms.active(restored["enemies"]["g"])
        outcome.append("感知豁免失败变为狼，智力变为3；解除专注后恢复原形与原HP")
    if s["rolls"]:outcome.append(" / ".join(v["text"] for v in s["rolls"] if not v["hidden"])[:220])
    if target["hp"]!=hp_before:outcome.append(f"目标生命 {hp_before}→{target['hp']}")
    if target.get("effects"):outcome.append("持续效果 "+"/".join(e["name"] for e in target["effects"]))
    if name in rules.divination.SPELLS:
        reading=s["arcane_history"][-1]["text"]
        if name==rules.divination.GOOD:assert "30 尺" in reading and "食尸鬼" not in reading
        elif name==rules.divination.MAGIC:assert "存在其他魔法" in reading
        else:assert "远程武器" in reading and "诅咒" not in reading and not c.get("attuned")
        outcome.append(reading)
    if name in rules.images.SPELLS:
        row=next(v for v in s["images"].values() if v["spell"]==name)
        assert row["point"]==5 and row["extent"]==3 and row["until"]>s["minutes"] and row["caster_uid"]==c["id"]
        outcome.append("场景在五尺处保存三尺木箱的影像、施法者、调查DC和期限")
    if name=="睡眠术":
        pool=next(r for r in s["rolls"] if r.get("spell_sleep_pool"))
        assert len(pool["faces"])==5+2*(rank-1) and sum(pool["faces"])==pool["total"]
        assert any(fx.get("source")==name and fx["name"]=="昏迷" for fx in c["effects"])
        sample=copy.deepcopy(s);rules.clock(sample,1)
        assert not any(fx.get("source")==name for fx in sample["party"]["hero"]["effects"])
        outcome.append("真实角色位置决定落点范围内的目标；核对生命值池、昏迷及一分钟到期")
    if name=="蛛网术":
        area=s["web_areas"][0]
        assert area["point"]==5 and area["anchor"]=="free" and area["dc"]>=8 and area["source"]=="phb:r287-1861"
        sample=copy.deepcopy(s);rules.clock(sample,.1)
        assert not sample["web_areas"] and not sample["party"]["hero"]["concentration"]
        outcome.append("五尺处生成悬空的20尺区域，下一回合起坍塌并结束专注")
    if name=="侦测思想":
        from engine import rules_thoughts
        session=rules_thoughts.active(s,"hero")
        assert session and session["until"]==s["minutes"]+1 and session["caster_id"]==c["id"]
        sample=copy.deepcopy(s);rules.apply(sample,[{"op":"end_concentration"}])
        assert not rules_thoughts.active(sample,"hero")
        outcome.append("施法启动30尺内的感知能力，专注届满时停止读取；本次未读取具体生物")
    if name=="获得魔宠":
        pet=c["familiar"]
        assert pet["form"]=="猫头鹰" and pet["creature_type"]=="精类生物" and pet["presence"]=="present"
        sample=copy.deepcopy(s)
        rules.apply(sample,[{"op":"familiar","mode":"pocket"},{"op":"familiar","mode":"return","point":10}])
        returned=sample["party"]["hero"]["familiar"]
        assert returned["bond_id"]==pet["bond_id"] and returned["presence"]=="present"
        outcome.append("仪式造就精类猫头鹰，暂时解散后在10尺处召回同一精魄；材料已用，黄铜盆保留")
    if name=="脆弱诅咒":
        mark=rules.hexes.active(s,"hero")
        assert mark and mark["target_id"]==target["id"] and mark["ability"]=="wis"
        assert rules.hexes.disadvantage(s,"g","wis") and not rules.hexes.disadvantage(s,"g","dex")
        sample=copy.deepcopy(s);rules.apply(sample,[{"op":"end_concentration"}])
        assert not rules.hexes.active(sample,"hero")
        outcome.append("实际地精被标记，指定感知检定劣势，敏捷不受影响；本人的专注结束后标记解除")
    if name=="神莓术":
        assert c["inventory"]["神莓"]==10 and c["goodberry_batches"][0]["source"]=="phb:r246-631"
        sample=copy.deepcopy(s);rules.apply(sample,[{"op":"berry","mode":"eat"}])
        eater=sample["party"]["hero"]
        assert eater["hp"]==min(c["hp"]+1,c["max_hp"]) and eater["inventory"]["神莓"]==9
        rules.clock(sample,1440)
        assert "神莓" not in eater["inventory"] and eater["inventory"]["失效的神莓"]==9
        outcome.append("实际入袋10枚；吃1枚恢复1 HP，次日余下9枚失效")
    if name==rules.restoration.LESSER:
        assert "耳聋" not in rules.conditions.all_names(c)
        outcome.append("治疗一个已登记的耳聋，立即移除；生命值保持原值")
    if name in (rules.restoration.ENERGY,rules.restoration.POISON):
        element="强酸" if name==rules.restoration.ENERGY else "毒素"
        sample=copy.deepcopy(s);card=sample["party"]["hero"];hp=card["hp"]
        with patch.object(rules,"dice",return_value=20):rules.harm(sample,"hero",5,[],damage_type=element)
        assert card["hp"]==hp-2
        if name==rules.restoration.POISON:
            assert "中毒" not in rules.conditions.all_names(card)
            assert rules.restoration.protects_poison_save(card,{"against_condition":"中毒"})
            rules.clock(sample,60)
            outcome.append("中和一种现有毒素；5点毒素降为2点，1小时后防护届满")
        else:
            rules.apply(sample,[{"op":"end_concentration"}])
            outcome.append("5点强酸伤害减为2点；终止专注后对应抗性解除")
        assert element not in rules.restoration.resistances(sample["party"]["hero"])
    if name in rules.exploration_magic.LIGHT:
        assert any(light["name"]==name for light in s.get("light_sources",[])),name
        outcome.append("已记录光源或黑暗的场景位置与到期时间")
    if name in rules.exploration_magic.SPEECH:
        assert rules.exploration_magic.active(s,"hero",name),name
    if name==rules.silence.NAME:
        assert rules.silence.contains(s,s["scene_location"],0) and "耳聋" in rules.conditions.all_names(c)
        sample=copy.deepcopy(s)
        hp=sample["party"]["hero"]["hp"]
        rules.harm(sample,"hero",5,[],damage_type="雷鸣")
        assert sample["party"]["hero"]["hp"]==hp
        rules.clock(sample,10)
        assert not list(rules.silence.active(sample)) and "耳聋" not in rules.conditions.all_names(sample["party"]["hero"])
        outcome.append("实际仪式生成20尺固定球；区内5点雷鸣伤害为零，10分钟到期后恢复听觉")
    if name in rules.minor_magic.REF:
        fx=next(v for v in s["minor_effects"] if v["spell"]==name)
        sample=copy.deepcopy(s)
        rules.clock(sample,1)
        assert not sample["minor_effects"]
        if name==rules.minor_magic.DRUID:assert "未来24小时" in fx["text"] and sample["minor_forecasts"]
        if name==rules.minor_magic.PREST:assert not any(g["item"]==fx["temporary_item"] for g in sample["ground_items"])
        outcome.append("验证"+fx["text"]+"及其到期；此行记录本次选择的一个效果")
    if name=="虚假生命":
        assert c["temp_hp"]==7 and not c.get("concentration")
        outcome.append("角色卡获得 7 点临时生命，持续一小时")
    if name==rules.vigor.ARMOR:
        assert rules.vigor.frost(c)==5 and c["temp_hp"]==5
        outcome.append("首环施法实际取得5点铠甲临时生命；当前可对近战命中者反击5点")
    if name==rules.vigor.HERO:
        assert not c.get("temp_hp") and rules.spell_hits.immunity(c,"恐慌")
        rounds=copy.deepcopy(s);rules.clock(rounds,0.1)
        card=rounds["party"]["hero"];assert card.get("temp_hp")==rules.mod(card,"cha")
        rules.apply(rounds,[{"op":"end_concentration"}])
        assert not rounds["party"]["hero"].get("temp_hp")
        outcome.append("施法后免疫恐慌；六秒后实际获得临时生命，终止专注后本来源余值清除")
    if name in REVIVE:outcome.append("死亡队员复活，HP "+str(s["party"]["companion"]["hp"]))
    return facts,"；".join(filter(None,outcome)),("仪式" if ritual else "反应触发" if name=="护盾术" else op["op"])


def program(name):
    if name=="剑刃护壁":return "直墙与环形墙、回合开始与首次进入时的敏捷豁免、挥砍伤害、困难地形与掩护"
    if name=="树肤术":return "自愿生物与实际触及距离、AC下限16、装备变化与解除专注后的AC重算"
    if name=="动物形态":return "自愿目标、距离与形态上限、保留心智、动作换形、解除与溢出伤害"
    if name=="雷鸣波":return "15尺立方内体质豁免，雷鸣伤害与推离；已定位且尺寸已知的松动物件位移，300尺听闻及沉默判定"
    if name=="变身术":return "自身目标、三种选项、专注时限与动作切换；临时外貌、游泳移动与魔法徒手攻击"
    if name==rules.message_spell.NAME:return "有实际位置的单一收信者、120尺、开口与屏障、语言及听觉、私下送达及自愿回话"
    if name==rules.mage_hand.NAME:return "30尺内的幽灵手、十磅上限、实际物件搬运、容器与门；按角色所属特性核对诡术师附赠动作与精巧操作"
    if name==rules.exploration_magic.dancing.NAME:return "持久光源、每处十尺微光、120尺施法距离、邻灯和附赠动作移动、专注及黑暗术解除"
    if name==rules.stabilization.NAME:return "触及0 HP的活物、稳定并清除死亡豁免记录；构装与亡灵例外"
    if name==rules.shillelagh.NAME:return "所持木质短棒或长棍变为魔法武器，近战伤害骰1d8、可用施法属性；松手、重施或满一分钟后结束"
    if name==rules.tactical_cantrips.WARD:return "本人下个回合结束前仅对武器攻击造成的钝击、穿刺、挥砍具有抗性"
    if name==rules.tactical_cantrips.STRIKE:return "30尺内指向一个生物并维持专注；下个本人回合对该目标的第一次攻击检定取得优势"
    if name in rules.mobility.REF:return rules.mobility.SUMMARY[name]
    if name==rules.aid.NAME:return "目标数、升环、最高和当前生命的同步变化、同名重叠及八小时到期"
    if name==rules.alarm.NAME:return "门窗或区域的记录与实际进入，免触发者、声音或心灵警报与到期"
    if name in rules.minor_magic.REF:return {"德鲁伊伎俩":"地点未来天气、植物生长、小型感官效应、点燃或熄火","魔法伎俩":"感官、点熄小火、清洁脏污、温度调味、标记和临时小物或影像，期限与数量","奇术":"声音、火焰、震动、已知未锁门窗、眼睛颜色与持续数量"}[name]
    if name==rules.social_magic.PERSON:return "30尺可见类人、升环目标彼此30尺、战斗豁免优势、暂视熟人、伤害行为及一小时结束、目标事后知情"
    if name==rules.social_magic.FRIENDS:return "非敌对对象、专注一分钟、对该生物的魅力检定优势、结束后目标知情且对施法者敌对"
    if name=="沉默术":return "实测固定球与边界、声源和听者、完全入球的雷鸣免疫、言语成分、仪式及专注届满"
    if name in rules.spell_d4.REF:return rules.effects.DESCRIPTIONS[name].rstrip("。")+("；实际多人站位、升环目标数、同名取一及逐人专注来源" if name not in rules.spell_d4.SINGLE else "；自愿与触及、检定前或掷后选择一次 d4")
    if name==rules.mending.NAME:return "用真实物件、见证的破损范围及触及位置结算一处物理修补，保留归属与魔法状态"
    if name=="获得魔宠":return "形态、精魄类型、原物料、独立先攻、感官、心灵联系、触及法术传递、解散与归返"
    if name=="脆弱诅咒":return "指定属性的检定劣势、按本人的每击计附伤及抗性、升环时限、转移与解除"
    if name=="神莓术":return "施法入袋、同批次分赠、逐枚食用的动作与生命、营养及24小时后失效"
    if name=="睡眠术":return rules.sleep_magic.SUMMARY
    if name=="蛛网术":return "从实有支撑物、区域起点及方向建立蛛网；处理困难地形、入网、挣脱、火烧、专注及坍塌"
    if name=="侦测思想":return "专注、30尺、实际思想来源、表层与深入、被察觉及后续对抗和切换"
    if name in rules.restoration.REF:return rules.restoration.SUMMARY[name]
    if name in rules.vigor.REF:return rules.vigor.SUMMARY[name]
    if name in rules.images.SPELLS:return rules.images.SUMMARY[name]
    if name in rules.divination.SPELLS:return rules.divination.SUMMARY[name]
    if name=="虚假生命":return "升环掷骰、自身临时生命、来源选择与一小时到期"
    if name in rules.exploration_magic.LIGHT:return rules.exploration_magic.LIGHT_INFO[name]
    if name in rules.exploration_magic.SPEECH:return rules.exploration_magic.SPEECH[name][2]
    if name=="变形术":return "野兽资料块与CR上限、感知豁免、替换属性与HP、解除和溢出伤害"
    if name in REVIVE:return "复活时限、材料、法术位、生命恢复"
    if name in HEAL:return "治疗骰与生命值"
    if name in ATTACK:return "法术攻击、伤害及重击"+("；"+rules.spell_hits.SUMMARY[name] if name in rules.spell_hits.SUMMARY else "；命中后体质豁免与中毒" if name=="致病射线" else "")
    if name in rules.effects.DESCRIPTIONS:return rules.effects.DESCRIPTIONS[name]
    if name in rules_spells.SAVE_DAMAGE:return "指定目标豁免、伤害与成功时减免"
    if name in rules_spells.ROLL_ATTACK:return "指定目标攻击与伤害"
    if name in rules_spells.SAVE_CONDITIONS:return "指定目标豁免与状态"
    return {"圣火术":"敏捷豁免与光耀伤害","魔法飞弹":"逐弹目标、力场伤害与护盾术反应"}.get(name,"施法入口、资源、成分、时钟；具体效果按原文裁定")


def generate(only=None):
    classes=tables()[0];details=spell_details();all_names=set().union(*(set(v) for v in classes.values()))
    assert len(all_names)==361
    if only and only not in all_names:raise ValueError("没有匹配到法术真名")
    before=base_levels(classes)
    rows=[]
    for name in sorted(all_names,key=lambda n:(details[n]["page"],n)):
        if only and name!=only:continue
        meta=details[name]
        owners=[(j,v[name]) for j,v in classes.items() if name in v]
        job,rank=min(owners,key=lambda p:(p[0] in {"游侠","圣武士","邪术师"},p[0] not in RITUAL_JOBS,p[1]))
        refs=handbook.spell_references(name)
        ref=next((h for h in refs if h["start"]==meta["page"] and "施法时间" in h["text"]),None)
        assert ref,name
        native=spell_case.has_resolver(name) or name in REVIVE or name in {"变身术","动物形态","树肤术"}
        state=build(before,job,rank,name)
        card=state["party"]["hero"]
        label=f"{job} {card['level']} 级"
        if card["level"]>1:label+="，夹具按经验门槛逐级提升"
        if job=="法师":label+="，建卡或升级取得书内法术"
        if rank and job in rules.PREPARED:
            book=card["spellbooks"][job]
            if name in book["domain_spells"]:label+="，职业特性始终准备"
            elif state["minutes"]:label+=f"，长休后准备（开场时钟 {state['minutes']:g} 分钟）"
            else:label+="，建卡准备"
        try:
            facts,note,mode=entry_test(state,job,name,rank,meta)
            result="实测通过";label+=" / "+mode
        except (ValueError,AssertionError,KeyError) as e:
            result="待修";facts="";note=f"{type(e).__name__} {e!s}"
        if native:
            scope=(note+"；" if note else "")+"本行仅覆盖上述一次回放；其余目标、环阶或特殊条款待逐例。"
        else:scope="施法入口已实测；开放用途、对象资格与实际场景结果须核对本条原文，逐场景待验。" if result=="实测通过" else note
        rows.append([name,meta["page"],ref["id"],"、".join(f"{j} {n}环" for j,n in owners),meta["school"],meta["time"],meta["distance"],meta["duration"],meta["components"],"含专用结算" if native else "按原文情境裁定",program(name),label,MATERIAL.get(name,"材料包或具备的法器" if "M" in meta["components"] else "无需物质成分"),result,facts,scope])
    return rows


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--spell");args=p.parse_args()
    rows=generate(args.spell)
    if args.spell:print(dict(zip(FIELDS,rows[0])))
    else:
        OUTPUT.parent.mkdir(exist_ok=True)
        with OUTPUT.open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.writer(f);w.writerow(FIELDS);w.writerows(rows)
        print(OUTPUT,dict(Counter(r[13] for r in rows)))
