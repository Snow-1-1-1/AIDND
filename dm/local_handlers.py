from dm import first_aid_turn
from dm import silence_turn
from engine import rules_divination
from engine import rules_rage
from engine import rules_silence
from engine import rules_stabilizing
from dm import daily_magic, local_actions
from dm import simple_cast
from dm import message_chat
from dm import mobility_chat
from dm import help_chat
from dm import alarm_chat
from dm import minor_magic_chat
from dm import mending_chat
from dm import mage_hand_chat
from dm import shillelagh_chat
from dm import dancing_lights_chat
from dm import familiar_chat
from dm import thoughts_chat
from dm import charm_chat
from dm import weapon_bond_chat
from dm import spell_copy
from engine import knowledge_domain

# Keep narrower interactions ahead of general spell and character-sheet handlers.
HANDLERS = (
    (message_chat.checkpoint, True),
    (first_aid_turn.checkpoint, True),
    (help_chat.checkpoint, False),
    (mobility_chat.checkpoint, True),
    (alarm_chat.checkpoint, True),
    (silence_turn.checkpoint, True),
    (minor_magic_chat.checkpoint, True),
    (mage_hand_chat.checkpoint, True),
    (mending_chat.checkpoint, True),
    (dancing_lights_chat.checkpoint, True),
    (rules_rage.checkpoint, True),
    (shillelagh_chat.checkpoint, True),
    (simple_cast.checkpoint, True),
    (familiar_chat.checkpoint, True),
    (rules_divination.paladin_checkpoint, False),
    (weapon_bond_chat.checkpoint, True),
    (charm_chat.checkpoint, False),
    (thoughts_chat.checkpoint, False),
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
