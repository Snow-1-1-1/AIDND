"""PHB 121, 143, 150, 153 and 176. Weights use pounds throughout."""
from engine import checks
from fractions import Fraction
import math
import re
from functools import lru_cache

from books import library

HEIGHT = "phb:r121-1298"
TABLE = "phb:r121-1534"
CARRY = "phb:r176-105"
COINAGE = "phb:r143-923"
COINS = {"铜币","银币","银金币","金币","铂金币"}
ALIASES = {"木盾":"盾牌","箭矢":"箭","旅行服装":"旅行者服装","旅行服":"旅行者服装"}


def physical_form(card):
    return bool((card.get("form_state") or {}).get("layers"))


def body_weight(card):
    if not card or physical_form(card):
        return None
    value=(card.get("physique") or {}).get("weight_lb")
    return value if type(value) in (int,float) and math.isfinite(value) and value>0 else None


@lru_cache(maxsize=2048)
def indexed_item(name,signature):
    return library.item(ALIASES.get(name,name))


def item_pounds(card,name,qty,signature):
    """Exact weight for this many inventory units, or None. Full lot weights are divided."""
    if type(qty) is not int or qty<=0 or qty>card.get("inventory",{}).get(name,0):
        return None
    if name in COINS:
        return Fraction(qty,50)
    if name=="野外食物（每份1/8磅）":
        return Fraction(qty,8)
    if name=="水袋":
        if card.get("water_containers",{}).get(name,0)!=64*card["inventory"][name]:
            return None
    elif card.get("water_containers",{}).get(name,0):
        return None
    record=indexed_item(name,signature)
    if not record or record.get("weight_lb") is None:
        return None
    return Fraction(str(record["weight_lb"]))*qty/record["lot_size"]


def quantity_weight(card,name,qty):
    library.prepare()
    weight=item_pounds(card,name,qty,library._ready)
    return float(weight) if weight is not None else None


def carried(card):
    """Confirmed load lower bound; known_upper_lb is None whenever any weight is unknown."""
    card=card or {}
    library.prepare()
    total=Fraction()
    unknown=[] if isinstance(card.get("inventory"),dict) else ["尚无行囊记录"]
    rows=[]
    for name,qty in (card.get("inventory") or {}).items():
        if not qty:continue
        weight=item_pounds(card,name,qty,library._ready)
        row={"name":name,"quantity":qty,"lb":None if weight is None else float(weight)}
        if weight is None:
            unknown.append(name)
            if name!="水袋":
                # A filled container still weighs at least its empty shell.
                item=indexed_item(name,library._ready) if card.get("water_containers",{}).get(name) else None
                if item and item["weight_lb"] is not None and type(qty) is int and qty>0:
                    total+=Fraction(str(item["weight_lb"]))*qty/item["lot_size"]
        else:total+=weight
        rows.append(row)
    strength=card.get("abilities",{}).get("str")
    scale={"微型":0.5,"小型":1,"中型":1,"大型":2,"巨型":4,"超巨型":8}.get(card.get("size","中型"))
    capacity=15*strength*scale if scale and type(strength) in (int,float) and strength>0 else None
    if capacity and "熊" in card.get("choices",{}).get("图腾6",[]) and card.get("subclasses",{}).get("野蛮人")=="图腾武者道途" and card.get("class_levels",{}).get("野蛮人",0)>=6:
        capacity*=2
    return {"known_lb":float(total),"known_upper_lb":None if unknown else float(total),"unknown":unknown,
            "exact":not unknown,"capacity_lb":capacity,"push_lb":capacity*2 if capacity else None,"rows":rows}


RACES={"变体人类":"人类","卓尔":"卓尔精灵","轻足半身人":"半身人","敦实半身人":"半身人",
       "森林侏儒":"侏儒","岩侏儒":"侏儒"}
# Numerically stated racial descriptions can extend beyond the random dice.
# Missing endpoints are deliberately left to the player's DM.
DESCRIPTIONS={"人类":(60,72,125,250,29),"丘陵矮人":(48,60,None,None,20),
              "山地矮人":(48,60,None,None,20),"高等精灵":(60,72,100,145,21),
              "木精灵":(60,72,100,145,21),"卓尔精灵":(60,72,100,145,21),
              "半身人":(None,None,40,45,26),"侏儒":(36,48,None,None,37),
              "半精灵":(60,72,100,180,38),"半兽人":(72,84,180,250,40)}


@lru_cache
def racial_table(signature):
    rows={}
    for match in re.finditer(r"^(\S+) (\d+)’(?:(\d+)”)? \+(\d+d\d+) (\d+) 磅 x (?:\((\d+d\d+)\)|(1)) 磅$",library.read(TABLE)["text"],re.M):
        race,feet,inches,die,weight,factor,one=match.groups()
        rows[race]=(12*int(feet)+int(inches or 0),die,int(weight),factor or one)
    if len(rows)!=12:raise ValueError("身高体重表的十二项资料未完整载入。")
    return rows


def race_row(card):
    library.prepare()
    race=card.get("race")
    return racial_table(library._ready).get(RACES.get(race,race))


def evidence(ids):
    snippets={HEIGHT:"你可以根据所选种族",TABLE:"随机身高体重 Random",CARRY:"载重 Carring Capacity",COINAGE:"一枚标准的货币","phb:p150":"水袋 waterskin","phb:p153":"水袋 waterskin"}
    refs=[]
    for ref in ids:
        if ref not in snippets and ref not in {f"phb:p{d[-1]}" for d in DESCRIPTIONS.values()}:continue
        hit=library.read(ref)
        start=hit["text"].find(snippets.get(ref,"身高"))
        refs.append({"id":ref,"title":hit["title"],"quote":hit["text"][max(0,start):max(0,start)+190].strip()})
    return refs


def bounds(die):
    if die=="1":return (1,1)
    count,sides=map(int,die.split("d"))
    return count,count*sides


def num(x):
    return f"{x:.3f}".rstrip("0").rstrip(".")


def measurement(card):
    value=card.get("physique") or {}
    weight=body_weight(card)
    if weight is None:return "当前形态的身高与体重未登记" if physical_form(card) else "身高与体重未登记"
    h=value.get("height_in")
    if type(h) not in (int,float) or h<=0:return "体重 "+num(weight)+" 磅"
    return f"身高 {int(h//12)} 尺 {num(h%12)} 寸，体重 {num(weight)} 磅"


ROLL=r"(?:按(?:玩家)?手册|按书)?(?:随机)?(?:掷骰?(?:决定)?|投骰(?:决定)?|生成)(?:我的|其)?身高(?:和|与|、)?体重|身高(?:和|与|、)?体重(?:按(?:玩家)?手册|按书)(?:随机)?(?:掷骰|投骰|生成)"
DEC=r"\d{1,4}(?:\.\d{1,6})?"
MANUAL=re.compile(rf"(?:登记|设置|设定|记录)?身高(?:为|是)?(?:(?P<feet>\d{{1,2}})(?:英尺|尺)(?:(?P<inches>{DEC})(?:英寸|寸))?|(?P<cm>{DEC})(?:厘米|公分)|(?P<m>{DEC})米|(?P<onlyin>{DEC})(?:英寸|寸))[,，、]?体重(?:为|是)?(?P<weight>{DEC})(?P<unit>磅|英磅|公斤|千克)")


def instruction(text):
    text=re.sub(r"\s+","",text).strip("。.!！")
    if re.fullmatch(ROLL,text):return {"mode":"roll"}
    m=MANUAL.fullmatch(text)
    if not m:return None
    if m["feet"]:
        if m["inches"] and Fraction(m["inches"])>=12:return None
        height=12*int(m["feet"])+Fraction(m["inches"] or 0)
    elif m["onlyin"]:height=Fraction(m["onlyin"])
    else:height=Fraction(m["cm"] or m["m"])* (100 if m["m"] else 1)/Fraction("2.54")
    weight=Fraction(m["weight"])/(Fraction("0.45359237") if m["unit"] in {"公斤","千克"} else 1)
    return {"mode":"manual","height_in":float(height),"weight_lb":float(weight)}


def creation(text):
    # Only a separate, complete last sentence on an actual creation request.
    m=re.fullmatch(r"(?s)(.*(?:建卡|创建).*?[。！])\s*([^。！？]+)[。！]?",text or "")
    return (m[1],instruction(m[2])) if m and instruction(m[2]) else (text,None)


class PhysiqueError(ValueError):
    pass


def register(state,role,spec,out):
    c=state["party"][role]
    if physical_form(c):raise PhysiqueError("当前处于变形状态，请恢复本体后登记。")
    if c.get("physique"):return f"{c['name']}的卡片已登记：{measurement(c)}。"
    row=race_row(c)
    if not row:raise PhysiqueError("身高体重表没有该种族的独立条目，可与主持人按其种族描述商定。")
    base,hd,weight,wd=row
    if spec["mode"]=="roll":
        delta,faces=checks.roll_expr(hd);factor,other=checks.roll_expr(wd)
        h=base+delta;w=weight+delta*factor
        detail=f"身高调整 {hd} {faces} = {delta} 寸；体重系数 "+(f"{wd} {other} = {factor}" if other else "固定 1")+f"。{weight} + {delta} × {factor} = {w} 磅。"
        checks.record(state,out,c["name"]+" · "+detail,faces+other,source=TABLE,height_faces=faces,weight_faces=other)
        value={"height_in":h,"weight_lb":w,"mode":"roll","height_faces":faces,"weight_faces":other,"source":TABLE}
    else:
        h,w=spec["height_in"],spec["weight_lb"]
        lo,hi=bounds(hd);wlo,whi=bounds(wd)
        minimum,maximum=base+lo,base+hi
        lightest,heaviest=weight+lo*wlo,weight+hi*whi
        source=HEIGHT
        if not (minimum<=h<=maximum and lightest<=w<=heaviest):
            description=DESCRIPTIONS.get(RACES.get(c["race"],c["race"]))
            if not description:raise PhysiqueError("此设定超出随机表的示例范围，可以与主持人商定特殊体貌。")
            a,b,x,y,page=description
            if not (min(minimum,a or minimum)<=h<=max(maximum,b or maximum)
                    and min(lightest,x or lightest)<=w<=max(heaviest,y or heaviest)):
                raise PhysiqueError("此设定超出已核对的随机表与种族示例范围，可以与主持人商定特殊体貌。")
            source=f"phb:p{page}"
        value={"height_in":h,"weight_lb":w,"mode":"manual","source":source}
    c["physique"]=value
    return f"{c['name']}已登记，{measurement(c)}。"


def checkpoint(text,state,world):
    m=re.fullmatch(r"(?:请|帮|请帮)?(?:为|给|替|让)?(我的同伴|同伴|主角|我自己|我)(?:的)?[，,：:]?\s*(.+?)[？?。！!]*",(text or "").strip())
    if not m:return None
    role="companion" if "同伴" in m[1] else "hero"
    query=m[2].strip()
    spec=instruction(query)
    body_question=re.fullmatch(r"(?:现在的?)?(?:(?:身高(?:和|与|、)?体重|身高|体重)(?:是多少|多少|分别是多少)|有多高|有多重)",query)
    bag_question=re.fullmatch(r"(?:现在|目前)?(?:随身|身上|携带|背着|背|带着|的)?(?:的)?(?:装备|行囊|物品|负重|载重)(?:总共|总计|加起来)?(?:有)?(?:多重|是多少|多少磅|多少)",query)
    combined=re.fullmatch(r"(?:自己|自身|本身|本人|体重)?(?:加上?|连同|和|带着)(?:随身)?(?:装备|行囊|物品)(?:一起|总共|总计|加起来|总重)?(?:有)?(?:多重|是多少|多少磅|多少)",query)
    if not (spec or body_question or bag_question or combined):return None
    c=state["party"].get(role)
    out=[]
    refs=[HEIGHT,TABLE,CARRY,COINAGE] if combined else [CARRY,COINAGE] if bag_question else [HEIGHT,TABLE]
    if not c:reply="这个位置还没有角色，可以先建卡。"
    elif bag_question or combined:
        load=carried(c)
        body=body_weight(c) if combined else 0
        total=load["known_lb"]+(body or 0)
        reply=c["name"]+("与所携物品" if combined else "的随身物品")+("合计 " if load["exact"] and body is not None else "至少 ")+num(total)+" 磅。"
        if combined and body is None:reply+="本人体重未登记。"
        if load["unknown"]:reply+="尚未确定重量："+"、".join(load["unknown"])+"。"
        if load["capacity_lb"] is not None:reply+=f"常规载重 {num(load['capacity_lb'])} 磅，推、拉、抬上限 {num(load['push_lb'])} 磅。"
    elif body_question:reply=c["name"]+"："+measurement(c)+"。"
    else:
        try:reply=register(state,role,spec,out)
        except ValueError as err:reply=str(err)
    if not bag_question and c and c.get("physique",{}).get("source") not in (None,*refs):
        refs.append(c["physique"]["source"])
    return {"state":state,"world":world,"plan":{},"outcomes":out,"fixed_reply":reply,
            "sources":[],"evidence":evidence(refs),"recall":""}
