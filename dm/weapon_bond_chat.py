"""Unambiguous table declarations for a knight's own weapon bond."""
from engine import checks
from engine import transactions
import re

from books import library
from engine import knight_spells
from engine.rules_weapon_bond import NAME,REF


def checkpoint(text,s,w,recent=()):
    if not s.get("party") or not re.search("联结|联契|召回|战士(?:升|提)",text):return None
    line=text.strip().rstrip("。！!？?");key="hero"
    if "companion" in s["party"]:
        lead=re.match("(?:请)?(?:让|由)(?:同伴|"+re.escape(s["party"]["companion"]["name"])+")[，,]?",line)
        if lead:key="companion";line=line[lead.end():]
    if key not in s["party"]:return None
    c=checks.actor(s,key);valid=c.get("subclasses",{}).get("战士")=="奥法骑士"
    level=knight_spells.level_request(line,s,key)
    if not valid and not level and "武器联结" not in line:return None
    source=knight_spells.REF if level else REF;h=library.read(source)
    rows=[h,library.read("phb:r75-1084")] if level else [h]
    proof=[{"id":v["id"],"title":v["title"],"quote":v["text"][:260]} for v in rows]
    ck={"state":s,"world":w,"sources":rows,"evidence":proof,"recall":"","outcomes":[],"rolls":[],"plan":{}}
    if level:
        n,op=level
        if c.get("class_levels",{}).get("战士",0)+1!=n:return {**ck,"fixed_reply":"每次只能提升一级战士职业等级。"}
        try:out=transactions.apply(s,[op],rows,user_request=text)
        except ValueError as e:return {**ck,"fixed_reply":str(e)}
        saved=checks.actor(s,key).get("knight_spell_origins",{})
        out.append("战士已知有环法术："+ "、".join(saved)+"。任意学派名额："+ "、".join(k for k,v in saved.items() if v["open"])+"。")
        return {**ck,"outcomes":out,"fixed_reply":"\n".join(out),"plan":{"ops":[op]}}
    if re.fullmatch(r"(?:我|同伴)?(?:已经|都)?(?:与哪些武器建立了联结|的联结武器有哪些|联结了哪些武器)",line):
        rows=c.get("weapon_bonds",[])
        return {**ck,"fixed_reply":f"{c['name']}目前联结的武器："+("、".join(v["item"]+"（"+v["id"]+"）" for v in rows) if rows else "无")+"。"}
    line=re.sub(r"^(?:请|现在|我要|我想|我)+","",line)
    # Match a complete declaration. A request with a second independent action remains with the DM.
    noun=r"(?P<item>[\u3400-\u9fff+＋0-9]{1,22}?)"
    bond=re.fullmatch(r"(?P<time>在短休(?:期间|时|中)|趁(?:着)?短休|用一小时|花(?:费)?一个?小时|花一小时)?[，,]?(?:与|和|给|对)(?:我的|随身的|自己的)?"+noun+
                      r"(?:举行|完成|进行|建立)(?:一次)?武器联结(?:仪式)?(?:[，,](?:取代|替换|解除)(?:原先|已有)?(?:联结的)?(?P<old>[\u3400-\u9fff+＋0-9]+)(?:的联结)?)?",line)
    summon=re.fullmatch(r"(?:用(?:一个)?附赠动作)?(?:把|将)(?:我的|已)?(?:联结的)?"+noun+r"召回(?:到)?(?:我的)?(?P<hand>手中|主手|副手)?",line)
    direct=re.fullmatch(r"(?:用(?:一个)?附赠动作)?召回(?:我(?:的|已)?)?(?:联结的)?"+noun+r"(?:到(?P<hand>手中|主手|副手))?",line)
    drop=re.fullmatch(r"(?:把|将)(?:我)?(?:联结的)"+noun+r"(?:放在|放到)(?:我的)?脚边",line)
    if bond:
        op={"mode":"bind","short_rest":"短休" in (bond["time"] or ""),"item":bond["item"]}
        if bond["old"]:op["replace"]=bond["old"]
    elif m:=(summon or direct):
        op={"mode":"recall","item":m["item"]}
        if m["hand"] in ("主手","副手"):op["hand"]={"主手":"main","副手":"off"}[m["hand"]]
    elif drop:op={"mode":"place","item":drop["item"]}
    else:return None
    op.update(op="weapon_bond",actor=key)
    seen=[m["text"] for m in recent if m.get("role")=="assistant" and m.get("scene_place")]
    try:out=transactions.apply(s,[op],[h],user_request=text,travel_context={"witnessed_transfers":seen})
    except ValueError as e:return {**ck,"fixed_reply":str(e)}
    reply="\n".join(out)
    ck.update(outcomes=out,plan={"ops":[op],"verified":proof,"citations":[REF],"intrinsic_time_only":True,
              "road_scene":{"observations":reply,"location":w["location"],"minutes":0,"canonical_scene":True,
                            "trail_witnesses":{key:c["id"]},"memories":[]}})
    return ck
