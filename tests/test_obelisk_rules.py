"""Exercise the adventure's printed stat blocks through the engine."""
import copy
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import item_actions as book_actions
from books import library
from engine import rules as r
from dm import spell_case
from tests.test_rules import make


class ObeliskRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for scope in (patch.dict(library.PATTERNS),patch.dict(library.LABELS),patch.object(library,"DB",library.DB),patch.object(library,"_ready",None)):
            scope.start();cls.addClassCleanup(scope.stop)
        library.bind_adventure("shattered_obelisk_full")
        library.prepare()
        names=re.findall(r"^>## (.+)$",library._files()["campaign"].read_text(encoding="utf8"),re.M)
        cls.monsters=[m for n in dict.fromkeys(names) if (m:=library.monster(n))]
        cls.template=r.initial();make(cls.template)
        cls.template["scene_location"]="庭院"
        cls.template["party"]["hero"].update(hp=1000,max_hp=1000)

    def arena(self,m):
        state=copy.deepcopy(self.template)
        r.apply(state,[{"op":"spawn","id":"m","monster":m["name"]},{"op":"start_combat","actors":["hero","m"],"positions":{"hero":5,"m":0}}])
        state["combat"]["index"]=state["combat"]["order"].index("m")
        return state

    def test_combinations(self):
        monsters=[m for m in self.monsters if "多重攻击" in m["stat_traits"]]
        self.assertEqual(len(monsters),29)
        for m in monsters:
            with self.subTest(name=m["name"]):
                line=m["stat_traits"]["多重攻击"].split("。")[0]
                branches=re.split(r"或者(?=进行|发动|一)|或(?!者)",line)
                count=None
                for option,branch in enumerate(branches,1):
                    nums=re.findall(r"([一二两三四])次",branch)
                    if nums:count=sum(r.statblocks.NUM[n] for n in nums)
                    seq=r.multiattack_combo(m,option)
                    self.assertEqual(len(seq),count)
                    self.assertTrue(set(seq)<={a["name"] for a in m["attacks"]})
                    s=self.arena(m)
                    with patch("engine.checks.dice",return_value=10):
                        r.apply(s,[dict(op="monster_action",actor="m",name="多重攻击",option=option,target="hero")])
                    self.assertEqual(s["combat"]["budgets"]["m"]["action"],0)

    def test_charges(self):
        total=0
        for m in self.monsters:
            for name,spec in m.get("charged_actions",{}).items():
                total+=1
                for option in m.get("charge_options",{}).get(name,{}) or [None]:
                    with self.subTest(monster=m["name"],name=name,option=option):
                        s=self.arena(m);op=dict(op="monster_action",actor="m",target="hero",name=name,destination=50,point=5)
                        if option:op["option"]=option
                        with patch("engine.checks.dice",return_value=1):r.apply(s,[op])
                        self.assertIn(name,s["enemies"]["m"]["spent_actions"])
                        raw=library.read(library.statblock_id(m["source"]))["text"]
                        heading=""
                        for line in raw.splitlines():
                            if line.startswith(">### "):heading=line[5:].strip()
                            if line.startswith(">***"+name) and "充能" in line:break
                        budget=s["combat"]["budgets"]["m"]
                        self.assertEqual((budget["action"],budget["bonus"]),
                                         (1,0) if heading=="附赠动作" else (0,1))
                        self.assertTrue(any(row.get("dc") for row in s["rolls"]))
        self.assertEqual(total,18)

    def test_legend(self):
        m=next(m for m in self.monsters if m.get("legendary_actions"));s=self.arena(m);out=[]
        self.assertEqual(m["legendary_max"],3)
        with patch("engine.checks.dice",return_value=2):
            for _ in range(5):self.assertTrue(r.d20(s,out,"豁免",0,25,actor_key="m",save_ability="wis")[0])
            self.assertFalse(r.d20(s,out,"豁免",0,25,actor_key="m",save_ability="wis")[0])
        s["combat"]["index"]=s["combat"]["order"].index("hero")
        s["party"]["hero"].update(concentration="祝福术",concentration_until=5)
        with patch("engine.checks.dice",return_value=20):
            r.apply(s,[{"op":"turn","legendary":{"m":{"name":"投射爪击","target":"hero"}}}])
        self.assertFalse(s["party"]["hero"]["concentration"])
        self.assertEqual(s["enemies"]["m"]["legendary_remaining"],3)

    def test_named_equipment(self):
        s=self.arena(self.monsters[0]);c=s["party"]["hero"]
        s["combat"]["index"]=s["combat"]["order"].index("hero")
        for name,base in (("弑灵者","巨斧"),("砍伐者","战斧"),("光明使者","硬头锤"),("荧光战镐","战镐")):
            c["inventory"][name]=1
            self.assertEqual(r.weapon_data(name,c)["base"],base)
            self.assertEqual(r.weapon_data(name,c)["bonus"],int(not book_actions.equipment(name)["need"]))
            c.setdefault("attuned",[]).append(name)
            r.build.equip_hands(c,{"main":name,"off":""})
            self.assertEqual(r.weapon_data(name,c)["bonus"],1)
            s["combat"]["budgets"]["hero"]=r.budget_for(c)
            s["enemies"]["m"].update(status="alive",hp=200,max_hp=200)
            with patch("engine.checks.dice",return_value=20):r.attack(s,{"actor":"hero","target":"m","weapon":name},[])
        c["armor"]="龙之守护"
        self.assertIn(("龙之守护 · 魔法加值",1),r.ac_components(c))
        c["armor"]=""
        base_speed=r.effects.speed(c)
        for name in ("心灵守卫王冠","迅捷护腕"):
            hit=next(h for h in library.lookup(name,["campaign"],5) if library.adventure_item_entry(h))
            c["inventory"][name]=1;c["attuned"].append(name)
            r.process(s,dict(op="wear_magic",item=name,source=hit["id"]),[],[hit])
        self.assertEqual(r.effects.speed(c),base_speed+10)
        self.assertTrue(book_actions.save_advantage(c,"wis",{}))
        hp=c["hp"];r.harm(s,"hero",10,[],damage_type="心灵");self.assertEqual(c["hp"],hp-5)
        book_actions.check_requirement({"class_levels":{"邪术师":1}},"由魔契师或法师",[])
        c["inventory"]["蜘蛛法杖"]=1;c["hands"]["main"]="蜘蛛法杖";c["attuned"].append("蜘蛛法杖")
        s["combat"]["budgets"]["hero"]=r.budget_for(c)
        slots=list(c["slots"])
        r.apply(s,[dict(op="cast",item="蜘蛛法杖",spell="蛛网术",point=0)])
        self.assertEqual(s["web_areas"][-1]["dc"],15)
        self.assertEqual(s["party"]["hero"]["item_charges"]["蜘蛛法杖"]["remaining"],8)
        self.assertEqual(s["party"]["hero"]["slots"],slots)

    def test_saves_and_stillness(self):
        s=self.arena(self.monsters[0]);hero=s["party"]["hero"]
        comp=make(s,"圣武士","companion")
        comp["class_levels"]["圣武士"]=6;comp["abilities"]["cha"]=18
        s["combat"]["positions"]["companion"]=10
        base=r._base_save_bonus(s,"hero","dex")
        self.assertEqual(r.save_bonus(s,"hero","dex"),base+4)
        s["combat"]["positions"]["companion"]=26
        self.assertEqual(r.save_bonus(s,"hero","dex"),base)
        comp["class_levels"]["圣武士"]=18
        self.assertEqual(r.save_bonus(s,"hero","dex"),base+4)
        s["combat"]["index"]=s["combat"]["order"].index("hero")
        hero=s["party"]["hero"];hero["class_levels"]["武僧"]=7
        hero["conditions"]=["魅惑","恐慌"]
        r.apply(s,[dict(op="feature",name="心如止水",condition="魅惑")])
        self.assertEqual(s["party"]["hero"]["conditions"],["恐慌"])
        self.assertEqual(s["combat"]["budgets"]["hero"]["action"],0)
        with patch("engine.checks.dice",return_value=10):
            for cover,bonus in (("half",2),("three_quarters",5)):
                self.assertTrue(r.d20(s,[],"掩护",0,10+bonus,actor_key="hero",save_ability="dex",context={"cover":cover})[0])

    def test_high_spells(self):
        from tests.test_build import raise_level
        s=r.initial();make(s,"牧师");s["scene_location"]="营地"
        for _ in range(8):raise_level(s)
        make(s,"法师","companion")
        r.apply(s,[dict(op="rest",kind="long"),dict(op="prepare",prepared=["高等复原术"],**{"class":"牧师"})])
        powder="钻石粉（100gp）"
        c=s["party"]["hero"];c["inventory"][powder]=1;c["hands"]={"main":"","off":""}
        r.conditions.apply_condition(s,"companion","石化",{},[])
        r.apply(s,[dict(op="cast",spell="高等复原术",target="companion",item=powder)])
        self.assertNotIn("石化",r.conditions.all_names(s["party"]["companion"]))
        self.assertFalse(s["party"]["hero"]["inventory"].get(powder))
        # A level-nine wizard who knows both spells; exercise the same public cast operation.
        s=r.initial();make(s,"法师")
        for i in range(8):raise_level(s,**({"subclass":"塑能学派"} if i==0 else {}))
        make(s,"战士","companion");s["scene_location"]="营地"
        c=s["party"]["hero"]
        c["spellbooks"]["法师"]["spells"]+=["任意门","放逐术"]
        c["inventory"]["材料包"]=1;c["hands"]={"main":"","off":""}
        s["scene_positions"]={"营地":{"hero":0,"companion":5}}
        r.apply(s,[dict(op="rest",kind="long"),dict(op="prepare",prepared=["任意门","放逐术"],**{"class":"法师"})])
        r.apply(s,[dict(op="cast",spell="任意门",targets=["companion"],willing_targets=["companion"],point=500)])
        self.assertEqual(s["scene_positions"]["营地"],{"hero":500,"companion":500})
        for name in ("高等复原术","任意门","放逐术"):self.assertTrue(spell_case.has_resolver(name))
        cast=dict(op="cast",spell="放逐术",targets=["companion"])
        with self.assertRaises(ValueError):r.apply(s,[{**cast,"cover":"total"}])
        with patch("engine.checks.dice",return_value=1):r.apply(s,[cast])
        self.assertTrue(s["party"]["companion"]["banished"])
        self.assertIsNone(r.divination.where(s,"companion"))
        r.apply(s,[dict(op="end_concentration")])
        self.assertNotIn("banished",s["party"]["companion"])
        self.assertEqual(abs(s["scene_positions"]["营地"]["companion"]-500),5)
