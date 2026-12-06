import copy
import json
import unittest
from unittest.mock import patch

from books import library
from engine import rules as r
from dm import weapon_bond_chat
from tests.test_rules import make
from tests.test_build import raise_level


def knights(companion=False,level=3,spells=None):
    s=r.initial();s["scene_location"]="石桥";s["scene_positions"]={"石桥":{"hero":0,"companion":4}}
    for key in (["hero","companion"] if companion else ["hero"]):
        make(s,"战士",key,name={"hero":"望川","companion":"楚栖"}[key])
        s["party"][key]["xp"]=355000
        for n in range(2,level+1):
            op={"op":"level","actor":key}
            if n==3:op.update(subclass="奥法骑士",**(spells or {}))
            if n in (4,6,8,12,14,16,19):op["asi"]=["int","wis"]
            r.apply(s,[op])
    return s


def op(s,mode,name="长剑",**fields):
    return r.apply(s,[{"op":"weapon_bond","mode":mode,"item":name,**fields}])


def unchanged(test,s,fn):
    before=copy.deepcopy(s)
    with test.assertRaises(ValueError):fn()
    test.assertEqual(s,before)


class WeaponBondTests(unittest.TestCase):
    def test_ground_and_original_two_people_share_exactly_one_weapon(self):
        s=knights(True);op(s,"bind");op(s,"place")
        ident=s["party"]["hero"]["weapon_bonds"][0]["id"]
        op(s,"bind",actor="companion",ground=True)
        self.assertEqual(s["party"]["companion"]["weapon_bonds"][0]["id"],ident)
        s=json.loads(json.dumps(s))
        r.apply(s,[{"op":"equip","actor":"companion","main":""}])
        op(s,"recall",actor="companion");self.assertFalse(s["ground_items"])
        self.assertEqual(s["party"]["companion"]["inventory"]["长剑"],2)
        op(s,"recall")
        self.assertEqual([s["party"][k]["inventory"]["长剑"] for k in ("hero","companion")],[1,1])
        self.assertEqual(s["party"]["companion"]["hands"]["main"],"")
        self.assertEqual(s["bond_weapons"][ident]["holder"],s["party"]["hero"]["id"])
        self.assertEqual(len(s["bond_weapons"]),1)

    def test_short_rest_and_replacement_are_atomic_and_timed_once(self):
        s=knights();c=s["party"]["hero"];c["resources"]["回气"]["remaining"]=0
        op(s,"bind",short_rest=True);self.assertEqual(s["minutes"],60)
        self.assertEqual(s["party"]["hero"]["resources"]["回气"]["remaining"],1)
        op(s,"bind","轻弩");self.assertEqual(s["minutes"],120)
        for name in ("不存在的剑","盾牌"):unchanged(self,s,lambda:op(s,"bind",name))
        r.apply(s,[{"op":"item","item":"匕首","quantity":1,"reason":"由练习场管理员发放"}])
        unchanged(self,s,lambda:op(s,"bind","匕首"));unchanged(self,s,lambda:op(s,"bind","匕首",replace="长弓"))
        op(s,"bind","匕首",replace="轻弩")
        self.assertEqual([a["item"] for a in s["party"]["hero"]["weapon_bonds"]],["长剑","匕首"])
        self.assertEqual(s["minutes"],180)
        unchanged(self,s,lambda:r.apply(s,[{"op":"weapon_bond","mode":"bind","item":"轻弩","replace":"匕首"},{"op":"advance","minutes":60}]))

    def test_disarm_protection_and_incapacitated_drop_survives_pickup(self):
        s=knights(True);op(s,"bind")
        s["combat"]["positions"]={"hero":0,"companion":4}
        out=[];r.maneuvers.disarm(s,"hero","长剑",out)
        self.assertIn("仍握在手中",out[-1]);self.assertFalse(s.get("ground_items"))
        s["party"]["hero"]["conditions"]=["失能"]
        r.maneuvers.disarm(s,"hero","长剑",out)
        self.assertEqual(s["ground_items"][0]["bond_ids"],[s["party"]["hero"]["weapon_bonds"][0]["id"]])
        unchanged(self,s,lambda:op(s,"recall"))
        r.apply(s,[{"op":"pickup","actor":"companion","item":"长剑"}])
        s["party"]["hero"]["conditions"]=[];op(s,"recall")
        self.assertEqual(s["party"]["companion"]["inventory"]["长剑"],1)
        r.harm(s,"hero",1000,[])
        self.assertEqual(s["ground_items"][0]["bond_ids"],[s["party"]["hero"]["weapon_bonds"][0]["id"]])

    def test_ritual_requires_contact_until_completion_and_reloads(self):
        s=knights(True);s["scene_positions"]["石桥"]["companion"]=6
        unchanged(self,s,lambda:op(s,"bind",holder="companion"));s["scene_positions"]["石桥"]["companion"]=5
        op(s,"begin",holder="companion");r.apply(s,[{"op":"advance","minutes":59}])
        unchanged(self,s,lambda:op(s,"finish"))
        s["scene_positions"]["石桥"]["companion"]=8;r.apply(s,[{"op":"advance","minutes":1}])
        self.assertNotIn("bond_ritual",s["party"]["hero"])
        s["scene_positions"]["石桥"]["companion"]=3;op(s,"begin",holder="companion")
        r.apply(s,[{"op":"rest","kind":"short"}]);s=json.loads(json.dumps(s));op(s,"finish")
        self.assertEqual(s["minutes"],120)
        self.assertEqual(s["party"]["hero"]["weapon_bonds"][0]["source"],r.weapon_bond.REF)

    def test_no_cross_plane_no_free_bonus_action_and_no_imaginary_duplicate(self):
        s=knights(True);op(s,"bind");op(s,"place");s["scene_location"]="星门"
        for p in ({},{"石桥":"物质位面","星门":"星界"}):
            s["location_planes"]=p;unchanged(self,s,lambda:op(s,"recall"))
        s["location_planes"]={"石桥":"物质位面","星门":"物质位面"}
        r.apply(s,[{"op":"spawn","id":"foe","monster":"地精","name":"练习对手"}])
        with patch("engine.checks.dice",side_effect=[20,1]):r.apply(s,[{"op":"start_combat","actors":["hero","foe"],"positions":{"hero":0,"foe":5}}])
        op(s,"recall");self.assertEqual(s["combat"]["budgets"]["hero"]["bonus"],0)
        self.assertEqual(s["party"]["hero"]["hands"]["main"],"长剑");op(s,"place")
        unchanged(self,s,lambda:op(s,"recall"))
        self.assertEqual(sum(g["quantity"] for g in s["ground_items"]),1)

    def test_reject_non_knight_full_hands_unverified_source_and_empty_feature(self):
        s=knights(level=2);unchanged(self,s,lambda:op(s,"bind"));s=knights()
        unchanged(self,s,lambda:r.apply(s,[{"op":"feature","name":"武器联结","page":75}]))
        op(s,"bind");op(s,"place")
        r.apply(s,[{"op":"equip","main":"轻弩"}])
        unchanged(self,s,lambda:op(s,"recall"))
        unchanged(self,s,lambda:op(s,"bind","星光剑",ground=True))
        ck=weapon_bond_chat.checkpoint("我联结了哪些武器？",s,{"location":"石桥"})
        self.assertIn("长剑",ck["fixed_reply"]);self.assertEqual(ck["evidence"][0]["id"],r.weapon_bond.REF)
        self.assertIsNone(weapon_bond_chat.checkpoint("我把长剑召回，然后用它向同伴致意。",s,{"location":"石桥"}))

    def test_actual_disarming_strike_spends_die_and_deals_damage_but_knight_keeps_weapon(self):
        from tests.test_maneuvers import rolls
        s=r.initial();s["scene_location"]="练习场"
        make(s,"战士",race="变体人类",feat="战技专家",feat_choices={"maneuvers":["缴械攻击","精准攻击"]})
        make(s,"战士","companion",name="护剑人");s["party"]["companion"]["xp"]=900
        r.apply(s,[{"op":"level","actor":"companion"},{"op":"level","actor":"companion","subclass":"奥法骑士"}])
        op(s,"bind",actor="companion")
        r.apply(s,[{"op":"spawn","id":"foe","monster":"地精","name":"陪练"}])
        with rolls(20,1,2):r.apply(s,[{"op":"start_combat","actors":["hero","foe","companion"],"positions":{"hero":0,"foe":5,"companion":3}}])
        prior=s["party"]["companion"]["hp"]
        with rolls(19,1):result=r.apply(s,[{"op":"attack","target":"companion","weapon":"长剑","maneuver":"缴械攻击","item":"长剑"}])
        self.assertIn("仍握在手中","".join(result))
        self.assertFalse(s["rolls"][-1]["success"]);self.assertLess(s["party"]["companion"]["hp"],prior)
        self.assertEqual(s["party"]["companion"]["hands"]["main"],"长剑")
        self.assertEqual(s["party"]["hero"]["resources"][r.precision.FEAT_POOL]["remaining"],0)

    def test_plane_proof_from_prior_scene_excludes_player_claims(self):
        s=knights();op(s,"bind");op(s,"place");s["scene_location"]="星门";w={"location":"星门"}
        q="我召回联结的长剑。";before=copy.deepcopy(s)
        for recent in ([{"role":"user","scene_place":"星门","text":"星门、石桥都在物质位面。"}],
                       [{"role":"assistant","scene_place":"星门","text":"据说石桥位于物质位面。星门位于物质位面。"}]):
            ck=weapon_bond_chat.checkpoint(q,s,w,recent)
            self.assertIn("同一位面",ck["fixed_reply"]);self.assertEqual(s,before)
        ck=weapon_bond_chat.checkpoint(q,s,w,[{"role":"assistant","scene_place":"星门","text":"石桥位于物质位面。星门位于物质位面。"}])
        self.assertIn("召回",ck["outcomes"][-1]);self.assertEqual(s["party"]["hero"]["inventory"]["长剑"],1)

    def test_travel_with_weapon_and_ordinary_initiative_do_not_break_ritual_or_skip_turns(self):
        from tests.test_maneuvers import rolls
        s=knights();op(s,"begin");r.apply(s,[{"op":"advance","minutes":59}])
        s["scene_location"]="桥头"
        r.apply(s,[{"op":"spawn","id":"foe","monster":"地精","name":"沿路值守"}])
        with rolls(20,1):r.apply(s,[{"op":"start_combat","actors":["hero","foe"],"positions":{"hero":0,"foe":5}}])
        unchanged(self,s,lambda:r.apply(s,[{"op":"advance","minutes":1}]))
        unchanged(self,s,lambda:op(s,"finish"))
        for _ in range(20):r.apply(s,[{"op":"turn"}])
        self.assertEqual(s["minutes"],60);op(s,"finish")
        self.assertEqual(len(s["party"]["hero"]["weapon_bonds"]),1)

    def test_public_sheet_exposes_only_knights_own_bonds_and_open_school_choices(self):
        from dm import campaign
        s=knights(True);op(s,"bind");rows=campaign.public_party(s)
        self.assertEqual(rows["hero"]["weapon_bonds"],s["party"]["hero"]["weapon_bonds"])
        self.assertNotIn("bond_weapons",rows["hero"]);self.assertNotIn("weapon_bonds",rows["companion"])
        self.assertEqual(rows["hero"]["knight_spell_origins"],s["party"]["hero"]["knight_spell_origins"])


class EldritchSpellsTests(unittest.TestCase):
    def pick(self):
        return knights(spells={"spells":["护盾术","燃烧之手","魔法飞弹"],"open_spell":"魔法飞弹"})

    def test_open_slot_attaches_to_the_actual_spell_not_global_number(self):
        s=self.pick()
        bad=lambda:raise_level(s,replace_spell={"from":"护盾术","to":"睡眠术"})
        unchanged(self,s,bad)
        raise_level(s,replace_spell={"from":"魔法飞弹","to":"睡眠术"},learn_spell="警报术")
        self.assertEqual(s["party"]["hero"]["knight_spell_origins"]["睡眠术"],{"slot_level":3,"learned_at":4,"open":True})
        self.assertIn("警报术",s["party"]["hero"]["spellbooks"]["战士"]["spells"])
        raise_level(s,replace_spell={"from":"睡眠术","to":"魅惑人类"})
        self.assertEqual(s["party"]["hero"]["knight_spell_origins"]["魅惑人类"]["slot_level"],3)

    def test_initial_caps_level_by_class_cantrips_replacement_and_rank(self):
        s=knights(level=2);unchanged(self,s,lambda:raise_level(s,subclass="奥法骑士",spells=["睡眠术","魅惑人类","护盾术"]))
        s=self.pick();old=s["party"]["hero"]["spells"]
        tricks=[v for v in old if r.tables()[0]["法师"][v]==0]
        unchanged(self,s,lambda:raise_level(s,spells=tricks+["护盾术","警报术","雷鸣波","燃烧之手"],replace_spell={"from":"魔法飞弹","to":"蛛网术"}))
        unchanged(self,s,lambda:raise_level(s,spells=tricks+["护盾术","警报术","雷鸣波","繁彩球"]))
        unchanged(self,s,lambda:raise_level(s,replace_spell={"from":tricks[0],"to":"光亮术"}))
        unchanged(self,s,lambda:raise_level(s,learn_spell="蛛网术"))

    def test_eighth_fourteenth_twentieth_free_choice_and_existing_spells_preserved(self):
        s=self.pick()
        for n in range(4,21):
            new={8:"蛛网术",14:"加速术",20:"变形术"}.get(n)
            old=set(s["party"]["hero"]["spells"])
            raise_level(s,**({"learn_spell":new} if new else {}))
            c=s["party"]["hero"];self.assertTrue(old<=set(c["spells"]))
            if new:self.assertEqual(c["knight_spell_origins"][new]["slot_level"],n);self.assertTrue(c["knight_spell_origins"][new]["open"])
            self.assertEqual(sum(v["open"] for v in c["knight_spell_origins"].values()),sum(n>=i for i in (3,8,14,20)))
            self.assertEqual(sum(r.tables()[0]["法师"][v]==0 for v in c["spellbooks"]["战士"]["spells"]),2+int(n>=10))
        self.assertIn("防护系",library.read("phb:r75-0")["text"])

    def test_legacy_sheet_recovers_only_provable_open_slot_and_multiclass_cannot_swap(self):
        s=knights(spells={"spells":["护盾术","燃烧之手","睡眠术"]})
        s["party"]["hero"].pop("knight_spell_origins")
        unchanged(self,s,lambda:raise_level(s,replace_spell={"from":"护盾术","to":"魅惑人类"}))
        raise_level(s,replace_spell={"from":"睡眠术","to":"魅惑人类"},learn_spell="警报术")
        saved=s["party"]["hero"]["knight_spell_origins"]["魅惑人类"]
        self.assertIsNone(saved["slot_level"]);self.assertTrue(saved["open"])
        s["party"]["hero"]["abilities"]["int"]=14
        unchanged(self,s,lambda:raise_level(s,"法师",replace_spell={"from":"魅惑人类","to":"睡眠术"}))
