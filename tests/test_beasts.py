import copy
import json
import re
import unittest
from fractions import Fraction
from functools import lru_cache
from unittest.mock import patch

from dm import campaign
from books import library
from dm import player_catalog
from engine import rules as r
from tests.test_build import raise_level
from tests.test_rules import make


@lru_cache
def ranger(level=3,subclass="驯兽师"):
    s=r.initial()
    make(s,"游侠")
    for n in range(2,level+1):
        raise_level(s,**({"subclass":subclass} if n==3 else {"spells":["疗伤术"]} if n==2 else {}))
    return s


def game(level=3,species="狼"):
    s=copy.deepcopy(ranger(level))
    if species:r.apply(s,[{"op":"beast","species":species,"name":"小灰"}])
    return s


def pet(s):return r.actor(s,"hero_beast")


def battle(s,pet_pos=0):
    with patch("engine.checks.dice",return_value=10):
        r.apply(s,[{"op":"spawn","id":"foe","monster":"食人魔"},
                   {"op":"start_combat","actors":["hero","hero_beast","foe"],
                    "positions":{"hero":0,"hero_beast":pet_pos,"foe":5}}])
    while s["combat"]["order"][s["combat"]["index"]]!="hero":r.apply(s,[{"op":"turn"}])


def order(s,cmd,**args):
    return r.apply(s,[{"op":"beast","command":cmd,**args}])


class BeastTests(unittest.TestCase):
    def test_stable_beast_recovers_one_hp_during_party_long_rest(self):
        s=game()
        companion=pet(s)
        companion.update(hp=0,status="stable",hit_dice=0,wakes_at=s["minutes"]+60)
        out=r.apply(s,[{"op":"rest","kind":"long"}])
        self.assertEqual((pet(s)["hp"],pet(s)["status"],pet(s)["hit_dice"]),(1,"alive",0))
        self.assertTrue(any("实际恢复 1 点生命值" in line for line in out))

    def test_eligibility_public_sheet_and_reloading(self):
        s=game()
        c=s["party"]["hero"];p=pet(s)
        self.assertEqual((p["max_hp"],p["hp"],p["ac"],p["skill_bonus"]),(12,12,15,{"察觉":5,"隐匿":6}))
        self.assertEqual((p["attacks"][0]["attack_bonus"],p["attacks"][0]["damage"]),(6,"2d4+4"))
        self.assertIn("狼",library.read(p["ref"])["text"])
        self.assertIn("游侠伴侣",library.read(r.beasts.SOURCE)["text"])
        self.assertEqual(player_catalog.view(c)["beast_companion"]["id"],"hero_beast")
        self.assertEqual(campaign.public_party(s)["hero"]["beast_companion"]["name"],"小灰")
        self.assertEqual(pet(json.loads(json.dumps(s))),p)
        for level,sub,species in [(2,"驯兽师","狼"),(3,"猎人","狼"),(3,"驯兽师","地精"),(3,"驯兽师","棕熊"),(3,"驯兽师","战马"),(3,"驯兽师","鼠群")]:
            with self.subTest(level=level,sub=sub,species=species):
                trial=copy.deepcopy(ranger(level,sub))
                with self.assertRaises(ValueError):r.apply(trial,[{"op":"beast","species":species}])
                self.assertNotIn("beast_companion",trial["party"]["hero"])
        with self.assertRaisesRegex(ValueError,"死亡"):r.apply(s,[{"op":"beast","species":"鹰"}])
        for name in ["黑豹","猎鹰","獒犬"]:
            self.assertEqual(pet(game(species=name))["name"],"小灰")

    def test_short_rest_growth_proficient_skills_and_multiclass(self):
        s=game()
        r.harm(s,"hero_beast",9,[])
        with patch("engine.checks.dice",return_value=2):
            r.apply(s,[{"op":"rest","kind":"short","hit_dice":{"hero_beast":1}}])
        self.assertEqual((pet(s)["hp"],pet(s)["hit_dice"]),(6,1))
        old=copy.deepcopy(s)
        with self.assertRaises(ValueError):r.apply(s,[{"op":"rest","kind":"short","hit_dice":{"hero_beast":2}}])
        self.assertEqual(s,old)
        r.apply(s,[{"op":"rest","kind":"long"}])
        self.assertEqual((pet(s)["hp"],pet(s)["hit_dice"]),(12,2))
        raise_level(s)
        self.assertEqual(pet(s)["max_hp"],16)
        raise_level(s,"战士")
        self.assertEqual((pet(s)["max_hp"],pet(s)["ac"],pet(s)["attacks"][0]["attack_bonus"]),(16,16,7))
        with patch("engine.checks.dice",return_value=10):
            r.apply(s,[{"op":"check","actor":"hero_beast","skill":"隐匿","ability":"dex","dc":15}])
        self.assertEqual(s["rolls"][-1]["total"],17)

    def test_death_replacement_witness_time_and_transaction(self):
        s=game();c=s["party"]["hero"];identity=pet(s)["bond_id"];xp=c["xp"]
        r.harm(s,"hero_beast",45,[],"hero")
        self.assertEqual(pet(s)["status"],"dead");self.assertEqual(c["xp"],xp)
        s["scene_location"]="山间营地"
        r.apply(s,[{"op":"spawn","id":"dog","monster":"獒犬"}])
        r.harm(s,"dog",2,[])
        claim={"op":"beast","target":"dog","name":"旺财","friendly":True}
        for bad in [None,"你听说这只獒犬很温顺。","这只獒犬向你吠叫。"]:
            with self.assertRaises(ValueError):r.apply(s,[{**claim,"quote":bad}],travel_context={"last_scene":bad or ""})
        quote="眼前的獒犬温顺地贴着你的靴子。"
        ctx={"last_scene":quote}
        old=copy.deepcopy(s)
        with self.assertRaises(ValueError):
            r.apply(s,[{**claim,"quote":quote},{"op":"not_real"}],travel_context=ctx)
        self.assertEqual(s,old)
        r.apply(s,[{**claim,"quote":quote}],travel_context=ctx)
        self.assertEqual(s["minutes"]-old["minutes"],480)
        self.assertNotIn("dog",s["enemies"])
        self.assertEqual((pet(s)["hp"],pet(s)["max_hp"],pet(s)["former_id"]),(10,12,"dog"))
        self.assertEqual(s["party"]["hero"]["beast_history"][0]["bond_id"],identity)
        self.assertNotEqual(pet(s)["bond_id"],identity)

    def test_initiative_movement_default_dodge_and_extra_attack(self):
        s=game(5);battle(s);b=s["combat"]
        self.assertEqual(set(b["order"]),{"hero","foe"})
        self.assertEqual(set(b["actors"]),{"hero","foe","hero_beast"})
        self.assertEqual(b["initiative_totals"]["hero_beast"],b["initiative_totals"]["hero"])
        receipts=[row for row in s["rolls"] if " 先攻：" in row["text"]]
        self.assertEqual(len(receipts),2)
        self.assertTrue(any(pet(s)["name"]+"随行，共用此次先攻" in row["text"] for row in receipts))
        self.assertTrue(pet(s)["dodging"])
        self.assertEqual(r.effects.roll_adjustments(s,"foe","hero_beast",True,None,0,False,None,False)[0],-1)
        order(s,"移动",feet=5)
        self.assertEqual((s["combat"]["budgets"]["hero"]["action"],s["combat"]["positions"]["hero_beast"]),(1,5))
        with self.assertRaisesRegex(ValueError,"指挥"):r.apply(s,[{"op":"attack","actor":"hero_beast","target":"foe"}])
        with patch("engine.checks.dice",side_effect=lambda sides:15 if sides==20 else 1):
            order(s,"攻击",target="foe")
            self.assertLess(s["enemies"]["foe"]["hp"],s["enemies"]["foe"]["max_hp"])
            self.assertFalse(pet(s)["dodging"])
            self.assertEqual(s["combat"]["budgets"]["hero"]["attacks"],1)
            r.apply(s,[{"op":"attack","target":"foe"}])
            with self.assertRaises(ValueError):r.apply(s,[{"op":"attack","target":"foe"}])
        with self.assertRaises(ValueError):order(s,"疾走")

    def test_training_help_disengage_dash_two_attacks_and_multiattack(self):
        s=game(6);battle(s)
        with self.assertRaisesRegex(ValueError,"7级"):order(s,"协助",action="bonus",target="foe")
        s=game(7);battle(s);self.assertTrue(pet(s)["magic_weapons"])
        order(s,"协助",action="bonus",ally="hero",target="foe")
        self.assertEqual(s["combat"]["budgets"]["hero"]["action"],1)
        self.assertEqual(r.effects.roll_adjustments(s,"hero","foe",True,None,0,False,None,False)[0],1)
        self.assertEqual(r.effects.roll_adjustments(s,"hero","foe",True,None,0,False,None,False)[0],0)
        for cmd,field in [("疾走","dashed"),("撤离","disengaged")]:
            s=game(7);battle(s);order(s,cmd,action="bonus")
            self.assertTrue(s["combat"]["budgets"]["hero_beast"][field])
            self.assertFalse(s["combat"]["budgets"]["hero_beast"]["action"])
        for level,natural,species,ok in ((10,False,"狼",False),(11,False,"狼",True),(11,True,"狼",False),(11,True,"巨獾",True)):
            s=game(level,species);battle(s);old=copy.deepcopy(s)
            args={"target":"foe","multiattack":True} if natural else {"attacks":[{"target":"foe"},{"target":"foe"}]}
            if not ok:
                with self.assertRaises(ValueError):order(s,"攻击",**args)
                self.assertEqual(s,old)
            else:
                with patch("engine.checks.dice",return_value=2):
                    outcomes=order(s,"攻击",**args)
                self.assertEqual(sum("攻击食人魔" in line and "d20" in line for line in outcomes),2,msg=str(outcomes))

    def test_share_self_healing_range_concentration_and_speech(self):
        for lvl,dist,share,should_heal in [(14,0,None,False),(15,0,None,True),(15,30,True,True),(15,35,None,False)]:
            s=game(lvl);battle(s,dist);c=s["party"]["hero"]
            r.harm(s,"hero",15,[]);r.harm(s,"hero_beast",15,[])
            before_pet=pet(s)["hp"];before_pc=c["hp"];slots=c["slots"][0]
            opts={} if share is None else {"share":share}
            with patch("engine.checks.dice",return_value=2):
                r.apply(s,[{"op":"cast","spell":"疗伤术","target":"hero",**opts}])
            delta=s["party"]["hero"]["hp"]-before_pc
            self.assertGreater(delta,0);self.assertEqual(s["party"]["hero"]["slots"][0],slots-1)
            self.assertEqual(pet(s)["hp"]-before_pet,delta if should_heal else 0)
        s=game(15);battle(s,35);old=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"30尺"):r.apply(s,[{"op":"cast","spell":"疗伤术","target":"hero","share":True}])
        self.assertEqual(s,old)
        s=game(15);raise_level(s,"牧师",subclass="战争领域")
        s["party"]["hero"]["inventory"]["圣徽"]=1
        r.apply(s,[{"op":"cast","spell":"虔诚护盾","target":"hero","item":"圣徽"}])
        self.assertTrue("虔诚护盾" in r.effects.effect_names(pet(s)))
        self.assertEqual(pet(s)["ac"],pet(s)["base_ac"]+2)
        self.assertNotIn("concentration",pet(s))
        s=json.loads(json.dumps(s))
        r.apply(s,[{"op":"end_concentration"}])
        self.assertEqual(pet(s)["ac"],pet(s)["base_ac"])
        self.assertNotIn("虔诚护盾",r.effects.effect_names(pet(s)))
        s=game(14);raise_level(s,spells=["动物交谈"])
        r.apply(s,[{"op":"cast","spell":"动物交谈"}])
        self.assertTrue(r.exploration_magic.active(s,"hero_beast","动物交谈"))
        r.apply(s,[{"op":"advance","minutes":10}])
        self.assertFalse(r.exploration_magic.active(s,"hero_beast","动物交谈"))

    def test_favored_terrain_travel_with_only_the_beast(self):
        s=game();op={"op":"travel","pace":"正常","minutes":10,"terrain":s["party"]["hero"]["choices"]["偏好地形"][0],"road":True,"stealth":True}
        refs=r.rules_travel.references("我和狼在偏好地形以正常步调隐匿赶路。",s)
        ctx={"origin":"林中营地","routes":[]}
        accepted=copy.deepcopy(s)
        r.apply(accepted,[op],refs,travel_context=ctx)
        self.assertTrue(accepted["travel"]["last"]["stealth_attempted"])
        for args in ({"pace":"快速"},{"terrain":"陌生地形"}):
            with self.assertRaisesRegex(ValueError,"隐匿"):r.apply(s,[{**op,**args}],refs,travel_context=ctx)
        make(s,"战士","companion")
        with self.assertRaisesRegex(ValueError,"隐匿"):r.apply(s,[op],refs,travel_context=ctx)

    def test_flight_keen_senses_help_and_pack_tactics(self):
        s=game(species="猎鹰");battle(s)
        order(s,"移动",movement="fly",feet=35)
        self.assertEqual(s["combat"]["positions"]["hero_beast"],35)
        with self.assertRaisesRegex(ValueError,"移动"):order(s,"移动",movement="burrow",feet=5)
        s=game();battle(s)
        for sense,adv in [("嗅觉",1),("视觉",0),("听觉",1)]:
            r.apply(s,[{"op":"check","actor":"hero_beast","skill":"察觉","sense":sense,"ability":"wis","dc":12,"passive":True}])
            self.assertEqual(s["rolls"][-1]["advantage"],adv)
        self.assertEqual(r.effects.roll_adjustments(s,"hero_beast","foe",True,None,0,False,None,False)[0],1)
        s["combat"]["positions"]["hero"]=50
        self.assertEqual(r.effects.roll_adjustments(s,"hero_beast","foe",True,None,0,False,None,False)[0],0)
        pet(s)["conditions"].append("倒地")
        order(s,"起立")
        self.assertNotIn("倒地",pet(s)["conditions"])

    def test_opportunity_resets_and_autonomous_protection(self):
        s=game();battle(s)
        r.apply(s,[{"op":"turn"}]);self.assertEqual(s["combat"]["order"][s["combat"]["index"]],"foe")
        with patch("engine.checks.dice",side_effect=lambda k:16 if k==20 else 1):
            r.apply(s,[{"op":"move","actor":"foe","feet":10}])
        self.assertEqual(s["combat"]["budgets"]["hero_beast"]["reaction"],0)
        self.assertLess(s["enemies"]["foe"]["hp"],s["enemies"]["foe"]["max_hp"])
        r.apply(s,[{"op":"turn"}])
        self.assertIn("hero_beast",s["combat"]["opportunity"])
        with self.assertRaisesRegex(ValueError,"指挥"):r.apply(s,[{"op":"attack","actor":"hero_beast","target":"foe","action":"reaction"}])
        s["combat"]["positions"]["foe"]=5
        r.apply(s,[{"op":"turn"}])
        with patch("engine.checks.dice",side_effect=lambda k:15 if k==20 else 1):
            r.apply(s,[{"op":"attack","actor":"foe","target":"hero"}])
            s["party"]["hero"]["conditions"].append("失能")
            r.apply(s,[{"op":"turn"}])
            with self.assertRaises(ValueError):order(s,"攻击",target="foe")
            prior=s["enemies"]["foe"]["hp"]
            r.apply(s,[{"op":"turn"}])
        self.assertLess(s["enemies"]["foe"]["hp"],prior)

    def test_absent_ranger_and_surprised_beast(self):
        s=game()
        make(s,"战士","companion")
        with patch("engine.checks.dice",return_value=10):
            r.apply(s,[{"op":"spawn","id":"foe","monster":"食人魔"},{"op":"start_combat","actors":["companion","hero_beast","foe"],
                        "positions":{"hero_beast":0,"foe":5,"companion":0}}])
        self.assertNotIn("hero",s["combat"]["actors"])
        while s["combat"]["order"][s["combat"]["index"]]!="foe":r.apply(s,[{"op":"turn"}])
        with patch("engine.checks.dice",side_effect=lambda k:15 if k==20 else 1):
            r.apply(s,[{"op":"attack","actor":"foe","target":"hero_beast"}])
            before=s["enemies"]["foe"]["hp"]
            for _ in range(3):r.apply(s,[{"op":"turn"}])
        self.assertLess(s["enemies"]["foe"]["hp"],before)
        s=game()
        with patch("engine.checks.dice",return_value=10):
            r.apply(s,[{"op":"spawn","id":"foe","monster":"食人魔"},{"op":"start_combat","actors":["hero","foe"],"surprised":["hero_beast"]}])
        with self.assertRaisesRegex(ValueError,"突袭"):order(s,"移动",feet=5)
        r.apply(s,[{"op":"turn"}]);self.assertNotIn("hero_beast",s["combat"].get("surprised",[]))

    def test_magical_attack_only_at_seven_and_no_separate_xp_share(self):
        for level in (6,7):
            s=game(level)
            with patch("engine.checks.dice",return_value=10):
                r.apply(s,[{"op":"spawn","id":"foe","monster":"狼人"},{"op":"start_combat","actors":["hero","foe"]}])
            while s["combat"]["order"][s["combat"]["index"]]!="hero":r.apply(s,[{"op":"turn"}])
            before=s["enemies"]["foe"]["hp"]
            with patch("engine.checks.dice",side_effect=lambda k:16 if k==20 else 1):order(s,"攻击",target="foe")
            self.assertEqual(s["enemies"]["foe"]["hp"]<before,level==7)
        s=game();battle(s)
        xp=s["party"]["hero"]["xp"];reward=s["enemies"]["foe"]["xp"]
        s["enemies"]["foe"]["hp"]=1
        with patch("engine.checks.dice",side_effect=lambda k:15 if k==20 else 1):order(s,"攻击",target="foe")
        self.assertEqual(s["party"]["hero"]["xp"]-xp,reward)
        self.assertEqual(pet(s)["xp"],0)

    def test_source_catalogue_all_eligible_beasts_bind(self):
        raw=next(library.BOOKS.glob(library.PATTERNS["monster"])).read_text(encoding="utf-8-sig")
        names=set()
        for block in re.split(r"(?=^>## [^#])",raw,flags=re.M):
            heading=re.match(r">## ([^\n]+)",block)
            header=re.search(r"^>\*(?:微型|小型|中型)\s*野兽\s*[,，]",block,re.M)
            cr=re.search(r"\*\*CR\*\*\s*(\d+(?:/\d+)?)\b",block)
            if not(heading and header and cr and Fraction(cr[1])<=Fraction(1,4)):continue
            name=heading[1].strip();names.add(name)
            with self.subTest(name=name):
                s=game(species=name)
                self.assertIn(heading[0],library.read(pet(s)["ref"])["text"])
                self.assertEqual(pet(s)["ac"],int(re.search(r"\*\*护甲等级\*\*\s*(\d+)",block)[1])+2)
        self.assertEqual(len(names),43)
        with self.assertRaisesRegex(ValueError,"实际遇见"):game(species="斯纳尔")
        s=game(species=None);quote="斯纳尔温顺地趴在你脚边。"
        spawn={"op":"spawn","id":"snarl","monster":"斯纳尔"}
        bond={"op":"beast","species":"狼","target":"snarl","quote":quote}
        with self.assertRaisesRegex(ValueError,"先前已在场"):
            r.apply(s,[spawn,bond],travel_context={"last_scene":quote})
        r.apply(s,[spawn]);r.apply(s,[bond],travel_context={"last_scene":quote})
        self.assertEqual((pet(s)["species"],pet(s)["max_hp"]),("斯纳尔",18))

    def test_source_checked_chat_plan_on_temporary_state(self):
        s=game(species=None);ref=library.read(r.beasts.SOURCE)
        quote="第 3 级时，你获得一个野兽伴侣陪你一起冒险"
        ctx={"输入":"我想选一只狼作我的游侠伴侣，叫小灰。","当前地点":"营地","近期对话":[],"先查书":True,
             "资料摘录":[ref],"权威角色与战局":s}
        op={"op":"feature","name":"游侠伴侣","mode":"bond","species":"狼","pet_name":"小灰"}
        plan={"ops":[op],"evidence":[{"id":ref["id"],"quote":quote}]}
        with patch("dm.planning.plan_ops",side_effect=lambda *a:copy.deepcopy(plan)),patch("dm.deepseek.ask",side_effect=AssertionError("本地可结算")):
            chosen,after,public,_=campaign.apply_plan(ctx,s,[ref])
        self.assertEqual(chosen["verified"][0]["id"],r.beasts.SOURCE)
        self.assertEqual(pet(after)["name"],"小灰")
        self.assertTrue(any("建立联结" in line for line in public))
        self.assertNotIn("beast_companion",s["party"]["hero"])
