import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from adventures.lost_mine import adventure_road as road
from adventures.lost_mine import adventure_trail as trail
from dm import campaign
from dm import director
from engine import rules
from tests.test_rules import make


def camp(companion=True,wagon=False):
    s=rules.initial();make(s,"战士",name="茴")
    if companion:make(s,"战士","companion",name="洛岚")
    w={**director.fresh_world(),"location":road.SITE}
    s["travel"]={"march":{},"routes":{},"hero_last":{"party":list(s["party"]),"location":road.SITE}}
    road.enter(s,road.sources(),wagon=wagon)
    for k in road.IDS[:3]:rules.harm(s,k,100,[],"hero")
    s["enemies"][road.IDS[-1]]["status"]="escaped"
    road.record(s)["active_ambush"]=False
    return s,w


class TrailTests(unittest.TestCase):
    def setUp(self):self.s,self.w=camp()

    def chat(self,txt):
        intent=trail.local_intent(txt,self.s,self.w)
        self.assertTrue(intent,txt)
        d,out=trail.execute(intent,self.s,self.w)
        director.remember(self.w,d,d["minutes"],str(uuid4()))
        return d["observations"],out

    def find(self):
        with patch("engine.checks.dice",return_value=2):self.chat("我检查伏击现场，辨认脚印。")

    def test_inspect_detail_check_no_optional_movement_and_repeat(self):
        for die,details in [(1,False),(20,True)]:
            self.s,self.w=camp()
            before=len(self.s["rolls"])
            with patch("engine.checks.dice",return_value=die):obs,public=self.chat("我只检查周围的踪迹，暂不追赶。")
            self.assertIn("小径",obs);self.assertEqual("两具" in obs,details)
            self.assertFalse(public);self.assertEqual(self.w["location"],road.SITE)
            self.assertEqual(len(self.s["rolls"]),before+1)
            self.chat("我再次辨认足迹。")
            self.assertEqual(len(self.s["rolls"]),before+1)
        self.s,self.w=camp()
        self.s["enemies"][road.IDS[-1]].update(status="alive",hp=7)
        self.assertIsNone(trail.local_intent("我查看路边的足迹。",self.s,self.w))
        self.assertIsNone(trail.local_intent("我施法在空中沿小径飞过。",self.s,self.w))

    def test_choose_leader_first_and_limited_solo_travel(self):
        self.find();before=self.s["minutes"]
        scene,_=self.chat("沿着小径前进。")
        self.assertIn("谁走",scene);self.assertEqual(self.s["minutes"],before)
        scene,_=self.chat("我领队，沿小径只走五分钟。")
        self.assertEqual(self.s["minutes"]-before,5);self.assertNotIn("圈套",scene)
        self.assertEqual(trail.record(self.s)["traps"],{})
        with patch("engine.checks.dice",return_value=1):
            self.chat("我独自继续前进，让同伴留在原处。")
        self.assertEqual(self.s["minutes"]-before,10)
        self.assertEqual(self.s["party"]["companion"]["travel_location"],trail.PATH+"0.25英里处")
        self.assertIn("束缚",rules.effects.effect_names(self.s["party"]["hero"]))
        self.assertNotIn("束缚",rules.effects.effect_names(self.s["party"]["companion"]))
        self.assertIn("不在",self.chat("让洛岚在前面继续前进。")[0])
        self.assertEqual(self.s["minutes"]-before,10)
        self.s=json.loads(json.dumps(self.s))
        scene,_=self.chat("我想小心地托住同伴，割断绳索。")
        self.assertIn("还缺",scene)
        hp=self.s["party"]["hero"]["hp"]
        with patch("engine.checks.dice",return_value=2):scene,_=self.chat("我用长剑割断绳索。")
        self.assertNotIn("束缚",rules.effects.effect_names(self.s["party"]["hero"]))
        self.assertEqual(self.s["party"]["hero"]["hp"],hp-2)

    def test_passive_snare_requires_search_pit_does_not_and_milestone(self):
        self.find()
        c=self.s["party"]["hero"]
        c["skills"]=list(set(c["skills"]+["察觉"]));c["abilities"]["wis"]=18
        hp=self.s["party"]["companion"]["hp"];other_xp=self.s["party"]["companion"]["xp"];xp=c["xp"]
        with patch("engine.checks.dice",side_effect=AssertionError("达到被动门槛不该掷骰")):
            scene,_=self.chat("我独自沿小径前进，一边搜寻陷阱。")
            self.assertIn("发现了圈套",scene);self.assertNotIn("陷坑",scene)
            self.assertIn("挡在",self.chat("继续前进。")[0])
            self.chat("我绕开圈套。")
            scene,_=self.chat("继续前进。");self.assertIn("发现了陷坑",scene)
            self.chat("我从旁边绕过陷坑。")
            scene,public=self.chat("沿小径走到尽头。")
            self.assertEqual(self.w["location"],trail.ENTRANCE)
            self.assertIn("溪",scene);self.assertEqual(self.s["minutes"],100)
            self.assertEqual(c["xp"],xp+75);self.assertEqual(len([x for x in public if "75" in x]),1)
            self.assertEqual((self.s["party"]["companion"]["hp"],self.s["party"]["companion"]["xp"]),(hp,other_xp))
            self.s=json.loads(json.dumps(self.s))
            self.chat("我沿原路返回弯道。")
            self.assertEqual(self.s["minutes"],200)
            self.chat("我独自沿小径走到窝点。")
            self.assertEqual(self.w["location"],trail.ENTRANCE)
            self.assertEqual(self.s["party"]["hero"]["xp"],xp+75)

    def test_leading_companion_pit_fall_and_climb_without_new_check(self):
        self.find()
        h=self.s["party"]["hero"];c=self.s["party"]["companion"];hero_hp=h["hp"]
        hp=c["hp"]
        with patch("engine.checks.dice",side_effect=[1,20]):
            scene,_=self.chat("洛岚领队，沿小径前进。")
        self.assertIn("及时闪过",scene)
        with patch("engine.checks.dice",side_effect=[1,1,4]):
            scene,_=self.chat("继续前进。")
        self.assertIn("落入",scene)
        self.assertEqual(c["hp"],hp-4);self.assertEqual(h["hp"],hero_hp)
        self.assertIn("倒地",rules.effects.effect_names(c))
        self.assertNotIn("倒地",rules.effects.effect_names(h))
        with patch("engine.checks.dice",side_effect=AssertionError("坑壁无检定")):
            scene,_=self.chat("让洛岚从陷坑爬出来。");self.assertIn("出来",scene)
        self.assertTrue(trail.record(self.s)["traps"]["陷坑"]["open"])
        self.assertEqual(trail.record(self.s)["pending"]["state"],"seen")

    def test_declared_slow_fall_prevents_damage_but_leaves_monk_in_pit(self):
        self.find()
        hero=self.s["party"]["hero"]
        hero["class_levels"]={"武僧":4}
        hp=hero["hp"]
        with patch("engine.checks.dice",side_effect=[1,20]):
            self.chat("我领队，沿小径前进。")
        with patch("engine.checks.dice",side_effect=[1,1,5]):
            scene,out=self.chat("继续前进，如果我摔下去就用轻身坠。")
        self.assertIn("落入",scene)
        self.assertTrue(any("减免 5 点" in row for row in out))
        self.assertEqual(hero["hp"],hp)
        self.assertNotIn("倒地",rules.effects.effect_names(hero))
        self.assertEqual(trail.record(self.s)["pending"]["state"],"fallen")

    def test_fall_choice_after_damage_die_survives_reload(self):
        self.find()
        hero=self.s["party"]["hero"]
        hero["class_levels"]={"武僧":4}
        hp=hero["hp"]
        with patch("engine.checks.dice",side_effect=[1,20,1,1,5]):
            self.chat("我领队，沿小径前进。")
            scene,_=self.chat("继续前进。")
        self.assertIn("伤害骰为 5 点",scene)
        self.assertEqual(hero["hp"],hp)
        for answer,loss in (("使用轻身坠",0),("不用",5)):
            state=json.loads(json.dumps(self.s))
            with patch("engine.checks.dice",side_effect=AssertionError("不得重掷伤害")):
                trail.resolve_fall("继续前进",state,self.w)
                self.assertIn("trail_fall_choice",state)
                trail.resolve_fall(answer,state,self.w)
            self.assertNotIn("trail_fall_choice",state)
            self.assertEqual(state["party"]["hero"]["hp"],hp-loss)
            self.assertEqual("倒地" in rules.effects.effect_names(state["party"]["hero"]),bool(loss))

    def test_careful_release_and_other_restraints_survive(self):
        self.find()
        with patch("engine.checks.dice",return_value=1):
            scene,_=self.chat("洛岚领队，沿小径往前走。")
        c=self.s["party"]["companion"];hp=c["hp"]
        c["condition_sources"].append({"name":"束缚","source":"另一效果"})
        with patch("engine.checks.dice",return_value=3):
            scene,_=self.chat("我先托住洛岚，再用长剑割断绳索，小心放回地面。")
        self.assertIn("小心",scene)
        self.assertEqual(c["hp"],hp);self.assertEqual(c["condition_sources"],[{"name":"束缚","source":"另一效果"}])

    def test_guide_requires_actual_accepted_request_and_robbery_no_xp(self):
        self.find();last=road.IDS[-1]
        before=self.s["minutes"]
        scene,_=self.chat("我领队，跟着地精带路，沿小径前进。");self.assertIn("没有",scene)
        self.assertEqual(self.s["minutes"],before)
        g=self.s["enemies"][last];g.update(status="alive",hp=7,location=road.SITE)
        self.s["social_contacts"]={last:{"requests":[{"request":"带我们前往窝点","accepted":True}]}}
        road.record(self.s)["robbed"]={"wagon":"被带离弯道"};xp=self.s["party"]["hero"]["xp"]
        with patch("engine.checks.dice",side_effect=AssertionError("向导绕过陷阱")):
            self.assertIn("避过",self.chat("我领队，跟着地精带路，沿小径前进。")[0])
            self.assertIn("避过",self.chat("继续前进。")[0])
            self.chat("继续前进。")
        self.assertEqual(self.s["party"]["hero"]["xp"],xp)

    def test_formation_reply_preserves_five_minute_limit_and_no_crossing(self):
        self.find()
        self.assertIn("谁走",self.chat("我们沿小径只走五分钟，一路搜寻陷阱。")[0])
        self.chat("洛岚。")
        self.assertEqual(self.s["minutes"],5)
        old=self.s["party"]["companion"]["hp"]
        with patch("engine.checks.dice",return_value=1):
            note,_=self.chat("继续前进检查前方，保持距离，不踩过去。")
        self.assertIn("没有踏过去",note)
        self.assertEqual(self.s["party"]["companion"]["hp"],old)
        self.assertNotIn("束缚",rules.effects.effect_names(self.s["party"]["companion"]))
        self.assertLess(trail._position(self.w["location"],trail.record(self.s)),.5)
        self.assertNotIn("圈套",note)

    def test_return_to_stranded_ally_after_other_hazard(self):
        self.find()
        with patch("engine.checks.dice",return_value=1):
            self.chat("洛岚领队，沿小径前进。")
        h=self.s["party"]["hero"];c=self.s["party"]["companion"]
        h["skills"]=list(set(h["skills"]+["察觉"]));h["abilities"]["wis"]=18
        self.chat("我独自继续前进。")
        self.assertEqual(c["travel_location"],trail.PATH+"0.5英里处")
        self.assertIn("同伴仍在现场",self.chat("我沿原路折返，回去救洛岚。")[0])
        with patch("engine.checks.dice",return_value=2):self.chat("我托住洛岚，用长剑割断绳索，小心放下。")
        self.assertNotIn("束缚",rules.effects.effect_names(c))
        self.assertEqual(h["travel_location"],c["travel_location"])

    def test_parked_wagon_disable_known_snare_and_explicit_weapon(self):
        from adventures.lost_mine import adventure_delivery
        self.s,self.w=camp(wagon=True)
        self.find()
        hero=self.s["party"]["hero"];hero["abilities"]["wis"]=18
        self.chat("我领队，沿着小径前进，注意陷阱。")
        self.assertEqual(adventure_delivery.ledger(self.s)["custody"],"parked")
        self.assertEqual(adventure_delivery.ledger(self.s)["location"],road.SITE)
        note,_=self.chat("我用匕首割断圈套绳索。")
        self.assertIn("挥砍",note)
        self.assertNotIn("spent",trail.record(self.s)["traps"]["圈套"])
        with patch("engine.checks.dice",return_value=5):note,_=self.chat("我用长剑割断圈套绳索。")
        self.assertIn("失效",note);self.assertTrue(trail.record(self.s)["traps"]["圈套"]["spent"])
        self.assertEqual(adventure_delivery.ledger(self.s)["cargo"],"intact")

    def test_offsite_subject_cannot_search_and_creative_approach_keeps_source(self):
        c=self.s["party"]["companion"];c.update(travel_separated=True,travel_location="无冬城")
        note,_=self.chat("让洛岚检查伏击现场的足迹。")
        self.assertIn("没有在这里",note);self.assertFalse(trail.record(self.s)["found"])
        self.find()
        plan="我把石子扔向小径前方，试探看不清的落脚处。"
        self.assertIsNone(trail.local_intent(plan,self.s,self.w))
        self.assertEqual(trail.references(self.s,self.w,plan)[0]["id"],"campaign:L214")

    def test_chat_checkpoint_commits_once_without_showing_hidden_traps(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"trail.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                db.execute("update game set state=?,world=?",(campaign.dump(self.s),campaign.dump(self.w)))
            tid=str(uuid4())
            with patch("dm.deepseek.ask",side_effect=AssertionError("模组场景可直接运行")),patch("engine.checks.dice",return_value=20):
                result=campaign.run(tid,"我检查伏击现场的痕迹。")
                repeat=campaign.run(tid,"我检查伏击现场的痕迹。")
                self.assertEqual(result["messages"][-1]["text"],repeat["messages"][-1]["text"])
                self.assertNotIn("陷阱",result["messages"][-1]["text"])
                result=campaign.run(str(uuid4()),"我独自沿小径走五分钟。")
                self.assertEqual(set(result["messages"][-1]["witnessed_for"]),{"hero"})
            with campaign.connection() as db:s,w=campaign.game(db)
            self.assertEqual(s["minutes"],5);self.assertEqual(w["location"],trail.PATH+"0.25英里处")
            self.assertEqual(s["party"]["companion"]["travel_location"],road.SITE)
