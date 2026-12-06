import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import director
from books import library
from engine import rules as r
from engine import rules_hex as hx
from dm import spell_case

PLACE="演练场"

def create(s,role,job):
    r.apply(s,[{"op":"create","actor":role,"name":{"hero":"菀","companion":"竹"}[role],"race":"人类","class":job,"background":"智者"}])

def level(s,role,count,last=None):
    for n in range(count):
        s["party"][role]["xp"]=355000
        r.apply(s,[{"op":"level","actor":role,"asi":["int","wis"],**((last or {}) if n==count-1 else {})}])

def game(companion=None,enemies=None):
    s=r.initial();create(s,"hero","邪术师")
    if companion:create(s,"companion",companion)
    s["scene_location"]=PLACE
    s["scene_positions"]={PLACE:{"hero":0,"companion":0,"foe":5,"other":15}}
    for key,species in (enemies or {"foe":"食人魔","other":"地精"}).items():r.apply(s,[{"op":"spawn","id":key,"monster":species}])
    return s

def curse(s,target="foe",ability="wis",actor="hero",**kw):
    return r.apply(s,[{"op":"cast","spell":hx.NAME,"actor":actor,"target":target,"ability":ability,**kw}])

def blast(s,target="foe",actor="hero",**kw):
    return r.apply(s,[{"op":"cast","spell":"魔能爆","actor":actor,"target":target,**kw}])

def transfer(s,target="other",actor="hero",**kw):
    return r.apply(s,[{"op":"hex_transfer","actor":actor,"target":target,**kw}])

def rolls(s,mark,needle):
    return [x for x in s["rolls"][mark:] if needle in x["text"]]


class HexTests(unittest.TestCase):
    def test_spell_resistance_distinguishes_hex_from_nonspell_necrotic_hit(self):
        state=game("法师")
        curse(state,target="companion")
        target=r.actor(state,"companion")
        target.setdefault("subclass_features",{})["法师"]=["法术抗性"]
        target.update(hp=30,max_hp=30)
        for spell,typed_resistance,expected in ((False,False,6),(True,False,4),(False,True,4)):
            with self.subTest(spell=spell,typed_resistance=typed_resistance):
                if typed_resistance:target["resistances"].append("死灵")
                before=target["hp"]
                with patch("engine.checks.dice",return_value=3):
                    r.harm(state,"companion",5,[],"hero",damage_type="黯蚀",attack_hit=True,spell=spell)
                self.assertEqual(before-target["hp"],expected)

    def test_source_action_contract_slot_and_ordinary_check_only(self):
        s=game()
        self.assertTrue(spell_case.has_resolver(hx.NAME));self.assertFalse(spell_case.has_resolver(hx.REMOVE))
        self.assertIn("1d6",library.read(hx.REF)["text"]);self.assertIn("诅咒",library.read(hx.REMOVE_REF)["text"])
        with patch("engine.checks.dice",side_effect=[20,1]):r.apply(s,[{"op":"start_combat","actors":["hero","foe"],"positions":{"hero":0,"foe":10}}])
        curse(s);c=s["party"]["hero"]
        self.assertEqual(c["slots"],[0]);self.assertEqual((s["combat"]["budgets"]["hero"]["bonus"],s["combat"]["budgets"]["hero"]["action"]),(0,1))
        self.assertEqual(hx.active(s,"hero")["until"],60)
        for key,skill,save,expected in [("wis","察觉",False,-1),("int","调查",False,0),("wis",None,True,0)]:
            with patch("engine.checks.dice",return_value=12):
                r.apply(s,[{"op":"check","actor":"foe","ability":key,"skill":skill,"save":save,"dc":10}])
            self.assertEqual(s["rolls"][-1]["advantage"],expected)
        self.assertEqual(r.effects.roll_adjustments(s,"foe","hero",True,None,0,False,"wis",False,{})[0],0)

    def test_true_hits_and_multi_beams_and_critical_and_weapon(self):
        s=game();level(s,"hero",4);curse(s)
        start=len(s["rolls"])
        # Two beams at level five; one hits, the other misses.
        faces=iter((18,1))
        with patch("engine.checks.dice",side_effect=lambda sides:next(faces) if sides==20 else 2):
            blast(s)
        self.assertEqual(len(rolls(s,start,"附加黯蚀")),1)
        start=len(s["rolls"])
        with patch("engine.checks.dice",side_effect=lambda sides:20 if sides==20 else 1):
            blast(s)
        self.assertEqual([row["faces"] for row in rolls(s,start,"附加黯蚀")],[[1,1],[1,1]])
        s=game();curse(s)
        start=len(s["rolls"])
        with patch("engine.checks.dice",side_effect=lambda sides:18 if sides==20 else 2):
            r.apply(s,[{"op":"attack","actor":"hero","target":"foe","weapon":"徒手"}])
        self.assertEqual(len(rolls(s,start,"附加黯蚀")),1)

    def test_each_scorching_ray_only_on_the_current_marked_creature(self):
        s=r.initial()
        r.apply(s,[{"op":"create","name":"俞","race":"人类","background":"智者","class":"邪术师","subclass":"邪魔"}])
        level(s,"hero",2,{"spells":["灼热射线"]})
        s["scene_location"]=PLACE;s["scene_positions"]={PLACE:{"hero":0,"a":15,"b":25}}
        r.apply(s,[{"op":"spawn","monster":"食人魔","id":k} for k in ("a","b")])
        curse(s,"a")
        start=len(s["rolls"])
        with patch("engine.checks.dice",side_effect=lambda n:18 if n==20 else 1):
            r.apply(s,[{"op":"cast","spell":"灼热射线","targets":["a","b","a"]}])
        self.assertEqual(len(rolls(s,start,"附加黯蚀")),2)
        self.assertEqual(r.actor(s,"a")["max_hp"]-r.actor(s,"a")["hp"],6)
        self.assertEqual(r.actor(s,"b")["max_hp"]-r.actor(s,"b")["hp"],2)

    def test_real_opportunity_and_charged_item_hits(self):
        s=game()
        r.apply(s,[{"op":"equip","main":"匕首","off":""}])
        with patch("engine.checks.dice",side_effect=(20,1)):r.apply(s,[{"op":"start_combat","actors":["hero","foe"],"positions":{"hero":0,"foe":5}}])
        curse(s)
        r.apply(s,[{"op":"opportunity","weapon":"匕首","target":"foe"},{"op":"turn"}])
        start=len(s["rolls"])
        with patch("engine.checks.dice",side_effect=lambda n:18 if n==20 else 1):r.apply(s,[{"op":"move","actor":"foe","feet":10}])
        self.assertEqual(len(rolls(s,start,"附加黯蚀")),1)
        self.assertEqual(s["combat"]["budgets"]["hero"]["reaction"],0)
        from tests.test_ram_ring import SOURCES,EQUIP,condition,activate
        s=game()
        condition(s,[{"op":"item","item":"公羊戒指","quantity":1,"reason":"接过守卫赠送的戒指"},*EQUIP])
        curse(s);start=len(s["rolls"])
        with patch("engine.checks.dice",side_effect=lambda n:18 if n==20 else 1):r.apply(s,[activate(target="foe",point=5)],SOURCES)
        self.assertEqual(len(rolls(s,start,"附加黯蚀")),1)

    def test_defensive_shield_can_cancel_hex_damage_and_concentration_loss(self):
        s=game("法师")
        r.apply(s,[{"op":"cast","actor":"companion","spell":"护盾术"}])
        curse(s,"companion");start=len(s["rolls"]);before=r.actor(s,"companion")["hp"]
        # The face hits unshielded AC and misses after the actual shield reaction.
        face=r.actor(s,"companion")["ac"]-r.mod(r.actor(s,"hero"),"cha")-2
        with patch("engine.checks.dice",return_value=face):blast(s,"companion")
        self.assertEqual(r.actor(s,"companion")["hp"],before);self.assertFalse(rolls(s,start,"附加黯蚀"))
        with patch("engine.checks.dice",return_value=1):r.harm(s,"hero",1,[],damage_type="火焰")
        self.assertFalse(hx.active(s,"hero"));self.assertFalse(hx.disadvantage(s,"companion","wis"))
        s=game();curse(s);r.apply(s,[{"op":"end_concentration","actor":"hero"}])
        self.assertFalse(hx.active(s,"hero"))

    def test_damage_types_share_one_hp_event_and_concentration_save(self):
        s=game("牧师");r.apply(s,[{"op":"equip","actor":"companion","main":""}])
        r.apply(s,[{"op":"cast","actor":"companion","spell":"祝福术","targets":["companion"]}])
        curse(s,"companion");victim=s["party"]["companion"];victim["resistances"]=["死灵"];before=victim["hp"];start=len(s["rolls"])
        with patch("engine.checks.dice",side_effect=lambda n:18 if n==20 else 4):
            out=blast(s,"companion")
        self.assertEqual(before-r.actor(s,"companion")["hp"],6)
        self.assertEqual(len(rolls(s,start,"维持专注")),1)
        self.assertEqual(sum("受到" in line and "剩余 HP" in line for line in out),1)
        self.assertEqual(rolls(s,start,"附加黯蚀")[0]["faces"],[4])

    def test_other_actor_auto_hit_and_save_effect_do_not_trigger(self):
        s=game("法师");curse(s)
        before=len(s["rolls"])
        with patch("engine.checks.dice",side_effect=lambda n:18 if n==20 else 1):
            r.apply(s,[{"op":"cast","spell":"魔法飞弹","actor":"companion","target":"foe"}])
            r.apply(s,[{"op":"cast","spell":"火焰箭","actor":"companion","target":"foe"}])
            r.harm(s,"foe",1,[],"hero",damage_type="火焰",spell=True)
            blast(s,"other")
        self.assertFalse(rolls(s,before,"附加黯蚀"))

    def test_transfer_requires_prior_zero_following_turn_and_secondary_bonus_only(self):
        s=game(enemies={"foe":"地精","other":"食人魔"})
        with patch("engine.checks.dice",side_effect=(20,1,2)):r.apply(s,[{"op":"start_combat","actors":["hero","foe","other"],"positions":{"hero":0,"foe":20,"other":35}}])
        curse(s);m=dict(hx.active(s,"hero"))
        with self.assertRaises(ValueError):transfer(s)
        with patch("engine.checks.dice",side_effect=lambda n:20 if n==20 else min(n,6)):blast(s)
        self.assertEqual(r.actor(s,"foe")["hp"],0)
        with self.assertRaisesRegex(ValueError,"后续"):transfer(s)
        while s["combat"]["order"][s["combat"]["index"]]!="other":r.apply(s,[{"op":"turn"}])
        with self.assertRaisesRegex(ValueError,"未轮到"):transfer(s)
        r.apply(s,[{"op":"turn"}]);self.assertEqual(s["combat"]["order"][s["combat"]["index"]],"hero")
        with self.assertRaises(ValueError):transfer(s,ability="dex")
        transfer(s);cur=hx.active(s,"hero")
        self.assertEqual((cur["target"],cur["ability"],cur["until"]),("other",m["ability"],m["until"]))
        self.assertEqual(s["party"]["hero"]["slots"],[0]);self.assertEqual(s["combat"]["budgets"]["hero"]["bonus"],0)

    def test_visibility_distance_invalid_input_and_rollback(self):
        state=game()
        state["scene_positions"][PLACE]["foe"]=[0,54,72]
        curse(state)
        self.assertEqual(r.actor(state,"hero")["concentration"],hx.NAME)
        for edit in ("distance","hidden","blind","invisible","absent","wrongchoice","twotargets","nochoice"):
            with self.subTest(edit=edit):
                s=game()
                if edit=="distance":s["scene_positions"][PLACE]["foe"]=[0,55,72]
                if edit=="hidden":r.actor(s,"foe")["concealed"]=True
                if edit=="blind":r.actor(s,"hero")["conditions"].append("目盲")
                if edit=="invisible":r.actor(s,"foe")["conditions"].append("隐形")
                if edit=="absent":r.actor(s,"foe")["location"]="河岸"
                op={"op":"cast","spell":hx.NAME,"target":"foe","ability":"wis"}
                if edit=="twotargets":op["targets"]=["foe","other"]
                if edit=="nochoice":op.pop("ability")
                before=copy.deepcopy(s)
                with self.assertRaises(ValueError):r.apply(s,[op],user_request="我选择力量" if edit=="wrongchoice" else None)
                self.assertEqual(s,before)

    def test_echolocation_targeting_requires_hearing(self):
        s=game()
        hero=r.actor(s,"hero")
        hero["blindsight"]=90
        hero["traits"].append("回声定位")
        hero["conditions"].extend(["目盲","耳聋"])
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"看见目标"):curse(s)
        self.assertEqual(s,before)
        r.actor(s,"hero")["conditions"].remove("耳聋")
        curse(s)
        self.assertEqual(hx.active(s,"hero")["target"],"foe")

    def test_two_casters_same_target_latest_and_old_effect_returns(self):
        s=game("邪术师");curse(s);curse(s,ability="str",actor="companion")
        self.assertEqual(hx.effective(s,"foe"),"companion")
        self.assertTrue(hx.disadvantage(s,"foe","str"));self.assertFalse(hx.disadvantage(s,"foe","wis"))
        start=len(s["rolls"])
        with patch("engine.checks.dice",side_effect=lambda n:18 if n==20 else 1):blast(s)
        self.assertFalse(rolls(s,start,"附加黯蚀"))
        with patch("engine.checks.dice",side_effect=lambda n:18 if n==20 else 1):blast(s,actor="companion")
        self.assertEqual(len(rolls(s,start,"附加黯蚀")),1)
        r.apply(s,[{"op":"end_concentration","actor":"companion"}])
        self.assertEqual(hx.effective(s,"foe"),"hero");self.assertTrue(hx.disadvantage(s,"foe","wis"))
        s=game("邪术师");curse(s);curse(s,"other","str","companion")
        r.apply(s,[{"op":"end_concentration","actor":"hero"}])
        self.assertTrue(hx.disadvantage(s,"other","str"));self.assertFalse(hx.disadvantage(s,"foe","wis"))

    def test_remove_curse_touch_real_cast_and_training_durations(self):
        s=game("牧师");level(s,"companion",4)
        r.apply(s,[{"op":"rest","kind":"long"},{"op":"prepare","actor":"companion","prepared":[hx.REMOVE]}])
        curse(s)
        c=r.actor(s,"companion")
        r.apply(s,[{"op":"equip","actor":"companion","main":"","off":"","shield":False}])
        previous=c["slots"][:]
        s["scene_positions"][PLACE]["foe"]=25;before=copy.deepcopy(s)
        with self.assertRaises(ValueError):r.apply(s,[{"op":"cast","spell":hx.REMOVE,"actor":"companion","target":"foe"}])
        self.assertEqual(before,s)
        s["scene_positions"][PLACE]["foe"]=5
        r.apply(s,[{"op":"cast","spell":hx.REMOVE,"actor":"companion","target":"foe"}])
        self.assertFalse(hx.active(s,"hero"));self.assertEqual(r.actor(s,"companion")["slots"][2],previous[2]-1)
        for lvl,until in [(1,60),(3,60),(5,480),(7,480),(9,1440)]:
            s=game()
            if lvl>1:level(s,"hero",lvl-1)
            curse(s)
            self.assertEqual(hx.active(s,"hero")["until"],until)
            r.clock(s,until-.1);self.assertTrue(hx.active(s,"hero"))
            r.clock(s,.1);self.assertFalse(hx.active(s,"hero"))

    def test_outside_transfer_requires_a_later_action_and_survives_sqlite(self):
        s=game();curse(s)
        with self.assertRaises(ValueError):transfer(s)
        with patch("engine.checks.dice",side_effect=lambda n:20 if n==20 else min(n,5)):
            r.harm(s,"foe",100,[],killer="companion" if "companion" in s["party"] else None,damage_type="力场")
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"hex.db")):
            campaign.init()
            with campaign.connection() as db:
                world={**director.fresh_world(),"location":PLACE}
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(world)))
            with campaign.connection() as db:s,_=campaign.game(db)
            self.assertIn("转咒",str(campaign.snapshot()["party"]["hero"]["effects"]))
            self.assertIn("zero",hx.active(s,"hero"));transfer(s)
            self.assertEqual(hx.active(s,"hero")["target"],"other")

    def test_choice_question_at_chat_entry_and_missing_source_bypass(self):
        s=game()
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"hex.db")):
            campaign.init()
            with campaign.connection() as db:db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump({**director.fresh_world(),"location":PLACE})))
            with patch("dm.deepseek.ask",side_effect=AssertionError("no paid call needed to ask the player")):
                chat=campaign.run(str(uuid4()),"我对食人魔施放脆弱诅咒。")
            self.assertEqual(chat["messages"][-1]["text"],hx.ASK);self.assertFalse(hx.active(s,"hero"))
            self.assertIn("选感知",hx.followup("选感知。",chat["messages"]))
        with self.assertRaises(ValueError):r.apply(s,[{"op":"ruling","source":hx.REF,"kind":"damage","amount":99,"target":"foe"}])

if __name__=="__main__":unittest.main()

