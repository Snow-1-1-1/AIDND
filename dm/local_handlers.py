from dm import first_aid_turn
from dm import interactions
from dm import silence_turn
from engine import rules_divination
from engine import rules_rage
from engine import rules_silence
from engine import rules_stabilizing
from dm import daily_magic, local_actions
from dm import simple_cast
from dm import spell_copy
from engine import knowledge_domain

# Keep narrower interactions ahead of general spell and character-sheet handlers.
HANDLERS = (
    interactions.entry("message"),
    (first_aid_turn.checkpoint, True),
    interactions.entry("help"),
    interactions.entry("mobility"),
    interactions.entry("alarm"),
    (silence_turn.checkpoint, True),
    interactions.entry("minor_magic"),
    interactions.entry("mage_hand"),
    interactions.entry("mending"),
    interactions.entry("dancing_lights"),
    (rules_rage.checkpoint, True),
    interactions.entry("shillelagh"),
    (simple_cast.checkpoint, True),
    interactions.entry("familiar"),
    (rules_divination.paladin_checkpoint, False),
    interactions.entry("weapon_bond"),
    interactions.entry("charm"),
    interactions.entry("thoughts"),
    (spell_copy.checkpoint, True),
    (knowledge_domain.checkpoint, False),
    (daily_magic.checkpoint, True),
    (local_actions.creation_checkpoint, True),
)


PREPARATION_AND_INVENTORY = (
    (local_actions.finish_preparation_trim, True),
    (local_actions.preparation_request, False),
    (local_actions.release_held_target, True),
    (local_actions.ground_pickup, True),
)


def checkpoint(text,state,world,recent,handlers=HANDLERS):
    for handler,uses_history in handlers:
        result=handler(text,state,world,recent) if uses_history else handler(text,state,world)
        if result is not None:return result
    return None
