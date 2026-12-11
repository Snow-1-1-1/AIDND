"""Resolve optional adventure extensions from the current save's campaign identity."""
from functools import cache
from importlib import import_module


from engine.campaign_hooks import DefaultCampaignHooks, DEFAULT, PLUGINS, for_campaign


class LostMineHooks(DefaultCampaignHooks):
    encounter_ops = frozenset({"bridge_notice","kennel","barthen_delivery"})
    module_opening = True
    opening_title = "在凡达林见我"
    passage_sites = {"营房废墟":("campaign:L1710:1","一条狭窄曲折的通道向东穿过废墟。"),
                     "冶炼洞窟":("campaign:L2158:1","水车位于房间地板上凿出的十英尺宽通道中，但通道已经干涸。")}

    def initialize_site_combat(self, state):
        if not state.get("adventure_sites"):
            return False
        self.prepare_terrain(state)
        self.mark_combatants(state)
        return True

    def consume_thrown_weapon(self, me, op):
        from engine import checks
        if me.get("adventure_site")=="cragmaw-overpass" and op.get("weapon")=="标枪" and op.get("thrown"):
            checks.require(me.get("inventory",{}).get("标枪",0)>0,"哨兵目前没有已登记可投掷的标枪。")
            me["inventory"]["标枪"]-=1

    def road_choice(self, text, state, world, recent):
        pending=state.get("pending_departure")
        if (not pending and len(state["party"])>1 and recent and recent[-1]["role"]=="assistant"
                and recent[-1]["text"].endswith(self.adventure_road.FORMATION_PROMPT)
                and self.adventure_road.wagon_offered(world) and not state.get("road_journey")):
            pending=state["pending_departure"]={"origin":world["location"],"positions":{},
                "members":{k:c["id"] for k,c in state["party"].items()},"request":"恢复原护送行程"}
        if pending and (pending["origin"]!=world["location"] or pending.get("members")!={k:c["id"] for k,c in state["party"].items()}):
            state.pop("pending_departure",None)
            pending=None
        site=self.adventure_road.record(state)
        phase="formation" if pending else "ambush" if (world["location"]==self.adventure_road.SITE and site.get("active_ambush")) else None
        if phase and (choice:=self.adventure_road.interpret_transition(text,state,world,recent,phase)):
            return choice

    def resolve_fall(self, text, state, world):
        return self.adventure_trail.resolve_fall(text,state,world)

    def prepare_location(self, state, location):
        for site in (self.adventure_lookout,self.adventure_kennel,self.adventure_bridge):
            site.prepare(state,location)

    def delivery_checkpoint(self, text, state, world, action_id):
        return self.adventure_delivery.checkpoint(text,state,world,action_id)

    def opening_checkpoint(self, text, state, world, *args):
        return self.adventure_opening.checkpoint(text,state,world,*args)

    def road_intent(self, text, state, world):
        return self.adventure_road.local_intent(text,state,world)

    def encounter_checkpoint(self, text, state, world, recent, action_id, witnessed_turn, road_checkpoint):
        if opening:=self.opening_checkpoint(text,state,world,witnessed_turn):
            return ("resolved" if opening.get("fixed_reply") else "initiative"),opening
        if approach:=self.adventure_mine_route.checkpoint(text,state,world,action_id):
            return "resolved",approach
        for site in (self.adventure_bridge,self.adventure_kennel,self.adventure_lookout,self.adventure_trail):
            if intent:=site.local_intent(text,state,world):
                start=len(state["rolls"])
                draft,outcomes=site.execute(intent,state,world)
                data={"sources":list(site.sources()),"recall":"","state":state,"plan":{"ops":[],"road_scene":draft},
                      "outcomes":outcomes,"rolls":state["rolls"][start:]}
                if site is self.adventure_kennel:
                    data["kennel_accounts"]=draft.pop("_kennel_accounts",{})
                return "initiative",data
        road=self.road_intent(text,state,world)
        route=self.adventure_road
        if (not road and len(state["party"])>1 and route.wagon_offered(world)
                and not state.get("road_journey") and not route.record(state)
                and route._at_departure(world["location"],(route._departure(world) or {}).get("location"))):
            road=route.interpret_transition(text,state,world,recent,"origin")
        if road:
            return "initiative",road_checkpoint(road,state,world,request=text)

    def settle_defeat(self,s,out):
        return self.adventure_road.defeat(s,out,settling=True)

    def __init__(self, package, components):
        self.package = package
        self.components = frozenset(components)

    @cache
    def __getattr__(self, name):
        if name not in self.components:
            raise AttributeError(name)
        return import_module(f"{self.package}.{name}")


    def terrain_cover(self, s, attacker, defender):
        return self.adventure_lookout.cover(s, attacker, defender)

    def attack_context(self, s, a, t, ctx):
        return self.adventure_lookout.attack_context(s, a, t, ctx)

    def extra_movement_cost(self, s, key, start, end, mode=None):
        return self.adventure_lookout.extra_feet(s, key, start, end, mode)

    def difficult_segments(self, state, key, start, end, mode=None):
        if not self.extra_movement_cost(state, key, start, end, mode):
            return []
        terrain = state["combat"]["lookout"]
        return [(max(min(start,end),terrain["near"]), min(max(start,end),terrain["far"]))]

    def movement_endpoint(self, s, key, end, forced=False):
        return self.adventure_kennel.combat_move(s, key, end, forced)

    def pack_advantage(self, s, key, target):
        return self.adventure_kennel.pack(s, key, target)

    def on_attack(self, s, key, target):
        if s["combat"].get("kennel"):
            return self.adventure_kennel.combat_attack(s, key, target)

    def on_initiative(self, s, out, initiative=None):
        if s["combat"].get("cragmaw_bridge"):
            return self.adventure_bridge.tick(s, out, initiative)

    def signal(self, s, op, out):
        return self.adventure_bridge.signal(s, op, out)

    def handle_encounter_action(self, s, op, out):
        return self.adventure_kennel.operation(s, op, out)

    def prepare_terrain(self, s):
        return self.adventure_lookout.init_field(s)

    def mark_combatants(self, s):
        return self.adventure_kennel.mark_field(s)

    def delivery_payment(self, state, here):
        return self.adventure_delivery.payment(state, here)

    def has_transport(self, state, ctx):
        return self.adventure_road.has_route_wagon(state, ctx)

    def requests_driver(self, text):
        return self.adventure_road.wants_reins(text)

    def route_record(self, state):
        return self.adventure_road.record(state)

    def transport_available(self, state, place):
        return self.adventure_delivery.grantable(state, place)

    def other_transport_request(self, text):
        return self.adventure_road._other_cart_or_question(text)

    def next_waypoint(self, state, route, party, ctx):
        return self.adventure_road.remaining(state, route, party, ctx)

    def destination_limit(self, state, route, party, ctx):
        return self.adventure_delivery.remaining(state, route, party, ctx)

    def reach_waypoint(self, state, leg, remaining_miles, ctx, transport):
        return self.adventure_road.advance_waypoint(state, leg, remaining_miles, ctx, transport)

    def record_arrival_leg(self, state, leg, ctx, vehicle):
        return self.adventure_delivery.record_leg(state, leg, ctx, vehicle)

    def record_transport_leg(self, state, leg, ctx, transport):
        return self.adventure_road.record_wagon_leg(state, leg, ctx, transport)

    def travel_context(self, ctx):
        return self.adventure_road.travel_context(ctx)

    def validate_trade(self, state, op, row):
        return self.adventure_delivery.shop_trade_guard(state, op, row)

    def allows_sight(self, state, key, place):
        return place not in self.adventure_kennel.PLACES or self.adventure_kennel.sees(state,key,place)

    def detects_surprise(self, state, place, key):
        return not place.startswith("克拉摩窝点") or self.adventure_bridge._sees(state,place,key)

    def uses_cave_lighting(self, place):
        return place in {self.adventure_kennel.ROOM,self.adventure_kennel.HALL,self.adventure_bridge.FORK,self.adventure_bridge.WEST,self.adventure_bridge.UNDER,self.adventure_bridge.TOP}

    def has_encounter_context(self, state, place):
        return any(mod.context(state,place) for mod in (self.adventure_road,self.adventure_lookout,self.adventure_trail,self.adventure_kennel))

    def manages_site(self, site):
        return site in {self.adventure_lookout.KEY,self.adventure_kennel.KEY,self.adventure_bridge.KEY}

    def preparing_commission(self, state, world, request):
        return self.adventure_road.preparing_commission(state, world, request)

    def planned_departure(self, state, ops, ctx):
        return self.adventure_road.planned_departure(state, ops, ctx)

    def guard_plan(self, new_state, ops, ctx):
        self.adventure_road.guard_spawns(new_state, ops, ctx)
        self.adventure_lookout.guard_plan(new_state, ops, ctx)
        self.adventure_kennel.guard_plan(new_state, ops, ctx)
        self.adventure_bridge.guard_plan(new_state, ops, ctx)
        self.adventure_delivery.guard_plan(new_state, ops, ctx)

    def vehicle_unavailable_reply(self, state, world, ctx):
        if not world or not self.adventure_road.wants_reins(ctx["输入"]):
            return None
        here = world["location"]
        anchor = self.adventure_road._departure(world)
        note = f"你现在位于{here}，这里还没有确认可供你驾驶的车辆。"
        if anchor and anchor["location"] != here and self.adventure_road._toward_commission(ctx["输入"]):
            note += f"你当初接车的地点是{anchor['location']}。你要先回那里查看货车吗？"
        else:
            note += "你打算去哪里取车？"
        return note

    def npc_options(self, state, key):
        if state["combat"].get("kennel") and state["enemies"].get(key,{}).get("species") in ("地精","熊地精"):
            return {"本地释放动物动作":self.adventure_kennel.SCHEMA}
        return {}

    def npc_tactics(self, ctx, state, key, feedback):
        if not feedback and (kennel := self.adventure_kennel.tactics(state, key)) is not None:
            return kennel
        if not feedback and (bridge := self.adventure_bridge.tactics(state, key)) is not None:
            return bridge
        if retreat := self.adventure_road.last_raider_turn(state, key):
            return retreat
        if not feedback:
            if (local := self.adventure_lookout.tactics(ctx, state, key)) is not None:
                return local
            attack = self.adventure_road.opening_tactics(state, key, ctx)
            if attack is not None:
                return attack
        return None

    def is_entrusted_item(self, item, text, state, world):
        return self.adventure_road.entrusted_wagon(item, text, state, world)

    def scene_references(self, state, world, text):
        refs = []
        if self.adventure_road.context(state, world["location"]):
            refs.extend(self.adventure_road.sources())
        refs.extend(self.adventure_trail.references(state, world, text))
        refs.extend(self.adventure_bridge.references(world["location"]))
        if world["location"] in self.adventure_kennel.PLACES:
            refs.extend(self.adventure_kennel.sources())
        if world["location"] in self.adventure_lookout.PLACES:
            refs.extend(self.adventure_lookout.sources())
        return refs

    def enrich_context(self, engine, state, world, text):
        import re
        wagon = {}
        site = self.adventure_road.context(state, world["location"])
        if lookout := self.adventure_lookout.context(state, world["location"]):
            engine["洞口当前实况"] = lookout
        if den := self.adventure_kennel.context(state, world["location"]):
            engine["东侧小室实况"] = den
        if passage := self.adventure_bridge.context(state, world["location"]):
            engine["洞内溪道实况"] = passage
        if trail := self.adventure_trail.context(state, world["location"]):
            engine["小径的实况"] = trail
        if "无冬城" in world["location"] and re.search(r"车|护送|缰绳|出发|问路|怎么走|路线", text):
            wagon["受托货车仍可用"] = self.adventure_road.wagon_offered(world)
            if anchor := self.adventure_road._departure(world):
                wagon["已见证的原货车出发地"] = anchor["location"]
        if self.adventure_delivery.shop_location(world["location"]):
            wagon["商行规则"] = self.adventure_delivery.SCHEMA
        return site, wagon

    def frame_context(self, ctx, world):
        self.adventure_opening.frame(ctx, world)
        return ctx

    def post_frame_context(self, ctx, world):
        return self.adventure_mine_route.guidance(self.adventure_threshold.frame(ctx, world), world)

    def validate_scene_pre(self, draft, ctx, state):
        self.adventure_threshold.validate(draft, ctx, state)
        self.adventure_opening.validate(draft, ctx)
        journey_miles = self.adventure_road.validate_journey(draft, ctx, state)
        self.wagon_observation.validate(draft, ctx)
        self.adventure_mine_route.validate(draft, ctx, state)
        return journey_miles

    def validate_scene_post(self, ctx, draft, state, ops, rolls):
        self.adventure_kennel.validate_scene(ctx, draft, state, ops, rolls)
        self.adventure_bridge.validate(ctx, draft, state, ops, rolls)

    def turn_override_scene(self, ctx, state, plan, public):
        return self.adventure_bridge.turn_scene(ctx, state, plan, public)

    def travel_waypoint_scene(self, state, ctx, plan):
        if any(op.get("op") == "travel" for op in plan.get("ops", [])):
            return self.adventure_road.waypoint_scene(state, ctx)
        return None

    def road_scene_draft(self, plan, public):
        if not plan.get("road_scene"):
            return None
        draft = plan["road_scene"]
        if any(line.startswith("路上再度安静下来。醒来时，") for line in public):
            ending = next(line for line in public if line.startswith("路上再度安静下来。醒来时，"))
            draft = {**draft, "observations": draft["observations"] + "\n\n" + ending}
            draft["memories"] = [*draft["memories"], {"kind": "event", "topic": "丢失的货车", "text": ending, "witness": ending, "source": "现场", "audience": "hero"}]
        return draft

    def observation_permissions(self, ctx):
        return self.wagon_observation.permissions(ctx)

    def opening_create_frame(self, request, ctx, ops, public, starts_adv):
        if ctx.get("当前地点") != "冒险启程前" or not any(o.get("op") == "create" for o in ops):
            return None, None
        if all(o.get("op") in ("create", "character_detail", "equip", "prepare") for o in ops) and not starts_adv:
            return {"observations": "\n".join(public + ["角色卡已备好。准备好时，你可以告诉我从哪里开始冒险。"]),
                    "minutes": 0, "location": ctx["当前地点"], "memories": [], "canonical_scene": True}, None
        hooks = [h for h in request["资料摘录"] if h["kind"] == "campaign" and "在凡达林见我" in h["title"]]
        if hooks:
            request["资料摘录"] = [h for h in request["资料摘录"] if h["kind"] != "campaign"] + hooks[:1]
            request["场景边界"] = "开局只演出眼前的委托和起点。人物仍在出发地；玩家没有决定沿哪条路旅行。提一句队伍准备好了，将下一个决定交还玩家。账本中的个人行囊与受托运送的整车货物是不同财产。"
            return None, 0
        return None, None

    def public_risk(self, ctx, after, risk):
        return self.adventure_bridge.public_risk(ctx, after, risk)

    def reconcile_post_scene(self, after, ctx, plan, draft, outcomes):
        self.adventure_bridge.reconcile(after, draft, outcomes)
        self.adventure_road.track_scene(after, ctx, plan, draft)
        self.adventure_lookout.observe(after, ctx, draft)
        if not plan.get("road_scene"):
            self.adventure_kennel.observe(after, ctx, draft)
        self.adventure_delivery.observe(after, ctx, draft)
        self.adventure_road.sync_campsite(after, ctx, plan, draft)

    def fallback_opening(self, after):
        return self.adventure_opening.standard_opening(after)

PLUGINS["lost_mine"] = LostMineHooks("adventures.lost_mine", (
    "adventure_opening", "adventure_road", "adventure_trail", "adventure_kennel",
    "adventure_bridge", "adventure_lookout", "adventure_ledge", "adventure_delivery",
    "adventure_mine_route", "adventure_threshold", "wagon_observation",
))
