import json
import os
import tempfile
import unittest
import uuid
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from adventures.lost_mine import adventure_delivery, adventure_road as road
from books import library
from dm import action_plans, director, planning, projection, quick_build, spell_case
from engine import checks, encounter_difficulty as difficulty, protocols, rules, rules_travel
from tools.qa_gate import character


class TableDifficultyTests(unittest.TestCase):
    def test_modes_encounter_and_projection(self):
        for mode, size, number, hp in (("raw",1,4,7),("adaptive",1,1,7),("story",1,1,5),
                                       ("hardcore",1,4,12),("adaptive",4,4,7),("adaptive",6,4,9)):
            with self.subTest(mode=mode,size=size):
                state=character()
                for i in range(1,size):
                    card=deepcopy(state["party"]["hero"])
                    card["id"]=str(i)
                    state["party"][f"ally{i}"]=card
                difficulty.set_mode(state,mode)
                for k in road.IDS:
                    rules.apply(state,[{"op":"spawn","id":k,"monster":"地精","name":"林中的"+k}])
                actors=[*state["party"],*road.IDS]
                rules.apply(state,[{"op":"start_combat","actors":actors}])
                active=[k for k in road.IDS if k in state["combat"]["order"]]
                self.assertEqual(len(active),number)
                if number==1:
                    state["scene_location"]=road.SITE
                    state.setdefault("adventure_sites",{})[road.KEY]={"roster":list(road.IDS),"source":"campaign:L122","visits":1,"spotted_by":[],"active_ambush":False}
                    self.assertTrue(all(state["enemies"][k]["withheld"] for k in road.IDS if k not in active))
                    self.assertIsNone(road.last_raider_turn(state,active[0]))
                    state["enemies"][active[0]]["status"]="dead"
                    self.assertIn("无存活地精",road.context(state,road.SITE)["现场"])
                    state["enemies"][active[0]]["status"]="alive"
                self.assertEqual(state["enemies"][active[0]]["max_hp"],hp)
                self.assertTrue(all(k in state["enemies"] for k in road.IDS))
                self.assertTrue(all(not card["awarded"] for card in state["enemies"].values()))
                for unit in projection.public_combat(state)["units"]:
                    if not unit["ally"]:self.assertTrue({"ac","hp","max_hp"}.isdisjoint(unit))
                rules.apply(state,[{"op":"end_combat"}])
                self.assertEqual(state["enemies"][active[0]]["max_hp"],7)

    def test_dying_at_the_bend_survives_loss(self):
        s=character("法师")
        s["travel"]={"hero_last":{"party":["hero"]},"routes":{}}
        road.enter(s,road.sources())
        rules.apply(s,[{"op":"start_combat","actors":["hero",*road.IDS]}])
        s["party"]["hero"].update(status="dying",hp=0)
        rules.apply(s,[{"op":"turn"}])
        self.assertFalse(s["combat"]["active"])
        self.assertEqual(s["party"]["hero"]["hp"],1)
        self.assertTrue(road.record(s)["robbed"])

    def test_two_camps_keep_the_cart_and_progress(self):
        s=character()
        refs=[library.read(k) for k in (rules_travel.PACE,rules_travel.MARCH)]
        place="无冬城 · 货车旁"
        for miles in (24,48,60):
            rules.apply(s,[{"op":"travel","days":1,"road":True,"transport":"货车","destination":"凡达林"}],refs,
                        travel_context={"origin":place,"road_origin":"无冬城 · 货车旁","road_route":"主线","road_hook":True,"request":"驾驶货车前往凡达林"})
            leg=s["travel"]["hero_last"]
            self.assertEqual(leg["route_miles"],miles)
            place=leg["location"]
            if miles==60:break
            from dm import narration
            draft={"observations":"你又走了大半天。"}
            ctx={"当前地点":place,"权威角色与战局":deepcopy(s)}
            journey_miles=road.validate_journey(draft,ctx,s)
            self.assertEqual(journey_miles,0)
            with patch.object(narration.deepseek,"ask",return_value={"ok":False,"issues":"与零里程矛盾"}) as review:
                with self.assertRaisesRegex(ValueError,"零里程"):
                    narration._review_scene(ctx,{"ops":[{"op":"rest"}]},[],s,draft,journey_miles=journey_miles)
            self.assertEqual(review.call_args.args[1]["本轮实际行车里程"],0)
            rules.apply(s,[{"op":"rest","kind":"long","overnight":True}])
            if miles==24:
                self.assertEqual(place,"无冬城 · 货车旁 · 往凡达林 24里处")
                for protected in ("无冬城","凡达林",road.SITE,"码头酒馆"):
                    road.sync_campsite(s,{"当前地点":place},{"ops":[]},{"location":protected})
                    self.assertEqual(s["road_journey"]["at"],place)
            camp="大公路 · 路边营地" if miles==24 else place+" · 路边营地"
            road.sync_campsite(s,{"当前地点":place},{"ops":[{"op":"rest"}]},{"location":camp})
            self.assertEqual(s["road_journey"]["at"],camp)
            self.assertEqual(adventure_delivery.ledger(s)["location"],camp)
            self.assertEqual(s["scene_location"],camp)
            place=camp
        self.assertEqual(place,road.SITE)
        ledger=deepcopy(adventure_delivery.ledger(s))
        road.sync_campsite(s,{"当前地点":place},{"ops":[]},{"location":"三猪小径 · 西北小径"})
        self.assertEqual(adventure_delivery.ledger(s),ledger)
        self.assertEqual(s["minutes"],3120)

    def test_markdown_evidence_and_level_one_style(self):
        from books import handbook
        ref={"id":"campaign:L502","title":"巴森","text":"巴森说：「**补给品**已经收到」。"}
        quote='巴森说："补给品已经收到"'
        for row in (handbook.exact_clause(ref,quote),handbook.proof([{"id":ref["id"],"quote":quote}],[ref])[0]):
            self.assertIn(row["quote"],ref["text"])
            self.assertIn("**",row["quote"])
        for job in ("圣武士","游侠"):
            result=quick_build.commit_creation("",rules.initial(),{},{"actor":"hero","class":job,"selection":{"style":["防御"]}})
            self.assertIn("2 级才选择战斗风格",result["fixed_reply"])

    def test_build_ancestry_and_grounded_evidence(self):
        for ancestry in ("紫晶","紫晶龙","紫水晶龙","红龙"):
            s=rules.initial()
            op=dict(op="create",actor="hero",name="星石",race="宝石龙裔",background="士兵",selection={"ancestry":[ancestry]},complete_choices=True,**{"class":"战士"})
            reply=quick_build.commit_creation("其余默认",s,director.fresh_world(),op)
            if ancestry=="红龙":
                self.assertIn("蓝宝石龙",reply["fixed_reply"])
            else:
                self.assertIn("紫水晶龙",str(s["party"]["hero"].get("choices")))
                for row in reply["evidence"]:
                    self.assertIn(row["quote"],library.read(row["id"])["text"])

    def test_narrated_opponents_enter_initiative_and_empty_slots_decline(self):
        text="对他们释放燃烧之手"
        state=character("法师")
        card=state["party"]["hero"]
        for book in (card,card["spellbooks"]["法师"]):
            for field in ("spells","prepared"):
                if "燃烧之手" not in book[field]:book[field].append("燃烧之手")
        ctx=director.context(text,[],state,director.fresh_world(),[],"")
        ctx.update(protocol_intents=["combat"],operation_choices=[{"match":{"op":"cast","spell":"燃烧之手"},"count":1}])
        ctx["近期对话"]=[{"role":"assistant","text":"两名强盗拔刀拦住了去路。"}]
        self.assertIn("start_combat",protocols.assemble(state,{"输入":text}))
        ops=[{"op":"spawn","id":k,"monster":"Bandit","name":"路边强盗"} for k in ("a","b")]+[{"op":"start_combat","actors":["a","b","hero"]}]
        def plan_op(ctx,feedback):
            self.assertFalse(feedback,feedback)
            return {"ops":ops}
        with patch.object(planning,"plan_ops",side_effect=plan_op):
            _,after,_,_=action_plans.apply_plan(ctx,state,[])
        self.assertTrue(after["combat"]["active"])
        card["slots"]=[0]
        ctx.update(输入="再放一次燃烧之手",operation_choices=[],protocol_intents=[])
        with patch.object(planning,"plan_ops",return_value={"ops":[]}) as planner:
            plan,after,_,_=action_plans.apply_plan(ctx,state,[])
        self.assertEqual(planner.call_count,1)
        self.assertIn("法术位",plan["unrolled"])
        self.assertIs(after,state)

    def test_mage_armor_during_standoff(self):
        from tests.test_rules import make
        state=rules.initial()
        card=make(state,spells=["法师护甲"],prepared=["法师护甲"])
        slots=card["slots"][0]
        ctx=director.context("先给自己用个法师护甲",[],state,director.fresh_world(),[],"")
        ctx.update(protocol_intents=["combat"],近期对话=[{"role":"assistant","text":"两名强盗拔刀拦住去路。"}])
        op={"op":"cast","spell":"法师护甲","target":"hero"}
        with patch.object(planning,"plan_ops",return_value={"ops":[op]}) as planner:
            _,after,_,_=action_plans.apply_plan(ctx,state,[])
        self.assertEqual(planner.call_count,1)
        self.assertFalse(after["combat"].get("active"))
        hero=after["party"]["hero"]
        self.assertEqual(hero["slots"][0],slots-1)
        self.assertIn("法师护甲",[e["name"] for e in hero["effects"]])
        ctx["输入"]="再放一次法师护甲"
        with patch.object(planning,"plan_ops",return_value={"ops":[op]}) as planner:
            result,unchanged,_,_=action_plans.apply_plan(ctx,after,[])
        self.assertIn("未消耗法术位",result["unrolled"])
        self.assertEqual(planner.call_count,1)
        self.assertEqual(unchanged["party"]["hero"]["slots"],hero["slots"])

    def test_spent_action_explains_remaining_choices(self):
        s=character()
        rules.apply(s,[{"op":"spawn","monster":"地精","id":"foe"},{"op":"start_combat","actors":["hero","foe"]}])
        combat=s["combat"]
        combat["index"]=combat["order"].index("hero")
        combat["budgets"]["hero"].update(action=0,feet=15,bonus=1)
        for text,op in (("再砍身边这只",{"op":"attack","target":"foe","weapon":"长剑"}),
                        ("我举盾防御",{"op":"use","name":"举盾防御"})):
            ctx=director.context(text,[],s,director.fresh_world(),[],"")
            with patch.object(planning,"plan_ops",return_value={"ops":[op]}) as planner:
                answer,_,_,_=action_plans.apply_plan(ctx,s,[])
            self.assertEqual(planner.call_count,1)
            self.assertIn("15 尺",answer["unrolled"])
            self.assertIn("结束回合",answer["unrolled"])

    def test_story_damage_and_first_round_criticals(self):
        from engine.damage import harm
        state=character()
        rules.apply(state,[{"op":"spawn","monster":"地精","id":"foe"},{"op":"start_combat","actors":["hero","foe"]}])
        difficulty.set_mode(state,"adaptive")
        self.assertTrue(difficulty.suppress_critical(state,"foe","hero"))
        state["combat"]["round"]=2
        self.assertFalse(difficulty.suppress_critical(state,"foe","hero"))
        difficulty.set_mode(state,"story")
        self.assertTrue(difficulty.suppress_critical(state,"foe","hero"))
        self.assertEqual(harm(state,"hero",5,[],"foe"),3)

    def test_settings_routes_chat_and_reload(self):
        from app import app
        from dm import table_service
        from fastapi.testclient import TestClient
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,AIDM_SAVE=str(Path(temp)/"game.sqlite3")):
            table_service.shutdown()
            try:
                with TestClient(app,base_url="http://localhost") as client:
                    table=client.post("/api/tables",json={"campaign_id":"lost_mine"}).json()
                    url="/api/tables/"+table["id"]
                    self.assertEqual(client.get(url+"/game").json()["combat_difficulty"],"adaptive")
                    self.assertEqual(client.post(url+"/settings",json={"combat_difficulty":"hardcore"}).json()["combat_difficulty"],"hardcore")
                    self.assertEqual(client.post(url+"/settings",json={"combat_difficulty":"unknown"}).status_code,422)
                    result=client.post(url+"/turn",json={"id":str(uuid.uuid4()),"text":"把战斗难度调成轻松剧情"}).json()
                    self.assertEqual(result["messages"][-1]["stats"]["calls"],0)
                    self.assertEqual(client.get(url+"/game").json()["combat_difficulty"],"story")
                    self.assertEqual(client.get("/api/game").json()["combat_difficulty"],"raw")
            finally:
                table_service.shutdown()
