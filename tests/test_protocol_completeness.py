"""Compare executable dispatch with the planner contract under independent fixtures."""
import ast
import re
import unittest
from pathlib import Path

from engine import item_actions, protocols
from adventures.lost_mine import adventure_delivery, adventure_kennel


ROOT = Path(__file__).resolve().parents[1]


def op_field(node):
    if isinstance(node, ast.Subscript):
        field = node.slice
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args:
        field = node.args[0]
    else:
        return False
    return isinstance(field, ast.Constant) and field.value == "op"


def dispatched(tree):
    constants = {node.targets[0].id: node.value for node in tree.body if isinstance(node, ast.Assign)
                 and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)}

    def registered_values(expr):
        if isinstance(expr, ast.Name) and expr.id in constants:
            return registered_values(constants[expr.id])
        if isinstance(expr, ast.Attribute) and ast.unparse(expr) == "book_actions.OPS":
            return item_actions.OPS
        if isinstance(expr, (ast.Tuple, ast.Set, ast.List, ast.Dict)):
            values = [ast.literal_eval(key) for key in expr.keys] if isinstance(expr, ast.Dict) else ast.literal_eval(expr)
            if all(isinstance(key, str) for key in values):
                return set(values)
        raise AssertionError(f"Unrecognized op dispatch registry: {ast.unparse(expr)}")

    names = set()
    for function in ast.walk(tree):
        if not isinstance(function, ast.FunctionDef):
            continue
        aliases = {target.id for assign in ast.walk(function) if isinstance(assign, ast.Assign) and op_field(assign.value)
                   for target in assign.targets if isinstance(target, ast.Name)}
        def is_op(node):
            return op_field(node) or isinstance(node, ast.Name) and node.id in aliases

        for branch in ast.walk(function):
            if isinstance(branch, ast.Match) and is_op(branch.subject):
                for case in branch.cases:
                    for pattern in ast.walk(case.pattern):
                        if isinstance(pattern, ast.MatchValue):
                            names.add(ast.literal_eval(pattern.value))
            if isinstance(branch, ast.Subscript) and is_op(branch.slice):
                names.update(registered_values(branch.value))
            if (isinstance(branch, ast.Call) and isinstance(branch.func, ast.Attribute)
                    and branch.func.attr == "get" and branch.args and is_op(branch.args[0])):
                names.update(registered_values(branch.func.value))

            if not isinstance(branch, ast.If):
                continue
            # This preflight rewrites legacy input; multiclass is executed via level.
            if len(branch.body) == 1 and isinstance(branch.body[0], ast.Assign):
                value = branch.body[0].value
                if isinstance(value, ast.Call) and ast.unparse(value.func) == "dmg_options.approval":
                    continue
            for test in ast.walk(branch.test):
                if not isinstance(test, ast.Compare) or len(test.ops) != 1:
                    continue
                if not is_op(test.left):
                    continue
                values = test.comparators[0]
                if isinstance(test.ops[0], ast.In):
                    names.update(registered_values(values))
                elif isinstance(test.ops[0], ast.Eq) and isinstance(values, ast.Constant):
                    names.add(values.value)
    return names


# These decisions are emitted by the corresponding server-side checkpoints.
INTERNAL = {
    "message_decline": "the private recipient checkpoint alone authorizes silence",
    "bridge_notice": "bridge NPC sentinel notification",
    "spell_die_decision": "rules_d4 checkpoint resumes the held roll",
    "spell_die_reserve": "rules_d4 checkpoint reserves the player's decision",
}


def cases():
    def case(ops, card=None, ctx=None, state=None, sources=()):
        return ops.split(), {"party": {"hero": {"class": "战士", **(card or {})}}, **(state or {})}, ctx or {}, sources

    yield case("move attack check contest group_check group_join hiding pickup item trade equip use advance cast prepare end_concentration rest effect book_binding wager feature")
    yield case("spawn monster_action start_combat end_combat turn", ctx={"protocol_intents": ["combat"]})
    yield case("scene_object tactic", state={"combat": {"active": True}})
    yield case("create level roll_abilities assign_abilities", ctx={"protocol_intents": ["build"]})
    yield case("mount", ctx={"protocol_intents": ["mount"]})
    yield case("downtime", ctx={"protocol_intents": ["downtime"]})
    yield case("travel", ctx={"protocol_intents": ["travel"]})
    yield case("provisions", ctx={"输入": "装满水袋"})
    yield case("help", ctx={"输入": "我从旁协助"})
    yield case("abandon_help", state={"help_actions": [{"ally": "hero"}]})
    yield case("social_request end_conversation", ctx={"输入": "游说守卫"})
    yield case("character_detail inspiration", card={"inspiration": True})
    yield case("jump", ctx={"输入": "跳远"})
    yield case("step_wind", card={"class": "武僧", "level": 2}, ctx={"输入": "飞檐走壁"})
    yield case("recuperate", ctx={"输入": "休养"})
    yield case("oathbreak", ctx={"输入": "采用破誓者选项"})
    yield case("oath_atone", card={"oath_atonement": {"stage": "trial"}})
    yield case("book_option book_table book_progress", sources=[{"id": "dmg:t-dice-example"}])
    for item, ops in (("治疗药水", "drink_healing_potion"), ("公羊戒指", "ram_ring"),
                      ("法力再生珍珠", "pearl_of_power"), ("防护法杖", "staff_mage_armor staff_self_armor staff_shield")):
        yield case(ops, card={"inventory": {item: 1}})
    yield case("attune unattune charges wear_magic", card={"attuned": ["防护法杖"]})
    yield case("barthen_delivery", ctx={"商行规则": adventure_delivery.SCHEMA})
    yield case("kennel", state={"东侧小室实况": {"结算": adventure_kennel.SCHEMA}})
    yield case("wild_shape", card={"class": "德鲁伊", "level": 2})
    yield case("bardic", card={"class": "吟游诗人"})
    yield case("ranger_choice", card={"class": "游侠"})
    yield case("scribe", card={"class": "法师"})
    yield case("beast", card={"class": "游侠", "subclass": "驯兽师"})
    yield case("maneuver maneuver_response precision_decision", card={"subclass": "战斗大师", "choices": {"战技": ["精准攻击"]}})
    yield case("weapon_bond", card={"subclass": "奥法骑士"})
    yield case("tinker gnome_speech", card={"race": "岩侏儒"})
    yield case("death_save stabilize", card={"status": "dying"})
    yield case("stand", card={"conditions": ["倒地"]})
    yield case("resource", ctx={"protocol_intents": ["resource"]})
    yield case("award_xp", ctx={"protocol_intents": ["award_xp"]})
    yield case("ruling", ctx={"protocol_intents": ["ruling"]})
    yield case("opportunity", ctx={"protocol_intents": ["opportunity"]})
    yield case("escape", ctx={"protocol_intents": ["escape"]})
    yield case("fall", ctx={"protocol_intents": ["fall"]})
    yield case("scene_lighting", ctx={"protocol_intents": ["scene_lighting"]})
    yield case("custody", ctx={"protocol_intents": ["custody"]})
    yield case("entourage", ctx={"protocol_intents": ["entourage"]})
    yield case("recover_ammo", state={"battlefield_ammo": {"营地": {"id": {"箭": 2}}}, "scene_location": "营地"})
    yield case("recover", state={"fallen": [{"status": "dead"}]})
    yield case("leave_stomach", card={"stomach": {"owner": "enemy"}})
    yield case("escape_maze", card={"in_maze": True})
    for spell, ops in {
        "光亮术": "light_object dismiss_light", "通晓语言": "read_magic", "舞光术": "dancing_lights",
        "变身术": "switch_alter_self adjust_appearance", "动物形态": "switch_animal_shapes",
        "形体变化": "change_shape", "奥图迷舞": "break_dance", "摄心目光": "eyebite",
        "传讯术": "message_reply", "治疗祷言": "continue_cast", "护盾术": "cancel_shield",
        "完全复生术": "revive", "法师护甲": "dismiss_mage_armor", "获得魔宠": "familiar",
        "侦测魔法": "arcane_clue arcane_observe", "修复术": "inspect_damage", "次级幻影": "image_interact",
        "警报术": "alarm_action", "睡眠术": "wake_sleep", "神莓术": "berry", "脆弱诅咒": "hex_transfer",
        "蛛网术": "web", "沉默术": "silence_walk", "魔法伎俩": "minor_dismiss", "法师之手": "mage_hand",
        "侦测思想": "thought", "橡棍术": "release_shillelagh",
    }.items():
        yield case(ops, card={"spells": [spell]})


class ProtocolCompletenessTests(unittest.TestCase):
    def test_combat_setup_uses_local_statblock(self):
        contract=protocols.assemble({}, {"protocol_intents":["combat"]})
        self.assertIn("引擎读取本地数据块",contract)

    def test_every_dispatched_operation_has_a_planner_scenario(self):
        paths = [ROOT / "engine" / name for name in ("transactions.py", "operations.py", "item_actions.py")]
        paths.extend((ROOT / "adventures").rglob("*.py"))
        executable = set().union(*(dispatched(ast.parse(path.read_text(encoding="utf-8-sig"))) for path in paths))
        expected = {op for operations, *_ in cases() for op in operations}
        self.assertEqual(executable, expected | INTERNAL.keys())
        self.assertFalse(expected & INTERNAL.keys())

    def test_new_dispatch_is_discovered_without_updating_the_expected_set(self):
        tree = ast.parse("""
OPERATIONS = {"new_table_op": callback}
def execute(action):
    operation = action["op"]
    if operation in {"new_literal_op", "another_op"}:
        return callback()
    match operation:
        case "new_match_op":
            return callback()
    return OPERATIONS[operation]()
""")
        self.assertEqual(dispatched(tree), {"new_table_op", "new_literal_op", "another_op", "new_match_op"})

    def test_unrelated_turn_omits_conditional_operations(self):
        state = {"party": {"hero": {"class": "战士"}}}
        for ctx in ({}, {"protocol_intents": ["combat"]}):
            words = set(re.findall(r"[A-Za-z_][A-Za-z_0-9]*", protocols.assemble(state, ctx)))
            self.assertFalse(words.intersection({"escape", "opportunity", "resource", "award_xp", "fall", "scene_lighting",
                                                 "death_save", "leave_stomach", "recover_ammo", "kennel", "stand"}))

    def test_planner_exposes_each_operation_in_its_own_context(self):
        for operations, state, ctx, sources in cases():
            guide = protocols.assemble(state, ctx, sources)
            tokens = set(re.findall(r"[A-Za-z_][A-Za-z_0-9]*", guide))
            for op in operations:
                with self.subTest(op=op):
                    self.assertTrue(op in tokens, f"{op} missing from its planner contract")
