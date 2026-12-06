import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from books import library
from engine import rules as r
from engine import rules_d4 as d


def arena():
    s=r.initial()
    for key,name in (("hero","白芒"),("companion","柳杉")):
        r.apply(s,[{"op":"create","actor":key,"class":"牧师","race":"人类","background":"侍僧","name":name,
                    "spells":["神导术","提升抗性","圣火术","祝福术","灾祸术"]}])
        c=r.actor(s,key);names=["祝福术","灾祸术"]
        c["prepared"]=names[:];c["spellbooks"]["牧师"]["prepared"]=names[:]
        c["level"]=c["class_levels"]["牧师"]=3;c["slots"]=[4,2];c["slot_max"]=[4,2]
        c["hands"]["main"]=""
    for key,name in (("g","铜铃"),("h","灰耳")):r.apply(s,[{"op":"spawn","monster":"地精","id":key,"name":name}])
    s["scene_location"]="营地";s["scene_positions"]={"营地":{"hero":0,"companion":5,"g":15,"h":30}}
    return s


class SpellDice(unittest.TestCase):
    def setUp(self):self.s=arena()
    def cast(self,name,targets,who="hero",**kwargs):
        return r.apply(self.s,[{"op":"cast","spell":name,"targets":targets,"actor":who,**kwargs}])

    def test_printed_four_headers_and_nonstacking_source(self):
        for name,ref in d.REF.items():
            with self.subTest(name=name):
                text=library.read(ref)["text"]
                self.assertIn("专注，至多 1 分钟",text);self.assertIn("d4",text)
                self.assertIn("30 尺" if name not in d.SINGLE else "自愿",text)
        self.assertIn("选其中最新施展",library.read("phb:p205")["text"])

    def test_upcast_slots_target_limits_and_range_atomic(self):
        for targets,opts in [(["hero","companion","g","h"],{}),(["g","g"],{}),(["hero","companion"],{"target":"g"})]:
            before=copy.deepcopy(self.s)
            with self.assertRaises(ValueError):self.cast(d.BLESS,targets,**opts)
            self.assertEqual(self.s,before)
        self.cast(d.BLESS,["hero","companion","g","h"],rank=2)
        self.assertEqual(self.s["party"]["hero"]["slots"],[4,1])
        before=copy.deepcopy(self.s);self.s["scene_positions"]["营地"]["h"]=31
        with self.assertRaisesRegex(ValueError,"距离"):self.cast(d.BANE,["hero","h"])
        self.assertEqual(self.s["party"],before["party"]);self.assertEqual(self.s["rolls"],before["rolls"])
        self.s["scene_positions"]["营地"].pop("h")
        with self.assertRaisesRegex(ValueError,"站位"):self.cast(d.BLESS,["h"])

    def test_touch_and_thirty_foot_spells_use_three_dimensional_range(self):
        for spell,target,edge,outside in ((d.GUIDANCE,"companion",[0,3,4],[0,4,4]),
                                          (d.RESIST,"companion",[0,3,4],[0,4,4]),
                                          (d.BLESS,"companion",[0,18,24],[0,19,24]),
                                          (d.BANE,"g",[0,18,24],[0,19,24])):
            with self.subTest(spell=spell):
                self.s=arena()
                self.s["scene_positions"]["营地"][target]=outside
                before=copy.deepcopy(self.s)
                with self.assertRaisesRegex(ValueError,"距离外"):
                    self.cast(spell,[target],willing_targets=[target])
                self.assertEqual(self.s,before)
                self.s["scene_positions"]["营地"][target]=edge
                with patch("engine.checks.dice",return_value=1):self.cast(spell,[target],willing_targets=[target])
                self.assertTrue(d.active(r.actor(self.s,target),spell))

    def test_bane_individual_saves_requires_sight_bless_does_not(self):
        self.s["enemies"]["h"]["concealed"]=True
        with self.assertRaisesRegex(ValueError,"看见"):self.cast(d.BANE,["g","h"])
        self.cast(d.BLESS,["h"])
        self.s["enemies"]["h"]["concealed"]=False
        with patch("engine.checks.dice",side_effect=[20,1,1]):self.cast(d.BANE,["g","h","companion"])
        self.assertEqual([row["success"] for row in self.s["rolls"][-3:]],[True,False,False])
        self.assertIsNone(d.active(r.actor(self.s,"g"),d.BANE))
        for target in ["h","companion"]:self.assertIsNotNone(d.active(r.actor(self.s,target),d.BANE))
        with patch("engine.checks.dice",side_effect=[3,12]):r.d20(self.s,[],"地精回合",0,5,actor_key="h",target_key="hero",attack=True)
        self.assertEqual(self.s["rolls"][-1]["extra"],[(d.BANE,-3)])

    def test_bless_and_bane_together_one_die_each_no_ability_checks(self):
        self.cast(d.BLESS,["g"])
        with patch("engine.checks.dice",side_effect=[1,1]):self.cast(d.BANE,["g"],who="companion")
        for kind,params in (("攻击",{"attack":True,"target_key":"hero"}),("豁免",{"save_ability":"wis"})):
            with patch("engine.checks.dice",side_effect=[4,2,10]):r.d20(self.s,[],kind,0,5,actor_key="g",**params)
            self.assertEqual(self.s["rolls"][-1]["extra"],[(d.BLESS,4),(d.BANE,-2)])
        with patch("engine.checks.dice",return_value=7):r.d20(self.s,[],"搜索",0,5,actor_key="g",ability="wis")
        self.assertFalse(self.s["rolls"][-1]["extra"])

    def test_two_casters_overlap_once_ending_one_preserves_other_expires(self):
        self.cast(d.BLESS,["hero","companion"]);self.cast(d.BLESS,["hero"],who="companion")
        held=campaign.public_party(self.s)["hero"]["spell_dice"]["benefits"]
        self.assertEqual([(h["caster"],h["applied"]) for h in held],[("白芒",False),("柳杉",True)])
        with patch("engine.checks.dice",side_effect=[2,8]):r.d20(self.s,[],"攻击",0,5,actor_key="hero",attack=True)
        self.assertEqual(self.s["rolls"][-1]["extra"],[(d.BLESS,2)])
        r.effects.stop_concentration(self.s,"companion",[])
        self.assertEqual(d.active(r.actor(self.s,"hero"),d.BLESS)["caster_id"],"hero")
        r.clock(self.s,1);self.assertFalse(d.active(r.actor(self.s,"hero"),d.BLESS))

    def test_touch_consent_absence_other_location_and_overlap_consumption(self):
        with self.assertRaisesRegex(ValueError,"自愿"):self.cast(d.GUIDANCE,["companion"])
        with self.assertRaisesRegex(ValueError,"距离"):self.cast(d.GUIDANCE,["g"],willing_targets=["g"])
        self.s["party"]["companion"].update(travel_separated=True,travel_location="另一座营地")
        with self.assertRaisesRegex(ValueError,"场景"):self.cast(d.BLESS,["companion"])
        self.s["party"]["companion"].update(travel_separated=False,travel_location="营地")
        self.cast(d.GUIDANCE,["hero"])
        self.cast(d.GUIDANCE,["hero"],who="companion",willing_targets=["hero"])
        self.assertEqual(d.active(r.actor(self.s,"hero"),d.GUIDANCE)["caster_id"],"companion")
        with patch("engine.checks.dice",return_value=3):
            r.apply(self.s,[{"op":"check","actor":"hero","skill":"历史","ability":"int","dc":10,"use_effect":True}])
        self.assertEqual(self.s["rolls"][-1]["extra"],[(d.GUIDANCE,3)])
        self.assertEqual(d.active(r.actor(self.s,"hero"),d.GUIDANCE)["caster_id"],"hero")
        self.assertFalse(self.s["party"]["companion"]["concentration"])

    def test_after_d20_reopen_choose_once_check_or_save(self):
        for spell,save,use in ((d.GUIDANCE,False,True),(d.RESIST,True,False)):
            with self.subTest(spell=spell):
                self.s=arena();self.cast(spell,["hero"]);before=self.s["minutes"]
                op={"op":"check","actor":"hero","ability":"dex","dc":14,"save":save,"d4":"after"}
                with patch("secrets.randbelow",return_value=9):lines=r.apply(self.s,[op])
                self.assertIn("[10]",lines[0]);self.assertFalse(self.s["rolls"])
                self.s=json.loads(json.dumps(self.s))
                with patch("secrets.randbelow",return_value=3):
                    r.apply(self.s,[{"op":"spell_die_decision","use":use}])
                row=self.s["rolls"][-1];self.assertEqual(row["faces"],[10])
                self.assertEqual(row["extra"],[(spell,4)] if use else [])
                self.assertEqual(self.s["minutes"],before)
                self.assertEqual(bool(d.active(r.actor(self.s,"hero"),spell)),not use)

    def test_typed_chat_reloads_multitarget_receipt_and_dismisses_without_cost(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,AIDM_SAVE=str(Path(root)/"game.sqlite3")),patch("dm.deepseek.ask",side_effect=AssertionError):
            campaign.init()
            with campaign.connection() as db:
                _,w=campaign.game(db);w["location"]="营地"
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(w)))
            turn=str(uuid4());q="我给自己和柳杉施放祝福术。"
            snap=campaign.run(turn,q)
            self.assertEqual(snap,campaign.run(turn,q));self.assertEqual(snap["messages"][-1]["stats"]["calls"],0)
            self.assertIn("柳杉受到祝福术",snap["messages"][-1]["text"])
            self.assertEqual(campaign.snapshot()["party"]["hero"]["spell_dice"]["party_targets"],["白芒","柳杉"])
            ended=campaign.run(str(uuid4()),"让主角「白芒」主动结束对「祝福术」的专注。")
            self.assertFalse(ended["party"]["hero"].get("spell_dice"));self.assertFalse(ended["party"]["companion"].get("spell_dice"))
            self.assertEqual(ended["party"]["hero"]["slots"],[3,2]);self.assertEqual(ended["minutes"],.1)

    def test_reserved_resistance_used_on_actual_concentration_save(self):
        self.cast(d.BLESS,["hero"])
        self.cast(d.RESIST,["hero"],who="companion",willing_targets=["hero"])
        q="我下次豁免使用提升抗性。"
        op,name=d.parse(q,self.s,[]);r.apply(self.s,[op],user_request=q)
        with patch("engine.checks.dice",return_value=8):
            r.d20(self.s,[],"观察",0,10,actor_key="hero",ability="wis")
        self.assertTrue(d.active(r.actor(self.s,"hero"),d.RESIST)["use_next"])
        self.s=json.loads(json.dumps(self.s))
        with patch("engine.checks.dice",side_effect=[2,11,3]):r.harm(self.s,"hero",1,[],"g")
        row=self.s["rolls"][-1]
        self.assertEqual(row["extra"],[(d.BLESS,2),(d.RESIST,3)])
        self.assertFalse(r.actor(self.s,"companion")["concentration"]);self.assertEqual(r.actor(self.s,"hero")["concentration"],d.BLESS)

    def test_per_target_advantage_one_known_creature_and_no_full_cover(self):
        c=r.actor(self.s,"companion");c["traits"].append("侏儒狡黠")
        with patch("engine.checks.dice",side_effect=[1,20,2]):self.cast(d.BANE,["companion","g"])
        self.assertEqual([row["faces"] for row in self.s["rolls"][-2:]],[[1,20],[2]])
        with self.assertRaisesRegex(ValueError,"掩护"):self.cast(d.BLESS,["companion","g"],cover={"g":"total"})
        self.s["scene_positions"]["营地"].pop("hero")
        with self.assertRaisesRegex(ValueError,"站位"):self.cast(d.BANE,["g"])

    def test_actual_special_sense_can_target_invisible_creature_within_its_reach(self):
        c=r.actor(self.s,"hero");g=r.actor(self.s,"g")
        g["conditions"]=["隐形"];self.s["scene_positions"]["营地"]["g"]=20
        c["truesight"]=10
        with self.assertRaisesRegex(ValueError,"看见"):self.cast(d.BANE,["g"])
        c["truesight"]=30
        with patch("engine.checks.dice",return_value=1):self.cast(d.BANE,["g"])
        self.assertTrue(d.active(r.actor(self.s,"g"),d.BANE))

    def test_sacred_flame_requires_perceiving_even_a_known_position(self):
        r.actor(self.s,"g")["conditions"].append("隐形")
        with self.assertRaisesRegex(ValueError,"看见目标"):
            self.cast("圣火术",["g"])
        r.actor(self.s,"hero")["blindsight"]=15
        with patch("engine.checks.dice",return_value=1):self.cast("圣火术",["g"])

    def test_sacred_flame_range_and_cover(self):
        for feet,cover,blocked in [(60,"total",True),(60,{"g":"全身"},True),(61,"none",True),(60,"three_quarters",False)]:
            self.s["scene_positions"]["营地"]["g"]=feet
            before=copy.deepcopy(self.s)
            if blocked:
                with self.assertRaisesRegex(ValueError,"掩护|距离"):self.cast("圣火术",["g"],cover=cover)
                self.assertEqual(self.s,before)
            else:
                with patch("engine.checks.dice",return_value=1):self.cast("圣火术",["g"],cover=cover)
                save=next(row for row in self.s["rolls"] if "敏捷豁免" in row["text"])
                self.assertEqual(save["total"],1+r.mod(r.actor(self.s,"g"),"dex"))

    def test_sacred_flame_damage_tiers_and_potent_spellcasting(self):
        for level,count,potent in [(4,1,False),(5,2,False),(8,2,True),(11,3,True),(17,4,True)]:
            self.s=arena()
            hero=r.actor(self.s,"hero")
            hero["level"]=hero["class_levels"]["牧师"]=level
            hero["subclass_features"]["牧师"]=["强力施法"] if potent else []
            with patch("engine.checks.dice",return_value=1):out=self.cast("圣火术",["g"])
            self.assertTrue(any("铜铃对圣火术的敏捷豁免" in row for row in out))
            damage=next(row for row in self.s["rolls"] if "d8" in row["text"])
            self.assertEqual(len(damage["faces"]),count)
            self.assertEqual(damage["total"],count+(r.mod(hero,"wis") if potent else 0))

    def test_evoker_cantrip_success_halves_only_damage(self):
        for spell in ("圣火术","酸液飞溅"):
            self.s=arena()
            hero=r.actor(self.s,"hero")
            hero["subclass_features"]["法师"]=["强力戏法"]
            hero["level"]=7
            hero["class_levels"].update(牧师=1,法师=6)
            if spell=="酸液飞溅":r.build.innate(hero,spell,0,"int","高等精灵")
            hp=r.actor(self.s,"g")["hp"]
            with patch("engine.checks.dice",side_effect=lambda sides:20 if sides==20 else 3):
                out=self.cast(spell,["g"])
            self.assertEqual(hp-r.actor(self.s,"g")["hp"],3)
            self.assertTrue(any("强力戏法使伤害减半" in line for line in out))

    def test_acid_splash_two_visible_neighbors(self):
        r.build.innate(r.actor(self.s,"hero"),"酸液飞溅",0,"int","高等精灵")
        for distance,concealed,ids in [(6,False,["g","h"]),(5,True,["g","h"]),(5,False,["g","h","hero"])]:
            self.s["scene_positions"]["营地"]["h"]=15+distance
            r.actor(self.s,"h")["concealed"]=concealed
            before=copy.deepcopy(self.s)
            with self.assertRaises(ValueError):self.cast("酸液飞溅",ids)
            self.assertEqual(self.s,before)
        with patch("engine.checks.dice",side_effect=[4,1,20]):self.cast("酸液飞溅",["g","h"])
        self.assertEqual([roll["success"] for roll in self.s["rolls"] if "success" in roll],[False,True])
        self.assertEqual([roll["text"].split("：")[0] for roll in self.s["rolls"] if "success" in roll],
                         ["铜铃对酸液飞溅的敏捷豁免","灰耳对酸液飞溅的敏捷豁免"])

    def test_acid_splash_multiclass_tiers_share_damage_but_roll_separate_saves(self):
        for level,count in ((4,1),(5,2),(10,2),(11,3),(16,3),(17,4)):
            with self.subTest(level=level):
                self.s=arena()
                hero=r.actor(self.s,"hero")
                hero["level"]=level
                hero["class_levels"]={"牧师":1,"战士":level-1}
                r.build.innate(hero,"酸液飞溅",0,"int","高等精灵")
                self.s["scene_positions"]["营地"].update(hero=0,g=55,h=60)
                for key in ("g","h"):
                    r.actor(self.s,key).update(hp=40,max_hp=40)
                slots=hero["slots"][:]
                with patch("engine.checks.dice",side_effect=[3]*count+[1,20]):
                    self.cast("酸液飞溅",["g","h"])
                damage=[row for row in self.s["rolls"] if "d6" in row["text"]]
                self.assertEqual([row["faces"] for row in damage],[[3]*count])
                self.assertEqual(r.actor(self.s,"g")["hp"],40-3*count)
                self.assertEqual(r.actor(self.s,"h")["hp"],40)
                self.assertEqual(hero["slots"],slots)

    def test_innate_save_cantrips_use_spatial_distance_and_intelligence(self):
        hero=r.actor(self.s,"hero")
        for spell in ("酸液飞溅","毒气喷溅"):r.build.innate(hero,spell,0,"int","高等精灵")
        points=self.s["scene_positions"]["营地"]
        points.update(hero=0,g=[0,6,8],h=[0,9,12])
        with patch("engine.checks.dice",side_effect=[4,1,20]):self.cast("酸液飞溅",["g","h"])
        saves=[row for row in self.s["rolls"] if "success" in row]
        self.assertEqual([row["dc"] for row in saves],[8+r.proficiency(hero)+r.mod(hero,"int")]*2)
        with patch("engine.checks.dice",side_effect=[3,1]):self.cast("毒气喷溅",["g"])
        with self.assertRaisesRegex(ValueError,"10尺"):self.cast("毒气喷溅",["h"])

    def test_mockery_requires_hearing_and_affects_one_attack(self):
        r.build.innate(r.actor(self.s,"hero"),"恶言相加",0,"cha","魔法学徒")
        r.actor(self.s,"g")["conditions"].append("耳聋")
        out=self.cast("恶言相加",["g"])
        self.assertIn("听不见","".join(out))
        self.assertFalse(self.s["rolls"])
        r.actor(self.s,"g")["conditions"].remove("耳聋")
        with patch("engine.checks.dice",return_value=1):self.cast("恶言相加",["g"])
        for expected in (-1,0):
            r.d20(self.s,[],"反击",2,12,actor_key="g",target_key="hero",attack=True)
            self.assertEqual(self.s["rolls"][-1]["advantage"],expected)

    def test_poison_spray_checks_one_visible_target_within_ten_feet(self):
        r.build.innate(r.actor(self.s,"hero"),"毒气喷溅",0,"int","高等精灵")
        points=self.s["scene_positions"]["营地"]
        for feet,hidden,ids in [(11,False,["g"]),(10,True,["g"]),(10,False,["g","h"])]:
            points["g"]=feet
            r.actor(self.s,"g")["concealed"]=hidden
            before=copy.deepcopy(self.s)
            with self.assertRaises(ValueError):self.cast("毒气喷溅",ids)
            self.assertEqual(self.s,before)
        with patch("engine.checks.dice",side_effect=[3,1]):self.cast("毒气喷溅",["g"])
        self.assertEqual(self.s["rolls"][-1]["total"],1+r.mod(r.actor(self.s,"g"),"con"))
        self.assertEqual(r.actor(self.s,"g")["hp"],r.actor(before,"g")["hp"]-3)

    def test_hold_repeat_save_names_spell_and_uses_nearby_caster(self):
        for feet,expected in [(5,1),(6,0)]:
            self.s=arena()
            r.apply(self.s,[{"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":feet}}])
            unit=r.actor(self.s,"g")
            unit["feats"]=["巫师杀手"]
            unit["effects"].append({"name":"麻痹","source":"人类定身术","caster_id":"hero",
                                    "repeat_dc":12,"repeat_ability":"wis"})
            out=[]
            with patch("engine.checks.dice",return_value=20):r.effects.before_turn_end(self.s,"g",out)
            roll=self.s["rolls"][-1]
            self.assertIn("铜铃在回合末对人类定身术的感知豁免",roll["text"])
            self.assertEqual(roll["advantage"],expected)
            self.assertNotIn("麻痹",r.conditions.all_names(unit))

    def test_public_risk_keeps_archer_and_attributes_d4_to_bane(self):
        sentence="地精短弓射程内，柳杉与白芒都在其射界中；柳杉受灾祸术影响，攻击检定带劣势。"
        plan={"risk":sentence}
        d.cite([{"extra":[[d.BANE,-1]]}],plan,[])
        self.assertIn("柳杉与白芒都在其射界中",plan["risk"])
        self.assertIn("柳杉受灾祸术影响时，攻击检定与豁免检定各减去 1d4",plan["risk"])
        self.assertNotIn("劣势",plan["risk"])
        separate="柳杉因俯卧的射击姿势受到劣势，另有灾祸术。"
        self.assertEqual(d.accurate_risk(separate,[d.BANE]),separate)

    def test_witness_only_event_keeps_exact_visible_words_and_preserves_anchored_clue(self):
        from dm import director
        draft={"observations":"你发现箱沿的印记和旧书封面的字形相同。","memories":[
            {"kind":"clue","audience":"hero","topic":"隐藏原因","text":"不应公开的猜测","anchor":"无来源","witness":"P1"},
            {"kind":"clue","audience":"dm","topic":"幕后","text":"未见的事实","anchor":"未知"},
            {"kind":"clue","audience":"hero","topic":"既有线索","anchor":"原主题"}]}
        director.attach_clues(draft,{"资料摘录":[],"世界档案":[{"kind":"secret","topic":"原主题"}]},settled_spell_die=True)
        self.assertEqual(draft["memories"][0]["text"],draft["observations"]);self.assertEqual(draft["memories"][0]["kind"],"event")
        self.assertEqual(draft["memories"][1]["anchor"],"原主题");self.assertEqual(len(draft["memories"]),2)
        self.assertNotIn("猜测",str(draft["memories"]))

    def test_wait_for_next_turn_initiative_clock_only_and_stale_dismissal(self):
        self.assertTrue(campaign.own_turn_boundary("我结束这一回合，直到重新轮到我。"))
        self.assertFalse(campaign.own_turn_boundary("我准备等待十分钟，直到再次轮到我。"))
        before=copy.deepcopy(self.s)
        fixed=d.checkpoint("我结束灾祸术的专注。",self.s,{"location":"营地"},[])
        self.assertIn("没有专注",fixed["fixed_reply"]);self.assertEqual(self.s,before)
