"""Read-aloud and location boundaries at the entrance to Agatha's dwelling."""
import re

from books import library
from engine import scene_coordinates as scene_position


SITE = "campaign:L1254"
DOOR = "兔莓镇外 · 阿加莎巢穴门外"
ROOM = "兔莓镇外 · 阿加莎巢穴内"
FIELD = "枝条居所的观察位置"
REGION = re.compile(r"阿加莎的?(?:巢穴|居所|住宅|门)|兔莓.{0,15}(?:林间|无冬森林|古径|枝条(?:穹顶|圆顶))")
BEND = re.compile(r"弯道|拐弯处|转弯处|古径拐角")
PORTAL = r"(?:枝条|穹顶|圆顶|庇护所|居所|巢穴|小屋|屋子|屋|低矮的|低矮|低)?(?:的)?(?:低门|门口|门外|门边|门旁|门前|入口|门槛)"
DOOR_NAME = re.compile(PORTAL+r"(?:处|外侧)?$")
ROOM_NAME = re.compile(r"(?:巢穴|居所|穹顶|圆顶|屋|庇护所)(?:的)?(?:内(?:部)?|里面?|之中)$")
STEP_INSIDE = re.compile(r"(?:进(?:入|去|到|了)?|走进|钻进|跨入|迈入|踏进|探身进|挤进)(?:低门|门内|屋|巢穴|穹顶|居所|庇护所|里面)|(?:进去|进屋|进门)|(?:跨(?:过|进)|穿过|钻过|挤过|通过|迈过)(?:了)?(?:那(?:个|扇|道)?|眼前的|这(?:个|扇|道)?|低矮的?)?(?:低门|门槛|入口|门洞)")
STEP_NEAR = re.compile(r"(?:走(?:近|到|向)|挪到|接近|靠近|来到|抵达|停(?:在|于)|站(?:在|到)|贴近)(?:了)?[^，。；！？]{0,18}?"+PORTAL+"|"+PORTAL+r"(?:前|旁|处)?(?:停住|站定|停下|驻足)")
STEP_BACK = re.compile(r"(?:走回|退回|折回|回到|退到|返回|停在|就(?:在)?)[^，。；！？]{0,24}?(?:弯道|拐弯处|转弯处|古径拐角)")
SPECIAL = re.compile(r"魔宠|侦察法术|灵视|透视|镜子|镜面|小镜|潜入|灵体|法术|施法|施放|施展|传送|飞进|撬|剪开|拨开|扒开|掀起|拆除|掀开|拆开|视野共享|探头|探身|探入")
OPEN_SCREEN = re.compile(r"剪开|拨开|扒开|掀起|掀开|拆开|拆除|烧毁|烧穿|剪出|破开")
CLOSE_SCREEN = re.compile(r"重新(?:编好|编织|遮住|封闭)|修好|合拢|封住|恢复原状")
EXAMINE = re.compile(r"看|观察|打量|比量|感受|倾听|听听|侧耳|察看|探察|查看|能辨|摸|触感|嗅|闻|留意")
CONTACT = re.compile(r"呼唤|求见|叫门|敲门|喊话|询问|打听|请问|说服|献给|献上|奉上|还击|攻击|追逐|战斗")
OTHER_GOAL = re.compile(r"返回.{0,6}(?:兔莓镇|凡达林)|前往|去镇上|动身去|继续赶路|绕到|绕去|爬上")
ROOM_OBJECT = re.compile(r"家具|桌子?|沙发|斜[倚躺](?:的东西|椅|床|的?家具)|躺椅|箱子|木箱|箱柜|书架|置物架|陈设|精灵(?:制品|工艺|匠人)")


def zone(place):
    if not isinstance(place,str) or not REGION.search(place):
        return None
    if ROOM_NAME.search(place):
        return "室内"
    if DOOR_NAME.search(place):
        return "门外"
    if BEND.search(place):
        return "弯道"
    return None


def _clauses(text):
    return re.split(r"[，。,；;！？!?\n]",scene_position._QUOTED.sub("",text))


def _performed(pattern,text):
    for part in _clauses(text):
        if re.search(r"如果|假如|倘若|除非|假设|要是|能否|能不能|可否|还没有|没能|未能|等到|再决定",part):
            continue
        for m in pattern.finditer(part):
            before=part[:m.start()]
            if re.search(r"不|未|没|别|是否|(?:让|派|叫)(?:同伴|伙伴|队友|魔宠)|(?:他|她|它|魔宠|同伴|队友|主人)(?:先|已|再)?$",before):
                continue
            if re.search(r"(?:可以|需要|才能|以前|回想起|问你|打算|想象|准备|将要|本可以)[^，。]{0,8}$",before):
                continue
            return True
    return False


def _exterior_source(hit):
    # The module places the second read-aloud block behind an entry condition.
    body=hit["text"]
    exterior=re.search(r"(?m)^>>[^\n]*低矮的门口[^\n]*",body)
    if not exterior:
        whole=library.read(SITE)
        exterior=re.search(r"(?m)^>>[^\n]*低矮的门口[^\n]*",whole["text"]) if whole else None
    return {**hit,"text":exterior[0].removeprefix(">>") if exterior else "",
            "start":1258,"end":1258}


def _changed_screen(memories):
    for m in reversed(memories):
        text=m.get("text","")
        where=str(m.get("source",""))+" "+str(m.get("topic",""))
        if not m.get("visible") or not re.search(r"枝条|屏风|穹顶",text) or not any(k in where for k in ("阿加莎","无冬森林古径","兔莓镇外",SITE)):
            continue
        for part in reversed(_clauses(text)):
            if re.search(r"不|没|未|打算|想要|如果|也许|询问|准备|可以",part):
                continue
            if CLOSE_SCREEN.search(part):return False
            if OPEN_SCREEN.search(part):return True
    return False


def frame(ctx,world):
    here=world["location"];start=zone(here)
    if not start:
        return ctx
    trail=world.get("story",[])
    if "阿加莎" not in here and not any(str(r.get("id","")).split(":")[:2]==SITE.split(":") for r in trail):
        return ctx
    question=ctx["输入"]
    bend=next((p for p in [here,*(r.get("location","") for r in reversed(trail))] if zone(p)=="弯道"),"")
    special=_performed(SPECIAL,question) or bool(re.search(r"如果|假如|倘若|要是",question))
    # A player may have changed the screen in an earlier scene. A persistent
    # local observation of such a change returns visibility to ordinary adjudication.
    memories=world.get("memories",[])
    altered=_changed_screen(memories)
    inside=_performed(STEP_INSIDE,question)
    survey=EXAMINE.search(question) or _performed(STEP_NEAR,question)
    outside_only=bool(start!="室内" and survey and not (inside or special or altered or _performed(CONTACT,question)))
    named="阿加莎" in here or any(m.get("visible") and m.get("epoch")==world.get("epoch")
            and re.search(r"兔莓|林中|巢穴|居所",m.get("text","")) and "阿加莎" in m["text"] for m in memories)
    view={"起点":start,"门外":DOOR if named else "兔莓镇外 · 枝条穹顶门外",
          "室内":ROOM if named else "兔莓镇外 · 枝条穹顶内","已访弯道":bend,"限门外视野":outside_only,
          "裁定":"按这次行动实际到达的位置填写 location。角色在枝条遮蔽外时，常规视听只可报告林径、门口和外侧的感受。"
                "进入后再展示室内；隔门喊话、想象、同伴的见闻或尚未成功的尝试须区分。保留玩家的具体手法及其他去处。"}
    if not outside_only:
        return {**ctx,FIELD:view}
    sources=[]
    for hit in ctx["资料摘录"]:
        if hit.get("kind")=="campaign":
            if hit.get("start")==1254 or hit["id"].removesuffix(":1")==SITE:
                hit=_exterior_source(hit)
            elif 1254<=hit.get("start",0)<=1292:
                continue
        sources.append(hit)
    return {**ctx,FIELD:view,"资料摘录":sources}


def _leaks_room(scene):
    for part in _clauses(scene):
        if not ROOM_OBJECT.search(part):
            continue
        if re.search(r"看不清|看不见|看不到|辨不出|无法(?:辨|看|确认)|分不清|难以(?:看|辨)|不知|是否|想象|猜测|猜想|回想|记得|回忆|听说|你(?:的|带来的)|从包里",part):
            continue
        if re.search(r"屋内|屋里|门内|里面|内部|深处|透出|辨出|看见|看到|望见|瞥见|看清|轮廓|影子|摆着|散放|摆放|像一张|陈设|显出",part):
            return True
    return False


def validate(draft,ctx,state):
    view=ctx.get(FIELD)
    if not view:
        return
    question=ctx["输入"];scene=draft["observations"]
    if view["限门外视野"] and _leaks_room(scene):
        raise ValueError("人在枝条屏风外。仅按门外原文及已公开的视线、触感作答，室内物件不能透过屏风辨认。")
    if scene_position._moved(ctx,state) or _performed(OTHER_GOAL,question) or re.search(r"半路|半途|中途被|未能抵达|尚未抵达|没能(?:走到|抵达|进入)|还没(?:到门|进门)|挡住(?:了)?去路",scene):
        return
    # An intended destination is insufficient. Reconcile the location only for
    # a narrated arrival within this known site, preserving failure and detours.
    where=draft.get("location","")
    if where and where!=ctx["当前地点"] and not zone(where) and not re.search(r"弯道|门(?:口|外|前|边|旁|槛)|巢穴内|屋内|居所内",where):
        return
    moves=[(pattern,dest) for pattern,dest in ((STEP_BACK,view["已访弯道"]),(STEP_INSIDE,view["室内"]),
           (STEP_NEAR,view["门外"] if view["起点"]!="室内" else "")) if dest and _performed(pattern,question) and _performed(pattern,scene)]
    if len(moves)==1:
        draft["location"]=moves[0][1]
