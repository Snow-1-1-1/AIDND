"""Object, creature and sound images from PHB 258, 260 and 276."""
from engine import scene_coordinates as geo
from engine import checks
from engine import rules_build
from books import catalog as rules_catalog
from engine import rules_conditions
from engine import rules_divination
from engine import rules_exploration_magic
from engine import rules_forms
from engine import rules_silence
from functools import lru_cache
import math
import re

from books import library

MINOR="次级幻影";SILENT="无声幻影";MAJOR="高等幻影";DISPEL="解除魔法"
REF={MINOR:"phb:r260-119",SILENT:"phb:r276-206",MAJOR:"phb:r258-0"}
SPELLS=set(REF)
IMPROVED="phb:r118-451";MALLEABLE="phb:r118-599";DISPEL_REF="phb:r234-368"
RANGE={MINOR:30,SILENT:60,MAJOR:120}
EXTENT={MINOR:5,SILENT:15,MAJOR:20}
SUMMARY={MINOR:"一段声响或五尺内物件影像；重施替换；按观察者调查或穿透后识破。",
         SILENT:"十五尺内视觉影像；动作移动、调查，逐观察者识破，专注终止消失。",
         MAJOR:"二十尺内多感官影像；动作移动、调查、触碰；六环起持久且无需专注。"}
IMAGE_FIELDS = ("cast.illusion填写name、form、extent（最大边长数字，单位尺，如5；纯声可省略）、point（距施法者的数字尺数，如20；沿战线反向用负数）、visible；感官细节按法术允许的范围填写sound、smell、temperature；全身掩护填clear_path:false。"
    "幻象不发光、不伤人。image_interact(actor,illusion_id,mode:touch/investigate/observe/dismiss)：调查用动作，触碰按观察者分别识破。远处观察传visible或audible。"
    "幻术学派易变幻象用reshape及illusion、visible:true。解除魔法指定illusion_id。")
CONTRACTS = {
    MINOR: "次级幻影的form按意图填object/sound/creature：静物填object，声响填sound，生物或晃动的人影如实填creature，由引擎说明限制。物件最长5尺，施法距离30尺。" + IMAGE_FIELDS,
    SILENT: "无声幻影的form填object/creature/phenomenon，限纯视觉；起点须可见。move传point变更影像位置。" + IMAGE_FIELDS,
    MAJOR: "高等幻影的form填object/creature/phenomenon，起点须可见，可加sound、smell、temperature；move传point，voice传sound。六环起持久且免专注。" + IMAGE_FIELDS,
}
SCHEMA = "\n".join(CONTRACTS.values())
INTEREST=re.compile(r"幻[影象像]|假[象像]|看穿|识破|穿过影|幻术")
PHYSICAL=re.compile(r"造成.{0,6}伤害|震聋|致聋|致病|致盲|(?:令|使|让).{0,7}恶心|中毒|烫伤|灼伤|冻伤|震碎|点燃周围|照亮房间")


def ok(condition,message):
    if not condition:raise ValueError(message)


class ImpossibleImage(ValueError):
    pass


# A single stated measurement can be surrounded by scene description.
MEASURE=re.compile(r"(?P<sign>[+−负-]?)(?P<amount>(?:\d+(?:\.\d+)?|\.\d+)|[零一二两三四五六七八九十百]+)\s*(?:英)?尺")


def number(value,label):
    if isinstance(value,str):
        from engine.rules_mobility import number as chinese_number
        token=value.strip()
        matches=list(MEASURE.finditer(token))
        if len(matches)==1:
            match=matches[0]
            # A range with a shared unit has no single landing point.
            if not re.search(r"[\d零一二两三四五六七八九十百]\s*(?:到|至|或|[-~～—])\s*$",token[:match.start("amount")]):
                token=match["sign"]+match["amount"]
        if re.fullmatch(r"[负−+-]?[零一二两三四五六七八九十百]+",token):
            sign=-1 if token.startswith(("负","−","-")) else 1
            value=sign*chinese_number(token.lstrip("负−+-"))
        else:
            try:value=float(token.replace("−","-").replace("负","-"))
            except ValueError:pass
    ok(type(value) in (int,float) and math.isfinite(value),f"请确定{label}的有限尺数。")
    return value


def text(value,label,limit=180):
    ok(isinstance(value,str) and 0<len(value.strip())<=limit,f"请说明{label}（最多{limit}字）。")
    return value.strip()


def at(s,key):
    point=rules_divination.where(s,key)
    ok(point is not None,"需先确认角色在当前地点且有现场位置。")
    return point


def visible(s,key,point,observed):
    c=checks.actor(s,key)
    conditions=rules_conditions.all_names(c)
    true=truesight(c)
    return (observed is not False and not ({"目盲","昏迷","石化"}&conditions)
            and (true>0 and geo.distance(at(s,key),point)<=true or not rules_exploration_magic.dark_line(s,key,point=point)))


def present(s,row):
    if row.get("until") is not None and row["until"]<=s["minutes"]+1e-8:return False
    if row["concentrating"]:
        c=s["party"].get(row["caster"],{})
        return c.get("id")==row["caster_uid"] and c.get("concentration")==row["spell"]
    return True


def finish(s,row,reason,at_time=None):
    s["images"].pop(row["id"],None)
    s.setdefault("book_history",[]).append({"name":row["spell"],"subject":row["name"],"place":row["place"],
        "actor":row["caster"],"ended":s["minutes"] if at_time is None else at_time,"ended_by":reason,"source":row["source"]})


def service(s):
    for row in list(s.get("images",{}).values()):
        if not present(s,row):
            expired=row.get("until") is not None and row["until"]<=s["minutes"]+1e-8
            finish(s,row,"持续时间结束" if expired else "施法者专注结束",row["until"] if expired else None)


def concentrated(spell,rank):
    return spell==SILENT or spell==MAJOR and rank<6


def has(c,label):
    return label in c.get("subclass_features",{}).get("法师",[])


def grant(c,op=None):
    if not has(c,"精通次级幻影") or c.get("choices",{}).get("精通次级幻影"):return
    existing=set(c.get("spells",[]))|set(c.get("gift_spells",{}))|set(c.get("racial_spells",{}))
    allowed=[name for name,lv in rules_catalog.tables()[0]["法师"].items() if not lv and name not in existing] if MINOR in existing else [MINOR]
    chosen=(op or {}).get("choices",{}).get("精通次级幻影")
    selected=rules_build.select(chosen,1,allowed,"精通次级幻影")[0]
    c["choices"]["精通次级幻影"]=[selected]
    rules_build.innate(c,selected,0,"int","精通次级幻影")


def image_spec(c,spell,spec):
    ok(isinstance(spec,dict),"请说明本次幻象的外形、具体感官和大小。")
    form=spec.get("form")
    if spell==MINOR and form=="creature":
        raise ImpossibleImage("《玩家手册》第260页：次级幻影只能制造物件的静止影像或声响，无法造出移动的生物影像。")
    ok(set(spec)<={"name","form","extent","point","visible","clear_path","sound","smell","temperature"},"该法术仅能指定原文列出的幻象外形和感官。")
    name=text(spec.get("name"),"幻象的样子或声音")
    if spell==MINOR:ok(form in {"object","sound"},"次级幻影只能制造物件的影像或声响。")
    else:ok(form in {"object","creature","phenomenon"},"此法术需要物件、生物或其他可见现象的影像。")
    extent=0
    if form!="sound":
        extent=number(spec.get("extent"),"illusion.extent（影像最大边长）")
        ok(0<extent<=EXTENT[spell],f"{spell}的影像必须能放进边长{EXTENT[spell]}尺的立方体。")
    elif "extent" in spec:ok(spec["extent"] in (None,0),"纯声响没有可触及的可见外形。")
    allowed={"sound","smell","temperature"} if spell==MAJOR else {"sound"} if spell==MINOR and (form=="sound" or has(c,"精通次级幻影")) else set()
    senses={}
    for sense in ("sound","smell","temperature"):
        if sense not in spec:continue
        ok(sense in allowed,"所选法术和模式不提供这种感官。")
        description=text(spec[sense],"该感官的表现")
        ok(not PHYSICAL.search(description),"幻象的感官效果不能造成伤害、生理状态或真实环境变化。")
        senses[sense]=description
    if form=="sound":
        ok(not PHYSICAL.search(name),"次级幻影的声响不能让听者受伤或耳聋。")
        senses.setdefault("sound",name)
    return {"form":form,"name":name,"extent":extent,"senses":senses}


def cast(s,op,out,key,spell,rank,dc):
    c=checks.actor(s,key);spec=op.get("illusion")
    ok(not any(op.get(k) for k in ("target","targets","harmful","damage","condition","object","light","healing","item_grant")),
       "幻象作用于场景中的位置；任何真实生物、道具和状态变化应有独立来源。")
    fields=image_spec(c,spell,spec);here=at(s,key);point=geo.shift(here,number(spec.get("point"),"illusion.point（幻象距施法者的位置）"))
    ok(geo.distance(point,here)<=RANGE[spell],"幻象的位置超出施法距离。")
    ok(spec.get("clear_path",True) is True,"指定位置与施法者之间有全身掩护，须选择路径畅通的源点。")
    if spell!=MINOR:
        ok((spec.get("visible") is True or point==here) and visible(s,key,point,spec.get("visible")),"施法时必须能看见指定的影像位置。")
    if spell==MINOR:
        for old in list(s.get("images",{}).values()):
            if old["spell"]==MINOR and old["caster_uid"]==c["id"]:finish(s,old,"同一施法者重新施展")
    seq=s.get("image_seq",0)+1;s["image_seq"]=seq;ident=f"image-{seq}"
    until=None if spell==MAJOR and rank>=6 else round(s["minutes"]+(1 if spell==MINOR else 10),2)
    image={**fields,"id":ident,"spell":spell,"rank":rank,"source":REF[spell],"caster":key,"caster_uid":c["id"],
           "place":s.get("scene_location",""),"point":point,"concentrating":concentrated(spell,rank),"until":until,"dc":dc,"recognized":[c["id"]]}
    s.setdefault("images",{})[ident]=image
    out.append(f"{spell}在 {point} 尺处呈现「{image['name']}」（{ident}）。"+("持续至解除，无需专注。" if until is None else ""))


def lookup(s,ident):
    row=s.get("images",{}).get(ident) if isinstance(ident,str) else None
    ok(row and present(s,row),"需要一个仍在生效的幻象编号。")
    return row


@lru_cache(maxsize=512)
def printed_senses(source):
    m=re.search(r"第\s*(\d+)\s*行",source or "")
    if not m:return 0,None
    body=(library.entry(f"monster:L{m[1]}:1") or {}).get("text","")
    senses=re.search(r"\*\*感官\*\*([^\n]+)",body)
    true=re.search(r"真实视觉\s*(\d+)\s*尺",senses[1] if senses else "")
    skills=re.search(r"\*\*技能\*\*([^\n]+)",body)
    inv=re.search(r"调查\s*([+＋−-]\s*\d+)",skills[1] if skills else "")
    return (int(true[1]) if true else 0,int(inv[1].replace(" ","").replace("＋","+").replace("−","-")) if inv else None)


def investigation(c):
    ability=checks.mod(c,"int");form=rules_forms.active(c)
    if form and "调查" in form.get("skill_bonus",{}):return form["skill_bonus"]["调查"]
    printed=printed_senses(c.get("source",""))[1]
    if printed is not None and not form:return printed
    from engine.knowledge_domain import check_bonus
    return ability+check_bonus(c,"int","调查",None,False)


def truesight(c):
    return max(max((fx.get("truesight",0) for fx in c.get("effects",[])),default=0),c.get("truesight",0),printed_senses(c.get("source",""))[0] if not rules_forms.active(c) else 0)


def sense(s,key,row,op):
    c=checks.actor(s,key);conditions=rules_conditions.all_names(c)
    near=geo.distance(at(s,key),row["point"])<=5
    sees=row["form"]!="sound" and (op.get("visible") is True or near) and visible(s,key,row["point"],op.get("visible"))
    hears=bool(row["senses"].get("sound")) and not ({"耳聋","昏迷","石化"}&conditions) and (op.get("audible") is True or near and op.get("audible") is not False)
    if hears:
        hears=not rules_silence.contains(s,row["place"],row["point"]) and not rules_silence.contains(s,*rules_silence.location(s,key))
    return sees,hears


def guard(ops):
    for op in ops:
        if op.get("source") not in REF.values():continue
        if op.get("op")=="book_binding" and op.get("mode")=="end":continue
        ok(op.get("op") not in {"effect","ruling","book_progress","book_binding","item","spawn"},
           "幻象由施法与互动记录结算，其条文不能授予实物、伤害或强迫他人相信。")


def interact(s,op,out):
    key=op.get("actor","hero");c=checks.actor(s,key);row=lookup(s,op.get("illusion_id"));mode=op.get("mode")
    ok(row["place"]==s.get("scene_location",""),"幻象位于另一地点。")
    here=at(s,key);distance=geo.distance(row["point"],here)
    impediments={"昏迷","石化"} if mode=="observe" else rules_conditions.INCAPACITATED
    ok(c["status"]=="alive" and not rules_conditions.all_names(c)&impediments,"角色此刻无法主动与幻象互动。")
    owner=(c["id"]==row["caster_uid"])
    def use_action():
        initiative.spend(s,key,"action")
    def spent_time():
        if not s["combat"].get("active"):initiative.clock(s,0.1)
    if mode=="dismiss":
        ok(owner and row["spell"]==MINOR,"只有次级幻影可用此动作解散；专注法术用结束专注。")
        use_action();finish(s,row,"施法者以动作解散");out.append("施法者解除了次级幻影。");spent_time();return
    if mode=="move":
        ok(owner and row["spell"] in {SILENT,MAJOR},"该角色不能移动这个幻象。")
        dest=number(op.get("point"),"移动终点")
        ok(geo.distance(dest,here)<=RANGE[row["spell"]],"幻象移动终点超出施法距离。")
        if row["spell"]==MAJOR:ok(distance<=RANGE[MAJOR],"施法者须在高等幻影的施法距离内才可移动它。")
        use_action();row["point"]=dest;out.append(f"「{row['name']}」的影像移至 {dest:g} 尺处。");spent_time();return
    if mode=="voice":
        ok(owner and row["spell"]==MAJOR and distance<=RANGE[MAJOR],"此处只有能控制高等幻影的施法者可借影像说话。")
        row["senses"]["sound"]=image_spec(c,MAJOR,{"form":row["form"],"name":row["name"],"extent":row["extent"],"sound":op.get("sound")})["senses"]["sound"]
        out.append("高等幻影发出声音："+row["senses"]["sound"]);return
    sees,hears=sense(s,key,row,op)
    if mode=="reshape":
        ok(owner and has(c,"易变幻象") and sees and op.get("visible") is True,"易变幻象须由具备此能力的施法者看见自己的幻象。")
        spec=op.get("illusion")
        ok(isinstance(spec,dict) and not {"point","visible","clear_path"}&spec.keys(),"改变幻象外形时保留原来位置。")
        new=image_spec(c,row["spell"],spec);use_action();row.update(new)
        out.append(f"幻象外形改为「{row['name']}」。");spent_time();return
    ok(mode in {"touch","investigate","observe"},"请明确如何互动或调查幻象。")
    true_range=truesight(c)
    true=sees and true_range>0 and distance<=true_range
    seen=c["id"] in row["recognized"]
    private=key in s.get("enemies",{})
    if mode=="touch":
        ok(row["form"]!="sound" and distance<=5,"只能穿触实际在触及处的影像，声音没有形体。")
        rules_exploration_magic.interaction(s,key)
        recognized=True
    elif mode=="investigate":
        ok(sees or hears,"该生物需要能够感知这段声响或影像才可调查。")
        use_action()
        recognized=seen or true
        if not recognized:
            recognized,_=checks.d20(s,out,f"{c['name']}调查「{row['name']}」",investigation(c),row["dc"],hidden=private,actor_key=key,ability="int",context={"skill":"调查","visual":sees and not hears})
    else:
        ok(sees or hears,"角色现在没有感知到这一影像或声音。")
        recognized=seen or true
    if recognized:
        if c["id"] not in row["recognized"]:row["recognized"].append(c["id"])
    if private:
        if not c.get("concealed") and mode!="observe":out.append(f"{c['name']}"+("伸手穿过了影像。" if mode=="touch" else "仔细查看了幻象的表现。"))
    elif recognized:out.append(f"{c['name']}辨出「{row['name']}」是幻象；"+("其感官表现对其变得微弱。" if row["spell"]!=SILENT else "可以透过它看向后方。"))
    else:out.append(f"{c['name']}感知到「{row['name']}」，未能识破其本质。")
    if mode=="investigate":spent_time()
    return recognized if mode=="investigate" else None


def dispel(s,op,out,key,rank,ability):
    row=lookup(s,op.get("illusion_id"));ok(not op.get("target") and not op.get("targets"),"解除魔法须选一个具体的魔法效应。")
    ok(row["place"]==s.get("scene_location","") and geo.distance(at(s,key),row["point"])<=120,"需要施法距离内的实际幻象。")
    if rank<row["rank"]:
        from engine.knowledge_domain import check_bonus
        c=checks.actor(s,key);bonus=checks.mod(c,ability)+check_bonus(c,ability,None,None,False)
        if has(c,"精通防护"):bonus=checks.mod(c,ability)+checks.proficiency(c)
        success,_=checks.d20(s,out,"解除幻象",bonus,10+row["rank"],actor_key=key,ability=ability)
        if not success:out.append("幻象继续存在。");return
    finish(s,row,"解除魔法")
    if row["concentrating"]:
        rules_effects.stop_concentration(s,row["caster"],out)
    out.append(f"解除魔法终止了「{row['name']}」。")


def context(s,location,*,public=False):
    return [{k:v for k,v in row.items() if k not in {"caster_uid","recognized"}}|
            {"已识破的观察者":[k for k,c in {**s["party"],**({} if public else s.get("enemies",{}))}.items() if c["id"] in row["recognized"]]}
            for row in s.get("images",{}).values() if present(s,row) and row["place"]==location]


def references(s,request):
    ids={source for spell,source in REF.items() if spell in request}
    if INTEREST.search(request) or "调查" in request or "碰" in request:
        ids.update(row["source"] for row in s.get("images",{}).values() if row["place"]==s.get("scene_location","") and present(s,row))
    if ids and any(has(c,"精通次级幻影") for c in s["party"].values()):ids.add(IMPROVED)
    if ids and any(has(c,"易变幻象") for c in s["party"].values()):ids.add(MALLEABLE)
    return [library.read(sid) for sid in sorted(ids)]

def image_words(value):
    """Common short object labels (蓝色旗帜 / 蓝旗、木箱 / 箱子) in spoken play."""
    return re.sub(r"\s+|颜色|色|帜|子","",str(value))


TOUCH=re.compile(r"伸手(?:去)?(?:触|摸|碰|穿)|(?:手|指尖|手指|手掌|手背)(?:去)?(?:触|摸|碰|按|穿)|(?:触碰|触摸|碰触|触及|摸一[摸下]|碰一[碰下]|触一[触下]|用手穿过|用指尖穿过|试着穿过|走穿|走进幻[象影])")
INVESTIGATE=re.compile(r"调查|仔细检查|尝试识破|辨一辨")
KNOWN=re.compile(r"识破|看穿|察觉.{0,6}(?:假|幻)|明白.{0,6}(?:假|幻)|知道.{0,6}(?:假|幻)|已经看出|认定.{0,8}(?:假|幻)")
PERFORMED=re.compile(r"指(?:尖|腹|节)|手(?:指|掌|臂|背)|伸手|摸(?:向|到|了)|穿过|穿透|碰到|触碰")
CROSSED=re.compile(r"穿(?:过|透|了过)|没入|探入|插入|摸了|触摸|触碰|触到|碰到了|没有.{0,4}阻力|毫无阻力|按在.{0,15}(?:面|上)")
DIMENSIONS=re.compile(r"[几一二两三四五六七八九十百千零\d.]+(?:英?尺|英?寸)(?:高|宽|长|厚|外)?|[一这那](?:面|把|只|座|个)(?=[\u3400-\u9fff])")
GENERIC_WORDS={"高的","宽的","长的","大的","的外","外观","影像","幻象","幻影","看上","写有","绘有","带着","身形","一尾","隐约","浮现"}
IMAGE_SUBJECT=re.compile(r"(?:这个|那个|眼前的|面前的|这道|这幅|这个法术的)?(?:幻象|幻影|影像)")


def names_image(row,phrase):
    if row["id"] in phrase:return True
    name=image_words(DIMENSIONS.sub("",row["name"]))
    phrase=image_words(phrase)
    for word in re.findall(r"[\u3400-\u9fff]+",name):
        if len(word)>1 and word in phrase:return True
        for left,right in zip(word,word[1:]):
            if left+right not in GENERIC_WORDS and "的" not in left+right and left+right in phrase:return True
    return False


def requested(s,query):
    """Return a uniquely referenced existing image and an explicitly attempted interaction."""
    if not isinstance(query,str) or not (s.get("images") or s.get("本地幻象")):return None
    if re.search(r"如果.{0,12}(?:触碰|触摸)|假如|是否可以|要是.{0,8}触|(?:不|别|不要)(?:去)?(?:碰|触|摸)|只想问",query):return None
    m=TOUCH.search(query);mode="touch"
    if not m:m=INVESTIGATE.search(query);mode="investigate"
    if not m:return None
    nearby=s.get("本地幻象") or [v for v in s.get("images",{}).values() if v["place"]==s.get("scene_location","") and present(s,v)]
    clause=re.split(r"[，。！？；,;]",query[m.end():])[0]
    phrase=query[max(query.rfind("。",0,m.start())+1,m.start()-16):m.end()]+clause
    matches=[row for row in nearby if names_image(row,phrase)]
    if not matches and len(nearby)==1 and (IMAGE_SUBJECT.search(clause) or re.search(r"(?:对|朝向|朝|针对)(?:这个|那个)?(?:幻象|幻影|影像)",phrase)):
        matches=nearby
    if len(matches)!=1:return None
    participants={**s.get("party",{}),**s.get("enemies",{})}
    lead=re.split(r"[。！？；]",query[:m.start()])[-1][-45:]
    named=[]
    for key,c in participants.items():
        aliases={c.get("name","")}
        if len(c.get("name",""))>=3:aliases.add(c["name"][-2:])
        pos=max((lead.rfind(name) for name in aliases if len(name)>=2),default=-1)
        if pos>=0:named.append((pos,key))
    if re.search(r"我(?:亲自|自己|亲手|用|伸)?$",lead):actor="hero"
    else:actor=max(named)[1] if named else None
    return matches[0],mode,actor


def require_interaction(s,plan,query):
    ask=requested(s,query)
    if not ask:return
    ops=plan["ops"]
    row,mode,actor=ask
    if actor in s.get("enemies",{}) and (any(op.get("op")=="social_request" for op in ops) or not ops and
            re.search(r"拒绝|尚未同意|还没同意|没有答应|无法触及|够不到|不愿|先征询|尝试邀请|看不到|听不见",str(plan.get("guidance","")))):
        return
    matches=[op for op in ops if op.get("op")=="image_interact" and op.get("mode")==mode and op.get("illusion_id")==row["id"]]
    ok(any(actor is None or op.get("actor","hero")==actor for op in matches),
       f"本次实际尝试{row['name']}的互动，须提交 image_interact, mode={mode}, illusion_id={row['id']}"+(f", actor={actor}" if actor else "")+"；不要仅凭叙事变更观察者的认识。")


def check_scene(draft,s,ops,query=""):
    casts=[o for o in ops if o.get("op")=="cast" and o.get("spell") in SPELLS]
    acts=[o for o in ops if o.get("op")=="image_interact"]
    if not casts and not acts and not requested(s,query):return
    public=[draft.get("observations","")]+[m.get("text","") for m in draft.get("memories",[])
            if isinstance(m,dict) and m.get("audience")=="hero" and m.get("kind")!="secret"]
    rows=[r for r in s.get("images",{}).values() if r["place"]==s.get("scene_location","") and present(s,r)]
    for sentence in re.findall(r"[^。！？\n]+[。！？]?", "\n".join(str(t) for t in public)):
        if not sentence:continue
        hypothetical=re.search(r"如果|若是|假如|打算|准备|并没|尚未|没人|没有人|并未|还没|并不|尚不|未曾|只要|可以(?:用手|伸手)|将会|想要|似乎要",sentence)
        if not hypothetical and not any(op.get("mode")=="touch" for op in acts) and PERFORMED.search(sentence) and CROSSED.search(sentence) and (
                IMAGE_SUBJECT.search(sentence) or any(names_image(row,sentence) for row in rows)):
            raise ValueError("本轮只施放了幻象，尚未发生穿触、调查或识破；不要提前替任何观察者操作。")
        for c in s.get("enemies",{}).values():
            name=c.get("name","")
            if len(name)<2 or not any(alias in sentence for alias in {name,name[-2:]}):continue
            if KNOWN.search(sentence) and not hypothetical and not re.search(r"无法(?:判断|知道)|看不出|不知(?:道)?|未透露|不清楚|[？?]|(?:说|问|喊|叫|回答|低语)[道着]?[：:“「]",sentence):
                raise ValueError("公开叙述只能描写观察者外显的动作，不能说明NPC内心是否识破。")


def bind_rule_extensions(
    *, initiative_provider, rules_effects_provider,
):
    """Install domain providers during engine initialization."""
    global initiative, rules_effects
    initiative = initiative_provider
    rules_effects = rules_effects_provider
