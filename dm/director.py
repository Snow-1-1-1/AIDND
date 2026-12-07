"""Compatibility exports; new code imports the owning domain module."""
from importlib import import_module

_MODULES = {
    'adventure_hooks': 'adventures.hooks',
    'handbook': 'dm.handbook_service',
    'library': 'books.library',
    'library_trade': 'engine.trade',
    'check_request': 'dm.check_request',
    'deepseek': 'llm.deepseek',
    'scene_doors': 'dm.scene_doors',
    'scene_position': 'dm.scene_position',
    'worldbook': 'dm.worldbook',
    'rules': 'engine.rules',
    're': 're',
}
_EXPORTS = {
    **dict.fromkeys(('OPENING', 'PRINCIPLES', 'fresh_world', 'witnessed_memories', 'entries', 'lookup_hints', 'look_up', 'compact_dialogue', '_CANTRIP_ATTACK', 'targeted_cantrip', 'ordinary_survey', 'visible_ground', 'combat_observations', 'survey_context', 'context', 'brief_wait', 'asks_thunder_witnesses'), 'dm.retrieval'),
    **dict.fromkeys(('plan_ops', 'audit_empty_plan'), 'dm.planning'),
    **dict.fromkeys(('npc_actions',), 'dm.npc_turns'),
    **dict.fromkeys(('MEMORY_SCHEMA', 'scene_paragraphs', 'clean_scene_labels', 'return_time', 'attach_clues', '_validate_scene', '_needs_review', 'mechanical_request', '_review_scene', 'starts_adventure', 'recall_terms', 'observe_intent', 'public_scene', 'play_scene', 'wager_scene', 'resolve', 'remember', 'narrate'), 'dm.narration'),
}

def __getattr__(name):
    if name in _MODULES:return import_module(_MODULES[name])
    if name in _EXPORTS:return getattr(import_module(_EXPORTS[name]),name)
    raise AttributeError(name)
