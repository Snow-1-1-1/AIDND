from dm import alarm_observations
from dm import research_review
from dm import narration
from dm import spell_case
from dm import retrieval
from engine import characters
from engine import checks
from engine import initiative
from engine import rules_alarm
from engine import rules_bardic
from engine import rules_build
from engine import rules_d4
from engine import rules_divination
from engine import rules_downtime
from engine import rules_dragonborn
from engine import rules_exploration_magic
from engine import rules_familiar
from engine import rules_hex
from engine import rules_hiding
from engine import rules_inspiration
from engine import rules_long_cast
from engine import rules_mage_hand
from engine import rules_maneuvers
from engine import rules_mending
from engine import rules_parry
from engine import rules_precision
from engine import rules_primal
from engine import rules_ranger
from engine import rules_silence
from engine import rules_travel
from engine import transactions
from adventures import hooks as adventure_hooks
from dm import local_handlers




from dm import check_request
from dm import daily_magic
from llm import deepseek
from collections import defaultdict
from collections import deque
from dm import handbook_service as handbook
import json
from books import library
from engine import trade as library_trade
from dm import party_witnesses
from view import player_catalog
from builder import quick_build
import re
from books import table_store
import time
from dm import worldbook
from dm import action_plans
from dm import local_actions
from dm import npc_steps
from storage import persistence
from view import projection


def run(action_id, text):
    def save_usage(event):
        with persistence.connection() as db:
            db.execute("INSERT INTO api_calls VALUES(?,?,?,?,?,?,?)",(action_id,*[event[k] for k in ("stage","ms","input","output","cached","ok")]))
    with deepseek.observe(save_usage):
        return _run(action_id,text)


def _run(action_id, text):
    persistence.start(action_id,text)
    while True:
        with persistence.connection() as db:
            row = db.execute("SELECT * FROM turns WHERE id=?",(action_id,)).fetchone()
            if not row:
                raise persistence.Conflict("行动已撤回。")
            state, world = persistence.game(db)
            recent = persistence.messages(db,world["epoch"],limit=9)
        lost=worldbook.is_lost(world)
        text=rules_hex.followup(text,recent)
        text=action_plans.cast_identity_followup(text,recent,state["party"].get("hero") or {})
        stage, ck = row["stage"], json.loads(row["checkpoint"])
        if isinstance(ck.get("state"), dict):
            persistence.recover_unfinished_hero(ck["state"])
        if stage=="new" and (setting:=local_actions.difficulty_setting(text,state)):
            persistence.advance(action_id,stage,"resolved",{"state":state,"world":world,"before_adventure":not state["party"].get("hero"),"plan":{},"sources":[],"outcomes":[],"fixed_reply":setting})
            continue
        if stage=="done":
            return projection.snapshot()
        if not ck.get("state",state)["party"].get("hero") and not (stage=="resolved" and ck.get("before_adventure")):
            reply = None
            if stage=="new":
                from dm import player_languages
                reply = (local_actions.creation_checkpoint(text,state,world,recent)
                         or quick_build.legacy_scam_prop(text,state,world)
                         or player_languages.creation_ruling(text,state,world)
                         or library_trade.inventory_query(text,state,world)
                         or daily_magic.prepared_list(text,state,world)
                         or daily_magic.spellbook_list(text,state,world))
                if reply is None and (reading:=handbook.named_reading(text,recent)):
                    answer,evidence=reading
                    reply={"state":state,"world":world,"sources":[],"evidence":evidence,"plan":{},"outcomes":[],"fixed_reply":answer}
                if reply is None:
                    reply=local_actions.known_answer(text,state,world,recent)
            if reply is None and stage=="new" and not local_actions.departure_before_creation(text,recent):
                reply=quick_build.setup_dialogue(text,state,world,recent)
            reply=reply or local_actions.waiting_for_hero(state,world)
            reply["before_adventure"]=True
            persistence.advance(action_id,stage,"resolved",reply)
            continue
        if (stage=="new" and lost and world["location"]=="冒险启程前" and not world.get("story")
                and worldbook.opening_request(text)):
            opening=adventure_hooks.for_campaign(world).adventure_opening.checkpoint(text,state,world)
            if opening:
                persistence.advance(action_id,stage,"initiative",opening)
                continue
        if stage=="new" and not lost and not world.get("story"):
            reply={"state":state,"world":world,"plan":{},"sources":[],"outcomes":[],"fixed_reply":worldbook.opening(world)}
            state["scene_location"]=world["location"]
            persistence.advance(action_id,stage,"resolved",reply)
            continue
        if stage=="new" and not state["combat"].get("active"):
            if inspected:=local_actions.inspect_scene(text,state,world,action_id,recent):
                next_stage,data=inspected
                persistence.advance(action_id,stage,next_stage,data)
                continue
            if lost:
                pending=state.get("pending_departure")
                if (not pending and len(state["party"])>1 and recent and recent[-1]["role"]=="assistant"
                        and recent[-1]["text"].endswith(adventure_hooks.for_campaign(world).adventure_road.FORMATION_PROMPT)
                        and adventure_hooks.for_campaign(world).adventure_road.wagon_offered(world) and not state.get("road_journey")):
                    pending=state["pending_departure"]={"origin":world["location"],"positions":{},
                        "members":{k:c["id"] for k,c in state["party"].items()},"request":"恢复原护送行程"}
                if pending and (pending["origin"]!=world["location"] or pending.get("members")!={k:c["id"] for k,c in state["party"].items()}):
                    state.pop("pending_departure",None)
                    pending=None
                site=adventure_hooks.for_campaign(world).adventure_road.record(state)
                phase="formation" if pending else "ambush" if (world["location"]==adventure_hooks.for_campaign(world).adventure_road.SITE and site.get("active_ambush")) else None
                if phase and (choice:=adventure_hooks.for_campaign(world).adventure_road.interpret_transition(text,state,world,recent,phase)):
                    persistence.advance(action_id,stage,"initiative",local_actions.road_checkpoint(choice,state,world))
                    continue
        if stage=="new" and lost and state.get("trail_fall_choice"):

            persistence.advance(action_id,stage,"resolved",adventure_hooks.for_campaign(world).adventure_trail.resolve_fall(text,state,world))
            continue
        if stage=="new" and (inventory:=library_trade.inventory_query(text,state,world) or library_trade.uncertain_purchase(text,state,world) or player_catalog.equipment_query(text,state,world)):
            persistence.advance(action_id,stage,"resolved",inventory)
            continue
        if stage=="new" and (prepared:=daily_magic.prepared_list(text,state,world) or daily_magic.spellbook_list(text,state,world)):
            persistence.advance(action_id,stage,"resolved",prepared)
            continue
        if stage=="new" and "用语言学家专长选择" in text:
            from dm import player_languages
            if ruling:=player_languages.creation_ruling(text,state,world):
                persistence.advance(action_id,stage,"resolved",ruling)
                continue
        if stage=="new" and (reading:=handbook.named_reading(text,recent)):
            reply,evidence=reading
            persistence.advance(action_id,stage,"resolved",{"sources":[],"evidence":evidence,"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":reply})
            continue
        if stage=="new" and "我以仪式施放鉴定术" in text and (materials:=rules_divination.chosen_identify_materials(text)):
            hero=state["party"].get("hero")
            if hero and handbook.explicit_action(text):
                try:
                    rules_divination.identify_material(hero,materials[0],materials,set().union(*characters.CLASS_FOCI.values()))
                except ValueError as exc:
                    hit=library.read(rules_divination.REF["鉴定术"])
                    quote=next(line for line in hit["text"].splitlines() if "珍珠" in line)
                    persistence.advance(action_id,stage,"resolved",{"sources":[hit],"state":state,"world":world,"plan":{},"outcomes":[],
                            "evidence":[{"id":hit["id"],"title":hit["title"],"quote":quote}],"fixed_reply":str(exc)})
                    continue
        if stage=="new" and (activation:=local_actions.fighter_activation(text,state,world)):
            persistence.advance(action_id,stage,"resolved",activation)
            continue
        if stage=="new" and (spell:=state["party"].get("hero",{}).get("concentration")):
            name=re.escape(spell)
            end=r"(?:主动)?(?:结束|解除|停止|放弃)专注"
            stop=rf"(?:停止|中止|放弃)(?:施展|施放|施法|维持)?[「《]?{name}[」》]?"
            if re.fullmatch(rf"我?(?:{end}(?:[，,]\s*{stop})?|{stop})[。！!]*",text.strip()):
                outcome=transactions.apply(state,[{"op":"end_concentration","actor":"hero"}])
                persistence.advance(action_id,stage,"resolved",{"state":state,"world":world,"sources":[],"plan":{},
                        "outcomes":outcome,"fixed_reply":f"你结束了对「{spell}」的专注。"})
                continue
            if (spell==rules_long_cast.PRAYER
                    and state["party"]["hero"].get("long_cast",{}).get("spell")==spell
                    and re.fullmatch(r"我?(?:继续|接着)(?:祷告|祈祷|(?:施展|维持|吟唱)治疗祷言)(?:[，,]用这[一个]*回合的动作维持治疗祷言)?[。！!]*",text.strip())):
                try:
                    started=state["minutes"]
                    outcome=transactions.apply(state,[{"op":"continue_cast","actor":"hero"}],user_request=text)
                    reply="\n".join(outcome)
                    world["elapsed"]=round(world["elapsed"]+state["minutes"]-started,2)
                except ValueError as exc:
                    outcome=[]
                    reply=str(exc)
                persistence.advance(action_id,stage,"resolved",{"state":state,"world":world,"sources":[],"plan":{},
                        "outcomes":outcome,"fixed_reply":reply})
                continue
        if stage=="new" and (container:=local_actions.carried_container(text,state,world)):
            persistence.advance(action_id,stage,"resolved",container)
            continue
        if stage=="new" and (prop:=quick_build.legacy_scam_prop(text,state,world)):
            persistence.advance(action_id,stage,"resolved",prop)
            continue
        slot=action_plans.EXPLICIT_SLOT.fullmatch(text.strip()) if stage=="new" and state["party"].get("hero") else None
        if slot and (problem:=action_plans.cast_identity_problem(slot,state["party"]["hero"])):
            hit=library.read("phb:r164-917")
            quote=hit["text"].split("你每一个已知法术",1)[1].split("。",1)[0]
            persistence.advance(action_id,stage,"resolved",{"state":state,"world":world,"plan":{},"outcomes":[],"sources":[hit],
                    "evidence":[{"id":hit["id"],"title":hit["title"],"quote":"你每一个已知法术"+quote+"。"}],
                    "fixed_reply":problem})
            continue
        if slot and slot["pool"]!="法术位":
            from engine.trade import _number
            rank=_number(slot["rank"])
            card=state["party"]["hero"]
            slots=card.get("slots",[])
            pact=rules_build.pact_slot_display(card)
            contractual=slot["pool"].startswith("契约")
            if contractual:
                available=(pact.get("rank")==rank and pact.get("remaining",0)>0) or (rank==3 and pact.get("pearl_slots",0)>0)
            else:
                available=not pact.get("standalone") and len(slots)>=rank and slots[rank-1]>0
            if not available:
                hit=library.read("phb:p107-s6:1" if contractual else "phb:p201-s5:1")
                persistence.advance(action_id,stage,"resolved",{"state":state,"world":world,"plan":{},"outcomes":[],"sources":[hit],
                    "evidence":[{"id":hit["id"],"title":hit["title"],"quote":hit["text"].split("。",1)[0]+"。"}],
                    "fixed_reply":f"你的 {rank} 环{slot['pool']}剩余 0 格，这次施法没有开始。"})
                continue
        if stage=="new" and (handled:=local_handlers.checkpoint(text,state,world,recent,local_handlers.PREPARATION_AND_INVENTORY)):
            persistence.advance(action_id,stage,"resolved",handled)
            continue
        if stage=="new":
            from dm import scene_doors
            if remembered:=scene_doors.recall(text,state,world):
                persistence.advance(action_id,stage,"resolved",{"sources":[],"evidence":[scene_doors.evidence()],"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":remembered})
                continue
        if stage=="new" and state.get("party"):
            from dm import personal_recall
            query=personal_recall.followup(text,recent) or (text if personal_recall.wants(text) else None)
            if query:
                from dm import message_chat

                # These readers consult narrower records than the public journal.
                # A physical clue, private whisper or die receipt keeps its own
                # audience and source. Only previously witnessed recruitment is eligible.
                specific=(message_chat.recall(text,state,world)
                          or (adventure_hooks.for_campaign(world).adventure_opening.checkpoint(text,state,world,persistence.witnessed_turn) if lost and world["location"]!="冒险启程前" else None)
                          or local_actions.known_answer(text,state,world,recent,consult_book=False))
                if specific is not None:
                    persistence.advance(action_id,stage,"resolved",specific)
                    continue
                with persistence.connection() as db:
                    history=persistence.messages(db,world["epoch"])
                sites=[]
                reply=personal_recall.lookup(query,state,world,history,sites)
                answer={"sources":[],"evidence":[],"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":reply}
                if sites:answer["personal_recall_menu"]={"question":query,"sites":sites}
                elif personal_recall.VISIT_ORDER.search(query):answer["personal_recall_question"]=query
                persistence.advance(action_id,stage,"resolved",answer)
                continue
        if lost and stage in ("new","retrieved"):
            adventure_hooks.for_campaign(world).adventure_lookout.prepare(state,world["location"])
            adventure_hooks.for_campaign(world).adventure_kennel.prepare(state,world["location"])
            adventure_hooks.for_campaign(world).adventure_bridge.prepare(state,world["location"])
        if stage=="new":
            if ended:=local_actions.natural_end_turn(text,state,world):
                persistence.advance(action_id,stage,"resolved" if ended.get("fixed_reply") else "initiative",ended)
                continue
            if waited:=local_actions.stable_recovery_wait(text,state,world):
                persistence.advance(action_id,stage,"initiative",waited)
                continue
            from dm import gnome_chat
            if gnome:=gnome_chat.checkpoint(text,state,world,recent):
                persistence.advance(action_id,stage,"resolved" if gnome.get("fixed_reply") else "initiative",gnome)
                continue
            if hide:=rules_hiding.checkpoint(text,state,world,recent):
                persistence.advance(action_id,stage,"resolved" if hide.get("fixed_reply") else "initiative",hide)
                continue
            if rules_hex.question(text,state):
                persistence.advance(action_id,stage,"resolved",{"sources":[],"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":rules_hex.ASK})
                continue
            if primal_answer:=rules_primal.checkpoint(text,state,world):
                persistence.advance(action_id,stage,"resolved",primal_answer)
                continue
            if pending_roll:=state.get("bardic_pending"):
                use=rules_bardic.answer_text(text)
                if use is None:
                    outcome=["刚才采用的 d20 骰面是 "+str(pending_roll["face"])+"。请回复“使用激励骰”或“保留”。"]
                else:
                    roll_start=len(state.get("rolls",[]))
                    outcome=transactions.apply(state,[{"op":"bardic","mode":"decide","actor":pending_roll["actor"],"use":use}],user_request=text)
                    if scene:=pending_roll.get("scene"):
                        restored=[h for sid in scene["sources"] if (h:=library.read(sid))]
                        plan={**scene["plan"],"ops":[pending_roll["action_op"]]}
                        plan["激励骰决定"]="受益者已经"+("使用" if use else "保留")+"这枚骰子。按同一检定已给出的结果继续原行动。"
                        next_step={"sources":restored,"recall":scene.get("recall",""),"route_hint":scene.get("route_hint","沿用"),
                                   "bardic_original":scene["input"],"state":state,"plan":plan,"outcomes":outcome,
                                   "rolls":state["rolls"][roll_start:]}
                        persistence.advance(action_id,stage,"initiative",next_step)
                        continue
                h,e=rules_bardic.use_evidence()
                persistence.advance(action_id,stage,"resolved",{"sources":[h],"evidence":[e],"recall":"","state":state,"world":world,"plan":{},
                        "outcomes":outcome,"fixed_reply":"\n".join(outcome) or "该检定已经结算，主持保管暗骰结果。"})
                continue
            if dice_spell:=rules_d4.checkpoint(text,state,world,recent):
                persistence.advance(action_id,stage,"resolved" if dice_spell.get("fixed_reply") else "initiative",dice_spell)
                continue
            if maneuver:=rules_precision.checkpoint(text,state,world) or rules_maneuvers.checkpoint(text,state,world):
                persistence.advance(action_id,stage,"resolved" if maneuver.get("fixed_reply") else "initiative",maneuver)
                continue
            if breath:=rules_dragonborn.checkpoint(text,state,world,recent):
                persistence.advance(action_id,stage,"resolved" if breath.get("fixed_reply") else "initiative",breath)
                continue
            from engine import rules_armor
            if worn:=rules_armor.checkpoint(text,state,world):
                persistence.advance(action_id,stage,"resolved" if worn.get("fixed_reply") else "initiative",worn)
                continue
            from dm import goodberry_chat
            if fruit:=goodberry_chat.checkpoint(text,state,world,recent):
                persistence.advance(action_id,stage,"resolved" if fruit.get("fixed_reply") else "initiative",fruit)
                continue

            from dm import renown
            if reputation:=renown.checkpoint(text,state,world,recent,action_id):
                persistence.advance(action_id,stage,"resolved",reputation)
                continue
            delivery=adventure_hooks.for_campaign(world).adventure_delivery.checkpoint(text,state,world,action_id) if lost else None
            if delivery is not None:
                persistence.advance(action_id,stage,"resolved",delivery)
                continue
            if handled:=local_handlers.checkpoint(text,state,world,recent):
                persistence.advance(action_id,stage,"resolved" if handled.get("fixed_reply") else "initiative",handled)
                continue
            lesson=rules_downtime.booked_lesson(text,state,world)
            if lesson is not None:
                persistence.advance(action_id,stage,"resolved" if lesson.get("fixed_reply") else "initiative",lesson)
                continue
            investigation=(rules_downtime.research.report(text,state,world) or
                           research_review.continuation(text,state,world,recent))
            if investigation is not None:
                persistence.advance(action_id,stage,"resolved" if investigation.get("fixed_reply") else "initiative",investigation)
                continue
            if answer:=local_actions.known_answer(text,state,world,recent):
                persistence.advance(action_id,stage,"resolved",answer)
                continue
            if account:=party_witnesses.report(text,state,world,recent,lambda role,ident:persistence.last_observation(world["epoch"],role,ident)):
                if "draft" in account:
                    account["witness_receipt"]=party_witnesses.settle(state,{},account["draft"],text)
                    narration.remember(world,account["draft"],0,action_id)
                persistence.advance(action_id,stage,"resolved",account)
                continue
            if lost:


                if opening:=adventure_hooks.for_campaign(world).adventure_opening.checkpoint(text,state,world,persistence.witnessed_turn):
                    persistence.advance(action_id,stage,"resolved" if opening.get("fixed_reply") else "initiative",opening)
                    continue

                if approach:=adventure_hooks.for_campaign(world).adventure_mine_route.checkpoint(text,state,world,action_id):
                    persistence.advance(action_id,stage,"resolved",approach)
                    continue
                if bridge:=adventure_hooks.for_campaign(world).adventure_bridge.local_intent(text,state,world):
                    roll_start=len(state["rolls"])
                    draft,outcomes=adventure_hooks.for_campaign(world).adventure_bridge.execute(bridge,state,world)
                    persistence.advance(action_id,stage,"initiative",{"sources":list(adventure_hooks.for_campaign(world).adventure_bridge.sources()),"recall":"","state":state,
                        "plan":{"ops":[],"road_scene":draft},"outcomes":outcomes,"rolls":state["rolls"][roll_start:]})
                    continue
                den=adventure_hooks.for_campaign(world).adventure_kennel.local_intent(text,state,world)
                if den:
                    roll_start=len(state["rolls"])
                    draft,outcomes=adventure_hooks.for_campaign(world).adventure_kennel.execute(den,state,world)
                    accounts=draft.pop("_kennel_accounts",{})
                    persistence.advance(action_id,stage,"initiative",{"sources":list(adventure_hooks.for_campaign(world).adventure_kennel.sources()),"recall":"","state":state,
                        "kennel_accounts":accounts,"plan":{"ops":[],"road_scene":draft},"outcomes":outcomes,"rolls":state["rolls"][roll_start:]})
                    continue
                guard=adventure_hooks.for_campaign(world).adventure_lookout.local_intent(text,state,world)
                if guard:
                    roll_start=len(state["rolls"])
                    draft,outcomes=adventure_hooks.for_campaign(world).adventure_lookout.execute(guard,state,world)
                    persistence.advance(action_id,stage,"initiative",{"sources":list(adventure_hooks.for_campaign(world).adventure_lookout.sources()),"recall":"","state":state,
                        "plan":{"ops":[],"road_scene":draft},"outcomes":outcomes,"rolls":state["rolls"][roll_start:]})
                    continue
                trail=adventure_hooks.for_campaign(world).adventure_trail.local_intent(text,state,world)
                if trail:
                    roll_start=len(state["rolls"])
                    draft,outcomes=adventure_hooks.for_campaign(world).adventure_trail.execute(trail,state,world)
                    persistence.advance(action_id,stage,"initiative",{"sources":list(adventure_hooks.for_campaign(world).adventure_trail.sources()),"recall":"","state":state,
                        "plan":{"ops":[],"road_scene":draft},"outcomes":outcomes,"rolls":state["rolls"][roll_start:]})
                    continue
                road=adventure_hooks.for_campaign(world).adventure_road.local_intent(text,state,world)
                if (not road and len(state["party"])>1 and adventure_hooks.for_campaign(world).adventure_road.wagon_offered(world)
                        and not state.get("road_journey") and not adventure_hooks.for_campaign(world).adventure_road.record(state)
                        and adventure_hooks.for_campaign(world).adventure_road._at_departure(world["location"],(adventure_hooks.for_campaign(world).adventure_road._departure(world) or {}).get("location"))):
                    road=adventure_hooks.for_campaign(world).adventure_road.interpret_transition(text,state,world,recent,"origin")
                if road:
                    persistence.advance(action_id,stage,"initiative",local_actions.road_checkpoint(road,state,world,request=text))
                    continue
            if receipt:=rules_bardic.jack_question(text,state,world) or local_actions.hit_die_reply(text,state,world) or local_actions.potion_reply(text,state,world) or local_actions.pearl_reply(text,state,world) or local_actions.staff_armor_reply(text,state,world) or local_actions.flexible_casting_reply(text,state,world) or local_actions.dragon_wings_reply(text,state,world) or local_actions.affinity_duration_reply(text,state,world) or local_actions.dragon_ancestor_reply(text,state,world) or local_actions.draconic_resilience_reply(text,state,world):
                persistence.advance(action_id,stage,"resolved",receipt)
                continue
            if local_actions.plain_short_rest(text) and state["party"] and not state["combat"].get("active") and any(c["status"]=="alive" for c in state["party"].values()):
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
                outcomes=transactions.apply(state,[op],sources,user_request=text)
                plan={"ops":[op],"verified":proofs,"citations":[h["id"] for h in sources],
                      "guidance":"在当前地点描写一小时休整。地点、目的地和路线信息沿用已见证的事实；休息结束后由玩家决定下一步。"}
                persistence.advance(action_id,stage,"initiative",{"state":state,"sources":sources,"recall":"",
                    "plan":plan,"outcomes":outcomes,"rolls":state["rolls"][roll_start:]})
                continue
            sources, recall, missing, required = retrieval.look_up(text,recent,state,world)
            mode=recall.get("mode","行动") if isinstance(recall,dict) else "行动"
            if mode!="结束回合" and (handbook.explicit_action(text) or check_request.intent(text)=="current"):mode="行动"
            if mode=="结束回合" and (ended:=local_actions.execute_end_turn(text,state,world,check_unused_action=bool(re.search(r"[？?]|是不是|吗$|该谁|轮到谁",text.strip())))):
                persistence.advance(action_id,stage,"resolved" if ended.get("fixed_reply") else "initiative",ended)
                continue
            topic=recall.get("topic","") if isinstance(recall,dict) else recall
            data = {"sources":sources,"recall":topic,"missing":missing,"mode":mode,"ground":isinstance(recall,dict),
                    "operation_choices":recall.get("operation_choices",[]) if isinstance(recall,dict) else [],
                    "protocol_intents":recall.get("protocol_intents",[]) if isinstance(recall,dict) else [],
                    "route_hint":recall.get("route_hint","沿用") if isinstance(recall,dict) else "沿用"}
            if isinstance(recall,dict) and isinstance(recall.get("wager"),dict):
                data.update(mode="行动",wager=recall["wager"])
                mode="行动"
            if mode=="查规则":
                reply,evidence=handbook.answer(text,state,recent)
                data.update(state=state,world=world,plan={},outcomes=[],fixed_reply=reply,evidence=evidence)
                persistence.advance(action_id,stage,"resolved",data)
                continue
            if missing and required:
                note = "你翻了翻随身物品，里面没有" + "、".join(missing) + "。你打算从哪里弄到它，还是换个办法？"
                data.update(state=state,world=world,plan={},outcomes=[],draft={"observations":note},fixed_reply=note)
                persistence.advance(action_id,stage,"resolved",data)
            else:
                persistence.advance(action_id,stage,"retrieved",data)
            continue
        if stage=="retrieved" and ck.get("mode")=="行动" and not ck.get("missing"):
            # Old pending turns have retrieved sources but have not committed any
            # dice, time, cargo or position. Recover recognized departures under the same ID.
            if lost and (road:=adventure_hooks.for_campaign(world).adventure_road.local_intent(text,state,world)) in {"resume","journey"}:
                persistence.advance(action_id,stage,"initiative",local_actions.road_checkpoint(road,state,world,request=text))
                continue
            if rules_travel.relevant(text):
                present={hit["id"] for hit in ck["sources"]}
                ck["sources"].extend(hit for hit in rules_travel.references(text,state) if hit["id"] not in present)
        ctx = retrieval.context(ck.get("bardic_original",text),recent,state,world,ck["sources"],ck.get("recall","")) if stage!="resolved" else {}
        if ck.get("wager"):ctx["本轮约定比赛"]=ck["wager"]
        ctx["operation_choices"]=ck.get("operation_choices",[])
        ctx["protocol_intents"]=ck.get("protocol_intents",[])
        ctx["玩家选择的路线"]=ck.get("route_hint","沿用")
        if ck.get("missing"):
            ctx["无法执行的部分"] = {"不存在于背包的声称持有物":ck["missing"],"处理":"忽略依赖该物品的动作。明确说明缺少该物。"}
        if stage=="retrieved":
            ctx["先查书"]=ck.get("ground",False)
            if quick_build.guidance_only(text):
                persistence.advance(action_id,stage,"resolved",quick_build.guided_checkpoint(text,state,world))
                continue
            if (not ck.get("wager") and check_request.intent(text)!="current" and not rules_downtime.research.undertaking(text) and world.get("epoch",0)==0 and worldbook.recalling_terms(text,world.get("story")) and not state.get("combat",{}).get("active") and not ck.get("missing")):
                plan,new_state,outcomes,rolls={"ops":[],"recap":True,"guidance":"复述已经约定的事实，保留玩家决定是否动身、接取或交付的权利。"},state,[],[]
            elif ck.get("mode")=="交谈" and not narration.mechanical_request(text) and not narration.continuation_needs_plan(text,recent) and not spell_case.requested_spell(ctx,state) and not state.get("combat",{}).get("active") and not ck.get("missing"):
                plan,new_state,outcomes,rolls={"ops":[],"guidance":"仅叙述对话或普通观察。若需要检定、支出或选择，停在其前。"},state,[],[]
            else:
                plan, new_state, outcomes, rolls = action_plans.apply_plan(ctx,state,ck["sources"],world=world)
            ck.update(plan=plan,state=new_state,outcomes=outcomes,rolls=rolls)
            if new_state.get("precision_pending") or rules_parry.pending_type(new_state):
                if rules_parry.pending_type(new_state) in ("primal_pending","relentless_pending","weapon_die_pending","endurance_pending","fighter_save_pending","diamond_pending"):
                    from engine import rules_rage
                    sid={"primal_pending":rules_primal.MIGHT,"relentless_pending":rules_rage.RELENTLESS,"endurance_pending":"phb:r41-815","fighter_save_pending":"phb:r72-1203","diamond_pending":"phb:r79-578","weapon_die_pending":"phb:r72-350"}[rules_parry.pending_type(new_state)]
                    proof=rules_primal.evidence(sid)
                    if not any(ref["id"]==proof["id"] for ref in plan.setdefault("verified",[])):plan["verified"].append(proof)
                ck.update(evidence=plan.get("verified",[]),world=world,fixed_reply="\n".join(outcomes))
                persistence.advance(action_id,stage,"resolved",ck)
                continue
            if plan.get("unrolled"):
                ck.update(world=world,fixed_reply=plan["unrolled"])
                if plan.get("reply_options"):ck["reply_options"]=plan["reply_options"]
                persistence.advance(action_id,stage,"resolved",ck)
                continue
            if pending_choice:=new_state.get("bardic_pending") or new_state.get("spell_die_pending"):
                pending_choice["scene"]={"input":text,"recall":ck.get("recall",""),"route_hint":ck.get("route_hint","沿用"),
                    "sources":[h["id"] for h in ck["sources"]],"plan":{k:v for k,v in plan.items() if k in ("risk","guidance","verified","citations")}}
                ck.update(evidence=plan.get("verified",[]),world=world,fixed_reply="\n".join(outcomes))
                persistence.advance(action_id,stage,"resolved",ck)
                continue
            persistence.advance(action_id,stage,"initiative",ck)
        elif stage.startswith("initiative"):
            more = npc_steps.npc_step(ctx,ck,recent)
            if pending_key:=rules_parry.pending_type(ck["state"]):
                pending=ck["state"][pending_key]
                if pending_key=="optional_pending":
                    refs,proof=[],[]
                elif pending_key=="parry_pending":
                    refs,proof=rules_maneuvers.evidence(checks.actor(ck["state"],pending["question"]["defender"]),rules_parry.NAME)
                else:
                    from engine import rules_rage
                    sid={"primal_pending":rules_primal.MIGHT,"relentless_pending":rules_rage.RELENTLESS,"endurance_pending":"phb:r41-815","fighter_save_pending":"phb:r72-1203","diamond_pending":"phb:r79-578","weapon_die_pending":"phb:r72-350"}[pending_key]
                    refs,proof=[library.read(sid)],[rules_primal.evidence(sid)]
                for hit in refs:
                    if not any(h["id"]==hit["id"] for h in ck["sources"]):ck["sources"].append(hit)
                ck.update(evidence=proof,fixed_reply="\n".join(ck["outcomes"]))
                persistence.advance(action_id,stage,"resolved",ck)
                continue
            persistence.advance(action_id,stage,f"initiative-{ck['npc_steps']}" if more else "rolled",ck)
        elif stage=="rolled":
            after = ck["state"]
            if not state["party"].get("hero") and not after["party"].get("hero"):
                persistence.advance(action_id,stage,"resolved",local_actions.waiting_for_hero(state,world))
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
                ck["plan"]["risk"]=adventure_hooks.for_campaign(world).adventure_bridge.public_risk(ctx,after,ck["plan"]["risk"])
            ctx["_engine_settled"]=after!=state
            ctx["_registered_story"]=world.get("story",[])
            if ck["plan"].get("concealed") and ck["plan"].get("observed_scene"):
                threat=after["concealed_threats"][ck["plan"]["concealed"]["key"]]
                name=threat["owner"]
                profile=world.get("people",{}).get(name,{}).get("interest",{})
                facts=narration.public_scene(text,recent,threat["place"],name,profile)
                facts["可见事实"]=ck["plan"]["observed_scene"]
                facts["已结算"]=ck["outcomes"]
                draft=narration.resolve({},{},[],[],{},observation=facts)
                ck["plan"].pop("risk",None)
            else:
                try:
                    draft = narration.resolve(ctx,ck["plan"],ck["outcomes"],ck["rolls"],after,people=world.get("people",{}))
                except narration.InvalidScene:
                    if world["location"]!="冒险启程前" or world.get("story") or not new_hero:raise
                    if lost:
                        opening=adventure_hooks.for_campaign(world).adventure_opening.standard_opening(after)
                        if not opening:raise
                        ck["plan"].update(opening["plan"])
                        ck["sources"].extend(opening["sources"])
                        draft=opening["plan"]["road_scene"]
                    else:
                        draft={"observations":worldbook.opening(world),"location":world["location"],
                               "canonical_scene":True,"minutes":0,"memories":[]}
            for key,threat in after.get("concealed_threats",{}).items():
                worldbook.keep_threat(world,key,threat,action_id)
            if "_whispers" in draft:
                # Words whispered in character are not a world event, a witnessed
                # door, or evidence that a request inside the whisper happened.
                ck["witness_receipt"]=party_witnesses.settle(after,ck["plan"],draft,text)
                elapsed=max(0,after["minutes"]-state["minutes"])
                world["elapsed"]=round(world["elapsed"]+elapsed,2)
                ck.update(draft=draft,world=world)
                persistence.advance(action_id,stage,"resolved",ck)
                continue
            if lost:adventure_hooks.for_campaign(world).adventure_bridge.reconcile(after,draft,ck["outcomes"])
            if lore:=draft.pop("ranger_lore_evidence",None):
                verified=rules_ranger.ordinary_lore(ctx,ck["plan"],after)
                if verified and verified["ranger_lore_evidence"]==lore:
                    ck["evidence"]=[*ck["plan"].get("verified",[]),lore]
            if rules_inspiration.award(after,draft,action_id,ck["outcomes"]):
                ref=library.read(rules_inspiration.GAIN)
                quote=ref["text"].split("面对某件事情时",1)[0].partition("Gaining Inspiration")[2].strip()
                ck["evidence"]=[*ck["plan"].get("verified",[]),{"id":ref["id"],"title":ref["title"],"quote":quote}]
            rules_travel.anchor_scene(draft,ctx,after,ck["plan"])
            if lost:
                adventure_hooks.for_campaign(world).adventure_road.track_scene(after,ctx,ck["plan"],draft)
                adventure_hooks.for_campaign(world).adventure_lookout.observe(after,ctx,draft)
                if not ck["plan"].get("road_scene"):adventure_hooks.for_campaign(world).adventure_kennel.observe(after,ctx,draft)

                adventure_hooks.for_campaign(world).adventure_delivery.observe(after,ctx,draft)
                adventure_hooks.for_campaign(world).adventure_road.sync_campsite(after,ctx,ck["plan"],draft)
            elapsed = max(0,after.get("minutes",0)-state.get("minutes",0))
            old_scene_loc=state.get("scene_location")
            draft_loc=draft.get("location")
            if (old_scene_loc and draft_loc and draft_loc!=old_scene_loc
                    and not any(o.get("op")=="travel" for o in ck["plan"].get("ops",[]))):
                for card in after["party"].values():
                    if not card.get("travel_separated") and card.get("travel_location")==old_scene_loc:
                        card["travel_location"]=draft_loc
            ck["witness_receipt"]=party_witnesses.settle(after,ck["plan"],draft,text)
            if "witnessed_for" in ck["witness_receipt"]:
                draft["_hero_saw_doors"]="hero" in ck["witness_receipt"]["witnessed_for"]
            if ck["witness_receipt"].get("withheld"):
                ck["outcomes"]=[]
                ck["plan"].pop("risk",None)
            if after.get("hiding"):rules_hiding.observe_turn(after,text,draft)
            alarm_observations.observed_doors(after,world,draft,text,ck["outcomes"],ck["plan"])
            narration.remember(world,draft,elapsed,action_id,outcomes=ck["outcomes"])
            rules_mending.distinguish_claim(world,action_id,text)
            if state.get("scene_location")!=world["location"]:
                for row in after.get("scene_defects",{}).get(state.get("scene_location"),[]):
                    if row["anchor"] is None:row["reach"]=False
                if old_scene_loc:
                    for card in after["party"].values():
                        if not card.get("travel_separated") and card.get("travel_location")==old_scene_loc:
                            card["travel_location"]=world["location"]
            after["scene_location"]=world["location"]
            rules_mage_hand.service(after,[])
            if state.get("scene_location")!=world["location"]:after.pop("help_actions",None)
            rules_alarm.scene_changed(after,world["location"])
            for role,card in after["party"].items():
                rules_mending.record_visible(after,(w for w in rules_mending.witnesses(world,role,card) if w["action"]==action_id),role)
            rules_familiar.tick(after)
            rules_exploration_magic.service(after,[])
            rules_silence.service(after)
            for unit in [*after["party"].values(),*after.get("fallen",[])]:
                if unit.get("status")=="dead":
                    unit.setdefault("died_location",world["location"])
            for key,unit in after.get("enemies",{}).items():
                if key not in state.get("enemies",{}) and not adventure_hooks.for_campaign(world).manages_site(unit.get("adventure_site")):
                    unit["location"] = world["location"]
            hero_before_clock = after["party"].get("hero")
            pre_clock_status = hero_before_clock.get("status") if hero_before_clock else None
            if (hero_before_clock and pre_clock_status == "dying"
                    and not after.get("combat", {}).get("active")
                    and elapsed == 0
                    and world["elapsed"] <= after.get("minutes", 0)):
                # Dying outside combat still progresses 1 round (6s = 0.1 min) past death_due so death saves never freeze.
                due = hero_before_clock.get("death_due", round(after.get("minutes", 0) + 0.1, 2))
                world["elapsed"] = round(max(world["elapsed"] + 0.1, due + 0.01), 2)
            if world["elapsed"] > after.get("minutes", 0):
                clock_out = []
                initiative.clock(after, world["elapsed"] - after.get("minutes", 0), clock_out)
                if clock_out and not ck["witness_receipt"].get("withheld"):
                    ck["outcomes"].extend(clock_out)
                    post_status = hero_before_clock.get("status") if hero_before_clock else None
                    if pre_clock_status == "dying" and post_status == "alive":
                        draft["observations"] = (draft.get("observations", "").rstrip()
                            + f"\n\n剧痛中你猛地吸进一口气，意识骤然清醒过来，勉强稳住呼吸（当前生命 {hero_before_clock['hp']}/{hero_before_clock['max_hp']}，仍倒在地上，可以重新开口或挣扎起身）。")
                    elif pre_clock_status == "dying" and post_status == "stable":
                        draft["observations"] = (draft.get("observations", "").rstrip()
                            + "\n\n流血渐渐缓了下来，你的伤势暂告稳定，但意识仍未完全苏醒。")
                    elif pre_clock_status == "dying" and post_status == "dead":
                        draft["observations"] = (draft.get("observations", "").rstrip()
                            + "\n\n胸口最后那一点起伏也停了下来，你在失血中失去了生息。")
                    elif pre_clock_status == "stable" and post_status == "alive":
                        draft["observations"] = (draft.get("observations", "").rstrip()
                            + f"\n\n漫长的沉寂之后，你终于在阵阵钝痛中恢复了意识（当前生命 {hero_before_clock['hp']}/{hero_before_clock['max_hp']}，仍倒在地上）。")
                    elif pre_clock_status == "dying" and post_status == "dying":
                        ds = hero_before_clock.get("death_success", 0)
                        df = hero_before_clock.get("death_fail", 0)
                        draft["observations"] = (draft.get("observations", "").rstrip()
                            + f"\n\n又过去几秒，你仍在生死线上挣扎（撑住 {ds}/3，恶化 {df}/3）。")
            from engine import knowledge_domain
            if not ck["witness_receipt"].get("withheld") and (notice:=knowledge_domain.expiry_receipt(state,after)):
                ck["outcomes"].append(notice)
                _,cite=knowledge_domain.evidence(knowledge_domain.AGES_REF)[0]
                verified=ck.setdefault("evidence",list(ck["plan"].get("verified",[])))
                if not any(e["id"]==cite["id"] for e in verified):verified.append(cite)
            ck.update(draft=draft,world=world)
            persistence.advance(action_id,stage,"resolved",ck)
        elif stage=="resolved":
            if not state["party"].get("hero") and not ck["state"]["party"].get("hero"):
                scene_changed=any(ck["state"].get(field)!=state.get(field) for field in ("minutes","scene_location","scene_positions","combat","enemies","ground_items"))
                if ck["world"] != world or scene_changed or not ck.get("fixed_reply"):
                    ck = local_actions.waiting_for_hero(state,world)
            if ck.get("fixed_reply") and any(op.get("op")=="prepare" for op in ck.get("plan",{}).get("ops",[])):
                spent=ck["state"]["minutes"]-state["minutes"]
                ck["world"]["elapsed"]=max(ck["world"]["elapsed"],round(world["elapsed"]+spent,2))
            world = ck["world"]
            reply = ck.get("fixed_reply") or narration.narrate(ck["draft"],ck["plan"].get("risk",""))
            if world.get("campaign_id","lost_mine")!="lost_mine" and not world.get("story") and ck["state"]["party"].get("hero"):
                reply+="\n\n"+worldbook.opening(world)
                ck["state"]["scene_location"]=world["location"]
            cited = ck["plan"].get("citations",[])
            sources = [h["title"] for h in ck["sources"] if h["kind"] in ("phb","dmg") and h["id"] in cited]
            evidence=ck.get("evidence",ck.get("plan",{}).get("verified",[]))
            if ck.get("draft",{}).get("arcane_only"):
                allowed={*rules_divination.REF.values(),rules_divination.ID_RULE}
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
                prompt=rules_parry.diamond_prompt(ck["state"],diamond)
                if prompt in ck["outcomes"]:faces_by_row[ck["outcomes"].index(prompt)]=diamond["public_faces"]
            if pending_save and pending_save!=state.get("fighter_save_pending") and not pending_save["question"].get("hidden"):
                prompt=rules_parry.fighter_save_prompt(ck["state"],pending_save)
                if prompt in ck["outcomes"]:
                    faces_by_row[ck["outcomes"].index(prompt)]=pending_save["question"]["faces"]
            pending=ck["state"].get("weapon_die_pending")
            if pending:
                q=pending["question"]
                prompt=rules_parry.weapon_prompt(ck["state"],pending)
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
            elif choice:=rules_parry.pending_type(ck["state"]):
                message["reply_options"]=list(rules_parry.REPLY_OPTIONS[choice])
                if choice=="parry_pending" and ck["state"][choice]["question"].get("pools"):
                    message["reply_options"]=["使用职业骰","使用专长骰","保留卓越骰"]
            elif ck["state"].get("bardic_pending"):
                message["reply_options"]=["使用诗人激励骰","保留诗人激励骰"]
            elif ck["state"].get("precision_pending"):
                message["reply_options"]=rules_precision.reply_options(ck["state"])
            elif pending_die:=ck["state"].get("spell_die_pending"):
                spell=pending_die["spell"]
                message["reply_options"]=["使用"+spell,"保留"+spell]
            elif ck.get("reply_options"):
                message["reply_options"]=list(ck["reply_options"])
            elif (not ck["state"].get("combat",{}).get("active")
                  and (ck["state"].get("party",{}).get("hero") or {}).get("status")=="stable"
                  and (ck["state"].get("party",{}).get("hero") or {}).get("hp",1)==0):
                message["reply_options"]=["静躺等待苏醒","留意周围动静"]
            if ck.get("personal_recall_menu"):message["personal_recall_menu"]=ck["personal_recall_menu"]
            if ck.get("pickup_quantity_item"):message["pickup_quantity_item"]=ck["pickup_quantity_item"]
            if ck.get("release_targets"):message["release_targets"]=ck["release_targets"]
            if ck.get("personal_recall_question"):message["personal_recall_question"]=ck["personal_recall_question"]
            if not ck.get("fixed_reply") and ck.get("draft",{}).get("observations"):
                from engine import rules_group_checks
                message["scene_place"]=world["location"]
                message["scene_offset"]=len(reply)-len(ck["draft"]["observations"].strip())
                message["scene_moment"]=rules_group_checks.moment(ck["state"])
                if ck["draft"].get("relayed"):message["scene_relay"]=True
                message.update(ck.get("witness_receipt") or party_witnesses.settle(ck["state"],ck["plan"],ck["draft"],text))
                if ck.get("kennel_accounts"):
                    message.setdefault("individual_accounts",{}).update(ck["kennel_accounts"])
                    message["observation"]=True
                from dm import renown
                if not message.get("private_spell") and (notices:=renown.settle(state,ck["state"],world,ck,text,action_id,message)):
                    message["rolls"]=[*message["rolls"],*notices]
                    proof=renown.evidence(renown.SOURCE)
                    message["evidence"]=[*message["evidence"],proof]
                    message["sources"]=list(dict.fromkeys([*message["sources"],proof["title"]]))
            with persistence.connection() as db:
                table=table_store.current.get()
                if table:table_store.attach(db)
                message["stats"]=persistence.call_totals(db,action_id)
                started=db.execute("SELECT started_ms FROM turns WHERE id=?",(action_id,)).fetchone()[0]
                if started is not None:
                    message["stats"]["elapsed_ms"]=max(0,time.time_ns()//1_000_000-started)
                missing=db.execute("SELECT count(*) FROM api_calls WHERE turn_id=? AND (input IS NULL OR output IS NULL)",(action_id,)).fetchone()[0]
                if missing:message["stats"]["unreported_calls"]=missing
                cur = db.execute("UPDATE turns SET stage='done',message=?,epoch=?,checkpoint='{}' WHERE id=? AND stage=?",
                                 (persistence.dump(message),world["epoch"],action_id,stage))
                if not cur.rowcount:
                    raise persistence.Conflict("回合已由另一请求完成，请刷新。")
                from storage import snapshots
                snapshots.capture(db,action_id,world["epoch"])
                db.execute("UPDATE game SET state=?,world=? WHERE id=1",(persistence.dump(ck["state"]),persistence.dump(world)))
                if table:table_store.sync(db,ck["state"]["party"].get("hero"),world,table)
            return projection.snapshot()
