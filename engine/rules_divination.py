"""Source-backed divinations. Public observations deliberately use only each spell's senses."""
from engine import checks
from engine import rules_exploration_magic
from functools import lru_cache
import math
import re

from books import library

MAGIC="侦测魔法"
GOOD="侦测善恶"
IDENTIFY="鉴定术"
REF={MAGIC:"phb:r231-1088",GOOD:"phb:r231-851",IDENTIFY:"phb:r252-541"}
SENSE={MAGIC,GOOD}
SPELLS=set(REF)
ID_RULE="dmg:r107-338"
CURSE_RULE="dmg:r107-1768"
SUMMARY={MAGIC:"自身专注十分钟；三十尺存在感知，动作观察可见灵光和有依据的学派。",GOOD:"自身专注十分钟；探知六类生物的位置及祝圣或亵渎的物件、区域。",IDENTIFY:"持续触及目标，核实物品属性、使用与同调要求、实存充能，或区分生物上正生效的法术。"}
SCHEMA="""侦测魔法、侦测善恶的 cast 只指定自身。之后 arcane_observe.actor 使用现存专注；侦测魔法 mode:aura 另用一个动作观察可见灵光，mode:sense 只感应存在；侦测善恶感测生物位置与有出处的祝圣/亵渎处。focus:{holder:角色位,name:物件} 可检视本人已持有的实物。鉴定术需 cast.touch_throughout:true 和 target:生物位，或 object:{name:实物名,holder:持有人位}，地面物件省略 holder。普通外观的真身须先有实物、独立来源和同场映射。arcane_clue 为主持记录本地模组/已建档事实，kind:item 必须有 name、实际 holder 或已存在的地面实物，identity_source=该魔法物品自己的 DMG 条目，source、quote 引用与当场实物对应的模组或旧线索。kind:object 可记录模组或既有线索所载现场实物和已量明的 point，kind:creation 还可依据原句登记 created_by 的真实创造法术；kind:mask 仅针对已经在目标上生效的涅斯图魔法灵光，按旧线索的选项给出 magical/school/type。kind:sanctity 需要 place、name、point 及含祝圣或亵渎的同地依据。登记线索不会发放物品。测距采用实际已登记的战线或场景绝对尺数；确有阻隔时 observation.path 用主体 ID 到 {visible:bool,barriers:[{material:石/普通金属/铅/木/泥, inches:厚度英寸}]} 的映射；铅只需一薄层，墙后可感知不代表可看见。不要把玩家猜测当作物品真身、阵营、已剩充能、学派或房间来源。无法核实来源时先说明缺少的具体事实。\n"""
TYPES={"异怪","异形","天界生物","天界","元素生物","元素","精类生物","精类","妖精","邪魔","不死生物","亡灵"}
DIVINE_KINDS={"天界":"天界生物","天族":"天界生物","天界生物":"天界生物","邪魔":"邪魔","不死":"不死生物","亡灵":"不死生物","不死生物":"不死生物"}
SCHEMA+="神圣感知用 feature.name=神圣感知 消耗动作及一次次数，持续期间 mode=sense 重查位置；按现场用 cover:{生物编号:total/half/three_quarters/none} 记录相对掩护。"
CLUE_FIELDS = SCHEMA[SCHEMA.index("arcane_clue"):SCHEMA.index("神圣感知用")]
CONTRACTS = {
    MAGIC: "侦测魔法用cast指定自身。arcane_observe.actor用现存专注，mode:aura或sense；检视持有物用focus:{holder,name}。" + CLUE_FIELDS,
    GOOD: "侦测善恶用cast指定自身。arcane_observe.actor用现存专注感测六类生物和祝圣/亵渎区域。" + CLUE_FIELDS,
    IDENTIFY: "鉴定术用cast.touch_throughout:true，生物填target，物件填object:{name,holder}，地面物件省略holder。普通外观需凭现场依据核实身份。" + CLUE_FIELDS,
}
SCHOOLS=("防护","咒法","预言","附魔","塑能","幻术","死灵","变化")
INTEREST=re.compile("侦测魔法|侦测善恶|鉴定术|鉴定物|观察灵光|观察魔法灵光|感应魔法|辨认灵光|检视灵光|祝圣|亵渎")


def ok(test,msg):
    if not test:raise ValueError(msg)


def finite(x):
    return type(x) in (int,float) and math.isfinite(x)


def scene_point(point):
    return finite(point) or (isinstance(point,(list,tuple)) and len(point)==3
            and all(finite(n) and abs(n)<=10000 for n in point))


def compact(s):
    return re.sub(r"\s+","",str(s))


def scene(s):return s.get("scene_location","")


def paladin_checkpoint(text,state,world):
    if "hero" not in state.get("party",{}):return None
    if "神圣感知" in text:
        match=re.fullmatch(r"(?:请)?(?:我(?:想|要)?|让主角)?(?:现在)?(继续|使用|发动|开启|用|启动)神圣感知(?:感应一下周围|感应周围|看看周围)?[。！!]*",text.strip())
        if not match:return None
        op={"op":"feature","name":"神圣感知","mode":"sense" if match[1]=="继续" else "activate"}
        sid,unit="phb:r84-343","次"
    elif "圣疗" in text:
        match=re.fullmatch(r"(?:请)?(?:我(?:想|要)?)?(?:现在)?(?:使用|用)圣疗(?:为|给)(自己|主角|同伴)(?:恢复|回复|治疗)([0-9]{1,3})点(?:生命值|生命|HP|血)?[。！!]*",text.strip(),re.I)
        if not match:return None
        op={"op":"feature","name":"圣疗","target":"companion" if match[1]=="同伴" else "hero","amount":int(match[2])}
        sid,unit="phb:r84-681","点"
    else:return None
    ref=library.read(sid)
    evidence=[{"id":ref["id"],"title":ref["title"],"quote":ref["text"][:260]}]
    ck={"state":state,"world":world,"sources":[ref],"evidence":evidence,"rolls":[],"outcomes":[],"plan":{},"recall":""}
    try:out=transactions.apply(state,[op],[ref],user_request=text)
    except ValueError as exc:return {**ck,"fixed_reply":str(exc)}
    pool=state["party"]["hero"]["resources"][op["name"]]
    return {**ck,"outcomes":out,"plan":{"ops":[op]},"fixed_reply":"\n".join(out)+f"\n{op['name']}剩余 {pool['remaining']}/{pool['max']} {unit}。"}


def where(s,k):
    c=rules_effects.all_units(s).get(k)
    if not c or c.get("banished") or c.get("status") in {"escaped","dead"}:return None
    if c.get("bond_id") and "presence" in c and c.get("location")!=scene(s):return None
    if c.get("travel_separated") and c.get("travel_location")!=scene(s):return None
    if k in s.get("enemies",{}) and c.get("location",scene(s))!=scene(s):return None
    combat=s.get("combat") or {}
    positions=combat.get("positions",{}) if combat.get("active") else s.get("scene_positions",{}).get(scene(s),{})
    together=not combat.get("active") and k in s.get("party",{}) and not c.get("travel_separated") and c.get("location") in (None,"",scene(s))
    return positions.get(k,0 if k=="hero" or together else None)


def heading(h):
    return re.match(r"[^A-Za-z]+",h["title"].rsplit(" · ",1)[-1]).group().strip()


@lru_cache(maxsize=1024)
def item_source(name,signature):
    # Only actual item headings from the DMG catalogue count as item identities.
    if not name:return None
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(library.DB)) as db:
        rows=db.execute("SELECT id FROM records WHERE kind='dmg' AND start BETWEEN 111 AND 170 AND title LIKE ?",("% · "+name+"%",)).fetchall()
    for (sid,) in rows:
        h=library.read(sid)
        if item_record(h) and heading(h)==name:return sid
    return None


def item_record(h):
    if not h or h.get("kind")!="dmg":return False
    lines=h["text"].splitlines()
    return bool(re.search("普通|珍稀|罕见|传说|神器|稀有",compact("".join(lines[2:5]))[:95]))


def properties(h):
    lines=h["text"].splitlines()
    # Curse and sentience blocks can include undisclosed triggered properties and lore.
    body=re.split(r"诅咒\s*(?:Curse|[。．.])|感知能力\s*Sentience|个性\s*Personality|诅咒\s*属性", "".join(lines[2:]),1,flags=re.I)[0]
    require_attunement=bool(re.search("需(?:要)?(?:与[^）(]{0,24})?同调|需调谐",body[:100]))
    sentences=[]
    for m in re.finditer(r"[^。！？]*[。！？]",body):
        raw=m[0]
        m2=re.search(r"(?:当你|当持握|持握|着装|穿戴|佩戴|穿着|使用一个动作|你(?:可以|能够|获得|具有|对|施展)|(?:这把|该)魔杖有|施展\s*\d+\s*环)",raw)
        if m2:
            line=raw[m2.start():].strip()
            if not re.search("诅咒|幕后|秘密|真正身份|曾经|来历|传说中|制造者|个性",line):
                sentences.append(line)
    cap=re.search(r"(?:有|具备)\s*(\d+)\s*(?:发|次|点|个)?充能",body)
    return require_attunement,sentences,int(cap[1]) if cap else None


def item_key(holder,name):return (holder or "地面")+"/"+name


def anchor(s,obj):
    ok(isinstance(obj,dict) and isinstance(obj.get("name"),str) and obj["name"].strip(),"需要实际可指认的物件。")
    name=obj["name"];owner=obj.get("holder")
    if owner:
        c=rules_effects.all_units(s).get(owner)
        ok(c and c.get("inventory",{}).get(name,0)>0,"该持有人没有这件实物。")
        return {"id":item_key(c["id"],name),"name":name,"owner":owner,"point":where(s,owner),"place":scene(s)}
    rows=[v for v in s.get("ground_items",[]) if v.get("item")==name and v.get("quantity",0)>0 and v.get("location")==scene(s)]
    if rows:
        ok(len(rows)==1,"同地有多件该物品，请先分清目标。")
        return {"id":item_key(scene(s),name),"name":name,"point":rows[0].get("position"),"place":scene(s)}
    existing=[v for v in s.get("light_objects",{}).values() if v["name"]==name and not v.get("holder") and v.get("place")==scene(s)]
    observed=s.get("arcane_objects",{}).get(item_key(scene(s),name))
    if observed:return dict(observed)
    ok(len(existing)==1,"需要此地已经登记的实物，或实际持有该物品的角色。")
    return {"id":item_key(scene(s),name),"name":name,"point":existing[0]["point"],"place":scene(s)}


def fact_proof(op,sources,ctx):
    sid=op.get("source");quote=op.get("quote")
    ok(isinstance(sid,str) and isinstance(quote,str) and len(compact(quote))>=5,"线索须有已建档或本地战役的原句。")
    rows=[s for s in sources if s.get("kind")=="campaign"]+list((ctx or {}).get("arcane_facts",[]))
    hit=next((s for s in rows if s.get("id")==sid and compact(quote) in compact(s.get("text",""))),None)
    ok(hit,"找不到对应的已有线索原句。")
    ok(not re.search("据说|听说|声称|猜测|谎称|传闻|误以为|并非|不是",quote),"传闻和否定叙述不能作为鉴定对象真身的证据。")
    return quote,hit


def mask_token(s,subject,name):
    tokens=[]
    c={**s["party"],**s.get("enemies",{})}.get(subject,{})
    for fx in c.get("effects",[]):
        if "涅斯图魔法灵光" in {fx.get("name"),fx.get("source")} and fx.get("until",float("inf"))>s["minutes"]:
            tokens.append(str((fx.get("caster_id"),fx.get("until"))))
    for tag,b in s.get("book_bindings",{}).items():
        if b.get("name")=="涅斯图魔法灵光" and b.get("subject") in {subject,name} and (b.get("until") is None or b["until"]>s["minutes"]):
            tokens.append(str((tag,b.get("start"),b.get("until"))))
    return sorted(tokens)


def register(s,op,sources,ctx):
    quote,row=fact_proof(op,sources,ctx)
    kind=op.get("kind");name=op.get("name")
    ok(isinstance(name,str) and name and name in quote,"原句须包含可指认的物件或地点。")
    if kind=="mask":
        subject=op.get("target") or anchor(s,op)["id"]
        target=targets(s).get(subject)
        ok(target and name==target["name"] and "涅斯图魔法灵光" in target["spells"],"需要该具体对象上已经生效的涅斯图魔法灵光。")
        disguise={}
        if "type" in op:
            category=op["type"]
            ok(isinstance(category,str) and category in quote and re.search(r"伪装|显示|视为",quote),"需要当时选定的伪装类别。")
            disguise["type"]=category
        if "magical" in op:
            flag=op["magical"];ok(type(flag) is bool and ("非魔法" in quote if not flag else bool(re.search("显.{0,5}魔法|魔法灵光",quote))),"请核对所设置的虚假灵光。")
            disguise["magical"]=flag
        if "school" in op:
            school_name=op["school"];ok(school_name in SCHOOLS and school_name in quote,"需有选定学派的原句。")
            disguise.update(school=school_name,magical=True)
        ok(disguise,"需要指定原先实际设置的伪装效果。")
        s.setdefault("arcane_masks",{})[subject]={**disguise,"token":mask_token(s,subject,name)}
        return
    if kind in {"object","item","creation"} and not op.get("holder") and "place" in op:
        ok(op["place"]==scene(s) and scene(s) and scene(s) in row.get("title","")+quote,"请先核对该实物所在的当前地点。")
        point=op.get("point")
        ok(point is None or scene_point(point),"请明确场景位置，未测距时可以留空。")
        ident=item_key(scene(s),name)
        objects=s.setdefault("arcane_objects",{})
        previous=objects.get(ident,{})
        objects[ident]={"id":ident,"name":name,"point":point if point is not None else previous.get("point"),"place":scene(s),
                        "visible":op.get("visible",previous.get("visible")) is True,"evidence":op["source"],"quote":quote}
        if kind=="object":return
    if kind=="creation":
        from books.catalog import spell_details
        obj=anchor(s,op);spell=op.get("created_by")
        ok(spell in spell_details() and spell in quote and re.search("创造|造出|造物|创造出|所造",quote),"需有实际物件及明确记载它由该法术创造的原句。")
        entry=s.setdefault("arcane_items",{}).setdefault(obj["id"],{})
        ok(entry.get("created_by",spell)==spell,"此实物已有不同的创造来源。")
        entry.update(created_by=spell,creation_source=op["source"])
        return
    if kind=="item":
        obj=anchor(s,op);h=library.read(str(op.get("identity_source","")))
        ok(item_record(h) and heading(h) in quote,"需用物件自身的城主指南条目，原句要能确认该实物的真实种类。")
        canonical=heading(h)
        ok(item_source(canonical,library._ready)==h["id"],"需要 DMG 中此物品的完整独立条目。")
        identified=canonical==name or re.search(re.escape(name)+r"[^。！？；]{0,22}(?:是|为|即|叫作|名叫|名为)[^。！？；]{0,6}"+re.escape(canonical),quote)
        ok(identified or re.search(re.escape(canonical)+r"[^。！？；]{0,14}(?:外观|形如|伪装成|看起来像)[^。！？；]{0,8}"+re.escape(name),quote),"引用中没有把可见实物与这个真身对应起来。")
        if op.get("holder"):ok(s["party"].get(op["holder"],{}).get("inventory",{}).get(name)==1,"多件同名物品须先区分具体实物。")
        cap=properties(h)[2]
        charges=op.get("remaining")
        if charges is not None:
            ok(type(charges) is int and cap is not None and 0<=charges<=cap and
               re.search(fr"(?:现有|剩余|还剩|剩下|余下)\s*{charges}\s*(?:发|次|点)?充能",quote),"需核实这个实物实际剩余的充能。")
        facts=s.setdefault("arcane_items",{});previous=facts.get(obj["id"])
        ok(not previous or previous.get("source",h["id"])==h["id"],"此实物已经绑定另一条来源。")
        facts[obj["id"]]={**(previous or {}),"source":h["id"],"evidence":op["source"],"quote":quote,**({"remaining":charges} if charges is not None else {})}
        return
    ok(kind=="sanctity" and op.get("place")==scene(s) and scene(s) and scene(s) in row.get("title","")+quote,"请先核实当前地点和被祝圣或亵渎的对象。")
    kind=op.get("sanctity");point=op.get("point")
    ok(kind in {"祝圣","祝福","亵渎"} and scene_point(point) and
       any(name in sentence and kind in sentence for sentence in re.split(r"[。！？；\n]",quote)),
       "须有同一句原文指明该对象受到祝圣或亵渎，并给出实际位置。")
    s.setdefault("arcane_places",{})[item_key(scene(s),name)]={"name":name,"place":scene(s),"point":point,"sanctity":kind,"evidence":op["source"]}


def school(spell):
    from books.catalog import spell_details
    text=spell_details().get(spell,{}).get("school","")
    return next((k for k in SCHOOLS if k in text),None)


def live_spells(s,c):
    from books.catalog import spell_details
    names=set()
    for effect in c.get("effects",[]):
        if "suspended_left" in effect or effect.get("until",float("inf"))<=s["minutes"]:continue
        source=effect.get("source",effect.get("name"))
        if source in spell_details():names.add(source)
        elif effect.get("name") in spell_details():names.add(effect["name"])
    if c.get("concentration") in SENSE and c.get("concentration_until",0)>s["minutes"]:names.add(c["concentration"])
    if any(v.get("kind")=="变形术" for v in c.get("form_state",{}).get("layers",[])):names.add("变形术")
    return names


def current(s,key):
    c=s["party"][key];spell=c.get("concentration")
    return spell if spell in SENSE and c.get("concentration_until",0)>s["minutes"] else None


def paths(op):
    rows=op.get("path",{})
    ok(isinstance(rows,dict),"阻隔路径须按目标编号记录。")
    for k,p in rows.items():
        ok(isinstance(k,str) and isinstance(p,dict) and type(p.get("visible",True)) is bool,"视线须明确说明。")
        barriers=p.get("barriers",[])
        ok(isinstance(barriers,list),"请列出实际阻隔层。")
        for b in barriers:
            ok(isinstance(b,dict) and b.get("material") in {"石","普通金属","金属","铅","木","泥","土","其他"} and finite(b.get("inches")) and b["inches"]>=0,"障碍须给出材质和实际厚度（英寸）。")
    return rows


def geometry(path):
    limits={"石":12,"普通金属":1,"金属":1,"木":36,"泥":36,"土":36}
    sums={}
    for b in path.get("barriers",[]):
        mat=b["material"];n=b["inches"]
        if mat=="铅" and n>0:return False,False
        sums[mat]=sums.get(mat,0)+n
    if any(sums.get(m,0)>=threshold for m,threshold in limits.items()):return False,False
    visible=path.get("visible",True) and not any(b["inches"]>0 and b["material"]!="其他" for b in path.get("barriers",[]))
    return True,visible

def targets(s):
    library.prepare()
    sig=library._ready
    result={}
    def place(obj):
        row=result.setdefault(obj["id"],{"magic":False,"schools":set(),"spells":set(),**obj})
        return row
    for k,c in rules_effects.all_units(s).items():
        if c.get("status") in {"escaped","dead"} or k in s.get("enemies",{}) and c.get("location",scene(s))!=scene(s):continue
        if c.get("travel_separated") and c.get("travel_location")!=scene(s):continue
        names=live_spells(s,c)
        for b in s.get("book_bindings",{}).values():
            if b.get("subject")==k and b.get("concentration_spell") and (b.get("until") is None or b["until"]>s["minutes"]):
                names.add(b["concentration_spell"])
        creature=rules_spell_hits.current_creature_type(c)
        row=place({"id":k,"name":c["name"],"point":where(s,k),"place":scene(s),"visible":"隐形" not in rules_conditions.all_names(c) and not rules_effects.effect_names(c)&{"隐形术","高等隐形术"},"type":creature})
        row.update(spells=names,schools={school(n) for n in names if school(n)},magic=bool(names))
        for name,qty in c.get("inventory",{}).items():
            if qty<=0:continue
            ident=item_key(c["id"],name);fact=s.get("arcane_items",{}).get(ident,{})
            sid=fact.get("source") or item_source(name,sig)
            obj=place({"id":ident,"name":name,"owner":k,"place":scene(s),"point":where(s,k),
                       "visible":name in c.get("hands",{}).values() or name==c.get("armor") or name in c.get("worn_magic",{})})
            obj.update(magic=bool(sid),identity=sid)
    for ground in s.get("ground_items",[]):
        if ground.get("location")!=scene(s) or ground.get("quantity",0)<=0:continue
        name=ground["item"];ident=item_key(scene(s),name)
        sid=s.get("arcane_items",{}).get(ident,{}).get("source") or item_source(name,sig)
        place({"id":ident,"name":name,"place":scene(s),"point":ground.get("position"),"visible":True}).update(identity=sid,magic=bool(sid))
    for ident,obj in s.get("arcane_objects",{}).items():
        if obj["place"]!=scene(s):continue
        sid=s.get("arcane_items",{}).get(ident,{}).get("source") or item_source(obj["name"],sig)
        place(dict(obj)).update(identity=sid,magic=bool(sid))
    for src in s.get("light_sources",[]):
        if src.get("until",0)<=s["minutes"]:continue
        loc,point=rules_exploration_magic.anchor_position(s,src)
        if loc!=scene(s):continue
        obj=s.get("light_objects",{}).get(src.get("object_id"),{})
        holder=obj.get("holder")
        key=s["party"].get(holder,{}).get("id",holder) if holder else loc
        name=obj.get("name") or "该处法术区域"
        row=place({"id":item_key(key,name),"name":name,"place":loc,"point":point,"visible":bool(obj and not obj.get("covered"))})
        row["magic"]=True;row["spells"].add(src["name"]);row["schools"].add(school(src["name"]))
    for k,site in s.get("arcane_places",{}).items():
        if site["place"]==scene(s):place({"id":k,**site,"visible":True})
    for image in s.get("images",{}).values():
        if image["place"]==scene(s) and rules_images.present(s,image):
            # The visible image is not a creature or object bearing an aura.
            place({"id":image["id"],"name":image["name"],"point":image["point"],"place":image["place"],"visible":False}).update(magic=True,spells={image["spell"]},schools={"幻术"})
    for b in s.get("book_bindings",{}).values():
        if b.get("until") is not None and b["until"]<=s["minutes"]:continue
        spell=b.get("concentration_spell") or b.get("name")
        if not school(spell):continue
        for row in result.values():
            if b.get("subject") not in {row["id"],row["name"]} or b.get("place")!=scene(s):continue
            row["magic"]=True;row["spells"].add(spell);row["schools"].add(school(spell))
    return result


def read(s,key,spell,mode,op):
    divine=spell=="神圣感知"
    radius=60 if divine else 30
    rows=targets(s);here=where(s,key);seen=[]
    ok(here is not None,"需先在现场确认施法者的位置。")
    specified=paths(op);focus=anchor(s,op["focus"]) if op.get("focus") else None
    pending=False;magic=False;vision=rules_conditions.all_names(s["party"][key])
    travel=s.setdefault("arcane_paths",{}).setdefault(scene(s)+"/"+s["party"][key]["id"],{})
    covers=op.get("cover",{}) if divine else {}
    ok(isinstance(covers,dict) and all(k in rows and v in ("total","half","three_quarters","none") for k,v in covers.items()),"掩护须标明现场对象及掩护程度。")
    for label in specified:
        ok(label in rows or sum(v["name"]==label for v in rows.values())==1,"阻隔必须对应已存在的唯一物件或生物。")
    for ident,row in rows.items():
        pos=row.get("point")
        path=specified.get(ident,specified.get(row["name"]))
        if path is not None:travel[ident]={"origin":here,"point":pos,"path":path}
        if ident in covers:
            old=travel.get(ident,{})
            if old.get("origin")!=here or old.get("point")!=pos:old={}
            travel[ident]={**old,"origin":here,"point":pos,"cover":covers[ident]}
        if not divine and "心灵屏障" in row["spells"]:continue
        if "涅斯图魔法灵光" in row["spells"]:
            mask=s.get("arcane_masks",{}).get(ident)
            if not mask or mask.get("token")!=mask_token(s,ident,row["name"]):
                if pos is None or rules_exploration_magic.separation(pos,here)<=radius:pending=True
                continue
            if "type" in mask:row["type"]=mask["type"]
            if "magical" in mask:row.update(magic=mask["magical"],schools={mask.get("school")} if mask.get("school") else set())
        relevant=row["magic"] if spell==MAGIC else row.get("type") in (DIVINE_KINDS if divine else TYPES) or row.get("sanctity")
        if not relevant:continue
        if pos is None:pending=True;continue
        dist=rules_exploration_magic.separation(pos,here)
        if dist>radius:continue
        old=travel.get(ident,{})
        if old and (old["origin"]!=here or old["point"]!=pos):pending=True;continue
        p=old.get("path",{})
        penetrates,clear=geometry(p)
        if divine:
            if not row.get("sanctity"):
                unit=rules_effects.all_units(s).get(ident,{})
                if old.get("cover")=="total" or unit.get("unknown_barrier") or any(w["inches"]>0 for w in p.get("barriers",[])):continue
        elif not penetrates:continue
        if spell==GOOD or divine:
            if dist==0:where_text="脚下"
            elif finite(pos) and finite(here):where_text=f"{'战线正向' if pos>here else '战线反向'} {dist:g} 尺"
            else:
                x,y,z=rules_exploration_magic.coords(pos)
                where_text=f"距你 {dist:g} 尺的坐标（{x:g}，{y:g}，{z:g}）"
            seen.append(where_text+"有"+(row["sanctity"]+"的物件或场所" if row.get("sanctity") else DIVINE_KINDS[row["type"]] if divine else "该法术可感知的生物"))
            continue
        if ident==key and row["spells"]=={MAGIC}:continue
        magic=True
        if mode=="sense":continue
        visible=row.get("visible",False)
        if focus and focus["id"]==ident and focus.get("owner")==key:visible=True
        if not clear or not visible or "目盲" in vision or rules_exploration_magic.dark_line(s,key,point=pos):continue
        schools="、".join(sorted(v for v in row["schools"] if v))
        seen.append(row["name"]+"周围有微弱灵光"+(f"（{schools}学派）" if schools else "（现有来源未记载学派）"))
    if spell==MAGIC and mode=="sense":seen=["感知范围内存在其他魔法。" if magic else "已核实范围内未感到其他魔法。"]
    if not seen:seen=["目前没有可辨认的灵光。" if spell==MAGIC else "已核实范围内没有感应到符合条件的存在。"]
    if pending:seen.append("仍有现场条件待主持核实。")
    return "；".join(x.rstrip("。") for x in seen)+"。"


def note(s,key,spell,mode,message,out):
    c=s["party"][key]
    rec={"spell":spell,"mode":mode,"actor":c["id"],"location":scene(s),"at":s["minutes"],"source":REF[spell],"text":message}
    s.setdefault("arcane_history",[]).append(rec)
    if len(s["arcane_history"])>200:s["arcane_history"]=s["arcane_history"][-200:]
    out.append(f"{c['name']} · {spell}：{message}")
    return rec


def observe(s,op,out):
    key=op.get("actor","hero");c=checks.actor(s,key)
    spell=current(s,key);ok(spell,"当前没有仍在专注的侦测法术。")
    mode=op.get("mode","sense")
    ok(mode=="sense" or mode=="aura" and spell==MAGIC,"观察可见灵光需要侦测魔法。")
    if mode=="aura":
        ok(c.get("status")=="alive" and not rules_conditions.all_names(c)&rules_conditions.INCAPACITATED,"无法执行观察动作。")
        initiative.spend(s,key,"action")
        if not s.get("combat",{}).get("active"):initiative.clock(s,.1)
        ok(current(s,key)==spell,"观察时侦测已经到期。")
    message=read(s,key,spell,mode,op)
    note(s,key,spell,mode,message,out)


def identify(s,op,key,out):
    ok(op.get("touch_throughout") is True,"鉴定术需要在整个施法过程中持续触及该目标。")
    target=op.get("target")
    ok(not op.get("targets") and bool(target)!=bool(op.get("object")),"鉴定需要一个实际生物或物件。")
    if target:
        c=checks.actor(s,target);p=where(s,target);a=where(s,rules_familiar.origin(key,op))
        ok(target==key or p is not None and a is not None and rules_exploration_magic.separation(a,p)<=5,"请先确认待鉴定生物在持续触及距离内。")
        touch_path(s,rules_familiar.origin(key,op),target,c["name"],op)
        spells=live_spells(s,c)
        spells.update(targets(s).get(target,{}).get("spells",set()))
        for b in s.get("book_bindings",{}).values():
            if b.get("subject")==target and b.get("concentration_spell"):spells.add(b["concentration_spell"])
        result="本次没有得到可辨认的鉴定结果。" if spells&{"回避侦测","心灵屏障"} else c["name"]+("正受以下已核实法术影响："+"、".join(sorted(spells)) if spells else "身上未检出正在生效的已登记法术")+"。"
    else:
        obj=anchor(s,op["object"]);name=obj["name"];owner=obj.get("owner")
        p=obj["point"];a=where(s,rules_familiar.origin(key,op))
        ok(owner==key or p is not None and a is not None and rules_exploration_magic.separation(a,p)<=5,"需确认该物件在持续触及距离内。")
        touch_path(s,rules_familiar.origin(key,op),obj["id"],name,op)
        row=targets(s).get(obj["id"],{});fact=s.get("arcane_items",{}).get(obj["id"],{})
        if row.get("spells",set())&{"回避侦测","心灵屏障"}:
            note(s,key,IDENTIFY,"identify","本次没有得到可辨认的物件鉴定结果。",out);return
        sid=fact.get("source") or row.get("identity")
        result=[]
        if sid:
            h=library.read(sid);attune,lines,cap=properties(h)
            ok(lines,"需要条目中可公开核实的具体使用属性，或此物件的特殊鉴定条文。")
            result.extend(lines);result.append("这件物品"+("需要同调。" if attune else "无同调要求。"))
            if cap:
                remaining=(s["party"].get(owner,{}).get("item_charges",{}).get(name,{}) or {}).get("remaining",fact.get("remaining"))
                ok(type(remaining) is int and 0<=remaining<=cap,"该实物的剩余充能需要当前账本或此前有依据的记录；充能上限不足以确定现值。")
                result.append(f"目前剩余 {remaining} 发充能。")
        spells=row.get("spells",set())
        if spells:result.append("正影响该物件的法术为"+"、".join(sorted(spells))+"。")
        created=fact.get("created_by")
        if created:result.append("创造它的法术是"+created+"。")
        if not result:
            ok(library.item(name),"已找到这个实物，仍需要能说明其性质或来源的具体条目。")
            result.append("未检出已登记的附魔或生效法术。")
        result=name+"："+ "".join(result)
    note(s,key,IDENTIFY,"identify",result,out)


def touch_path(s,key,ident,name,op):
    stored=s.get("arcane_paths",{}).get(scene(s)+"/"+checks.actor(s,key)["id"],{}).get(ident,{}).get("path",{})
    proposed=paths(op)
    p=stored if rules_familiar.own(s,key) and stored.get("barriers") else proposed.get(ident,proposed.get(name,stored))
    ok(not any(b["inches"]>0 for b in p.get("barriers",[])),"两者之间仍有实体阻隔，不能持续触及。")


def cast(s,op,out,key,spell):
    if spell==IDENTIFY:return identify(s,op,key,out)
    ok(op.get("target") in (None,key) and not op.get("targets") and not op.get("object"),"侦测法术只以自身为目标。")
    note(s,key,spell,"sense",read(s,key,spell,"sense",op),out)


def context(s):
    return [{"角色":c["name"],"法术":current(s,k),"到期分钟":c["concentration_until"]} for k,c in s["party"].items() if current(s,k)]


def refresh(s,out):
    prune(s)
    for key,c in s["party"].items():
        spell=current(s,key)
        if not spell or where(s,key) is None:continue
        previous=next((v for v in reversed(s.get("arcane_history",[])) if v["actor"]==c["id"] and v["spell"]==spell and v["mode"]=="sense"),None)
        reading=read(s,key,spell,"sense",{})
        if not previous or previous["location"]!=scene(s) or previous["text"]!=reading:note(s,key,spell,"sense",reading,out)


def prune(s):
    # An item alias must not be inherited by a newly purchased item of the same name.
    for ident in list(s.get("arcane_items",{})):
        for c in [*s["party"].values(),*s.get("fallen",[])]:
            prefix=c["id"]+"/"
            if ident.startswith(prefix) and not c["inventory"].get(ident[len(prefix):],0):
                del s["arcane_items"][ident];break


def transfer(s,source,dest,name):
    facts=s.get("arcane_items",{})
    old=item_key(source,name)
    if old in facts:facts[item_key(dest,name)]=facts.pop(old)

def normalize(s,op,key,spell):
    if spell!=IDENTIFY or op.get("object"):return op
    name=op.get("scene_subject") or op.get("target")
    if not isinstance(name,str) or name in {**s["party"],**s.get("enemies",{})}:return op
    obj={"name":name}
    if s["party"][key]["inventory"].get(name,0)>0:obj["holder"]=key
    return {**op,"target":None,"object":obj}


def chosen_identify_materials(text):
    match=re.match(r"^我只用(?:背包里的)?「([^」]+)」和([^，。；;]+)[，。；;]",text.strip())
    if match:return [match[1],match[2].strip("「」")]


def identify_material(c,item,selected,focus):
    inventory=c["inventory"]
    if selected is not None:
        ok(isinstance(selected,list) and all(isinstance(n,str) and inventory.get(n,0)>0 for n in selected),
           "鉴定术的材料清单须列出实际持有的物品。")
    names=set(selected) if selected is not None else {n for n,q in inventory.items() if q>0}
    def pearl(n):
        return "珍珠" in n and any(float(x.replace(",",""))>=100 for x in re.findall(
            r"(\d[\d,]*(?:\.\d+)?)\s*(?:gp|金币|金)",n,re.I))
    def feather(n):return ("猫头鹰" in n and "羽" in n) or n in focus or n=="材料包"
    if item is not None:
        if isinstance(item,str) and item in names and "珍珠" in item and not pearl(item):
            raise ValueError(f"所选「{item}」不满足鉴定术对珍珠价值的要求（至少100金币）。")
        ok(isinstance(item,str) and item in names and (pearl(item) or feather(item)),
           "所选材料须为至少100金币的珍珠、猫头鹰羽毛、材料包或适用法器。")
    ok(any(pearl(n) for n in names),"鉴定术需要实际持有至少100金币的珍珠。")
    ok(any(feather(n) for n in names),"鉴定术需要猫头鹰羽毛，或能替代无价材料的材料包/适用法器。")


def guard_plan(ops,request):
    if not any(o.get("op") in {"arcane_observe","arcane_clue"} or o.get("op")=="cast" and o.get("spell") in SPELLS for o in ops if isinstance(o,dict)):return
    for o in ops:
        if o.get("op")=="item" and isinstance(o.get("quantity"),int) and o["quantity"]>0:
            raise ValueError("侦察和鉴定只检查实际存在的目标，取得实物须先有独立的拾取、交易或领取记录。")
        if o.get("op")=="attune" and not re.search("同调|调谐",request):
            raise ValueError("鉴定只说明物件是否需要同调，实际同调须另有玩家决定。")


def journal(question,state):
    if not re.fullmatch(r"(?:请)?(?:查看|看看|回顾)(?:我|同伴|主角)?的?(?:侦察|灵光|鉴定)(?:法术)?(?:记录|结果)[。！?？]?",question):return None
    c=state["party"].get("companion" if "同伴" in question else "hero",{})
    rows=[v for v in state.get("arcane_history",[]) if v["actor"]==c.get("id") and ("鉴定" not in question or v["spell"]==IDENTIFY)]
    return "\n".join(f"第 {v['at']:g} 分钟 · {v['location']} · {v['spell']}：{v['text']}" for v in rows[-8:]) or "该角色尚未留下对应的侦察记录。"


def bind_rule_extensions(
    *, initiative_provider, rules_conditions_provider, rules_effects_provider,
    rules_familiar_provider, rules_images_provider, rules_spell_hits_provider,
    transactions_provider,
):
    """Install domain providers during engine initialization."""
    global initiative, rules_conditions, rules_effects, rules_familiar, rules_images
    global rules_spell_hits, transactions
    initiative = initiative_provider
    rules_conditions = rules_conditions_provider
    rules_effects = rules_effects_provider
    rules_familiar = rules_familiar_provider
    rules_images = rules_images_provider
    rules_spell_hits = rules_spell_hits_provider
    transactions = transactions_provider
