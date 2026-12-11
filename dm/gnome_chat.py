"""Single, concrete PHB 37 requests; creative and compound plans use the ordinary DM."""
from engine import rules_effects
from engine import transactions
import re
from books import library
from dm import interaction_protocol as proto
from dm import text_match
from engine import rules_gnomes as g

_PARSE_BLOCKS = ("查规则", "能不能", "如果", "假如", "打算以后", "为什么", "怎么样才能", "然后", "接着", "并且", "顺便", "除非", "先不", "不要", "不想")
_FOREST_CUES = ("手势", "模仿叫声", "用声音", "小型野兽交谈", "小动物交谈", "吱吱", "比划")
_RESTART_TERMS = ("重新启动", "重新发动", "重新上发条")
_DEVICE_BLOCKS = ("想知道", "比如", "别人", "他说", "她说", "从前", "据说", "卖掉", "再去", "用来骗", "砸", "攻击", "击打")
_BUILD_VERBS = ("制作", "造一", "做一", "做个", "打造", "组装", "重新做", "重新制作", "重做")
_BUILD_BLOCKS = ("能否", "是否", "可以吗", "需要", "怎么", "多久", "多少钱", "自动攻击", "爆炸", "放法术", "同时", "两个", "三个", "四个")
_MAINTAIN_TERMS = ("维修", "维护", "保养", "检修")
_DISMANTLE_TERMS = ("拆开", "拆解", "拆掉", "使其停转", "停止运作", "使其停止工作")
_SIMPLE_MODES = (
    ("open", ("打开", "掀开", "开启")),
    ("close", ("合上", "合起", "盖上", "关闭")),
    ("place", ("放在地上", "放到地上", "放下", "置于地面")),
    ("take", ("捡起", "拿起", "拾起", "收起", "捡回", "拿回")),
)
_DANGER_FACTS = ("追赶", "追击", "正在袭击", "正在交战", "袭击迫在眉睫")

def parse(text,s):
    q=text.strip().rstrip("。！!").strip()
    if len(q)>240 or text_match.has_any(q,_PARSE_BLOCKS):return
    hero=s["party"].get("hero")
    if not hero:return
    k="hero"
    other=s["party"].get("companion")
    if other and (m:=re.match(r"^(?:让|请)(?:同伴)?"+re.escape(other["name"]),q)):
        q=q[m.end():];k="companion"
    q=re.sub(r"^(?:我(?:现在|想要|打算|来|想)?|现在)","",q).strip()
    animals=[(t,a) for t,a in rules_effects.all_units(s).items() if t!=k]
    if s["party"][k].get("race")=="森林侏儒" and text_match.has_any(q,_FOREST_CUES):
        candidates=[(t,a) for t,a in animals if a.get("name") and (a["name"] in q or a.get("species") and a["species"] in q)]
        if not candidates:candidates=[(a,None) for a in g.EXAMPLES if a in q]
        if len(candidates)==1 and (msg:=re.search(r"(?:问(?:问|一问)?(?:它|这只[^，,:：]{1,6})?|打听(?:一下)?|告诉它|表示|示意(?:它)?|向它表达)[：:，,「“\s]*(.+?)[」”]?$",q)):
            return {"op":"gnome_speech","actor":k,"target":candidates[0][0],"message":msg[1]}
    if "？" in q or "?" in q:return
    if re.fullmatch(r"(?:捡起|拾起|捡回|收回|拿回)(?:地上的|地面上的|脚边的|一份|那份|这份|停转玩具留下的|停转装置留下的)*发条材料",q):
        return {"op":"tinker","actor":k,"mode":"collect"}
    if re.fullmatch(r"(?:按(?:刚才|刚刚)?(?:的|谈妥的)?报价)?(?:买|买下|购买|买入)(?:一份|这份)(?:价值(?:10|十)金币的)?发条材料",q):
        card=s["party"][k]
        offers=[o for o in s.get("market_offers",[]) if o["actor_id"]==card["id"] and o["side"]=="buy" and o["lots"]==1 and o["item"]==g.MATERIAL and o["location"]==s.get("scene_location") and o["expires"]>=s["minutes"]]
        if len(offers)==1:return {"op":"trade","actor":k,"side":"buy","lots":1,"item":g.MATERIAL,"merchant":offers[0]["merchant"],"quote_id":offers[0]["id"]}
    kinds=[n for n in g.KINDS if n in q]
    if len(kinds)!=1:return
    kind=kinds[0]
    if s["party"][k].get("race")!="岩侏儒" and not any(d["kind"]==kind for d in g.devices(s)) and not text_match.has_any(q,("修补匠","发条装置")):return
    selected=next((d["id"] for d in g.devices(s) if d["id"] in q),kind)
    base={"op":"tinker","actor":k,"device":selected}
    if text_match.has_any(q,_RESTART_TERMS):return {**base,"mode":"restart"}
    if re.search(r"重做.{0,6}同款|重做.{0,6}原来|重新制作.{0,6}原来|重建.{0,6}原来",q):return {**base,"mode":"rebuild"}
    if re.fullmatch(r"(?:用拳头打|徒手(?:击打|攻击)|挥拳(?:打|击打))地上的(?:这个|那个)?"+kind+r"(?:〔[0-9a-f]{8}〕)?",q):return {**base,"mode":"strike"}
    if not text_match.has_any(q,_DEVICE_BLOCKS):
        if text_match.has_any(q,_BUILD_VERBS):
            if text_match.has_any(q,_BUILD_BLOCKS):return
            op={"op":"tinker","actor":k,"mode":"build","kind":kind}
            if kind=="发条玩具" and (m:=re.search(r"(?:做(?:成)?|制作|组装|造|打造)(?:一[个只具件]|个)?([\u3400-\u9fff]{1,10}?)(?:形状|造型|外形|形|模样|样式)的?发条玩具",q)):
                op["design"]=m[1]
            if kind=="音乐盒":
                if m:=re.search(r"《([^》]{1,30})》",q):op["design"]=m[1]
                if m:=re.search(r"(?:曲长|时长|长度|奏|播放)(\d{1,3})分钟",q):op["song_minutes"]=int(m[1])
            return op
        if "打火机" in q and (m:=re.search(r"(?:点燃|点着|点亮)(?:自己|我的|身边|手中|脚边|这|那|一支|一根|的|一堆|手里的)*([^，,。]{1,16})$",q)):
            return {**base,"mode":"ignite","subject":m[1]}
        if text_match.has_any(q,_MAINTAIN_TERMS) or any(f"修理{p}{kind}" in q for p in ("","这个","这只","这台","这件")):
            return {**base,"mode":"maintain"}
        if text_match.has_any(q,_DISMANTLE_TERMS) or ("让" in q and "停转" in q[q.find("让")+1:]):
            return {**base,"mode":"dismantle"}
        for mode,terms in _SIMPLE_MODES:
            if text_match.has_any(q,terms):return {**base,"mode":mode}
        if re.search(r"看.{0,12}走一[步轮]",q):return {**base,"mode":"watch"}

def checkpoint(text,s,w,recent):
    op=parse(text,s)
    if not op:return
    place=w["location"];k=op["actor"];ref=g.FOREST if op["op"]=="gnome_speech" else g.ROCK
    source=library.read(ref)
    anchor="小型野兽交谈 Speak" if ref==g.FOREST else "修补匠 Tinker。"
    quote=source["text"][source["text"].index(anchor):].strip().removesuffix("37").strip()
    evidence=[{"id":ref,"title":source["title"],"quote":quote}]
    c=s["party"][k]
    facts=[m["text"] for m in recent[-10:] if m.get("role")=="assistant" and m.get("scene_place")==place and m.get("witnessed_for",{}).get(k)==c["id"]]
    # Let the DM handle interruption or an unresolved encounter before advancing a full hour.
    if op.get("mode") in {"build","maintain"} and not s["combat"].get("active") and any(text_match.has_any(line,_DANGER_FACTS) for line in facts[-2:]):return
    return proto.apply_checkpoint(
        s, w, [op], [source], evidence,
        user_request=text,
        travel_context={"origin":place,"request":text,"web_terrain":facts,"gnome_witness_role":k},
        witnesses={k:c["id"]}, memories=[], include_minutes=True,
    )


SPEC = proto.InteractionSpec(name="gnome", category="heritage", checkpoint=checkpoint, uses_history=True, phase="early_gnome")
