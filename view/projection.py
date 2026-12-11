from engine import scene_coordinates as geo
from engine import ability_generation
from engine import attacks
from engine import barbarian_instinct
from engine import characters
from engine import checks
from engine import initiative
from engine import oath_atonement
from engine import rules_bardic
from engine import rules_beasts
from engine import rules_build
from books import catalog as rules_catalog
from engine import rules_conditions
from engine import rules_d4
from engine import rules_downtime, world_clock
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_familiar
from engine import rules_forms
from engine import rules_gnomes
from engine import rules_hex
from engine import rules_hiding
from engine import rules_long_cast
from engine import rules_mage_hand
from engine import rules_primal
from engine import rules_scene_objects
from engine import rules_tactics
from engine import rules_thoughts
from books import library
from view import witnesses as party_witnesses
from view import plain_receipts
from view import player_catalog
from view import player_journal
from view.creation_catalog import DWARF_TOOLS
from books import table_store
from engine import custody, entourage
from storage import persistence, snapshots


def unfinished_scam_prop(state):
    draft=state.get("unfinished_hero",{})
    choices=draft.get("choices")
    if draft.get("background")=="骗子" and isinstance(choices,dict):
        prop=choices.get("行骗道具")
        if isinstance(prop,str) and prop in rules_build.SCAM_PROPS:return prop
    return ""


def unfinished_background_kit(state):
    draft=state.get("unfinished_hero",{})
    background=draft.get("background")
    choices=draft.get("choices")
    if not isinstance(background,str) or not isinstance(choices,dict):return ""
    label={"士兵":"游戏用具","侍僧":"祈祷用品"}.get(background,"背景起始工具")
    kit=choices.get(label)
    return kit if kit in rules_build.background_kit_options(background) else ""


def unfinished_first_feat(state):
    draft=state.get("unfinished_hero",{})
    feats=draft.get("feats")
    if draft.get("race")!="变体人类" or not isinstance(feats,list) or not feats:return None
    name=feats[0]
    if not isinstance(name,str) or name not in rules_build.FEATS:return None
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
    if not all(isinstance(key,str) and key in rules_catalog.ABILITIES for key in picks):return []
    return [] if race=="半精灵" and "cha" in picks else picks


def unfinished_extra_languages(state):
    draft=state.get("unfinished_hero",{})
    provenance=draft.get("creation_languages")
    choices=draft.get("choices")
    picks=provenance.get("selected") if isinstance(provenance,dict) else None
    if picks is None and isinstance(choices,dict):picks=choices.get("额外语言")
    if not isinstance(picks,list) or not all(isinstance(n,str) and n in rules_build.LANGUAGES for n in picks):return []
    return list(dict.fromkeys(picks))


def unfinished_class_skills(state):
    draft=state.get("unfinished_hero",{})
    job=draft.get("class")
    choices=draft.get("choices")
    if not isinstance(job,str) or job not in rules_catalog.CLASS or not isinstance(choices,dict):return []
    picks=choices.get("职业技能")
    count,allowed=rules_catalog.CLASS[job][-2:]
    pool=rules_catalog.SKILL if allowed=="*" else allowed.split()
    if not isinstance(picks,list) or len(picks)!=count or not all(isinstance(s,str) and s in pool for s in picks):return []
    return picks if len(set(picks))==count else []


def unfinished_race_skills(state):
    draft=state.get("unfinished_hero",{})
    choices=draft.get("choices")
    count={"半精灵":2,"变体人类":1}.get(draft.get("race")) if isinstance(draft.get("race"),str) else None
    picks=choices.get("种族技能") if isinstance(choices,dict) else None
    if not isinstance(picks,list) or len(picks)!=count:return []
    if not all(isinstance(skill,str) and skill in rules_catalog.SKILL for skill in picks):return []
    return picks if len(set(picks))==count else []


def unfinished_racial_cantrip(state):
    draft=state.get("unfinished_hero",{})
    spells=draft.get("racial_spells")
    if draft.get("race")!="高等精灵" or not isinstance(spells,dict):return ""
    wizard=rules_catalog.tables()[0]["法师"]
    picks=[name for name,rank in spells.items() if type(rank) is int and rank==0 and wizard.get(name)==0]
    return picks[0] if len(picks)==1 else ""


def unfinished_dwarf_tool(state):
    draft=state.get("unfinished_hero",{})
    choices=draft.get("choices")
    if draft.get("race") not in ("丘陵矮人","山地矮人") or not isinstance(choices,dict):return ""
    picks=choices.get("矮人工艺")
    if not isinstance(picks,list) or len(picks)!=1:return ""
    tool="泥瓦匠工具" if picks[0]=="石匠工具" else picks[0]
    return tool if tool in DWARF_TOOLS else ""


def unfinished_ancestors(state):
    draft=state.get("unfinished_hero",{})
    choices=draft.get("choices")
    result={}
    if not isinstance(choices,dict):return result
    race=choices.get("龙族先祖")
    if draft.get("race")=="龙裔" and isinstance(race,str) and race in rules_build.DRAGONS:
        result["ancestry"]=race
    lineage=choices.get("巨龙先祖")
    if draft.get("class")=="术士" and draft.get("subclass")=="龙族血脉" and isinstance(lineage,list) and len(lineage)==1:
        if isinstance(lineage[0],str) and lineage[0] in rules_build.DRAGONS:result["dragonAncestor"]=lineage[0]
    return result


def unfinished_knowledge_blessing(state):
    from engine import knowledge_domain
    draft=state.get("unfinished_hero",{})
    choices=draft.get("choices")
    if draft.get("class")!="牧师" or draft.get("subclass")!="知识领域" or not isinstance(choices,dict):return {}
    result={}
    for label,field,allowed in ((knowledge_domain.BLESSING,"blessingSkills",knowledge_domain.BLESSING_SKILLS),
                                (knowledge_domain.LANGUAGE_CHOICE,"blessingLanguages",rules_build.LANGUAGES)):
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
    pool=characters.spells_for({"class":job,"subclass":draft.get("subclass") if job=="邪术师" and isinstance(draft.get("subclass"),str) else ""})
    canonical=(characters.SPELL_ALIAS.get(s,s) for s in spells if isinstance(s,str))
    book=list(dict.fromkeys(s for s in canonical if pool.get(s) in (0,1)))
    result={"spell":book}
    prepared=draft.get("prepared")
    if divine:
        subclass=draft.get("subclass")
        domain=characters.DOMAIN.get(subclass,"").split()[:2] if job=="牧师" and isinstance(subclass,str) else []
        daily=prepared if isinstance(prepared,list) else book
        selected=[characters.SPELL_ALIAS.get(s,s) for s in daily if isinstance(s,str)]
        leveled=list(dict.fromkeys(s for s in selected if pool.get(s)==1 and s not in domain))
        return {"spell":[s for s in book if pool[s]==0]+leveled,
                "noDailySpells":isinstance(prepared,list) and not leveled}
    if job=="法师" and isinstance(prepared,list) and all(isinstance(s,str) for s in prepared):
        daily=[characters.SPELL_ALIAS.get(s,s) for s in prepared]
        if all(s in book and pool[s]==1 for s in daily):result["prepared"]=list(dict.fromkeys(daily))
    return result


def travel_and_custody(state, location):
    def fields(rows, keys):
        return [{k: row[k] for k in keys if k in row} for row in rows]

    return {
        "vehicles": fields(entourage.active_vehicles(state,location), ("name","kind","driver","status","location")),
        "entourage": fields(entourage.active_entourage(state,location), ("name","role","status","location")),
        "escrow": fields(custody.active_escrow(state), ("actor","actor_id","holder","item","quantity","condition")),
        "pending_transfers": fields(custody.active_pending(state,location), ("actor","actor_id","direction","counterparty","item","quantity","condition")),
    }


def snapshot():
    from view.map_view import atlas
    from engine.encounter_difficulty import MODES
    from view import reputation as renown
    with persistence.connection() as db:
        state, world = persistence.game(db)
        row = db.execute("SELECT * FROM turns WHERE stage!='done'").fetchone()
        chat = [plain_receipts.format_message(m) for m in party_witnesses.player_messages(persistence.messages(db,world["epoch"]))]
        notes = player_journal.notebook(world,chat)
        return {**travel_and_custody(state,world["location"]), "combat_difficulty":state.get("combat_difficulty","raw"),"difficulty_options":MODES,"id":(table_store.current.get() or {}).get("id","local"),"campaign_id":world.get("campaign_id","lost_mine"),"party":public_party(state),"location":world["location"],"minutes":world["elapsed"],"rules_minutes":state["minutes"],"clock":world_clock.describe(world["elapsed"]),
                "unfinished_hero_name":state.get("unfinished_hero",{}).get("name",""),
                "unfinished_ability_allocation":ability_generation.recover_fixed(state),
                "unfinished_hero_choices":{k:v for k,v in state.get("unfinished_hero",{}).items()
                                           if k in ("race","class","background","subclass","style") and isinstance(v,str) and v
                                           and (k!="style" or (state["unfinished_hero"].get("class")=="战士" and v in rules_build.FIGHTER_STYLE_REFS))},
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
                "ability_drafts":{k:ability_generation.pending(state,k) for k in ("hero","companion") if state.get("pending_abilities",{}).get(k)},
                "combat":public_combat(state), "journal":[n["text"]+(" · 本次亲历 · "+n["place"] if n["place"] else "") for n in notes],
                "active_rules":[{"label":r["public_label"],"until":r.get("until")} for r in state.get("book_bindings",{}).values()
                                if r.get("viewer") and r["viewer"]==state["party"].get("hero",{}).get("id") and r.get("public_label")],
                "maps":atlas(state,world,chat,notes),
                "can_rewind":snapshots.can_rewind(db,world["epoch"]),
                "notebook":notes,"messages":chat,"pending":persistence.pending(row,state,world) if row else None,"renown":renown.public(state,world)}


def public_party(state):
    from engine.rules_spells import active_affinity
    fields = set(("id name race class background subclass level xp hp max_hp temp_hp ac abilities skills saves inventory "
                  "status conditions concentration resources slots slot_max spells prepared racial_spells domain_spells "
                  "features expertise adept_elements speed hit_die hit_dice death_success death_fail armor shield fighting_style attuned worn_magic item_charges book_progress "
                  "roleplay inspiration inspiration_reason inspiration_plan weapon_bonds knight_spell_origins ability_generation").split())
    result = {}
    for key,card in state["party"].items():
        rules_build.grant_save_proficiencies(card)
        sheet = {k:v for k,v in card.items() if k in fields}
        if card.get("concentration")=="剑刃护壁" and (wall:=card.get("blade_barrier")):
            sheet["blade_barrier"]={**wall,"remaining_seconds":max(0,round(60*(card["concentration_until"]-state["minutes"])))}
        if (casting:=card.get("long_cast")) and casting["spell"]==rules_long_cast.PRAYER:
            battle=state["combat"]
            targets=[state["party"][t]["name"] if t in state["party"] else "其他目标" for t in casting["target"]]
            sheet["prayer_progress"]={"actions":casting["actions"],"required":casting["required"],"targets":targets,
                "can_continue":bool(key=="hero" and (not battle.get("active") or battle["order"][battle["index"]]==key
                                    and casting["last_round"]!=battle["round"] and casting["actions"]<casting["required"]
                                    and initiative.turn_budget(state,key).get("action",0)>0))}
        if card.get("transcriptions"):sheet["transcriptions"]=card["transcriptions"][-8:]
        sheet.update(rules_forms.sheet(card))
        if spectral:=rules_mage_hand.public(state,key):sheet["mage_hand"]=spectral
        if devices:=rules_gnomes.visible(state,key):sheet["tinker_devices"]=devices
        if projects:=rules_downtime.sheet(card):
            if key=="companion":rules_downtime.research.shared_notes(state,card,projects)
            sheet["downtime_projects"]=projects
        mount=state["enemies"].get(card.get("mounted_on"))
        if mount and mount.get("mount_rider")==card["id"]:
            sheet["mount"]={k:mount[k] for k in ("name","species","hp","max_hp","status") if k in mount}
        if card.get("oath_atonement"):
            rec=card["oath_atonement"]
            sheet.update(alignment=card.get("alignment",""),deity=card.get("deity",""),
                         oath_atonement={k:rec[k] for k in ("stage","oath","trial","criterion","risk","deity","source") if k in rec})
            sheet["oath_atonement"]["status"]=oath_atonement.LABELS[rec["stage"]]
        if card["level"]<20:
            sheet["next_level_xp"] = library.xp_thresholds()[card["level"]]
        sheet["effects"] = [{k:v for k,v in e.items() if k in ("name","until")} for e in card.get("effects",[])]
        if key=="hero" and (curse:=rules_hex.sheet(state,key)):sheet["effects"].append(curse)
        sheet.update(player_catalog.view(card,combat=state.get("combat",{})))
        if card.get("subclasses",{}).get("术士")=="龙族血脉" and card.get("class_levels",{}).get("术士",0)>=14:
            sheet["dragon_wings"]={"extended":bool(card.get("dragon_wings")),"speed":rules_effects.speed(card) if card.get("dragon_wings") else 0,
                                    "source":"phb:r103-114"}
        if affinity:=active_affinity(card,state["minutes"]):
            sheet["resistances"]=list(dict.fromkeys([*sheet.get("resistances",[]),affinity["element"]]))
            sheet["affinity_resistance"]={"element":affinity["element"],"remaining_minutes":round(affinity["until"]-state["minutes"],3),
                                          "source":"phb:r103-0"}
        if half:=rules_bardic.jack_bonus(card):
            sheet["jack_of_all_trades"]={"bonus":half,"source":rules_bardic.JACK_SOURCE}
        if (card.get("last_short_rest_at")==state["minutes"] and card["status"]=="alive"
                and not state["combat"].get("active") and card.get("hit_dice",0)>0):
            song=card.get("rest_song",{})
            sheet["short_rest_recovery"]={"song_die":song.get("die") if song.get("minute")==state["minutes"] else None}
        sheet.update(rules_primal.sheet(state,key))
        sheet.update(barbarian_instinct.sheet(state,key))
        sheet.update(rules_exploration_magic.dancing.sheet(state,key))
        sheet.update(rules_d4.sheet(state,key))
        from engine import knowledge_domain
        sheet.update(knowledge_domain.sheet(card))
        from books.catalog import ABILITY_NAMES
        sheet["base_save_modifiers"]={ability:knowledge_domain.base_save_modifier(card,ability) for ability in ABILITY_NAMES}
        sheet["base_skill_modifiers"]={skill:knowledge_domain.base_skill_modifier(card,skill) for skill in rules_catalog.SKILL}
        tools=list(card.get("tools",[]))
        borrowed=knowledge_domain.current(card)
        if borrowed and borrowed.get("kind")=="tool" and borrowed["until"]>state["minutes"]:
            tools.append(borrowed["subject"])
        sheet["tool_training_bonuses"]={name:knowledge_domain.check_bonus(card,None,None,name,False)
                                       for name in dict.fromkeys(tools)}
        if reading:=rules_thoughts.sheet(state,key):sheet["thoughts"]=reading
        if familiar:=rules_familiar.sheet(state,key):sheet["familiar"]=familiar
        result[key] = sheet
    return result


def turn_preview(ck,request):
    from collections import defaultdict, deque
    from view import witnesses as party_witnesses
    state=ck.get("state")
    receipt=ck.get("witness_receipt",{})
    if not state or ck.get("private_message_query") or receipt.get("withheld") or receipt.get("private_spell"):
        return {}
    ops=ck.get("plan",{}).get("ops",[])
    from engine import rules_message
    if any(o.get("spell")==rules_message.NAME or o.get("name")==rules_message.MIND or
           o.get("op") in ("message_reply","message_decline") for o in ops):return {}
    # The narrator has not yet established the audience of an observation.
    if not receipt and (party_witnesses.OBSERVE.search(request) or
            any(o.get("hidden") or o.get("sense") or o.get("skill") in party_witnesses.OBS_SKILLS for o in ops)):
        return {}
    rows=ck.get("rolls",[])
    hidden={r.get("text") for r in state.get("rolls",[]) if r.get("hidden")}
    hidden.update(r.get("text") for r in rows if r.get("hidden"))
    faces=defaultdict(deque)
    for row in rows:
        if not row.get("hidden"):faces[row.get("text")].append(row.get("faces") or None)
    lines=[line for line in ck.get("outcomes",[]) if isinstance(line,str) and line not in hidden]
    formatted, raw = plain_receipts.format_lines(lines)
    preview = {"rolls":formatted,"faces_by_row":[faces[line].popleft() if faces[line] else None for line in lines],
               "combat":public_combat(state)}
    if formatted != raw:
        preview["rolls_raw"] = raw
    return preview


def public_combat(state):
    return tactical_view(state)


def public_zones(state):
    zones=[]
    here=state.get("scene_location","")
    def add(row,name,point,shape,radius,**dimensions):
        if point is None or row.get("place",here)!=here or row.get("hidden") or row.get("public") is False:return
        if row.get("until",float("inf"))<=state.get("minutes",0):return
        # Unconfirmed enemy effects must not locate their caster by proxy.
        owner=row.get("owner",row.get("caster"))
        if owner not in state["party"] and not row.get("public"):return
        zones.append(dict(name=name,coords=geo.to_xyz(point),shape=shape,radius=radius,**dimensions))
    for w in state.get("web_areas",[]):
        height=5 if w["anchor"] in {"floor","ceiling"} else 20
        width=5 if w["anchor"]=="wall" else 20
        add(w,"蛛网术",[w["point"]+10*w["direction"],w.get("y",0)+width/2,w.get("z",0)],"box",10,height=height,width=width,length=20)
    for w in state.get("silence_areas",[]):
        add(w,"沉默术",w["point"],"sphere",20)
    for w in state.get("spell_areas",{}).values():
        add(w,w["spell"],w["point"],"sphere",w["radius"])
    for key,card in state["party"].items():
        w=card.get("blade_barrier")
        if w and card.get("concentration")=="剑刃护壁":
            add({**w,"owner":key},"剑刃护壁",w["point"],"wall" if w.get("end") else "ring",w.get("diameter",0)/2,height=w["height"],end=w.get("end"))
    for w in state.get("light_sources",[]):
        if not rules_exploration_magic.obscured(state,w):
            loc,point=rules_exploration_magic.anchor_position(state,w,here)
            radius=rules_exploration_magic.LIGHT.get(w["name"],(0,0,None))[1]
            add({**w,"place":loc},w["name"],point,"light",radius)
    return zones


def tactical_view(state):
    combat = state.get("combat") or {}
    if not combat.get("active"):
        return {}
    order=combat["order"]
    current=order[combat["index"]]
    party=state["party"]
    familiars=rules_familiar.units(state)
    beasts=rules_beasts.units(state)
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
        card=checks.actor(state,key)
        ally=key in party or key in familiars or key in beasts or bool(card.get("allied_mount"))
        if card.get("banished"):continue
        point=positions.get(key)
        distance=attacks.distance(state,"hero",key) if "hero" in positions and point is not None else None
        if not ally:
            if "hero" not in party or distance is None:
                continue
            if (rules_hiding.hidden_from(state,key,"hero") or
                    not rules_conditions.sees_unit(state,"hero",key,distance)):
                if rules_hiding.hears_position(state,"hero",key):
                    sounds.add(tuple(geo.to_xyz(point)))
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
             "conditions":sorted(rules_conditions.all_names(card)&(set(rules_conditions.PAGES)|{"驱散"}))}
        if ally:
            row.update(hp=hp,max_hp=maximum,temp_hp=card.get("temp_hp",0))
            if "飞行术" in rules_conditions.all_names(card):row["conditions"].append("飞行术")
            if card.get("dragon_wings"):row["conditions"].append("龙翼展开")
            if cover_info:=rules_scene_objects.public_unit_cover(state,key):
                row["cover"]=cover_info["cover"]
                row["cover_label"]=cover_info["label"]
                row["cover_source"]=cover_info["source"]
            if readied:=rules_tactics.public_readied(state,key):
                row["readied"]=readied
        if point is not None:
            xyz=geo.to_xyz(point)
            row.update(coords=xyz,position=xyz[0],height=xyz[2])
        rows.append(row)
        if key==current:active=slot
    # Only count the hero's own initiative rolls to identify successive encounters.
    prefix=party.get("hero",{}).get("name","")+" 先攻："
    encounter=sum(r.get("text","").startswith(prefix) for r in state.get("rolls",[]))
    view={"round":combat["round"],"encounter":encounter,"units":rows,"sounds":[list(p) for p in sorted(sounds)],
          "zones":public_zones(state),"landmarks":rules_scene_objects.public_landmarks(state),
          "active_slot":active,"active":current if current in party else
          "mount" if state["enemies"].get(current,{}).get("allied_mount") else "opponent" if active else None}
    if current in party:
        budget=combat.get("budgets",{}).get(current,{})
        view["budget"]={k:budget[k] for k in ("action","bonus","reaction","feet","haste","attacks") if k in budget}
        view["budget"]["free_interact"]=not budget.get("drawn",False)
    return view


def public_progress(action_id):
    progress = persistence.turn_progress(action_id)
    if progress is None:
        return None
    stage, stats, checkpoint, request = progress
    labels = {"new":"正在查阅资料","retrieved":"正在核对行动","initiative":"正在结算场景","resolved":"正在保存回复","done":"回复已保存"}
    info = {"label": labels.get(stage, "正在处理行动"), "stats": stats}
    if checkpoint is not None:
        info.update(turn_preview(checkpoint, request))
    return info
