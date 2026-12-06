"""Checkpoint a player's action before rolls and between model calls."""
import table_store
import copy
import json
import os
import re
import sqlite3
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from pathlib import Path

import deepseek
import director
import library
import rules
from rules_catalog import spell_details
import handbook
import player_catalog
import daily_magic
import library_trade
import quick_build
import identity_facts
import player_journal
import worldbook
import adventure_road
import adventure_lookout
import adventure_kennel
import adventure_bridge
import check_request
import party_witnesses


class Conflict(Exception):
    pass


def database():
    if table:=table_store.current.get():return table_store.path(table)
    return Path(os.environ.get("AIDM_SAVE", Path(__file__).parent / ".aidm" / "campaign.sqlite3"))


@contextmanager
def connection():
    path = database()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",",":"))


def init():
    with connection() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS game(id INTEGER PRIMARY KEY, state TEXT, world TEXT);
            CREATE TABLE IF NOT EXISTS turns(id TEXT PRIMARY KEY, input TEXT NOT NULL, stage TEXT NOT NULL,
                checkpoint TEXT NOT NULL DEFAULT '{}', message TEXT, epoch INTEGER NOT NULL DEFAULT 0);
            CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON turns((1)) WHERE stage!='done';
            CREATE TABLE IF NOT EXISTS api_calls(turn_id TEXT,stage TEXT,ms INTEGER,input INTEGER,output INTEGER,cached INTEGER,ok INTEGER);
            CREATE INDEX IF NOT EXISTS calls_by_turn ON api_calls(turn_id);
        """)
        db.execute("BEGIN IMMEDIATE")
        if "started_ms" not in {col["name"] for col in db.execute("PRAGMA table_info(turns)")}:
            db.execute("ALTER TABLE turns ADD COLUMN started_ms INTEGER")
        db.execute("INSERT OR IGNORE INTO game VALUES(1,?,?)", (dump(rules.initial()), dump(director.fresh_world())))


def recover_unfinished_hero(state):
    hero = state.get("party", {}).get("hero")
    if not isinstance(hero,dict):
        state.get("party",{}).pop("hero",None)
        if isinstance(hero,str) and hero.strip():
            state.setdefault("unfinished_hero",{}).setdefault("name",hero.strip())
    else:
        scores = hero.get("abilities")
        if (any(not isinstance(hero.get(key),str) or not hero[key].strip() for key in ("id", "name", "class", "race", "background"))
                or any(type(hero.get(key)) is not int for key in ("level","hp","max_hp","ac"))
                or not 1<=hero["level"]<=20
                or not isinstance(hero.get("inventory"),dict)
                or not isinstance(scores, dict)
                or any(type(scores.get(key)) is not int for key in rules.ABILITIES)):
            draft=state.setdefault("unfinished_hero",{})
            for key,value in state["party"].pop("hero").items():
                if key in draft and (value is None or isinstance(value,str) and not value.strip()):continue
                if key=="choices" and isinstance(draft.get(key),dict):
                    if isinstance(value,dict):draft[key].update(value)
                    continue
                draft[key]=value
        else:
            return
    for key in ("trail_fall_choice","bardic_pending","precision_pending","spell_die_pending",*rules.parry.REPLY_OPTIONS):
        state.pop(key,None)
    rules.ability_generation.recover_rolled(state)


def game(db):
    row = db.execute("SELECT state,world FROM game WHERE id=1").fetchone()
    state,world=json.loads(row["state"]),json.loads(row["world"])
    recover_unfinished_hero(state)
    for card in state["party"].values():
        inventory=card.get("inventory",{})
        for alias,name in library.AMMO_ALIASES.items():
            if alias in inventory:inventory[name]=inventory.get(name,0)+inventory.pop(alias)
        if card.get("status")=="dead":rules.end_attunement_on_death(card)
    rules.exploration_magic.migrate(state)
    import scene_doors
    scene_doors.migrate(world)
    for role,card in state["party"].items():
        rules.mending.record_visible(state,rules.mending.witnesses(world,role,card),role)
    return state,world


def messages(db, epoch, limit=None):
    sql = "SELECT id,input,message FROM turns WHERE stage='done' AND epoch=? ORDER BY rowid"
    if limit is None:
        rows = db.execute(sql,(epoch,))
        include_opening = True
    else:
        rows = list(reversed(db.execute(sql+" DESC LIMIT ?",(epoch,limit)).fetchall()))
        include_opening = len(rows)<limit
    result = [{"role":"assistant","text":director.OPENING}] if epoch==0 and include_opening else []
    for r in rows:
        result.extend([{"role":"user","text":r["input"],"action_id":r["id"]},json.loads(r["message"])])
    return result


def saw_contest(epoch,hero,left,right):
    with connection() as db:
        return bool(db.execute("""SELECT 1 FROM turns WHERE stage='done' AND epoch=?
            AND json_extract(message,'$.witnessed_for.hero')=?
            AND EXISTS(SELECT 1 FROM json_each(message,'$.rolls') WHERE value=?)
            AND EXISTS(SELECT 1 FROM json_each(message,'$.rolls') WHERE value=?) LIMIT 1""",
            (epoch,hero,left,right)).fetchone())


def witnessed_turn(action,epoch,hero):
    with connection() as db:
        return bool(db.execute("""SELECT 1 FROM turns WHERE id=? AND epoch=? AND stage='done'
            AND json_extract(message,'$.witnessed_for.hero')=?""",(action,epoch,hero)).fetchone())


def last_observation(epoch,role,character_id):
    with connection() as db:
        row=db.execute("""SELECT message FROM turns WHERE stage='done' AND epoch=?
              AND json_extract(message,'$.witness_version')=1 AND json_extract(message,'$.observation')=1
              AND (json_extract(message,?)=? OR json_extract(message,?)=?) ORDER BY rowid DESC LIMIT 1""",
              (epoch,"$.witnessed_for."+role,character_id,"$.individual_accounts."+role+".id",character_id)).fetchone()
    return json.loads(row[0]) if row else None


def pending(row):
    return {"id":row["id"],"text":row["input"],"can_discard":row["stage"] in ("new","retrieved")}


def call_totals(db,action_id):
    row=db.execute("SELECT count(*),sum(input),sum(output),sum(ms),sum(cached) FROM api_calls WHERE turn_id=?",(action_id,)).fetchone()
    return dict(zip(("calls","input_tokens","output_tokens","api_ms","cached_tokens"),(n or 0 for n in row)))


def public_progress(action_id):
    with connection() as db:
        row=db.execute("SELECT stage FROM turns WHERE id=?",(action_id,)).fetchone()
        if row is None:return None
        labels={"new":"正在查阅资料","retrieved":"正在核对行动","initiative":"正在结算场景","resolved":"正在保存回复","done":"回复已保存"}
        return {"label":labels.get(row["stage"],"正在处理行动"),"stats":call_totals(db,action_id)}


def unfinished_scam_prop(state):
    draft=state.get("unfinished_hero",{})
    choices=draft.get("choices")
    if draft.get("background")=="骗子" and isinstance(choices,dict):
        prop=choices.get("行骗道具")
        if isinstance(prop,str) and prop in rules.build.SCAM_PROPS:return prop
    return ""


def unfinished_background_kit(state):
    draft=state.get("unfinished_hero",{})
    background=draft.get("background")
    choices=draft.get("choices")
    if not isinstance(background,str) or not isinstance(choices,dict):return ""
    label={"士兵":"游戏用具","侍僧":"祈祷用品"}.get(background,"背景起始工具")
    kit=choices.get(label)
    return kit if kit in rules.build.background_kit_options(background) else ""


def unfinished_first_feat(state):
    draft=state.get("unfinished_hero",{})
    feats=draft.get("feats")
    if draft.get("race")!="变体人类" or not isinstance(feats,list) or not feats:return None
    name=feats[0]
    if not isinstance(name,str) or name not in rules.build.FEATS:return None
    choices=draft.get("choices")
    data=choices.get("专长·"+name) if isinstance(choices,dict) else None
    return {"name":name,"choices":data if isinstance(data,dict) else {}}


def unfinished_race_abilities(state):
    draft=state.get("unfinished_hero",{})
    choices=draft.get("choices")
    race=draft.get("race")
    if race not in ("半精灵","变体人类") or not isinstance(choices,dict):return []
    picks=choices.get("种族属性加值")
    if not isinstance(picks,list) or len(picks)!=2 or picks[0]==picks[1]:return []
    if not all(isinstance(key,str) and key in rules.ABILITIES for key in picks):return []
    return [] if race=="半精灵" and "cha" in picks else picks


def unfinished_extra_languages(state):
    draft=state.get("unfinished_hero",{})
    provenance=draft.get("creation_languages")
    choices=draft.get("choices")
    picks=provenance.get("selected") if isinstance(provenance,dict) else None
    if picks is None and isinstance(choices,dict):picks=choices.get("额外语言")
    if not isinstance(picks,list) or not all(isinstance(n,str) and n in rules.build.LANGUAGES for n in picks):return []
    return list(dict.fromkeys(picks))


def unfinished_class_skills(state):
    draft=state.get("unfinished_hero",{})
    job=draft.get("class")
    choices=draft.get("choices")
    if not isinstance(job,str) or job not in rules.CLASS or not isinstance(choices,dict):return []
    picks=choices.get("职业技能")
    count,allowed=rules.CLASS[job][-2:]
    pool=rules.SKILL if allowed=="*" else allowed.split()
    if not isinstance(picks,list) or len(picks)!=count or not all(isinstance(s,str) and s in pool for s in picks):return []
    return picks if len(set(picks))==count else []


def unfinished_race_skills(state):
    draft=state.get("unfinished_hero",{})
    choices=draft.get("choices")
    count={"半精灵":2,"变体人类":1}.get(draft.get("race")) if isinstance(draft.get("race"),str) else None
    picks=choices.get("种族技能") if isinstance(choices,dict) else None
    if not isinstance(picks,list) or len(picks)!=count:return []
    if not all(isinstance(skill,str) and skill in rules.SKILL for skill in picks):return []
    return picks if len(set(picks))==count else []


def unfinished_racial_cantrip(state):
    draft=state.get("unfinished_hero",{})
    spells=draft.get("racial_spells")
    if draft.get("race")!="高等精灵" or not isinstance(spells,dict):return ""
    wizard=rules.tables()[0]["法师"]
    picks=[name for name,rank in spells.items() if type(rank) is int and rank==0 and wizard.get(name)==0]
    return picks[0] if len(picks)==1 else ""


def unfinished_dwarf_tool(state):
    draft=state.get("unfinished_hero",{})
    choices=draft.get("choices")
    if draft.get("race") not in ("丘陵矮人","山地矮人") or not isinstance(choices,dict):return ""
    picks=choices.get("矮人工艺")
    if not isinstance(picks,list) or len(picks)!=1:return ""
    tool="泥瓦匠工具" if picks[0]=="石匠工具" else picks[0]
    return tool if tool in quick_build.DWARF_TOOLS else ""


def unfinished_ancestors(state):
    draft=state.get("unfinished_hero",{})
    choices=draft.get("choices")
    result={}
    if not isinstance(choices,dict):return result
    race=choices.get("龙族先祖")
    if draft.get("race")=="龙裔" and isinstance(race,str) and race in rules.build.DRAGONS:
        result["ancestry"]=race
    lineage=choices.get("巨龙先祖")
    if draft.get("class")=="术士" and draft.get("subclass")=="龙族血脉" and isinstance(lineage,list) and len(lineage)==1:
        if isinstance(lineage[0],str) and lineage[0] in rules.build.DRAGONS:result["dragonAncestor"]=lineage[0]
    return result


def unfinished_knowledge_blessing(state):
    import knowledge_domain
    draft=state.get("unfinished_hero",{})
    choices=draft.get("choices")
    if draft.get("class")!="牧师" or draft.get("subclass")!="知识领域" or not isinstance(choices,dict):return {}
    result={}
    for label,field,allowed in ((knowledge_domain.BLESSING,"blessingSkills",knowledge_domain.BLESSING_SKILLS),
                                (knowledge_domain.LANGUAGE_CHOICE,"blessingLanguages",rules.build.LANGUAGES)):
        picks=choices.get(label)
        if isinstance(picks,list) and len(picks)==2 and picks[0]!=picks[1] and all(isinstance(p,str) and p in allowed for p in picks):
            result[field]=picks
    return result


def unfinished_class_spells(state):
    draft=state.get("unfinished_hero",{})
    spells=draft.get("spells")
    job=draft.get("class")
    divine=job in ("牧师","德鲁伊")
    if divine and spells is None and isinstance(draft.get("prepared"),list):spells=[]
    if job not in ("法师","吟游诗人","邪术师","术士") and not divine or not isinstance(spells,list):return {}
    pool=rules.spells_for({"class":job,"subclass":draft.get("subclass") if job=="邪术师" and isinstance(draft.get("subclass"),str) else ""})
    canonical=(rules.SPELL_ALIAS.get(s,s) for s in spells if isinstance(s,str))
    book=list(dict.fromkeys(s for s in canonical if pool.get(s) in (0,1)))
    result={"spell":book}
    prepared=draft.get("prepared")
    if divine:
        subclass=draft.get("subclass")
        domain=rules.DOMAIN.get(subclass,"").split()[:2] if job=="牧师" and isinstance(subclass,str) else []
        daily=prepared if isinstance(prepared,list) else book
        selected=[rules.SPELL_ALIAS.get(s,s) for s in daily if isinstance(s,str)]
        leveled=list(dict.fromkeys(s for s in selected if pool.get(s)==1 and s not in domain))
        return {"spell":[s for s in book if pool[s]==0]+leveled,
                "noDailySpells":isinstance(prepared,list) and not leveled}
    if job=="法师" and isinstance(prepared,list) and all(isinstance(s,str) for s in prepared):
        daily=[rules.SPELL_ALIAS.get(s,s) for s in prepared]
        if all(s in book and pool[s]==1 for s in daily):result["prepared"]=list(dict.fromkeys(daily))
    return result


def snapshot():
    import renown
    with connection() as db:
        state, world = game(db)
        row = db.execute("SELECT * FROM turns WHERE stage!='done'").fetchone()
        chat = party_witnesses.player_messages(messages(db,world["epoch"]))
        notes = player_journal.notebook(world,chat)
        return {"id":(table_store.current.get() or {}).get("id","local"),"campaign_id":world.get("campaign_id","lost_mine"),"party":public_party(state),"location":world["location"],"minutes":world["elapsed"],"rules_minutes":state["minutes"],
                "unfinished_hero_name":state.get("unfinished_hero",{}).get("name",""),
                "unfinished_ability_allocation":rules.ability_generation.recover_fixed(state),
                "unfinished_hero_choices":{k:v for k,v in state.get("unfinished_hero",{}).items()
                                           if k in ("race","class","background","subclass","style") and isinstance(v,str) and v
                                           and (k!="style" or (state["unfinished_hero"].get("class")=="战士" and v in rules.build.FIGHTER_STYLE_REFS))},
                "unfinished_scam_prop":unfinished_scam_prop(state),
                "unfinished_background_kit":unfinished_background_kit(state),
                "unfinished_first_feat":unfinished_first_feat(state),
                "unfinished_race_abilities":unfinished_race_abilities(state),
                "unfinished_race_skills":unfinished_race_skills(state),
                "unfinished_class_skills":unfinished_class_skills(state),
                "unfinished_extra_languages":unfinished_extra_languages(state),
                "unfinished_racial_cantrip":unfinished_racial_cantrip(state),
                "unfinished_dwarf_tool":unfinished_dwarf_tool(state),
                "unfinished_ancestors":unfinished_ancestors(state),
                "linguist_ruling":state.get("linguist_ruling"),
                "unfinished_knowledge_blessing":unfinished_knowledge_blessing(state),
                "unfinished_class_spells":unfinished_class_spells(state),
                "ability_drafts":{k:rules.ability_generation.pending(state,k) for k in ("hero","companion") if state.get("pending_abilities",{}).get(k)},
                "combat":public_combat(state), "journal":[n["text"]+(" · 本次亲历 · "+n["place"] if n["place"] else "") for n in notes],
                "active_rules":[{"label":r["public_label"],"until":r.get("until")} for r in state.get("book_bindings",{}).values()
                                if r.get("viewer") and r["viewer"]==state["party"].get("hero",{}).get("id") and r.get("public_label")],
                "notebook":notes,"messages":chat,"pending":pending(row) if row else None,"renown":renown.public(state,world)}


def public_party(state):
    from rules_spells import active_affinity
    fields = set(("id name race class background subclass level xp hp max_hp temp_hp ac abilities skills saves inventory "
                  "status conditions concentration resources slots slot_max spells prepared racial_spells domain_spells "
                  "features expertise adept_elements speed hit_die hit_dice death_success death_fail armor shield fighting_style attuned worn_magic item_charges book_progress "
                  "roleplay inspiration inspiration_reason inspiration_plan weapon_bonds knight_spell_origins ability_generation").split())
    result = {}
    for key,card in state["party"].items():
        rules.build.grant_save_proficiencies(card)
        sheet = {k:v for k,v in card.items() if k in fields}
        if card.get("concentration")=="剑刃护壁" and (wall:=card.get("blade_barrier")):
            sheet["blade_barrier"]={**wall,"remaining_seconds":max(0,round(60*(card["concentration_until"]-state["minutes"])))}
        if (casting:=card.get("long_cast")) and casting["spell"]==rules.long_cast.PRAYER:
            battle=state["combat"]
            targets=[state["party"][t]["name"] if t in state["party"] else "其他目标" for t in casting["target"]]
            sheet["prayer_progress"]={"actions":casting["actions"],"required":casting["required"],"targets":targets,
                "can_continue":bool(key=="hero" and (not battle.get("active") or battle["order"][battle["index"]]==key
                                    and casting["last_round"]!=battle["round"] and casting["actions"]<casting["required"]
                                    and rules.turn_budget(state,key).get("action",0)>0))}
        if card.get("transcriptions"):sheet["transcriptions"]=card["transcriptions"][-8:]
        sheet.update(rules.forms.sheet(card))
        if spectral:=rules.mage_hand.public(state,key):sheet["mage_hand"]=spectral
        if devices:=rules.gnomes.visible(state,key):sheet["tinker_devices"]=devices
        if projects:=rules.rules_downtime.sheet(card):
            if key=="companion":rules.rules_downtime.research.shared_notes(state,card,projects)
            sheet["downtime_projects"]=projects
        mount=state["enemies"].get(card.get("mounted_on"))
        if mount and mount.get("mount_rider")==card["id"]:
            sheet["mount"]={k:mount[k] for k in ("name","species","hp","max_hp","status") if k in mount}
        if card.get("oath_atonement"):
            rec=card["oath_atonement"]
            sheet.update(alignment=card.get("alignment",""),deity=card.get("deity",""),
                         oath_atonement={k:rec[k] for k in ("stage","oath","trial","criterion","risk","deity","source") if k in rec})
            sheet["oath_atonement"]["status"]=rules.oath_atonement.LABELS[rec["stage"]]
        if card["level"]<20:
            sheet["next_level_xp"] = library.xp_thresholds()[card["level"]]
        sheet["effects"] = [{k:v for k,v in e.items() if k in ("name","until")} for e in card.get("effects",[])]
        if key=="hero" and (curse:=rules.hexes.sheet(state,key)):sheet["effects"].append(curse)
        sheet.update(player_catalog.view(card,combat=state.get("combat",{})))
        if card.get("subclasses",{}).get("术士")=="龙族血脉" and card.get("class_levels",{}).get("术士",0)>=14:
            sheet["dragon_wings"]={"extended":bool(card.get("dragon_wings")),"speed":rules.effects.speed(card) if card.get("dragon_wings") else 0,
                                    "source":"phb:r103-114"}
        if affinity:=active_affinity(card,state["minutes"]):
            sheet["resistances"]=list(dict.fromkeys([*sheet.get("resistances",[]),affinity["element"]]))
            sheet["affinity_resistance"]={"element":affinity["element"],"remaining_minutes":round(affinity["until"]-state["minutes"],3),
                                          "source":"phb:r103-0"}
        if half:=rules.bardic.jack_bonus(card):
            sheet["jack_of_all_trades"]={"bonus":half,"source":rules.bardic.JACK_SOURCE}
        if (card.get("last_short_rest_at")==state["minutes"] and card["status"]=="alive"
                and not state["combat"].get("active") and card.get("hit_dice",0)>0):
            song=card.get("rest_song",{})
            sheet["short_rest_recovery"]={"song_die":song.get("die") if song.get("minute")==state["minutes"] else None}
        sheet.update(rules.primal.sheet(state,key))
        sheet.update(rules.barbarian_instinct.sheet(state,key))
        sheet.update(rules.exploration_magic.dancing.sheet(state,key))
        sheet.update(rules.spell_d4.sheet(state,key))
        import knowledge_domain
        sheet.update(knowledge_domain.sheet(card))
        from rules_catalog import ABILITY_NAMES
        sheet["base_save_modifiers"]={ability:knowledge_domain.base_save_modifier(card,ability) for ability in ABILITY_NAMES}
        sheet["base_skill_modifiers"]={skill:knowledge_domain.base_skill_modifier(card,skill) for skill in rules.SKILL}
        tools=list(card.get("tools",[]))
        borrowed=knowledge_domain.current(card)
        if borrowed and borrowed.get("kind")=="tool" and borrowed["until"]>state["minutes"]:
            tools.append(borrowed["subject"])
        sheet["tool_training_bonuses"]={name:knowledge_domain.check_bonus(card,None,None,name,False)
                                       for name in dict.fromkeys(tools)}
        if reading:=rules.thoughts.sheet(state,key):sheet["thoughts"]=reading
        if familiar:=rules.familiars.sheet(state,key):sheet["familiar"]=familiar
        result[key] = sheet
    return result


def public_combat(state):
    combat = state.get("combat") or {}
    if not combat.get("active"):
        return {}
    order=combat["order"]
    current=order[combat["index"]]
    party=state["party"]
    familiars=rules.familiars.units(state)
    beasts=rules.beasts.units(state)
    positions=combat.get("positions",{})
    rows=[]
    sounds=set()
    active=None
    # Beast companions act on their owner's initiative without their own slot.
    lineup=[]
    for key in order:
        lineup.append(key)
        lineup.extend(p for p,beast in beasts.items() if p in combat.get("actors",[]) and
                      p not in order and beast.get("owner")==key)
    for key in lineup:
        card=rules.actor(state,key)
        ally=key in party or key in familiars or key in beasts or bool(card.get("allied_mount"))
        if card.get("banished"):continue
        point=positions.get(key)
        distance=rules.distance(state,"hero",key) if "hero" in positions and point is not None else None
        if not ally:
            if "hero" not in party or distance is None:
                continue
            if (rules.hiding.hidden_from(state,key,"hero") or
                    not rules.conditions.sees_unit(state,"hero",key,distance)):
                if rules.hiding.hears_position(state,"hero",key):
                    sounds.add(point)
                continue
        hp=card["hp"]
        maximum=card["max_hp"]
        out=hp<=0 or card.get("status") in {"escaped","dead"}
        wound="倒地/出局" if out else "未受伤" if hp>=maximum else "重伤" if hp*2<=maximum else "轻伤"
        role=(key if key in party else "familiar" if key in familiars
              else "beast" if key in beasts else "mount" if ally else "opponent")
        slot=role if role in ("hero","companion") else f"unit-{len(rows)+1}"
        row={"slot":slot,"role":role,"ally":ally,"name":card["name"],"position":point,
             "distance":distance,"wound":wound,"out":out,"surprised":key in combat.get("surprised",[]),
             "conditions":sorted(rules.conditions.all_names(card)&(set(rules.conditions.PAGES)|{"驱散"}))}
        if ally:
            row.update(hp=hp,max_hp=maximum,temp_hp=card.get("temp_hp",0))
            if "飞行术" in rules.conditions.all_names(card):row["conditions"].append("飞行术")
            if card.get("dragon_wings"):row["conditions"].append("龙翼展开")
        if isinstance(point,(list,tuple)):
            xyz=rules.exploration_magic.coords(point)
            row.update(position=xyz[0],height=xyz[2])
        rows.append(row)
        if key==current:active=slot
    # Only count the hero's own initiative rolls to identify successive encounters.
    prefix=party.get("hero",{}).get("name","")+" 先攻："
    encounter=sum(r.get("text","").startswith(prefix) for r in state.get("rolls",[]))
    view={"round":combat["round"],"encounter":encounter,"units":rows,"sounds":sorted(sounds),
          "active_slot":active,"active":current if current in party else
          "mount" if state["enemies"].get(current,{}).get("allied_mount") else "opponent" if active else None}
    if current in party:
        budget=combat.get("budgets",{}).get(current,{})
        view["budget"]={k:budget[k] for k in ("action","bonus","reaction","feet","haste","attacks") if k in budget}
    return view


def npc_step(ctx, ck, recent=()):
    """Settle exactly one independent initiative slot before checkpointing."""
    state = ck["state"]
    if rules.parry.pending_type(state):return False
    c = state.get("combat", {})
    if not c.get("active"):
        return False
    key = c["order"][c["index"]]
    party_lives = any(state["party"][k]["status"] in ("alive","dying") for k in c["actors"] if k in state["party"])
    hostile_lives = any(state["enemies"][k]["status"]=="alive" and not state["enemies"][k].get("allied_mount") for k in c["actors"] if k in state["enemies"])
    if worldbook.is_lost(state) and adventure_road.defeat(state,ck["outcomes"]):return False
    if not party_lives or not hostile_lives:
        ck["outcomes"].extend(rules.apply(state,[{"op":"end_combat"}],ck["sources"]))
        return False
    surprised=key in c.get("surprised",[])
    may_rage=surprised and rules.barbarian_instinct.can_open(state,key)
    if (key=="hero" and (not surprised or may_rage)) or ck.get("npc_steps",0)>=2*len(c["order"]):
        return False
    ctx={**ctx,"本单位亲历":party_witnesses.dialogue(recent,state,key)}
    feedback = ""
    start = len(state["rolls"])
    for attempt in range(3):
        try:
            if ck.get("plan",{}).get("road_scene"):ctx["road_scene"]=True
            turned=rules.conditions.origins(rules.actor(state,key),"驱散")
            if turned and not surprised:
                direction=1 if c["positions"][key]>=c["positions"].get(turned[0]["caster_id"],0) else -1
                speed=rules.effects.speed(rules.actor(state,key))
                ops=[{"op":"use","actor":key,"name":"疾走"},{"op":"move","actor":key,"feet":direction*(c["budgets"][key]["feet"]+speed)}] if speed and attempt==0 else [{"op":"use","actor":key,"name":"回避"}]
            else:
                ops = director.npc_actions(ctx,state,key,feedback) if attempt<2 and (not surprised or may_rage) else []
            if state.get("hiding"):ops=rules.hiding.npc_actions(state,key,ops)
            outcomes = rules.apply(state,ops+[{"op":"turn"}],ck["sources"],travel_context={
                "help_decisions":rules.cooperation.review(state,ops,ctx),"group_witnesses":ctx.get("团体行动的在场见证",[])})
            rules.cooperation.cite(ops,state["rolls"][start:],ck.setdefault("plan",{}),ck["sources"])
            if surprised and not any(o.get("op")=="feature" and o.get("name")=="狂暴" for o in ops):
                outcomes.insert(0,rules.actor(state,key)["name"]+"受突袭，直到本次回合结束才恢复反应。")
            if key in state["enemies"] and not rules.parry.pending_type(state):state["enemies"][key].pop("mount_orders",None)
            break
        except ValueError as exc:
            feedback = str(exc)
    else:
        raise deepseek.ModelError("先攻行动需要重试："+feedback)
    ck["npc_steps"] = ck.get("npc_steps",0)+1
    ck["outcomes"].extend(outcomes)
    ck["rolls"].extend(state["rolls"][start:])
    return True


def start(action_id, text):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        r = db.execute("SELECT * FROM turns WHERE id=?",(action_id,)).fetchone()
        if r:
            if r["input"]!=text:
                raise Conflict("同一行动编号已用于另一段输入。")
            return
        if db.execute("SELECT 1 FROM turns WHERE stage!='done'").fetchone():
            raise Conflict("请先继续或撤回待完成的行动。")
        db.execute("INSERT INTO turns(id,input,stage,started_ms) VALUES(?,?,'new',?)",(action_id,text,time.time_ns()//1_000_000))


def cancel(action_id):
    with connection() as db:
        cur = db.execute("DELETE FROM turns WHERE id=? AND stage IN ('new','retrieved')",(action_id,))
        if not cur.rowcount:
            raise Conflict("行动已开始结算，请继续该回合。")


def advance(action_id, old, new, checkpoint):
    with connection() as db:
        cur = db.execute("UPDATE turns SET stage=?,checkpoint=? WHERE id=? AND stage=?",
                         (new,dump(checkpoint),action_id,old))
        if not cur.rowcount:
            raise Conflict("行动状态已改变，请刷新。")


def own_turn_boundary(request):
    boundary=r"(?:直到|直至|等到)(?:再次|重新|又|下一次)?轮到(?:我|主角)(?:的回合|行动)?"
    if not re.search(boundary,request):return False
    rest=re.sub(boundary,"",request)
    return not re.search(r"等(?:待|候|到|上)|小时|分钟|休息|旅行|赶路|行军|停留|抄写|搜索|施法仪式",rest)


def reconcile_action_time(plan,request,now=None):
    import spell_copy
    spell_copy.reconcile(plan,request)
    if any(o.get("op")=="equip" and "armor" in o for o in plan["ops"] if isinstance(o,dict)):
        for op in plan["ops"]:
            if op.get("op")=="advance":
                extra=op.get("additional_for")
                if not isinstance(extra,str) or extra not in request or not re.search(r"等(?:待|候|上)|赶路|旅行|用餐|停留",extra):
                    raise ValueError("穿脱甲由引擎按类别直接计时。另有独立活动时，请引用玩家的额外活动原话。")
        if all(o.get("op")=="equip" for o in plan["ops"]):plan["intrinsic_time_only"]=True
    if any(o.get("op")=="prepare" for o in plan["ops"] if isinstance(o,dict)):
        for op in plan["ops"]:
            if op.get("op")=="advance":
                extra=op.get("additional_for")
                if not isinstance(extra,str) or len(extra.strip())<3 or extra not in request or not re.search("等(?:待|候|上)|赶路|旅行|用餐|读信|停留",extra):
                    raise ValueError("更换准备法术由引擎计时。另有独立活动时，请引用玩家安排该活动的原话。")
        if all(o.get("op") in {"rest","prepare"} for o in plan["ops"]):plan["intrinsic_time_only"]=True
    if any(o.get("op")=="recuperate" for o in plan["ops"] if isinstance(o,dict)):
        rules.recuperation.guard(plan["ops"],request)
        plan["intrinsic_time_only"]=True
    if any(o.get("op")=="downtime" for o in plan["ops"] if isinstance(o,dict)):
        rules.rules_downtime.guard_batch(plan,request,now)
    """Casting and rests advance the rules clock inside their own operation."""
    rules.rules_travel.reject_clock_only(plan["ops"],request)
    rules.rules_supplies.guard_plan(plan["ops"],request)
    rules.divination.guard_plan(plan["ops"],request)
    if any(o.get("op")=="travel" for o in plan["ops"] if isinstance(o,dict)):
        rules.rules_travel.reconcile_time(plan,request)
    included=[]
    for op in plan["ops"]:
        if not isinstance(op,dict) or op.get("when"):continue
        if op.get("op") in {"cast","revive"}:
            spell=rules.SPELL_ALIAS.get(op.get("spell"),op.get("spell"))
            timing=spell_details().get(spell,{}).get("time","")
            minutes=rules.casting_minutes(timing,op.get("ritual"))
            if minutes:included.append(minutes)
        elif op.get("op")=="rest" and op.get("kind") in {"short","long"}:
            included.append(60 if op["kind"]=="short" else 480)
    if not included:return
    matches={*included,sum(included)}
    matches.update(int(m) for m in tuple(matches) if m!=int(m))
    separate=re.search(r"(?:另[外行]?|额外|再|继续|先|然后|之后|以后|接着)[，、\s]*(?:原地)?(?:等候|等上|等待|等|停留|赶路|旅行|行军|巡逻|搜寻|搜索|抄写|练习|交谈.{0,4}(?:分钟|小时))",request)
    result=[]
    for op in plan["ops"]:
        if op.get("op")!="advance" or op.get("minutes") not in matches or op.get("when"):
            result.append(op);continue
        quote=op.get("additional_for")
        same_activity=r"(?:(?:我|也|愿意|可以|总共|为此|多|花费|用时|耗时|花|用|需要|等候?)*[\d.一二三四五六七八九十百半个]+(?:分钟|小时))|(?:.*(?:施法|施放|仪式|长休|短休|休息)(?:所需|需要|耗时|用时|共|的)?[\d.一二三四五六七八九十百半个]+(?:分钟|小时))"
        if isinstance(quote,str) and len(quote.strip())>=2 and quote.strip() in request and not re.fullmatch(same_activity,quote.strip(" 。。，")):
            result.append(op);continue
        quoted_duration=isinstance(quote,str) and quote.strip() in request and re.search(r"施法|施放|仪式|长休|短休",quote)
        if separate and not quoted_duration:
            raise ValueError("施法或休息本身已计时。另有同样长的独立活动时，请用 advance.additional_for 引用玩家安排额外活动的原话。")
        plan["intrinsic_time_only"]=True
    plan["ops"]=result


def plain_short_rest(text):
    return bool(re.fullmatch(r"(?:我们|我和同伴|我与同伴|全队|队伍|大家|我)?(?:一起)?(?:在这里|在原地|就地)?(?:进行|开始|完成|来)?(?:一次|一个小时的?|一小时的?|1小时的?)?短休(?:息)?(?:一个小时|一小时|1小时)?",text.strip(" 。！!")))


def affinity_duration_reply(text,state,world):
    match=re.fullmatch(r"(我|主角|同伴|队友)?(?:的)?元素亲和(?:的)?(?:抗性)?(?:现在)?(?:还能持续多久|还剩(?:多长时间|多久|多少分钟)|还在吗|到期了吗)",text.strip(" 。？！!?"))
    if not match:return
    from rules_spells import active_affinity
    key="companion" if match[1] in ("同伴","队友") else "hero"
    card=state["party"].get(key)
    hit=library.read("phb:r103-0")
    quote=next(line for line in hit["text"].splitlines() if "1 小时" in line)
    if not card:reply="当前还没有这个位置的角色卡。"
    elif effect:=active_affinity(card,state["minutes"]):
        remaining=round(effect["until"]-state["minutes"],3)
        reply=f"{card['name']}的元素亲和仍在生效，{effect['element']}抗性还剩 {remaining:g} 分钟。"
    else:reply=f"{card['name']}当前没有生效的元素亲和抗性。"
    return {"sources":[hit],"state":state,"world":world,"plan":{},"outcomes":[],
            "evidence":[{"id":hit["id"],"title":hit["title"],"quote":quote}],"fixed_reply":reply}


def dragon_ancestor_reply(text,state,world):
    question=text.strip(" 。？！!?")
    match=re.fullmatch(r"(我|同伴|队友)的巨龙先祖(?:是什么(?:龙)?|是哪(?:种|条)龙)?(?:[，,、 ]*(?:对应|关联)(?:的)?(?:是什么|什么|哪种)伤害(?:类型)?)?",question)
    if not match:return
    card=state["party"].get("hero" if match[1]=="我" else "companion")
    hit=library.read("phb:r102-1563")
    table=hit["text"].splitlines()
    rows={parts[0]+"龙":line for line in table if len(parts:=line.split())==3 and parts[1].isascii()}
    quote="龙种 伤害类型"
    if not card:reply="当前没有对应的角色卡。"
    elif card.get("subclasses",{}).get("术士")!="龙族血脉":
        reply=f"{card['name']}尚未取得术士的巨龙先祖特性。"
    else:
        chosen=card.get("choices",{}).get("巨龙先祖",[])
        if len(chosen)==1 and chosen[0] in rows:
            quote=rows[chosen[0]]
            reply=f"{card['name']}的巨龙先祖是{chosen[0]}，对应的伤害类型是{quote.split()[-1]}。"
        else:reply=f"{card['name']}的角色卡尚未记录可核对的龙种。"
    return {"sources":[hit],"state":state,"world":world,"plan":{},"outcomes":[],
            "evidence":[{"id":hit["id"],"title":hit["title"],"quote":quote}],"fixed_reply":reply}


def draconic_resilience_reply(text,state,world):
    match=re.fullmatch(r"(我|同伴|队友)?(?:现在)?(?:的)?龙族体魄(?:是什么|有什么效果|怎么计算|加了多少生命值|解锁了吗)?",text.strip(" 。？！!?"))
    if not match:return
    card=state["party"].get("companion" if match[1] in ("同伴","队友") else "hero")
    hit=library.read("phb:r102-1756")
    quote=hit["text"].split("\n",2)[2].rsplit("。",1)[0]+"。"
    reply=quote
    if card:
        levels=card.get("class_levels",{})
        if card.get("subclasses",{}).get("术士")=="龙族血脉":
            reply+=f"\n{card['name']}有 {levels['术士']} 个术士等级，龙族体魄共增加 {levels['术士']} 点生命值上限。"
            reply+=f"当前 AC 为 {sum(v for _,v in rules.ac_components(card))}。"
        else:reply+=f"\n{card['name']}尚未取得龙族体魄。"
    return {"sources":[hit],"state":state,"world":world,"plan":{},"outcomes":[],
            "evidence":[{"id":hit["id"],"title":hit["title"],"quote":quote}],"fixed_reply":reply}


def dragon_wings_reply(text,state,world):
    match=re.fullmatch(r"(?:让)?(我|主角|同伴|队友)?(?:用(?:一个)?附赠动作)?(展开|张开|收起|解散)(?:我的|自己的)?龙翼",text.strip(" 。！!"))
    if not match:return
    actor="companion" if match[1] in ("同伴","队友") else "hero"
    hit=library.read("phb:r103-114")
    proof={"id":hit["id"],"title":hit["title"],"quote":hit["text"].split("\n",2)[2].strip()}
    op={"op":"feature","name":"龙翼","actor":actor,"mode":"extend" if match[2] in ("展开","张开") else "dismiss"}
    try:out=rules.apply(state,[op],[hit],user_request=text)
    except ValueError as exc:out=[str(exc)]
    return {"sources":[hit],"state":state,"world":world,"plan":{},"outcomes":out,"evidence":[proof],"fixed_reply":"\n".join(out)}


def flexible_casting_reply(text,state,world):
    if state["combat"].get("active"):return
    line=text.strip(" 。！!")
    subject=r"(我|同伴|队友)?(?:使用灵活施法[，, ]*)?"
    slot=r"(?:一个|一枚)?([一二两三四五六七八九1-9])环(法术位|契约位)"
    create=re.fullmatch(subject+r"(?:用术法点(?:来)?(?:创造|生成|换取|换成)|把术法点换成)"+slot,line)
    convert=re.fullmatch(subject+r"(?:把|将|消耗)"+slot+r"(?:换成|转为|转换为|换取)术法点",line)
    match=create or convert
    if not match or (create and match[3]=="契约位"):return
    rank=match[2].replace("两","二")
    rank=int(rank) if rank.isdigit() else "一二三四五六七八九".index(rank)+1
    actor="companion" if match[1] in ("同伴","队友") else "hero"
    op={"op":"feature","actor":actor,"name":"灵活施法","mode":"create" if create else "convert","rank":rank,"pact":match[3]=="契约位"}
    sources=[library.read(sid) for sid in ("phb:r101-1316","phb:r101-1534")]
    proofs=[{"id":h["id"],"title":h["title"],"quote":h["text"].split("\n",2)[2].strip()} for h in sources]
    try:out=rules.apply(state,[op],sources,user_request=text)
    except ValueError as exc:out=[str(exc)]
    return {"sources":sources,"state":state,"world":world,"plan":{},"outcomes":out,"evidence":proofs,"fixed_reply":"\n".join(out)}


def potion_reply(text,state,world):
    potion=r"(?P<item>(?:普通|高等|强效|极效)?治疗药水)"
    match=re.fullmatch(r"(我|主角|同伴|队友)?(?:喝下|喝掉|饮用|喝)(?:背包里?的|我的)?(?:一瓶|一份)?"+potion,text.strip(" 。！!"))
    feed=re.fullmatch(r"(我|主角|同伴|队友)?(?:给|向)?(我|主角|同伴|队友)喂(?:下|服)?(?:一瓶)?"+potion,text.strip(" 。！!"))
    if not (match or feed):return
    actor="companion" if (match or feed)[1] in ("同伴","队友") else "hero"
    item=(match or feed)["item"].removeprefix("普通")
    if item=="治疗药水":
        hit=library.lookup(item,["campaign"],1)[0]
        quote=next(line for line in hit["text"].splitlines() if "饮用此药水" in line)
    else:
        hit=library.read("dmg:r140-923")
        quote=next(line for line in hit["text"].splitlines() if line.startswith(item+" "))
    op=dict(op="drink_healing_potion",actor=actor,item=item,source=hit["id"])
    if feed:op["target"]="companion" if feed[2] in ("同伴","队友") else "hero"
    try:out=rules.apply(state,[op],[hit],user_request=text)
    except ValueError as exc:out=[str(exc)]
    sources=[hit]
    evidence=[{"id":hit["id"],"title":hit["title"],"quote":quote}]
    if feed:
        page=library.read("phb:p153")
        timing=re.search(r"喝药或者喂人喝药需要使用一\s*个\s*动作。",page["text"])
        if timing:
            sources.append(page)
            evidence.append({"id":page["id"],"title":page["title"],"quote":timing[0]})
    return {"sources":sources,"state":state,"world":world,"plan":{},"outcomes":out,
            "evidence":evidence,"fixed_reply":"\n".join(out)}


def staff_armor_reply(text,state,world):
    match=re.fullmatch(r"(我|同伴|队友)?(?:使用|用|举起)防护法杖[，, ]*(?:给自己|为自己|对自己)?施[放展]法师护甲",text.strip(" 。！!"))
    request=re.fullmatch(r"我(?:请|让|拜托)(?:同伴|队友)(?:使用|用|举起)防护法杖[，, ]*(?:给我|为我|对我)施[放展]法师护甲",text.strip(" 。！!"))
    shield=re.fullmatch(r"(我|同伴|队友)?(?:使用|用|举起)防护法杖[，, ]*(?:给自己|为自己|对自己)?施[放展]护盾术",text.strip(" 。！!"))
    if not (match or request or shield):return
    key="companion" if request or (match or shield)[1] in ("同伴","队友") else "hero"
    hit=library.lookup("防护法杖",["campaign"],1)[0]
    spell=handbook.spell_references("护盾术")[0] if shield else library.read(rules.mage_armor.REF)
    op=dict(op="staff_shield" if shield else "staff_mage_armor",actor=key,item="防护法杖",source=hit["id"])
    if request:op.update(target="hero",willing_targets=["hero"])
    try:out=rules.apply(state,[op],[hit,spell],user_request=text)
    except ValueError as exc:out=[str(exc)]
    quote=next(line for line in hit["text"].splitlines() if "法师护甲" in line and "充能" in line)
    quotes=[quote]
    if any(line.startswith("充能耗尽：") for line in out):
        quotes.extend(line for line in hit["text"].splitlines() if "最后一次充能" in line)
    return {"sources":[hit,spell],"state":state,"world":world,"plan":{},"outcomes":out,
            "evidence":[{"id":hit["id"],"title":hit["title"],"quote":line} for line in quotes],"fixed_reply":"\n".join(out)}


def pearl_reply(text,state,world):
    match=re.fullmatch(r"(我|同伴|队友)?(?:使用|用|启动|激活)法力再生珍珠[，, ]*(?:来)?恢复(?:一个)?(?:已消耗的)?([一二三四五六七八九1-9])环(契约位|契约法术位|法术位)",text.strip(" 。！!"))
    if not match or state["combat"].get("active"):return
    key="companion" if match[1] in ("同伴","队友") else "hero"
    rank=int(match[2]) if match[2].isdigit() else "一二三四五六七八九".index(match[2])+1
    hit=library.read("dmg:p138-s5:1")
    proof={"id":hit["id"],"title":hit["title"],"quote":hit["text"].split("\n",2)[2].strip()}
    op={"op":"pearl_of_power","item":"法力再生珍珠","actor":key,"rank":rank,"source":hit["id"],"pact":"契约" in match[3]}
    try:out=rules.apply(state,[op],[hit],user_request=text)
    except ValueError as exc:out=[str(exc)]
    return {"sources":[hit],"state":state,"world":world,"plan":{},"outcomes":out,"evidence":[proof],"fixed_reply":"\n".join(out)}


def hit_die_reply(text,state,world):
    match=re.fullmatch(r"(我|同伴|队友)?(?:再)?(?:花费|使用|花|用|掷)(?:一|1)(?:颗|粒|个|枚)(?:\s*[dD](6|8|10|12)\s*)?生命骰(?:恢复生命值|回血)?",text.strip(" 。！!"))
    if not match:return
    card=state["party"].get("companion" if match[1] in ("同伴","队友") else "hero")
    sid="phb:r186-1215"
    evidence=[rules.primal.evidence(sid)]
    out=[]
    start=len(state["rolls"])
    if not card or card.get("last_short_rest_at")!=state["minutes"] or card["status"]!="alive" or state["combat"].get("active"):
        out.append("角色可以在完成短休时花费生命骰。")
    else:
        available=[d for d,pool in card["hit_pool"].items() if pool["remaining"]]
        die=match[2] or (available[0] if len(available)==1 else None)
        if die in available:
            if card.get("rest_song",{}).get("minute")==state["minutes"]:
                evidence.append(rules.primal.evidence("phb:r54-88"))
            rules.spend_hit_die(state,card,die,out)
            out.append(f"{card['name']}当前 HP {card['hp']}/{card['max_hp']}，剩余 {card['hit_dice']} 粒生命骰。")
        elif available:
            options="、".join(f"d{d}（剩余 {card['hit_pool'][d]['remaining']} 粒）" for d in available)
            out.append(f"{card['name']}可用的生命骰有 {options}。可以回复“用一粒 d{available[0]} 生命骰”。")
        else:out.append("角色的生命骰已用尽。")
    return {"sources":[],"state":state,"world":world,"plan":{},"outcomes":out,"rolls":state["rolls"][start:],"evidence":evidence,"fixed_reply":"\n".join(out)}


EXPLICIT_SLOT=re.compile(r"我(?:要)?(?:使用|用|消耗)(?:一个|一枚)?(?P<rank>[1-9一二三四五六七八九])环(?P<pool>共享法术位|契约(?:法术)?位|法术位)[，,]?(?:以(?P<identity>[\u4e00-\u9fff]{1,12})的身份)?(?:对(?P<recipient>自己|我自己|目标))?施放[「《]?(?P<spell>[^」》。！？?，,]+)[」》]?[。！!]?")


def cast_identity_problem(slot,card):
    from rules_catalog import SUBCLASS,spell_details
    identity=slot["identity"]
    if not identity:return None
    for job,(_,paths) in SUBCLASS.items():
        extra=[sub for sub,(owner,_) in rules.dmg_options.SUBCLASSES.items() if owner==job]
        if identity==job or any(identity==sub+job for sub in [*paths.split(),*extra]):
            if job not in card.get("spellbooks",{}) or identity not in (job,(card.get("subclasses",{}).get(job) or "")+job):
                return f"你的角色卡没有「{identity}」这一施法来源。请从角色卡已有的来源中选择。"
            spell=rules.SPELL_ALIAS.get(slot["spell"],slot["spell"])
            if spell not in spell_details():return None
            try:
                rules.build.spell_context(card,{"spell_class":job},spell)
            except ValueError as exc:
                alternatives=[]
                for other in card["spellbooks"]:
                    if other==job:continue
                    try:rules.build.spell_context(card,{"spell_class":other},spell)
                    except ValueError:continue
                    alternatives.append(other)
                hint="你的"+"、".join(alternatives)+"清单可提供这个法术。要改用哪个来源，由你决定。" if alternatives else ""
                return f"按{job}清单施放「{spell}」时，{exc}。"+hint
            return None


def cast_identity_followup(text,recent,card):
    choice=re.fullmatch(r"(?:那就|那我|我)?(?:改用|用|选)([\u4e00-\u9fff]{1,12})[。！!]?",text.strip())
    if not choice or len(recent)<2 or choice[1] not in card.get("spellbooks",{}):return text
    previous=recent[-2]["text"].strip()
    slot=EXPLICIT_SLOT.fullmatch(previous)
    if not slot or not slot["identity"]:return text
    reason=cast_identity_problem(slot,card)
    if not reason or reason!=recent[-1]["text"]:return text
    return previous[:slot.start("identity")]+choice[1]+previous[slot.end("identity"):]


def apply_plan(ctx, state, sources, *, world=None):
    import rules_stonecunning
    import ability_sources
    import rules_contests
    import rules_group_checks
    rules_stonecunning.guide(ctx,state,sources)
    feedback = ""
    missing_checks=0
    research=rules.rules_downtime.research
    request=ctx.get("输入","")
    if "震慑拳" in request:ability_sources.supply(ctx,sources,["phb:r79-54","phb:r78-541","phb:r78-76","phb:r292-295"])
    if "冥想" in request and any("气" in card.get("resources",{}) for card in state["party"].values()):
        ability_sources.supply(ctx,sources,["phb:r78-541"])
    if "坚强防御" in request:
        ability_sources.supply(ctx,sources,["phb:r78-856","phb:r192-1526"])
    if "疾风连击" in request:
        ability_sources.supply(ctx,sources,["phb:r78-791"])
    simple_dodge=state.get("combat",{}).get("active") and re.fullmatch(
        r"我?(?:留在原地|原地)?(?:用(?:一个)?动作|执行)?(?:闪避|回避)(?:动作)?"
        r"(?:[，,]等对方先露出破绽)?(?:[，,。]先?(?:别|不)结束(?:我的|本次|本)?回合)?[。！!]?",request.strip())
    if simple_dodge:
        dodge_ref="phb:r192-1526"
        ability_sources.supply(ctx,sources,[dodge_ref])
        dodge_proof=rules.primal.evidence(dodge_ref)
    if "冲锋手" in request:
        ability_sources.supply(ctx,sources,["phb:r165-1279","phb:r192-1314","phb:r195-1911"])
    if "休憩曲" in request:
        ability_sources.supply(ctx,sources,["phb:r54-88","phb:r186-1215"])
        ctx["休憩曲结算"]="在短休期间实际演奏或以话语施展休憩曲，需要在 rest 操作写 song_of_rest 为表演者 id。即便选择稍后再花生命骰，也要登记演奏。"
    commission=worldbook.is_lost(state) and adventure_road.preparing_commission(state,world,request)
    if commission:
        ability_sources.supply(ctx,sources,[rules.rules_travel.PACE,rules.rules_travel.MARCH])
        ctx["当前护送委托"]="玩家在已经见证的交车地点，车仍在这里。实际要求驾送时，travel 的车辆填货车，目的地为凡达林。依玩家对步调、时长和沿途事务的选择行进。"
    ability_sources.supply(ctx,sources,ability_sources.anticipated(request))
    if ability_sources.ESCAPE.fullmatch(request.strip()) and (ref:=rules_contests.monster_escape_source(state)):
        ability_sources.supply(ctx,sources,[ref])
    if research.undertaking(request) and research.seeking_access(ctx) and check_request.intent(request)!="current":
        return {"ops":[],"seeking_research":True,"guidance":"玩家在寻找真实调查途径。演出本次寻找或申请会遇见谁、是否开放、需哪些实际条件，给玩家决定接下来怎么办。尚未取得的资料内容和调查发现仍未知。"},state,[],[]
    errors=0
    lookups=0
    while errors<4:
        source_count=len(sources)
        try:
            if ctx.get("本轮约定比赛") and not feedback:
                plan={"ops":[{**ctx["本轮约定比赛"],"op":"wager","actor":"hero"}]}
            elif simple_dodge and not feedback:
                plan={"ops":[{"op":"use","name":"回避"}],"stationary_dodge":True,"evidence":[dodge_proof],
                      "verified":[dodge_proof],"citations":[dodge_ref]}
            else:
                plan = (not feedback and rules_contests.escape_plan(request,state,sources)) or director.plan_ops(ctx,feedback)
            for op in plan["ops"]:
                if isinstance(op,dict) and op.get("op")=="wager":
                    name=rules.string(op.get("opponent"),"对手名称",60)
                    prior=(world or {}).get("people",{}).get(name,{}).get("interest")
                    worldbook.interest_step(prior,{"profile":op.get("profile"),"impact":"中性"})
                    if op.get("place"):rules.string(op["place"],"比赛地点",100)
            casts=[op for op in plan.get("ops",[]) if isinstance(op,dict) and op.get("op")=="cast"]
            if casts and (explicit:=EXPLICIT_SLOT.fullmatch(request.strip())):
                from rules_catalog import spell_details
                name=rules.SPELL_ALIAS.get(explicit["spell"],explicit["spell"])
                if name in spell_details():
                    if len(casts)!=1 or rules.SPELL_ALIAS.get(casts[0].get("spell"),casts[0].get("spell"))!=name:
                        raise ValueError(f"玩家只要求施放一次{name}。请修正施法名称或次数，然后按实际可用法术位结算。")
                    cast=casts[0]
                    card=state["party"]["hero"]
                    for job in card.get("spellbooks",{}):
                        subclass=card.get("subclasses",{}).get(job) or ""
                        if explicit["identity"] in (job,subclass+job):
                            cast["spell_class"]=job
                            cast.pop("innate",None)
                            break
                    if cast.get("actor","hero")!="hero":
                        raise ValueError("玩家明确由主角施法，施法者须为 hero。")
                    if explicit["recipient"] in ("自己","我自己"):
                        if cast.get("target","hero")!="hero" or any(t!="hero" for t in (cast.get("targets") or [])):
                            raise ValueError("玩家明确对自己施放，受术目标须为 hero。")
                        cast.setdefault("target","hero")
                    from library_trade import _number
                    casts[0]["rank"]=_number(explicit["rank"])
                    if explicit["pool"]!="法术位":casts[0]["pact"]=explicit["pool"].startswith("契约")
            if "酸液飞溅" in request and re.search(r"同时|一起|一并|一次",request) and not re.search(r"各(?:自)?施放|分别施放|两次|再次施放",request):
                actors=[o.get("actor","hero") for o in plan.get("ops",[]) if isinstance(o,dict)
                        and o.get("op")=="cast" and o.get("spell")=="酸液飞溅"]
                if len(actors)!=len(set(actors)):
                    raise ValueError("一次酸液飞溅只用一个cast，把两名实际目标都放进targets，共用伤害骰，各自敏捷豁免。")
            if "休憩曲" in request:
                for op in plan.get("ops",[]):
                    if op.get("op")=="rest" and op.get("kind")=="short" and not op.get("song_of_rest") and re.search(r"(?:施展|发动|演奏|唱起|使用)休憩曲",request) and not re.search(r"不|别|如果|能否|吗",request.split("休憩曲",1)[0]):
                        raise ValueError("短休计划漏了玩家明确选择的休憩曲。请在 rest 内写 song_of_rest 和实际表演者 id。")
            if commission and not plan.get("need") and adventure_road.planned_departure(state,plan.get("ops",[]),ctx):
                moved=copy.deepcopy(state)
                departure=road_checkpoint("resume",moved,world)
                for hit in departure["sources"]:
                    if all(row["id"]!=hit["id"] for row in sources):sources.append(hit)
                return departure["plan"],moved,departure["outcomes"],departure["rolls"]
            rules.rules_ranger.level_intent(state,plan.get("ops",[]),request)
            research_action=rules.rules_downtime.research.undertaking(ctx.get("输入",""))
            has_research=any(o.get("op")=="downtime" and o.get("mode")=="research" for o in plan.get("ops",[]) if isinstance(o,dict))
            if research_action and not has_research and not plan.get("need"):
                if feedback and not plan.get("ops"):
                    return {"ops":[],"unrolled":"这次调查尚未开始。可以先确认能够查阅的材料或愿意受访的人，再决定投入的时间。"},state,[],[]
                raise ValueError("玩家正在安排休整期深入调查。使用 downtime/research；确实没有可核实的渠道时先说明前提，不给出调查结论。")
            if stop:=check_request.validate_plan(ctx,state,plan):return stop,state,[],[]
            rules_contests.require_plan(request,plan.get("ops",[]),state)
            rules_group_checks.require_plan(request,plan.get("ops",[]))
            rules.cooperation.require_plan(request,plan.get("ops",[]),in_combat=state["combat"].get("active"))
            import scene_position
            if scene_position.route_study(request) and any(o.get("op") in {"move","travel"} for o in plan.get("ops",[])):
                raise ValueError("玩家只安排了勘察路线。先结算勘察，等待玩家明确决定后再走这段路。")
            import knowledge_domain
            tool=knowledge_domain.checking_tool(request,state)
            hero_checks=[o for o in plan.get("ops",[]) if o.get("op")=="check" and o.get("actor","hero")=="hero" and not o.get("save")]
            if tool and len(hero_checks)==1 and not hero_checks[0].get("tool"):
                raise ValueError(f"这次检定明确使用{tool}，请在 check.tool 传入其名称，由角色卡核对实际熟练项。")
            rules.bardic.honor_choice(state,ctx.get("输入",""),plan)
            for generated_only in ("recap","declined_spell"):plan.pop(generated_only,None)
            reconcile_action_time(plan,ctx.get("输入",""),state.get("minutes",0))
            turn_ops={o.get("op") for o in plan["ops"]}
            if (state.get("combat",{}).get("active") and "turn" in turn_ops and own_turn_boundary(ctx.get("输入",""))
                    and turn_ops<={"turn","attack","cast","move","stand","use","feature","resource","equip","advance","end_concentration","check"}):
                if any(o.get("op")=="advance" for o in plan["ops"]):
                    raise ValueError("交还本回合后仅处理先攻顺序。轮次自带时钟，请删除重复的 advance。")
                plan["intrinsic_time_only"]=True
            skill_ops=[]
            for operation in plan["ops"]:
                if not isinstance(operation,dict):continue
                chosen=operation.get("action_op",{}) if operation.get("op")=="bardic" and operation.get("mode")=="preview" else operation
                if isinstance(chosen,dict) and chosen.get("op") in ("check","contest","group_check","group_join"):skill_ops.append(rules_group_checks.source_op(state,chosen))
            if skill_ops:
                additional=ability_sources.read_for_plan(ctx,sources,skill_ops)
                if additional and ctx.get("先查书"):
                    raise ValueError("已按本次选择的检定读到原条文 "+", ".join(additional)+"；结合这些原文重新裁定。")
            if ctx.get("先查书") or skill_ops or any(isinstance(o,dict) and o.get("op") in {"feature","resource","bardic","beast","downtime","recuperate","scribe","prepare"} for o in plan["ops"]):
                queries=plan.get("need",[])
                if queries and isinstance(queries,list):
                    known={h["id"] for h in sources}
                    count_before=len(known)
                    for term in queries[:4]:
                        if not isinstance(term,str): continue
                        for hit in handbook.lookup(term,handbook.PUBLIC_BOOKS,3):
                            if hit["id"] not in known:
                                sources.append(hit);known.add(hit["id"])
                                ctx["资料摘录"].append(handbook.focus(hit,term))
                    if len(known)>count_before:
                        raise ValueError("已补查条目；根据补充证据裁定，如依据仍然不足请解释还缺什么。")
                    if not plan.get("evidence") and plan["ops"]:
                        raise ValueError("本次查找已完成，请引用现有来源；证据仍不足时说明所缺事实并暂停操作。")
                evidence=plan.get("evidence",[])
                if ("冲锋手" in request and any(o.get("op")=="feature" and o.get("name")=="冲锋手" for o in plan["ops"])
                    and all(o.get("op")=="move" or (o.get("op"),o.get("name")) in
                            {("feature","冲锋手"),("use","疾走")} for o in plan["ops"])):
                    evidence=[{"id":ref,"quote":library.read(ref)["text"].split("\n",2)[2]}
                              for ref in ("phb:r165-1279","phb:r195-1911")]
                    if any(o.get("op")=="use" for o in plan["ops"]):
                        evidence.append({"id":"phb:r192-1314","quote":"执行疾走动作时，你可以在本回合里获得额外的移动力。"})
                proof=handbook.proof(evidence,ctx["资料摘录"])
                for op in skill_ops:
                    for cite in ability_sources.proof(op,ctx["资料摘录"],private=True):
                        if op["op"]=="group_check" and cite["id"]==rules_group_checks.SOURCE:
                            proof=[p for p in proof if p["id"]!=cite["id"]]
                        if not any(e["id"]==cite["id"] for e in proof):proof.append(cite)
                for entry in rules.rules_ranger.pace_proof(plan["ops"],request,sources):
                    if entry not in proof:proof.append(entry)
                for op in plan["ops"]:
                    if isinstance(op,dict) and op.get("op")=="prepare":
                        entry=rules.build.preparation_source(state["party"].get(op.get("actor","hero"),{}),op)
                        if entry:
                            hit,cite=entry
                            if cite not in proof:proof.append(cite)
                            if not any(h["id"]==hit["id"] for h in sources):sources.append(hit)
                    if isinstance(op,dict) and op.get("op")=="scribe":
                        import spell_copy
                        for entry in spell_copy.proof(op,state["party"].get(op.get("actor","hero"),{})):
                            if not any(p["id"]==entry["id"] and p["quote"]==entry["quote"] for p in proof):proof.append(entry)
                            if not any(h["id"]==entry["id"] for h in sources):sources.append(library.read(entry["id"]))
                if any(o.get("op")=="bardic" for o in plan["ops"]) and not any(e["id"]==rules.bardic.SOURCE for e in proof):
                    h,e=rules.bardic.use_evidence()
                    proof.append(e)
                    if not any(v["id"]==h["id"] for v in sources):sources.append(h)
                cited_ids={e["id"] for e in proof}
                plan["verified"]=[e for e in proof if e["id"].startswith(("phb:","dmg:"))]
                cast_refs=[]
                for index,op in enumerate(plan["ops"]):
                    if isinstance(op,dict) and op.get("op") in {"feature","resource","inspiration","wild_shape","bardic","beast"}:
                        import feature_rules
                        needed=feature_rules.wanted(state,op)
                        if needed and not any(h["id"] in cited_ids for h in needed):
                            for h in needed:
                                if h["id"] not in {s["id"] for s in sources}:
                                    sources.append(h);ctx["资料摘录"].append(handbook.focus(h,ctx["输入"]))
                            raise ValueError("请引用本角色实际拥有的能力及使用条件："+ "、".join(h["id"] for h in needed))
                    if not isinstance(op,dict) or op.get("op")!="cast":continue
                    spell=op.get("spell","")
                    same=handbook.spell_references(spell,1) if isinstance(spell,str) else []
                    if same and same[0]["id"] not in cited_ids:
                        ref=same[0]
                        if ref["id"] not in {h["id"] for h in sources}:
                            sources.append(ref);ctx["资料摘录"].append(handbook.focus(ref,ctx["输入"]))
                        raise ValueError(f"请先依据 {ref['id']} 的{spell}条文，引用本次生效的条件")
                    if same:
                        cast_refs.append((spell,same[0]))
                        for binding in plan["ops"][index+1:]:
                            if isinstance(binding,dict) and binding.get("op")=="cast":break
                            if (isinstance(binding,dict) and binding.get("op")=="book_binding" and binding.get("source")==same[0]["id"]
                                    and binding.get("mode")!="end" and "专注" in spell_details().get(spell,{}).get("duration","")):
                                binding.update(actor=op.get("actor","hero"),concentration_spell=spell)
                already_planned={id(o) for o in plan["ops"]}
                if cast_refs:
                    import spell_case
                    try:
                        spell_case.adjudicate(ctx,plan,cast_refs)
                    except spell_case.Unavailable as exc:
                        if sum(o.get("op")=="cast" for o in plan["ops"])!=1 or any(o.get("op") not in {"cast","equip"} and
                                (o.get("op") not in {"book_binding","effect","ruling"} or o.get("source")!=exc.source["id"]) for o in plan["ops"]):
                            raise
                        return {"ops":[],"verified":[exc.source],"citations":[exc.source["id"]],"declined_spell":str(exc)},state,[],[]
                import feature_case
                reviewed_features=feature_case.adjudicate(ctx,state,plan)
                native={"cast","create","level","multiclass","attack","check","contest","rest","ruling","effect","resource","equip","death_save","prepare","trade","revive","book_table","book_progress","attune","unattune","charges","feature","scribe"}
                if any(o.get("op") in native|{"group_check","group_join"} for o in plan["ops"]) and not proof:
                    raise ValueError("这次规则动作必须附能核对的原文，请用need补查或填写evidence。")
                plan["citations"]=[e["id"] for e in proof]
                for action_index,op in enumerate(plan["ops"]):
                    if op.get("op")=="berry" and rules.goodberry.REF not in cited_ids:
                        raise ValueError("取用有效神莓请先引用该术的实际条文 "+rules.goodberry.REF)
                    if op.get("op")=="arcane_observe":
                        actor=op.get("actor","hero")
                        spell=next((cast["spell"] for cast in reversed(plan["ops"][:action_index]) if cast.get("op")=="cast" and cast.get("actor","hero")==actor and cast.get("spell") in rules.divination.SENSE),None) or (rules.divination.current(state,actor) if actor in state["party"] else None)
                        if spell and rules.divination.REF[spell] not in cited_ids:raise ValueError("请引用当前侦测的实际法术条文 "+rules.divination.REF[spell])
                    if op.get("op")=="provisions":
                        needed=rules.rules_supplies.needed_source(op)
                        if needed not in cited_ids:raise ValueError("请引用本次补给涉及的条文 "+needed)
                    if op.get("op")=="recuperate" and rules.recuperation.SOURCE not in cited_ids:
                        raise ValueError("请引用休养所用的玩家手册第187页原文 "+rules.recuperation.SOURCE)
                    if op.get("op")=="downtime":
                        needed=rules.rules_downtime.required(op)
                        if needed not in cited_ids:raise ValueError("请引用实际休整活动原文 "+needed)
                    if op.get("op")=="travel":
                        if op.get("forage") and rules.rules_supplies.YIELD not in cited_ids:raise ValueError("请引用本地觅食难度和产量表 "+rules.rules_supplies.YIELD)
                        travel_source=rules.rules_travel.TRACK if op.get("mode") in {"track","retrack"} else rules.rules_travel.PACE
                        if travel_source not in plan["citations"]:raise ValueError("请引用本次行程采用的实际规则表 "+travel_source)
                if any(o.get("op")=="oath_atone" for o in plan["ops"]) and rules.oath_atonement.SOURCE not in plan["citations"]:
                    raise ValueError("赎罪事务须引用《城主指南》破誓者的救赎原文。")
                bespoke=[o for o in plan["ops"] if id(o) in already_planned and id(o) not in reviewed_features and o.get("op") in {"ruling","effect","book_progress","book_binding","book_option","attune","charges","wear_magic"}]
                if bespoke:
                    if any(o.get("source") not in plan["citations"] for o in bespoke):
                        raise ValueError("每个特殊裁定均须引用相应原文")
                    verdict=deepseek.ask("""根据证据、队伍能力与场景，核验拟执行的特殊规则操作。检查实体有能力、耗费正确且数值骰式/门槛/持续时间和前提确实成立，分清规则与当桌裁量。只返回JSON {"ok":true} 或 {"ok":false,"issue":"需要补查或修订之处"}。""",
                        {"玩家":ctx["输入"],"行动":bespoke,"证据":proof,"据以裁定的全文":[h["text"][:5000] for h in sources if h["id"] in {o.get("source") for o in bespoke}],"队伍":ctx["权威角色与战局"]["party"]},
                        temperature=0,stage="特殊条文核验",max_tokens=380)
                    if verdict.get("ok") is not True:raise ValueError(str(verdict.get("issue","规则依据不足")))
            if not plan["ops"] and ctx.get("先查书"):
                import spell_case
                no_cast=spell_case.empty_cast(ctx,state)
                if no_cast:return no_cast,state,[],[]
            if not plan["ops"] and director.mechanical_request(ctx["输入"]):
                omitted = director.audit_empty_plan(ctx,plan)
                if omitted:
                    raise ValueError(omitted)
            new_state = copy.deepcopy(state)
            new_state["scene_location"]=ctx.get("当前地点",state.get("scene_location",""))
            rules.rules_downtime.research.review(ctx,state,sources,plan["ops"])
            if worldbook.is_lost(state):
                adventure_road.guard_spawns(new_state,plan["ops"],ctx)
                adventure_lookout.guard_plan(new_state,plan["ops"],ctx)
                adventure_kennel.guard_plan(new_state,plan["ops"],ctx)
                adventure_bridge.guard_plan(new_state,plan["ops"],ctx)
                import adventure_delivery
                adventure_delivery.guard_plan(new_state,plan["ops"],ctx)
            start_index = len(new_state.get("rolls",[]))
            observation=[]
            if spec:=plan.get("concealed"):
                key,threat=rules.open_threat(new_state,spec)
                decision=director.observe_intent(request,{key:threat})
                method=decision.get("method") if decision.get("key")==key else None
                if method not in ("perceive","insight","investigate","physical"):method="passive"
                clue=rules.notice_concealed(new_state,threat,method,observation)
                plan["observed_scene"]=threat["surface"]+(" "+clue if clue else "")
                if method=="physical":plan["observed_scene"]+=" "+threat["consequence"]
                for op in plan["ops"]:
                    if op.get("op")=="start_combat" and "hero" in op.get("actors",[]):
                        others=[k for k in op.get("surprised",[]) if k!="hero"]
                        op["surprised"]=others if clue else [*others,"hero"]
            witnesses=None
            if any(o.get("op")=="oath_atone" for o in plan["ops"]):
                with connection() as db:
                    _,saved_world=game(db)
                    witnesses=rules.oath_atonement.record_context(db,saved_world,state,plan["ops"])
            with rules.spell_material_story.record(request) as material_uses:
                public=rules.apply(new_state,plan["ops"],sources,user_request=rules.dmg_options.request_with_confirmation(ctx),
                               oath_witnesses=witnesses,travel_context={**rules.rules_travel.context(ctx),"weather_reports":rules.minor_magic.weather_reports(ctx.get("世界档案",[]),ctx.get("当前地点",""),ctx.get("当前主角视角编号")),"thought_people":ctx.get("主线与人物",{}).get("相关人物档案",{}),
                               "breath_scene":rules.dragonborn.local_scene(ctx.get("近期对话",[]),ctx.get("当前地点","")),
                               "message_witnesses":ctx.get("传讯的本人见证",{}),"group_witnesses":ctx.get("团体行动的在场见证",[]),"hide_witnesses":ctx.get("身边遮蔽见闻",[]),"jump_observations":ctx.get("跳跃的现场见闻",[]),
                               "help_decisions":rules.cooperation.review(new_state,plan["ops"],ctx)})
            plan.pop(rules.spell_material_story.FIELD,None)
            public[:0]=observation
            if material_uses:plan[rules.spell_material_story.FIELD]=material_uses
            rows=new_state.get("rolls",[])[start_index:]
            import player_languages
            player_languages.cite_mark(rows,public,plan,sources)
            rules.cooperation.cite(plan["ops"],rows,plan,sources)
            rules.ability_generation.cite_actions(plan,new_state,sources)
            champion=any(op.get("op")=="level" and
                         rules.primal.barbarian_level(state["party"].get(op.get("actor","hero"),{}))==19 and
                         rules.primal.barbarian_level(new_state["party"].get(op.get("actor","hero"),{}))==20
                         for op in plan["ops"])
            for sid in dict.fromkeys(([rules.primal.CHAMPION] if champion else [])+
                                     [rules.primal.MIGHT for row in rows if row.get("indomitable") and not row.get("hidden")]):
                if not any(hit["id"]==sid for hit in sources):sources.append(library.read(sid))
                if sid not in plan.setdefault("citations",[]):plan["citations"].append(sid)
                if not any(ref["id"]==sid for ref in plan.setdefault("verified",[])):plan["verified"].append(rules.primal.evidence(sid))
            ability_sources.public_receipts(plan,plan["ops"],skill_ops,ctx["资料摘录"])
            rules_stonecunning.cite_public(rows,plan,sources)
            rules.barbarian_instinct.cite(rows,plan,sources)
            import rules_barbarian_attack as critical_rules
            for sid in dict.fromkeys(row.get("reckless_source") or row["source"] for row in rows if (row.get("feature_dice") or row.get("reckless_source")) and not row.get("hidden")):
                hit,proof=critical_rules.evidence(sid)
                if not any(h["id"]==sid for h in sources):sources.append(hit)
                if sid not in plan.setdefault("citations",[]):plan["citations"].append(sid)
                if not any(ref["id"]==sid for ref in plan.setdefault("verified",[])):plan["verified"].append(proof)
            rules.spell_d4.cite(rows,plan,sources,new_state.get("spell_die_pending"))
            knowledge_checks={r["knowledge_proficiency"] for r in rows if r.get("knowledge_proficiency") and not r.get("hidden")}
            if knowledge_checks:
                refs=[knowledge_domain.AGES_REF,knowledge_domain.PROF_REF]
                if "tool" in knowledge_checks:refs.append(knowledge_domain.TOOL_REF)
                for roll in rows:
                    if not roll.get("knowledge_proficiency") or roll.get("hidden"):continue
                    if vehicle:=roll.get("vehicle_source"):refs.append(vehicle)
                    if roll.get("check_reason")=="急救":refs.append("phb:r197-1625")
                for hit,cite in knowledge_domain.evidence(*dict.fromkeys(refs)):
                    if not any(h["id"]==hit["id"] for h in sources):sources.append(hit)
                    if cite["id"] not in plan.setdefault("citations",[]):plan["citations"].append(cite["id"])
                    if not any(c["id"]==cite["id"] for c in plan.setdefault("verified",[])):plan["verified"].append(cite)
            if not rules.parry.pending_type(new_state) and not any(new_state.get(key) for key in ("bardic_pending","precision_pending","spell_die_pending")):
                if results:=check_request.receipts(ctx,state,plan["ops"],rows):plan["requested_check_results"]=results
            if has_research and all(o.get("op")=="downtime" and o.get("mode")=="research" for o in plan["ops"]):
                plan["risk"]=""
            return plan, new_state, public, rows
        except rules.WagerUnavailable as exc:
            return {"ops":[],"unrolled":str(exc)},state,[],[]
        except check_request.MissingCheck as exc:
            errors+=1
            missing_checks+=1
            if missing_checks>=2:return check_request.paused(),state,[],[]
            feedback=str(exc)
        except (KeyError, TypeError, ValueError) as exc:
            if worldbook.is_lost(state) and isinstance(exc,rules.rules_travel.VehicleUnavailable) and world and adventure_road.wants_reins(ctx["输入"]):
                here=world["location"]
                anchor=adventure_road._departure(world)
                note=f"你现在位于{here}，这里还没有确认可供你驾驶的车辆。"
                if anchor and anchor["location"]!=here and adventure_road._toward_commission(ctx["输入"]):
                    note+=f"你当初接车的地点是{anchor['location']}。你要先回那里查看货车吗？"
                else:
                    note+="你打算去哪里取车？"
                return {"ops":[],"unrolled":note},state,[],[]
            if len(sources)>source_count and lookups<4:
                lookups+=1
            else:
                errors+=1
            feedback = "上一批动作全部未执行。请修正：" + str(exc)[:600] + " 上一批：" + dump(locals().get("plan",{}))[:2200]
    raise deepseek.ModelError("本轮动作未通过规则校验。可继续此回合，或撤回并分别说明想尝试的动作。")


BUILD_FIRST = "主角卡尚未保存，冒险还没有开始。可以继续讨论角色设定，或打开「角色卡」，补齐选项后点击「创建角色（其余按手册推荐）」。主角建好后就可以独自出发。"


def waiting_for_hero(state, world):
    return {"sources": [], "plan": {}, "outcomes": [], "state": state, "world": world, "fixed_reply": BUILD_FIRST, "open_hero_builder": True}


def departure_before_creation(text,recent):
    line=text.strip()
    # A named destination may belong to a side quest the player just invented.
    journey=re.fullmatch(
        r"(?:那就|好[，,])?(?:我们?)?(?:现在|这就|决定|打算|要)?(?:独自|一个人|单独)?"
        r"(?:赶着(?:那辆|这辆)?(?:马车|货车)|驾着(?:马车|货车)|驾车|赶车|骑马|步行)?"
        r"(?:出发去|启程去|动身去|前往|赶往|向着)([^，,。！？!?；;]{1,36}?)(?:出发|启程|上路)?[。！!]*",line)
    if journey and not re.search(r"之前|以前|之后|以后|要先|需要|能否|能不能|可以吗|怎么办|吗$|呢$|(?:的|是)(?:原因|理由|动机|背景)",journey[1]):return True
    if re.fullmatch(
        r"(?:那(?:就)?|好[的啊]?[，,]?)?(?:我(?:们)?(?:是|想|要|决定)?|现在|直接|先)*"
        r"(?:一个人|独自|单独|自己)?(?:赶着马车|赶车|驾车|骑马|步行)?"
        r"(?:上路|出发|动身|启程|开始冒险|开始战役)(?:去|前往)?(?:凡达林|无冬城)?[吧了。！!\s]*",line
    ):return True
    # Older transcripts can end in a departure choice even with an empty hero slot.
    last=next((m["text"] for m in reversed(recent) if m.get("role")=="assistant"),"")
    last=last.rstrip()
    if not last.endswith(("？","?")):return False
    question=re.split(r"[。！？!?\n]",last.rstrip("？? "))[-1]
    # A departure mentioned only as the time of a build choice is not an offer to leave.
    def offers_departure(option):
        # A quoted motto or a question about the hero's past belongs to the sheet.
        option=re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"',"",option)
        option=re.sub(r"(?:上路|出发|启程|动身)(?:之|以)?前","",option)
        for match in re.finditer(r"上路|出发|启程|动身",option):
            before,after=option[:match.start()],option[match.end():]
            if re.search(r"(?:原因|理由|动机|经历|身世|背景)",after):continue
            if re.search(r"(?:为什么|为何|当年|当初|曾经|不急着|暂不|先不|不要)[^，,]*$",before):continue
            return True
        return False
    # Resolve a positional answer against the option the player actually chose.
    choice=re.fullmatch(r"(?:那就|那我选|我选|选)?(前者|后者|第一[个项]|第二[个项]|选项[一二]|[12１２])[吧。！!\s]*",line)
    if choice and question.count("还是")==1:
        options=question.split("还是")
        selected=options[int(choice[1] in ("后者","第二个","第二项","选项二","2","２"))]
        return offers_departure(selected)
    if not any(offers_departure(option) for option in question.split("还是")):return False
    return bool(re.fullmatch(r"(?:那就|那我|我选|我|就)?(?:一个人|独自|单独|自己|不带同伴|不用搭伴|不用了|可以|好的?|走吧)[吧了。！!\s]*",line))


def road_checkpoint(choice,state,world,request=None):
    ck=adventure_road.checkpoint(choice,state,world,request)
    entry=adventure_road.record(state)
    if not entry.get("active_ambush") or ck["plan"]["road_scene"]["location"]!=adventure_road.SITE:return ck
    key="三猪小径伏击"
    if key in state.get("concealed_threats",{}):return ck
    _,row=rules.open_threat(state,{"key":key,"place":adventure_road.SITE,"owner":"伏击者","object":"马尸两侧的路肩灌木",
        "surface":"林缘的枝叶挨在一起。","sign":"你分辨出路旁灌木后潜伏的身影。","inference":"两侧灌木遮住了能同时封住弯道的射位。",
        "truth":"枝叶后面藏着持械的地精。","consequence":"失去掩护的伏击者冲了出来。","dc":adventure_road._stealth(state,entry)})
    row["road"]=True
    found=rules.notice_concealed(state,row,"passive",ck["outcomes"])
    if found:
        entry["spotted_by"].append(state["party"]["hero"]["id"])
        ck["plan"]["road_scene"]["observations"]+="\n\n"+found
    return ck


def inspect_scene(text,state,world,turn,recent=()):
    here=world["location"]
    active={k:v for k,v in state.get("concealed_threats",{}).items() if v["place"]==here and not v.get("exposed")
            and (not v.get("road") or worldbook.is_lost(world) and adventure_road.record(state).get("active_ambush"))}
    if not active:return None
    decision=director.observe_intent(text,active)
    method=decision.get("method")
    if method not in ("perceive","insight","investigate","physical"):return None
    key=decision.get("key")
    if key not in active:return None
    row=active[key]
    out=[]
    clue=rules.notice_concealed(state,row,method,out)
    if clue and row.get("road"):
        entry=adventure_road.record(state)
        hero_id=state["party"]["hero"]["id"]
        if hero_id not in entry["spotted_by"]:entry["spotted_by"].append(hero_id)
        if method=="physical":
            ck=adventure_road.checkpoint("approach",state,world)
            scene=ck["plan"]["road_scene"]
            facts=director.public_scene(text,recent,here,row["owner"],{})
            facts["可见事实"]=clue+" "+scene["observations"]
            scene["observations"]=director.resolve({},{},[],[],{},observation=facts)["observations"]
            return "initiative",ck
    line=clue or row["surface"]
    actors=[]
    if method=="physical":
        line+=" "+row["consequence"]
        actors=[{"name":row["owner"],"field":"变化","subject":"秘密暴露","fact":line,"source":"现场","cause":text}] if row["owner"]!="现场" else []
    memory={"kind":"clue","topic":row["place"],"text":line,"witness":line,"source":"现场","audience":"hero","anchor":"隐蔽现场·"+key}
    profile=world.get("people",{}).get(row["owner"],{}).get("interest",{})
    facts=director.public_scene(text,recent,here,row["owner"],profile)
    facts["可见事实"]=line
    draft=director.resolve({},{},out,[],{},observation=facts)
    draft.update(memories=[memory] if clue else [],npc_updates=actors)
    director.remember(world,draft,0,turn)
    return "resolved",{"state":state,"world":world,"plan":{},"sources":[],"outcomes":out,"draft":draft}


def run(action_id, text):
    def save_usage(event):
        with connection() as db:
            db.execute("INSERT INTO api_calls VALUES(?,?,?,?,?,?,?)",(action_id,*[event[k] for k in ("stage","ms","input","output","cached","ok")]))
    with deepseek.observe(save_usage):
        return _run(action_id,text)


def known_answer(text,state,world,recent,*,consult_book=True):
    """Recognize an existing sheet, witnessed roll or source-backed rules question."""
    import feature_rules
    import stonework_scene
    import rules_contests
    import rules_group_checks
    if check_request.intent(text)=="current" or rules.rules_downtime.research.undertaking(text):return None
    barrier_query=re.fullmatch(r"(?:我(?:的|维持的|施放的))?(?:剑刃护壁|刃墙)(?:现在|目前)?(?:在哪里|在哪儿|还剩多久|还有多久|是什么形状|有多大|有多高|有多厚|还在吗)[？?。]?",text.strip())
    if barrier_query and (hero:=state["party"].get("hero")):
        if hero.get("concentration")!="剑刃护壁":
            reply="你目前没有维持剑刃护壁。"
        else:
            left=max(0,hero["concentration_until"]-state["minutes"])
            reply=f"你的剑刃护壁还可维持 {left:g} 分钟。"
            if wall:=hero.get("blade_barrier"):
                span=(f"环心在 {wall['point']}，直径 {wall['diameter']} 尺" if wall["shape"]=="环形墙"
                      else f"从 {wall['point']} 延伸到 {wall['end']}")
                reply+=f"{wall['shape']}位于{wall['place']}，{span}，高 {wall['height']} 尺、厚 {wall['thickness']} 尺。"
            else:reply+="这份存档没有记录墙的位置和尺寸。"
        return {"state":state,"world":world,"plan":{},"sources":[],"evidence":[],"outcomes":[],"fixed_reply":reply}
    dispatch=re.fullmatch(r"我在([^，,。？！!?]{1,48})派出(?:过)?的(?:动物)?信使(?:叫什么(?:名字)?|有哪些)[？?。]?",text.strip())
    if dispatch and (hero:=state["party"].get("hero")):
        place=world["location"] if dispatch[1] in ("这里","此地","当地") else dispatch[1]
        records=hero.get("animal_messengers",[]) or ([hero["last_animal_messenger"]] if hero.get("last_animal_messenger") else [])
        names=list(dict.fromkeys(row["name"] for row in records if row.get("origin")==place))
        reply=f"你在{place}派出过的动物信使有："+ "、".join(names)+"。" if names else f"你的施法记录中没有标注从{place}出发的动物信使。"
        return {"state":state,"world":world,"plan":{},"sources":[],"evidence":[],"outcomes":[],"fixed_reply":reply}
    passage_question=re.fullmatch(
        r"(?:这里的|眼前的|这条|那条)?(?:干涸的|曲折的)?(?:通道|水渠|渠道)(?:到底|大约)?"
        r"(?:(?P<width>有多宽|多宽|宽几尺|宽多少尺)|(?P<depth>有多深|多深|底部比地面低多少尺)|"
        r"(?P<height>(?:离开房间后|出房间后|在房间内|在房间里)?(?:的)?(?:天花板|净高)(?:有多高|多高|是多少|有几尺)))[？?。]?",text.strip())
    if worldbook.is_lost(world) and consult_book and state["party"].get("hero") and passage_question:
        path=[part.strip() for part in re.split(r"[·/／]",world["location"])]
        place=path[-1]
        sites={"营房废墟":("campaign:L1710:1","一条狭窄曲折的通道向东穿过废墟。"),
               "冶炼洞窟":("campaign:L2158:1","水车位于房间地板上凿出的十英尺宽通道中，但通道已经干涸。")}
        parents={"营房废墟":{"峭壁堡","克拉摩堡"},"冶炼洞窟":{"回声洞","回声洞穴","回声洞窟"}}
        anchor=(world.get("story") or [{}])[-1]
        anchored=(len(path)==1 and place in sites and world.get("route","主线")=="主线"
                  and anchor.get("location")==place and anchor.get("id") in
                  (sites[place][0],sites[place][0].rsplit(":",1)[0]))
        if place in sites and (anchored or len(path)>1 and path[-2] in parents[place]):
            source,quote=sites[place]
            extra_sources=[]
            reply=quote if place=="冶炼洞窟" else quote+"从眼前的描述还不能确定它有几尺宽。"
            if not passage_question["width"]:
                if place=="营房废墟":
                    reply=quote+"现场描述没有给出这个尺寸。"
                elif passage_question["depth"]:
                    quote=reply="通道底部比地面低5尺，进出无需进行属性检定。"
                else:
                    quote="通道离开这个房间后天花板只有5尺高。"
                    reply=quote
                    if not re.search("离开房间后|出房间后",text):
                        ceiling=library.read("campaign:L1978:1")
                        if not ceiling or "房间有20尺高的天花板" not in ceiling["text"]:return None
                        extra_sources.append(ceiling)
                        reply="按回声洞的通用尺寸，房间地面到顶是20尺。水渠凿在地板上，渠底比地面低5尺，按这两项尺寸推算，室内渠底到顶约25尺。"+quote
            entry=library.read(source)
            if entry and quote in entry["text"]:
                return {"sources":[entry,*extra_sources],"evidence":[],"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":reply}
    quick=handbook.sheet_answer_with_evidence(text,state)
    if quick and not state["party"].get("hero") and "同伴" not in text and quick[0].startswith("这张角色卡尚未建立"):
        return waiting_for_hero(state,world)
    fixed=(stonework_scene.recall(text,state,recent)
           or rules_contests.recall(text,state,lambda hero,left,right:saw_contest(world["epoch"],hero,left,right))
           or rules_group_checks.recall(text,state,lambda hero,verdict,line:saw_contest(world["epoch"],hero,verdict,line))
           or rules.rules_downtime.sheet_answer(text,state)
           or quick or feature_rules.sheet_answer(text,state) or identity_facts.sheet_answer(text,state))
    if fixed is None and consult_book:fixed=handbook.local_facts(text,state)
    if fixed is None and consult_book and handbook.consultation(text) and not handbook.explicit_action(text):
        fixed=handbook.answer(text,state,recent)
    if fixed is not None:
        reply,evidence=fixed
        return {"sources":[],"evidence":evidence,"recall":"","state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":reply}


def carried_container(text,state,world):
    hero=state["party"].get("hero")
    if not hero or state["combat"].get("active"):
        return None
    match=re.fullmatch(r"(?:我(?:现在)?)?(打开|合上|关上)(?:我背包里的|背包里的|我的)?([^，。！？!?、]{1,32})[。！!]?",text.strip())
    if not match:
        return None
    action,name=match.groups()
    pack=hero.get("hand_packs",{}).get(name)
    if not pack or hero["inventory"].get(name)!=1 or not (
            pack.get("container") or "contents" in pack or rules.mage_hand.CONTAINER.search(name)):
        return None
    if pack.get("locked") is True:
        reply=f"{name}已上锁。"
    elif pack.get("armed") or ("trap_dc" in pack and pack.get("armed") is not False):
        return None
    elif action=="打开" and pack.get("locked") is not False and not pack.get("opened"):
        return None
    else:
        pack["opened"]=action=="打开"
        reply=f"你{action}了{name}。"
    return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],"fixed_reply":reply}


def preparation_request(text,state,world,*,overflow_only=False):
    match=re.fullmatch(r"(?:我(?:第一次)?准备(法师|圣武士|牧师|德鲁伊)法术[，,。])?(?:我)?(?:今天)?(?:想|要)?准备(.+?)[。！!]?",text.strip())
    if not match:return None
    card=state["party"].get("hero") or {}
    jobs=set(card.get("spellbooks",{})) & rules.PREPARED
    job=match[1] or (next(iter(jobs)) if len(jobs)==1 else None)
    if job not in jobs:return None
    view=rules.build.book_view(card,job)
    pool=rules.spells_for(view)
    legal_names=set(pool)|set(view["domain_spells"])
    legal_names.update(alias for alias,canonical in rules.SPELL_ALIAS.items() if canonical in legal_names)
    spell_pattern="|".join(re.escape(name) for name in sorted(legal_names,key=len,reverse=True))
    separator=r"\s*(?:[、，,]|以及|和|与)\s*"
    items=match[2].strip()
    token=re.compile(f"({spell_pattern})(?:{separator}(?=.)|$)")
    names=[]
    position=0
    while position<len(items):
        item=token.match(items,position)
        if not item:return None
        names.append(item[1])
        position=item.end()
    choices=dict.fromkeys(rules.SPELL_ALIAS.get(s,s) for s in names)
    selected=[s for s in choices if s not in view["domain_spells"]]
    if any(not pool.get(s) for s in selected):return None
    limit=rules.build.preparation_limit(view)
    if not limit:return None
    if len(selected)<=limit:
        if overflow_only or not selected or not (match[1] or "今天" in text):return None
        hit,proof=rules.build.preparation_source(card,{"class":job})
        op={"op":"prepare","class":job,"prepared":selected}
        try:
            outcomes=rules.apply(state,[op],[hit],user_request=text)
        except ValueError as exc:
            if job=="法师" and "尚未收录" in str(exc):
                proof={**proof,"quote":hit["text"].split("例如",1)[0].strip()}
            return {"state":state,"world":world,"sources":[hit],"evidence":[proof],"plan":{},"outcomes":[],"fixed_reply":str(exc)}
        reply=" ".join(outcomes)+"今日自选："+"、".join(selected)+"。"
        return {"state":state,"world":world,"sources":[hit],"evidence":[proof],"plan":{"ops":[op]},"outcomes":outcomes,"fixed_reply":reply}
    hit,proof=rules.build.preparation_source(card,{"class":job})
    proof={**proof,"quote":hit["text"].split("例如",1)[0].strip()}
    automatic=[s for s in choices if s in view["domain_spells"]]
    extra="其中"+"、".join(automatic)+"属于始终准备法术，不占自选名额。" if automatic else ""
    reply=f"你的{job}每日自选上限是 {limit} 项，这份清单占 {len(selected)} 项。{extra}请从{'、'.join(selected)}中删去 {len(selected)-limit} 项，再开始准备。"
    return {"state":state,"world":world,"sources":[hit],"evidence":[proof],"plan":{},"outcomes":[],"fixed_reply":reply,
            "preparation_choices":{"class":job,"selected":selected,"limit":limit}}


def finish_preparation_trim(text,state,world,recent):
    match=re.fullmatch(r"(?:那就|那我|我)?(?:删掉|去掉|删去)([^，,。！!？?]{1,30})(?:[，,](?:其余|剩下)的?都准备)?[。！!]?",text.strip())
    if not match or len(recent)<2:return None
    while len(recent)>=4 and recent[-1]["text"].startswith("请从刚才列出的自选法术中选一项。"):
        recent=recent[:-2]
    prior=preparation_request(recent[-2]["text"],state,world,overflow_only=True)
    if not prior or recent[-1]["text"]!=prior["fixed_reply"]:return None
    choices=prior["preparation_choices"]
    if len(choices["selected"])!=choices["limit"]+1:return None
    selected=choices["selected"]
    pick=match[1].strip("「」《》")
    ordinal=re.fullmatch(r"第(\d{1,3}|[一二三四五六七八九十两]{1,3})(?:个|项)",pick)
    if pick in {"最后一个","最后一项"}:pick=selected[-1]
    elif ordinal:
        from library_trade import _number
        position=_number(ordinal[1])
        pick=selected[position-1] if 1<=position<=len(selected) else None
    else:
        pick=rules.SPELL_ALIAS.get(pick,pick)
        from rules_catalog import spell_details
        if pick not in selected and pick not in spell_details():return None
    if pick not in selected:
        prior["fixed_reply"]="请从刚才列出的自选法术中选一项。可删的是："+"、".join(selected)+"。"
        return prior
    op={"op":"prepare","class":choices["class"],"prepared":[s for s in selected if s!=pick]}
    try:
        outcomes=rules.apply(state,[op],prior["sources"],user_request=text)
    except ValueError as exc:
        prior["fixed_reply"]=str(exc)
        return prior
    prior.update(plan={"ops":[op]},outcomes=outcomes,fixed_reply=" ".join(outcomes)+"今日自选："+"、".join(op["prepared"])+"。")
    return prior


def release_held_target(text,state,world,recent=()):
    match=re.fullmatch(r"(?:我(?:现在)?)?(?:松手|(?:松开|放开)([^，。！？!?]{1,32}))[。！!]?",text.strip())
    previous=next((m for m in reversed(recent) if m.get("role")=="assistant"),{})
    choices=previous.get("release_targets",[])
    if not match and not choices:return None
    held=[(key,card) for key,card in rules.effects.all_units(state).items()
          if any(fx["caster_id"]=="hero" for fx in rules.conditions.origins(card,"擒抱"))]
    named=match[1] if match else text.strip(" 。！!")
    invalid_selection=False
    if not match:
        if named in ("算了","不放了","取消"):
            return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],"fixed_reply":"你继续抓着对方。"}
        held=[entry for entry in held if entry[0] in choices]
    if choices and named and (ordinal:=re.fullmatch(r"(?:我选|选)?第?(\d{1,6}|[一二两三四五六七八九]|十[一二三四五六七八九]?)(?:个|号|位)?",named)):
        from library_trade import _number
        index=_number(ordinal[1])-1
        current=dict(held)
        held=[(key,current[key]) for key in choices if key in current]
        if 0<=index<len(choices) and choices[index] in current:
            held=[(choices[index],current[choices[index]])]
        else:
            invalid_selection=True
        named=None
    if named not in (None,"他","她","它","对方","手","擒抱"):
        held=[entry for entry in held if entry[1]["name"]==named]
    if not held:return None
    if len(held)>1 or invalid_selection:
        options="、".join(f"{i}. {card['name']}" for i,(_,card) in enumerate(held,1))
        return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],
                "release_targets":[key for key,_ in held],"fixed_reply":
                ("这个编号没有对应的目标。" if invalid_selection else "")+f"你要放开谁？{options}。回复名字或编号即可。"}
    target,card=held[0]
    source=library.read("phb:p195-s8:1")
    reply=f"你松开了{card['name']}。"
    op={"op":"ruling","kind":"clear","target":target,"name":"擒抱","origin":"hero","reason":reply,"source":source["id"]}
    outcomes=rules.apply(state,[op],[source],user_request=text)
    return {"state":state,"world":world,"sources":[source],"plan":{"ops":[op]},"outcomes":outcomes,"fixed_reply":reply,
            "evidence":[{"id":source["id"],"title":source["title"],"quote":"你也可以随时放开目标（不需要动作）"}]}


def ground_pickup(text,state,world,recent=()):
    if state["combat"].get("active") or not state["party"].get("hero"):return None
    last=next((m for m in reversed(recent) if m.get("role")=="assistant"),{})
    pending=last.get("pickup_quantity_item")
    if not pending:
        asked=re.fullmatch(r"你想拾取多少(.+?)？可以告诉我具体数量，或说「拾起所有的\1」。",last.get("text",""))
        pending=asked[1] if asked else None
    if pending and re.fullmatch(r"(?:算了|不捡了|不拾取了|取消)[。！!]?",text.strip()):
        return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],"fixed_reply":f"你把{pending}留在了原处。"}
    number=r"(?:\d{1,6}|[零一二两三四五六七八九十百千几]{1,12})"
    quantity_phrase=rf"(?:大约|大概|约)?{number}(?:(?:到|至|[-~～]){number})?"
    answer=re.fullmatch(rf"(?:那就|那我捡|改成)?({quantity_phrase}|全部|所有)(?:枚|件|支|根|个|颗|把)?(?:吧)?[。！!]?",text.strip()) if pending else None
    if answer:
        qty=answer[1]
        text="拾起"+("所有的" if qty in ("全部","所有") else qty+"个")+pending
    match=re.fullmatch(r"(?:我(?:现在)?)?(?:再)?(?:捡起|拾起|捡回|拾回)(?:脚边的?|地上的?|地面上的?)?"
                       rf"(剩下的|余下的|全部的?|所有的?)?(?:({quantity_phrase})(?:枚|件|支|根|个|颗|把))?"
                       r"([^，。！？!?、]{1,32})[。！!]?",text.strip())
    if not match:return None
    from library_trade import _number
    item=match[3]
    if not any(row.get("item")==item and row.get("location")==world["location"] for row in state.get("ground_items",[])):return None
    count=match[2] or ""
    if count and (not re.fullmatch(number,count) or "几" in count or re.search(r"[一二两三四五六七八九]{2}",count)):
        return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],
                "pickup_quantity_item":item,"fixed_reply":f"你想拾取多少{item}？可以告诉我具体数量，或说「拾起所有的{item}」。"}
    candidate=copy.deepcopy(state)
    candidate["scene_location"]=world["location"]
    try:
        quantity=_number(match[2]) if match[2] else "all" if match[1] else 1
        rows=rules.apply(candidate,[{"op":"pickup","item":item,"quantity":quantity}],user_request=text)
    except rules.conditions.PickupShortfall as exc:
        reply={"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],"fixed_reply":str(exc)}
        if exc.available:
            reply["pickup_quantity_item"]=item
            reply["fixed_reply"]+="你想拾取多少？"
        return reply
    except ValueError as exc:
        return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],"fixed_reply":str(exc)}
    inventory=candidate["party"]["hero"]["inventory"]
    reply=f"{rows[-1]}背包里现在有{item} × {inventory[item]}。"
    if item in library_trade.COINS:
        reply+=f"钱袋合计折合 {library_trade.balance(inventory)} 铜币。"
    return {"state":candidate,"world":world,"sources":[],"plan":{},"outcomes":rows,
            "fixed_reply":reply}


def fighter_activation(text,state,world):
    match=re.fullmatch(r"(?:我(?:现在|想)?|现在)?(?:用|使用|发动|启动)(?:一下|一次)?(?:战士的?)?"
                       r"(?:(回气)(?:恢复体力|恢复生命值)?|(动作如潮))[。！!]*",text.strip())
    if not state["party"].get("hero") or not match:
        return None
    name=match[1] or match[2]
    source=library.read({"回气":"phb:r72-604","动作如潮":"phb:r72-708"}[name])
    evidence={"id":source["id"],"title":source["title"],"quote":source["text"].strip()}
    candidate=copy.deepcopy(state)
    try:
        outcomes=rules.apply(candidate,[{"op":"feature","actor":"hero","name":name}],[source],user_request=text)
    except ValueError as error:
        reply=str(error)
        outcomes=[]
    else:
        state=candidate
        hero=state["party"]["hero"]
        if name=="动作如潮":
            actions=rules.turn_budget(state,"hero")["action"]
            reply=f"{hero['name']}发动动作如潮，本回合还有 {actions} 个动作。你想怎么用？"
        else:
            reply=f"{hero['name']}使用了回气，当前生命值为 {hero['hp']}/{hero['max_hp']}。"
    return {"state":state,"world":world,"sources":[source],"evidence":[evidence],"plan":{},"outcomes":outcomes,"fixed_reply":reply}


def creation_checkpoint(text,state,world,recent):
    import rules_physique
    import growth_drafts
    import player_languages
    created=(rules.ability_generation.checkpoint(text,state,world) or growth_drafts.checkpoint(text,state,world) or player_languages.checkpoint(text,state,world) or rules_physique.checkpoint(text,state,world) or
             quick_build.resume_background_item(text,state,world,recent) or quick_build.resume_patron_spell(text,state,world,recent) or quick_build.resume_subclass(text,state,world,recent) or quick_build.checkpoint(text,state,world))
    if created is None and quick_build.guidance_only(text):
        return quick_build.guided_checkpoint(text,state,world)
    return created


def _run(action_id, text):
    start(action_id,text)
    while True:
        with connection() as db:
            row = db.execute("SELECT * FROM turns WHERE id=?",(action_id,)).fetchone()
            if not row:
                raise Conflict("行动已撤回。")
            state, world = game(db)
            recent = messages(db,world["epoch"],limit=9)
        lost=worldbook.is_lost(world)
        text=rules.hexes.followup(text,recent)
        text=cast_identity_followup(text,recent,state["party"].get("hero") or {})
        stage, ck = row["stage"], json.loads(row["checkpoint"])
        if isinstance(ck.get("state"), dict):
            recover_unfinished_hero(ck["state"])
        if stage=="done":
            return snapshot()
        if not state["party"].get("hero") and not (stage=="resolved" and ck.get("before_adventure")):
            reply = None
            if stage=="new":
                import player_languages
                reply = (creation_checkpoint(text,state,world,recent)
                         or quick_build.legacy_scam_prop(text,state,world)
                         or player_languages.creation_ruling(text,state,world)
                         or library_trade.inventory_query(text,state,world)
                         or daily_magic.prepared_list(text,state,world)
                         or daily_magic.spellbook_list(text,state,world))
                if reply is None and (reading:=handbook.named_reading(text,recent)):
                    answer,evidence=reading
                    reply={"state":state,"world":world,"sources":[],"evidence":evidence,"plan":{},"outcomes":[],"fixed_reply":answer}
                if reply is None:
                    reply=known_answer(text,state,world,recent)
            if reply is None and stage=="new":
                reply=quick_build.setup_dialogue(text,state,world,recent)
            reply=reply or waiting_for_hero(state,world)
            reply["before_adventure"]=True
            advance(action_id,stage,"resolved",reply)
            continue
        if stage=="new" and not lost and not world.get("story"):
            reply={"state":state,"world":world,"plan":{},"sources":[],"outcomes":[],"fixed_reply":worldbook.opening(world)}
            state["scene_location"]=world["location"]
            advance(action_id,stage,"resolved",reply)
            continue
        if stage=="new" and not state["combat"].get("active"):
            if inspected:=inspect_scene(text,state,world,action_id,recent):
                next_stage,data=inspected
                advance(action_id,stage,next_stage,data)
                continue
            if lost:
                pending=state.get("pending_departure")
                if (not pending and len(state["party"])>1 and recent and recent[-1]["role"]=="assistant"
                        and recent[-1]["text"].endswith(adventure_road.FORMATION_PROMPT)
                        and adventure_road.wagon_offered(world) and not state.get("road_journey")):
                    pending=state["pending_departure"]={"origin":world["location"],"positions":{},
                        "members":{k:c["id"] for k,c in state["party"].items()},"request":"恢复原护送行程"}
                if pending and (pending["origin"]!=world["location"] or pending.get("members")!={k:c["id"] for k,c in state["party"].items()}):
                    state.pop("pending_departure",None)
                    pending=None
                site=adventure_road.record(state)
                phase="formation" if pending else "ambush" if (world["location"]==adventure_road.SITE and site.get("active_ambush")) else None
                if phase and (choice:=adventure_road.interpret_transition(text,state,world,recent,phase)):
                    advance(action_id,stage,"initiative",road_checkpoint(choice,state,world))
                    continue
        if stage=="new" and lost and state.get("trail_fall_choice"):
            import adventure_trail
            advance(action_id,stage,"resolved",adventure_trail.resolve_fall(text,state,world))
            continue
        if stage=="new" and (inventory:=library_trade.inventory_query(text,state,world) or library_trade.uncertain_purchase(text,state,world) or player_catalog.equipment_query(text,state,world)):
            advance(action_id,stage,"resolved",inventory)
            continue
        if stage=="new" and (prepared:=daily_magic.prepared_list(text,state,world) or daily_magic.spellbook_list(text,state,world)):
            advance(action_id,stage,"resolved",prepared)
            continue
        if stage=="new" and "用语言学家专长选择" in text:
            import player_languages
            if ruling:=player_languages.creation_ruling(text,state,world):
                advance(action_id,stage,"resolved",ruling)
                continue
        if stage=="new" and (reading:=handbook.named_reading(text,recent)):
            reply,evidence=reading
            advance(action_id,stage,"resolved",{"sources":[],"evidence":evidence,"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":reply})
            continue
        if stage=="new" and "我以仪式施放鉴定术" in text and (materials:=rules.divination.chosen_identify_materials(text)):
            hero=state["party"].get("hero")
            if hero and handbook.explicit_action(text):
                try:
                    rules.divination.identify_material(hero,materials[0],materials,set().union(*rules.CLASS_FOCI.values()))
                except ValueError as exc:
                    hit=library.read(rules.divination.REF["鉴定术"])
                    quote=next(line for line in hit["text"].splitlines() if "珍珠" in line)
                    advance(action_id,stage,"resolved",{"sources":[hit],"state":state,"world":world,"plan":{},"outcomes":[],
                            "evidence":[{"id":hit["id"],"title":hit["title"],"quote":quote}],"fixed_reply":str(exc)})
                    continue
        if stage=="new" and (activation:=fighter_activation(text,state,world)):
            advance(action_id,stage,"resolved",activation)
            continue
        if stage=="new" and (spell:=state["party"].get("hero",{}).get("concentration")):
            name=re.escape(spell)
            end=r"(?:主动)?(?:结束|解除|停止|放弃)专注"
            stop=rf"(?:停止|中止|放弃)(?:施展|施放|施法|维持)?[「《]?{name}[」》]?"
            if re.fullmatch(rf"我?(?:{end}(?:[，,]\s*{stop})?|{stop})[。！!]*",text.strip()):
                outcome=rules.apply(state,[{"op":"end_concentration","actor":"hero"}])
                advance(action_id,stage,"resolved",{"state":state,"world":world,"sources":[],"plan":{},
                        "outcomes":outcome,"fixed_reply":f"你结束了对「{spell}」的专注。"})
                continue
            if (spell==rules.long_cast.PRAYER
                    and state["party"]["hero"].get("long_cast",{}).get("spell")==spell
                    and re.fullmatch(r"我?(?:继续|接着)(?:祷告|祈祷|(?:施展|维持|吟唱)治疗祷言)(?:[，,]用这[一个]*回合的动作维持治疗祷言)?[。！!]*",text.strip())):
                try:
                    started=state["minutes"]
                    outcome=rules.apply(state,[{"op":"continue_cast","actor":"hero"}],user_request=text)
                    reply="\n".join(outcome)
                    world["elapsed"]=round(world["elapsed"]+state["minutes"]-started,2)
                except ValueError as exc:
                    outcome=[]
                    reply=str(exc)
                advance(action_id,stage,"resolved",{"state":state,"world":world,"sources":[],"plan":{},
                        "outcomes":outcome,"fixed_reply":reply})
                continue
        if stage=="new" and (container:=carried_container(text,state,world)):
            advance(action_id,stage,"resolved",container)
            continue
        if stage=="new" and (prop:=quick_build.legacy_scam_prop(text,state,world)):
            advance(action_id,stage,"resolved",prop)
            continue
        slot=EXPLICIT_SLOT.fullmatch(text.strip()) if stage=="new" and state["party"].get("hero") else None
        if slot and (problem:=cast_identity_problem(slot,state["party"]["hero"])):
            hit=library.read("phb:r164-917")
            quote=hit["text"].split("你每一个已知法术",1)[1].split("。",1)[0]
            advance(action_id,stage,"resolved",{"state":state,"world":world,"plan":{},"outcomes":[],"sources":[hit],
                    "evidence":[{"id":hit["id"],"title":hit["title"],"quote":"你每一个已知法术"+quote+"。"}],
                    "fixed_reply":problem})
            continue
        if slot and slot["pool"]!="法术位":
            from library_trade import _number
            rank=_number(slot["rank"])
            card=state["party"]["hero"]
            slots=card.get("slots",[])
            pact=rules.build.pact_slot_display(card)
            contractual=slot["pool"].startswith("契约")
            if contractual:
                available=(pact.get("rank")==rank and pact.get("remaining",0)>0) or (rank==3 and pact.get("pearl_slots",0)>0)
            else:
                available=not pact.get("standalone") and len(slots)>=rank and slots[rank-1]>0
            if not available:
                hit=library.read("phb:p107-s6:1" if contractual else "phb:p201-s5:1")
                advance(action_id,stage,"resolved",{"state":state,"world":world,"plan":{},"outcomes":[],"sources":[hit],
                    "evidence":[{"id":hit["id"],"title":hit["title"],"quote":hit["text"].split("。",1)[0]+"。"}],
                    "fixed_reply":f"你的 {rank} 环{slot['pool']}剩余 0 格，这次施法没有开始。"})
                continue
        if stage=="new" and (trim:=finish_preparation_trim(text,state,world,recent)):
            advance(action_id,stage,"resolved",trim)
            continue
        if stage=="new" and (preparation:=preparation_request(text,state,world)):
            advance(action_id,stage,"resolved",preparation)
            continue
        if stage=="new" and (release:=release_held_target(text,state,world,recent)):
            advance(action_id,stage,"resolved",release)
            continue
        if stage=="new" and (pickup:=ground_pickup(text,state,world,recent)):
            advance(action_id,stage,"resolved",pickup)
            continue
        if stage=="new":
            import scene_doors
            if remembered:=scene_doors.recall(text,state,world):
                advance(action_id,stage,"resolved",{"sources":[],"evidence":[scene_doors.evidence()],"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":remembered})
                continue
        if stage=="new" and state.get("party"):
            import personal_recall
            query=personal_recall.followup(text,recent) or (text if personal_recall.wants(text) else None)
            if query:
                import message_chat
                import adventure_opening
                # These readers consult narrower records than the public journal.
                # A physical clue, private whisper or die receipt keeps its own
                # audience and source. Only previously witnessed recruitment is eligible.
                specific=(message_chat.recall(text,state,world)
                          or (adventure_opening.checkpoint(text,state,world,witnessed_turn) if lost and world["location"]!="冒险启程前" else None)
                          or known_answer(text,state,world,recent,consult_book=False))
                if specific is not None:
                    advance(action_id,stage,"resolved",specific)
                    continue
                with connection() as db:
                    history=messages(db,world["epoch"])
                sites=[]
                reply=personal_recall.lookup(query,state,world,history,sites)
                answer={"sources":[],"evidence":[],"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":reply}
                if sites:answer["personal_recall_menu"]={"question":query,"sites":sites}
                elif personal_recall.VISIT_ORDER.search(query):answer["personal_recall_question"]=query
                advance(action_id,stage,"resolved",answer)
                continue
        if lost and stage in ("new","retrieved"):
            adventure_lookout.prepare(state,world["location"])
            adventure_kennel.prepare(state,world["location"])
            adventure_bridge.prepare(state,world["location"])
        if stage=="new":
            import gnome_chat
            if gnome:=gnome_chat.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if gnome.get("fixed_reply") else "initiative",gnome)
                continue
            if hide:=rules.hiding.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if hide.get("fixed_reply") else "initiative",hide)
                continue
            if rules.hexes.question(text,state):
                advance(action_id,stage,"resolved",{"sources":[],"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":rules.hexes.ASK})
                continue
            if primal_answer:=rules.primal.checkpoint(text,state,world):
                advance(action_id,stage,"resolved",primal_answer)
                continue
            if pending_roll:=state.get("bardic_pending"):
                use=rules.bardic.answer_text(text)
                if use is None:
                    outcome=["刚才采用的 d20 骰面是 "+str(pending_roll["face"])+"。请回复“使用激励骰”或“保留”。"]
                else:
                    roll_start=len(state.get("rolls",[]))
                    outcome=rules.apply(state,[{"op":"bardic","mode":"decide","actor":pending_roll["actor"],"use":use}],user_request=text)
                    if scene:=pending_roll.get("scene"):
                        restored=[h for sid in scene["sources"] if (h:=library.read(sid))]
                        plan={**scene["plan"],"ops":[pending_roll["action_op"]]}
                        plan["激励骰决定"]="受益者已经"+("使用" if use else "保留")+"这枚骰子。按同一检定已给出的结果继续原行动。"
                        next_step={"sources":restored,"recall":scene.get("recall",""),"route_hint":scene.get("route_hint","沿用"),
                                   "bardic_original":scene["input"],"state":state,"plan":plan,"outcomes":outcome,
                                   "rolls":state["rolls"][roll_start:]}
                        advance(action_id,stage,"initiative",next_step)
                        continue
                h,e=rules.bardic.use_evidence()
                advance(action_id,stage,"resolved",{"sources":[h],"evidence":[e],"recall":"","state":state,"world":world,"plan":{},
                        "outcomes":outcome,"fixed_reply":"\n".join(outcome) or "该检定已经结算，主持保管暗骰结果。"})
                continue
            if dice_spell:=rules.spell_d4.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if dice_spell.get("fixed_reply") else "initiative",dice_spell)
                continue
            if maneuver:=rules.precision.checkpoint(text,state,world) or rules.maneuvers.checkpoint(text,state,world):
                advance(action_id,stage,"resolved" if maneuver.get("fixed_reply") else "initiative",maneuver)
                continue
            if breath:=rules.dragonborn.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if breath.get("fixed_reply") else "initiative",breath)
                continue
            import rules_armor
            if worn:=rules_armor.checkpoint(text,state,world):
                advance(action_id,stage,"resolved" if worn.get("fixed_reply") else "initiative",worn)
                continue
            import goodberry_chat
            if fruit:=goodberry_chat.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if fruit.get("fixed_reply") else "initiative",fruit)
                continue
            import adventure_delivery
            import renown
            if reputation:=renown.checkpoint(text,state,world,recent,action_id):
                advance(action_id,stage,"resolved",reputation)
                continue
            delivery=adventure_delivery.checkpoint(text,state,world,action_id) if lost else None
            if delivery is not None:
                advance(action_id,stage,"resolved",delivery)
                continue
            import simple_cast
            import message_chat
            if whisper:=message_chat.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if whisper.get("fixed_reply") else "initiative",whisper)
                continue
            if aid:=rules.stabilization.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if aid.get("fixed_reply") else "initiative",aid)
                continue
            import mobility_chat
            import help_chat
            if support:=help_chat.checkpoint(text,state,world):
                advance(action_id,stage,"resolved" if support.get("fixed_reply") else "initiative",support)
                continue
            if movement:=mobility_chat.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if movement.get("fixed_reply") else "initiative",movement)
                continue
            import alarm_chat
            if ward:=alarm_chat.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if ward.get("fixed_reply") else "initiative",ward)
                continue
            if silent:=rules.silence.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if silent.get("fixed_reply") else "initiative",silent)
                continue
            import minor_magic_chat
            if trick:=minor_magic_chat.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if trick.get("fixed_reply") else "initiative",trick)
                continue
            import mending_chat
            import mage_hand_chat
            if spectral:=mage_hand_chat.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if spectral.get("fixed_reply") else "initiative",spectral)
                continue
            if repair:=mending_chat.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if repair.get("fixed_reply") else "initiative",repair)
                continue
            import shillelagh_chat
            import dancing_lights_chat
            if lights:=dancing_lights_chat.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if lights.get("fixed_reply") else "initiative",lights)
                continue
            if fury:=rules.rage.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if fury.get("fixed_reply") else "initiative",fury)
                continue
            if wood:=shillelagh_chat.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if wood.get("fixed_reply") else "initiative",wood)
                continue
            personal_spell=simple_cast.checkpoint(text,state,world,recent)
            if personal_spell is not None:
                advance(action_id,stage,"resolved" if personal_spell.get("fixed_reply") else "initiative",personal_spell)
                continue
            import familiar_chat
            conjuring=familiar_chat.checkpoint(text,state,world,recent)
            if conjuring is not None:
                advance(action_id,stage,"resolved" if conjuring.get("fixed_reply") else "initiative",conjuring)
                continue
            import thoughts_chat
            import charm_chat
            import weapon_bond_chat
            if paladin:=rules.divination.paladin_checkpoint(text,state,world):
                advance(action_id,stage,"resolved",paladin)
                continue
            if bond:=weapon_bond_chat.checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved" if bond.get("fixed_reply") else "initiative",bond)
                continue
            if social_spell:=charm_chat.checkpoint(text,state,world):
                advance(action_id,stage,"resolved" if social_spell.get("fixed_reply") else "initiative",social_spell)
                continue
            reading=thoughts_chat.checkpoint(text,state,world)
            if reading is not None:
                advance(action_id,stage,"resolved" if reading.get("fixed_reply") else "initiative",reading)
                continue
            import spell_copy
            copied=spell_copy.checkpoint(text,state,world,recent)
            if copied is not None:
                advance(action_id,stage,"resolved" if copied.get("fixed_reply") else "initiative",copied)
                continue
            import knowledge_domain
            blessing=knowledge_domain.checkpoint(text,state,world)
            if blessing is not None:
                advance(action_id,stage,"resolved" if blessing.get("fixed_reply") else "initiative",blessing)
                continue
            prepared=daily_magic.checkpoint(text,state,world,recent)
            if prepared is not None:
                advance(action_id,stage,"resolved" if prepared.get("fixed_reply") else "initiative",prepared)
                continue
            if created:=creation_checkpoint(text,state,world,recent):
                advance(action_id,stage,"resolved",created)
                continue
            lesson=rules.rules_downtime.booked_lesson(text,state,world)
            if lesson is not None:
                advance(action_id,stage,"resolved" if lesson.get("fixed_reply") else "initiative",lesson)
                continue
            investigation=(rules.rules_downtime.research.report(text,state,world) or
                           rules.rules_downtime.research.continuation(text,state,world,recent))
            if investigation is not None:
                advance(action_id,stage,"resolved" if investigation.get("fixed_reply") else "initiative",investigation)
                continue
            if answer:=known_answer(text,state,world,recent):
                advance(action_id,stage,"resolved",answer)
                continue
            if account:=party_witnesses.report(text,state,world,recent,lambda role,ident:last_observation(world["epoch"],role,ident)):
                if "draft" in account:
                    account["witness_receipt"]=party_witnesses.settle(state,{},account["draft"],text)
                    director.remember(world,account["draft"],0,action_id)
                advance(action_id,stage,"resolved",account)
                continue
            if lost:
                import adventure_trail
                import adventure_opening
                if opening:=adventure_opening.checkpoint(text,state,world,witnessed_turn):
                    advance(action_id,stage,"resolved" if opening.get("fixed_reply") else "initiative",opening)
                    continue
                import adventure_mine_route
                if approach:=adventure_mine_route.checkpoint(text,state,world,action_id):
                    advance(action_id,stage,"resolved",approach)
                    continue
                if bridge:=adventure_bridge.local_intent(text,state,world):
                    roll_start=len(state["rolls"])
                    draft,outcomes=adventure_bridge.execute(bridge,state,world)
                    advance(action_id,stage,"initiative",{"sources":list(adventure_bridge.sources()),"recall":"","state":state,
                        "plan":{"ops":[],"road_scene":draft},"outcomes":outcomes,"rolls":state["rolls"][roll_start:]})
                    continue
                den=adventure_kennel.local_intent(text,state,world)
                if den:
                    roll_start=len(state["rolls"])
                    draft,outcomes=adventure_kennel.execute(den,state,world)
                    accounts=draft.pop("_kennel_accounts",{})
                    advance(action_id,stage,"initiative",{"sources":list(adventure_kennel.sources()),"recall":"","state":state,
                        "kennel_accounts":accounts,"plan":{"ops":[],"road_scene":draft},"outcomes":outcomes,"rolls":state["rolls"][roll_start:]})
                    continue
                guard=adventure_lookout.local_intent(text,state,world)
                if guard:
                    roll_start=len(state["rolls"])
                    draft,outcomes=adventure_lookout.execute(guard,state,world)
                    advance(action_id,stage,"initiative",{"sources":list(adventure_lookout.sources()),"recall":"","state":state,
                        "plan":{"ops":[],"road_scene":draft},"outcomes":outcomes,"rolls":state["rolls"][roll_start:]})
                    continue
                trail=adventure_trail.local_intent(text,state,world)
                if trail:
                    roll_start=len(state["rolls"])
                    draft,outcomes=adventure_trail.execute(trail,state,world)
                    advance(action_id,stage,"initiative",{"sources":list(adventure_trail.sources()),"recall":"","state":state,
                        "plan":{"ops":[],"road_scene":draft},"outcomes":outcomes,"rolls":state["rolls"][roll_start:]})
                    continue
                road=adventure_road.local_intent(text,state,world)
                if (not road and len(state["party"])>1 and adventure_road.wagon_offered(world)
                        and not state.get("road_journey") and not adventure_road.record(state)
                        and adventure_road._at_departure(world["location"],(adventure_road._departure(world) or {}).get("location"))):
                    road=adventure_road.interpret_transition(text,state,world,recent,"origin")
                if road:
                    advance(action_id,stage,"initiative",road_checkpoint(road,state,world,request=text))
                    continue
            if receipt:=rules.bardic.jack_question(text,state,world) or hit_die_reply(text,state,world) or potion_reply(text,state,world) or pearl_reply(text,state,world) or staff_armor_reply(text,state,world) or flexible_casting_reply(text,state,world) or dragon_wings_reply(text,state,world) or affinity_duration_reply(text,state,world) or dragon_ancestor_reply(text,state,world) or draconic_resilience_reply(text,state,world):
                advance(action_id,stage,"resolved",receipt)
                continue
            if plain_short_rest(text) and state["party"] and not state["combat"].get("active") and any(c["status"]=="alive" for c in state["party"].values()):
                hit=library.read("phb:r186-1215")
                quote=hit["text"].split("\n",2)[2].strip().split("。",2)
                quote="。".join(quote[:2])+"。"
                proof={"id":hit["id"],"title":hit["title"],"quote":quote}
                op={"op":"rest","kind":"short"}
                roll_start=len(state["rolls"])
                sources=[hit]
                proofs=[proof]
                if any(c.get("class_levels",{}).get("术士",0)>=20 for c in state["party"].values()):
                    trait=library.read("phb:r102-1136")
                    sources.append(trait)
                    proofs.append({"id":trait["id"],"title":trait["title"],"quote":trait["text"].split("\n",2)[2].strip()})
                outcomes=rules.apply(state,[op],sources,user_request=text)
                plan={"ops":[op],"verified":proofs,"citations":[h["id"] for h in sources],
                      "guidance":"在当前地点描写一小时休整。地点、目的地和路线信息沿用已见证的事实；休息结束后由玩家决定下一步。"}
                advance(action_id,stage,"initiative",{"state":state,"sources":sources,"recall":"",
                    "plan":plan,"outcomes":outcomes,"rolls":state["rolls"][roll_start:]})
                continue
            sources, recall, missing, required = director.look_up(text,recent,state,world)
            mode=recall.get("mode","行动") if isinstance(recall,dict) else "行动"
            if handbook.explicit_action(text) or check_request.intent(text)=="current":mode="行动"
            topic=recall.get("topic","") if isinstance(recall,dict) else recall
            data = {"sources":sources,"recall":topic,"missing":missing,"mode":mode,"ground":isinstance(recall,dict),
                    "route_hint":recall.get("route_hint","沿用") if isinstance(recall,dict) else "沿用"}
            if isinstance(recall,dict) and isinstance(recall.get("wager"),dict):
                data.update(mode="行动",wager=recall["wager"])
                mode="行动"
            if mode=="查规则":
                reply,evidence=handbook.answer(text,state,recent)
                data.update(state=state,world=world,plan={},outcomes=[],fixed_reply=reply,evidence=evidence)
                advance(action_id,stage,"resolved",data)
                continue
            if missing and required:
                note = "你翻了翻随身物品，里面没有" + "、".join(missing) + "。你打算从哪里弄到它，还是换个办法？"
                data.update(state=state,world=world,plan={},outcomes=[],draft={"observations":note},fixed_reply=note)
                advance(action_id,stage,"resolved",data)
            else:
                advance(action_id,stage,"retrieved",data)
            continue
        if stage=="retrieved" and ck.get("mode")=="行动" and not ck.get("missing"):
            # Old pending turns have retrieved sources but have not committed any
            # dice, time, cargo or position. Recover recognized departures under the same ID.
            if lost and (road:=adventure_road.local_intent(text,state,world)) in {"resume","journey"}:
                advance(action_id,stage,"initiative",road_checkpoint(road,state,world,request=text))
                continue
            if rules.rules_travel.relevant(text):
                present={hit["id"] for hit in ck["sources"]}
                ck["sources"].extend(hit for hit in rules.rules_travel.references(text,state) if hit["id"] not in present)
        ctx = director.context(ck.get("bardic_original",text),recent,state,world,ck["sources"],ck.get("recall","")) if stage!="resolved" else {}
        if ck.get("wager"):ctx["本轮约定比赛"]=ck["wager"]
        ctx["玩家选择的路线"]=ck.get("route_hint","沿用")
        if ck.get("missing"):
            ctx["无法执行的部分"] = {"不存在于背包的声称持有物":ck["missing"],"处理":"忽略依赖该物品的动作。明确说明缺少该物。"}
        if stage=="retrieved":
            ctx["先查书"]=ck.get("ground",False)
            if quick_build.guidance_only(text):
                advance(action_id,stage,"resolved",quick_build.guided_checkpoint(text,state,world))
                continue
            if (not ck.get("wager") and check_request.intent(text)!="current" and not rules.rules_downtime.research.undertaking(text) and world.get("epoch",0)==0 and worldbook.recalling_terms(text,world.get("story")) and not state.get("combat",{}).get("active") and not ck.get("missing")):
                plan,new_state,outcomes,rolls={"ops":[],"recap":True,"guidance":"复述已经约定的事实，保留玩家决定是否动身、接取或交付的权利。"},state,[],[]
            elif ck.get("mode")=="交谈" and not director.mechanical_request(text) and not state.get("combat",{}).get("active") and not ck.get("missing"):
                plan,new_state,outcomes,rolls={"ops":[],"guidance":"仅叙述对话或普通观察。若需要检定、支出或选择，停在其前。"},state,[],[]
            else:
                plan, new_state, outcomes, rolls = apply_plan(ctx,state,ck["sources"],world=world)
            ck.update(plan=plan,state=new_state,outcomes=outcomes,rolls=rolls)
            if new_state.get("precision_pending") or rules.parry.pending_type(new_state):
                if rules.parry.pending_type(new_state) in ("primal_pending","relentless_pending","weapon_die_pending","endurance_pending","fighter_save_pending","diamond_pending"):
                    import rules_rage
                    sid={"primal_pending":rules.primal.MIGHT,"relentless_pending":rules_rage.RELENTLESS,"endurance_pending":"phb:r41-815","fighter_save_pending":"phb:r72-1203","diamond_pending":"phb:r79-578","weapon_die_pending":"phb:r72-350"}[rules.parry.pending_type(new_state)]
                    proof=rules.primal.evidence(sid)
                    if not any(ref["id"]==proof["id"] for ref in plan.setdefault("verified",[])):plan["verified"].append(proof)
                ck.update(evidence=plan.get("verified",[]),world=world,fixed_reply="\n".join(outcomes))
                advance(action_id,stage,"resolved",ck)
                continue
            if plan.get("unrolled"):
                ck.update(world=world,fixed_reply=plan["unrolled"])
                advance(action_id,stage,"resolved",ck)
                continue
            if pending_choice:=new_state.get("bardic_pending") or new_state.get("spell_die_pending"):
                pending_choice["scene"]={"input":text,"recall":ck.get("recall",""),"route_hint":ck.get("route_hint","沿用"),
                    "sources":[h["id"] for h in ck["sources"]],"plan":{k:v for k,v in plan.items() if k in ("risk","guidance","verified","citations")}}
                ck.update(evidence=plan.get("verified",[]),world=world,fixed_reply="\n".join(outcomes))
                advance(action_id,stage,"resolved",ck)
                continue
            advance(action_id,stage,"initiative",ck)
        elif stage.startswith("initiative"):
            more = npc_step(ctx,ck,recent)
            if pending_key:=rules.parry.pending_type(ck["state"]):
                pending=ck["state"][pending_key]
                if pending_key=="optional_pending":
                    refs,proof=[],[]
                elif pending_key=="parry_pending":
                    refs,proof=rules.maneuvers.evidence(rules.actor(ck["state"],pending["question"]["defender"]),rules.parry.NAME)
                else:
                    import rules_rage
                    sid={"primal_pending":rules.primal.MIGHT,"relentless_pending":rules_rage.RELENTLESS,"endurance_pending":"phb:r41-815","fighter_save_pending":"phb:r72-1203","diamond_pending":"phb:r79-578","weapon_die_pending":"phb:r72-350"}[pending_key]
                    refs,proof=[library.read(sid)],[rules.primal.evidence(sid)]
                for hit in refs:
                    if not any(h["id"]==hit["id"] for h in ck["sources"]):ck["sources"].append(hit)
                ck.update(evidence=proof,fixed_reply="\n".join(ck["outcomes"]))
                advance(action_id,stage,"resolved",ck)
                continue
            advance(action_id,stage,f"initiative-{ck['npc_steps']}" if more else "rolled",ck)
        elif stage=="rolled":
            after = ck["state"]
            if not state["party"].get("hero") and not after["party"].get("hero"):
                advance(action_id,stage,"resolved",waiting_for_hero(state,world))
                continue
            thresholds = library.xp_thresholds()
            for key,card in after["party"].items():
                previous = state["party"].get(key,{})
                if card["level"]<20 and previous.get("xp",0)<thresholds[card["level"]]<=card["xp"]:
                    ck["outcomes"].append(f"{card['name']}已达到 {card['level']+1} 级的累计经验门槛。可以在聊天中选择升级。")
            old_hero = state["party"].get("hero") or {}
            new_hero = after["party"].get("hero") or {}
            changed = old_hero.get("id") and old_hero.get("id")!=new_hero.get("id")
            if changed:
                world["epoch"] += 1
                ctx["近期对话"] = []
                ctx["当前主角视角编号"] = world["epoch"]
                ctx["权威角色与战局"] = {k:v for k,v in after.items() if k not in ("concealed_threats","rolls","fallen","message_threads")}
                ctx["新主角入场"] = "世界档案中先前的可见标志只属于前任。当前主角第一次来到这里；只有该主角实际观察到的事，或见证者在本次叙述中真正告诉他的情报，才能成为他的知识。不能替他说话。"
            ctx["_prior_secrets"]={m["topic"]:m for m in world["memories"] if m["kind"]=="secret" and not m.get("sealed")}
            if lost and ck["plan"].get("risk"):
                ck["plan"]["risk"]=adventure_bridge.public_risk(ctx,after,ck["plan"]["risk"])
            ctx["_engine_settled"]=after!=state
            if ck["plan"].get("concealed") and ck["plan"].get("observed_scene"):
                threat=after["concealed_threats"][ck["plan"]["concealed"]["key"]]
                name=threat["owner"]
                profile=world.get("people",{}).get(name,{}).get("interest",{})
                facts=director.public_scene(text,recent,threat["place"],name,profile)
                facts["可见事实"]=ck["plan"]["observed_scene"]
                facts["已结算"]=ck["outcomes"]
                draft=director.resolve({},{},[],[],{},observation=facts)
                ck["plan"].pop("risk",None)
            else:
                draft = director.resolve(ctx,ck["plan"],ck["outcomes"],ck["rolls"],after,people=world.get("people",{}))
            for key,threat in after.get("concealed_threats",{}).items():
                worldbook.keep_threat(world,key,threat,action_id)
            if "_whispers" in draft:
                # Words whispered in character are not a world event, a witnessed
                # door, or evidence that a request inside the whisper happened.
                ck["witness_receipt"]=party_witnesses.settle(after,ck["plan"],draft,text)
                elapsed=max(0,after["minutes"]-state["minutes"])
                world["elapsed"]=round(world["elapsed"]+elapsed,2)
                ck.update(draft=draft,world=world)
                advance(action_id,stage,"resolved",ck)
                continue
            if lost:adventure_bridge.reconcile(after,draft,ck["outcomes"])
            if lore:=draft.pop("ranger_lore_evidence",None):
                verified=rules.rules_ranger.ordinary_lore(ctx,ck["plan"],after)
                if verified and verified["ranger_lore_evidence"]==lore:
                    ck["evidence"]=[*ck["plan"].get("verified",[]),lore]
            if rules.inspiration.award(after,draft,action_id,ck["outcomes"]):
                ref=library.read(rules.inspiration.GAIN)
                quote=ref["text"].split("面对某件事情时",1)[0].partition("Gaining Inspiration")[2].strip()
                ck["evidence"]=[*ck["plan"].get("verified",[]),{"id":ref["id"],"title":ref["title"],"quote":quote}]
            rules.rules_travel.anchor_scene(draft,ctx,after,ck["plan"])
            if lost:
                adventure_road.track_scene(after,ctx,ck["plan"],draft)
                adventure_lookout.observe(after,ctx,draft)
                if not ck["plan"].get("road_scene"):adventure_kennel.observe(after,ctx,draft)
                import adventure_delivery
                adventure_delivery.observe(after,ctx,draft)
            elapsed = max(0,after.get("minutes",0)-state.get("minutes",0))
            ck["witness_receipt"]=party_witnesses.settle(after,ck["plan"],draft,text)
            if "witnessed_for" in ck["witness_receipt"]:
                draft["_hero_saw_doors"]="hero" in ck["witness_receipt"]["witnessed_for"]
            if ck["witness_receipt"].get("withheld"):
                ck["outcomes"]=[]
                ck["plan"].pop("risk",None)
            if after.get("hiding"):rules.hiding.observe_turn(after,text,draft)
            rules.alarm.observed_doors(after,world,draft,text,ck["outcomes"],ck["plan"])
            director.remember(world,draft,elapsed,action_id,outcomes=ck["outcomes"])
            rules.mending.distinguish_claim(world,action_id,text)
            if state.get("scene_location")!=world["location"]:
                for row in after.get("scene_defects",{}).get(state.get("scene_location"),[]):
                    if row["anchor"] is None:row["reach"]=False
            after["scene_location"]=world["location"]
            rules.mage_hand.service(after,[])
            if state.get("scene_location")!=world["location"]:after.pop("help_actions",None)
            rules.alarm.scene_changed(after,world["location"])
            for role,card in after["party"].items():
                rules.mending.record_visible(after,(w for w in rules.mending.witnesses(world,role,card) if w["action"]==action_id),role)
            rules.familiars.tick(after)
            rules.exploration_magic.service(after,[])
            rules.silence.service(after)
            for unit in [*after["party"].values(),*after.get("fallen",[])]:
                if unit.get("status")=="dead":
                    unit.setdefault("died_location",world["location"])
            for key,unit in after.get("enemies",{}).items():
                if key not in state.get("enemies",{}) and (not lost or unit.get("adventure_site") not in {adventure_lookout.KEY,adventure_kennel.KEY,adventure_bridge.KEY}):
                    unit["location"] = world["location"]
            if world["elapsed"] > after.get("minutes",0):
                rules.clock(after,world["elapsed"]-after.get("minutes",0))
            import knowledge_domain
            if not ck["witness_receipt"].get("withheld") and (notice:=knowledge_domain.expiry_receipt(state,after)):
                ck["outcomes"].append(notice)
                _,cite=knowledge_domain.evidence(knowledge_domain.AGES_REF)[0]
                verified=ck.setdefault("evidence",list(ck["plan"].get("verified",[])))
                if not any(e["id"]==cite["id"] for e in verified):verified.append(cite)
            ck.update(draft=draft,world=world)
            advance(action_id,stage,"resolved",ck)
        elif stage=="resolved":
            if not state["party"].get("hero") and not ck["state"]["party"].get("hero"):
                scene_changed=any(ck["state"].get(field)!=state.get(field) for field in ("minutes","scene_location","scene_positions","combat","enemies","ground_items"))
                if ck["world"] != world or scene_changed or not ck.get("fixed_reply"):
                    ck = waiting_for_hero(state,world)
            if ck.get("fixed_reply") and any(op.get("op")=="prepare" for op in ck.get("plan",{}).get("ops",[])):
                spent=ck["state"]["minutes"]-state["minutes"]
                ck["world"]["elapsed"]=max(ck["world"]["elapsed"],round(world["elapsed"]+spent,2))
            world = ck["world"]
            reply = ck.get("fixed_reply") or director.narrate(ck["draft"],ck["plan"].get("risk",""))
            if world.get("campaign_id","lost_mine")!="lost_mine" and not world.get("story") and ck["state"]["party"].get("hero"):
                reply+="\n\n"+worldbook.opening(world)
                ck["state"]["scene_location"]=world["location"]
            cited = ck["plan"].get("citations",[])
            sources = [h["title"] for h in ck["sources"] if h["kind"] in ("phb","dmg") and h["id"] in cited]
            evidence=ck.get("evidence",ck.get("plan",{}).get("verified",[]))
            if ck.get("draft",{}).get("arcane_only"):
                allowed={*rules.divination.REF.values(),rules.divination.ID_RULE}
                evidence=[e for e in evidence if e["id"] in allowed]
                sources=[h["title"] for h in ck["sources"] if h["id"] in allowed and h["id"] in cited]
            sources.extend(e["title"] for e in evidence)
            message = {"role":"assistant","text":reply,"rolls":ck["outcomes"],"sources":list(dict.fromkeys(sources)),"evidence":evidence,"action_id":action_id}
            if ck.get("creation_discussion"):message["creation_discussion"]=True
            if ck.get("open_hero_builder"):
                message["open_hero_builder"] = True
            rolls_by_text = defaultdict(deque)
            for roll in ck["state"].get("rolls",[])[len(state.get("rolls",[])):]:
                if not roll.get("hidden"):
                    rolls_by_text[roll["text"]].append(roll)
            matched = [rolls_by_text[line].popleft() if rolls_by_text.get(line) else {} for line in ck["outcomes"]]
            faces_by_row = [roll.get("faces") or None for roll in matched]
            repeated=[index for index,roll in enumerate(matched) if roll.get("previewed_save")]
            pending_save=ck["state"].get("fighter_save_pending")
            diamond=ck["state"].get("diamond_pending")
            if diamond and diamond.get("public_faces") and diamond!=state.get("diamond_pending"):
                prompt=rules.parry.diamond_prompt(ck["state"],diamond)
                if prompt in ck["outcomes"]:faces_by_row[ck["outcomes"].index(prompt)]=diamond["public_faces"]
            if pending_save and pending_save!=state.get("fighter_save_pending") and not pending_save["question"].get("hidden"):
                prompt=rules.parry.fighter_save_prompt(ck["state"],pending_save)
                if prompt in ck["outcomes"]:
                    faces_by_row[ck["outcomes"].index(prompt)]=pending_save["question"]["faces"]
            pending=ck["state"].get("weapon_die_pending")
            if pending:
                q=pending["question"]
                prompt=rules.parry.weapon_prompt(ck["state"],pending)
                if prompt in ck["outcomes"] and q!=state.get("weapon_die_pending",{}).get("question"):
                    if all(face>2 for face in q["faces"][:q["index"]]):
                        faces_by_row[ck["outcomes"].index(prompt)]=q["faces"]
            parry_preview=ck["state"].get("parry_pending") or {}
            previous_preview=deque((state.get("parry_pending") or {}).get("public_rolls",[]))
            if previous_preview and not parry_preview:
                for index,(line,faces) in enumerate(zip(ck["outcomes"],faces_by_row)):
                    if previous_preview[0]=={"text":line,"faces":faces}:
                        repeated.append(index)
                        previous_preview.popleft()
                        if not previous_preview:break
            if repeated:message["previewed_roll_rows"]=repeated
            if parry_preview and parry_preview!=state.get("parry_pending"):
                preview=parry_preview.get("public_rolls",[])
                message["rolls"]=[*message["rolls"],*(r["text"] for r in preview)]
                faces_by_row.extend(r["faces"] for r in preview)
            if faces_by_row:
                message["faces_by_row"] = faces_by_row
            if ck.get("private_message_query"):message["private_spell"]=True
            if ck.get("berry_meal_choice"):
                message["berry_meal_choice"]=ck["berry_meal_choice"]
                message["reply_options"]=["吃一枚","先不吃"]
            if ck["state"].get("trail_fall_choice"):message["reply_options"]=["使用轻身坠","不用轻身坠"]
            elif choice:=rules.parry.pending_type(ck["state"]):
                message["reply_options"]=list(rules.parry.REPLY_OPTIONS[choice])
                if choice=="parry_pending" and ck["state"][choice]["question"].get("pools"):
                    message["reply_options"]=["使用职业骰","使用专长骰","保留卓越骰"]
            elif ck["state"].get("bardic_pending"):
                message["reply_options"]=["使用诗人激励骰","保留诗人激励骰"]
            elif ck["state"].get("precision_pending"):
                message["reply_options"]=rules.precision.reply_options(ck["state"])
            elif pending_die:=ck["state"].get("spell_die_pending"):
                spell=pending_die["spell"]
                message["reply_options"]=["使用"+spell,"保留"+spell]
            if ck.get("personal_recall_menu"):message["personal_recall_menu"]=ck["personal_recall_menu"]
            if ck.get("pickup_quantity_item"):message["pickup_quantity_item"]=ck["pickup_quantity_item"]
            if ck.get("release_targets"):message["release_targets"]=ck["release_targets"]
            if ck.get("personal_recall_question"):message["personal_recall_question"]=ck["personal_recall_question"]
            if not ck.get("fixed_reply") and ck.get("draft",{}).get("observations"):
                import rules_group_checks
                message["scene_place"]=world["location"]
                message["scene_offset"]=len(reply)-len(ck["draft"]["observations"].strip())
                message["scene_moment"]=rules_group_checks.moment(ck["state"])
                if ck["draft"].get("relayed"):message["scene_relay"]=True
                message.update(ck.get("witness_receipt") or party_witnesses.settle(ck["state"],ck["plan"],ck["draft"],text))
                if ck.get("kennel_accounts"):
                    message.setdefault("individual_accounts",{}).update(ck["kennel_accounts"])
                    message["observation"]=True
                import renown
                if not message.get("private_spell") and (notices:=renown.settle(state,ck["state"],world,ck,text,action_id,message)):
                    message["rolls"]=[*message["rolls"],*notices]
                    proof=renown.evidence(renown.SOURCE)
                    message["evidence"]=[*message["evidence"],proof]
                    message["sources"]=list(dict.fromkeys([*message["sources"],proof["title"]]))
            with connection() as db:
                table=table_store.current.get()
                if table:table_store.attach(db)
                message["stats"]=call_totals(db,action_id)
                started=db.execute("SELECT started_ms FROM turns WHERE id=?",(action_id,)).fetchone()[0]
                if started is not None:
                    message["stats"]["elapsed_ms"]=max(0,time.time_ns()//1_000_000-started)
                missing=db.execute("SELECT count(*) FROM api_calls WHERE turn_id=? AND (input IS NULL OR output IS NULL)",(action_id,)).fetchone()[0]
                if missing:message["stats"]["unreported_calls"]=missing
                cur = db.execute("UPDATE turns SET stage='done',message=?,epoch=?,checkpoint='{}' WHERE id=? AND stage=?",
                                 (dump(message),world["epoch"],action_id,stage))
                if not cur.rowcount:
                    raise Conflict("回合已由另一请求完成，请刷新。")
                db.execute("UPDATE game SET state=?,world=? WHERE id=1",(dump(ck["state"]),dump(world)))
                if table:table_store.sync(db,ck["state"]["party"].get("hero"),world,table)
            return snapshot()

