import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benches import bench_mending
from dm import campaign
from dm import deepseek
from books import library
from engine import rules
from engine import rules_mending as m


class Mending(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial()
        rules.apply(self.s,[{"op":"create","name":"墨蓝","class":"法师","race":"人类","background":"智者","spells":[m.NAME]}])
        self.s["scene_location"]="作坊"

    def card(self):return self.s["party"]["hero"]

    def fact(self,text,at=0,role="hero"):
        m.record_visible(self.s,[{"action":"检查"+str(at),"source":"本次亲历 · 作坊","time":at,"text":text}],role)

    def spell(self,name,**kwargs):
        return rules.apply(self.s,[{"op":"cast","spell":m.NAME,"object":name,**kwargs}])

    def denied(self,pattern,name,**params):
        before=copy.deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,pattern):self.spell(name,**params)
        self.assertEqual(self.s,before)

    def test_owned_repairs_one_part_never_copies_item_or_rounds_up_time(self):
        self.fact("墨蓝的背包底部有一道三寸长裂口。墨蓝的背包右侧有一道一尺长裂缝。")
        self.denied("指明","背包")
        self.spell("背包",defect="底部裂口")
        self.s=json.loads(json.dumps(self.s))
        self.assertEqual([r["status"] for r in campaign.public_party(self.s)["hero"]["item_condition_rows"]],["已修复","破损"])
        self.assertEqual(self.s["minutes"],1)
        self.denied("已经修复","背包",defect="底部裂口")
        self.spell("背包",defect="右侧裂缝")
        self.assertEqual(self.card()["inventory"]["背包"],1)
        self.assertEqual(self.s["minutes"],2)

    def test_boundary_is_damage_not_object_compounds_subunits_and_wide_dimension(self):
        self.assertEqual(m.extent("长三尺的木板有一道二寸裂口"),round(2/12,6))
        for source in ("有一道一尺半长的裂口","有一道一尺二寸长的裂口","有一道裂缝，长三寸，宽二尺",
                       "有一道裂口，断面为16×2英寸","有一道三尺长的完整裂口"):
            with self.subTest(source=source):self.assertGreater(m.extent(source),1)
        self.assertEqual(m.extent("有一道十二英寸长的裂口"),1)
        self.assertIsNone(m.extent("在三尺外，有一道裂口，尚未测量。"))

    def test_untrusted_sources_wrong_room_no_claimed_free_gear_or_split_invented(self):
        world={"epoch":1,"location":"作坊","memories":[]}
        for extra in ({"visible":False},{"source":"本次亲历 · 邻村"},{"epoch":0},{"kind":"secret"},
                      {"text":"你声称你的背包有一道三寸裂口。"},{"text":"师傅说：“一把铜钥匙有一道三寸长裂口。”"}):
            world["memories"].append({"visible":True,"kind":"event","epoch":1,"source":"本次亲历 · 作坊",
                                      "text":"你的背包有一道三寸长裂口。",**extra})
        m.record_visible(self.s,m.witnesses(world))
        self.fact("你从背包里取出一枚宝冠，宝冠上有一道三寸裂缝。")
        for who in ("背包","宝冠"):self.denied("见证",who,extent=.25,quote="我背包里有一顶宝冠")
        self.fact("你手边的台上有一把铜钥匙，断成两半，断面二寸，另一半已经丢失。")
        self.denied("缺失","铜钥匙",join=True)
        self.assertNotIn("铜钥匙",self.card()["inventory"])

    def test_workshop_parts_must_exist_and_touch_and_material_component_not_consumed(self):
        self.fact("你手边的工作台上有一把钟表钥匙，断成两半，断面宽二寸，两半都在台上。")
        self.denied("对合","钟表钥匙")
        self.card()["inventory"].pop("材料包")
        self.card()["inventory"]["天然磁石"]=1
        self.denied("两块","钟表钥匙",item="天然磁石",join=True)
        self.card()["inventory"]["天然磁石"]=2
        self.spell("钟表钥匙",item="天然磁石",join=True)
        self.assertEqual(self.card()["inventory"]["天然磁石"],2)
        self.assertNotIn("钟表钥匙",self.card()["inventory"])
        self.assertEqual(self.s["scene_defects"]["作坊"][0]["status"],"已修复")

    def test_newly_observed_dimensions_range_and_ring_break_supersede_prior_inspection(self):
        self.s["scene_positions"]={"作坊":{"hero":0}}
        self.fact("手边的台上有一把铜锁，上有一道裂口。")
        self.denied("量清","铜锁")
        self.fact("手边的台上有一把铜锁，上有一道六寸长裂口。",at=1)
        self.s["scene_positions"]["作坊"]["hero"]=15
        self.denied("触手","铜锁")
        self.s["scene_positions"]["作坊"]["hero"]=0
        self.s["broken_objects"]={"作坊":{"gate":{"name":"铜锁","minute":2,"result":"已破开"}}}
        self.denied("后来","铜锁")
        self.fact("手边的台上有一把铜锁，上有一道四寸长裂口。",at=3)
        self.spell("铜锁")
        self.assertEqual(self.s["broken_objects"]["作坊"]["gate"]["result"],"已破开")
        self.assertEqual(len(self.s["broken_objects"]["作坊"]["gate"]["physical_repairs"]),1)

    def test_magic_items_recharge_neither_uses_nor_hp_and_creature_type_matters(self):
        self.card()["inventory"]["公羊戒指"]=1
        self.card()["item_charges"]={"公羊戒指":0}
        self.fact("你的公羊戒指有一道四毫米裂纹。")
        self.spell("公羊戒指")
        self.assertEqual(self.card()["item_charges"],{"公羊戒指":0})
        for name in ("活化盔甲","地精"):
            rules.apply(self.s,[{"op":"spawn","id":name,"monster":name}])
            self.s["enemies"][name]["hp"]=1
            self.fact("你手边的台上有一具"+name+"，左侧有一道四寸长裂口。")
        self.spell("活化盔甲")
        self.assertEqual(self.s["enemies"]["活化盔甲"]["hp"],1)
        self.denied("构装","地精")

    def test_a_companions_property_requires_real_custody_presence_and_witness(self):
        rules.apply(self.s,[{"op":"create","actor":"companion","name":"山雀","race":"人类","class":"战士","background":"士兵"}])
        other=self.s["party"]["companion"];other["inventory"]["笛子"]=1
        self.fact("山雀的笛子有一道二寸长裂口，笛子就在你手边。")
        other["travel_separated"]=True
        self.denied("见证",{"holder":"companion","name":"笛子"})
        other["travel_separated"]=False
        self.spell({"holder":"companion","name":"笛子"})
        self.assertEqual(self.s["party"]["companion"]["inventory"]["笛子"],1)
        self.assertNotIn("笛子",self.card()["inventory"])

    def test_speech_hands_knowledge_and_double_accounting_rollback_concentration(self):
        self.fact("墨蓝的背包有一道一寸裂口。")
        self.card()["conditions"]=["沉默"]
        self.denied("言语","背包")
        self.card()["conditions"]=[]
        self.card()["hands"].update(main="匕首",off="匕首")
        self.denied("空位","背包")
        self.card()["hands"].update(main="",off="")
        before=copy.deepcopy(self.s)
        for extra in ({"op":"item","item":"背包","quantity":1},{"op":"advance","minutes":1},{"op":"ruling","source":m.REF,"kind":"heal"}):
            with self.assertRaises(ValueError):rules.apply(self.s,[{"op":"cast","spell":m.NAME,"object":"背包"},extra])
            self.assertEqual(self.s,before)
        self.card()["concentration"]="侦测魔法";self.card()["concentration_until"]=60
        self.spell("背包")
        self.assertFalse(self.card()["concentration"])
        self.assertEqual(self.s["minutes"],1)

    def test_normal_chat_creation_workshop_private_save_and_retry(self):
        self.assertIn("1 尺",library.read(m.REF)["text"])
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ),patch.object(deepseek,"ask",side_effect=AssertionError("本地确定性主持不应调用远程服务")):
            evidence=bench_mending.run(Path(tmp)/"新桌.sqlite3")
            self.assertIn(m.REF,evidence["turns"][1]["references"])
            self.assertEqual(evidence["turns"][1]["action"],evidence["turns"][2]["action"])

    def battle(self):
        self.fact("你的背包底部有一道三寸长裂口。")
        rules.apply(self.s,[{"op":"spawn","id":"g","monster":"地精"}])
        with patch("engine.checks.dice",side_effect=(20,1)):
            rules.apply(self.s,[{"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":10}}])

    def enemy_turn(self):
        rules.apply(self.s,[{"op":"turn"}])
        self.assertEqual(self.s["combat"]["order"][self.s["combat"]["index"]],"g")
        rules.apply(self.s,[{"op":"use","actor":"g","name":"闪避"}])
        self.assertTrue(self.s["enemies"]["g"]["dodging"])
        return rules.apply(self.s,[{"op":"turn"}])

    def test_initiative_ten_actual_hero_actions_enemy_reacts_and_reload(self):
        self.battle()
        self.spell("背包")
        self.assertEqual(self.s["combat"]["budgets"]["hero"]["action"],0)
        with self.assertRaisesRegex(ValueError,"本轮"):rules.apply(self.s,[{"op":"continue_cast"}])
        with self.assertRaisesRegex(ValueError,"实际回合"):rules.apply(self.s,[{"op":"advance","minutes":1}])
        with self.assertRaisesRegex(ValueError,"敌方"):
            rules.apply(self.s,[{"op":"continue_cast"},{"op":"turn"},{"op":"turn"}],user_request="我继续施法直到完成")
        for n in range(2,11):
            self.enemy_turn()
            rules.apply(self.s,[{"op":"continue_cast"}])
            self.assertEqual(self.card()["long_cast"]["actions"],n)
            if n==6:self.s=json.loads(json.dumps(self.s))
        self.assertEqual(m.sheet(self.card())[0]["status"],"破损")
        self.assertNotIn("rule_source",m.sheet(self.card())[0])
        self.enemy_turn()
        self.assertEqual((self.s["minutes"],m.sheet(self.card())[0]["status"]),(1,"已修复"))
        self.assertEqual(m.sheet(self.card())[0]["rule_source"],m.REF)
        self.assertNotIn("long_cast",self.card())
        self.assertFalse(self.card()["concentration"])

    def test_concentration_damage_missed_turn_or_voluntary_release_restarts_from_zero(self):
        self.battle()
        self.spell("背包")
        marks=[]
        with patch("engine.checks.dice",return_value=1):
            rules.harm(self.s,"hero",1,marks)
        self.assertNotIn("long_cast",self.card())
        self.assertTrue(any("专注" in s for s in marks))
        self.enemy_turn()
        self.spell("背包")
        self.assertEqual(self.card()["long_cast"]["actions"],1)
        self.enemy_turn()
        self.enemy_turn()
        self.assertNotIn("long_cast",self.card())
        self.spell("背包")
        rules.apply(self.s,[{"op":"end_concentration"}])
        self.assertNotIn("long_cast",self.card())
        self.assertEqual(m.sheet(self.card())[0]["status"],"破损")

    def test_exit_combat_only_explicit_continuation_finishes_other_activity_discards(self):
        self.battle()
        self.spell("背包");self.enemy_turn()
        rules.apply(self.s,[{"op":"continue_cast"},{"op":"end_combat"}])
        self.assertEqual(self.s["minutes"],.1)
        self.assertIn("long_cast",self.card())
        saved=json.loads(json.dumps(self.s))
        rules.apply(self.s,[{"op":"advance","minutes":2}])
        self.assertNotIn("long_cast",self.card())
        self.assertEqual(m.sheet(self.card())[0]["status"],"破损")
        rules.apply(saved,[{"op":"continue_cast"}])
        self.assertEqual((saved["minutes"],m.sheet(saved["party"]["hero"])[0]["status"]),(1,"已修复"))

    def test_target_or_material_lost_before_last_round_cannot_complete(self):
        self.battle();self.spell("背包")
        for _ in range(9):
            self.enemy_turn();rules.apply(self.s,[{"op":"continue_cast"}])
        saved=copy.deepcopy(self.s)
        self.card()["inventory"].pop("材料包")
        out=self.enemy_turn()
        self.assertTrue(any("缺少法术材料" in text for text in out))
        self.assertEqual(m.sheet(self.card())[0]["status"],"破损")
        self.s=saved
        self.card()["inventory"].pop("背包")
        out=self.enemy_turn()
        self.assertTrue(any("未完成" in t for t in out))
        self.assertNotIn("背包",self.card()["inventory"])
        self.assertEqual(self.card()["item_defects"][0]["status"],"破损")

    def test_measurement_echo_does_not_admit_a_self_report(self):
        world={"location":"作坊","epoch":0,"memories":[{"action":"a","time":0,"source":"本次亲历 · 作坊","text":"你的背包有一道三寸裂口。",
                                                       "kind":"event","epoch":0,"visible":True}]}
        m.distinguish_claim(world,"a","我的背包原来就有三寸裂口，我说了算。")
        self.assertFalse(list(m.witnesses(world)))
        world["memories"][0].pop("unverified_damage")
        m.distinguish_claim(world,"a","我取出尺子测量一下背包上的裂口。")
        self.assertEqual(len(list(m.witnesses(world))),1)
