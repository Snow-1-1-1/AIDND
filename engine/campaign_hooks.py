"""Optional campaign rules registered by adventure packages at application startup."""
class DefaultCampaignHooks:
    """Generic adventures impose no additional terrain, visibility or travel rules."""

    def terrain_cover(self, s, attacker, defender):
        return None

    def attack_context(self, s, a, t, ctx):
        return ctx

    def extra_movement_cost(self, s, key, start, end, mode=None):
        return 0

    def difficult_segments(self, state, key, start, end, mode=None):
        return []

    def movement_endpoint(self, s, key, end, forced=False):
        return end

    def pack_advantage(self, s, key, target):
        return False

    def on_attack(self, s, key, target):
        return None

    def settle_defeat(self,s,out):
        return False

    def on_initiative(self, s, out, initiative=None):
        return None

    def signal(self, s, op, out):
        return None

    def handle_encounter_action(self, s, op, out):
        return None

    def prepare_terrain(self, s):
        return None

    def mark_combatants(self, s):
        return None

    def delivery_payment(self, state, here):
        return ("", [])

    def has_transport(self, state, ctx):
        return False

    def requests_driver(self, text):
        return False

    def route_record(self, state):
        return {}

    def transport_available(self, state, place):
        return False

    def other_transport_request(self, text):
        return False

    def next_waypoint(self, state, route, party, ctx):
        return None

    def destination_limit(self, state, route, party, ctx):
        return None

    def reach_waypoint(self, state, leg, remaining_miles, ctx, transport):
        return None

    def record_arrival_leg(self, state, leg, ctx, vehicle):
        return None

    def record_transport_leg(self, state, leg, ctx, transport):
        return None

    def travel_context(self, ctx):
        return {}

    def validate_trade(self, state, op, row):
        return None

    def allows_sight(self, state, key, place):
        return True

    def detects_surprise(self, state, place, key):
        return True

    def uses_cave_lighting(self, place):
        return False

    def has_encounter_context(self, state, place):
        return False

    def manages_site(self, site):
        return False

    encounter_ops = frozenset()
    module_opening = False
    passage_sites = {}
    opening_title = None

    def initialize_site_combat(self, state):
        return False

    def consume_thrown_weapon(self, me, op):
        pass

    def opening_checkpoint(self, text, state, world, *args):
        return None

    def road_choice(self, text, state, world, recent):
        return None

    def resolve_fall(self, text, state, world):
        return None

    def prepare_location(self, state, location):
        pass

    def delivery_checkpoint(self, text, state, world, action_id):
        return None

    def encounter_checkpoint(self, text, state, world, recent, action_id, witnessed_turn, road_checkpoint):
        return None

    def road_intent(self, text, state, world):
        return None
    def preparing_commission(self, state, world, request):
        return False

    def planned_departure(self, state, ops, ctx):
        return False

    def guard_plan(self, new_state, ops, ctx):
        return None

    def vehicle_unavailable_reply(self, state, world, ctx):
        return None

    def npc_options(self, state, key):
        return {}

    def npc_tactics(self, ctx, state, key, feedback):
        return None

    def is_entrusted_item(self, item, text, state, world):
        return False

    def scene_references(self, state, world, text):
        return []

    def enrich_context(self, engine, state, world, text):
        return None, {}

    def frame_context(self, ctx, world):
        return ctx

    def post_frame_context(self, ctx, world):
        return ctx

    def validate_scene_pre(self, draft, ctx, state):
        return None

    def validate_scene_post(self, ctx, draft, state, ops, rolls):
        return None

    def turn_override_scene(self, ctx, state, plan, public):
        return None

    def travel_waypoint_scene(self, state, ctx, plan):
        return None

    def road_scene_draft(self, plan, public):
        return None

    def observation_permissions(self, ctx):
        return None

    def opening_create_frame(self, request, ctx, ops, public, starts_adv):
        return None, None

    def public_risk(self, ctx, after, risk):
        return risk

    def reconcile_post_scene(self, after, ctx, plan, draft, outcomes):
        return None

    def fallback_opening(self, after):
        return None


DEFAULT = DefaultCampaignHooks()
PLUGINS = {}


def for_campaign(record):
    return PLUGINS.get((record or {}).get("campaign_id", "lost_mine"), DEFAULT)
