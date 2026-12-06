import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import director
from books import library
from dm import scene_doors
from tests.test_rules import make


class DoorMemoryTests(unittest.TestCase):
    def test_simple_door_protocol_escalates_for_other_rules_and_compound_actions(self):
        from engine import rules
        state=rules.initial()
        make(state)
        world={**director.fresh_world(),"location":"修表铺"}
        director.remember(world,{"observations":"蓝漆木门紧闭着。","location":"修表铺"},0,"old")
        ctx=director.context("我轻轻把那扇蓝漆木门关上，听听铰链的声音。",[],state,world,[],"")
        self.assertTrue(scene_doors.ordinary(ctx))
        for extra in ("之后我开始休息。","然后撬锁。","并施放法术。","如果里面有人就跑。"):
            self.assertFalse(scene_doors.ordinary({**ctx,"输入":ctx["输入"]+extra}))
        with patch("dm.deepseek.ask",return_value={"ops":[]}) as api:
            director.plan_ops(ctx)
        api.assert_called_once()
        self.assertIn(rules.schema(state,ctx,[]),api.call_args.args[0])
        self.assertIn("已见门扇",api.call_args.args[1])

    def setUp(self):
        self.world = {**director.fresh_world(), "location":"修表铺"}
        self.hero = {"party":{"hero":{"id":"pc1"}}}

    def observe(self, text, **kwargs):
        draft={"location":self.world["location"],"observations":text,"minutes":0,**kwargs}
        director.remember(self.world,draft,0,str(uuid4()))

    def test_remembers_changed_position_and_cause_at_only_the_correct_site(self):
        self.observe("柜台旁的蓝漆木门紧闭着。")
        self.observe("你推开了蓝漆木门。")
        self.observe("蓝漆木门敞开着。")
        self.world["location"]="渡口"
        self.observe("蓝漆木门虚掩着。")
        self.world["location"]="鱼市"
        self.assertIn("哪一处",scene_doors.recall("上次蓝漆木门是什么状态？",self.hero,self.world))
        self.assertIn("敞开",scene_doors.recall("我记得修表铺的蓝漆木门是开着还是关着？",self.hero,self.world))
        self.assertEqual(len(self.world["doors"]["修表铺"]["蓝漆木门"]["changes"]),2)
        self.assertEqual(self.world["doors"]["修表铺"]["蓝漆木门"]["changes"][1]["witness"],"你推开了蓝漆木门")
        self.assertIsNone(scene_doors.recall("回忆修表铺的蓝漆木门，然后去跟踪店主。",self.hero,self.world))
        self.assertIsNone(scene_doors.recall("我推开修表铺的蓝漆木门，回忆上次",self.hero,self.world))

    def test_persistence_is_independent_of_current_hero_knowledge(self):
        self.observe("店主推开了雕花木门。")
        self.world["epoch"]=1
        self.assertIsNone(scene_doors.recall("回忆雕花木门当时是开着还是关着",self.hero,self.world))
        self.assertEqual(scene_doors.view(self.world,"我回来看看"),{"修表铺":{"雕花木门":"敞开"}})
        self.observe("店主把雕花木门关上了。",_hero_saw_doors=False)
        self.assertIsNone(scene_doors.recall("回忆雕花木门的状态",self.hero,self.world))
        self.observe("雕花木门关着。")
        self.assertIn("关闭",scene_doors.recall("回忆雕花木门的状态",self.hero,self.world))

    def test_claims_reports_failures_and_other_actions_do_not_move_a_door(self):
        for line in ("你记得蓝漆木门敞开着。","伙计说：“你推开了蓝漆木门。”","你没能推开蓝漆木门。",
                     "她想推开蓝漆木门。","推开蓝漆木门前先看店主。","如果守卫让开，你推开蓝漆木门。",
                     "伙计请你推开蓝漆木门。","蓝漆木门是否开着？","你拉了拉蓝漆木门。","你站在蓝漆木门前。"):
            with self.subTest(line=line):
                self.assertFalse(list(scene_doors.read_scene({"observations":line,"location":"药铺"},"药铺",{})))
        self.observe("蓝漆木门开着一条缝。")
        ctx={"当前地点":"修表铺","已见门扇":scene_doors.view(self.world,"门")}
        with self.assertRaisesRegex(ValueError,"虚掩"):
            scene_doors.validate({"observations":"蓝漆木门紧闭着。","location":"修表铺"},ctx)
        scene_doors.validate({"observations":"蓝漆木门被伙计关上了。","location":"修表铺"},ctx)

    def test_split_departure_and_safe_migration(self):
        scene="店主推开了蓝漆木门。你走回渡口。拱形石门紧闭着。"
        self.observe(scene,location="渡口",_departed_scene={"place":"修表铺","split":scene.index("你走回")})
        self.assertEqual(scene_doors.view(self.world,"修表铺"),{"修表铺":{"蓝漆木门":"敞开"},"渡口":{"拱形石门":"关闭"}})
        self.observe("你推开蓝漆木门。你抵达渔村。",location="渔村")
        self.assertNotIn("渔村",self.world["doors"])
        old={"location":"店门口","epoch":2,"memories":[
            {"text":"蓝漆木门关闭着。","source":"本次亲历 · 修表铺","epoch":1,"visible":True,"action":"old","time":13},
            {"text":"店主推开蓝漆木门。","source":"本次亲历 · 修表铺","epoch":2,"visible":False}]}
        scene_doors.migrate(old)
        scene_doors.migrate(old)
        self.assertEqual(set(old["doors"]["修表铺"]["蓝漆木门"]["seen"]),{"1"})

    def test_natural_pronoun_keeps_partial_opening_and_actor_in_the_witness(self):
        self.observe("蓝漆木门紧闭着。")
        self.observe("你伸手按住蓝漆木门，往内一送。铰链顺滑得出奇，几乎没发出声响，门扇便向里荡开一道缝，停在半开的位置。")
        fact=self.world["doors"]["修表铺"]["蓝漆木门"]["latest"]
        self.assertEqual(fact["state"],"虚掩")
        self.assertIn("你伸手按住",fact["witness"])
        self.observe("你在蓝漆木门前站定。另一扇门缓缓合上。")
        self.assertEqual(self.world["doors"]["修表铺"]["蓝漆木门"]["latest"],fact)
        draft={"location":"修表铺","observations":"蓝漆木门被你推开，铰链几乎没发出声音，门扇就停在半开的位置。"}
        scene_doors.validate(draft,{"当前地点":"修表铺","已见门扇":{"修表铺":{"蓝漆木门":"关闭"}}})
        self.assertEqual(list(scene_doors.read_scene(draft,"修表铺",{}))[-1][2],"虚掩")

    def test_normal_chat_after_restart_and_literal_book_evidence(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"door.db")):
            campaign.init()
            with campaign.connection() as db:
                state,world=campaign.game(db)
                make(state)
                world.update(location="修表铺")
                director.remember(world,{"observations":"你推开了蓝漆木门。","location":"修表铺"},0,"open")
                world["location"]="渡口"
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
            with patch("dm.deepseek.ask",side_effect=AssertionError("local witnessed history")):
                turn=str(uuid4())
                message=campaign.run(turn,"回忆修表铺的蓝漆木门上次是开着还是关着？")["messages"][-1]
                self.assertEqual(campaign.run(turn,"回忆修表铺的蓝漆木门上次是开着还是关着？")["messages"][-1]["text"],message["text"])
            self.assertIn("你推开了蓝漆木门",message["text"])
            self.assertIn(message["evidence"][0]["quote"],library.read(scene_doors.SOURCE)["text"])
            with campaign.connection() as db:
                self.assertEqual(campaign.game(db)[1]["location"],"渡口")

    def test_returning_to_the_shopfront_does_not_reset_or_duplicate_the_known_door(self):
        self.world["location"]="无冬城钟表铺"
        self.observe("蓝漆木门虚掩着。")
        self.world["location"]="无冬城钟表铺外街角"
        ctx={"当前地点":self.world["location"],"已见门扇":scene_doors.view(self.world,"沿原路回到无冬城钟表铺")}
        draft={"location":"无冬城钟表铺门前","observations":"你沿着湿石板路走回钟表铺门前。蓝漆木门此刻关着，门扇严丝合缝。"}
        with self.assertRaisesRegex(ValueError,"虚掩"):
            scene_doors.validate(draft,ctx)
        draft["observations"]="你沿原路走回钟表铺门前。蓝漆木门仍然虚掩着。"
        scene_doors.validate(draft,ctx)
        director.remember(self.world,draft,0,"return")
        self.observe("你伸手把蓝漆木门轻轻带上。")
        self.assertEqual(list(self.world["doors"]),["无冬城钟表铺"])
        self.assertEqual(self.world["doors"]["无冬城钟表铺"]["蓝漆木门"]["latest"]["state"],"关闭")

    def test_typed_note_is_grounded_in_the_finished_movement_even_if_the_dm_picked_open(self):
        obs="你伸手按在蓝漆木门上，向内一推。铰链很轻，门扇向里敞开，停在半开的位置，没有回弹。"
        note={"name":"蓝漆木门","position":"敞开","action":"你伸手按在蓝漆木门上，向内一推。","witness":"P1"}
        self.observe("蓝漆木门紧闭着。")
        self.observe(obs,door_notes=[note])
        fact=self.world["doors"]["修表铺"]["蓝漆木门"]["latest"]
        self.assertEqual((fact["state"],fact["witness"]),("虚掩",obs))
        note["witness"]="玩家猜想门开着";note["action"]="你推门"
        self.observe("店主说：“蓝漆木门敞开了。”",door_notes=[note])
        self.assertEqual(self.world["doors"]["修表铺"]["蓝漆木门"]["latest"],fact)
        shut="你伸手扶住蓝漆木门的边沿，把它轻轻往回带。门扇合拢，最后关严了。"
        note.update(position="关闭",witness=shut,action=shut.split("。")[0]+"。")
        self.observe(shut,door_notes=[note])
        self.assertEqual(self.world["doors"]["修表铺"]["蓝漆木门"]["latest"]["state"],"关闭")
        self.observe("你推开了蓝漆木门。")
        a="你伸手搭住蓝漆木门的边，轻轻往回一带。"; b="门现在关严了。"
        self.observe(a+"门扇顺着铰链合拢。\n\n"+b,door_notes=[{"name":"蓝漆木门","position":"关闭","witness":b,"action":a}])
        self.assertEqual(self.world["doors"]["修表铺"]["蓝漆木门"]["latest"]["state"],"关闭")
        halfway="你伸手搭上蓝漆木门，掌心一推。门扇朝里敞开，停在半途，你站在门槛外没有迈进去。"
        self.observe(halfway,door_notes=[{"name":"蓝漆木门","position":"敞开","witness":"P1","action":"掌心一推"}])
        self.assertEqual(self.world["doors"]["修表铺"]["蓝漆木门"]["latest"]["state"],"虚掩")
        arrival="你沿原路折回，推开钟表铺的门。\n\n你走到柜台旁，蓝漆木门向内半开着，门后是木梯。门扇没有动过。"
        unchanged={"name":"蓝漆木门","position":"虚掩","witness":"P2","action":""}
        ctx={"当前地点":"街角","已见门扇":{"修表铺":{"蓝漆木门":"虚掩"}}}
        draft={"observations":arrival,"location":"修表铺","door_notes":[unchanged]}
        scene_doors.validate(draft,ctx)
        self.assertEqual(list(scene_doors.events(draft,"街角",ctx["已见门扇"]))[-1][2],"虚掩")
