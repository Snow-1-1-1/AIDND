import unittest
from unittest.mock import patch

from engine import rules as r
from tests.test_rules import make


class BladeBarrierTests(unittest.TestCase):
    def test_sacred_flame_uses_printed_dragon_save_across_wall(self):
        state=r.initial()
        make(state,"牧师")
        r.apply(state,[dict(op="spawn",id="dragon",monster="成年红龙")])
        r.apply(state,[dict(op="equip",main="",off="",shield=False)])
        hero=r.actor(state,"hero")
        state["scene_location"]="营地"
        state["scene_positions"]={"营地":{"hero":-5,"dragon":5}}
        hero.update(concentration="剑刃护壁",concentration_until=999,blade_barrier=dict(
            shape="直墙",point=[0,-5,0],end=[0,5,0],height=10,thickness=2,place="营地"))
        self.assertTrue(r.blade_wall_cover(state,"hero","dragon"))
        with patch("engine.checks.dice",return_value=12):
            r.apply(state,[dict(op="cast",spell="圣火术",target="dragon")])
        save=state["rolls"][-1]
        self.assertEqual((save["modifier"],save["total"]),(6,18))
        from engine import rules_spells
        for spell,modifier in (("枯萎术",13),("怪物定身术",7)):
            with self.subTest(spell=spell),patch("engine.checks.dice",return_value=12):
                before=len(state["rolls"])
                rules_spells.effect(state,{"target":"dragon"},[],"hero",spell,5,5,4)
                save,=[row for row in state["rolls"][before:] if "modifier" in row]
                self.assertEqual((save["modifier"],save["total"]),(modifier,12+modifier))

    def test_invalid_wall_preserves_previous_concentration_and_slot(self):
        import copy
        from tools import audit_spell_capabilities as audit
        state=audit.fresh("牧师")
        while r.actor(state,"hero")["level"]<11:audit.level(state)
        state=audit.build({("牧师",11):state},"牧师",6,"剑刃护壁")
        state["scene_location"]="营地"
        state["scene_positions"]={"营地":{"hero":0}}
        r.actor(state,"hero").update(concentration="祝福术",concentration_until=state["minutes"]+1)
        op=dict(op="cast",spell="剑刃护壁",shape="环形墙",point=90,diameter=60)
        before=copy.deepcopy(state)
        for invalid in ({"diameter":61},{"point":91},{"height":21},{"thickness":6},{"shape":"直墙","end":191}):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):r.apply(state,[{**op,**invalid}])
            self.assertEqual(state,before)
        r.apply(state,[op])
        self.assertEqual(r.actor(state,"hero")["blade_barrier"]["diameter"],60)
        from dm import campaign
        sheet=campaign.public_party(state)["hero"]["blade_barrier"]
        self.assertEqual(sheet["remaining_seconds"],600)
        self.assertEqual(sheet["point"],[90,0,0])
        r.apply(state,[dict(op="end_concentration")])
        self.assertNotIn("blade_barrier",campaign.public_party(state)["hero"])

    def test_directional_spells_and_fireball_at_wall(self):
        from engine import rules_spells
        state=r.initial()
        make(state)
        r.apply(state,[dict(op="spawn",id="g",monster="地精")])
        state["scene_location"]="营地"
        state["scene_positions"]={"营地":{"hero":-5,"g":5}}
        hero=r.actor(state,"hero")
        hero.update(concentration="剑刃护壁",blade_barrier=dict(
            shape="直墙",point=[0,-5,0],end=[0,5,0],height=10,thickness=2,place="营地"))
        target=r.actor(state,"g")
        target.update(hp=150,max_hp=150)
        base=r.mod(target,"dex")
        for spell,level,bonus in (("燃烧之手",1,5),("闪电束",3,5),("火球术",3,0)):
            with self.subTest(spell=spell),patch("engine.checks.dice",return_value=3):
                before=len(state["rolls"])
                op={"target":"g"}
                if spell=="火球术":op["point"]=-2
                rules_spells.effect(state,op,[],"hero",spell,level,level,4)
                save,=[row for row in state["rolls"][before:] if "敏捷豁免" in row["text"]]
                self.assertEqual(save["modifier"],base+bonus)

    def test_wall_cover_uses_largest_bonus(self):
        state=r.initial()
        make(state)
        r.apply(state,[dict(op="spawn",id="g",monster="地精")])
        state["scene_location"]="营地"
        state["scene_positions"]={"营地":{"hero":-10,"g":10}}
        r.actor(state,"hero").update(concentration="剑刃护壁",blade_barrier=dict(
            shape="直墙",point=[0,-10,0],end=[0,10,0],height=20,thickness=5,place="营地"))
        with patch("engine.checks.dice",return_value=12):
            for cover in ("half","three_quarters"):
                ok,_=r.d20(state,[],"隔墙射击",0,10,attack=True,actor_key="hero",target_key="g",context={"cover":cover})
                self.assertFalse(ok)
            ok,_=r.d20(state,[],"隔墙吐息",0,18,actor_key="g",target_key="hero",save_ability="dex",context={"save_cover_bonus":2})
            self.assertFalse(ok)
            self.assertEqual(state["rolls"][-1]["modifier"],5)
            state["scene_positions"]["营地"]["g"]=-5
            ok,_=r.d20(state,[],"同侧射击",0,10,attack=True,actor_key="hero",target_key="g")
            self.assertTrue(ok)
            positions=state["scene_positions"]["营地"]
            for height,covered in ((10,True),(25,False)):
                positions.update(hero=[-10,-5,height+4],g=[10,5,height-4])
                self.assertEqual(r.blade_wall_cover(state,"hero","g"),covered)
            wall=r.actor(state,"hero")["blade_barrier"]
            wall.update(shape="环形墙",diameter=20)
            positions.update(hero=[0,-10,30],g=[9,-10,0])
            self.assertTrue(r.blade_wall_cover(state,"hero","g"))
            positions["g"]=[0,-10,0]
            self.assertFalse(r.blade_wall_cover(state,"hero","g"))

    def test_web_and_wall_share_difficult_terrain_cost(self):
        from tests.test_web import ROOM,battle,cast,wizard
        state=wizard()
        battle(state)
        cast(state)
        r.actor(state,"hero").update(hp=150,max_hp=150)
        wolf=r.actor(state,"wolf")
        wolf.update(concentration="剑刃护壁",concentration_until=999,
                    blade_barrier=dict(shape="直墙",point=[8,0,0],end=[12,0,0],
                                      height=20,thickness=2,place=ROOM,dc=12))
        # Web starts at 10. Of the wall's four feet, two overlap it.
        with patch("engine.checks.dice",side_effect=lambda sides:20 if sides==20 else 2):
            r.apply(state,[dict(op="move",actor="hero",feet=15)])
        self.assertEqual(r.turn_budget(state,"hero")["feet"],8)

    def test_losing_web_does_not_refund_distance_already_walked(self):
        from tests.test_web import ROOM,battle,cast,wizard
        state=wizard()
        battle(state)
        cast(state)
        r.actor(state,"hero").update(hp=100,max_hp=100)
        r.actor(state,"wolf").update(concentration="剑刃护壁",concentration_until=999,
                    blade_barrier=dict(shape="直墙",point=[15,0,0],end=[17,0,0],
                                      height=20,thickness=2,place=ROOM,dc=15))
        with patch("engine.checks.dice",side_effect=[20,1,*([3]*6),1]):
            r.apply(state,[dict(op="move",actor="hero",feet=18)])
        self.assertFalse(r.actor(state,"hero").get("concentration"))
        self.assertEqual(r.turn_budget(state,"hero")["feet"],5)

    def test_crossing_entire_wall_and_forced_reentry(self):
        state=r.initial()
        make(state)
        state["scene_location"]="营地"
        r.apply(state,[dict(op="spawn",id="g",monster="地精")])
        hero=r.actor(state,"hero")
        hero.update(concentration="剑刃护壁",concentration_until=999,
                    blade_barrier=dict(shape="直墙",point=[0,-10,0],end=[0,10,0],
                                      height=20,thickness=1,place="营地",dc=15))
        r.actor(state,"g").update(hp=60,max_hp=60)
        with patch("engine.checks.dice",side_effect=[1,20]):
            r.apply(state,[dict(op="start_combat",actors=["hero","g"],positions={"hero":-40,"g":-5})])
        with patch("engine.checks.dice",side_effect=[1,*([3]*6)]):
            r.apply(state,[dict(op="move",actor="g",feet=10)])
            self.assertEqual(r.turn_budget(state,"g")["feet"],19)
            r.conditions.move(state,"g",{"feet":-10},[],forced=True)
            self.assertEqual(r.turn_budget(state,"g")["feet"],19)
        self.assertEqual(r.actor(state,"g")["hp"],42)
        r.next_turn(state,[])
        with patch("engine.checks.dice",side_effect=[20,*([3]*6)]):
            r.conditions.move(state,"g",{"feet":10},[],forced=True)
        self.assertEqual(r.actor(state,"g")["hp"],33)

    def test_crossing_ring_in_both_directions(self):
        wall=dict(shape="环形墙",point=[0,0,0],diameter=60,thickness=2,height=20)
        for start,end in ((-40,40),(40,-40),(-29,29),(0,30)):
            self.assertTrue(r.blade_wall_entered(wall,start,end))
        for start,end in ((-29,-35),(28,30),(0,20),(40,50)):
            self.assertFalse(r.blade_wall_entered(wall,start,end))

    def test_lethal_wall_stops_walk_at_entry(self):
        state=r.initial()
        make(state)
        state["scene_location"]="营地"
        r.apply(state,[dict(op="spawn",id="g",monster="地精")])
        r.actor(state,"hero").update(concentration="剑刃护壁",concentration_until=999,
                    blade_barrier=dict(shape="直墙",point=[0,-5,0],end=[0,5,0],
                                      height=20,thickness=2,place="营地",dc=15))
        with patch("engine.checks.dice",side_effect=[1,20]):
            r.apply(state,[dict(op="start_combat",actors=["hero","g"],positions={"hero":-20,"g":-5})])
        with patch("engine.checks.dice",side_effect=[1,*([3]*6)]):
            r.apply(state,[dict(op="move",actor="g",feet=10)])
        self.assertEqual(r.actor(state,"g")["hp"],0)
        self.assertEqual(state["combat"]["positions"]["g"],-1)
        self.assertEqual(r.turn_budget(state,"g")["distance_moved"],4)
