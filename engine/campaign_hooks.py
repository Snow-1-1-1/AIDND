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


DEFAULT = DefaultCampaignHooks()
PLUGINS = {}


def for_campaign(record):
    return PLUGINS.get((record or {}).get("campaign_id", "lost_mine"), DEFAULT)
