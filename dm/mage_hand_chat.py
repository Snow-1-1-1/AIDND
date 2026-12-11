"""Grounded, single-purpose chat orders for an existing spectral hand."""
from engine import checks
from engine import rules_effects
from engine import rules_mending
from engine import rules_silence
from engine import transactions
import re

from books import library
from dm import interaction_protocol as proto
from dm import text_match
from engine import rules_mage_hand as hand

_ACTION_TERMS = (
    ("dismiss", ("解散", "遣散", "解除", "收起幽灵手")),
    ("unlock", ("撬锁", "开锁", "挑锁")),
    ("disarm", ("拆除陷阱", "解除陷阱", "排除陷阱")),
    ("pour", ("倾倒", "倒空", "倒出", "倒光", "倒在")),
    ("put", ("放入", "放进", "塞进", "塞入", "藏进", "装进", "投入")),
    ("drop", ("放在地", "放到地", "放下", "松开", "丢在", "搁在")),
    ("open", ("打开", "掀开", "拉开", "推开", "开启")),
    ("close", ("合上", "关上", "合拢", "关闭")),
    ("lift", ("拿起", "托起", "提起", "抬起", "拾起", "捡起", "抓起", "捏起", "举起", "拿走", "搬起", "提着", "抬", "举")),
    ("manipulate", ("敲", "叩", "拉动", "扳动", "转动", "旋转", "按下")),
    ("move", ("移动", "移到", "移至", "飞到", "飘到", "挪到", "上升", "下降", "升高")),
)
_ACTION_PATTERNS = {
    "distract": re.compile(r"分心|引开.{0,4}注意"),
    "receive": re.compile(r"交给我|递给我|送到我.{0,4}(?:手|身边)|递到我手|接过|收进我的行囊"),
    "take": re.compile(r"从.{1,20}(?:里|内|中).{0,5}(?:拿|取|抽|摸)|从.{1,15}(?:拿出|取出|抽出)|取出|拿出"),
}
_ACTION_ORDER = (
    "dismiss", "distract", "unlock", "disarm", "pour", "receive",
    "take", "put", "drop", "open", "close", "lift", "manipulate", "move",
)
_ACTION_TERM_MAP = dict(_ACTION_TERMS)
_HAND_MENTIONS = ("法师之手", "幽灵手")
_WEIGHT_LIMIT_NEG = ("不超过", "不到", "少于")
_SUMMON_ONLY_TERMS = ("只召", "先召", "仅施", "仅仅施", "暂不控制")
_CHECKPOINT_BLOCKS = ("查规则", "规则怎么", "假如", "如果以后", "打算以后", "明天", "将来", "以前", "上次", "是什么", "有何区别", "？", "?", "同伴施", "帮我问")
_SUMMON_VERBS = ("施放", "施展", "召唤", "召出", "唤出", "召来", "施法让", "召一只")
_LEFT_BACK_TERMS = ("左侧", "左方", "身后")
_FORBIDDEN_VERBS = ("激活", "发动魔法", "攻击", "刺伤", "造成伤害")
_STEALTH_TERMS = ("不被发现", "悄悄", "暗中", "偷偷", "不惊动")
_SELF_HOLDER_TERMS = ("我的", "我随身", "自己", "我身边", "我的背包")
_APPEAR_VERBS = ("出现", "显现", "浮现", "召出")
NOUN=re.compile("工具|砝码|按钮|把手|拉杆|转钮|手柄|拉绳|旋钮|钥匙|铁钉|石子|铜币|金币|粉笔|火把|木匣|匣|木盒|盒|背包|布袋|袋|皮囊|箱|门|瓶|桶|筐|铃|钟|柜|篮|陷阱")
def modes(text):
    out=[]
    for mode in _ACTION_ORDER:
        if mode in _ACTION_TERM_MAP:
            if text_match.has_any(text,_ACTION_TERM_MAP[mode]):out.append(mode)
        elif _ACTION_PATTERNS[mode].search(text):
            out.append(mode)
    return out

def require_control(ctx,plan,spells):
    from dm import spell_decisions
    text=ctx.get("输入","")
    if not text_match.has_any(text,_HAND_MENTIONS):return
    work=modes(text)
    if not work:return
    mass=re.search(r"("+hand.NUMBER+r")\s*磅",text)
    if mass and "lift" in work and hand.numeric(mass[1])>10 and not text_match.has_any(text,_WEIGHT_LIMIT_NEG):
        ref=next(f for n,f in spells if n==hand.NAME)
        proof=spell_decisions.exact_clause(ref,"也不能激活魔法物品或承载超过10磅重的物质。")
        raise spell_decisions.Unavailable(spell_decisions.declined_text(hand.NAME,proof,"blocked","超过10磅",ref,text),proof)
    if not any(o.get("op")=="mage_hand" for o in plan["ops"]) and not text_match.has_any(text,_SUMMON_ONLY_TERMS):
        raise ValueError("施放只使幽灵手显现；这次物件操作还需要单独的 mage_hand 动作。")

def proof(s,k,op):
    hit=library.read(hand.REF)
    if op.get("mode") in {"lift","receive","drop"}:anchor="该幽灵手不能攻击"
    elif op.get("op")=="cast" or op.get("mode")=="dismiss":anchor="一只漂浮的幽灵手"
    else:anchor="你可以用动作控制幽灵手"
    start=hit["text"].index(anchor);stop=hit["text"].index("。",start)+1
    refs=[hit];quotes=[{"id":hit["id"],"title":hit["title"],"quote":hit["text"][start:stop]}]
    if hand.level(checks.actor(s,k))>=3 and (op.get("invisible") or op.get("bonus") or op.get("stealth") or op.get("holder") not in (None,k) or op.get("mode") in {"unlock","disarm","distract"}):
        ref=library.read("phb:r98-1619" if op.get("mode")=="distract" else "phb:p98")
        refs.append(ref);source=ref["text"]
        anchors=(["第 13 级"] if op.get("mode")=="distract" else
                 [a for yes,a in ((op.get("invisible"),"第 3 级起，你施展法师之手"),(op.get("bonus"),"此外，你还可以用你的灵巧动作"),
                  (op.get("stealth"),"你可以在目标生物不知情"),(op.get("mode")=="put","你可以传递一个"),(op.get("mode")=="take","你可以取回一个"),
                  (op.get("mode") in {"unlock","disarm"},"你可以用盗贼工具")) if yes])
        for a in anchors:
            start=source.index(a);quotes.append({"id":ref["id"],"title":ref["title"],"quote":source[start:source.index("。",start)+1]})
    return refs,quotes

def candidates(s,world,text,k,ctx):
    here=world["location"];known={row["item"] for row in s.get("ground_items",[]) if row["location"]==here}
    known.update(s.get("hand_fixtures",{}).get(here,{}))
    for card in rules_effects.all_units(s).values():known.update(card.get("inventory",{}))
    for h in s.get("mage_hands",{}).values():
        if h.get("cargo"):known.add(h["cargo"]["item"])
    for name,row in s.get("hand_fixtures",{}).get(here,{}).items():
        known.update(v["item"] for v in row.get("contents",[]))
    facts=ctx.get("web_terrain",[])
    for line in facts:
        for m in re.finditer(r"(?:中|内|里)(?:只有|有|装有|装着|放着|放有|摆着|留着)(?:一(?:把|枚|个|件|根|支|只|颗|块|瓶))?([\u4e00-\u9fff]{1,25})(?:[，,。；]|$)",line):
            known.add(m[1])
        for m in NOUN.finditer(text):
            for width in range(min(12,m.end()),len(m[0])-1,-1):
                word=text[m.end()-width:m.end()]
                if word in line and re.fullmatch("[\u4e00-\u9fff]+",word):
                    word=re.sub(r"^(?:那(?:个|只|扇|把|枚)?|这(?:个|只|扇|把|枚)?|一(?:个|只|扇|把|枚)|的|打开|掀开|拿起|空的)","",word)
                    if "的" in word and word.rsplit("的",1)[1] in known:word=word.rsplit("的",1)[1]
                    if word:known.add(word)
                    break
    hits=sorted((x for x in known if x and x in text),key=len,reverse=True)
    return [x for x in hits if not any(x!=y and x in y for y in hits)]

def checkpoint(text,s,world,recent):
    card=s.get("party",{}).get("hero")
    if not card or not text_match.has_any(text,_HAND_MENTIONS):return None
    if text_match.has_any(text,_CHECKPOINT_BLOCKS):return None
    if re.search(r"并且.{0,5}(?:购买|交涉|搜查|离开)|顺便|随后(?:去|走|买)|然后(?:去|走|买)|我(?:再|随后|接着)?(?:亲自|用剑|持剑|挥剑)攻击",text):return None
    key="hero";loc=world["location"]
    def missing(reason):
        refs,quotes=proof(s,key,{"op":"cast"})
        return {**proto.checkpoint_base(s,world,refs,quotes,plan={"ops":[]}),"fixed_reply":reason}
    try:here,origin=hand.pos(s,key)
    except ValueError:return missing("请先核实角色的战线尺数或三个现场坐标。")
    if here!=loc:return None
    ctx={"origin":loc,"web_terrain":[v["text"] for v in rules_mending.witnesses(world,key,card)]}
    summoned=text_match.has_any(text,_SUMMON_VERBS)
    cast={"op":"cast","spell":hand.NAME}
    distance=re.search(r"(?:坐标|战线|标尺)\s*([-负]?"+hand.NUMBER+r")\s*尺",text)
    axis=r"\s*([-负]?"+hand.NUMBER+r")\s*"
    triple=re.search(r"(?:坐标|位置)\s*[（(\[]"+r"[，,]".join([axis]*3)+r"[）)\]]",text)
    vertical=re.search(r"(上升|下降|升高)\s*("+hand.NUMBER+r")\s*(?:英尺|尺)",text)
    if triple:
        try:point=hand.point([hand.numeric(x) for x in triple.groups()])
        except ValueError as e:return missing(str(e))
    elif distance:point=hand.numeric(distance[1])
    elif vertical:
        active=hand.current(s,key)
        base_point=active["point"] if active else origin
        if base_point is None:return missing("请先确定幽灵手的起点。")
        x,y,z=rules_silence.coordinates(base_point)
        point=[x,y,z+hand.numeric(vertical[2])*(-1 if vertical[1]=="下降" else 1)]
    else:
        dist=re.search(r"("+hand.NUMBER+r")\s*(?:英尺|尺)(?:外|处|远)",text)
        if dist and isinstance(origin,list):return missing("请指出已有实物或给出目标的三个坐标；从目前位置只报距离还无法确定方向。")
        point=origin+hand.numeric(dist[1])*(-1 if text_match.has_any(text,_LEFT_BACK_TERMS) else 1) if origin is not None and dist else None
    if "隐形" in text and summoned:cast["invisible"]=True
    chosen=modes(text)
    intended=re.sub(r"(?:不(?:会|要|想|让它)?|无意)(?:攻击|激活|造成伤害)[^，。；]*","",text)
    if text_match.has_any(intended,_FORBIDDEN_VERBS):chosen=["forbidden"]
    if any(v in chosen for v in ("take","lift","receive")) and chosen==["take","lift"]:chosen=["take"]
    if len(chosen)>1:return None
    if not chosen and not summoned:return None
    mode=chosen[0] if chosen else None;op={"op":"mage_hand","mode":mode}
    if mode=="unlock" or mode=="disarm" or "附赠动作" in text:op["bonus"]="附赠动作" in text
    if text_match.has_any(text,_STEALTH_TERMS) or re.search(r"不让.{1,10}(?:察觉|发现)",text):op["stealth"]=True
    for t,u in rules_effects.all_units(s).items():
        if t!=key and u.get("name") and u["name"] in text:
            op["observer"]=t
            if mode=="distract":op["target"]=t
            elif mode in {"put","take"}:op["holder"]=t
    names=candidates(s,world,text,key,ctx)
    h=hand.current(s,key);cargo=(h or {}).get("cargo",{}).get("item")
    if mode in {"put","take"}:
        boxes=[v for v in names if hand.CONTAINER.search(v) and (mode!="put" or v!=cargo)]
        if len(boxes)!=1:return None
        op["container"]=boxes[0];items=[v for v in names if v!=boxes[0]]
        if mode=="take" and len(items)!=1:return None
        op["item"]=items[0] if items else cargo
    elif mode in {"lift","open","close","unlock","disarm","pour","manipulate"}:
        if len(names)!=1:return None
        op["item"]=names[0]
        if mode=="manipulate":
            op["gesture"]="tap" if text_match.has_any(text,("敲","叩")) else "pull" if text_match.has_any(text,("拉动","扳动")) else "press" if "按下" in text else "turn"
        if op["item"] in card.get("inventory",{}) and text_match.has_any(text,_SELF_HOLDER_TERMS):op["holder"]=key
    if not op.get("holder") and mode in {"take","put"} and text_match.has_any(text,("我的","我自己","自己的")):op["holder"]=key
    if mode in {"move","drop"} and point is not None:op["point"]=point
    if summoned and (not mode or mode not in {"move","drop"} and text_match.has_any(text,_APPEAR_VERBS)) and point is not None:cast["point"]=point
    ops=([cast] if summoned else [])+([op] if mode else [])
    refs=[];quotes=[]
    for o in ops:
        rs,qs=proof(s,key,o)
        for ref in rs:
            if ref["id"] not in {v["id"] for v in refs}:refs.append(ref)
        for q in qs:
            if q not in quotes:quotes.append(q)
    if mode=="forbidden":
        return {**proto.checkpoint_base(s,world,refs,quotes,plan={"ops":[]}),"fixed_reply":"幽灵手不能攻击，也不能激活魔法物品。这次没有施法或消耗动作。"}
    return proto.apply_checkpoint(
        s, world, ops, refs, quotes,
        user_request=text, travel_context=ctx,
        topic=hand.NAME, witnesses={key:card["id"]}, error_plan={"ops":[]},
    )


SPEC = proto.InteractionSpec(name="mage_hand", category="cantrip", checkpoint=checkpoint, uses_history=True)
