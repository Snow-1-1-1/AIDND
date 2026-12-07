"""Resolve optional adventure extensions from the current save's campaign identity."""
from functools import cache
from importlib import import_module


from engine.campaign_hooks import DefaultCampaignHooks, DEFAULT, PLUGINS, for_campaign


class LostMineHooks(DefaultCampaignHooks):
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
        return self.adventure_kennel.combat_attack(s, key, target)

    def on_initiative(self, s, out, initiative=None):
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

PLUGINS["lost_mine"] = LostMineHooks("adventures.lost_mine", (
    "adventure_opening", "adventure_road", "adventure_trail", "adventure_kennel",
    "adventure_bridge", "adventure_lookout", "adventure_ledge", "adventure_delivery",
    "adventure_mine_route", "adventure_threshold", "wagon_observation",
))
