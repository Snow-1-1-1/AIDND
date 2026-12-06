from dm import first_aid_turn
import copy
import unittest
from unittest.mock import patch

from books import library
from engine import rules as r
from engine import rules_stabilizing as aid
from dm import spell_case
from tests.test_rules import make


class Stabilization(unittest.TestCase):
    def setUp(self):
        self.s = r.initial()
        self.s["scene_location"] = "营地"
        self.s["scene_positions"] = {"营地":{"hero":0,"companion":5}}
        make(self.s,"牧师",spells=[aid.NAME])
        make(self.s,"战士",role="companion")
        r.apply(self.s,[{"op":"equip","main":""}])
        self.down("companion")

    def down(self,key,**kwargs):
        r.harm(self.s,key,r.actor(self.s,key)["hp"],[],**kwargs)

    def cast(self,target="companion",**kwargs):
        return r.apply(self.s,[{"op":"cast","spell":aid.NAME,"target":target,**kwargs}])

    def reject(self,fn,*args,**kwargs):
        before=copy.deepcopy(self.s)
        with self.assertRaises(ValueError):fn(*args,**kwargs)
        self.assertEqual(before,self.s)

    def test_original_sources_and_native_dispatch(self):
        for sid in (aid.SPELL,aid.STABLE,aid.DEATH,aid.KIT,aid.HEALER,aid.MONSTERS):
            row,proof=aid.evidence(sid)
            self.assertEqual(row["id"],sid)
            self.assertIn(proof["quote"],row["text"])
        self.assertTrue(spell_case.has_resolver(aid.NAME))

    def test_death_save_natural_faces_override_modified_total(self):
        for face,bonus,expected in [(1,10,False),(20,-12,True),(2,8,True),(19,-10,False)]:
            with patch("engine.checks.dice",return_value=face):
                passed,_=r.d20(self.s,[],"死亡豁免",bonus,10,actor_key="companion",save_ability="death")
            self.assertEqual(passed,expected)
            self.assertEqual(self.s["rolls"][-1]["success"],expected)
            self.assertEqual(self.s["rolls"][-1]["total"],face+bonus)

    def test_spell_zero_counters_once_and_true_hour(self):
        dst=self.s["party"]["companion"]
        dst.update(death_success=2,death_fail=2)
        slots=self.s["party"]["hero"]["slots"][:]
        with patch("engine.checks.dice",side_effect=[3]):self.cast()
        dst=self.s["party"]["companion"]
        self.assertEqual((dst["hp"],dst["status"],dst["death_fail"],dst["death_success"]),(0,"stable",0,0))
        self.assertIn("昏迷",r.conditions.all_names(dst))
        self.assertEqual(self.s["party"]["hero"]["slots"],slots)
        self.assertEqual(self.s["rolls"],[])
        end=dst["wakes_at"]
        with patch("engine.checks.dice",side_effect=AssertionError("重复稳定重掷")):self.cast()
        self.assertEqual(self.s["party"]["companion"]["wakes_at"],end)
        self.reject(r.apply,self.s,[{"op":"death_save","actor":"companion"}])
        r.clock(self.s,end-self.s["minutes"]-.01)
        self.assertEqual(self.s["party"]["companion"]["hp"],0)
        r.clock(self.s,.01)
        self.assertEqual(self.s["party"]["companion"]["hp"],1)
        self.assertNotIn("wakes_at",self.s["party"]["companion"])

    def test_natural_face_receipt_matches_saved_death_state(self):
        dst=r.actor(self.s,"companion")
        out=[]
        with patch("engine.checks.dice",side_effect=[1,20]):
            r.death_roll(self.s,"companion",out)
            self.assertIn("计为两次失败",out[-1])
            self.assertEqual((dst["status"],dst["death_fail"]),("dying",2))
            r.death_roll(self.s,"companion",out)
        self.assertIn("自然 20",out[-1])
        self.assertIn("实际恢复 1 点",out[-1])
        self.assertEqual((dst["hp"],dst["status"],dst["death_fail"],dst["death_success"]),(1,"alive",0,0))
        self.assertNotIn("death_due",dst)
        self.assertEqual(out[-1],self.s["rolls"][-1]["text"])

    def test_injury_reopens_death_track_and_discards_old_recovery(self):
        self.cast()
        dst=self.s["party"]["companion"]
        deadline=dst["wakes_at"]
        out=[]
        r.harm(self.s,"companion",1,out,critical=True)
        self.assertIn("受到重击，死亡豁免增加 2 次失败，累计失败 2 次","".join(out))
        self.assertEqual((dst["status"],dst["death_fail"]),("dying",2))
        self.assertNotIn("wakes_at",dst)
        r.harm(self.s,"companion",1,out)
        self.assertIn("受到伤害，死亡豁免增加 1 次失败，累计失败 3 次","".join(out))
        r.clock(self.s,deadline)
        self.assertEqual(dst["status"],"dead")
        self.reject(self.cast)

    def test_actual_healing_wakes_but_later_damage_does_not_resurrect(self):
        self.cast()
        dst=self.s["party"]["companion"]
        out=[]
        r.heal(dst,2,out)
        self.assertIn("已从伤势稳定的 0 HP 状态恢复","".join(out))
        self.assertEqual((dst["hp"],dst["status"]),(2,"alive"))
        self.assertNotIn("wakes_at",dst)
        self.reject(self.cast)
        r.harm(self.s,"companion",dst["hp"]+dst["max_hp"],[])
        r.clock(self.s,300)
        self.assertEqual((dst["hp"],dst["status"]),(0,"dead"))

    def test_requires_real_touch_clear_path_and_one_target(self):
        self.reject(self.cast,targets=["companion","hero"])
        self.reject(self.cast,cover="total")
        self.s["scene_positions"]["营地"]["companion"]=6
        self.reject(self.cast,distance=1)
        self.reject(r.apply,self.s,[{"op":"stabilize","target":"companion","distance":0}])
        self.s["scene_positions"]["营地"].pop("companion")
        self.reject(self.cast)
        self.s["scene_positions"]["营地"]["companion"]=0
        self.s["party"]["companion"].update(travel_separated=True,travel_location="山外")
        self.reject(self.cast)

    def test_spell_uses_components_and_action(self):
        r.apply(self.s,[{"op":"equip","main":"硬头锤"}])
        self.reject(self.cast)
        r.apply(self.s,[{"op":"equip","main":""}])
        r.apply(self.s,[{"op":"spawn","monster":"地精","id":"g"}])
        with patch("engine.checks.dice",side_effect=[20,1]):
            r.apply(self.s,[{"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":5}}])
        self.s["combat"]["positions"]["companion"]=0
        self.cast()
        self.assertEqual(self.s["combat"]["budgets"]["hero"]["action"],0)
        self.reject(self.cast)

    def test_reaper_stabilizes_two_reachable_living_creatures(self):
        r.apply(self.s,[{"op":"spawn","monster":"地精","id":"g"}])
        self.down("g",nonlethal=True)
        r.harm(self.s,"g",1,[])
        self.s["party"]["hero"]["subclass_features"]["牧师"]=["收割者"]
        points=self.s["scene_positions"]["营地"]
        points["companion"]=[3,0,4]
        points["g"]=[3,0,-4]
        op={"op":"cast","spell":aid.NAME,"targets":["companion","g"]}
        self.reject(r.apply,self.s,[op])
        points["g"]=[3,0,-1]
        r.apply(self.s,[op])
        self.assertEqual([r.actor(self.s,k)["status"] for k in op["targets"]],["stable","stable"])

    def test_typed_monsters_and_optional_named_npc(self):
        for key,name,inert in [("s","骷髅",True),("a","活化盔甲",True),("g","地精",False)]:
            r.apply(self.s,[{"op":"spawn","monster":name,"id":key}])
            self.s["scene_positions"]["营地"][key]=0
            self.down(key,nonlethal=True)
            r.harm(self.s,key,1,[])
            card=r.actor(self.s,key)
            self.assertEqual(card["status"],"dying")
            out=self.cast(key,creature_type="类人生物")
            self.assertEqual(r.actor(self.s,key)["status"],"dying" if inert else "stable")
            self.assertEqual("无效" in "".join(out),inert)
            self.assertFalse(r.actor(self.s,key)["awarded"])
        op={"op":"spawn","id":"k","monster":"克拉格","death_rule":"saves"}
        self.reject(r.apply,self.s,[op])
        self.reject(r.apply,self.s,[{**op,"monster":"地精","name":"自称特殊地精"}],[library.read(aid.MONSTERS)])
        sources=[library.read(aid.MONSTERS),library.read("campaign:L234")]
        r.apply(self.s,[op],sources)
        self.down("k")
        self.assertEqual(r.actor(self.s,"k")["status"],"dying")
        self.s["scene_positions"]["营地"]["k"]=5
        self.cast("k")
        self.assertEqual(r.actor(self.s,"k")["status"],"stable")
        r.apply(self.s,[{"op":"spawn","monster":"地精","id":"ordinary"}])
        self.down("ordinary")
        self.assertEqual(r.actor(self.s,"ordinary")["status"],"dead")
        self.reject(self.cast,"ordinary")

    def test_unarmed_first_aid_dc10_failure_success(self):
        op={"op":"stabilize","target":"companion","dc":1}
        with patch("engine.checks.dice",return_value=1):r.apply(self.s,[op])
        self.assertEqual(self.s["rolls"][-1]["dc"],10)
        self.assertEqual(self.s["party"]["companion"]["status"],"dying")
        self.assertEqual(self.s["party"]["companion"]["death_fail"],0)
        with patch("engine.checks.dice",side_effect=[19,1]):r.apply(self.s,[op])
        self.assertEqual(self.s["party"]["companion"]["status"],"stable")
        self.assertEqual(self.s["minutes"],.2)

    def test_healer_kit_no_roll_no_healing_without_feat(self):
        op={"op":"stabilize","target":"companion","kit":True}
        self.reject(r.apply,self.s,[op])
        inv=self.s["party"]["hero"]["inventory"]
        inv["医疗包"]=1
        inv["医疗包（剩余1次）"]=1
        with patch("engine.checks.dice",side_effect=[4]):r.apply(self.s,[op])
        inv=self.s["party"]["hero"]["inventory"]
        self.assertEqual(inv["医疗包"],1)
        self.assertEqual(inv["医疗包（剩余1次）"],0)
        self.assertEqual((self.s["party"]["companion"]["hp"],self.s["party"]["companion"]["status"]),(0,"stable"))
        self.assertEqual(self.s["rolls"],[])
        self.reject(r.apply,self.s,[op])

    def test_three_saves_natural20_and_deadly_damage(self):
        dst=r.actor(self.s,"companion")
        dst["death_success"]=2
        out=[]
        with patch("engine.checks.dice",side_effect=[10,4]):r.death_roll(self.s,"companion",out)
        self.assertEqual(out[-1],self.s["rolls"][-1]["text"])
        self.assertIn("累计成功 3 次",out[-1])
        self.assertIn("继续昏迷",out[-1])
        self.assertEqual((dst["status"],dst["hp"],dst["wakes_at"]),("stable",0,240))
        r.harm(self.s,"companion",1,[])
        with patch("engine.checks.dice",return_value=20):r.death_roll(self.s,"companion",[])
        self.assertEqual((dst["status"],dst["hp"]),("alive",1))
        self.down("companion")
        out=[]
        r.harm(self.s,"companion",dst["max_hp"],out)
        self.assertIn("触发立即死亡","".join(out))
        self.assertEqual(dst["status"],"dead")

    def test_waiting_outside_combat_does_not_freeze_death_saves(self):
        with patch("engine.checks.dice",side_effect=[1,9]):
            out=r.apply(self.s,[{"op":"advance","minutes":10}])
        dst=r.actor(self.s,"companion")
        self.assertEqual((dst["status"],dst["hp"],dst["died_at"]),("dead",0,.2))
        self.assertEqual(self.s["minutes"],10)
        rolls=[x for x in out if "死亡豁免：d20" in x]
        self.assertEqual(len(rolls),2)
        self.assertIn("失败 2 次",rolls[0])
        self.assertIn("死亡。",rolls[1])

    def test_stabilizing_during_frost_is_possible_recovery_waits_until_eligible(self):
        with patch("engine.checks.dice",return_value=1):self.cast()
        dst=r.actor(self.s,"companion")
        dst["effects"].append({"name":"冻寒之触","until":61})
        out=[]
        r.clock(self.s,60,out)
        self.assertEqual((dst["status"],dst["hp"]),("stable",0))
        self.assertFalse(any("实际恢复" in line for line in out))
        r.clock(self.s,.9,out)
        self.assertEqual((dst["status"],dst["hp"]),("alive",1))
        self.assertNotIn("wakes_at",dst)
        self.assertIn("实际恢复 1 点生命值","".join(out))
        r.clock(self.s,1,out)
        self.assertEqual(sum("实际恢复" in line for line in out),1)

    def test_narration_rejects_positive_wake_claim_only_for_still_unconscious_patient(self):
        self.cast()
        ops=[{"op":"cast","spell":aid.NAME,"target":"companion"}]
        with self.assertRaises(ValueError):aid.verify_scene({"observations":"同伴缓缓睁开了眼睛。"},self.s,ops)
        aid.verify_scene({"observations":"同伴没有睁开眼睛。你听见旁边的人说：“同伴醒来了吗？”"},self.s,ops)

    def test_simple_action_does_not_capture_conditional_rule_questions_or_strangers(self):
        w={"location":"营地"}
        for q in ["如果我对同伴施放维生术，他会醒来吗？","对地上的陌生人施放维生术","我先对同伴施放维生术，再离开营地。"]:
            self.assertIsNone(first_aid_turn.checkpoint(q,self.s,w,[]))
        ck=first_aid_turn.checkpoint("我给同伴施放维生术。",self.s,w,[])
        self.assertEqual(ck["plan"]["ops"][0]["target"],"companion")
        same=first_aid_turn.checkpoint("同伴现在稳定了吗？",self.s,w,[])
        self.assertIn("仍昏迷",same["fixed_reply"])
