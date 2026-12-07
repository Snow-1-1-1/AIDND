


NAMES={"offer":"待选择","active":"已承接","declined":"已婉拒","partial":"已有部分实绩，尚待其余条件","proved":"已完成，待验收","consent":"已验收，待本人同意登记","waiting":"已验收，暂缓授予","awarded":"已授予","no_award":"已验收，本次未授予"}

def journal(world):
    return world.get("renown",{})

def enabled(world):
    return journal(world).get("enabled") is True

def projects(world,owner):
    return [p for p in journal(world).get("projects",[]) if p["owner"]==owner]

def public(state,world):
    hero=state.get("party",{}).get("hero",{})
    entries=projects(world,hero.get("id"))
    orgs={}
    summary=[]
    for p in entries:
        org=orgs.setdefault(p["organization"],{"name":p["organization"],"points":0,"history":[]})
        item={"organization":p["organization"],"title":p["title"],"contact":p["contact"],"status":NAMES[p["status"]]}
        if p["status"]=="partial" and p.get("joint"):
            item["requirement"]=p["joint"]["line"]
        elif p["status"]=="consent":
            item["requirement"]=p["registration"]["line"]
        summary.append(item)
        if p.get("award"):
            award=p["award"]
            org["points"]+=award["points"]
            org["history"].append({"task":p["title"],**{k:award[k] for k in ("points","basis","witness","source")}})
    return {"enabled":enabled(world),"organizations":list(orgs.values()),"projects":summary}
