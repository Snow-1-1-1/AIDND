import copy,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from adventures.lost_mine import adventure_kennel as den
from adventures.lost_mine import adventure_lookout as guard
from dm import campaign; from dm import director; from engine import rules
from tests.test_rules import make


class KennelTests(unittest.TestCase):
    def setUp(self):
        s=self.s=rules.initial();make(s,"游侠",name="枝风",race="木精灵");make(s,"战士","companion",name="岚")
        self.w={**director.fresh_world(),"location":den.DOOR};s["scene_location"]=den.DOOR
        for c in s["party"].values():c["travel_location"]=den.DOOR
        guard.prepare(s,den.DOOR);den.prepare(s,den.DOOR)

    def chat(self,text):
        op=den.local_intent(text,self.s,self.w);self.assertIsNotNone(op,text)
        draft,out=den.execute(op,self.s,self.w);director.remember(self.w,draft,draft["minutes"],uuid4().hex)
        return draft["observations"],out

    def stairs(self):return self.chat("我独自走上东侧石阶。")

    def test_listening_success_failure_hidden_and_no_wolves_revealed(self):
        with patch("engine.checks.dice",return_value=1):a,out=self.chat("我留在洞门内侧，侧耳听听东侧。")
        self.assertNotIn("狼",a);self.assertNotIn("三",a);self.assertFalse(out)
        n=len(self.s["rolls"]);self.assertEqual(self.s["rolls"][-1]["dc"],15);self.assertTrue(self.s["rolls"][-1]["hidden"])
        with patch("engine.checks.dice",side_effect=AssertionError()):self.chat("我留在原地仔细听。")
        self.assertEqual(n,len(self.s["rolls"]));self.assertEqual(self.w["location"],den.DOOR)
        self.s=copy.deepcopy(self.s);den.record(self.s)["heard"]={}
        with patch("engine.checks.dice",return_value=20):b,_=self.chat("我侧耳倾听。")
        self.assertIn("低吼",b);self.assertNotIn("狼",b);self.assertNotIn("岩缝",b)

    def test_silenced_source_and_deaf_listener_do_not_acquire_sound_clues(self):
        self.stairs()
        hero=self.s["party"]["hero"]
        hero.update(darkvision=0,concentration="沉默术")
        self.s.setdefault("scene_positions",{})[den.ROOM]={k:0 for k in den.IDS}
        self.s["silence_areas"]=[{"place":den.ROOM,"point":[0,0,0],"until":100,"owner":"hero","owner_id":hero["id"]}]
        self.assertNotIn("低吼",den._aware(self.s,"hero",den.STEPS))
        self.s["silence_areas"].clear()
        self.assertIn("低吼",den._aware(self.s,"hero",den.STEPS))
        hero["conditions"].append("耳聋")
        self.assertNotIn("低吼",den._aware(self.s,"hero",den.STEPS))
        self.assertFalse(den.record(self.s)["heard"])

    def test_steps_sight_and_safe_bypass_roundtrip_no_xp(self):
        self.s["party"]["hero"]["darkvision"]=0
        a,_=self.stairs();self.assertNotIn("三头",a);self.assertFalse(self.s["combat"].get("active"))
        self.s["party"]["hero"]["darkvision"]=60
        a,_=self.chat("我在石阶上观察小室。");self.assertIn("三头狼",a)
        xp=self.s["party"]["hero"]["xp"];s_ids=list(self.s["enemies"])
        self.chat("我绕过小室，沿主通道前进。");self.assertEqual(self.w["location"],den.HALL)
        self.chat("我退回洞口。");self.assertEqual(self.w["location"],den.DOOR)
        self.assertEqual(xp,self.s["party"]["hero"]["xp"]);self.assertEqual(s_ids,list(self.s["enemies"]))

    def test_group_calming_permission_specific_to_actor_real_food_and_no_pet(self):
        self.chat("我们一起走上东侧石阶。")
        before=self.s["party"]["hero"]["inventory"]["口粮"]
        with patch("engine.checks.dice",return_value=1):self.chat("我安抚狼群。")
        self.assertEqual(self.s["rolls"][-1]["dc"],15)
        with patch("engine.checks.dice",side_effect=AssertionError("原样再试")):self.chat("我再安抚狼群。")
        with patch("engine.checks.dice",return_value=20):
            txt,_=self.chat("我拿一份口粮喂狼，试着安抚它们。")
        self.assertEqual(self.s["rolls"][-1]["dc"],10);self.assertIn("允许",txt)
        self.assertEqual(self.s["party"]["hero"]["inventory"]["口粮"],before-1)
        self.s=json.loads(json.dumps(self.s));self.assertFalse(den._danger(self.s,["hero"]))
        self.assertCountEqual(den._danger(self.s,["companion"]),list(den.IDS))
        self.chat("我独自走进小室。");self.assertFalse(self.s["combat"].get("active"))
        self.assertEqual(self.s["party"]["companion"]["travel_location"],den.STEPS)
        self.assertFalse(self.s.get("beast_companions"));self.assertTrue(all(den.chained(self.s,k) for k in den.IDS))

    def test_food_and_distraction_do_not_create_permission(self):
        self.stairs();s=self.s
        s["party"]["hero"]["inventory"].pop("肉干",None)
        before=copy.deepcopy(s);a,_=self.chat("我拿肉干喂狼。");self.assertIn("没有",a);self.assertEqual(s,before)
        a,_=self.chat("我把一份口粮扔到另一侧，分散它们的注意力。")
        self.assertIn("转过头",a);self.assertTrue(den._danger(s,["hero"]))
        with patch("engine.checks.dice",return_value=20):b,_=self.chat("我独自悄悄溜进小室。")
        self.assertIn("趁它们分心",b);self.assertEqual(s["rolls"][-1]["dc"],18)
        self.assertFalse(s["combat"].get("active"));self.assertTrue(all(not row.get("distracted_until") for row in den.record(s)["wolves"].values()))

    def test_enter_attack_other_party_stays_out_and_retreat(self):
        self.stairs();self.chat("我独自走进小室。")
        c=self.s["combat"];self.assertTrue(c["kennel"]);self.assertCountEqual(c["actors"],["hero",*den.IDS])
        c["index"]=c["order"].index("hero");c["budgets"]["hero"]=rules.budget_for(self.s["party"]["hero"])
        scene,_=self.chat("我退回台阶。");self.assertEqual(self.w["location"],den.STEPS);self.assertFalse(self.s["combat"].get("active"))
        self.assertIn("台阶",scene);self.assertTrue(all(self.s["enemies"][k]["hp"]==11 for k in den.IDS))

    def test_stepping_and_waiting_do_not_provoke_but_round_and_chain_are_real(self):
        self.stairs();self.chat("我站在石阶上故意挑衅狼。")
        s=self.s;c=s["combat"];a,b,d=den.IDS
        with self.assertRaisesRegex(ValueError,"链长"):rules.apply(s,[{"op":"attack","actor":a,"target":"hero","weapon":"啃咬"}])
        with self.assertRaisesRegex(ValueError,"铁链"):rules.conditions.move(s,a,{"feet":-16},[])
        rules.conditions.move(s,a,{"feet":-16},[],forced=True);self.assertEqual(s["combat"]["positions"][a],10)

        def tug(k,face):
            c=s["combat"];c["index"]=c["order"].index(k);c["budgets"][k]=rules.budget_for(s["enemies"][k])
            with patch("engine.checks.dice",return_value=face):return rules.apply(s,[{"op":"kennel","mode":"tug","actor":k}])
        tug(a,14);self.assertEqual(den.record(s)["rod"],1);self.assertEqual(s["rolls"][-1]["dc"],15)
        with self.assertRaisesRegex(ValueError,"本轮"):tug(b,20)
        self.s=s=json.loads(json.dumps(s));s["combat"]["round"]+=1
        tug(b,9);self.assertEqual(s["rolls"][-1]["dc"],10);self.assertFalse(any(den.chained(s,k) for k in den.IDS))
        self.assertTrue(den.tactics(s,b));self.assertEqual(s["party"]["hero"]["xp"],0)

    def test_npc_can_only_release_one_by_action_with_actual_presence(self):
        self.stairs();s=self.s;a,b,_=den.IDS
        gob=guard.IDS[0]
        op={"op":"kennel","mode":"release","actor":gob,"target":a}
        with self.assertRaisesRegex(ValueError,"在犬舍"):rules.apply(s,[op])
        s["enemies"][gob]["location"]=den.ROOM;rules.apply(s,[op])
        self.assertFalse(den.chained(s,a));self.assertTrue(den.chained(s,b))
        with self.assertRaisesRegex(ValueError,"地精"):rules.apply(s,[{**op,"actor":"hero","target":b}])

    def test_wolf_attacks_use_pack_tactics_and_prone_save(self):
        self.stairs();self.chat("我独自走进小室。");s=self.s;k=den.IDS[0]
        c=s["combat"];c["index"]=c["order"].index(k);s["party"]["hero"]["hp"]=s["party"]["hero"]["max_hp"]=50
        s["party"]["hero"]["effects"].append({"name":"点燃的火把","until":s["minutes"]+60})
        with patch("engine.checks.dice",side_effect=[14,16,2,2,1]):
            rules.apply(s,[{"op":"attack","actor":k,"target":"hero","weapon":"啃咬"}])
        self.assertEqual(s["rolls"][-3]["faces"],[14,16]);self.assertEqual(s["rolls"][-1]["dc"],11)
        self.assertIn("倒地",rules.effects.effect_names(s["party"]["hero"]))

    def test_unidentified_initiative_receipts_do_not_disclose_unheard_growls(self):
        hero=self.s["party"]["hero"]
        hero["conditions"].extend(["目盲","耳聋"])
        self.stairs()
        for k in den.IDS:self.s["enemies"][k]["name"]="低吼的野兽"
        scene,lines=self.chat("我独自走进小室。")
        self.assertTrue(self.s["combat"]["active"])
        rolls=" ".join(row["text"] for row in self.s["rolls"] if "先攻" in row["text"])
        for name in den.UNKNOWN:self.assertIn(name,rolls)
        self.assertNotIn("低吼",scene+" ".join(lines)+rolls)
        self.assertNotIn("狼",rolls)

    def test_companion_sees_wolves_privately_while_blind_hero_travels_with_them(self):
        from dm import party_witnesses
        hero,ally=self.s["party"]["hero"],self.s["party"]["companion"]
        hero["conditions"].append("目盲")
        ally["darkvision"]=60
        with tempfile.TemporaryDirectory() as t,patch.dict(os.environ,AIDM_SAVE=str(Path(t)/"test.db")),patch("dm.deepseek.ask",side_effect=AssertionError("local")):
            campaign.init()
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(self.w)))
            snap=campaign.run(str(uuid4()),"我们走上东侧石阶。")
            self.assertNotIn("三头狼",json.dumps(snap,ensure_ascii=False))
            with campaign.connection() as db:
                state,world=campaign.game(db)
                rows=campaign.messages(db,world["epoch"])
            self.assertEqual(den.record(state)["seen"][ally["id"]],list(den.IDS))
            self.assertNotIn(hero["id"],den.record(state)["seen"])
            self.assertIn("三头狼",str(party_witnesses.dialogue(rows,state,"companion")))
            self.assertNotIn("三头狼",str(party_witnesses.dialogue(rows,state,"hero")))
            campaign.init()
            reported=campaign.run(str(uuid4()),"我问岚刚才看见了什么？")
            self.assertIn("向枝风转述",reported["messages"][-1]["text"])
            self.assertIn("三头狼",str(reported["notebook"]))
            self.assertEqual(reported["messages"][-1]["stats"]["calls"],0)
            with campaign.connection() as db:
                saved,_=campaign.game(db)
            self.assertNotIn(hero["id"],den.record(saved)["seen"])

    def test_unaware_observer_cannot_discover_wolves_with_darkvision(self):
        self.stairs()
        hero=self.s["party"]["hero"]
        seen=den.record(self.s)["seen"]
        seen.pop(hero["id"],None)
        for condition in ("昏迷","石化"):
            hero["conditions"].append(condition)
            self.assertFalse(den.sees(self.s,"hero",den.ROOM))
            self.assertEqual(den._aware(self.s,"hero",den.ROOM),"你无法感知周围的情况。")
            self.assertNotIn(hero["id"],seen)
            hero["conditions"].remove(condition)
        self.assertTrue(den.sees(self.s,"hero",den.ROOM))

    def test_shaft_partial_no_progress_fall_and_top_boundary(self):
        self.stairs()
        with patch("engine.checks.dice",return_value=20):self.chat("我安抚狼群。")
        self.chat("我独自进入小室。");c=self.s["party"]["hero"];c["abilities"]["str"]=10;c["skills"]=[v for v in c["skills"] if v!="运动"]
        with patch("engine.checks.dice",return_value=15):scene,_=self.chat("我沿岩缝先爬10尺。")
        self.assertIn("10尺",scene)
        with patch("engine.checks.dice",return_value=7):self.assertIn("没有升高",self.chat("我继续攀爬竖井。")[0])
        hp=c["hp"]
        with patch("engine.checks.dice",side_effect=[3,2]):self.chat("我继续攀爬竖井。")
        self.assertEqual(self.s["party"]["hero"]["hp"],hp-2);self.assertIn("倒地",rules.effects.effect_names(self.s["party"]["hero"]))
        with patch("engine.checks.dice",return_value=20):self.chat("我爬上竖井。")
        self.assertEqual(self.w["location"],den.TOP)
        self.assertNotIn("克拉格",self.w["memories"][-1]["text"])

    def test_creative_actions_and_source_qualified_distraction(self):
        self.stairs();s=self.s;ctx={"当前地点":den.STEPS}
        self.assertIsNone(den.local_intent("我用动物交谈解释，远处的狼以前认识我。",s,self.w))
        self.assertIsNone(den.local_intent("如果它们安静，我才靠近。",s,self.w))
        with self.assertRaisesRegex(ValueError,"固定"):den.guard_plan(s,[{"op":"spawn","monster":"狼"}],ctx)
        act={"op":"kennel","mode":"divert","targets":list(den.IDS[:1]),"when":"success","reason":"持续用口哨声吸引注意"}
        with self.assertRaisesRegex(ValueError,"紧接"):den.guard_plan(s,[act],ctx)
        ops=[{"op":"check","actor":"hero","ability":"cha","skill":"表演","dc":12,"reason":"在石阶上用口哨招引"},act]
        den.guard_plan(s,ops,ctx)
        with patch("engine.checks.dice",return_value=20):rules.apply(s,ops)
        self.assertTrue(den.record(s)["wolves"][den.IDS[0]].get("distracted_until"))
        self.assertFalse(den.record(s)["wolves"][den.IDS[1]].get("distracted_until"))
        self.assertTrue(den._danger(s,["hero"]))

    def test_individual_food_and_visible_injury_are_not_shared(self):
        self.stairs();s=self.s;k,j,_=den.IDS
        self.chat("我把一份口粮分给靠门的那头狼。")
        self.assertTrue(den.record(s)["wolves"][k]["fed"])
        self.assertFalse(den.record(s)["wolves"][j].get("fed"))
        with patch("engine.checks.dice",return_value=1):self.chat("我试着安抚狼群。")
        self.assertEqual(s["rolls"][-1]["dc"],15)
        rules.harm(s,k,2,[],"hero")
        a,_=self.chat("我观察靠门的狼。");self.assertIn("伤口",a)
        b,_=self.chat("我观察石笋旁的狼。");self.assertNotIn("伤口",b)
        rules.harm(s,k,30,[],"hero");s=json.loads(json.dumps(s));self.s=s
        c,_=self.chat("我观察靠门的狼。");self.assertIn("倒在原来",c)
        self.assertEqual(len(den.live(s)),2)
        self.assertFalse(s["combat"].get("active"))

    def test_no_chain_check_when_no_characters_left_in_sight(self):
        self.stairs();self.chat("我站在石阶上故意挑衅狼。")
        s=self.s;k=den.IDS[0];c=s["combat"];c["positions"]["hero"]=-10
        c["index"]=c["order"].index(k)
        self.assertFalse(den.tactics(s,k))
        with self.assertRaisesRegex(ValueError,"看见角色"):rules.apply(s,[{"op":"kennel","mode":"tug","actor":k}])

    def test_freeform_movement_keeps_scene_identity_and_requires_a_real_way_past(self):
        self.stairs();ctx={"当前地点":den.STEPS,"输入":"我独自试一种新办法进入小室。"}
        draft={"observations":"你带着自己的办法走进东侧小室。","location":"克拉摩洞穴 · 犬舍内部"}
        with self.assertRaisesRegex(ValueError,"仍有敌意"):den.validate_scene(ctx,draft,self.s,[],[])
        with patch("engine.checks.dice",return_value=20):self.chat("我试着安抚狼群。")
        den.validate_scene(ctx,draft,self.s,[],[]);self.assertEqual(draft["location"],den.ROOM)
        den.observe(self.s,ctx,draft);self.assertEqual(self.s["party"]["hero"]["travel_location"],den.ROOM)
        self.assertEqual(self.s["party"]["companion"]["travel_location"],den.DOOR)

    def test_normal_chat_secret_sources_and_persistence(self):
        with tempfile.TemporaryDirectory() as t,patch.dict(os.environ,AIDM_SAVE=str(Path(t)/"test.db")),patch("dm.deepseek.ask",side_effect=AssertionError("local")):
            campaign.init()
            with campaign.connection() as db:db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(self.w)))
            ident=str(uuid4())
            with patch("engine.checks.dice",return_value=1):a=campaign.run(ident,"我留在洞门内侧，侧耳听听东侧。")
            self.assertEqual(a,campaign.run(ident,"我留在洞门内侧，侧耳听听东侧。"))
            msg=a["messages"][-1];self.assertFalse(msg["rolls"]);self.assertFalse(msg["sources"])
            self.assertNotIn("狼",msg["text"]);self.assertNotIn("犬舍",str(a["notebook"]))
            b=campaign.run(str(uuid4()),"我独自走上东侧石阶。");self.assertIn("三头狼",b["messages"][-1]["text"])
            self.assertEqual(b["location"],den.STEPS)
            with campaign.connection() as db:s,w=campaign.game(db)
            self.assertEqual([s["enemies"][k]["hp"] for k in den.IDS],[11,11,11])

if __name__=="__main__":unittest.main()
