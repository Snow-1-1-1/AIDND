from copy import deepcopy
import unittest
from unittest.mock import patch

from books import library
from dm import player_catalog
from engine import rules
from engine import rules_dmg_options as dmg


class DMGBuildTests(unittest.TestCase):
    def create(self,race="人类",job="牧师",**fields):
        s=rules.initial()
        op=dict({"op":"create","race":race,"class":job,"background":"士兵","name":"晚星","dm_approved":True},**fields)
        q="我明确选择"+race+" "+fields.get("subclass","")+" "+fields.get("alignment","")+"，请建卡。"
        rules.apply(s,[op],dmg.references(q),user_request=q)
        return s

    def level(self,s,n,**field):
        for i in range(s["party"]["hero"]["level"]+1,n+1):
            card=s["party"]["hero"]
            card["xp"]=library.xp_thresholds()[i-1]
            op={"op":"level",**(field if n==i else {})}
            if i in (4,8,12,16,19):
                least=min(card["abilities"],key=card["abilities"].get)
                op["asi"]=[least,least]
            rules.apply(s,[op],dmg.references(op.get("subclass","")))

    def test_approval_alignment_and_rollback(self):
        s=rules.initial()
        op={"op":"create","name":"星","class":"牧师","background":"士兵","race":"雅灵","subclass":"死亡领域","alignment":"中立邪恶"}
        q="我选择雅灵死亡领域牧师，角色中立邪恶。"
        def refused(op,text,sources):
            old=deepcopy(s)
            with self.assertRaises(ValueError):rules.apply(s,[op],sources,user_request=text)
            self.assertEqual(old,s)
        refused(op,q,dmg.references(q))
        op["dm_approved"]=True
        refused(op,"帮我建一位牧师，其他默认。",dmg.references(q))
        refused({**op,"alignment":"混乱善良"},q,dmg.references(q))
        refused(op,q,[])
        rules.apply(s,[op],dmg.references(q),user_request=q)
        self.assertEqual(set(s["party"]["hero"]["dmg_options"]),{"雅灵","死亡领域"})

    def test_race_grants_growth_and_short_rest(self):
        s=self.create("雅灵","法师")
        c=s["party"]["hero"]
        self.assertEqual(c["darkvision"],60);self.assertIn("察觉",c["skills"])
        self.assertIn("精灵语",c["languages"]);self.assertNotIn("额外语言",c["traits"])
        self.assertEqual(c["resources"]["妖精步伐"]["rest"],"short")
        rules.apply(s,[{"op":"cast","spell":"迷踪步","innate":True}])
        self.assertEqual(s["party"]["hero"]["resources"]["妖精步伐"]["remaining"],0)
        with self.assertRaises(ValueError):rules.apply(s,[{"op":"cast","spell":"迷踪步","innate":True}])
        rules.apply(s,[{"op":"rest","kind":"short"}])
        self.assertEqual(s["party"]["hero"]["resources"]["妖精步伐"]["remaining"],1)
        s=self.create("阿斯莫","牧师")
        self.level(s,5)
        c=s["party"]["hero"]
        self.assertEqual(set(c["resistances"]),{"光耀","黯蚀"})
        self.assertIn("天界语",c["languages"])
        self.assertEqual({n:c["gift_spells"][n]["cast_rank"] for n in ("次级复原术","昼明术","光亮术")},{"次级复原术":2,"昼明术":3,"光亮术":0})

    def test_celestial_legacy_restoration_uses_its_own_long_rest_charge(self):
        state=self.create("阿斯莫","战士")
        gifts=lambda:state["party"]["hero"]["gift_spells"]
        self.assertEqual(set(gifts()),{"光亮术"})
        self.level(state,3)
        self.assertEqual(set(gifts()),{"光亮术","次级复原术"})
        card=state["party"]["hero"]
        card.setdefault("conditions",[]).append("中毒")
        rules.apply(state,[{"op":"equip","main":"","off":""}])
        cast={"op":"cast","spell":"次级复原术","target":"hero","cure":"中毒","innate":True}
        rules.apply(state,[cast])
        card=state["party"]["hero"]
        self.assertNotIn("中毒",rules.conditions.all_names(card))
        self.assertFalse(card["slots"])
        self.level(state,5)
        self.assertEqual({n:g["ability"] for n,g in gifts().items()},
                         {"光亮术":"cha","次级复原术":"cha","昼明术":"cha"})
        def charges():
            res=state["party"]["hero"]["resources"]
            return tuple(res["天界遗赠·"+n]["remaining"] for n in ("次级复原术","昼明术"))
        self.assertEqual(charges(),(0,1))
        for row in player_catalog.spellbook(state["party"]["hero"]):
            if row["name"] in gifts():
                link,=row["grant_sources"]
                self.assertEqual(link["name"],"天界遗赠")
                self.assertIn(row["name"],library.read(link["id"])["text"])
                self.assertNotEqual(link["id"],row["source_id"])
        rules.apply(state,[{"op":"rest","kind":"short"}])
        self.assertEqual(charges(),(0,1))
        rules.apply(state,[{"op":"rest","kind":"long"}])
        self.assertEqual(charges(),(1,1))

    def test_subclass_progression_through_twenty(self):
        s=self.create(subclass="死亡领域",alignment="混乱邪恶")
        self.level(s,20)
        c=s["party"]["hero"]
        self.assertEqual(len(c["domain_spells"]),10)
        self.assertIn("精通收割者",c["subclass_features"]["牧师"])
        self.assertTrue(rules.weapon_proficient(c,"巨剑","军用近战"))
        s=self.create(job="圣武士",alignment="守序邪恶")
        self.level(s,7)
        c=s["party"]["hero"];old=c["subclass"];self.assertNotEqual(old,"破誓者")
        op={"op":"oathbreak","subclass":"破誓者","dm_approved":True,"oath_event":"为夺取神殿背弃守护无辜的誓言"}
        q="我选择为黑暗力量背弃神圣誓言，成为破誓者。"
        rules.apply(s,[op],dmg.references(q),user_request=q)
        c=s["party"]["hero"]
        self.assertEqual(c["oath_history"][0]["previous"],old)
        self.assertNotIn("圣域术",c["domain_spells"])
        self.assertIn("憎恨灵光",c["subclass_features"]["圣武士"])
        self.level(s,20)
        c=s["party"]["hero"];self.assertIn("恐惧之王",c["resources"]);self.assertEqual(len(c["domain_spells"]),10)
        self.assertIn("支配人类",c["domain_spells"])

    def test_oath_level_and_story(self):
        s=self.create(job="圣武士",alignment="守序邪恶")
        op={"op":"oathbreak","subclass":"破誓者","dm_approved":True,"oath_event":"为统治领地而背弃神圣誓言"}
        with self.assertRaises(ValueError):rules.apply(s,[op],dmg.references("破誓者"),user_request="我背弃誓言，选择破誓者。")
        self.level(s,2)
        s["party"]["hero"]["xp"]=library.xp_thresholds()[2]
        with self.assertRaises(ValueError):rules.apply(s,[{**op,"op":"level","oath_event":""}],dmg.references("破誓者"),user_request="选破誓者")
        rules.apply(s,[{**op,"op":"level"}],dmg.references("破誓者"),user_request="我选择破誓者，为黑暗野心背弃誓言。")
        self.assertEqual(s["party"]["hero"]["subclass"],"破誓者")

    def test_reaper_range_and_resource(self):
        s=self.create(subclass="死亡领域",alignment="中立邪恶",choices={"收割者":["冻寒之触"]})
        rules.apply(s,[{"op":"spawn","id":k,"monster":"食人魔"} for k in ("a","b")])
        rules.apply(s,[{"op":"equip","main":"","off":""}])
        s["combat"]["positions"]={"hero":0,"a":20,"b":30}
        cast={"op":"cast","spell":"冻寒之触","innate":True,"targets":["a","b"]}
        with self.assertRaises(ValueError):rules.apply(s,[cast])
        s["combat"]["positions"]["b"]=25
        with patch("engine.checks.dice",side_effect=lambda sides:min(sides,16)):
            rules.apply(s,[cast])
        for k in ("a","b"):self.assertLess(s["enemies"][k]["hp"],s["enemies"][k]["max_hp"])
        self.level(s,6)
        c=s["party"]["hero"];s["enemies"]["a"]["resistances"]=["黯蚀"]
        hp=s["enemies"]["a"]["hp"];p=c["resources"]["引导神力"]["remaining"]
        dmg.after_weapon_hit(s,{"actor":"hero","target":"a","death_touch":True},True,"短剑",False,[])
        self.assertEqual(s["enemies"]["a"]["hp"],hp-17)
        self.assertEqual(c["resources"]["引导神力"]["remaining"],p-1)

    def test_catalog_keeps_phb_scope(self):
        groups=player_catalog.catalog()["groups"]
        self.assertEqual(tuple(sum(r["source_id"].startswith("phb:") for r in groups[k]) for k in ("race","subclass")),(15,40))
        self.assertEqual({r["name"] for r in groups["dmg_race"]},set(dmg.RACES))
        self.assertEqual({r["name"] for r in groups["dmg_subclass"]},set(dmg.SUBCLASSES))
        self.assertTrue(all("城主指南" in r["source"] and r["optional"] for r in groups["dmg_race"]+groups["dmg_subclass"]))

    def test_oath_powers_use_actual_monster_cr_and_expire(self):
        s=self.create(job="圣武士",alignment="守序邪恶")
        self.level(s,3,subclass="破誓者",dm_approved=True,oath_event="助邪恶领主夺权而主动背弃神圣誓言")
        rules.apply(s,[{"op":"spawn","id":"bone","monster":"骷髅"},{"op":"spawn","id":"ogre","monster":"食人魔"}])
        with self.assertRaises(ValueError):rules.apply(s,[{"op":"feature","name":"控制亡灵","target":"ogre"}])
        s["enemies"]["bone"].setdefault("conditions",[]).append("隐形")
        before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"看见"):rules.apply(s,[{"op":"feature","name":"控制亡灵","target":"bone"}])
        self.assertEqual(before,s)
        s["party"]["hero"].setdefault("conditions",[]).append("识破隐形")
        with patch("engine.checks.dice",return_value=1):rules.apply(s,[{"op":"feature","name":"控制亡灵","target":"bone"}])
        bone=s["enemies"]["bone"];fx=next(e for e in bone["effects"] if e["name"]=="控制亡灵")
        self.assertEqual(fx["caster_id"],"hero");self.assertEqual(fx["until"]-s["minutes"],1440)
        self.assertEqual(s["party"]["hero"]["resources"]["引导神力"]["remaining"],0)
        retry=deepcopy(s)
        rules.apply(retry,[{"op":"rest","kind":"short"},{"op":"spawn","id":"mummy","monster":"木乃伊"}])
        rolls=len(retry["rolls"])
        receipt=rules.apply(retry,[{"op":"feature","name":"控制亡灵","target":"mummy"}])
        self.assertIn("免疫","".join(receipt))
        self.assertEqual(len(retry["rolls"]),rolls)
        self.assertNotIn("控制亡灵",rules.effects.effect_names(retry["enemies"]["bone"]))
        self.assertEqual(retry["party"]["hero"]["resources"]["引导神力"]["remaining"],0)
        self.level(s,20)
        rules.clock(s,1440)
        self.assertNotIn("控制亡灵",rules.effects.effect_names(s["enemies"]["bone"]))
        rules.apply(s,[{"op":"feature","name":"恐惧之王","targets":["hero"]}])
        self.assertTrue(dmg.shadowed(s,"hero"))
        rules.clock(s,1)
        self.assertFalse(dmg.shadowed(s,"hero"))

    def test_hate_aura_range_type_and_two_overlapping_paladins(self):
        s=self.create(job="圣武士",alignment="混乱邪恶")
        self.level(s,3,subclass="破誓者",dm_approved=True,oath_event="为黑暗野心背弃守护城市的誓言")
        self.level(s,7)
        first=s["party"]["hero"]
        first["abilities"]["cha"]=8
        second=s["party"]["companion"]=deepcopy(first)
        second["abilities"]["cha"]=18
        rules.apply(s,[{"op":"spawn","id":"fiend","monster":"猫头鹰"}])
        unit=s["enemies"]["fiend"]
        unit["creature_type"]="邪魔"
        pos=s["combat"]["positions"]={"hero":0,"companion":20,"fiend":10}
        self.assertEqual(dmg.hate_bonus(s,"fiend",True),4)
        pos["companion"]=21
        self.assertEqual(dmg.hate_bonus(s,"fiend",True),1)
        pos["fiend"]=51
        self.assertEqual(dmg.hate_bonus(s,"fiend",True),0)
        s["party"]["companion"]["class_levels"]["圣武士"]=18
        self.assertEqual(dmg.hate_bonus(s,"fiend",True),4)
        unit["creature_type"]="精类生物"
        self.assertEqual(dmg.hate_bonus(s,"fiend",True),0)

    def test_fright_save_requires_distance_and_aura_uses_weapon_source(self):
        s=self.create(job="圣武士",alignment="混乱邪恶")
        self.level(s,3,subclass="破誓者",dm_approved=True,oath_event="为黑暗野心背弃守护城市的誓言")
        self.level(s,15)
        rules.apply(s,[{"op":"spawn","id":"bone","monster":"骷髅"}])
        s["combat"]["positions"]={"hero":0,"bone":9}
        concealed=deepcopy(s)
        concealed["party"]["hero"].setdefault("conditions",[]).append("隐形")
        with patch("engine.checks.dice",side_effect=AssertionError("看不到圣武士时无需豁免")):
            rules.apply(concealed,[{"op":"feature","name":"恐怖显现","target":"bone"}])
        self.assertNotIn("恐慌",rules.effects.effect_names(concealed["enemies"]["bone"]))
        self.assertEqual(concealed["party"]["hero"]["resources"]["引导神力"]["remaining"],0)
        self.assertEqual(dmg.hate_bonus(s,"bone",True),max(1,rules.mod(s["party"]["hero"],"cha")))
        self.assertEqual(dmg.hate_bonus(s,"bone",False),0)
        with patch("engine.checks.dice",return_value=1):
            rules.apply(s,[{"op":"feature","name":"恐怖显现","target":"bone"}])
        self.assertIn("恐慌",rules.effects.effect_names(s["enemies"]["bone"]))
        with patch("engine.checks.dice",return_value=20):
            rules.effects.before_turn_end(s,"bone",[])
            self.assertIn("恐慌",rules.effects.effect_names(s["enemies"]["bone"]))
            s["combat"]["positions"]["bone"]=35;rules.effects.before_turn_end(s,"bone",[])
        self.assertNotIn("恐慌",rules.effects.effect_names(s["enemies"]["bone"]))
        c=s["party"]["hero"];hp=c["hp"]
        rules.harm(s,"hero",8,[],damage_type="挥砍",nonmagical_weapon=True)
        self.assertEqual(c["hp"],hp-4)
        rules.harm(s,"hero",8,[],damage_type="挥砍")
        self.assertEqual(c["hp"],hp-12)


if __name__=="__main__":
    unittest.main()
