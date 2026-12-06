import json
import unittest
from unittest.mock import patch
from engine import rules; from engine import rules_hiding as hide; from dm import quick_build; from books import library
from tests.test_rules import make


class HidingTests(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial();make(self.s,"游荡者",race="木精灵",name="青枝")
        make(self.s,"战士","companion",race="人类",name="碧石")
        self.s["scene_location"]="林间演武场"
        for c in self.s["party"].values():c["travel_location"]=self.s["scene_location"]
        rules.apply(self.s,[{"op":"spawn","id":"east","monster":"地精","name":"东哨"},{"op":"spawn","id":"west","monster":"地精","name":"西哨"}])
        self.s["scene_positions"]={self.s["scene_location"]:{"hero":0,"companion":5,"east":20,"west":-20}}
        self.foliage="你身旁的灌木枝叶遮挡了视线，造成轻度遮蔽。"
        self.woods=self.ctx(self.foliage)

    def ctx(self,text,**extra):
        m={"role":"assistant","text":text,"scene_place":self.s["scene_location"],"observation":True,"action_id":"s1",
           "scene_offset":0,"witnessed_for":{"hero":self.s["party"]["hero"]["id"]},**extra}
        return {"hide_witnesses":hide.witnesses([m],self.s,self.s["scene_location"])}

    def act(self,op,ctx=None):
        return rules.apply(self.s,[{"op":"hiding",**op}],travel_context=ctx or {})

    def test_full_source_and_printed_character_aliases(self):
        for ref,phrase in [(hide.WOOD,"野性面具"),(hide.FOOT,"天生善匿"),(hide.HIDE,"固定"),(hide.ACTION,"隐匿"),(hide.VISION,"轻度遮蔽"),(hide.ATTACK,"暴露"),(hide.TIE,"平局")]:
            self.assertIn(phrase,"".join(library.read(ref)["text"].split()))
        for race,target in [("野精灵","木精灵"),("绿精灵","木精灵"),("森林精灵","木精灵"),("毛腿半身人","轻足半身人"),("高挑半身人","轻足半身人")]:
            op=quick_build.parse(f"请为主角「旅客」建卡：种族为{race}，职业为游荡者，背景为士兵。其余按手册快速建卡。")
            self.assertEqual(op["race"],target)
            s=rules.initial();c=make(s,"游荡者",race=race);self.assertEqual(c["race"],target)

    def test_only_firsthand_actual_local_light_obscuration(self):
        for ctx in ({},self.ctx(self.foliage,role="user"),self.ctx(self.foliage,scene_place="隔壁"),self.ctx(self.foliage,witnessed_for={"hero":"前任"}),
                    self.ctx(self.foliage,scene_relay=True),self.ctx("“你身旁的灌木足以遮挡视线。”"),
                    self.ctx("如果你身旁出现薄雾，可能可以藏起来。"),self.ctx("远处的森林里正下着大雨。"),
                    self.ctx("你身旁有几株灌木，但没有遮挡视线。"),self.ctx("你身旁有一株小树。")):
            with self.subTest(ctx=ctx),self.assertRaises(ValueError):self.act({"cover":"natural","witness":self.foliage},ctx)
        with patch("engine.checks.dice",return_value=19):out=self.act({"cover":"natural"},self.woods)
        self.assertNotIn("东哨","".join(out));self.assertTrue(hide.hidden_from(self.s,"hero","east"))
        self.assertNotIn("地精",self.s["hiding"]["hero"]["ground"]["proof"]["line"])
        with self.assertRaises(ValueError):self.act({"cover":"natural"},self.woods)

    def test_blindsense_locates_without_seeing_or_revealing(self):
        with patch("engine.checks.dice",return_value=19):self.act({"cover":"natural"},self.woods)
        observer=self.s["party"]["companion"]
        points=self.s["scene_positions"][self.s["scene_location"]]
        for level,distance,deaf,located in ((13,5,False,False),(14,10,False,True),(14,11,False,False),(14,5,True,False)):
            observer["class_levels"]={"游荡者":level}
            observer["conditions"]=["耳聋"] if deaf else []
            points["companion"]=distance
            self.assertTrue(hide.hidden_from(self.s,"hero","companion"))
            if located:
                self.assertFalse(hide.guessed_wrong(self.s,"companion","hero",{}))
            else:
                with self.assertRaises(ValueError):hide.guessed_wrong(self.s,"companion","hero",{})
        observer["conditions"]=[]
        receipt=hide.checkpoint("同伴用听声辨位",self.s,{"location":self.s["scene_location"]},[])
        self.assertIn("0 尺",receipt["fixed_reply"])
        self.assertNotIn("青枝",receipt["fixed_reply"])
        self.assertEqual(receipt["evidence"][0]["id"],"phb:r96-1422")
        with patch.object(rules.silence,"sound_reaches",return_value=False):
            self.assertFalse(hide.hears_position(self.s,"companion","hero"))

    def test_light_cover_does_not_give_other_races_native_hide_heavy_works(self):
        self.s["party"]["hero"]["race"]="高等精灵"
        with self.assertRaises(ValueError):self.act({"cover":"natural"},self.woods)
        with patch("engine.checks.dice",return_value=18):self.act({"cover":"heavy"},self.ctx("这里的浓雾笼罩着你，造成重度遮蔽。"))
        self.assertTrue(hide.hidden_from(self.s,"hero","east"))
        hide.refresh(self.s,self.ctx("这里雾气已经散去，眼前恢复清晰。")["hide_witnesses"])
        self.assertFalse(hide.hidden_from(self.s,"hero","east"))

    def test_all_observers_compare_same_dex_roll_and_secret_outcomes_survive_reload(self):
        self.s["enemies"]["west"]["abilities"]["wis"]=30
        with patch("engine.checks.dice",return_value=9) as roll:self.act({"cover":"natural"},self.woods)
        self.assertEqual(roll.call_count,1);self.s=json.loads(json.dumps(self.s))
        self.assertTrue(hide.hidden_from(self.s,"hero","east"));self.assertFalse(hide.hidden_from(self.s,"hero","west"))
        self.assertTrue(all(x["hidden"] for x in self.s["rolls"] if x.get("check_actor") in {"east","west"}))

    def test_lightfoot_needs_larger_present_body_between_real_observer_and_actor(self):
        h=self.s["party"]["hero"];h.update(race="轻足半身人",size="小型")
        for screen in ["我想象的熊","hero","west"]:
            with self.assertRaises(ValueError):self.act({"cover":"creature","screen":screen})
        self.s["party"]["companion"]["travel_location"]="镇上"
        with self.assertRaises(ValueError):self.act({"cover":"creature","screen":"companion"})
        self.s["party"]["companion"]["travel_location"]=self.s["scene_location"]
        with patch("engine.checks.dice",return_value=19):self.act({"cover":"creature","screen":"companion"})
        self.assertTrue(hide.hidden_from(self.s,"hero","east"));self.assertFalse(hide.hidden_from(self.s,"hero","west"))
        self.assertFalse(hide.hidden_from(self.s,"hero","companion"))
        self.s["scene_positions"][self.s["scene_location"]]["companion"]=30;hide.refresh(self.s)
        self.assertFalse(hide.hidden_from(self.s,"hero","east"))

    def test_tie_rules_for_new_attempt_and_active_search(self):
        with patch("engine.checks.dice",return_value=17):self.act({"cover":"natural"},self.woods)
        row=self.s["hiding"]["hero"];self.assertTrue(hide.hidden_from(self.s,"hero","east"))
        with patch.object(hide,"_roll",return_value=row["total"]):out=self.act({"actor":"east","mode":"search","target":"hero"})
        self.assertFalse(out);self.assertTrue(hide.hidden_from(self.s,"hero","east"))
        with patch.object(hide,"_roll",return_value=row["total"]+1):self.act({"actor":"east","mode":"search","target":"hero"})
        self.assertFalse(hide.hidden_from(self.s,"hero","east"))
        hide.reveal(self.s,"hero")
        with patch.object(hide,"_roll",return_value=15):self.act({"cover":"natural"},self.woods)
        self.assertFalse(hide.hidden_from(self.s,"hero","east"))

    def test_explicit_screen_witness_without_positions_and_observer_on_other_side(self):
        self.s["party"]["hero"].update(race="轻足半身人",size="小型")
        self.s["scene_positions"].clear()
        op={"cover":"creature","screen":"companion"}
        with self.assertRaises(ValueError):self.act(op,self.ctx("碧石和东哨都在这里。"))
        ctx=self.ctx("碧石紧贴在你身旁，站在你和东哨之间，挡住了东哨看向你的视线。")
        with patch("engine.checks.dice",return_value=19):self.act(op,ctx)
        self.assertTrue(hide.hidden_from(self.s,"hero","east"));self.assertFalse(hide.hidden_from(self.s,"hero","west"))
        self.s=json.loads(json.dumps(self.s))
        hide.observe_turn(self.s,"我等着。",{"observations":"碧石走开了。"})
        self.assertFalse(hide.hidden_from(self.s,"hero","east"))

    def test_current_special_senses_and_reveal_on_observed_noise(self):
        self.s["enemies"]["east"]["blindsight"]=30
        with patch("engine.checks.dice",return_value=18):self.act({"cover":"natural"},self.woods)
        self.assertFalse(hide.hidden_from(self.s,"hero","east"));self.assertTrue(hide.hidden_from(self.s,"hero","west"))
        hide.observe_turn(self.s,"我如果高喊会怎样？",{"observations":"你没有发出声音。"})
        self.assertTrue(hide.hidden_from(self.s,"hero","west"))
        self.s["enemies"]["west"]["conditions"].append("耳聋")
        hide.observe_turn(self.s,"我大声喊出警告。",{"observations":"你大声喊出警告。"})
        self.assertTrue(hide.hidden_from(self.s,"hero","west"))
        self.s["enemies"]["west"]["conditions"].remove("耳聋");hide.observe_turn(self.s,"我大声喊出警告。",{"observations":"你大声喊出警告。"})
        self.assertFalse(hide.hidden_from(self.s,"hero","west"))

    def test_invisibility_hiding_rechecks_live_truesight_range(self):
        rules.apply(self.s,[{"op":"spawn","id":"watcher","monster":"六臂蛇魔"}])
        points=self.s["scene_positions"][self.s["scene_location"]]
        points["watcher"]=121
        self.s["party"]["hero"]["conditions"].append("隐形")
        with patch("engine.checks.dice",return_value=20):self.act({"cover":"invisible"})
        self.assertTrue(hide.hidden_from(self.s,"hero","watcher"))
        self.s["scene_positions"][self.s["scene_location"]]["watcher"]=120
        self.assertFalse(hide.hidden_from(self.s,"hero","watcher"))
        hide.refresh(self.s)
        self.s=json.loads(json.dumps(self.s))
        self.s["scene_positions"][self.s["scene_location"]]["watcher"]=121
        self.assertFalse(hide.hidden_from(self.s,"hero","watcher"))
        self.assertTrue(hide.hidden_from(self.s,"hero","west"))

    def test_change_in_live_weather_must_be_observed_not_quoted_or_hypothetical(self):
        with patch("engine.checks.dice",return_value=18):self.act({"cover":"natural"},self.ctx("这里的大雨模糊了视线。"))
        for line in ("“这里雨已经停了。”", "如果这里雨已经停了，就能看清。"):
            hide.observe_turn(self.s,"我留意天气。",{"observations":line})
            self.assertTrue(hide.hidden_from(self.s,"hero","east"))
        hide.observe_turn(self.s,"我留意天气。",{"observations":"这里雨已经停了。"})
        self.assertFalse(hide.hidden_from(self.s,"hero","east"))

    def test_smaller_or_dead_screen_no_longer_masks_view(self):
        self.s["party"]["hero"].update(race="轻足半身人",size="小型")
        with patch("engine.checks.dice",return_value=19):self.act({"cover":"creature","screen":"companion"})
        self.s["party"]["companion"]["size"]="小型"
        self.assertFalse(hide.hidden_from(self.s,"hero","east"))
        self.s["party"]["companion"].update(size="中型",status="dead")
        self.assertFalse(hide.hidden_from(self.s,"hero","east"))

    def test_guessed_location_real_attack_cost_and_reveal_on_miss(self):
        with patch("engine.checks.dice",return_value=16):self.act({"cover":"natural"},self.woods)
        self.assertEqual(hide.attack_distance(self.s,"east","hero",{"guess_point":5}),15)
        with self.assertRaises(ValueError):hide.attack_distance(self.s,"east","hero",{})
        hp=self.s["party"]["hero"]["hp"];out=[]
        got=rules.d20(self.s,out,"搜寻者攻击",4,12,actor_key="east",target_key="hero",attack=True,context={"guess_point":5})
        self.assertFalse(got[0]);self.assertEqual(self.s["party"]["hero"]["hp"],hp);self.assertNotIn("青枝","".join(out))
        with patch("engine.checks.dice",return_value=1):
            got=rules.d20(self.s,out,"藏身者攻击",2,20,actor_key="hero",target_key="east",attack=True)
        self.assertFalse(got[0]);self.assertEqual(self.s["rolls"][-1]["advantage"],1);self.assertNotIn("hero",self.s["hiding"])

    def test_actions_use_existing_initiative_and_cheating_never_grants_hide(self):
        self.s["party"]["hero"]["class_levels"]["游荡者"]=2
        rules.apply(self.s,[{"op":"start_combat","actors":["hero","east"],"positions":{"hero":0,"east":20}}])
        battle=self.s["combat"];battle["index"]=battle["order"].index("hero")
        with patch("engine.checks.dice",return_value=18):self.act({"cover":"natural","action":"bonus"},self.woods)
        self.assertEqual(self.s["combat"]["budgets"]["hero"]["action"],1)
        self.assertEqual(self.s["combat"]["budgets"]["hero"]["bonus"],0)
        self.act({"mode":"end"});self.assertNotIn("hero",self.s["hiding"])
        with self.assertRaises(ValueError):self.act({"cover":"natural","action":"bonus"},self.woods)
        with self.assertRaises(ValueError):rules.apply(self.s,[{"op":"effect","name":"成功躲藏","source":hide.WOOD}],[library.read(hide.WOOD)])
