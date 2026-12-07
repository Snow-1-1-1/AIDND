"""Encounter budgets from DMG 82–83; adjustments are scoped to one encounter."""
from collections import Counter
from math import ceil

MODES = {"raw": "原书标准", "adaptive": "按队伍人数适配", "story": "轻松剧情", "hardcore": "硬核挑战"}
THRESHOLDS = (
    (25,50,75,100),(50,100,150,200),(75,150,225,400),(125,250,375,500),
    (250,500,750,1100),(300,600,900,1400),(350,750,1100,1700),(450,900,1400,2100),
    (550,1100,1600,2400),(600,1200,1900,2800),(800,1600,2400,3600),(1000,2000,3000,4500),
    (1100,2200,3400,5100),(1250,2500,3800,5700),(1400,2800,4300,6400),(1600,3200,4800,7200),
    (2000,3900,5900,8800),(2100,4200,6300,9500),(2400,4900,7300,10900),(2800,5700,8500,12700))


def set_mode(state, value):
    if not isinstance(value,str) or value not in MODES:
        raise ValueError("请选择有效的战斗难度。")
    state["combat_difficulty"] = value


def participants(state, slots=None):
    party = state.get("party", {})
    levels = []
    for key, card in party.items():
        if slots is not None and key not in slots:
            continue
        if card.get("status","alive") != "alive" or card.get("away") or card.get("travel_separated"):
            continue
        level = card.get("level",1)
        levels.append(level)
        if (card.get("beast_companion") or {}).get("status") == "alive":
            levels.append(level)
    for key, card in state.get("enemies", {}).items():
        if (slots is None or key in slots) and (card.get("controller") in party or card.get("allied_mount")) and card.get("status") == "alive" and not card.get("away"):
            levels.append(card.get("level",1))
    return levels


def budget(state, slots=None):
    levels = participants(state, slots)
    rows = [THRESHOLDS[min(20,max(1,level))-1] for level in levels]
    limits = [sum(row[i] for row in rows) for i in range(4)]
    mode = state.get("combat_difficulty","raw")
    return {"档位": MODES[mode], "参战人数": len(levels), "调整后XP阈值": dict(zip(("简单","中等","困难","致命"),limits)),
            "突发遭遇参考XP区间": limits[2:] if mode=="hardcore" else limits[:2] if mode=="story" else limits[1:3],
            "建议敌人数区间": [1,max(1,len(levels))]}


def multiplier(count, party_size):
    tier = sum(count >= minimum for minimum in (2,3,7,11,15))
    return (0.5,1,1.5,2,2.5,3,4,5)[1+tier+(party_size<3)-(party_size>=6)]


def adapt(state, ids, out):
    mode = state.get("combat_difficulty","raw")
    if mode == "raw":
        return ids
    members = participants(state, ids)
    count = len(members)
    enemies = state["enemies"]
    foes = [k for k in ids if k in enemies and not enemies[k].get("allied_mount") and enemies[k].get("controller") not in state["party"]]
    if not count or not foes:
        return ids
    deadly = sum(THRESHOLDS[min(20,max(1,lv))-1][-1] for lv in members)
    def adjusted(keys):
        return sum(enemies[k].get("xp",0) for k in keys)*multiplier(len(keys),count)
    engaged = foes.copy()
    if mode != "hardcore" and count < 4 and len(foes)>=3:
        standard = sum(enemies[k].get("xp",0) for k in foes)*multiplier(len(foes),4)
        frequency = Counter(enemies[k].get("species") for k in foes)
        for k in sorted(foes, key=lambda k: (enemies[k].get("xp",0),-frequency[enemies[k].get("species")])):
            if len(engaged)==1 or adjusted(engaged)<=standard*count/4:
                break
            if enemies[k].get("legendary_max") or (frequency[enemies[k].get("species")]==1 and enemies[k].get("name")!=enemies[k].get("species")):
                continue
            engaged.remove(k)
            enemies[k].update(status="withheld",withheld=True)
    factor = 1
    if mode != "hardcore" and count<4 and adjusted(engaged)>deadly:
        factor=max(.5,deadly/adjusted(engaged))
    if count>=6:
        factor=1.25
    changed = len(engaged)!=len(foes)
    for key in engaged:
        unit=enemies[key]
        base=unit["max_hp"]
        if factor>1 or mode=="hardcore":
            if "hit_dice_max" not in unit and unit.get("species"):
                from books.library import monster
                printed=monster(unit["species"]) or {}
                unit["hit_dice_max"]=printed.get("hit_dice_max",base)
        ceiling=unit.get("hit_dice_max",base)
        hp=ceiling if mode=="hardcore" else min(ceiling,round(base*factor))
        hp=max(1,round(hp*(.7 if mode=="story" else 1)))
        if hp!=base:
            unit["encounter_base_hp"]=base
            unit["hp"]=max(1,ceil(unit["hp"]*hp/base))
            unit["max_hp"]=hp
            changed=True
    if changed:
        out.append(f"战斗难度（{MODES[mode]} · {count}人队伍）：已按本桌设置调整本场接战规模。")
    return [k for k in ids if k not in foes or k in engaged]


def restore(state):
    for unit in state.get("enemies",{}).values():
        base=unit.pop("encounter_base_hp",None)
        if base:
            unit["hp"]=ceil(unit["hp"]*base/unit["max_hp"])
            unit["max_hp"]=base


def enemy_hit(state, attacker, target):
    party=state.get("party",{})
    enemy=state.get("enemies",{}).get(attacker,{})
    return bool(enemy and not enemy.get("allied_mount") and enemy.get("controller") not in party and
                (target in party or state.get("enemies",{}).get(target,{}).get("allied_mount") or state.get("enemies",{}).get(target,{}).get("controller") in party))


def suppress_critical(state, attacker, target):
    if not enemy_hit(state,attacker,target):
        return False
    mode=state.get("combat_difficulty","raw")
    combat=state.get("combat",{})
    return mode=="story" or (mode=="adaptive" and combat.get("round")==1 and participants(state,combat.get("actors"))==[1])
