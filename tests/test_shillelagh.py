from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from books import library
from dm import player_catalog
from engine import rules as r
from engine import rules_shillelagh as wood
from dm import shillelagh_chat
from dm import spell_case


def character(name="长棍"):
    state=r.initial()
    r.apply(state,[dict(op="create",actor="hero",name="芦叶",race="人类",background="智者",
                        spells=["橡棍术","神导术","疗伤术"],**{"class":"德鲁伊"})])
    card=state["party"]["hero"]
    card["inventory"].update({"短棒":1,"长棍":1,name:1})
    card["abilities"].update(str=10,wis=16)
    r.apply(state,[dict(op="equip",main=name,off="",shield=False)])
    return state


def cast(state,**op):
    return r.apply(state,[dict(op="cast",spell=wood.NAME,**op)],[library.read(wood.REF)])


class Shillelagh(unittest.TestCase):
    def test_source_and_unaltered_weapon_table(self):
        src="".join(library.read(wood.REF)["text"].split())
        for clause in ("1附赠动作","槲寄生","三叶草叶子","短棒club或长棍quarterstaff","持续时间：一分钟","可以用你的施法关键属性值代替力量值","伤害骰变为d8","再次施展该法术或丢掉该武器"):
            self.assertIn(clause,src)
        self.assertTrue(spell_case.has_resolver(wood.NAME))
        self.assertEqual([r.weapon_data(w)["dice"] for w in ("短棒","长棍")],["1d4","1d6"])

    def test_spell_must_be_known_and_weapon_actually_held(self):
        s=character();before=deepcopy(s)
        for spec in (dict(weapon="短棒"),dict(target="hero",weapon="短棒"),dict(target="companion"),dict(via_familiar=True),dict(ritual=True),dict(rank=1)):
            with self.subTest(spec=spec), self.assertRaises(ValueError):cast(s,**spec)
            self.assertEqual(s,before)
        r.apply(s,[dict(op="equip",main="弯刀",off="")])
        with self.assertRaisesRegex(ValueError,"持握"):cast(s)
        r.apply(s,[dict(op="equip",main="长棍",off="")])
        s["party"]["hero"]["spellbooks"]["德鲁伊"]["spells"].remove(wood.NAME)
        with self.assertRaises(ValueError):cast(s)

    def test_both_plants_or_pouch_or_permitted_focus_and_free_hand(self):
        s=character();c=s["party"]["hero"];c["inventory"].pop("德鲁伊法器")
        c["inventory"].update({"槲寄生":1,"奥术法器":1})
        with self.assertRaisesRegex(ValueError,"同时备有"):cast(s)
        c["inventory"]["三叶草叶子"]=1;expected=deepcopy(c["inventory"])
        cast(s);self.assertEqual(s["party"]["hero"]["inventory"],expected)
        c=s["party"]["hero"];del c["inventory"]["槲寄生"];c["inventory"]["材料包"]=1
        cast(s);r.apply(s,[dict(op="equip",main="长棍",off="木盾")])
        with self.assertRaises(ValueError):cast(s)
        c=s["party"]["hero"];c["inventory"]["德鲁伊法器"]=1
        r.apply(s,[dict(op="equip",main="长棍",off="德鲁伊法器")]);cast(s)
        self.assertFalse(s["party"]["hero"].get("concentration"))
        s["party"]["hero"]["conditions"].append("沉默")
        with self.assertRaisesRegex(ValueError,"言语"):cast(s)

    def test_pact_book_uses_actual_charisma_not_druid_wisdom(self):
        s=character();c=s["party"]["hero"]
        c["gift_spells"]={wood.NAME:dict(rank=0,cast_rank=0,ability="cha",resource=None,source="书之魔契")}
        c["inventory"].update({"影之书":1,"奥术法器":1});c["abilities"]["cha"]=18
        cast(s,innate=True)
        self.assertEqual(wood.current(s["party"]["hero"])["ability"],"cha")
        self.assertIn("魅力：命中+6",wood.sheet(s["party"]["hero"],"长棍"))

    def test_recast_two_hands_and_same_named_weapons_do_not_share_enchantment(self):
        s=character("短棒");c=s["party"]["hero"]
        c["inventory"]["短棒"]=2
        r.apply(s,[dict(op="equip",main="短棒",off="短棒")])
        with self.assertRaisesRegex(ValueError,"主手或副手"):cast(s)
        # One free hand is necessary unless a held focus supplies the components.
        r.apply(s,[dict(op="equip",main="短棒",off="")]);cast(s,weapon_hand="main")
        r.apply(s,[dict(op="equip",main="短棒",off="短棒")]);c=s["party"]["hero"]
        self.assertEqual(wood.for_attack(c,"短棒",{"weapon_hand":"main"}),"wis")
        self.assertIsNone(wood.for_attack(c,"短棒",{"weapon_hand":"off"}))
        self.assertIsNone(wood.for_attack(c,"短棒",{},True))
        r.apply(s,[dict(op="equip",main="长棍",off="短棒")]);self.assertIsNone(wood.current(s["party"]["hero"]))
        r.apply(s,[dict(op="equip",main="长棍",off="")]);cast(s)
        r.clock(s,.4);cast(s)
        self.assertEqual(len([x for x in s["party"]["hero"]["effects"] if x["name"]==wood.NAME]),1)
        self.assertAlmostEqual(wood.current(s["party"]["hero"])["until"],s["minutes"]+1)

    def test_real_attacks_strength_spellcasting_and_existing_magic_bonus(self):
        s=character("+1 短棒");cast(s);name="+1 短棒"
        r.apply(s,[dict(op="spawn",id="foe",name="木偶",monster="地精")])
        e=s["enemies"]["foe"];e.update(ac=5,hp=100,max_hp=100)
        for chosen,bonus,add in (("wis",6,4),("str",3,1)):
            with patch("engine.checks.dice",lambda sides:10 if sides==20 else sides):
                out=r.apply(s,[dict(op="attack",weapon=name,target="foe",shillelagh_ability=chosen)])
            self.assertIn(f"+{bonus} =",out[0]);self.assertIn(f"1d8+{add}",str(out))
        self.assertEqual(s["enemies"]["foe"]["hp"],79)
        with self.assertRaisesRegex(ValueError,"力量或"):r.apply(s,[dict(op="attack",weapon=name,target="foe",shillelagh_ability="dex")])
        with patch("engine.checks.dice",lambda sides:10 if sides==20 else sides):
            out=r.apply(s,[dict(op="attack",weapon=name,target="foe",shillelagh_ability="wis")],user_request="我用力量挥舞短棒敲木偶。")
        self.assertIn("+3 =",out[0])

    def test_minute_reload_drop_and_pickup_never_revive_the_spell(self):
        s=character();cast(s);s=json.loads(json.dumps(s));r.clock(s,.9)
        self.assertIn("感知：命中+5",wood.sheet(s["party"]["hero"],"长棍"));r.clock(s,.1)
        self.assertIsNone(wood.current(s["party"]["hero"]));cast(s)
        r.apply(s,[dict(op="release_shillelagh",weapon="长棍")]);self.assertEqual(s["ground_items"][-1]["item"],"长棍")
        self.assertNotIn("长棍",s["party"]["hero"]["inventory"])
        r.apply(s,[dict(op="pickup",item="长棍"),dict(op="equip",main="长棍")])
        self.assertIsNone(wood.current(s["party"]["hero"]))
        v=player_catalog.view(s["party"]["hero"]);row=next(w for w in v["equipment_view"]["items"] if w["name"]=="长棍")
        self.assertIn("1d6",row["detail"]);self.assertNotIn(wood.NAME,row["properties"])

    def test_combat_bonus_only_and_actual_weapon_damage_is_magical(self):
        s=character();r.apply(s,[dict(op="spawn",id="foe",name="影",monster="狼人")])
        e=s["enemies"]["foe"];e.update(ac=3,hp=200,max_hp=200)
        with patch("engine.checks.dice",lambda sides:10 if sides==20 else sides):
            r.apply(s,[dict(op="attack",weapon="长棍",target="foe")])
        self.assertEqual(s["enemies"]["foe"]["hp"],200)
        r.apply(s,[
                                  dict(op="start_combat",actors=["hero","foe"])])
        s["combat"]["index"]=s["combat"]["order"].index("hero")
        cast(s);b=s["combat"]["budgets"]["hero"];self.assertEqual(b["bonus"],0);self.assertEqual(b["action"],1)
        with self.assertRaises(ValueError):cast(s)
        with patch("engine.checks.dice",lambda sides:10 if sides==20 else sides),patch("engine.damage.harm",wraps=r.harm) as h:
            r.apply(s,[dict(op="attack",weapon="长棍",target="foe")])
            self.assertFalse(h.call_args.kwargs["nonmagical_weapon"])
            self.assertFalse(h.call_args.kwargs.get("spell",False))
        self.assertEqual(s["enemies"]["foe"]["hp"],189)

    def test_guard_and_other_open_speech(self):
        s=character();w={"location":"训练营"};before=deepcopy(s)
        for q in ("我的橡棍术有什么作用？","我给路边橡树施放橡棍术，看看老人有什么反应。"):
            self.assertIsNone(shillelagh_chat.checkpoint(q,s,w,[]))
        with self.assertRaisesRegex(ValueError,"真实施法"):r.apply(s,[dict(op="effect",name=wood.NAME,source=wood.REF)])
        self.assertEqual(s,before)

    def test_recasting_on_different_held_weapon_ends_first_and_forced_release(self):
        s=character()
        # PHB 67, archdruid ignores these unpriced components and may hold both sticks.
        s["party"]["hero"]["level"]=20;s["party"]["hero"]["class_levels"]["德鲁伊"]=20
        r.apply(s,[dict(op="equip",main="长棍",off="短棒")])
        cast(s,weapon="长棍");cast(s,weapon="短棒")
        c=s["party"]["hero"]
        self.assertFalse(wood.for_attack(c,"长棍",{}));self.assertEqual(wood.for_attack(c,"短棒",{}),"wis")
        r.apply(s,[dict(op="spawn",id="foe",name="甲",monster="地精"),dict(op="start_combat",actors=["hero","foe"])])
        r.conditions.drop_held(s,"hero",[])
        self.assertIsNone(wood.current(s["party"]["hero"]))
        self.assertIsNone(wood.for_attack(s["party"]["hero"],"短棒",{}))

    def test_bonus_cantrip_and_action_cantrip_vs_leveled_spell_on_same_turn(self):
        s=character();r.apply(s,[dict(op="spawn",id="foe",name="甲",monster="地精"),dict(op="start_combat",actors=["hero","foe"])])
        s["combat"]["index"]=s["combat"]["order"].index("hero")
        other=deepcopy(s);cast(s)
        with self.assertRaisesRegex(ValueError,"同一回合"):r.apply(s,[dict(op="cast",spell="疗伤术",target="hero")])
        r.apply(s,[dict(op="cast",spell="神导术",target="hero")])
        r.apply(other,[dict(op="cast",spell="疗伤术",target="hero")])
        with self.assertRaisesRegex(ValueError,"本回合"):cast(other)

    def test_explicit_materials_and_previous_description_only_saves(self):
        s=character();c=s["party"]["hero"]
        c["effects"].append(dict(name=wood.NAME,source="PHB 275",until=1))
        self.assertFalse(wood.current(c));self.assertFalse(wood.sheet(c,"长棍"));player_catalog.view(c)
        with self.assertRaisesRegex(ValueError,"实际持有"):cast(s,materials=["槲寄生","三叶草叶子"])
        c["inventory"]["槲寄生"]=1
        with self.assertRaisesRegex(ValueError,"同时拿得到"):cast(s,materials=["槲寄生","长棍"])
        c["inventory"]["三叶草叶子"]=1;cast(s,materials=["槲寄生","三叶草叶子","长棍"])
        c=s["party"]["hero"];c["abilities"]["str"]=18
        self.assertEqual(wood.for_attack(c,"长棍",{}),"str")
        self.assertEqual(wood.for_attack(c,"长棍",{"shillelagh_ability":"wis"}),"wis")
        r.apply(s,[dict(op="equip",main="",off="长棍")]);self.assertEqual(wood.current(s["party"]["hero"])["hand"],"off")
