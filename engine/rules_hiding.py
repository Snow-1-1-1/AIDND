"""PHB pp. 24, 28, 174, 177, 183, 192 and 194–195. Observer-specific hiding."""
from engine import scene_coordinates as geo
from engine import checks
from engine import initiative
from books import catalog as rules_catalog
from engine import rules_conditions
from engine import rules_effects
from engine import rules_feat_support
from engine import rules_forms
from engine import rules_scene_objects as scene_objects
from engine import rules_silence
from engine import rules_sleep
import re
from books import library

WOOD="phb:r24-178";FOOT="phb:r28-622";HIDE="phb:r177-427";ACTION="phb:r192-1824"
VISION="phb:r183-1323";ATTACK="phb:r194-967";TIE="phb:r174-701"
REFS=(WOOD,FOOT,HIDE,ACTION,VISION,ATTACK,TIE)
SCHEMA="hiding: mode=hide/search/end，actor为角色位。hide可填screen=较大生物、object=掩体物体、cover=natural/heavy/invisible/creature/object。search.target为已躲藏者。隐匿只掷一次，逐一比对观察者被动察觉；依已存见闻与位置判断，勿用check/use/effect替代，不透露未察觉名单。"
HIDE_WORD=r"躲藏|藏身|隐匿起来|藏起来|隐蔽起来|藏在|躲到.{0,14}身后|躲在.{0,14}身后|尝试隐藏"
END=r"主动现身|主动露面|停止躲藏|结束躲藏|从藏身处(?:走出|出来|现身)|不再躲藏"
NO=r"如果|假如|是否|能不能|可以吗|能否|有没有|规则|怎么|为什么|[?？]|我想象|还不打算|暂时不|不想|先不|不要躲|不躲|不藏|听说|假装"
NAT=r"灌木|树丛|枝叶|树叶|植被|树篱|芦苇|高草|薄雾|浓雾|雾气|大雨|暴雨|落雪|大雪|飞雪|雪幕|雨幕|水雾"
HEAVY=r"重度遮蔽|完全遮住|完全遮蔽|完全挡住|遮断.{0,3}视线|浓雾|密不透风"
LOCAL=r"你(?:的)?(?:身边|身旁|脚边|周围|所在|面前|四周|身处|站在)|(?:当地|这里|此处|这片|这一带|四周|周围|身边|脚边|身旁|眼前|近旁)|笼罩(?:着)?你|罩住(?:了)?你"
CLEAR=r"雨(?:已经|已|终于)?停|雪(?:已经|已|终于)?停|雨过天晴|雾(?:气)?(?:已经|已)?(?:散尽|散去|消散)|不再下雨|不再下雪|枝叶(?:已经|已)?被清除|灌木(?:已经|已)?被清除|枝叶(?:已经|已)?烧光"
UNRELIABLE=r"如果|倘若|假如|一旦|明天|明日|也许|据说|听说|可能会|没有|并无|并不|不够|不足以|并未|无法遮|看不见.{0,5}(?:树丛|灌木)|远处|远方|对岸|百尺外|隔壁|传闻|预报|幻象|幻影|法术制造|魔法制造|魔法薄雾|魔法雾"


def refs(text):
    return [h for sid in REFS if (h:=library.read(sid))] if re.search(HIDE_WORD+"|野性面具|天生善匿|藏身处",text) else []


def witnesses(recent,s,here):
    """Only first-hand, local narration of the same hero. Do not read dialogue, player claims or old visits."""
    hero=s["party"].get("hero",{}).get("id");rows=[]
    if not hero:return rows
    for m in reversed(recent):
        if m.get("role")!="assistant" or not m.get("scene_place"):continue
        if m["scene_place"]!=here:break
        if not m.get("observation") or m.get("scene_relay") or not m.get("action_id"):continue
        viewers={k:i for k,i in m.get("witnessed_for",{}).items() if (s["party"].get(k) or {}).get("id")==i}
        if not viewers:continue
        if m.get("withheld"):
            parts=[(tuple([k]),a.get("text","")) for k,a in m.get("individual_accounts",{}).items() if viewers.get(k)==a.get("id")]
        else:parts=[(tuple(viewers),m["text"][m.get("scene_offset",0):])]
        for ks,text in parts:
            # Quoted speech is not itself a direct observation of vegetation/weather.
            text=re.sub(r"“[^”]*”|「[^」]*」|‘[^’]*’|\"[^\"]*\"","",text)
            for line in reversed(re.split(r"[。！!?？；;\n]",text)):
                if not line or re.search(UNRELIABLE,line):continue
                if re.search(NAT+"|"+CLEAR+"|挡在|站在|遮住|走开|绕到|撤开|让开",line):
                    rows.append({"line":line.strip(),"viewers":[viewers[k] for k in ks],"action":m["action_id"]})
        if len(rows)>=15:break
    return rows


def _terrain(lines,identity):
    for entry in lines:
        line=entry["line"]
        if identity not in entry.get("viewers",[]):continue
        if re.search(CLEAR,line):return None
        if not re.search(LOCAL,line) or not re.search(NAT,line):continue
        # A bush's mere presence does not show that it obscures this position.
        if not re.search(HEAVY+r"|轻度遮蔽|薄雾|自然雾气|雾气.{0,5}笼罩|大雨|暴雨|大雪|飞雪|落雪|(?:枝叶|雨幕|雪幕|叶片|灌木|雾气).{0,15}(?:遮挡|挡住|遮住|模糊|遮蔽)|视线.{0,6}(?:被挡|受阻|模糊)",line):continue
        return {"kind":"heavy" if re.search(HEAVY,line) else "natural","proof":entry}


def _where(s,k):
    c=checks.actor(s,k);return c.get("travel_location") or c.get("location") or (s.get("scene_location") if k in s["party"] else None)


def _point(s,k):
    if _where(s,k)!=s.get("scene_location"):return None
    return rules_sleep.position(s,k)


def _covering(s,h,screen,viewer,ground=None):
    if screen in {h,viewer} or _where(s,screen)!=_where(s,h):return False
    a,b,v=(_point(s,k) for k in (h,screen,viewer))
    if None in (a,b,v):
        old=(ground or {}).get("geometry",{}).get(_unit_id(s,viewer))
        return bool(old and old["points"]==[a,b,v])
    return geo.distance(a,b)<=5 and geo.distance(a,b)>0 and geo.distance(b,v)>0 and abs(geo.distance(a,v)-geo.distance(a,b)-geo.distance(b,v))<1e-7


def _units(s,here):
    return {k:c for k,c in rules_effects.all_units(s).items() if _where(s,k)==here and c.get("status")!="escaped"}


def _race(c):
    race=c.get("race")
    if rules_forms.active(c):
        if not rules_forms.wild(c):return ""
        race=c["form_state"]["normal"].get("race")
    return rules_catalog.RACE_ALIAS.get(race,race)


def _senses(s,h,k,mode):
    c=checks.actor(s,k);condition=rules_conditions.all_names(c)
    a,b=_point(s,h),_point(s,k);d=geo.distance(a,b) if a is not None and b is not None else None
    blindsight=rules_conditions.blindsight(c,condition)
    if blindsight and (d is None or d<=blindsight):return None
    if mode=="invisible" and d is not None and rules_conditions.sees_unit(s,k,h,d):return None
    senses=[]
    if "耳聋" not in condition and rules_silence.sound_reaches(s,h,k):senses.append(("hearing",0))
    if mode=="natural" and "目盲" not in condition:senses.append(("sight",-1))
    return senses


def _grounds(s,h,op,context):
    c=checks.actor(s,h);mode=op.get("cover","natural")
    if mode=="invisible" or mode=="natural" and rules_conditions.all_names(c)&{"隐形术","高等隐形术","隐形"}:
        checks.require(rules_conditions.all_names(c)&{"隐形术","高等隐形术","隐形"} and "妖火" not in rules_conditions.all_names(c),"角色当前没有生效的隐形。")
        return {"kind":"invisible"}
    if mode=="creature" or op.get("screen"):
        checks.require(_race(c)=="轻足半身人","天生善匿需要轻足半身人的实际种族特性。")
        unit=op.get("screen");here=_where(s,h);units=_units(s,here)
        checks.require(unit in units and unit!=h and units[unit]["status"]!="dead","眼前没有已确认能为你遮挡的这名生物。")
        checks.require(rules_feat_support.size(units[unit])>rules_feat_support.size(c),"用天生善匿时，提供遮蔽的生物必须比你至少大一个体型。")
        proofs={};cover=re.escape(units[unit]["name"]);hero=re.escape(c["name"])
        if h=="hero":hero="(?:你|"+hero+")"
        for k,other in units.items():
            if k in {h,unit}:continue
            name=re.escape(other["name"])
            for entry in (context or {}).get("hide_witnesses",[]):
                line=entry["line"]
                if c["id"] not in entry.get("viewers",[]) or not all(x in line for x in (other["name"],units[unit]["name"])):continue
                if re.search(r"走开|绕到|撤开|让开|挪开",line):break
                between=re.search(cover+r".{0,8}(?:站|挡)在"+hero+r"(?:与|和)"+name+r"之间",line)
                back=re.search(hero+r".{0,5}(?:紧贴|紧挨|靠紧)"+cover+r".{0,4}(?:身后|背后)",line)
                blocked=re.search(r"(?:遮住|挡住|遮挡|挡在).{0,12}"+name+r".{0,8}(?:视线|目光)",line)
                if (between or back) and blocked and re.search(r"紧挨|紧贴|身旁|身前|近在咫尺|触手可及|靠紧",line):
                    proofs[other["id"]]={"points":[_point(s,i) for i in (h,unit,k)],"action":entry["action"]};break
        return {"kind":"creature","screen":unit,"screen_id":units[unit]["id"],"geometry":proofs}
    if mode=="object" or op.get("object") or (mode=="natural" and (s.get("combat") or {}).get("cover_by",{}).get(h)):
        obj=scene_objects.hiding_object(s,h,op.get("object"))
        checks.require(obj,"眼前 5 尺内没有可供隐藏的完好掩体物体。请先靠近掩体或登记战场物体。")
        return {"kind":"object","object_id":obj["id"],"object_name":obj["name"]}
    env=_terrain((context or {}).get("hide_witnesses",[]),c["id"])
    checks.require(env,"还没有眼前枝叶、雨雪或雾气实际遮挡视线的见闻。请先观察身边的遮蔽物，也可以改用其他办法。")
    checks.require(env["kind"]=="heavy" or _race(c)=="木精灵","这里的自然现象只提供轻度遮蔽。野性面具让木精灵能据此尝试躲藏。")
    return env


def _ledger(s):return s.get("hiding",{})


def _unit_id(s,key):
    return checks.actor(s,key)["id"]


def _eligible(s,h,k,ground):
    c=checks.actor(s,k)
    if not rules_feat_support.awake(c):return []
    mode=ground["kind"]
    if mode=="creature":
        cover=_units(s,_where(s,h)).get(ground["screen"])
        if not cover or cover["id"]!=ground["screen_id"] or cover["status"]=="dead":return None
        if rules_feat_support.size(cover)<=rules_feat_support.size(checks.actor(s,h)) or not _covering(s,h,ground["screen"],k,ground):return None
    if mode=="invisible" and not rules_conditions.all_names(checks.actor(s,h))&{"隐形","隐形术","高等隐形术"}:return None
    if mode=="object" and not scene_objects.hiding_object_valid(s,h,k,ground):return None
    return _senses(s,h,k,mode)


def _roll(s,key,ability,skill,reason,out,*,passive=False,sense=None,advantage=0):
    op={"actor":key,"ability":ability,"skill":skill,"reason":reason,"hidden":passive or key not in s["party"],"advantage":advantage}
    if sense:op["sense"]=sense
    if passive:op.update(passive=True,dc=10)
    checks.resolve_check(s,op,[],opposed=not passive)
    row=s["rolls"][-1]
    if not row.get("hidden"):out.append(row["text"])
    return row.get("total")


def _notice(s,h,k,row,out):
    vals=_eligible(s,h,k,row["ground"]);ident=_unit_id(s,k)
    if vals is None:row["noticed"][ident]=True;return
    best=max((n for sense,adv in vals if (n:=_roll(s,k,"wis","察觉","被动留意附近动静",out,passive=True,sense=sense,advantage=adv)) is not None),default=None)
    row["noticed"][ident]=best is not None and best>=row["total"]


def refresh(s,lines=None):
    all_units=rules_effects.all_units(s)
    for h,row in list(_ledger(s).items()):
        if (h not in all_units or _unit_id(s,h)!=row["id"] or _where(s,h)!=row["place"]
                or _point(s,h)!=row["point"] or not rules_feat_support.awake(all_units[h])):
            _ledger(s).pop(h,None);continue
        if row["ground"]["kind"]=="object" and scene_objects.hiding_object(s,h,row["ground"].get("object_id")) is None:
            _ledger(s).pop(h,None);continue
        if lines and row["ground"]["kind"] in {"natural","heavy"}:
            applicable=[x for x in lines if row["id"] in x["viewers"]]
            if applicable and re.search(CLEAR,applicable[0]["line"]):_ledger(s).pop(h,None);continue
        for k,c in _units(s,row["place"]).items():
            if k==h or c["status"]=="dead":continue
            ident=c["id"]
            if ident not in row["noticed"]:_notice(s,h,k,row,[])
            elif not row["noticed"][ident] and _eligible(s,h,k,row["ground"]) is None:row["noticed"][ident]=True


def hidden_from(s,h,k):
    row=_ledger(s).get(h)
    if not row or not k or k not in rules_effects.all_units(s) or _where(s,h)!=row["place"] or _where(s,k)!=row["place"] or row["id"]!=_unit_id(s,h) or _point(s,h)!=row["point"]:return False
    return row["noticed"].get(_unit_id(s,k)) is False and _eligible(s,h,k,row["ground"]) is not None


def reveal(s,key):
    _ledger(s).pop(key,None)


def hears_position(s,listener,target):
    card=checks.actor(s,listener)
    if card.get("class_levels",{}).get("游荡者",0)<14 or card["status"]!="alive":return False
    if rules_conditions.all_names(card)&{"耳聋","昏迷","石化"}:return False
    if _where(s,listener)!=_where(s,target):return False
    a,b=_point(s,listener),_point(s,target)
    return a is not None and b is not None and geo.distance(a,b)<=10 and rules_silence.sound_reaches(s,target,listener)


def attack_distance(s,a,t,op):
    if not s.get("hiding") or not hidden_from(s,t,a) or hears_position(s,a,t):return attacks.distance(s,a,t)
    p=op.get("guess_point")
    checks.require(isinstance(p,(int,list,tuple)) and _point(s,a) is not None,"攻击者还没定位目标，请先搜索或明确猜测攻击哪一处战线位置（尺）。")
    return geo.distance(p,_point(s,a))


def guessed_wrong(s,a,t,op):
    if not s.get("hiding") or not hidden_from(s,t,a) or hears_position(s,a,t):return False
    checks.require(op and isinstance(op.get("guess_point"),(int,list,tuple)),"攻击者尚未定位目标，请先搜索或明确猜测攻击位置。")
    actual=_point(s,t)
    return actual is None or geo.distance(actual,op["guess_point"])!=0


def exposed_by_voice(s,speaker):
    row=_ledger(s).get(speaker)
    if row:
        for k,c in _units(s,row["place"]).items():
            if k!=speaker and rules_feat_support.awake(c) and "耳聋" not in rules_conditions.all_names(c) and rules_silence.sound_reaches(s,speaker,k):
                row["noticed"][c["id"]]=True


def observe_turn(s,request,draft):
    if not _ledger(s):return
    row=_ledger(s).get("hero")
    if not row:return
    if draft.get("location",row["place"])!=row["place"]:
        reveal(s,"hero");return
    text=draft.get("observations","")
    text=re.sub(r"“[^”]*”|「[^」]*」|‘[^’]*’|\"[^\"]*\"","",text)
    text="。".join(line for line in re.split(r"[。！!?？；;\n]",text) if not re.search(UNRELIABLE,line))
    if row["ground"]["kind"] in {"natural","heavy"} and re.search(CLEAR,text):
        reveal(s,"hero");return
    if row["ground"]["kind"]=="creature" and row["ground"].get("geometry"):
        screen=checks.actor(s,row["ground"]["screen"])["name"]
        if re.search(re.escape(screen)+r"[^。！？\n]{0,12}(?:走开|绕到|撤开|让开|挪开)",text):
            row["ground"]["geometry"].clear();refresh(s)
    if (not re.search(NO,request) and re.search(r"大声|喊叫|喊出|呼喊|高喊",request)
            and re.search(r"(?:你|"+re.escape(s["party"]["hero"]["name"])+r")[^。！？\n]{0,12}(?:大声喊|高声喊|喊出了?|大喊|大声呼喊|高喊)",text)):
        exposed_by_voice(s,"hero")


def npc_actions(s,key,ops):
    """An attacker without a known position may search, even if the DM chose a named attack."""
    if not _ledger(s):return ops
    for op in ops:
        target=op.get("target")
        if op.get("op")=="attack" and target in _ledger(s) and hidden_from(s,target,key) and "guess_point" not in op:
            senses=_eligible(s,target,key,_ledger(s)[target]["ground"]) or []
            return [{"op":"hiding","mode":"search","actor":key,"target":target,"sense":senses[0][0]}] if senses else []
    return ops


def apply(s,op,out,context=None):
    key=op.get("actor","hero");c=checks.actor(s,key);mode=op.get("mode","hide")
    checks.require(rules_feat_support.awake(c) and _where(s,key)==s.get("scene_location"),"行动者需要清醒且身在现场。")
    refresh(s,(context or {}).get("hide_witnesses"))
    if mode=="end":
        reveal(s,key);out.append(c["name"]+"主动离开藏身处。");return
    if mode=="search":
        t=op.get("target");row=_ledger(s).get(t)
        checks.require(t!=key and row and t in _units(s,_where(s,key)),"这里没有可按既有隐匿结果定位的目标。")
        checks.require(hidden_from(s,t,key),"这次无需对同一藏身状态重复搜索。")
        sense=op.get("sense","hearing");allowed=dict(_eligible(s,t,key,row["ground"]) or [])
        checks.require(sense in allowed,"所用感官现在不能接触目标，需要换一个办法。")
        initiative.spend(s,key,"action")
        score=_roll(s,key,"wis","察觉","主动搜寻藏身者",out,sense=sense,advantage=allowed[sense])
        found=score is not None and score>row["total"]
        row["noticed"][c["id"]]=found
        if not s["combat"].get("active"):initiative.clock(s,0.1)
        if key in s["party"]:
            out.append(c["name"]+("找出了"+checks.actor(s,t)["name"]+"的藏身处。" if found else "搜索眼前的动静，尚未辨清藏身者的位置。"))
        return
    checks.require(mode=="hide","躲藏操作无效。")
    ground=_grounds(s,key,op,context)
    observers=[k for k,card in _units(s,_where(s,key)).items() if k!=key and card["status"]!="dead"]
    aware=[k for k in observers if k!=ground.get("screen")]
    checks.require((ground["kind"]!="creature" or any(_covering(s,key,ground["screen"],k,ground) for k in aware))
              and (not aware or any(_eligible(s,key,k,ground) is not None for k in aware)),
              "目前的站位或感官并没有形成所需遮挡。先确认本人、掩护和观察者的相对位置。")
    old=_ledger(s).get(key)
    checks.require(not old or old["place"]!=_where(s,key) or old["point"]!=_point(s,key)
              or ground.get("screen_id")!=old["ground"].get("screen_id") or ground["kind"]!=old["ground"]["kind"]
              or (s["combat"].get("active") and aware and all(old["noticed"].get(_unit_id(s,k)) for k in aware)),
              "这个藏身位置已有隐匿结果。沿用该结果，直至被发现、离开或改用新的掩护。")
    kind=op.get("action","action")
    checks.require(kind in {"action","bonus","haste"},"躲藏使用动作或已有的特殊行动权限。")
    checks.require(kind!="bonus" or c.get("class_levels",{}).get("游荡者",0)>=2 or "迅捷逃逸" in c.get("stat_traits",{}) or "灵巧逃脱" in c.get("traits",[]),"这名角色没有附赠动作躲藏的能力。")
    checks.require(kind!="haste" or "加速术" in rules_conditions.all_names(c),"需要生效的加速术额外动作。")
    initiative.spend(s,key,kind)
    total=_roll(s,key,"dex","隐匿","选择掩护尝试躲藏",out)
    checks.require(total is not None,"当前状态无法进行这次隐匿检定。")
    row={"id":c["id"],"place":_where(s,key),"point":_point(s,key),"total":total,"ground":ground,"noticed":{}}
    s.setdefault("hiding",{})[key]=row
    for k in observers:_notice(s,key,k,row,out)
    if not s["combat"].get("active"):initiative.clock(s,0.1)
    out.append(c["name"]+"借着"+{"natural":"身边自然形成的轻度遮蔽","heavy":"眼前的重度遮蔽","creature":"较大生物挡住的视线","invisible":"当前的隐形","object":"身边"+ground.get("object_name","掩体")+"挡住的视线"}[ground["kind"]]+f"收住动作，敏捷（隐匿）为 {total}。从藏身处还不能确定谁已留意到你。")


def guard(ops,request="",s=None):
    for op in ops:
        if s is not None and op.get("op")=="hiding" and op.get("screen"):
            if op["screen"] not in _units(s,s.get("scene_location")):
                raise ValueError("用来遮挡的生物需要先已真实到场。")
        if op.get("op") in {"attack","cast"} and op.get("actor","hero")=="hero" and op.get("guess_point") is not None and request:
            if not re.search(r"(?:猜|估|盲|攻击|射向|刺向|挥向).{0,20}"+re.escape(str(op["guess_point"]))+r"\s*尺",request):
                raise ValueError("请让玩家指明猜测攻击的位置。")
        if op.get("op") in {"effect","ruling","book_binding","feature"} and (op.get("source") in {WOOD,FOOT,HIDE,ACTION} or op.get("name") in {"野性面具","天生善匿","躲藏","成功躲藏"}):
            raise ValueError("必须按实际遮挡、观察者和隐匿检定处理躲藏。")
        if op.get("op")=="check" and op.get("skill") in {"隐匿","潜行"} and re.search(r"野性面具|天生善匿|躲藏|藏起来",request or "") and re.search(r"躲藏|藏身|野性面具|天生善匿",op.get("reason","")):
            raise ValueError("请用 hiding 判定使用所选掩护躲藏，避免重复掷普通隐匿检定。")


def requested(text):
    if re.search(NO,text) or re.search(r"然后|随后|接着|同时|一边|先.{0,12}再|攻击|投掷|射箭|施(?:展|放)|替我",text):return False
    return len(text)<110 and bool(re.search(HIDE_WORD+"|"+END,text))


def checkpoint(text,s,w,recent):
    listen=re.fullmatch(r"(我|同伴|队友)?(?:用|使用|发动)听声辨位(?:听听|定位|寻找)?(?:附近|周围)?(?:的)?(?:躲藏或隐形的生物|隐形生物|隐藏生物)?",text.strip(" 。！!"))
    if listen:
        key="companion" if listen[1] in ("同伴","队友") else "hero"
        card=s["party"].get(key)
        if not card:return
        ref=rules_primal.evidence("phb:r96-1422")
        if card.get("class_levels",{}).get("游荡者",0)<14:
            reply="听声辨位在游荡者 14 级获得。"
        else:
            positions=[]
            for target,unit in _units(s,_where(s,key)).items():
                if target==key or unit.get("status")=="dead":continue
                unseen=rules_conditions.all_names(unit)&{"隐形","隐形术","高等隐形术"} or hidden_from(s,target,key)
                if unseen and hears_position(s,key,target):positions.append(_point(s,target))
            reply=("你定位到了生物所在的战线位置："+ "、".join(str(p)+" 尺" for p in sorted(positions,key=geo.to_xyz))+"。"
                   if positions else "凭目前的听觉和已知位置，你没有定位到十尺内躲藏或隐形的生物。")
        return {"state":s,"world":w,"sources":[],"outcomes":[],"plan":{},"evidence":[ref],"fixed_reply":reply}
    searching=bool(_ledger(s) and not re.search(NO+"|然后|同时|随后",text) and re.search(r"搜索|搜寻|寻找",text) and re.search(r"藏身|躲藏|藏起",text))
    if (not requested(text) and not searching) or not s["party"].get("hero"):return
    if re.search(r"(?:让|命令|叫|请|问).{0,10}(?:躲藏|藏起来)|我们|大家|全队",text):return
    mode="search" if searching else "end" if re.search(END,text) else "hide"
    if mode=="end" and not _ledger(s).get("hero"):return
    actor="hero";here=w["location"];card=s["party"][actor]
    if here!=s.get("scene_location"):return
    op={"op":"hiding","actor":actor,"mode":mode}
    if mode=="search":
        units=_units(s,here);named=[k for k in _ledger(s) if k!=actor and k in units and units[k]["name"] in text]
        if len(named)!=1:return
        op.update(target=named[0],sense="sight" if re.search("用眼|目视|用目光|靠视觉",text) else "hearing")
    if mode=="hide":
        creature=re.search(r"身后|身躯|身形作|利用.{0,10}(?:身形|身体)|天生善匿",text)
        if not (creature or re.search(NAT+"|野性面具|自然遮蔽|重度遮蔽|隐形",text)):return
        if creature:
            units=_units(s,here)
            named=[k for k,c in units.items() if k!=actor and re.search(re.escape(c["name"])+r"(?:的)?(?:身后|背后|身躯|身体|身形|掩护)",text)]
            if not named:
                named=[k for k,c in units.items() if k!=actor and c["name"] in text]
                if re.search(r"同伴的?(?:身后|背后|身躯|身体|身形|掩护)",text) and "companion" in units:named=["companion"]
            op.update(cover="creature",screen=named[0] if len(named)==1 else None)
        elif "隐形" in text:op["cover"]="invisible"
        if "附赠动作" in text:op["action"]="bonus"
        if re.search("加速术.{0,5}额外动作",text):op["action"]="haste"
    source=refs(text) or [library.read(HIDE)];beg=len(s["rolls"]);ctx={"hide_witnesses":witnesses(recent,s,here)}
    from books import handbook as spell_case
    clauses={HIDE:"直到你被发现或主动停止躲藏为止",WOOD:"从树丛，大雨，落雪，雾气或其他自然现象中获得轻度遮蔽时",FOOT:"当你从体型比自己大的生物获得遮蔽时"}
    ids={HIDE}
    if mode=="hide" and op.get("cover")=="creature":ids.add(FOOT)
    elif mode=="hide" and _race(card)=="木精灵" and op.get("cover")!="invisible":ids.add(WOOD)
    evidence=[spell_case.exact_clause(row,clauses[row["id"]]) for row in source if row["id"] in ids]
    try:out=transactions.apply(s,[op],source,user_request=text,travel_context=ctx)
    except ValueError as exc:
        return {"sources":source,"plan":{},"state":s,"world":w,"outcomes":[],"fixed_reply":str(exc),"evidence":evidence}
    scene=out[-1]
    return {"sources":source,"recall":"","state":s,"plan":{"ops":[op],"citations":list(ids),"verified":evidence,"road_scene":{"observations":scene,"minutes":0,
            "location":here,"canonical_scene":True,"trail_witnesses":{actor:card["id"]},"memories":[{"kind":"event","topic":"藏身","text":scene,
            "witness":scene,"source":"现场","audience":"hero"}]}},"outcomes":out,"rolls":s["rolls"][beg:]}


def bind_rule_extensions(
    *, attacks_provider, rules_primal_provider, transactions_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, rules_primal, transactions
    attacks = attacks_provider
    rules_primal = rules_primal_provider
    transactions = transactions_provider
