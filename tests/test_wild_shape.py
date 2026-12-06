import copy
import json
import unittest
from functools import lru_cache
from unittest.mock import patch

from dm import campaign
from engine import rules as r
from tests.test_rules import make
from tests.test_build import raise_level
from tests.test_forms import wizard


@lru_cache
def druid(level,moon):
    s=r.initial();make(s,"德鲁伊",spells=["神导术","荆棘之鞭","疗伤术"])
    for n in range(2,level+1):
        raise_level(s,**({"subclass":"月亮结社" if moon else "大地结社"} if n==2 else {}))
    return s


def game(level=2,moon=False):return copy.deepcopy(druid(level,moon))


def shape(s,name,**kwargs):
    r.apply(s,[{"op":"spawn","id":"sighted","monster":name}])
    return r.apply(s,[{"op":"wild_shape","target":"sighted",**kwargs}])


def take(s,mode,**kwargs):return r.apply(s,[{"op":"wild_shape","mode":mode,**kwargs}])


class WildTests(unittest.TestCase):
    def test_wolf_skill_totals_match_sheet_chat_and_rolls_for_both_transformations(self):
        from dm import handbook_service as handbook
        from tests.test_forms import morph
        for wild in (True,False):
            s=game() if wild else wizard()
            c=s["party"]["hero"]
            c["skills"]=list(dict.fromkeys([*c["skills"],"隐匿"]))
            c["expertise"]=["隐匿"]
            original=campaign.public_party(s)["hero"]["base_skill_modifiers"]
            if wild:shape(s,"狼")
            else:morph(s)
            s=json.loads(json.dumps(s))
            sheet=campaign.public_party(s)["hero"]["base_skill_modifiers"]
            c=s["party"]["hero"]
            self.assertEqual("隐匿" in c["expertise"],wild)
            from books.catalog import ABILITY_NAMES
            for ability,label in ABILITY_NAMES.items():
                reply=handbook.sheet_answer(f"我现在的{label}调整值是多少？",s)
                score=c["abilities"][ability]
                self.assertIn(f"{label}为 {score}，调整值为 {(score-10)//2:+d}",reply)
                with self.subTest(wild=wild,save=label),patch("engine.checks.dice",return_value=10):
                    reply=handbook.sheet_answer(f"我的{label}豁免加值是多少？",s)
                    r.apply(s,[dict(op="check",ability=ability,save=True,dc=10)])
                    self.assertEqual(campaign.public_party(s)["hero"]["base_save_modifiers"][ability],s["rolls"][-1]["total"]-10)
                    self.assertIn(f"为 {s['rolls'][-1]['total']-10:+d}（",reply)
            for skill,ability in r.SKILL.items():
                with self.subTest(wild=wild,skill=skill),patch("engine.checks.dice",return_value=10):
                    reply,refs=handbook.sheet_answer_with_evidence(f"我的{skill}检定加值是多少？",s)
                    if skill=="隐匿":
                        self.assertIn("狼的隐匿为 +4 [1]",reply)
                        self.assertIn("隐匿 +4",refs[0]["quote"])
                        self.assertEqual(refs[0]["id"],r.forms.active(c)["ref"])
                        if wild:self.assertIn("荒野形态保留",reply)
                    r.apply(s,[dict(op="check",skill=skill,ability=ability,dc=10)])
                    self.assertEqual(sheet[skill],s["rolls"][-1]["total"]-10)
                    self.assertIn(f"为 {sheet[skill]:+d}（",reply)
            if wild:take(s,"revert")
            else:r.apply(s,[dict(op="end_concentration")])
            self.assertEqual(campaign.public_party(s)["hero"]["base_skill_modifiers"],original)

    def test_elemental_form_attacks_matching_ward_with_disadvantage(self):
        s=game(10,True)
        make(s,"牧师",role="companion",name="明灯",spells=["防护善恶"])
        cleric=r.actor(s,"companion")
        cleric["inventory"]["圣水"]=1
        r.build.equip_hands(cleric,{"main":"圣水","off":""})
        r.apply(s,[{"op":"cast","spell":"防护善恶","actor":"companion","target":"companion",
                    "ward_type":"元素生物","item":"圣水"}])
        take(s,"assume",form="土元素")
        def attack(faces):
            with patch("engine.checks.dice",side_effect=faces):
                _,face=r.d20(s,[],"攻击受护者",0,12,attack=True,actor_key="hero",target_key="companion")
            self.assertEqual(s["rolls"][-1]["faces"],faces)
            return face
        self.assertEqual(attack([17,4]),4)
        take(s,"revert")
        self.assertEqual(attack([17]),17)

    def test_worn_pearl_requires_spoken_command_in_wolf_form(self):
        from books import library
        state=game()
        item="法力再生珍珠"
        sid="dmg:r138-1339"
        card=state["party"]["hero"]
        card["inventory"][item]=1
        r.apply(state,[dict(op="attune",item=item,source=sid)],[library.read(sid)])
        r.apply(state,[dict(op="wear_magic",item=item,source=sid,worn=True)],[library.read(sid)])
        state["party"]["hero"]["slots"][0]-=1
        shape(state,"狼",gear={item:"wear"},fit={item:"珍珠系在颈带上，尺寸适合狼颈"})
        before=copy.deepcopy(state)
        with self.assertRaisesRegex(ValueError,"不能说话"):
            r.apply(state,[dict(op="pearl_of_power",item=item,source=sid,rank=1)],[library.read(sid)])
        self.assertEqual(before,state)

    def test_seen_before_cr_and_movement_progression(self):
        s=game()
        with self.assertRaisesRegex(ValueError,"亲眼"):take(s,"assume",form="狼")
        snapshot=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"先前"):
            r.apply(s,[{"op":"spawn","id":"w","monster":"狼"},{"op":"wild_shape","target":"w"}])
        self.assertEqual(s,snapshot)
        with self.assertRaisesRegex(ValueError,"亲眼"):take(s,"assume",form="狼",quote="你亲眼看见一只狼。")
        q="你亲眼看见一只狼从石后走出来。"
        r.apply(s,[{"op":"wild_shape","mode":"observe","form":"狼","quote":q}],travel_context={"last_scene":q})
        take(s,"assume",form="Wolf")
        self.assertIn("狼",s["party"]["hero"]["observed_beasts"])
        for level,moon,name,ok in [(2,False,"棕熊",False),(2,True,"棕熊",True),(2,True,"鳄鱼",False),
                                  (4,False,"鳄鱼",True),(4,True,"巨鹰",False),(8,False,"巨鹰",True),
                                  (6,True,"北极熊",True),(6,False,"北极熊",False),(10,True,"巨猿",False)]:
            with self.subTest(level=level,moon=moon,beast=name):
                s=game(level,moon)
                if ok:
                    shape(s,name);self.assertEqual(r.forms.active(s["party"]["hero"])["name"],name)
                else:
                    with self.assertRaises(ValueError):shape(s,name)
                    self.assertEqual(s["party"]["hero"]["resources"]["荒野形态"]["remaining"],2)

    def test_stats_senses_gear_hp_dice_and_reversion_from_saved_game(self):
        s=game();c=s["party"]["hero"];old=copy.deepcopy(c);c["darkvision"]=60;c["hp"]=7
        c["skills"].append("隐匿");c["expertise"]=["隐匿"]
        c["inventory"]["防御戒指"]=1;c["worn_magic"]={"防御戒指":{"AC":1,"save":1,"requires_attunement":True}}
        c["attuned"]=["防御戒指"];r.recalc_ac(c)
        shape(s,"狼",gear={"火把":"drop","防御戒指":"wear"},fit={"防御戒指":"尺寸适配兽足，作为魔法饰品佩戴"})
        c=s["party"]["hero"];p=r.forms.active(c)
        self.assertEqual([c["abilities"][k] for k in ("int","wis","cha")],[old["abilities"][k] for k in ("int","wis","cha")])
        self.assertEqual((c["hp"],c["ac"],c["darkvision"],c["hit_die"],c["hit_dice"]),(11,14,0,8,2))
        self.assertEqual(c["inventory"],{"防御戒指":1});self.assertGreaterEqual(p["skill_bonus"]["隐匿"],6)
        self.assertEqual(s["ground_items"][0]["quantity"],old["inventory"]["火把"])
        self.assertEqual(c["class_levels"],old["class_levels"])
        self.assertEqual(campaign.public_party(s)["hero"]["form"]["kind"],"荒野形态")
        s=json.loads(json.dumps(s));r.harm(s,"hero",13,[])
        c=s["party"]["hero"]
        self.assertEqual((c["hp"],c["status"],c["darkvision"]),(5,"alive",60));self.assertNotIn("火把",c["inventory"])
        self.assertEqual(c["inventory"]["防御戒指"],1);self.assertEqual(c["armor"],old["armor"])
        self.assertEqual(c["resources"]["荒野形态"]["remaining"],1)

    def test_duration_renewal_and_short_rest_resources(self):
        s=game();shape(s,"狼");r.harm(s,"hero",3,[])
        take(s,"renew")
        self.assertEqual(s["party"]["hero"]["resources"]["荒野形态"]["remaining"],1)
        r.apply(s,[{"op":"advance","minutes":60}]);c=s["party"]["hero"]
        self.assertEqual(c["hp"],8);self.assertEqual(c["resources"]["荒野形态"]["remaining"],0)
        r.apply(s,[{"op":"advance","minutes":60}]);self.assertFalse(r.forms.active(s["party"]["hero"]))
        with self.assertRaisesRegex(ValueError,"次数不足"):take(s,"assume",form="狼")
        r.apply(s,[{"op":"rest","kind":"short"}]);self.assertEqual(s["party"]["hero"]["resources"]["荒野形态"]["remaining"],2)
        take(s,"assume",form="狼");take(s,"revert");self.assertEqual(s["party"]["hero"]["resources"]["荒野形态"]["remaining"],1)

    def test_concentration_and_unconsciousness(self):
        s=game()
        r.apply(s,[{"op":"equip","main":"","off":"","shield":False},{"op":"cast","spell":"神导术","target":"hero"}])
        shape(s,"狼");c=s["party"]["hero"];self.assertEqual(c["concentration"],"神导术")
        r.apply(s,[{"op":"end_concentration"}]);self.assertTrue(r.forms.wild(s["party"]["hero"]))
        src={"id":"phb:p292","kind":"phb","title":"PHB292"}
        r.apply(s,[{"op":"ruling","kind":"condition","name":"昏迷","source":src["id"],"reason":"因有来源的睡眠效应陷入昏迷"}],[src])
        self.assertFalse(r.forms.active(s["party"]["hero"]))

    def test_moon_bonus_action_healing_and_primal_strike(self):
        for moon in (False,True):
            s=game(6,moon)
            r.apply(s,[{"op":"spawn","id":"w","monster":"狼"},{"op":"spawn","id":"foe","monster":"狼人"}])
            with patch("engine.checks.dice",side_effect=[20,4,2]):
                r.apply(s,[{"op":"start_combat","actors":["hero","w","foe"]}])
            op={"op":"wild_shape","form":"狼","action":"bonus"}
            if not moon:
                with self.assertRaisesRegex(ValueError,"月亮结社"):r.apply(s,[op])
                r.apply(s,[{**op,"action":"action"}])
            else:
                r.apply(s,[op]);self.assertEqual(s["combat"]["budgets"]["hero"]["action"],1)
            # Available attack action both times; natural attack is from the same published wolf block.
            s["combat"]["budgets"]["hero"]["action"]=1
            before=s["enemies"]["foe"]["hp"]
            with patch("engine.checks.dice",side_effect=lambda n:min(n,16)):
                r.apply(s,[{"op":"attack","target":"foe","weapon":"啃咬"}])
            self.assertEqual(s["enemies"]["foe"]["hp"]<before,moon)
            if moon:
                r.harm(s,"hero",4,[]);before=s["party"]["hero"]["slots"][0]
                s["combat"]["budgets"]["hero"]["bonus"]=1
                with patch("engine.checks.dice",return_value=3):take(s,"heal",rank=1)
                self.assertEqual(s["party"]["hero"]["hp"],10)
                r.apply(s,[{"op":"end_combat"}]);take(s,"revert")
                self.assertEqual(s["party"]["hero"]["slots"][0],before-1)

    def test_four_elemental_forms_and_at_will_alter_self(self):
        for name in ("气元素","土元素","火元素","水元素"):
            s=game(10,True);take(s,"assume",form=name);c=s["party"]["hero"]
            self.assertEqual(c["resources"]["荒野形态"]["remaining"],0)
            self.assertEqual(r.forms.active(c)["type"],"元素")
            self.assertEqual(c["abilities"]["wis"],game(10,True)["party"]["hero"]["abilities"]["wis"])
            with self.assertRaises(ValueError):r.forms.profile(name)
        for lv,moon in ((9,True),(10,False)):
            with self.assertRaises(ValueError):take(game(lv,moon),"assume",form="气元素")
        s=game(14,True);c=s["party"]["hero"]
        self.assertEqual(c["gift_spells"]["变身术"]["source"],"千面相");slots=c["slots"][:]
        r.apply(s,[{"op":"equip","main":"","off":"","shield":False},{"op":"cast","spell":"变身术","innate":True}])
        self.assertEqual(s["party"]["hero"]["slots"],slots)

    def test_beast_spells_and_archdruid_costly_materials(self):
        for lv in (17,18,20):
            s=game(lv,True);shape(s,"狼")
            if lv<18:
                with self.assertRaisesRegex(ValueError,"18级"):r.apply(s,[{"op":"cast","spell":"神导术","target":"hero"}])
            else:
                r.apply(s,[{"op":"cast","spell":"神导术","target":"hero"}])
                self.assertEqual(s["party"]["hero"]["concentration"],"神导术")
            op={"op":"cast","spell":"荆棘之鞭","target":"sighted"}
            if lv<20:
                with self.assertRaises(ValueError):r.apply(s,[op])
            else:
                r.apply(s,[op])
                for _ in range(3):take(s,"revert");take(s,"assume",form="狼")
                self.assertEqual(s["party"]["hero"]["resources"]["荒野形态"]["remaining"],2)
            with self.assertRaises(ValueError):r.check_spell_components(s["party"]["hero"],"德鲁伊",{"components":"V、S、M（价值100 gp的珍珠）"},"100gp珍珠")

    def test_polymorph_layer_covers_druid_then_restores_or_expires(self):
        s=game(2,True);other=wizard()["party"]["hero"];other.update(id="wiz",name="法师队友");s["party"]["companion"]=other
        shape(s,"狼")
        r.harm(s,"hero",3,[])
        op={"op":"cast","actor":"companion","target":"hero","spell":"变形术","form":"猫"}
        r.apply(s,[op]);self.assertFalse(r.forms.wild(s["party"]["hero"]))
        with self.assertRaises(ValueError):take(s,"assume",form="狼")
        s=json.loads(json.dumps(s))
        r.apply(s,[{"op":"end_concentration","actor":"companion"}])
        c=s["party"]["hero"];self.assertTrue(r.forms.wild(c));self.assertEqual(c["hp"],8)
        take(s,"revert");self.assertEqual(s["party"]["hero"]["resources"]["荒野形态"]["remaining"],1)
        s=game(2,True);s["party"]["companion"]=copy.deepcopy(other);shape(s,"狼")
        r.apply(s,[{"op":"advance","minutes":10},op,{"op":"advance","minutes":51}])
        self.assertEqual(r.forms.active(s["party"]["hero"])["name"],"猫")
        r.apply(s,[{"op":"end_concentration","actor":"companion"}])
        self.assertFalse(r.forms.active(s["party"]["hero"]))
