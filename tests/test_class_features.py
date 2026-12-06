import copy
import unittest

from dm import feature_rules
from books import library
from engine import rules
from tests.test_build import raise_level
from tests.test_rules import make


class CharacterFeatureTests(unittest.TestCase):
    def test_preserve_life_split_pool_caps_and_failed_requests(self):
        from tests.test_progressions import career
        s=career("牧师","生命领域",2)
        make(s,"战士","companion")
        rules.apply(s,[{"op":"spawn","id":"bones","monster":"骷髅"}])
        s["scene_location"]="石室"
        s["scene_positions"]={"石室":{"hero":0,"companion":30,"bones":10}}
        for hero in s["party"].values():hero.update(hp=1,max_hp=19)
        spell={"op":"feature","name":"维持生命"}
        for distribution in ({"hero":9},{"hero":7,"companion":4},{"bones":1},{"hero":True}):
            before=copy.deepcopy(s)
            with self.subTest(distribution=distribution),self.assertRaises(ValueError):
                rules.apply(s,[{**spell,"allocations":distribution}])
            self.assertEqual(before,s)
        s["scene_positions"]["石室"]["companion"]=31
        with self.assertRaisesRegex(ValueError,"30尺"):rules.apply(s,[{**spell,"allocations":{"companion":1}}])
        s["scene_positions"]["石室"]["companion"]=30
        rules.apply(s,[{**spell,"allocations":{"hero":8,"companion":2}}])
        self.assertEqual([s["party"][k]["hp"] for k in ("hero","companion")],[9,3])
        self.assertEqual(s["party"]["hero"]["resources"]["引导神力"]["remaining"],0)

    def test_preserve_life_query_uses_current_pool_and_positions(self):
        from tests.test_progressions import career
        s=career("牧师","生命领域",2)
        make(s,"战士","companion",name="岚")
        s["party"]["hero"].update(hp=1,max_hp=60)
        s["party"]["companion"].update(hp=1,max_hp=19)
        s["scene_location"]="客房"
        s["scene_positions"]={"客房":{"hero":0,"companion":30}}
        query="我的维持生命这次能怎么分？"
        reply,proof=feature_rules.sheet_answer(query,s)
        self.assertIn("1/60 HP，至多可分配 10 点",reply)
        self.assertIn("岚当前 1/19 HP，至多可分配 8 点",reply)
        self.assertEqual(proof[0]["id"],"phb:r60-1543")
        s["scene_positions"]["客房"]["companion"]=31
        s["party"]["hero"]["resources"]["引导神力"]["remaining"]=0
        reply,_=feature_rules.sheet_answer(query,s)
        self.assertNotIn("岚当前",reply)
        self.assertIn("至多可分配 0 点",reply)

    def test_divine_sense_creature_and_site_types_in_exploration(self):
        s=rules.initial();make(s,"圣武士")
        s.update(scene_location="废塔",scene_positions={"废塔":{"hero":0,"peg":-12,"hound":13,"g":14}})
        for key,monster in (("peg","飞马"),("hound","地狱犬"),("g","地精")):
            rules.apply(s,[{"op":"spawn","id":key,"monster":monster}])
        quote="废塔的石坛受过祝圣。铁杯已被亵渎。"
        ctx={"origin":"废塔","arcane_facts":[{"id":"scene-test","text":quote}]}
        clue={"op":"arcane_clue","kind":"sanctity","place":"废塔","source":"scene-test","quote":quote}
        with self.assertRaisesRegex(ValueError,"同一句"):
            rules.apply(s,[{**clue,"name":"石坛","sanctity":"亵渎","point":22}],travel_context=ctx)
        for name,kind,point in (("石坛","祝圣",22),("铁杯","亵渎",60)):
            rules.apply(s,[{**clue,"name":name,"sanctity":kind,"point":point}],travel_context=ctx)
        use={"op":"feature","name":"神圣感知"}
        result=str(rules.apply(s,[use]))
        for detected in ("反向 12 尺有天界生物","正向 13 尺有邪魔","22 尺有祝圣","60 尺有亵渎"):
            self.assertIn(detected,result)
        for hidden in ("飞马","天马","地狱犬","地狱猎犬","地精","14 尺","铁杯","石坛"):self.assertNotIn(hidden,result)
        rules.apply(s,[{"op":"advance","minutes":1}])
        with self.assertRaisesRegex(ValueError,"结束"):rules.apply(s,[{**use,"mode":"sense"}])

    def test_divine_sense_range_cover_and_turn_expiry(self):
        s=rules.initial();make(s,"圣武士")
        rules.apply(s,[{"op":"spawn","id":"foe","monster":"骷髅","name":"隐秘真名"},
                       {"op":"start_combat","actors":["hero","foe"]}])
        if s["combat"]["order"][s["combat"]["index"]]!="hero":rules.apply(s,[{"op":"turn"}])
        s["combat"]["positions"].update(hero=0,foe=60)
        use={"op":"feature","name":"神圣感知"}
        observe={**use,"mode":"sense"}
        count=s["party"]["hero"]["resources"]["神圣感知"]["remaining"]
        result=str(rules.apply(s,[use]))
        self.assertIn("60 尺有不死生物",result)
        self.assertNotIn("隐秘真名",result)
        self.assertEqual(rules.turn_budget(s,"hero")["action"],0)
        for extra in ({"cover":{"foe":"total"}},{}):
            self.assertNotIn("有不死生物",str(rules.apply(s,[{**observe,**extra}])))
        self.assertIn("有不死生物",str(rules.apply(s,[{**observe,"cover":{"foe":"half"}}])))
        s["combat"]["positions"]["foe"]=61
        self.assertNotIn("有不死生物",str(rules.apply(s,[observe])))
        rules.apply(s,[{"op":"turn"},{"op":"turn"},observe])
        self.assertEqual(s["party"]["hero"]["resources"]["神圣感知"]["remaining"],count-1)
        rules.apply(s,[{"op":"turn"}])
        with self.assertRaisesRegex(ValueError,"结束"):rules.apply(s,[observe])

    def test_divine_sense_low_charisma_and_lay_on_hands_progression(self):
        self.assertIn("1＋你的魅力调整值",library.read("phb:r84-343")["text"])
        s=rules.initial()
        card=make(s,"圣武士",abilities=dict(str=15,dex=14,con=13,int=12,wis=10,cha=8))
        sense=card["resources"]["神圣感知"]
        self.assertEqual((sense["max"],sense["remaining"]),(0,0))
        sense.update(max=1,remaining=1)
        rules.build.init_card(card)
        self.assertEqual((sense["max"],sense["remaining"]),(0,0))
        for level in range(1,21):
            if level>1:raise_level(s,asi=["str","con"] if level<=8 else ["int","wis"])
            pool=s["party"]["hero"]["resources"]["圣疗"]
            self.assertEqual(pool,{"max":5*level,"remaining":5*level,"rest":"long"})

    def test_lay_on_hands_cures_separately_and_preserves_other_origins(self):
        s=rules.initial()
        make(s,"圣武士")
        raise_level(s)
        raise_level(s)
        make(s,"战士","companion")
        target=s["party"]["companion"]
        target["hp"]-=4
        for source in ("蛇毒","蜘蛛毒"):
            rules.conditions.apply_condition(s,"companion","中毒",{"minutes":60,"source":source,"ailment":"poison"},[])
        rules.conditions.apply_condition(s,"companion","污水热",{"ailment":"disease","source":"沼水"},[])
        op={"op":"resource","name":"圣疗","target":"companion","amount":3,"cures":["污水热",{"name":"中毒","source":"蛇毒"}]}
        old=copy.deepcopy(s)
        with self.assertRaises(ValueError):rules.apply(s,[{**op,"cures":["中毒"]}])
        self.assertEqual(s,old)
        positions={"hero":0,"companion":[0,4,4]}
        s["scene_positions"]={s.get("scene_location",""):positions}
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"触及"):rules.apply(s,[op])
        self.assertEqual(s,before)
        positions["companion"]=[0,3,4]
        with self.assertRaisesRegex(ValueError,"来源"):rules.apply(s,[{**op,"cures":["中毒"]}])
        rules.apply(s,[op])
        target=s["party"]["companion"]
        self.assertEqual(target["hp"],target["max_hp"]-1)
        self.assertEqual(s["party"]["hero"]["resources"]["圣疗"]["remaining"],2)
        self.assertNotIn("污水热",rules.conditions.all_names(target))
        self.assertEqual([e["source"] for e in target["effects"] if e["name"]=="中毒"],["蜘蛛毒"])

    def test_divine_health_and_undead_target(self):
        s=rules.initial();make(s,"圣武士")
        raise_level(s);raise_level(s)
        rules.conditions.apply_condition(s,"hero","污水热",{"source":"积水","ailment":"disease"},[])
        self.assertNotIn("污水热",rules.conditions.all_names(s["party"]["hero"]))
        rules.apply(s,[{"op":"spawn","id":"undead","monster":"骷髅"}])
        s["enemies"]["undead"]["hp"]=1
        s["scene_positions"]={s.get("scene_location",""):{"hero":0,"undead":5}}
        out=rules.apply(s,[{"op":"feature","name":"圣疗","target":"undead","amount":3}])
        self.assertEqual(s["enemies"]["undead"]["hp"],1)
        self.assertIn("未产生可见",str(out))
        make(s,"战士","companion")
        s["party"]["companion"].update(creature_type="构装生物",hp=1)
        s["scene_positions"][s.get("scene_location","")]["companion"]=[0,3,4]
        rules.apply(s,[{"op":"feature","name":"圣疗","target":"companion","amount":3}])
        self.assertEqual(s["party"]["companion"]["hp"],1)

    def test_one_surge_per_own_turn_for_both_entry_points(self):
        s=rules.initial();make(s,"战士")
        for _ in range(16):raise_level(s)
        rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"},{"op":"start_combat","actors":["hero","g"]}])
        def current():return s["combat"]["order"][s["combat"]["index"]]
        if current()!="hero":rules.apply(s,[{"op":"turn"}])
        op={"op":"resource","name":"动作如潮"}
        rules.apply(s,[op])
        self.assertEqual(rules.turn_budget(s,"hero")["action"],2)
        with self.assertRaises(ValueError):rules.apply(s,[{**op,"op":"feature"}])
        rules.apply(s,[{"op":"turn"}])
        with self.assertRaises(ValueError):rules.apply(s,[op])
        rules.apply(s,[{"op":"turn"},{**op,"op":"feature"}])
        self.assertEqual(s["party"]["hero"]["resources"]["动作如潮"]["remaining"],0)

    def test_monk_and_land_circle_immunity_use_the_local_feature_text(self):
        for job,sub in (("武僧",""),("德鲁伊","大地结社")):
            with self.subTest(job=job):
                s=rules.initial();make(s,job)
                for n in range(2,11):raise_level(s,**({"subclass":sub} if sub and n==2 else {}))
                c=s["party"]["hero"]
                for ailment in ("disease","poison"):
                    rules.conditions.apply_condition(s,"hero","特殊病症",{"ailment":ailment},[])
                    self.assertNotIn("特殊病症",rules.conditions.all_names(c))
                if job=="武僧":
                    hp=c["hp"]
                    rules.harm(s,"hero",6,[],damage_type="毒素")
                    self.assertEqual(c["hp"],hp)

    def test_same_named_divine_strike_reads_own_domain_and_refuses_wrong_source(self):
        for domain,damage in (("生命领域","光耀"),("诡术领域","毒素")):
            with self.subTest(domain=domain):
                s=rules.initial();make(s,"牧师",subclass=domain)
                for _ in range(7):raise_level(s)
                text,refs=feature_rules.sheet_answer("我的神圣打击怎么用？",s)
                self.assertIn(damage,text)
                self.assertIn(refs[0]["quote"],library.read(refs[0]["id"])["text"])
                self.assertIsNone(feature_rules.sheet_answer("我用神圣打击攻击。",s))
                with self.assertRaises(ValueError):rules.apply(s,[{"op":"feature","name":"神圣打击","page":63 if domain=="生命领域" else 60}])

    def test_spell_or_terrain_selection_cannot_authorize_an_arbitrary_feature(self):
        s=rules.initial();make(s,"游侠")
        c=s["party"]["hero"]
        c["choices"]["魔法奥秘"]=["火球术"]
        for name in ("火球术",c["choices"]["偏好地形"][0]):
            with self.assertRaisesRegex(ValueError,"尚未获得"):rules.apply(s,[{"op":"feature","name":name,"page":241}])
