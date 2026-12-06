"""Wilderness foraging, finite supplies, daily intake and deprivation (PHB 185, DMG 84)."""
from engine import checks
from engine import rules_conditions
import re
from fractions import Fraction
from functools import lru_cache

from books import library
from engine import rules_travel as travel

FORAGE="dmg:r84-808"
YIELD="dmg:r84-902"
NEEDS="dmg:r84-1176"
HOT="dmg:r84-1085"
DIET="phb:r185-116"
FOOD="phb:r185-194"
WATER="phb:r185-337"
CAPACITY="phb:r153-942"
WANDERER="phb:r136-1554"
FOOD_ITEM="野外食物（每份1/8磅）"
RATION_PART="剩余口粮（每份1/8日份）"
REQUEST=re.compile(r"觅食|采集.{0,5}(浆果|食物|饮水)|寻找水源|找水|补给|口粮|分食|饮水|喝水|水袋|饥饿|口渴|断水|缺水|缺粮|食水|饥渴|漂泊者|一日份|加仑|(?:吃|喝|分|装满).{0,9}(?:水|食物|浆果|口粮)")
SCHEMA="""沿途觅食用 travel.forage:{actors:["hero"],abundance:"充分/有限/稀少/无",quote:"本地模组或此前公开场景描述可采食资源和饮水状况的原句"}。必须正常或慢速，每人选择一项分工，一次实际行进才结算一次。成功所得留在该地点，食物用磅、水用加仑。provisions 的 mode 为 begin（开始逐日记录，hot 是已知是否炎热）、climate（指明某日天气，day 从0计算，适于补充待结算日）、collect（采集到背包）、consume（实际分食喝水）、end（在完整记录后结束野外计量）。actor为实际携带或吃喝者。collect 从现场已发现库存取 food_lb 和 water_gal，装水必须填已拥有的 container 名称。consume 用 food=口粮/野外食物/现场、water=实际盛水容器/现场；可以 food_from/water_from 指明同地其他持有人。水=水源或collect.spring:true须带 source_quote，原先已见证当前位置有可直接饮用的水源。漂泊者可传 forage.wanderer:{hero:['hero','companion']}，需要土地能供应食水、已确定天气和有特性的觅食者，所得仍须实际分配。沿途觅食开始逐日记录；其余情况下玩家明确进入缺粮、追踪食水的情境时用 begin。不足整日可继续实际进食饮水；当日已结束、份额介于原书档位时，provisions.mode=assess，day为待决日，food_grade=空腹/半份/全份 或 water_grade=半份/全份，仅能选实际份额两侧相邻档位；ruling 写明 DM 的本桌判法，玩家可在日志复核。天气不明时先保留待判，禁止事后把新吃的份额算到昨日。长休已有足够当日饮食直接休息；附带 meals 也沿用 consume，可给 food_lb、water_gal 和具体容器。用量均为实际取得的数量；单有水袋不代表装满。
"""


def references(text,state=None):
    climate=any(c.get("nutrition",{}).get("active") for c in (state or {}).get("party",{}).values()) and re.search("炎热|热天|凉爽|气候|天气|分量|饮食",text)
    if not REQUEST.search(text) and not climate:return []
    return [library.read(sid) for sid in (FORAGE,YIELD,NEEDS,HOT,DIET,FOOD,WATER,CAPACITY,WANDERER)]


def needed_source(op):
    if op.get("mode")=="collect":return CAPACITY if op.get("water_gal") else YIELD
    if op.get("mode") in {"begin","climate","end"}:return HOT
    return FOOD if op.get("food_lb") or op.get("food_grade") else WATER


@lru_cache
def tables(signature):
    pounds={};caps={};dcs={}
    for size,f,w in re.findall(r"(微型|小型|中型|大型|巨型|超巨型)\s+([\d/]+) 磅\s+([\d/]+) 加仑",library.read(NEEDS)["text"]):
        pounds[size]=(int(Fraction(f)*8),int(Fraction(w)*128))
    for term,dc in re.findall(r"(充分来源|有限来源|能找到但非常稀少的来源)\s+(\d+)",library.read(YIELD)["text"]):
        dcs["稀少" if "稀少" in term else term[:2]]=int(dc)
    for line in library.read(CAPACITY)["text"].splitlines():
        m=re.search(r"([\d½]+) (加仑|品脱|盎司)液体",line)
        if m:
            n=m[1].replace("½",".5")
            for k in re.findall(r"[\u4e00-\u9fff]+",line[:m.start()]):
                k=k.removeprefix("或")
                if k:caps[k]=int(Fraction(n)*{"加仑":128,"品脱":16,"盎司":1}[m[2]])
    caps["玻璃瓶"]=caps["瓶子"]
    if len(pounds)!=6 or len(dcs)!=3 or caps.get("水袋")!=64:raise ValueError("本地饮食或容量表不完整。")
    return pounds,caps,dcs


def require(condition,msg):
    if not condition:raise ValueError(msg)


def units(value,scale,label):
    try:n=Fraction(str(value))*scale
    except (ValueError,TypeError,ZeroDivisionError):raise ValueError(label+"必须给出实际用量。") from None
    require(n.denominator==1 and 0<=n<=1000000,label+f"须按1/{scale}单位给出非负数量。")
    return int(n)


def ledger(c,now):
    return c.setdefault("nutrition",{"start":now,"next":0,"days":{},"hunger":0,"locked":0})


def index(nut,now):
    return max(0,int((now-nut["start"])//1440))


def day(nut,i):
    return nut["days"].setdefault(str(i),{"food":0,"water":0,"hot":None})


def need(c):
    size=c.get("size")
    require(size in tables(library._ready)[0],"请先明确角色实际体型，再确定每日饮食。")
    return tables(library._ready)[0][size]


def nourished(c,row,now=None):
    f,w=need(c)
    # Enough even on a hot day needs no weather assumption.
    n=c.get("nutrition",{})
    magical=(now is not None and now<n.get("goodberry_until",-1) and n["days"].get(str(index(n,now))) is row)
    enough_food=row["food"]>=f or row.get("food_grade")=="全份" or "goodberry_food_at" in row or magical
    enough_water=row["water"]>=w*(1 if row["hot"] is False else 2) or row.get("water_grade")=="全份"
    return enough_food and enough_water


def unlock(c,row,now):
    nut=c["nutrition"]
    if nourished(c,row,now) and "fed_at" not in row:
        row["fed_at"]=row.get("last_intake",now)
        nut["last_fed"]=max(nut.get("last_fed",-1),row["fed_at"])
        nut["locked"]=0


def service(state,out):
    for key,c in state["party"].items():
        n=c.get("nutrition")
        if not n or not n.get("active") or c.get("status")=="dead":continue
        end=index(n,state["minutes"])
        while n["next"]<end and c.get("status")!="dead":
            i=n["next"];row=day(n,i);f,w=need(c)
            if row["hot"] is None and w/2<=row["water"]<w*2:
                if not row.get("weather_pending"):
                    row["weather_pending"]=True
                    checks.record(state,out,f"{c['name']}第{i+1}日的饮水判定等待 DM 确认当日是否炎热。",[],source=DIET)
                break
            limit=w*(2 if row["hot"] else 1)
            partial_food=0<row["food"]<f and row["food"]!=f/2 and "goodberry_food_at" not in row
            partial_water=limit/2<row["water"]<limit
            if partial_food and not row.get("food_grade") or partial_water and not row.get("water_grade"):
                if not row.get("portion_pending"):
                    row["portion_pending"]=True
                    checks.record(state,out,f"{c['name']}第{i+1}日的实际饮食介于原书份额档位之间，请 DM 确认折算后再结算。",[],source=DIET)
                break
            prior=rules_conditions.fatigue(c)
            before=n["hunger"]
            food_grade=row.get("food_grade") if partial_food else None
            n["hunger"]=0 if row["food"]>=f or food_grade=="全份" or "goodberry_food_at" in row else before+(.5 if row["food"]==f/2 or food_grade=="半份" else 1)
            grace=max(1,3+checks.mod(c,"con"))
            # Count completed added days beyond the allowance, including paired half rations.
            starving=max(0,int(n["hunger"]-grace))-max(0,int(before-grace)) if n["hunger"] else 0
            thirsty=row["water"]<limit/2
            if row["water"]==limit/2 or partial_water and row.get("water_grade")=="半份":
                bonus=checks.mod(c,"con")+checks.proficiency(c)*int("con" in c.get("saves",[]))
                passed,_=checks.d20(state,out,c["name"]+" 半量饮水体质豁免",bonus,15,actor_key=key,save_ability="con")
                thirsty=not passed
            levels=max(0,starving)+(2 if prior else 1)*int(thirsty)
            if levels:
                rules_conditions.change_fatigue(state,key,levels,out)
                n["locked"]=min(rules_conditions.fatigue(c),n["locked"]+levels)
            row.update(closed=True,levels=levels)
            n["next"]+=1
            checks.record(state,out,f"{c['name']}第{i+1}日饮食已结算：食物 {row['food']/8:g} 磅，水 {row['water']/128:g} 加仑，饥饿累计 {n['hunger']:g} 日，力竭增加 {levels} 级。",[],source=DIET)
            # A late climate ruling settles past days chronologically; adequate intake on a later date can release this lock.
            if any(v.get("fed_at",-1)>=n["start"]+(i+1)*1440 for v in n["days"].values()):n["locked"]=0


def clamp_water(c):
    containers=c.get("water_containers")
    if not containers:return
    caps=tables(library._ready)[1]
    for name,amount in list(containers.items()):
        left=min(amount,caps.get(name,0)*c["inventory"].get(name,0))
        if left:containers[name]=left
        else:del containers[name]


def local_evidence(quote,sources,ctx,location):
    require(isinstance(quote,str) and len(quote.strip())>=4,"需要已查到的模组原句或此前在现场见证的描述。")
    clean=lambda s:re.sub(r"\s+","",s)
    for row in [*(s for s in sources if s.get("kind")=="campaign"),*(ctx or {}).get("routes",[])]:
        witness=(ctx or {}).get("witness_location",(ctx or {}).get("origin",""))
        if clean(quote) in clean(row.get("text","")) and (location and location in row.get("title","")+quote or location==witness and row.get("text")== (ctx or {}).get("last_scene")):
            return True
    raise ValueError("未找到该地点的已证实环境，请先由 DM 说明。")


def ability(c):
    require(c.get("status")=="alive" and not rules_conditions.all_names(c)&rules_conditions.INCAPACITATED,"该角色目前不能自行觅食、装载或饮食。")


def forage(state,data,party,pace,terrain,rangers,origin,location,moved,out,sources,ctx):
    travel.required(sources,FORAGE,YIELD)
    require(isinstance(data,dict) and pace in {"正常","慢速"},"觅食须以正常或慢速的步调旅行。")
    people=data.get("actors")
    require(isinstance(people,list) and people and all(k in party for k in people) and len(set(people))==len(people),"逐一指定实际同行的觅食者。")
    abundance=data.get("abundance")
    require(abundance in {"充分","有限","稀少","无"},"先由 DM 明确当地食物和饮水的多寡。")
    q=data.get("quote")
    local_evidence(q,sources,ctx,origin)
    require(any(s in q for s in {"食","浆果","猎物","小兽","可食","菌菇","果树","鱼"}) and any(s in q for s in {"水","溪","泉","河","雨"}),"请核实当地食物和饮水两方面的条件。")
    # When the source itself sets the supply bracket, it takes precedence over the proposed DC.
    bracket=[k for k,pattern in {"充分":r"充分|丰富|丰饶|充沛","有限":r"有限","稀少":r"稀少|稀缺|稀罕","无":r"没有食物和水|没有可用的食水|无食物和水"}.items() if re.search(pattern,q)]
    require(len(bracket)!=1 or bracket[0]==abundance,"该地区的食水多寡与已见证环境不符。")
    if not moved:return
    site=state.setdefault("supply_sites",{}).setdefault(location,{"food":0,"water":0})
    wanderers=data.get("wanderer",{})
    require(isinstance(wanderers,dict) and all(k in people for k in wanderers),"漂泊者须在本次觅食的人中。")
    for key in people:
        c=state["party"][key]
        if c.get("status")!="alive" or rules_conditions.all_names(c)&rules_conditions.INCAPACITATED:
            out.append(c["name"]+"途中失去行动能力，未取得食水。");continue
        if abundance=="无":out.append(c["name"]+"没有找到当地可用的食水。");continue
        if key in wanderers:
            travel.required(sources,WANDERER)
            covered=wanderers[key]
            require(c.get("background_feature")=="漂泊者","需要拥有漂泊者背景特性。")
            require(isinstance(covered,list) and key in covered and len(covered)<=6 and all(k in party for k in covered)
                    and len(set(covered))==len(covered),"漂泊者可供应自己和最多五名实际同行者。")
            require(state["minutes"]-c.get("last_wanderer",-1440)>=1440,"本日已经用过漂泊者的补给能力。")
            food=water=0
            for recipient in covered:
                companion=state["party"][recipient];n=companion["nutrition"]
                weather=day(n,index(n,state["minutes"]))["hot"]
                require(weather is not None,"请先确定天气，才能算出漂泊者为队员取得的饮水量。")
                f,w=need(companion);food+=f;water+=w*(2 if weather else 1)
            site["food"]+=food;site["water"]+=water
            c["last_wanderer"]=state["minutes"]
            checks.record(state,out,f"{c['name']}以漂泊者特性为 {len(covered)} 人找到 {food/8:g} 磅食物、{water/128:g} 加仑水。",[],source=WANDERER)
            continue
        dc=tables(library._ready)[2][abundance]
        if not travel.survival(state,key,c["name"]+" 觅食 · 感知（求生）",dc,terrain,out,ctx=ctx):continue
        rolls=[checks.dice(6),checks.dice(6)];wis=checks.mod(c,"wis")
        f=max(0,rolls[0]+wis)*(2 if key in rangers else 1);w=max(0,rolls[1]+wis)
        site["food"]+=8*f;site["water"]+=128*w
        checks.record(state,out,f"{c['name']}找到 {f} 磅食物和 {w} 加仑水，可在{location}分配。",rolls,source=YIELD,food_lb=f,water_gal=w)


def participant(state,key,ctx):
    c=checks.actor(state,key)
    require(key in state["party"],"饮食记录需要实际同行角色。")
    location=(ctx or {}).get("origin") or state.get("scene_location","")
    require(not c.get("travel_separated") or c.get("travel_location")==location,"该队员不在当前补给地点。")
    return c,location


def use_ration(c,amount):
    inv=c["inventory"];parts=inv.get(RATION_PART,0)
    require(parts+inv.get("口粮",0)*8>=amount,"可分配的实有口粮不足。")
    packs=max(0,(amount-parts+7)//8)
    if packs:inv["口粮"]-=packs
    if remaining:=parts+packs*8-amount:inv[RATION_PART]=remaining
    else:inv.pop(RATION_PART,None)


def limited(pool,k,value,what):
    require(pool.get(k,0)>=value,what+"现有数量不足。")
    pool[k]-=value


def handle(state,op,out,sources=(),ctx=None):
    mode=op.get("mode");key=op.get("actor","hero");c,location=participant(state,key,ctx)
    now=state["minutes"]
    if mode in {"begin","climate","assess","end"}:
        n=ledger(c,now)
        if mode=="end":
            require(n.get("active") and n["next"]==index(n,now),"须先结清已结束的饮食日。")
            at_boundary=now==n["start"]+1440*n["next"]
            require(at_boundary or nourished(c,day(n,index(n,now)),now),"当前计量日结束前须先落实足量饮食。")
            if not at_boundary:n["hunger"]=0
            require(not n["hunger"] and not n["locked"],"尚有未恢复的饥渴记录。")
            n["active"]=False
            return
        if not n.get("active") and mode=="begin":
            if index(n,now)>0:n.update(start=now,next=0,days={})
            n["active"]=True
        require(n.get("active"),"尚未开始此角色的逐日野外饮食记录。")
        i=op.get("day",index(n,now))
        require(type(i) is int and n["next"]<=i<=index(n,now),"该日尚未开始或已结算。")
        row=day(n,i)
        if mode=="assess":
            require(i<index(n,now),"当日仍可摄取饮食，请在一日结束后判定最终份额。")
            f,w=need(c)
            explanation=op.get("ruling")
            require(isinstance(explanation,str) and 4<=len(explanation.strip())<=300,"请明确写下本桌针对中间份额的裁量。")
            if "food_grade" in op:
                actual=row["food"]
                allowed={"空腹","半份"} if 0<actual<f/2 else {"半份","全份"} if f/2<actual<f else set()
                require(row.get("food_grade",op["food_grade"])==op["food_grade"] and op["food_grade"] in allowed,"实际食物份额不在所选相邻档位间。")
                row["food_grade"]=op["food_grade"]
            if "water_grade" in op:
                require(row["hot"] is not None,"请先确认该日天气。")
                limit=w*(2 if row["hot"] else 1)
                require(row.get("water_grade",op["water_grade"])==op["water_grade"] and limit/2<row["water"]<limit and op["water_grade"] in {"半份","全份"},"该日饮水量不在半量与足量间。")
                row["water_grade"]=op["water_grade"]
            require("food_grade" in op or "water_grade" in op,"请注明 DM 对实际中间份额的折算。")
            grades="、".join(label+"按"+op[field] for field,label in (("food_grade","食物"),("water_grade","饮水")) if field in op)
            ruling={"time":now,"source":needed_source(op),"food_lb":row["food"]/8,"water_gal":row["water"]/128,
                    "grades":grades,"reason":explanation.strip()}
            row.setdefault("rulings",[]).append(ruling)
            checks.record(state,out,f"{c['name']}第{i+1}日，当桌裁量：{grades}。{ruling['reason']}",[],source=ruling["source"],day=i)
        if mode=="climate" or "hot" in op:
            require(type(op.get("hot")) is bool and row["hot"] in (None,op["hot"]),"请给出本日已确定的炎热或非炎热天气。")
            row["hot"]=op["hot"]
        unlock(c,row,now);service(state,out)
        out.append(c["name"]+"的野外饮食日已登记。")
        return
    require(mode in {"collect","consume"},"请选择装载或分配饮食。")
    ability(c)
    food=units(op.get("food_lb",0),8,"食物磅数");water=units(op.get("water_gal",0),128,"水量（加仑）")
    require(food or water,"本次分配量为零。")
    site=state.get("supply_sites",{}).get(location,{})
    if op.get("spring") or op.get("water")=="水源":
        quote=op.get("source_quote")
        local_evidence(quote,sources,ctx,location)
        require(re.search(r"可(?:供)?(?:安全)?饮用|可直接喝|清洁.{0,3}(?:泉|水)|饮用水",quote) and not re.search(r"不可|不能|有毒|污染",quote),"水源需要有可饮用的现场依据。")
        spring=True
    else:spring=False
    if mode=="collect":
        if food:
            limited(site,"food",food,"此地发现的食物")
            c["inventory"][FOOD_ITEM]=c["inventory"].get(FOOD_ITEM,0)+food
        if water:
            vessel=op.get("container");cap=tables(library._ready)[1].get(vessel,0)*c["inventory"].get(vessel,0)
            carried=c.setdefault("water_containers",{})
            require(cap>0 and cap-carried.get(vessel,0)>=water,"实际持有的液体容器或其余量不足。")
            if not spring:limited(site,"water",water,"此地可取的水")
            carried[vessel]=carried.get(vessel,0)+water
    else:
        if food:
            owner,_=participant(state,op.get("food_from",key),ctx)
            label=op.get("food")
            if label=="口粮":use_ration(owner,food)
            elif label in {"野外食物",FOOD_ITEM}:limited(owner["inventory"],FOOD_ITEM,food,"背包内食物")
            elif label=="现场":limited(site,"food",food,"此地发现的食物")
            else:raise ValueError("请选择实际口粮、已装载的野外食物或现场食物。")
        if water:
            owner,_=participant(state,op.get("water_from",key),ctx)
            label=op.get("water")
            if spring:pass
            elif label=="现场":limited(site,"water",water,"此地可饮用的水")
            else:
                require(label in tables(library._ready)[1],"请指明有水的实际容器或已核实的水源。")
                clamp_water(owner)
                limited(owner.get("water_containers",{}),label,water,"容器内饮水")
        n=ledger(c,now)
        if not n.get("active"):
            if index(n,now)>0:n.update(start=now,next=0,days={})
            n["active"]=True
        row=day(n,index(n,now))
        if "hot" in op:
            require(type(op["hot"]) is bool and row["hot"] in (None,op["hot"]),"本日天气资料不一致。")
            row["hot"]=op["hot"]
        row["food"]+=food;row["water"]+=water;row["last_intake"]=now
        unlock(c,row,now)
    out.append(f"{c['name']}{'装载' if mode=='collect' else '实际摄入'}食物 {food/8:g} 磅、水 {water/128:g} 加仑。")


def prepare_rest(state,op,out,sources,ctx):
    meals=op.get("meals",{})
    require(isinstance(meals,dict),"长休的饮食须按实际队员分配。")
    for key,meal in meals.items():
        c,_=participant(state,key,ctx)
        require(isinstance(meal,dict),"长休餐需要实际饮食来源。")
        row=day(ledger(c,state["minutes"]),index(c["nutrition"],state["minutes"]))
        f,w=need(c)
        hot=meal.get("hot",row["hot"])
        if hot is None and "water_gal" not in meal:raise ValueError("本日需水量需要已知天气或饮水的实际加仑数。")
        berry="goodberry_food_at" in row or state["minutes"]<c["nutrition"].get("goodberry_until",-1)
        food_lb=0 if berry and not meal.get("food") else f/8
        payload={"food_lb":food_lb,"water_gal":w*(2 if hot else 1)/128,**meal,"op":"provisions","mode":"consume","actor":key}
        handle(state,payload,out,sources,ctx)


def rest_recovery(state,key,out):
    c=state["party"][key];n=c.get("nutrition",{});fed=n.get("last_fed")
    if fed is not None and fed>n.get("rest_credit",-1) and state["minutes"]-fed<=1440:
        n["rest_credit"]=fed
        if rules_conditions.fatigue(c):rules_conditions.change_fatigue(state,key,-1,out)


def guard_plan(ops,request):
    if not re.search(r"觅食|沿.{0,4}采集|野外采集|沿.{0,4}找水",request):return
    if any(o.get("op") in {"trade","cast","start_combat","attack"} for o in ops if isinstance(o,dict)):return
    if any(o.get("op")=="item" and o.get("quantity",0)>0 for o in ops if isinstance(o,dict)):
        raise ValueError("觅食所得须按 travel.forage 查表，并以 provisions 分配实际取得的数量。")


def sheet_answer(text,state):
    if not re.fullmatch(r"(?:请)?(?:查看|看看|显示)(?:我|主角|角色|同伴|我们|队伍)?的?(?:饮水|饮食|补给|食水)(?:记录|情况|余量)?[。？?！!]?",text):return None
    keys=list(state["party"]) if "队伍" in text or "我们" in text else ["companion" if "同伴" in text else "hero"]
    lines=[]
    for k in keys:
        c=state["party"].get(k)
        if not c:continue
        carried=c.get("water_containers",{})
        water="、".join(f"{v} {n/128:g} 加仑" for v,n in carried.items() if n) or "0 加仑"
        n=c.get("nutrition",{});amount=""
        if n:
            i=index(n,state["minutes"]);row=n["days"].get(str(i),{})
            amount=f"；本日已吃 {row.get('food',0)/8:g} 磅、喝 {row.get('water',0)/128:g} 加仑；累计饥饿 {n['hunger']:g} 日"
            if state["minutes"]<n.get("goodberry_until",-1):amount+=f"；神莓供给的营养至第{n['goodberry_until']:g}分钟"
            if n.get("active") and n.get("next",i)<i:amount+="；之前的饮食日尚待 DM 确认天气或中间份额"
        lines.append(f"{c['name']}｜已登记的随身饮水 {water}{amount}。")
    return "\n".join(lines) if lines else "当前没有该队员的饮食记录。"
