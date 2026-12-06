"""Table shorthand for a feint against an identified combatant and a review of current Help."""
from engine import checks
from engine import rules_effects
from engine import rules_feat_support
from engine import rules_help
from engine import transactions
import re



def pending_scene(ops,public,ctx):
    if not ops or not public or not all(o.get("op")=="abandon_help" or o in rules_help.request_ops(ops) for o in ops):
        return
    if re.search(r"然后|接着|顺便|问(?:问|道|他|她)|聊聊|说给",ctx.get("输入","")):return
    text=" ".join(public)
    return {"observations":text,"location":ctx["当前地点"],"minutes":0,"canonical_scene":True,
            "memories":[{"kind":"event","audience":"hero","topic":"现场协助","text":text,"source":"现场","witness":text}]}


def attack_order(text,state):
    if not state["combat"].get("active") or not rules_help.WORDS.search(text):return
    q=text.strip().strip("。！!").replace("，",",").replace(" ","")
    foes=[k for k in state["combat"]["actors"] if k!="hero" and not rules_feat_support.friendly(state,k)]
    allies=[k for k in state["combat"]["actors"] if k!="hero" and rules_feat_support.friendly(state,k)]
    for k in foes:
        raw=checks.actor(state,k)["name"]
        if sum(checks.actor(state,j)["name"]==raw for j in foes)!=1:continue
        enemy=re.escape(raw)
        for a in allies:
            name=re.escape(checks.actor(state,a)["name"])
            ally=f"(?:{name}|同伴)" if a=="companion" else name
            feint=rf"(?:用佯攻干扰{enemy}|用假动作干扰{enemy}|分散{enemy}(?:的)?注意力)"
            lead=rf"(?:帮|帮助|协助|让){ally}(?:能|更容易|更好地)?(?:攻击|命中)(?:它|他|她|{enemy})"
            match=re.fullmatch(rf"我?(?:用协助动作[,、]?)?({feint})[,、]?(?:来|好)?{lead}",q)
            if match:
                return {"op":"help","actor":"hero","ally":a,"target":k,"method":match.group(1)}


def checkpoint(text,state,world):
    if "hero" not in state.get("party",{}):return
    op=attack_order(text,state)
    query=bool(re.fullmatch(r"(?:我们|我|队里|队伍)(?:现在|目前)?(?:有谁在协助谁|正在协助谁|在协助谁)[？?。 ]*",text.strip()))
    if not op and not query:return
    hits,refs=rules_help.evidence()
    base={"sources":hits,"evidence":refs,"state":state,"world":world,"outcomes":[],"plan":{}}
    if query:
        unit=state["party"]["hero"]
        units=rules_effects.all_units(state)
        visible=[v for v in state.get("help_actions",[]) if v["place"]==world["location"]
                 and rules_help.still_present(v,units)
                 and (v["id"]==unit.get("id") or v["ally_id"]==unit.get("id"))]
        lines=[f"{checks.actor(state,v['actor'])['name']}正在协助{checks.actor(state,v['ally'])['name']}"+
               (f"攻击{checks.actor(state,v['target'])['name']}。" if v.get("target") else f"处理「{v['task']}」。") for v in visible]
        return {**base,"fixed_reply":"\n".join(lines) if lines else "你当前没有尚待结算的协助。"}
    try:out=transactions.apply(state,[op],hits,user_request=text)
    except ValueError as err:return {**base,"fixed_reply":str(err)}
    lines="\n".join(out)
    draft={"location":world["location"],"minutes":0,"observations":lines,"canonical_scene":True,
           "memories":[{"kind":"event","audience":"hero","topic":"佯攻协助","text":lines,"source":"现场","witness":lines}]}
    return {**base,"recall":"","outcomes":out,"rolls":[],"plan":{"ops":[op],"verified":refs,
            "citations":[h["id"] for h in hits],"road_scene":draft,"intrinsic_time_only":True}}
