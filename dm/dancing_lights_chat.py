"""Narrow declarations; open-ended descriptions continue through the director."""
from engine import rules_exploration_magic
from engine import transactions
import copy
import re
from books import library
from engine import rules_dancing_lights as lights


def relative(state,key,feet):
    p=rules_exploration_magic.pos(state,key)
    if not feet:return rules_exploration_magic.location_point(p)
    return rules_exploration_magic.axis_point(p,label="施法者")+feet


def triplets(line):
    point=r"[（(]\s*(-?\d+)\s*[,，]\s*(-?\d+)\s*[,，]\s*(-?\d+)\s*[）)]"
    if not re.fullmatch(point+"(?:[、，,]"+point+"){0,3}",line):return
    return [list(map(int,m)) for m in re.findall(point,line)]


def operation(text,state):
    line=text.strip().rstrip("。！!")
    key="companion" if line.startswith(("同伴","让同伴")) else "hero"
    if key not in state["party"]:return
    line=re.sub(r"^(?:让同伴|同伴|我|主角)","",line)
    cast=re.fullmatch(r"(?:施放|施展|使用)舞光术(?:[，,]\s*(.+))?",line)
    if cast:
        suffix=cast[1] or ""
        op={"op":"cast","actor":key,"spell":lights.NAME}
        if not suffix:return op
        if m:=re.fullmatch(r"(?:把|让|将)?(?:四|4|两|二|2|三|3)(?:盏|个)(光球|灯笼|火把)(?:分别)?(?:悬|放|停)在(?:坐标|位置)(.+)",suffix):
            pts=triplets(m[2])
            if pts:
                count={"四":4,"4":4,"两":2,"二":2,"2":2,"三":3,"3":3}[re.search(r"[四4两二2三3]",suffix)[0]]
                if count==len(pts):
                    op["lights"]={"form":m[1],"points":pts}
                    return op
        if (m:=re.fullmatch(r"(?:让|把|将)?四(?:盏|个|处)(?:光源|灯|光球)?(?:合成|合为)(?:一[个道])?(?:中型)(?:的)?类人(?:生物)?(?:的)?(?:模糊)?光影(?:[，,]?悬在(?:前方)?(\d+)尺处)?",suffix)):
            op["lights"]={"form":lights.HUMANOID,"points":[relative(state,key,int(m[1] or 0))]}
            return op
        m=re.fullmatch(r"(?:让|把|将)?([一二两三四1-4])(?:盏|个)(光球|灯笼|火把)(?:分别)?(?:悬|停|放)在(?:我)?(?:前方|前面)?\s*([-\d尺、，,和及与\s]+)(?:处)?",suffix)
        if m:
            nums=re.split(r"[、，,和及与]",m[3].replace("尺","").replace(" ",""))
            if all(re.fullmatch(r"-?\d+",n) for n in nums) and len(nums)==dict(zip("一二两三四1234",(1,2,2,3,4,1,2,3,4)))[m[1]]:
                op["lights"]={"form":m[2],"points":[relative(state,key,int(n)) for n in nums]}
                return op
        return
    if not lights.owned(state,key):return
    if line in {"结束舞光术的专注","停止专注舞光术","结束对舞光术的专注","解除舞光术"}:
        return {"op":"end_concentration","actor":key}
    if m:=re.fullmatch(r"(?:用(?:一个)?附赠动作[，,]?)?(?:让|把|将)?四(?:盏|个)(?:光源|光球|灯笼|火把)(?:在|移到|移至)(?:我)?前方(\d+)尺处(?:合为|合成)(?:一个)?中型类人(?:生物)?(?:的)?(?:模糊)?光影",line):
        return {"op":"dancing_lights","actor":key,"points":[relative(state,key,int(m[1]))]*4,"form":lights.HUMANOID}
    if m:=re.fullmatch(r"(?:把|将|让)?(?:全部|所有)?(?:舞光术的)?(?:光源|灯笼|光球|光影)(?:分别)?移(?:到|至)(?:坐标|位置)(.+)",line):
        if pts:=triplets(m[1]):return {"op":"dancing_lights","actor":key,"points":pts}
    m=re.fullmatch(r"(?:用(?:一个)?附赠动作[，,]?)?(?:让|把|将)?(?:全部|所有|这四盏|四盏)?(?:舞光术的)?(?:光源|光球|灯笼|人形光影|光影)(?:一起|整体)?(?:向|往|朝)(前|后)(?:平移|移动|挪动|移|挪)(\d+)尺",line)
    if m:return {"op":"dancing_lights","actor":key,"delta":(1 if m[1]=="前" else -1)*int(m[2])}


def checkpoint(text,state,world,recent):
    if "舞光" not in text and not any(lights.owned(state,k) for k in state.get("party",{})):return
    error=None
    try:op=operation(text,state)
    except ValueError as e:op=None;error=str(e)
    if not op and not error:return
    key=op["actor"] if op else ("companion" if text.startswith(("同伴","让同伴")) else "hero")
    if state["party"][key].get("travel_separated"):return
    from dm import simple_cast
    if not error and not state["combat"].get("active") and not simple_cast.quiet_scene(state,world,recent):return
    ref=library.read(lights.REF)
    from dm import spell_case
    quote=ref["text"].split("你在自己回合",1)
    evidence=[spell_case.exact_clause(ref,("你在自己回合"+quote[1]).strip())]
    ck={"state":state,"world":world,"sources":[ref],"evidence":evidence,"recall":"","rolls":[],"outcomes":[],"plan":{}}
    if error:return {**ck,"fixed_reply":error}
    updated=copy.deepcopy(state);updated["scene_location"]=world["location"]
    try:out=transactions.apply(updated,[op],[ref],user_request=text)
    except ValueError as err:return {**ck,"fixed_reply":str(err)}
    scene={"observations":"\n".join(out),"location":world["location"],"minutes":0,"canonical_scene":True,
           "trail_witnesses":{key:state["party"][key]["id"]},"memories":[]}
    return {**ck,"state":updated,"outcomes":out,
            "plan":{"ops":[op],"verified":evidence,"citations":[lights.REF],"intrinsic_time_only":True,"road_scene":scene}}
