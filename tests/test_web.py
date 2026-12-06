import copy,json,unittest
from unittest.mock import patch
from books import library; from engine import rules as r; from engine import rules_web as web; from dm import spell_case

ROOM="行会练习厅"
FLOOR="室内通道有石板地面，向东伸展。两侧有石柱。"
CTX={"origin":ROOM,"web_terrain":[FLOOR]}

def wizard():
    s=r.initial()
    r.apply(s,[{"op":"create","name":"迟霜","class":"法师","race":"人类","background":"智者"}])
    for xp,extra in ((300,{}),(900,{"spells":[web.NAME]})):
        s["party"]["hero"]["xp"]=xp;r.apply(s,[{"op":"level",**extra}])
    r.apply(s,[{"op":"rest","kind":"long"},{"op":"prepare","prepared":[web.NAME]}])
    s["scene_location"]=ROOM;s["scene_positions"]={ROOM:{"hero":0,"wolf":15}}
    return s

def cast(s,**kw):
    return r.apply(s,[{"op":"cast","spell":web.NAME,"point":10,"anchor":"floor",**kw}],travel_context=CTX)

def battle(s,wolf=5):
    r.apply(s,[{"op":"spawn","id":"wolf","monster":"狼"}])
    with patch("engine.checks.dice",side_effect=(20,1)):
        r.apply(s,[{"op":"start_combat","actors":["hero","wolf"],"positions":{"hero":0,"wolf":wolf}}])

def turn(s,die=20):
    with patch("engine.checks.dice",return_value=die):return r.apply(s,[{"op":"turn"}])

class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.template=wizard()
    def setUp(self):self.s=copy.deepcopy(self.template)

    def test_fractional_segment_reaching_web_edge(self):
        s=self.s;battle(s);cast(s);turn(s)
        with patch("engine.checks.dice",return_value=1):
            reached=web.walk(s,"wolf",9.5,10.25,[])
        self.assertEqual(reached,10)
        self.assertIn("束缚",r.effects.effect_names(r.actor(s,"wolf")))

    def test_verified_ground_and_range_slot_undo(self):
        s=self.s;before=copy.deepcopy(s)
        self.assertTrue(spell_case.has_resolver(web.NAME));self.assertIn("2d4",library.read(web.REF)["text"])
        for op,ctx in [({"anchor":"pair","anchor_quote":"不存在的两棵树"},CTX),({"point":61},CTX),({"anchor":"floor","web_evidence":"自称地板"},None),
                       ({"anchor":"floor"},{"origin":"别处","web_terrain":[FLOOR]})]:
            with self.assertRaises(ValueError):r.apply(s,[{"op":"cast","spell":web.NAME,"anchor":"floor",**op}],travel_context=ctx)
            self.assertEqual(before,s)
        with self.assertRaises(ValueError):r.apply(s,[{"op":"cast","spell":web.NAME},{"op":"effect","source":web.REF,"name":"束缚"}],travel_context=CTX)
        self.assertEqual(before,s)
        cast(s,anchor="pair",anchor_quote=FLOOR)
        w=web.rows(s)[0];self.assertEqual(w["dc"],13);self.assertEqual(w["point"],10)
        self.assertEqual(r.actor(s,"hero")["slots"][1],before["party"]["hero"]["slots"][1]-1)
        self.assertEqual(w["anchor"],"pair")

    def test_elevated_cast_measures_range_and_preserves_web_origin(self):
        s=self.s
        s["scene_positions"][ROOM]["hero"]=[0,10,84]
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"60尺"):cast(s,point=[37,10,36])
        self.assertEqual(before,s)
        cast(s,point=[36,10,36])
        w=web.rows(s)[0]
        self.assertEqual(web.cell(w,[36,10,36]),"0")
        self.assertIsNone(web.cell(w,36))
        self.assertEqual(web.difficult(s,"hero",36,56),0)
        self.assertEqual(r.actor(s,"hero")["slots"][1],before["party"]["hero"]["slots"][1]-1)

    def test_cross_on_raised_walkway_keeps_elevation_and_checks_only_occupied_web(self):
        s=self.s
        s["scene_positions"][ROOM]["hero"]=[0,10,15]
        cast(s,point=[5,10,15])
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"移动不足"):
            r.apply(s,[{"op":"web","mode":"cross","feet":20}])
        self.assertEqual(s,before)
        op={"op":"web","mode":"cross","feet":10}
        below=copy.deepcopy(s)
        below["scene_positions"][ROOM]["hero"]=[0,10,0]
        with patch("engine.checks.dice",side_effect=AssertionError("从下方通过无需豁免")):r.apply(below,[op])
        self.assertEqual(web.position(below,"hero"),[10,10,0])
        with patch("engine.checks.dice",return_value=1):r.apply(s,[op])
        self.assertEqual(web.position(s,"hero"),[5,10,15])
        self.assertIn("束缚",r.effects.effect_names(r.actor(s,"hero")))

    def test_move_check_stops_at_entry_when_failed_and_action_escape(self):
        s=self.s;battle(s);cast(s);turn(s)
        with patch("engine.checks.dice",return_value=1):
            out=r.apply(s,[{"op":"move","actor":"wolf","feet":12}])
        self.assertTrue(any("敏捷豁免" in x for x in out));self.assertEqual(s["combat"]["positions"]["wolf"],10)
        self.assertEqual(s["combat"]["budgets"]["wolf"]["feet"],35);self.assertIn("束缚",r.effects.effect_names(r.actor(s,"wolf")))
        with patch("engine.checks.dice",return_value=20):out=r.apply(s,[{"op":"web","mode":"escape","actor":"wolf"}])
        self.assertIn("力量检定","".join(out));self.assertEqual(s["combat"]["budgets"]["wolf"]["action"],0)
        self.assertNotIn("束缚",r.effects.effect_names(r.actor(s,"wolf")))
        r.apply(s,[{"op":"move","actor":"wolf","feet":5}]);self.assertEqual(s["combat"]["budgets"]["wolf"]["feet"],25)
        self.assertEqual(web.difficult(s,"wolf",0,40),20)

    def test_starts_in_web_current_initiative_and_repeated_save(self):
        s=self.s;battle(s,15);before=len(s["rolls"]);cast(s)
        self.assertEqual(len(s["rolls"]),before)
        first=turn(s,1);self.assertIn("束缚","".join(first))
        turn(s);second=turn(s,20);self.assertIn("敏捷豁免","".join(second))
        self.assertIn("束缚",r.effects.effect_names(r.actor(s,"wolf")))
        r.apply(s,[{"op":"end_concentration","actor":"hero"}])
        self.assertFalse(web.rows(s));self.assertNotIn("束缚",r.effects.effect_names(r.actor(s,"wolf")))

    def test_fire_burns_only_one_cube_on_igniters_next_turn(self):
        s=self.s;r.actor(s,"hero")["inventory"].update(火把=1,火绒盒=1)
        r.apply(s,[{"op":"web","mode":"light_torch"}])
        # Free the staff hand for the spell while keeping the burning torch in off hand.
        r.actor(s,"hero")["hands"]["main"]=""
        battle(s,5);cast(s,point=5);turn(s);turn(s)
        r.apply(s,[{"op":"web","mode":"ignite","point":5}]);w=web.rows(s)[0]
        before=r.actor(s,"wolf")["hp"]
        turn(s,2)
        self.assertLess(r.actor(s,"wolf")["hp"],before);self.assertIn("0",w["burning"])
        turn(s)
        w=web.rows(s)[0];self.assertIn("0",w["burned"]);self.assertNotIn("1",w["burned"])
        self.assertNotIn("束缚",r.effects.effect_names(r.actor(s,"wolf")))
        self.assertEqual(web.difficult(s,"hero",5,25),15)

    def test_fireball_ignites_existing_web_and_records_next_turn_damage(self):
        s=self.s
        battle(s,15)
        r.actor(s,"wolf").update(hp=100,max_hp=100)
        cast(s)
        turn(s);turn(s)
        r.build.innate(r.actor(s,"hero"),"火球术",3,"int","测试授予")
        with patch("engine.checks.dice",return_value=2):
            out=r.apply(s,[{"op":"cast","spell":"火球术","point":30}])
        self.assertTrue(any("火球点燃" in line for line in out))
        w=web.rows(s)[0]
        self.assertIn("1",w["burning"])
        self.assertNotIn("0,3,0",w["burning"])
        hp=r.actor(s,"wolf")["hp"]
        out=turn(s,2)
        self.assertEqual(r.actor(s,"wolf")["hp"],hp-4)
        self.assertTrue(any("燃烧的蛛网" in line for line in out))
        turn(s)
        self.assertIn("1",web.rows(s)[0]["burned"])

    def test_turn_start_resolves_the_occupied_web_cube_in_three_dimensions(self):
        s=self.s
        battle(s,15);cast(s)
        w=web.rows(s)[0]
        w["burning"]["1,1,0"]={"actor":"hero","at":s["minutes"]}
        for point,inside,burning in (([15,0,0],True,False),([15,5,5],False,False),
                                     ([15,20,0],False,False),([15.5,5,4.9],True,True)):
            with self.subTest(point=point):
                s["combat"]["positions"]["wolf"]=point
                hp=r.actor(s,"wolf")["hp"]
                out=[]
                with patch("engine.checks.dice",return_value=2):web.turn_start(s,"wolf",out)
                self.assertEqual(hp-r.actor(s,"wolf")["hp"],4 if burning else 0)
                self.assertEqual(web.obscured(s,"hero","wolf",{"sense":"视觉","skill":"察觉"}),inside)

    def test_torch_reach_uses_actors_three_dimensional_position(self):
        s=self.s
        cast(s,point=5)
        hero=r.actor(s,"hero")
        hero["inventory"].update(火把=1,火绒盒=1)
        r.apply(s,[{"op":"web","mode":"light_torch"}])
        op={"op":"web","mode":"ignite","point":5,"row":2}
        s["scene_positions"][ROOM]["hero"]=[2,10,5]
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"触及"):r.apply(s,[op])
        self.assertEqual(s,before)
        s["scene_positions"][ROOM]["hero"]=[2,10,4]
        r.apply(s,[op])
        self.assertEqual(set(web.rows(s)[0]["burning"]),{"0,2,0"})

    def test_fire_demands_real_flame_and_grid_and_terrain(self):
        s=self.s;cast(s,point=0)
        for op in [{"mode":"ignite","point":0,"fire_quote":"手上有火"},{"mode":"ignite","point":0,"height":1},{"mode":"light_torch"}]:
            before=copy.deepcopy(s)
            with self.assertRaises(ValueError):r.apply(s,[{"op":"web",**op}],travel_context=CTX)
            self.assertEqual(s,before)
        with self.assertRaises(ValueError):r.apply(s,[{"op":"web","mode":"ignite","point":0,"fire_quote":"坐标0尺有燃烧的火盆"}],travel_context=CTX)
        rc={**CTX,"web_terrain":[*CTX["web_terrain"],"坐标0尺有燃烧的火盆"]}
        r.apply(s,[{"op":"web","mode":"ignite","point":0,"fire_quote":"坐标0尺有燃烧的火盆"}],travel_context=rc)
        r.clock(s,.1);self.assertIn("0",web.rows(s)[0]["burned"])

    def test_moving_inside_reentry_and_next_turn_use_distinct_web_triggers(self):
        s=self.s
        battle(s,5)
        cast(s,point=10)
        turn(s)
        def move(feet):
            return r.apply(s,[{"op":"move","actor":"wolf","feet":feet}])
        with patch("engine.checks.dice",return_value=20):
            for feet,expected in ((5,1),(1,0),(-2,0),(1,1)):
                out=move(feet)
                self.assertEqual(sum("蛛网术敏捷豁免" in line for line in out),expected)
        self.assertEqual(web.position(s,"wolf"),10)
        turn(s)
        out=turn(s,1)
        self.assertEqual(sum("蛛网术敏捷豁免" in line for line in out),1)
        self.assertIn("束缚",r.effects.effect_names(r.actor(s,"wolf")))

    def test_forced_entry_other_turn_release_and_no_repeat_save(self):
        s=self.s;battle(s,5);cast(s);n=len(s["rolls"])
        r.conditions.move(s,"wolf",{"feet":10},[],forced=True);self.assertEqual(len(s["rolls"]),n)
        turn(s,1);self.assertIn("束缚",r.effects.effect_names(r.actor(s,"wolf")))
        turn(s);r.conditions.move(s,"wolf",{"feet":25},[],forced=True)
        self.assertNotIn("束缚",r.effects.effect_names(r.actor(s,"wolf")))
        self.assertNotIn("敏捷豁免","".join(turn(s)))

    def test_obscured_not_attack_or_hearing_and_ooc_cross_and_expiry(self):
        s=self.s;cast(s,point=5);op={"op":"web","mode":"cross","feet":10}
        with patch("engine.checks.dice",return_value=1):r.apply(s,[op])
        self.assertEqual(web.position(s,"hero"),5);self.assertIn("束缚",r.effects.effect_names(r.actor(s,"hero")))
        self.assertEqual(r.effects.roll_adjustments(s,"hero",None,False,None,0,False,"wis",False,{"skill":"察觉","sense":"sight"})[0],-1)
        self.assertEqual(r.effects.roll_adjustments(s,"hero",None,False,None,0,False,"wis",False,{"skill":"察觉","sense":"hearing"})[0],0)
        saved=json.loads(json.dumps(s));r.clock(saved,61);self.assertFalse(web.rows(saved))
        self.assertNotIn("束缚",r.effects.effect_names(r.actor(saved,"hero")))

    def test_breaking_free_restores_remaining_movement_after_start_restriction(self):
        s=self.s;battle(s,15);cast(s);turn(s,1)
        self.assertEqual(s["combat"]["budgets"]["wolf"]["feet"],0)
        with patch("engine.checks.dice",return_value=20):r.apply(s,[{"op":"web","mode":"escape","actor":"wolf"}])
        self.assertEqual(s["combat"]["budgets"]["wolf"]["feet"],40)
        r.apply(s,[{"op":"move","actor":"wolf","feet":5}])
        self.assertEqual(s["combat"]["positions"]["wolf"],20)

    def test_five_foot_cells_separate_across_and_along_floor(self):
        s=self.s;cast(s,point=0);w=web.rows(s)[0]
        self.assertEqual(web.square(w,0,1,0),"0,1,0");self.assertEqual(web.square(w,5,0,0),"1")
        with self.assertRaises(ValueError):web.square(w,0,0,1)
        w["burning"]={"0":{"at":s["minutes"],"actor":"hero"}};web.burn_out(s,w,"0",[])
        self.assertIsNone(web.cell(w,0));self.assertEqual(web.square(w,0,1,0),"0,1,0")

    def test_free_web_last_until_casters_next_turn(self):
        s=self.s;battle(s,15);cast(s,anchor="free");turn(s,1)
        self.assertTrue(web.rows(s));turn(s);self.assertFalse(web.rows(s))
        s=wizard();cast(s,anchor="free");r.clock(s,.1);self.assertFalse(web.rows(s))

if __name__=="__main__":unittest.main()

