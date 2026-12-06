import json,unittest
from pathlib import Path
from unittest.mock import patch
from dm import deepseek
from dm import director
from dm import scene_position as p


class StationaryScenes(unittest.TestCase):
    def test_speaker_placement_uses_settled_distance(self):
        from tests.test_message_spell import setup
        state=setup()
        ctx={"权威角色与战局":{"交谈对象编号":"scout","这次交谈的双方":["山茶","巡哨"]}}
        scene={"observations":"巡哨在你脚边缩着脖子。"}
        with self.assertRaisesRegex(ValueError,"15尺"):p.validate(scene,ctx,state)
        p.validate({"observations":"巡哨说：“要是我蹲在你脚边呢？”"},ctx,state)
        state["scene_positions"]["庭院"]["scout"]=5
        p.validate(scene,ctx,state)
        del state["scene_positions"]["庭院"]["scout"]
        self.assertIsNone(p.speaker_distance(ctx,state))

    def validate(self,text,scene,*,place="洞外",before=None,after=None):
        original={"party":{"hero":{"name":"阿黛"}},"scene_location":"洞外"} if before is None else before
        ctx={"输入":text,"当前地点":"洞外","世界档案":[],"资料摘录":[],"权威角色与战局":original}
        director._validate_scene({"observations":scene,"location":place,"memories":[]},ctx,after)

    def test_real_leaf_regression_and_named_hero(self):
        # Actual reply from the isolated lookout replay.
        for line in ("你从脚边拾起一片干枯的叶子，走到溪边，弯腰把它轻轻搁在水面上。",
                     "你迈步靠近水边，终于够得到溪水。","阿黛沿着溪岸走到水边。","你从原处走到溪边。"):
            with self.subTest(line=line),self.assertRaisesRegex(ValueError,"没有实际位移"):
                self.validate("我站在原处，将枯叶轻轻放到溪面。",line)

    def test_still_here_does_not_move_map_or_other_player(self):
        with self.assertRaisesRegex(ValueError,"保留地点"):
            self.validate("我留在原地听声音。","你听见一阵轻响。",place="溪流东岸")
        for text in ("我让同伴留在原地，自己前进。","要是我站在原处，会听得见吗？",
                     "我提醒守卫“留在原地”，然后走向溪流。","我走到溪边，然后留在原地观察。"):
            self.assertFalse(p.constraint(text),text)
        self.validate("我留在原地。","你的同伴俯身拾起一片枯叶，走到溪边。")
        self.validate("我留在原地。","你看到那名守卫绕出树丛，走到溪边。")

    def test_arms_items_dialogue_choices_negation_and_approach(self):
        for line in ("你站在原处，俯身伸手；叶子落在溪面上。","你抛出叶子，看着叶子靠近溪边。",
                     "你把右手移到身侧，水声逐渐靠近。","“你走到溪边来。”守卫说。你没有迈步。",
                     "你不用走到溪边也能判断水流方向。","你可以选择：走到溪边，或留在原处。",
                     "走到溪边看看，还是留在这里？","你向后退开两步。"):
            with self.subTest(line=line):self.validate("我不靠近。",line)
        with self.assertRaisesRegex(ValueError,"位置"):self.validate("我不靠近，只把小石子掷过去。","你悄悄地走近了对方。")

    def test_reach_throw_and_vertical_drop_are_distinct(self):
        text="我站在原处，把这封信递给对方。"
        with self.assertRaisesRegex(ValueError,"横向距离"):self.validate(text,"双方相距三步，你伸手够不到，便松手让信落到他手里。")
        with self.assertRaisesRegex(ValueError,"玩家选择伸手"):self.validate(text,"你把信抛给对方。")
        self.validate(text,"你伸手够不到。要不要抛给她？")
        self.validate(text,"你把信递给守卫。守卫转身把信抛给同伴。")
        self.validate("我站在原处，把石子放到井水里。","井水在手的正下方，你的指尖够不到，松手让石子落入井水。")
        toss="我站在原处，把银币抛向木桶。"
        self.validate(toss,"你扬手抛出银币，它碰到桶沿，掉到了地上。")
        with self.assertRaisesRegex(ValueError,"投掷"):self.validate(toss,"你把银币递向木桶，松手让它落到桶底。")

    def test_actual_displacement_is_per_hero(self):
        text="我留在原地，全力挡住冲撞。"
        def state(hero,other):
            return {"party":{"hero":{}},"scene_location":"洞外","combat":{"active":True,"positions":{"hero":hero,"guard":other}}}
        self.validate(text,"你后退一步。",before=state(5,20),after=state(0,20))
        with self.assertRaisesRegex(ValueError,"位置"):self.validate(text,"你迈步向前。",before=state(5,20),after=state(5,0))
        with self.assertRaisesRegex(ValueError,"位置"):self.validate(text,"你迈步向前。",before=state(5,20),after=state(5,20))

    def test_hearing_context_and_sources_survive_short_observation_protocol(self):
        text="我站在原处，分辨左右两侧的声响，看看风从哪里来。"
        self.assertTrue(director.ordinary_survey(text,{}))
        self.assertIn("声源",p.guidance(text)["玩家指定的观察位置"])
        ref={"id":"campaign:L289","kind":"campaign","text":"原页","title":"现场"}
        ctx={**p.guidance(text),"输入":text,"权威角色与战局":{"party":{},"minutes":5,"洞口当前实况":{"本人辨认过岗哨":False}},"资料摘录":[ref]}
        reduced=director.survey_context(ctx)
        self.assertEqual(reduced["资料摘录"],[ref]);self.assertIn("洞口当前实况",reduced["权威角色与战局"])
        self.assertFalse(director.ordinary_survey("我站在原处施放法术，看看风从哪里来。",{}))

    def test_repair_precedes_journal_and_uses_existing_settlement(self):
        q="我站在原处，观察溪水。"
        ctx={"输入":q,"当前地点":"洞外","近期对话":[],"世界档案":[],"玩家选择的路线":"沿用","权威角色与战局":{"party":{},"minutes":0},"资料摘录":[]}
        incorrect={"location":"洞外","observations":"你走到溪边。","minutes":0,"memories":[{"kind":"event","topic":"走到水边","text":"你走到溪边。","source":"现场","audience":"hero","witness":"P1"}]}
        correct={"location":"洞外","observations":"你站在原位，看着叶片飘开。","minutes":0,"memories":[]}
        with patch.object(deepseek,"ask",side_effect=[incorrect,correct]) as ask:
            ans=director.resolve(ctx,{"ops":[]},[],[],{"party":{}})
        self.assertEqual(ask.call_count,2);self.assertEqual(ans["observations"],correct["observations"])
        self.assertFalse(ans["memories"])


if __name__=="__main__":unittest.main()
