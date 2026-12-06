"""Natural chat for a single known physical repair, leaving other plans to the DM."""
from engine import rules_long_cast
from engine import rules_mending
from engine import transactions
import re

from books import library
from engine.rules_mending import NAME, REF


def checkpoint(text,state,world,recent):
    card=state.get("party",{}).get("hero")
    ongoing=bool(card and card.get("long_cast",{}).get("spell")==NAME and
                 re.fullmatch(r"(?:我|我用动作|在我的回合(?:里)?|这回合|那我|我继续专注，?)*(?:继续|持续|保持|维持|接着)(?:施展|施放|施法|专注|修补|修复|念咒|用动作|我的|这个|这次|那道|把|在)?(?:.{0,12}(?:修复术|修补|施法)|修复术|专注|施法)?[。！]?",text))
    if not card or card.get("travel_separated") or not ongoing and not re.search(r"(?:施放|施展|释放|使用|用|以)(?:一次|一道|一个|一记)?[「“]?修复术",text):
        return None
    if re.search(r"[？?]|教我|请问|是什么|能不能|需要哪些|如果我|假如|改天|本来想|先不施|不(?:要)?(?:施放|施展|用)修复术|同伴|魔宠|如果.{0,15}(?:恢复魔力|还原魔法)|然后|接着|顺便|同时.{0,6}(?:买|卖|打|走|问|读)",text):return None
    if not ongoing and not state["combat"].get("active"):
        from dm import simple_cast
        if not simple_cast.quiet_scene(state,world,recent):return None
    here=world.get("location","")
    rows=rules_mending.available(state,"hero")
    named={r["name"] for r in rows if r["name"] in text}
    if ongoing and not named:named={card["long_cast"]["target"][0]}
    if len(named)>1:return None
    ref=library.read(REF)
    proof=[{"id":REF,"title":ref["title"],"quote":ref["text"].split("持续时间：立即",1)[1].strip()}]
    refs=[ref]
    if ongoing or state["combat"].get("active"):
        timing=library.read(rules_long_cast.REF);refs.append(timing)
        proof.append({"id":timing["id"],"title":timing["title"],"quote":timing["text"].split("\n",1)[1]})
    base={"state":state,"sources":refs,"recall":"","world":world,"outcomes":[],"evidence":proof,"plan":{"ops":[]}}
    if not named:
        return {**base,"fixed_reply":"修复术需要触摸实物。先指出一件已经见到的物件，检查那一处破损并确认尺寸，可以再施法。"}
    name=named.pop()
    op={"op":"cast","spell":NAME,"object":name}
    if re.search("磁石",text):op["item"]="天然磁石"
    if re.search(r"(?:拼|贴|对|合|接|并).{0,4}(?:一起|合|齐|上|拢|回)|把两半.{0,3}接",text):op["join"]=True
    candidate=[r for r in rows if r["name"]==name and r["defect"] in text]
    if len(candidate)==1:op["defect"]=candidate[0]["defect"]
    if re.search(r"恢复.{0,4}(?:魔力|充能|魔法|生命值)|补满.{0,3}(?:生命|充能)",text):
        return {**base,"fixed_reply":"修复术可以补合一处实物破损，不能恢复魔力、充能或生命值。这次尚未施法。"}
    if ongoing:
        if name!=card["long_cast"]["target"][0]:return None
        op={"op":"continue_cast"}
    try:
        results=transactions.apply(state,[op],refs,user_request=text)
    except ValueError as e:
        return {**base,"fixed_reply":str(e)}
    line="\n".join(results)
    plan={"ops":[op],"verified":proof,"citations":[h["id"] for h in refs],"intrinsic_time_only":True,
          "road_scene":{"observations":line,"location":here,"minutes":0,"canonical_scene":True,
                        "trail_witnesses":{"hero":card["id"]},"memories":[{"kind":"event","topic":name+"的修补",
                          "text":line,"witness":line,"source":"现场","audience":"hero"}]}}
    return {**base,"outcomes":results,"plan":plan,"rolls":[]}
