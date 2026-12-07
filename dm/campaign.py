"""Compatibility exports; new code imports the owning domain module."""
from importlib import import_module

_MODULES = {
    'adventure_hooks': 'adventures.hooks',
    'handbook': 'dm.handbook_service',
    'library': 'books.library',
    'library_trade': 'engine.trade',
    'table_store': 'books.table_store',
    'copy': 'copy',
    'check_request': 'dm.check_request',
    'daily_magic': 'dm.daily_magic',
    'deepseek': 'llm.deepseek',
    'director': 'dm.director',
    'identity_facts': 'dm.identity_facts',
    'party_witnesses': 'dm.party_witnesses',
    'player_catalog': 'view.player_catalog',
    'player_journal': 'view.player_journal',
    'quick_build': 'builder.quick_build',
    'worldbook': 'dm.worldbook',
    'rules': 'engine.rules',
    'json': 'json',
    'os': 'os',
    're': 're',
    'sqlite3': 'sqlite3',
    'time': 'time',
}
_EXPORTS = {
    **dict.fromkeys(('defaultdict', 'deque'), 'collections'),
    **dict.fromkeys(('contextmanager',), 'contextlib'),
    **dict.fromkeys(('Path',), 'pathlib'),
    **dict.fromkeys(('spell_details',), 'books.catalog'),
    **dict.fromkeys(('Conflict', 'database', 'connection', 'dump', 'init', 'recover_unfinished_hero', 'game', 'messages', 'saw_contest', 'witnessed_turn', 'last_observation', 'pending', 'call_totals', 'start', 'cancel', 'advance'), 'storage.persistence'),
    **dict.fromkeys(('unfinished_scam_prop', 'unfinished_background_kit', 'unfinished_first_feat', 'unfinished_race_abilities', 'unfinished_extra_languages', 'unfinished_class_skills', 'unfinished_race_skills', 'unfinished_racial_cantrip', 'unfinished_dwarf_tool', 'unfinished_ancestors', 'unfinished_knowledge_blessing', 'unfinished_class_spells', 'public_progress', 'snapshot', 'public_party', 'public_combat'), 'view.projection'),
    **dict.fromkeys(('npc_step',), 'dm.npc_steps'),
    **dict.fromkeys(('own_turn_boundary', 'reconcile_action_time', 'EXPLICIT_SLOT', 'cast_identity_problem', 'cast_identity_followup', 'apply_plan'), 'dm.action_plans'),
    **dict.fromkeys(('plain_short_rest', 'affinity_duration_reply', 'dragon_ancestor_reply', 'draconic_resilience_reply', 'dragon_wings_reply', 'flexible_casting_reply', 'potion_reply', 'staff_armor_reply', 'pearl_reply', 'hit_die_reply', 'BUILD_FIRST', 'waiting_for_hero', 'departure_before_creation', 'road_checkpoint', 'inspect_scene', 'known_answer', 'carried_container', 'preparation_request', 'finish_preparation_trim', 'release_held_target', 'ground_pickup', 'fighter_activation', 'creation_checkpoint'), 'dm.local_actions'),
    **dict.fromkeys(('run', '_run'), 'dm.turns'),
}

def __getattr__(name):
    if name in _MODULES:return import_module(_MODULES[name])
    if name in _EXPORTS:return getattr(import_module(_EXPORTS[name]),name)
    raise AttributeError(name)
