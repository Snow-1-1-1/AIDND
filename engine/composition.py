"""Compose the deterministic engine once, before the first game or worker starts.

Shared roll, movement and damage services can invoke optional features, and those
features can themselves request a roll or a movement. Bind these return paths
after definition so loading a rule never depends on a partly constructed peer.
The providers are the original domain modules, including the authoritative dice
and transaction entry points. No campaign or mutable game state is stored here.
"""
from engine import (
    ability_generation, attacks, barbarian_instinct, blade_wall, casting, characters, checks,
    damage, initiative, item_actions, oath_atonement, operations, recovery, rules_aid,
    rules_alarm, rules_barbarian_attack, rules_bardic, rules_beasts, rules_build, rules_charm,
    rules_conditions, rules_d4, rules_dancing_lights, rules_divination, rules_dmg_options,
    rules_downtime, rules_dragonborn, rules_effects, rules_exploration_magic, rules_familiar,
    rules_feat_support, rules_feats, rules_forms, rules_gnomes, rules_goodberry, rules_help,
    rules_hex, rules_hiding, rules_images, rules_long_cast, rules_mage_hand, rules_maneuvers,
    rules_message, rules_minor_magic, rules_mobility, rules_parry, rules_planar, rules_precision,
    rules_primal, rules_rage, rules_recuperation, rules_research, rules_restoration,
    rules_shillelagh, rules_silence, rules_sleep, rules_spell_hits, rules_stabilizing,
    rules_statblocks, rules_supplies, rules_tactical_cantrips, rules_thoughts, rules_vigor,
    rules_weapon_bond, rules_web, rules_wild_shape, transactions,
)


def configure():
    ability_generation.bind_rule_extensions(
        transactions_provider=transactions,
    )
    attacks.bind_rule_extensions(
        book_actions_provider=item_actions, dmg_options_provider=rules_dmg_options,
        maneuvers_provider=rules_maneuvers, statblocks_provider=rules_statblocks,
    )
    barbarian_instinct.bind_rule_extensions(
        initiative_provider=initiative, rules_effects_provider=rules_effects,
    )
    casting.bind_rule_extensions(
        book_actions_provider=item_actions, long_cast_provider=rules_long_cast,
        operations_provider=operations,
    )
    characters.bind_rule_extensions(
        book_actions_provider=item_actions, build_provider=rules_build,
        dmg_options_provider=rules_dmg_options, effects_provider=rules_effects,
        forms_provider=rules_forms, oath_atonement_provider=oath_atonement,
    )
    checks.bind_rule_extensions(
        barbarian_attacks_provider=rules_barbarian_attack,
        barbarian_instinct_provider=barbarian_instinct, bardic_provider=rules_bardic,
        beasts_provider=rules_beasts, blade_wall_provider=blade_wall,
        book_actions_provider=item_actions, build_provider=rules_build,
        conditions_provider=rules_conditions, cooperation_provider=rules_help,
        divination_provider=rules_divination, effects_provider=rules_effects,
        exploration_magic_provider=rules_exploration_magic, familiars_provider=rules_familiar,
        feat_rules_provider=rules_feats, forms_provider=rules_forms, gnomes_provider=rules_gnomes,
        hiding_provider=rules_hiding, parry_provider=rules_parry,
        precision_provider=rules_precision, primal_provider=rules_primal,
        rage_provider=rules_rage, spell_d4_provider=rules_d4,
        statblocks_provider=rules_statblocks, tactical_cantrips_provider=rules_tactical_cantrips,
    )
    damage.bind_rule_extensions(
        attacks_provider=attacks, book_actions_provider=item_actions,
        dmg_options_provider=rules_dmg_options, maneuvers_provider=rules_maneuvers,
        stabilization_provider=rules_stabilizing,
    )
    initiative.bind_rule_extensions(
        alarm_provider=rules_alarm, blade_wall_provider=blade_wall,
        book_actions_provider=item_actions, cooperation_provider=rules_help,
        damage_provider=damage, dmg_options_provider=rules_dmg_options,
        familiars_provider=rules_familiar, gnomes_provider=rules_gnomes,
        long_cast_provider=rules_long_cast, mage_hand_provider=rules_mage_hand,
        message_spell_provider=rules_message, mobility_provider=rules_mobility,
        rules_supplies_provider=rules_supplies, stabilization_provider=rules_stabilizing,
        statblocks_provider=rules_statblocks, tactical_cantrips_provider=rules_tactical_cantrips,
        web_provider=rules_web,
    )
    rules_aid.bind_rule_extensions(
        rules_d4_provider=rules_d4,
    )
    rules_alarm.bind_rule_extensions(
        casting_provider=casting, rules_long_cast_provider=rules_long_cast,
    )
    rules_barbarian_attack.bind_rule_extensions(
        attacks_provider=attacks,
    )
    rules_bardic.bind_rule_extensions(
        rules_primal_provider=rules_primal, transactions_provider=transactions,
    )
    rules_beasts.bind_rule_extensions(
        attacks_module_provider=attacks, damage_provider=damage, initiative_provider=initiative,
        recovery_provider=recovery, rules_familiar_provider=rules_familiar,
    )
    rules_build.bind_rule_extensions(
        attacks_provider=attacks, initiative_provider=initiative,
        rules_dmg_options_provider=rules_dmg_options, rules_images_provider=rules_images,
        rules_mobility_provider=rules_mobility, rules_primal_provider=rules_primal,
        rules_shillelagh_provider=rules_shillelagh,
    )
    rules_charm.bind_rule_extensions(
        attacks_provider=attacks, initiative_provider=initiative,
    )
    rules_conditions.bind_rule_extensions(
        attacks_provider=attacks, blade_wall_provider=blade_wall, damage_provider=damage,
        initiative_provider=initiative, rules_beasts_provider=rules_beasts,
        rules_effects_provider=rules_effects, rules_familiar_provider=rules_familiar,
        rules_feat_support_provider=rules_feat_support, rules_goodberry_provider=rules_goodberry,
        rules_images_provider=rules_images, rules_mage_hand_provider=rules_mage_hand,
        rules_mobility_provider=rules_mobility, rules_shillelagh_provider=rules_shillelagh,
        rules_sleep_provider=rules_sleep, rules_supplies_provider=rules_supplies,
        rules_vigor_provider=rules_vigor, rules_weapon_bond_provider=rules_weapon_bond,
        rules_web_provider=rules_web,
    )
    rules_d4.bind_rule_extensions(
        rules_tactical_cantrips_provider=rules_tactical_cantrips,
        transactions_provider=transactions,
    )
    rules_divination.bind_rule_extensions(
        initiative_provider=initiative, rules_conditions_provider=rules_conditions,
        rules_effects_provider=rules_effects, rules_familiar_provider=rules_familiar,
        rules_images_provider=rules_images, rules_spell_hits_provider=rules_spell_hits,
        transactions_provider=transactions,
    )
    rules_downtime.bind_rule_extensions(
        transactions_provider=transactions,
    )
    rules_dragonborn.bind_rule_extensions(
        attacks_provider=attacks, damage_module_provider=damage,
        transactions_provider=transactions,
    )
    rules_effects.bind_rule_extensions(
        attacks_provider=attacks, book_actions_provider=item_actions, casting_provider=casting,
        rules_aid_provider=rules_aid, rules_beasts_provider=rules_beasts,
        rules_charm_provider=rules_charm, rules_d4_provider=rules_d4,
        rules_dmg_options_provider=rules_dmg_options, rules_familiar_provider=rules_familiar,
        rules_feat_support_provider=rules_feat_support, rules_feats_provider=rules_feats,
        rules_hex_provider=rules_hex, rules_hiding_provider=rules_hiding,
        rules_mage_hand_provider=rules_mage_hand, rules_maneuvers_provider=rules_maneuvers,
        rules_mobility_provider=rules_mobility, rules_planar_provider=rules_planar,
        rules_rage_provider=rules_rage, rules_recuperation_provider=rules_recuperation,
        rules_restoration_provider=rules_restoration,
        rules_tactical_cantrips_provider=rules_tactical_cantrips,
        rules_thoughts_provider=rules_thoughts, rules_web_provider=rules_web,
        rules_wild_shape_provider=rules_wild_shape,
    )
    rules_exploration_magic.bind_rule_extensions(
        book_actions_provider=item_actions, dancing_provider=rules_dancing_lights,
        initiative_provider=initiative, rules_conditions_provider=rules_conditions,
        rules_effects_provider=rules_effects, rules_familiar_provider=rules_familiar,
        rules_images_provider=rules_images, rules_minor_magic_provider=rules_minor_magic,
    )
    rules_familiar.bind_rule_extensions(
        attacks_provider=attacks, damage_module_provider=damage,
    )
    rules_feat_support.bind_rule_extensions(
        attacks_provider=attacks, damage_provider=damage, initiative_provider=initiative,
        rules_beasts_provider=rules_beasts, rules_familiar_provider=rules_familiar,
        rules_stabilizing_provider=rules_stabilizing,
    )
    rules_feats.bind_rule_extensions(
        attacks_provider=attacks, casting_provider=casting,
    )
    rules_forms.bind_rule_extensions(
        rules_aid_provider=rules_aid, rules_beasts_provider=rules_beasts,
        rules_conditions_provider=rules_conditions, rules_d4_provider=rules_d4,
        rules_effects_provider=rules_effects, rules_familiar_provider=rules_familiar,
        rules_feat_support_provider=rules_feat_support, rules_goodberry_provider=rules_goodberry,
        rules_spell_hits_provider=rules_spell_hits,
    )
    rules_goodberry.bind_rule_extensions(
        damage_provider=damage, initiative_provider=initiative,
    )
    rules_hex.bind_rule_extensions(
        attacks_provider=attacks, initiative_provider=initiative,
    )
    rules_hiding.bind_rule_extensions(
        attacks_provider=attacks, rules_primal_provider=rules_primal,
        transactions_provider=transactions,
    )
    rules_images.bind_rule_extensions(
        initiative_provider=initiative, rules_effects_provider=rules_effects,
    )
    rules_maneuvers.bind_rule_extensions(
        transactions_provider=transactions,
    )
    rules_minor_magic.bind_rule_extensions(
        book_actions_provider=item_actions, initiative_provider=initiative,
    )
    rules_mobility.bind_rule_extensions(
        operations_provider=operations,
    )
    rules_parry.bind_rule_extensions(
        attacks_provider=attacks, rules_maneuvers_provider=rules_maneuvers,
    )
    rules_precision.bind_rule_extensions(
        transactions_provider=transactions,
    )
    rules_rage.bind_rule_extensions(
        initiative_provider=initiative, transactions_provider=transactions,
    )
    rules_research.bind_rule_extensions(
        transactions_provider=transactions,
    )
    rules_restoration.bind_rule_extensions(
        rules_familiar_provider=rules_familiar,
    )
    rules_shillelagh.bind_rule_extensions(
        attacks_provider=attacks,
    )
    rules_silence.bind_rule_extensions(
        initiative_provider=initiative, rules_conditions_provider=rules_conditions,
        rules_effects_provider=rules_effects, rules_feat_support_provider=rules_feat_support,
        rules_spell_hits_provider=rules_spell_hits, rules_web_provider=rules_web,
        transactions_provider=transactions,
    )
    rules_sleep.bind_rule_extensions(
        initiative_provider=initiative, rules_feat_support_provider=rules_feat_support,
    )
    rules_spell_hits.bind_rule_extensions(
        attacks_provider=attacks, rules_conditions_provider=rules_conditions,
        rules_effects_provider=rules_effects, rules_feat_support_provider=rules_feat_support,
    )
    rules_stabilizing.bind_rule_extensions(
        transactions_provider=transactions,
    )
    rules_thoughts.bind_rule_extensions(
        initiative_provider=initiative,
    )
    rules_vigor.bind_rule_extensions(
        damage_provider=damage, rules_beasts_provider=rules_beasts,
        rules_familiar_provider=rules_familiar,
    )
    rules_weapon_bond.bind_rule_extensions(
        recovery_provider=recovery,
    )
    rules_web.bind_rule_extensions(
        attacks_provider=attacks, damage_module_provider=damage,
    )
