"""Resolve optional adventure extensions from the current save's campaign identity."""
from functools import cache
from importlib import import_module


class CampaignHooks:
    def __init__(self, package, components):
        self.package = package
        self.components = frozenset(components)

    @cache
    def __getattr__(self, name):
        if name not in self.components:
            raise AttributeError(name)
        return import_module(f"{self.package}.{name}")


PLUGINS = {"lost_mine": CampaignHooks("adventures.lost_mine", (
    "adventure_opening", "adventure_road", "adventure_trail", "adventure_kennel",
    "adventure_bridge", "adventure_lookout", "adventure_ledge", "adventure_delivery",
    "adventure_mine_route", "adventure_threshold", "wagon_observation",
))}


def for_campaign(record):
    return PLUGINS.get((record or {}).get("campaign_id", "lost_mine"))
