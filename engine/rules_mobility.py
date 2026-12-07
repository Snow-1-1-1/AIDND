"""Touch spells, jumping distances and resolved movement on the local PHB's scale."""
from engine import scene_coordinates as geo
from engine import checks
from engine import initiative
from engine import rules_beasts
from engine import rules_conditions
from engine import rules_d4
from engine import rules_divination
from engine import rules_dragonborn
from engine import rules_effects
from engine import rules_feat_support
from engine import rules_forms
from engine import rules_web
import re

from books import library

JUMP = "跳跃术"
STRIDE = "大步奔行"
WIND = "飞檐走壁"
REF = {JUMP:"phb:r254-555", STRIDE:"phb:r256-815"}
JUMPING = "phb:r182-786"
ROUNDING = "phb:r7-1295"
ATHLETE = "phb:r165-946"
CHAMPION = "phb:r72-1516"
MONK = "phb:r78-923"
NUM=r"[0-9零一二两三四五六七八九十百]+"
SUMMARY = {JUMP:"触及一个生物，一分钟内跳跃距离三倍；实跳仍耗移动力。",
           STRIDE:"触及生物的速度提高10尺，一小时；每升一环多一目标，同名不叠加。"}
JUMP_ACTION = """实际跳跃用 jump: actor,kind:long/high,feet(要跨出的距离或跃起高度，整尺),runup(此次紧接起跳的实际助跑尺数，另计移动，立定填0),direction:1/-1。prior_run:true 仅复用同回合刚结算的同向徒步助跑，与runup互斥。明确选择疾走可传dash:true。
平地练习直接结算。已有现场才传 obstacle:{height,at,check,witness} 或 landing:{difficult:true,witness}。witness须是原先在场见闻或本轮查得的模组原句，物体高度、沿途距离分别来自原句；只有DM确实要求才做障碍运动检定。难落脚处按DC10敏捷（体操）。跳高超过通常高度可由DM按场景裁定 exceptional:{witness,reason,dc}，说明具体目标及可以尝试的理由。跳高触及某物不自动获得物品或攀上去。"""
STEP_WIND = """武僧飞檐走壁用 step_wind: actor,mode:dash/disengage，在本人回合花1气和附赠动作，跳跃距离翻倍到回合结束。与起跳一起声明时，在 jump 传 wind:dash/disengage；战外按同一轮花气、起跳、结束。"""
CONTRACTS = {JUMP:"跳跃术用cast.target指定一名触及生物，缺省自身。"+JUMP_ACTION, STRIDE:"大步奔行用cast.target或targets指定触及生物，缺省自身，至多每环一名。"}
SCHEMA = "\n".join((*CONTRACTS.values(),STEP_WIND))


def related(text):
    return bool(re.search(r"跳[跃远高过上]|跳多[远高]|跃过|起跳|助跑|立定跳|大步奔行|飞檐走壁",text))


def number(text):
    if text.isdigit():return int(text)
    digits={c:i for i,c in enumerate("零一二三四五六七八九")};digits["两"]=2
    total=0;current=0
    for ch in text:
        if ch in digits:current=digits[ch]
        elif ch in "十百":total+=(current or 1)*(10 if ch=="十" else 100);current=0
        else:raise ValueError("尺数格式不明。")
    return total+current


def witnesses(recent,state,place):
    hero=state.get("party",{}).get("hero",{}).get("id")
    if not hero:return []
    result=[]
    for m in reversed(recent):
        if m.get("role")!="assistant" or not m.get("scene_place"):continue
        if m["scene_place"]!=place:break
        if m.get("withheld") or m.get("witnessed_for",{}).get("hero")!=hero:continue
        lines=re.split(r"(?<=[。！？])|\n",m.get("text","")[m.get("scene_offset",0):])
        result.extend({"text":line.strip()} for line in lines if re.search(r"尺|困难地形|难以站稳|难以落脚",line))
        if len(result)>=16:break
    return result[:16]


def champion(card):
    levels=card.get("class_levels",{})
    job=card.get("subclasses",{}).get("战士") or (card.get("subclass") if card.get("class")=="战士" else None)
    return job=="勇士" and levels.get("战士",card.get("level",0) if card.get("class")=="战士" else 0)>=7


def second_story(card):
    return card.get("class_levels",{}).get("游荡者",0)>=3 and card.get("subclasses",{}).get("游荡者")=="盗贼"


STRIDING_BOOTS="dmg:r121-1735"


def striding_boots(card):
    return any(spec.get("source")==STRIDING_BOOTS and card.get("inventory",{}).get(name,0)>0
               and name in card.get("attuned",[]) for name,spec in card.get("worn_magic",{}).items())


def limits(state,key,kind,running):
    c=checks.actor(state,key)
    strength=c["abilities"]["str"]
    mod=checks.mod(c,"str")
    base=max(0,strength+(mod if running and champion(c) else 0)) if kind=="long" else max(0,3+mod)
    if kind=="long" and running and second_story(c):base=max(0,base+checks.mod(c,"dex"))
    budget=(state.get("combat") or {}).get("budgets",{}).get(key,{})
    multiplier=(3 if JUMP in rules_effects.effect_names(c) else 1)*(2 if budget.get("step_wind") else 1)
    if striding_boots(c):multiplier*=3
    return (base if running else base//2)*multiplier


def run_min(card):
    return 5 if "运动员" in card.get("feats",[]) else 10


def description(state,key):
    from engine import rules_physique
    c=checks.actor(state,key)
    long,high=(limits(state,key,k,True) for k in ("long","high"))
    text=(f"{c['name']}现在的速度为 {rules_effects.speed(c)} 尺。徒步助跑至少 {run_min(c)} 尺后，通常可跳远 {long} 尺、跳高 {high} 尺；"
          f"立定分别为 {limits(state,key,'long',False)} 尺和 {limits(state,key,'high',False)} 尺。助跑与跳出的每一尺都占用本回合移动力。")
    if champion(c):
        text+=f" 运动健将已将力量调整值（{checks.mod(c,'str'):+} 尺）计入助跑跳远的基础距离。"
    if second_story(c):
        text+=f" 梁上君子已将敏捷调整值（{checks.mod(c,'dex'):+} 尺）计入助跑跳远的基础距离。"
    if striding_boots(c):
        text+=" 已同调并穿戴的跳跑之靴将跳跃距离乘以三，实际可跳的距离仍受剩余移动力限制。"
    height=(c.get("physique") or {}).get("height_in")
    if height and not rules_physique.physical_form(c):
        text+=f" 以登记身高伸手，助跑跳高时最高可触到距地面 {high+1.5*height/12:g} 尺处。"
    if not rules_effects.speed(c):text+=" 当前状态下无法自主起跳。"
    battle=state.get("combat",{})
    if battle.get("active") and rules_beasts.on_turn(state,key):
        budget=battle["budgets"][key]
        remaining=budget["feet"]
        text+=f" 本回合剩余移动力 {remaining} 尺。"
        if budget.get("sentinel_stop") or "倒地" in rules_conditions.all_names(c) or rules_feat_support.active_mount(state,c):
            text+=" 当前无法徒步起跳。"
        elif rules_effects.speed(c)>0:
            fresh=max(0,remaining-run_min(c))
            text+=f" 从这里重新助跑，按剩余移动力最多跳远 {min(long,fresh)} 尺、跳高 {min(high,fresh)} 尺。"
            if abs(budget.get("jump_approach",0))>=run_min(c):
                text+=f" 若沿刚才的助跑方向直接起跳，最多跳远 {min(long,remaining)} 尺、跳高 {min(high,remaining)} 尺。"
    return text


def verify_scene(draft,state,ops):
    """A party member's narrated second jump must also have a movement receipt."""
    jumpers={o.get("actor","hero") for o in ops if o.get("op")=="jump"}
    if not jumpers:return
    scene=re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"',"",draft.get("observations",""))
    names={c["name"]:key for key,c in state.get("party",{}).items()}
    names.update({"你":"hero","同伴":"companion"})
    subject=None
    for clause in re.split(r"[。！？\n，；：]",scene):
        clause=clause.strip()
        named=next((name for name in sorted(names,key=len,reverse=True) if clause.startswith(name)),None)
        if named:subject=names[named]
        if subject is None or subject in jumpers:continue
        if re.search(r"看着|看见|见你|注视|还没|没有|打算|想要|准备|仿佛|似乎|让你|提醒|要是|如果",clause):continue
        measured=rf"(?:跳(?:远|高|过|出|了|起)|跃(?:过|出|起)).{{0,7}}{NUM}\s*尺"
        changed_place=r"(?:跳|跃)(?:过来|过去|到|向|进|出|过了|上了|过同一段|过这段)|(?:起跳|纵身一跃).{0,15}(?:落在|落到|落地|着地)|助跑[、—再后]*起跳"
        if re.search(measured+"|"+changed_place,clause):
            raise ValueError("只有已结算跳跃的人物有起跳和落地记录。其他队员可以用话语、表情或手势回应；另一次实际跳跃须在行动中结算。")


def references(state,key):
    c=checks.actor(state,key)
    refs=[JUMPING,ROUNDING]
    if striding_boots(c):refs.append(STRIDING_BOOTS)
    if run_min(c)==5:refs.append(ATHLETE)
    if champion(c):refs.append(CHAMPION)
    if second_story(c):refs.append("phb:r97-513")
    if state.get("combat",{}).get("budgets",{}).get(key,{}).get("step_wind"):refs.append(MONK)
    refs.extend(sid for name,sid in REF.items() if name in rules_effects.effect_names(c))
    return refs


def evidence(sid):
    src=library.read(sid)
    body="\n".join(src["text"].splitlines()[2:]).strip()
    return src,{"id":sid,"title":src["title"],"quote":body if sid==JUMPING else body[:390]}


def cast(state,op,out,caster,spell,rank,delivery,shared=None):
    ids=rules_d4.targets(op) if "target" in op or "targets" in op else [caster]
    count=rank if spell==STRIDE else 1
    checks.require(isinstance(ids,list) and 1<=len(ids)<=count and all(isinstance(k,str) for k in ids) and len(set(ids))==len(ids),
              f"{spell}本次可选择至多{count}个不同生物。")
    point=rules_divination.where(state,delivery)
    positions=(state["combat"].get("positions",{}) if state["combat"].get("active") else
               state.get("scene_positions",{}).get(state.get("scene_location",""),{}))
    checks.require(rules_dragonborn.present(state,delivery,checks.actor(state,delivery)),"施法者或传递法术的魔宠须在场。")
    for key in ids:
        target=checks.actor(state,key)
        checks.require(target["status"] not in {"dead","escaped"} and rules_dragonborn.present(state,key,target),"请选择在场的生物。")
        if key!=delivery:
            where=rules_divination.where(state,key)
            checks.require(delivery in positions and key in positions and point is not None and where is not None and geo.distance(point,where)<=5,"需要能实际触及目标，请先确认位置并靠近。")
            rules_d4.clear_path(state,op,delivery,key,point,where)
    if shared and op.get("share") is True and shared not in ids:ids=[*ids,shared]
    minutes=60 if spell==STRIDE else 1
    for key in ids:
        c=checks.actor(state,key)
        before=rules_effects.speed(c)
        end=round(state["minutes"]+minutes,2)
        c["effects"]=[fx for fx in c.get("effects",[]) if not (fx["name"]==spell and fx.get("caster_id")==caster and fx.get("until",0)<=end)]
        c["effects"].append({"name":spell,"source":spell,"ref":REF[spell],"caster_id":caster,"until":end})
        b=state["combat"].get("budgets",{}).get(key)
        if b and not b.get("sentinel_stop"):
            b["feet"]=max(0,b["feet"]+(rules_effects.speed(c)-before)*(1+b.get("dash_count",int(bool(b.get("dashed"))))))
        result=f"速度为 {rules_effects.speed(c)} 尺" if spell==STRIDE else "跳跃距离增至三倍，移动力按实际距离花费"
        out.append(f"{c['name']}受到{spell}影响，{result}，持续 {minutes} 分钟。")


def step_wind(state,op,out,*,during_jump=False):
    key=op.get("actor","hero");c=checks.actor(state,key);mode=op.get("mode")
    level=c.get("class_levels",{}).get("武僧",c.get("level",0) if c.get("class")=="武僧" else 0)
    checks.require(level>=2 and mode in {"dash","disengage"},"飞檐走壁需要至少2级武僧，并选择疾走或撤离。")
    b=initiative.turn_budget(state,key)
    checks.require(b is not None or during_jump,"飞檐走壁要在本人回合使用。可以说明此次选择疾走或撤离，以及紧接着如何跳跃。")
    ki=c.get("resources",{}).get("气",{})
    checks.require(ki.get("remaining",0)>0,"剩余气不足。")
    operations.process(state,{"op":"use","actor":key,"action":"bonus","name":"疾走" if mode=="dash" else "撤离"},out,[],ki_movement=True)
    ki["remaining"]-=1
    if b:b["step_wind"]=True
    out.append(f"{c['name']}使用飞檐走壁，本回合跳跃距离翻倍，剩余 {ki['remaining']} 气。")


def _witness(row,ctx,sources,kind):
    checks.require(isinstance(row,dict),f"{kind}需要现场条件。")
    quote=row.get("witness")
    pool=[v.get("text","") for v in (ctx or {}).get("jump_observations",[]) if isinstance(v,dict)]
    pool.extend(s.get("text","") for s in sources if isinstance(s,dict) and s.get("kind")=="campaign")
    checks.require(isinstance(quote,str) and len(quote.strip())>=4 and any(quote in t for t in pool),f"{kind}需要已经建立的现场见闻。")
    factual=re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"',"",quote)
    checks.require(not re.search(r"如果|假如|未必|并非|还没看|没有(?:障碍|困难地形)|不是困难地形|猜测|看不清",factual),"场景尚不足以确认这项跳跃条件。")
    return re.sub(rf"(?:{NUM})(?=\s*尺)",lambda v:str(number(v[0])),factual)


def _move(state,key,feet,out):
    if not feet:return 0
    if state["combat"].get("active"):
        before=state["combat"]["positions"][key]
        rules_conditions.move(state,key,{"feet":feet,"mode":"walk"},out)
        return geo.delta(before,state["combat"]["positions"][key])[0]
    pos=state.setdefault("scene_positions",{}).setdefault(state.get("scene_location",""),{})
    before=pos.setdefault(key,0)
    x,y,z=geo.to_xyz(before)
    reached=rules_web.walk(state,key,x,x+feet,out,y=y,z=z)
    pos[key]=geo.shift(before,reached-x)
    return reached-x


def jump(state,op,out,sources,ctx):
    key=op.get("actor","hero");c=checks.actor(state,key);kind=op.get("kind")
    checks.require(kind in {"long","high"},"选择跳远或跳高。")
    rules_forms.movement(state,key,"walk")
    checks.require(c.get("status")=="alive" and rules_effects.speed(c)>0 and "倒地" not in rules_conditions.all_names(c) and not rules_feat_support.active_mount(state,c),"当前无法徒步起跳。")
    battle=state["combat"].get("active")
    if battle:checks.require(rules_beasts.on_turn(state,key),"请在该生物自己的回合起跳。")
    elif key!="hero":checks.require(rules_divination.where(state,key) is not None,"跳跃者须在现场，先确认其实际位置。")
    direction=checks.integer(op.get("direction",1),-1,1,"方向");checks.require(direction!=0,"方向须为1或-1。")
    run=checks.integer(op.get("runup",0),0,10000,"本次助跑")
    b=initiative.turn_budget(state,key)
    prior=0
    if op.get("prior_run"):
        checks.require(b and not run and b.get("jump_approach",0)*direction>0,"没有紧接本次起跳的同向徒步助跑。")
        prior=abs(b["jump_approach"])
    running=run+prior>=run_min(c)
    wind=op.get("wind")
    if wind is not None:step_wind(state,{"actor":key,"mode":wind},out,during_jump=True)
    limit=limits(state,key,kind,running)
    if wind and not b:limit*=2
    feet=checks.integer(op.get("feet"),1,10000,"实际跳跃尺数")
    exceptional=op.get("exceptional")
    if exceptional is not None:
        quote=_witness(exceptional,ctx,sources,"额外跳高")
        checks.require(kind=="high" and feet>limit and re.search(r"高|上沿|上缘|悬|顶",quote),"额外跳高需要超出通常高度的真实现场目标。")
        dc=checks.integer(exceptional.get("dc"),1,30,"现场裁定的运动难度")
        reason=checks.string(exceptional.get("reason"),"此次能尝试更高的现场原因",180)
    else:
        checks.require(feet<=limit,f"按当前力量、助跑和生效能力，通常最多能{'跳远' if kind=='long' else '跳高'} {limit} 尺。")
    obstacle=op.get("obstacle")
    if obstacle is not None:
        quote=_witness(obstacle,ctx,sources,"障碍")
        at=checks.integer(obstacle.get("at"),1,feet,"到障碍的距离");height=checks.integer(obstacle.get("height"),1,1000,"障碍高度")
        checks.require(kind=="long" and height*4<=feet,"高于本次跳远距离四分之一的障碍需要另行裁定。")
        checks.require(re.search(rf"(?:高(?:度)?(?:约|为)?\s*{height}\s*尺|{height}\s*尺高)",quote) and
                  re.search(rf"(?:前方|相距|距离|距起跳处|距起点)\s*(?:约|为)?\s*{at}\s*尺",quote),"须在见闻中分别核实高度和障碍的位置。")
    landing=op.get("landing")
    if landing is not None:
        line=_witness(landing,ctx,sources,"落脚处")
        checks.require(kind=="long" and landing.get("difficult") is True and re.search(r"困难地形|难以站稳|难以落脚",line),"困难地形落地检定适用于跳远降落到确有困难地形之处。")
    if op.get("dash"):
        if battle:operations.process(state,{"op":"use","actor":key,"name":"疾走"},out,[])
    budget=b["feet"] if b else rules_effects.speed(c)*(1+int(bool(op.get("dash")))+int(wind=="dash"))
    checks.require(not (b and b.get("sentinel_stop")) and run+feet<=budget,
              f"此次助跑及跳跃需要 {run+feet} 尺移动，目前本回合可用 {budget} 尺。")
    success=True
    start_run=_move(state,key,direction*run,out)
    if abs(start_run)!=run or rules_effects.speed(c)<=0:
        out.append("助跑中断，尚未起跳。");return False
    if obstacle and obstacle.get("check") is True:
        success=checks.resolve_check(state,{"actor":key,"ability":"str","skill":"运动","dc":10,"reason":"跳远中越过已见障碍"},out)
    if exceptional:
        success=checks.resolve_check(state,{"actor":key,"ability":"str","skill":"运动","dc":dc,"reason":"现场额外跳高："+reason},out)
    length=feet if success else limit if exceptional else at
    if kind=="long":
        moved=abs(_move(state,key,direction*length,out))
    else:
        moved=length
        if b:
            if b.get("supreme_sneak"):
                checks.require(b["distance_moved"]+length<=rules_effects.speed(c)//2,"本回合已使用极效潜行，总移动距离不能超过速度的一半。")
            if "distance_moved" in b:b["distance_moved"]+=length
            b["feet"]-=length
    if moved!=length:
        success=False;out.append(f"移动在 {moved} 尺处中断。")
    elif not success:
        out.append(f"这次实际跃起 {length} 尺，没有够到额外高度。" if exceptional else "跳跃中撞上障碍，停在障碍处。")
    else:
        out.append(f"{c['name']}{'助跑' if running else '立定'}{'跳远' if kind=='long' else '跳高'} {moved} 尺。")
        if landing and not checks.resolve_check(state,{"actor":key,"ability":"dex","skill":"体操","dc":10,"reason":"跳跃落在困难地形站稳"},out):
            rules_conditions.apply_condition(state,key,"倒地",{"source":"困难地形落地"},out)
    if b:b.pop("jump_approach",None)
    else:initiative.clock(state,0.1)
    c["last_jump"]={"kind":kind,"feet":moved,"runup":run+prior,"success":bool(success),"place":state.get("scene_location",""),"at":state["minutes"]}
    return bool(success)


def bind_rule_extensions(
    *, operations_provider,
):
    """Install domain providers during engine initialization."""
    global operations
    operations = operations_provider
