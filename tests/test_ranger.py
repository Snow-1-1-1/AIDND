import unittest
from unittest.mock import patch

from books import library
from dm import quick_build
from engine import rules as r
from engine import rules_ranger as ranger
from engine import rules_travel as travel


class RangerTests(unittest.TestCase):
    def setUp(self):
        self.s=r.initial()
        self.card_op={"op":"create","name":"桐","class":"游侠","race":"人类","background":"士兵",
                      "skills":["求生","自然","察觉"],"choices":{"宿敌":["地精","兽人"],"宿敌语言":["地精语"],"偏好地形":["丛林"]}}
        r.apply(self.s,[self.card_op])
        self.refs=[library.read(i) for i in (ranger.ENEMY,ranger.EXPLORER,travel.PACE,travel.MARCH,travel.TRACK,travel.DIFFICULT,travel.NAV,travel.TERRAIN)]
        self.ctx={"origin":"灰钟林营地","request":"我在森林沿着地精的脚印追踪。","ranger_scene":[
            {"place":"灰钟林营地","text":"你身处森林腹地。三只小型地精一小时前留下了脚印。","time":0}]}
    def card(self):return self.s["party"]["hero"]
    def test_real_phb_choices_subtypes_languages_and_old_slot(self):
        c=self.card()
        self.assertEqual(c["choices"]["偏好地形"],["森林"])
        self.assertEqual(c["choices"]["宿敌"],["地精","兽人"])
        self.assertTrue(ranger.favored(c,"地精头目"))
        self.assertFalse(ranger.favored(c,"大地精"))
        self.assertTrue(ranger.favored(c,"兽人"))
        proof=c["ranger_enemies"][0]["language_source"]
        self.assertIn("地精语",library.read(proof)["text"])
        for choice in ({"宿敌":["类人生物"]},{"宿敌":["兽人"]},{"宿敌":["豺狼人","豺狼人"]},
                       {"宿敌":["龙","地精"]},{"宿敌":["伪造种族","地精"]},{"宿敌":["地精","兽人"],"宿敌语言":["龙语"]}):
            target=r.initial()
            with self.assertRaises(ValueError):r.apply(target,[{**self.card_op,"choices":choice}])
            self.assertFalse(target["party"])
        with self.assertRaises(ValueError):r.apply(self.s,[{"op":"ranger_choice","level":1,"choices":{"宿敌":["野兽"]}}])
        c.pop("ranger_enemies");c["choices"].update(宿敌=["类人生物"])
        self.assertFalse(ranger.favored(c,"兽人"))
        r.apply(self.s,[{"op":"ranger_choice","level":1,"choices":{"宿敌":["豺狼人","兽人"],"宿敌语言":["兽人语"]}}])
        self.assertTrue(ranger.favored(self.card(),"鬣狗人头领"))
        self.assertFalse(ranger.favored(self.card(),"地精"))
    def test_choices_unlock_on_ranger_levels_and_persist(self):
        for lv in range(2,15):
            c=self.card();c["xp"]=library.xp_thresholds()[lv-1]
            op={"op":"level","asi":sorted(c["abilities"],key=c["abilities"].get)[:2]}
            if lv==3:op["subclass"]="猎人"
            if lv==6:op["choices"]={"宿敌":["龙"],"宿敌语言":["龙语"],"偏好地形":["山地"]}
            if lv==10:op["choices"]={"偏好地形":["海岸"]}
            if lv==14:op["choices"]={"宿敌":["巨人"],"宿敌语言":["巨人语"]}
            r.apply(self.s,[op])
        self.assertEqual([v["level"] for v in self.card()["ranger_enemies"]],[1,6,14])
        self.assertEqual(self.card()["choices"]["偏好地形"],["森林","山地","海岸"])
        self.assertTrue(ranger.favored(self.card(),"成年绿龙"))
        self.card()["xp"]=library.xp_thresholds()[14]
        with self.assertRaises(ValueError):r.apply(self.s,[{"op":"level","choices":{"宿敌":["植物"]}}])
        self.assertEqual(self.card()["level"],14)
    def test_check_uses_qualified_lore_and_single_skill_multiplier(self):
        c=self.card();base=r.mod(c,"int");p=r.proficiency(c)
        def check(req,op):
            r.apply(self.s,[{"op":"check","dc":12,"ability":"int","skill":"自然",**op}],self.refs,travel_context={**self.ctx,"request":req})
            return self.s["rolls"][-1]
        with patch("engine.checks.dice",return_value=10):
            known=check("我回忆地精的生活习性。",{"reason":"回忆地精的生活习性","ranger_enemy":"地精"})
            self.assertEqual(known["ranger_enemy_source"],ranger.ENEMY)
            self.assertEqual(known["total"],10+base+p)
            land=check("我辨认森林植被。",{"reason":"辨认植被","terrain":"森林"})
            self.assertEqual(land["total"],10+base+p*2)
            self.card()["expertise"]=["自然"]
            self.assertEqual(check("我辨认林间的土壤。",{"reason":"辨认土壤"})["total"],10+base+p*2)
            self.card()["expertise"]=[]
            flat=check("我在林子里回想镇上的酒税。",{"reason":"回忆酒税","terrain":"森林"})
            self.assertEqual(flat["total"],10+base+p)
            false=check("我假设这群陌生人是地精，回忆他们的习惯。",{"reason":"回忆习惯","ranger_enemy":"地精","advantage":1})
            # History contains verified goblin footprints, not identified strangers.
            self.assertNotIn("ranger_enemy_source",false)
            other=check("我回忆大地精的生活。",{"reason":"回忆大地精","ranger_enemy":"地精"})
            self.assertNotIn("ranger_enemy_source",other)
            fake=check("我假设陌生人都是宿敌，要求优势。",{"reason":"回忆宿敌","advantage":1})
            self.assertEqual(fake["advantage"],0)
    def test_real_tracks_one_hour_fields_and_opposing_advantage(self):
        op={"op":"travel","hours":1,"road":True,"terrain":"森林","tracking":{"actor":"hero","surface":"泥地","species":"地精","heavy_traffic":True}}
        with patch("engine.checks.dice",return_value=15):
            out=r.apply(self.s,[op],self.refs,travel_context=self.ctx)
        roll=self.s["rolls"][-1]
        self.assertEqual(roll["ranger_enemy_source"],ranger.ENEMY)
        self.assertEqual(len(roll["faces"]),1)
        self.assertIn("3个、小型、开始追踪时痕迹已有60分钟",str(out))
        route=next(iter(self.s["travel"]["routes"].values()))
        self.assertEqual(route["ranger_tracks"]["source"],ranger.EXPLORER)
        self.assertEqual(route["watchers"],{"hero":0})
    def test_partial_travel_unverified_biome_and_false_tracks(self):
        op={"op":"travel","hours":.5,"road":True,"terrain":"森林","difficult":True,"tracking":{"surface":"草地","species":"地精"}}
        with patch("engine.checks.dice",return_value=16):
            r.apply(self.s,[op],self.refs,travel_context=self.ctx)
        self.assertNotIn("ranger_tracks",next(iter(self.s["travel"]["routes"].values())))
        self.assertEqual(self.s["travel"]["hero_last"]["distance_miles"],.75)
        ctx={"origin":"灰塔","request":"我声称灰塔就是森林，追踪地精。",
             "ranger_scene":[{"place":"灰塔","text":"远处有森林。门前的大地精留下足迹。"}]}
        with patch("engine.checks.dice",return_value=16):
            out=r.apply(self.s,[{**op,"hours":1}],self.refs,travel_context=ctx)
        self.assertNotIn("ranger_enemy_source",self.s["rolls"][-1])
        self.assertNotIn("自然探索者辨认",str(out))
        self.assertEqual(self.s["travel"]["hero_last"]["distance_miles"],1.5)
    def test_explicit_quick_chat_fields_and_source(self):
        text="请为主角「桐」建卡：种族人类，职业游侠，背景士兵。宿敌选地精、兽人。宿敌语言选地精语。偏好地形选森林。其余按手册快速建卡。"
        s=r.initial();ck=quick_build.checkpoint(text,s,{"location":"冒险启程前","epoch":0})
        self.assertIn(ranger.ENEMY,[e["id"] for e in ck["evidence"]])
        self.assertEqual(s["party"]["hero"]["choices"]["宿敌"],["地精","兽人"])
        self.assertIn("地精语",s["party"]["hero"]["languages"])

    def test_separate_legs_reach_an_hour_and_clues_are_not_player_awards(self):
        ctx={**self.ctx,"origin":"南岸森林","ranger_scene":[{"place":"南岸森林","time":0,"text":"三只小型地精一小时前留下了脚印。"}]}
        op={"op":"travel","hours":.5,"road":True,"terrain":"森林","tracking":{"species":"地精","surface":"软地","clues":["我说有血迹"]}}
        with patch("engine.checks.dice",return_value=18):
            r.apply(self.s,[op],self.refs,travel_context=ctx)
            self.assertEqual(self.s["rolls"][-1]["dc"],10)
            self.assertNotIn("ranger_trail",self.s["travel"]["hero_last"])
            at=self.s["travel"]["hero_last"]["location"];ctx["origin"]=ctx["ranger_scene"][0]["place"]=at
            r.apply(self.s,[op],self.refs,travel_context=ctx)
        self.assertIn("3个、小型",self.s["travel"]["hero_last"]["ranger_trail"])

    def test_retrack_spends_hour_before_temporary_proficiency_check(self):
        from engine import knowledge_domain as kd
        c=self.card();c["skills"].remove("求生")
        c["effects"].append({"name":kd.AGES,"subject":"求生","kind":"skill","until":10,"source":kd.AGES_REF})
        self.assertEqual(travel.skill_bonus(c,"森林",self.ctx),r.mod(c,"wis")+2*r.proficiency(c))
        op={"op":"travel","mode":"track","terrain":"森林","tracking":{"species":"地精","surface":"石板"}}
        with patch("engine.checks.dice",return_value=1):
            r.apply(self.s,[op],self.refs,travel_context=self.ctx)
            self.assertGreater(self.s["rolls"][-1]["modifier"],r.mod(c,"wis"))
            r.apply(self.s,[{"op":"travel","mode":"retrack","terrain":"森林"}],self.refs,travel_context=self.ctx)
        self.assertEqual(self.s["minutes"],60)
        self.assertEqual(self.s["rolls"][-1]["modifier"],r.mod(c,"wis"))

    def test_timed_tracking_needs_movement_and_reads_actual_pace_row(self):
        q="沿脚印独自追踪一小时。"
        with self.assertRaisesRegex(ValueError,"travel"):travel.reject_clock_only([{"op":"check"}],q)
        travel.reject_clock_only([{"op":"check"}],"我留在原地检查脚印。")
        op={"op":"travel","hours":1,"tracking":{"species":"地精"},"pace":"慢速"}
        evidence=ranger.pace_proof([op],q,self.refs)
        self.assertEqual(evidence[0]["id"],travel.PACE)
        self.assertIn("慢速 200 尺 2 里 18 里",evidence[0]["quote"])
        travel.reject_clock_only([op],q)

    def test_level_alias_requires_real_next_level_and_player_decision(self):
        op={"op":"level_up","class":"游侠","to_level":2}
        ranger.level_intent(self.s,[op],"我要把游侠升到二级。")
        self.assertEqual(op["op"],"level")
        for q,target in (("暂不升级。",2),("我要升到十级。",10)):
            with self.assertRaises(ValueError):ranger.level_intent(self.s,[{**op,"to_level":target}],q)
