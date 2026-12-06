from copy import deepcopy
import unittest
from unittest.mock import patch

from books import library
from engine import rules


class WeaponGripTests(unittest.TestCase):
    def fight(self, main, off):
        state=rules.initial()
        rules.apply(state,[{"op":"create","name":"迟杉","class":"战士","race":"人类","background":"士兵","style":"对决"}])
        card=state["party"]["hero"]
        for item in (main,off):
            if item:card["inventory"][item]=max(1,card["inventory"].get(item,0))
        rules.apply(state,[{"op":"equip","main":main,"off":off},{"op":"spawn","id":"g","monster":"地精"}])
        return state

    def strike(self,state,name,**options):
        with patch("engine.checks.d20",return_value=(True,16)),patch("engine.attacks.damage_roll",return_value=1) as damage:
            rules.apply(state,[{"op":"attack","target":"g","weapon":name,**options}])
        return damage.call_args.args[1]

    def test_carry_and_attack_have_different_hand_requirements(self):
        self.assertIn("用该武器攻击时你需要双手并用",library.page("phb",147))
        for off in ("盾牌","火把","匕首"):
            state=self.fight("巨斧",off)
            original=deepcopy(state)
            with self.assertRaisesRegex(ValueError,"腾出另一只手"):self.strike(state,"巨斧")
            self.assertEqual(state,original)
        state=self.fight("巨斧","")
        self.assertTrue(self.strike(state,"巨斧",two_handed=True).startswith("1d12"))
        state=self.fight("","巨斧")
        self.assertTrue(self.strike(state,"巨斧").startswith("1d12"))

    def test_move_into_reach_to_recover_one_thrown_weapon(self):
        state=self.fight("标枪","盾牌")
        original=state["party"]["hero"]["inventory"]["标枪"]
        with patch("engine.checks.dice",side_effect=[20,1]):
            rules.apply(state,[{"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":20}}])
        with patch("engine.checks.dice",return_value=1):
            rules.apply(state,[{"op":"attack","target":"g","weapon":"标枪","thrown":True}])
        pickup={"op":"pickup","item":"标枪"}
        rules.apply(state,[{"op":"move","feet":10}])
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,"伸手可及"):rules.apply(state,[pickup])
        self.assertEqual(state,before)
        rules.apply(state,[{"op":"move","feet":5},pickup])
        card=state["party"]["hero"]
        self.assertEqual(state["combat"]["positions"]["hero"],15)
        self.assertEqual(card["inventory"]["标枪"],original)
        self.assertEqual(card["hands"],{"main":"","off":"盾牌"})
        self.assertFalse(state["ground_items"])
        self.assertEqual([row["quantity"] for row in card["inventory_history"][-2:]],[-1,1])

    def test_spider_staff_adds_poison_to_one_hit(self):
        item="蜘蛛法杖"
        for attuned,face,species,loss in ((False,16,"地精",3),(True,16,"地精",7),
                                          (True,20,"地精",11),(True,16,"骷髅",6),
                                          (True,1,"地精",0)):
            with self.subTest(attuned=attuned,face=face,species=species):
                state=self.fight(item,"")
                state["party"]["hero"]["attuned"]=[item] if attuned else []
                state["enemies"]["g"].update(species=species,hp=50,max_hp=50)
                def roll(state,expr,out,label,critical=False,*,reroll_low=False,weapon_actor=None):
                    self.assertFalse(reroll_low)
                    if label=="蜘蛛法杖·毒素":
                        self.assertEqual(expr,"1d6")
                        self.assertEqual(critical,face==20)
                        return 8 if critical else 4
                    return 3
                with patch("engine.checks.d20",return_value=(face!=1,face)),patch("engine.attacks.damage_roll",side_effect=roll):
                    rules.apply(state,[dict(op="attack",target="g",weapon=item)])
                self.assertEqual(state["enemies"]["g"]["hp"],50-loss)

    def test_versatile_and_dueling_use_the_current_grip(self):
        state=self.fight("长剑","")
        bonus=rules.mod(state["party"]["hero"],"str")
        self.assertEqual(self.strike(state,"长剑"),f"1d8{bonus+2:+}")
        self.assertEqual(self.strike(state,"长剑",two_handed=True),f"1d10{bonus:+}")
        state=self.fight("矛","")
        with self.assertRaisesRegex(ValueError,"近战攻击"):
            self.strike(state,"矛",two_handed=True,thrown=True)
