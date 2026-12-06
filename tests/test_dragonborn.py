import copy
import unittest
import uuid
from unittest.mock import patch

from dm import campaign
from books import library
from dm import player_catalog
from engine import rules as r
from tests import test_quick_build as quick
from tests.test_build import raise_level
from tests.test_quick_selections import choice
from tests.test_rules import make


NAME=r.dragonborn.NAME
ROOM="旧石场"


def arena(ancestor="蓝龙",buddy=True):
    s=r.initial()
    make(s,"战士",name="澈",race="龙裔",ancestry=ancestor)
    if buddy:make(s,"战士","companion",name="绯",race="龙裔",ancestry=ancestor)
    s["scene_location"]=ROOM
    pos={"hero":0,"front":15,"far":30,"rear":-5,"outside":35}
    if buddy:pos["companion"]=5
    s["scene_positions"]={ROOM:pos}
    r.apply(s,[{"op":"spawn","id":key,"monster":"棕熊","name":name} for key,name in (
        ("front","石掌"),("far","树皮"),("rear","岚尾"),("outside","野栗"))])
    return s


def breath(s,request=None,ctx=None,**op):
    return r.apply(s,[{"op":"feature","name":NAME,**op}],user_request=request,travel_context=ctx)


class DragonbornTests(unittest.TestCase):
    def test_ten_ancestries_match_the_separate_phb_rows_and_character_sheet(self):
        page=library.page("phb",34)
        for name in r.build.DRAGONS:
            with self.subTest(name=name):
                s=arena(name);card=r.actor(s,"hero");d=player_catalog.view(card)["dragon_breath"]
                row=next(l for l in page.splitlines() if l.startswith(name[:-1]+" "))
                self.assertIn(d["element"],row);self.assertIn(d["shape"],row);self.assertIn(d["save_name"],row)
                self.assertIn(str(d["length"])+" 尺",row)
                self.assertIn(d["element"],card["resistances"])
                self.assertTrue({"通用语","龙语"}.issubset(card["languages"]))
                self.assertEqual((d["dc"],d["dice"],d["remaining"]),(8+r.mod(card,"con")+r.proficiency(card),"2d6",1))

    def test_explicit_ancestry_is_respected_and_undecided_creation_remains_open(self):
        op={"op":"create","class":"战士","background":"士兵","race":"龙裔","name":"澈"}
        for opts,request in (({},"创建龙裔战士"),({"ancestry":"红龙"},"龙裔的先祖选择黄铜龙"),({"ancestry":"红龙"},"龙族先祖还没选")):
            s=r.initial()
            with self.assertRaises(ValueError):r.apply(s,[{**op,**opts}],user_request=request)
            self.assertFalse(s["party"])
        s=r.initial();r.apply(s,[{**op,"ancestry":"青铜龙"}],user_request="我的龙族先祖选青铜龙")
        self.assertEqual(r.dragonborn.profile(r.actor(s,"hero"))["element"],"闪电")

    def test_same_ray_hits_friend_and_multiple_foes_including_exact_range(self):
        s=arena();before=copy.deepcopy(s)
        with patch("engine.checks.dice",return_value=1):out=breath(s,target="front")
        for key,lost in {"hero":0,"companion":1,"front":2,"far":2,"rear":0,"outside":0}.items():
            self.assertEqual(r.actor(before,key)["hp"]-r.actor(s,key)["hp"],lost,key)
        self.assertEqual(sum("吐息武器：2d6" in x for x in out),1)
        self.assertEqual(sum("吐息敏捷豁免" in x for x in out),3)
        self.assertEqual(s["minutes"],0.1)
        self.assertEqual(r.actor(s,"hero")["resources"][NAME]["remaining"],0)

    def test_green_and_white_save_halves_and_resistance_independently_round_down(self):
        for name in ("绿龙","白龙"):
            s=arena(name);before=copy.deepcopy(s)
            with patch("engine.checks.dice",side_effect=lambda d:20 if d==20 else 3):out=breath(s,direction=1)
            self.assertEqual(r.actor(before,"front")["hp"]-r.actor(s,"front")["hp"],3)
            self.assertEqual(r.actor(before,"companion")["hp"]-r.actor(s,"companion")["hp"],1)
            self.assertEqual(r.actor(s,"far")["hp"],r.actor(before,"far")["hp"])
            self.assertTrue(any("吐息体质豁免" in x for x in out))

    def test_geometry_uses_real_transverse_offsets_and_solid_wall(self):
        case="绯在战线5尺处，向右偏2尺。石掌在战线15尺处，向右偏5尺。澈与树皮之间隔着一堵石墙。"
        for name,touches in (("蓝龙",False),("红龙",True)):
            s=arena(name);base=copy.deepcopy(s)
            with patch("engine.checks.dice",return_value=1):breath(s,ctx={"origin":ROOM,"breath_scene":case},direction=1)
            self.assertEqual(r.actor(s,"front")["hp"]<r.actor(base,"front")["hp"],touches)
            self.assertLess(r.actor(s,"companion")["hp"],r.actor(base,"companion")["hp"])
            self.assertEqual(r.actor(s,"far")["hp"],r.actor(base,"far")["hp"])
        s=arena()
        with patch("engine.checks.dice",return_value=1):out=breath(s,target="front",ctx={"origin":ROOM,"breath_scene":"石掌相对澈具有四分之三掩护。"})
        save=next(x for x in s["rolls"] if "石掌的吐息" in x["text"])
        self.assertEqual(save["modifier"],r.mod(r.actor(s,"front"),"dex")+5)
        self.assertIn("石掌","".join(out))

    def test_no_lists_forged_geometry_spared_allies_missing_locations_or_duplicate_saves(self):
        for bad in ({"targets":["front"]},{"target":"front","exclude":["companion"]},{"direction":0},{"direction":1,"lateral":{"companion":10}},
                    {"direction":1,"amount":40},{"target":"front","direction":-1},{"target":"outside"}):
            s=arena();before=copy.deepcopy(s)
            with self.assertRaises(ValueError):breath(s,**bad)
            self.assertEqual(before,s)
        s=arena();before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"避开"):breath(s,request="我朝石掌喷吐，不能误伤同伴。",target="front")
        with self.assertRaisesRegex(ValueError,"同一动作"):r.apply(s,[{"op":"feature","name":NAME,"target":"front"},{"op":"check","reason":"吐息豁免"}])
        self.assertEqual(before,s)
        del s["scene_positions"][ROOM]["companion"];before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"位置"):breath(s,direction=1)
        self.assertEqual(before,s)
        r.actor(s,"companion").update(travel_separated=True,travel_location="山外")
        breath(s,direction=-1)

    def test_hidden_saves_and_damage_do_not_name_unseen_creatures_in_public_ledger(self):
        s=arena(buddy=False);r.actor(s,"far")["concealed"]=True
        start=len(s["rolls"]);hp=r.actor(s,"far")["hp"]
        with patch("engine.checks.dice",return_value=1):lines=breath(s,direction=1)
        self.assertLess(r.actor(s,"far")["hp"],hp)
        self.assertNotIn("树皮","".join(lines))
        self.assertTrue(any(x["hidden"] and "树皮" in x["text"] for x in s["rolls"][start:]))
        self.assertFalse(any(not x["hidden"] and "树皮" in x["text"] for x in s["rolls"][start:]))

    def test_d20_uses_original_monster_saves_dex_evasion_and_does_not_apply_to_con(self):
        s=arena();s["scene_positions"][ROOM]["dragon"]=10
        r.apply(s,[{"op":"spawn","id":"dragon","monster":"成年蓝龙","name":"雷角"}])
        with patch("engine.checks.dice",return_value=1):breath(s,direction=1)
        row=next(z for z in s["rolls"] if "雷角的吐息" in z["text"])
        self.assertEqual(row["modifier"],5)
        for name,loss in (("红龙",0),("绿龙",3)):
            s=arena(name,buddy=False);make(s,"武僧","companion");s["scene_positions"][ROOM]["companion"]=5
            for _ in range(6):
                c=r.actor(s,"companion");c["xp"]=355000
                r.apply(s,[{"op":"level","actor":"companion","asi":["dex","wis"]}])
            base=r.actor(s,"companion")["hp"]
            with patch("engine.checks.dice",side_effect=lambda d:20 if d==20 else 3):breath(s,direction=1)
            self.assertEqual(base-r.actor(s,"companion")["hp"],loss)

    def test_real_level_breakpoints_action_budget_and_short_and_long_rest(self):
        s=arena(buddy=False)
        for level in range(1,21):
            if level>1:raise_level(s)
            expected=2+sum(level>=k for k in (6,11,16))
            self.assertEqual(r.dragonborn.profile(r.actor(s,"hero"))["dice"],f"{expected}d6")
        with patch("engine.checks.dice",side_effect=(20,1)):
            r.apply(s,[{"op":"start_combat","actors":["hero","front"]}])
        with patch("engine.checks.dice",return_value=1):breath(s,target="front")
        self.assertTrue(any(row["text"].startswith("吐息武器：5d6") for row in s["rolls"]))
        self.assertEqual(s["combat"]["budgets"]["hero"]["action"],0)
        with self.assertRaisesRegex(ValueError,"休"):breath(s,direction=1)
        r.apply(s,[{"op":"end_combat"},{"op":"rest","kind":"short"}])
        self.assertEqual(r.dragonborn.profile(r.actor(s,"hero"))["remaining"],1)
        with patch("engine.checks.dice",return_value=1):breath(s,direction=-1)
        r.apply(s,[{"op":"rest","kind":"long"}])
        self.assertEqual(r.dragonborn.profile(r.actor(s,"hero"))["remaining"],1)

    def test_explicit_origin_includes_every_creature_sharing_the_origin(self):
        s=arena();s["scene_positions"][ROOM]["companion"]=0
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"源点"):breath(s,direction=1,include_origin=True,request="我向前喷吐")
        self.assertEqual(s,before)
        with patch("engine.checks.dice",return_value=1):
            breath(s,direction=1,include_origin=True,request="向战线正向喷吐，范围包括我脚下。")
        for k in ("hero","companion"):
            self.assertLess(r.actor(s,k)["hp"],r.actor(before,k)["hp"])

    def test_other_turn_surprised_or_already_used_action_rolls_nothing_and_spends_nothing(self):
        for first,surprised,used in ((False,False,False),(True,True,False),(True,False,True)):
            s=arena(buddy=False)
            with patch("engine.checks.dice",side_effect=(20,1) if first else (1,20)):
                r.apply(s,[{"op":"start_combat","actors":["hero","front"],"surprised":["hero"] if surprised else []}])
            if used:r.apply(s,[{"op":"use","name":"疾走"}])
            before=copy.deepcopy(s)
            with self.assertRaises(ValueError):breath(s,target="front")
            self.assertEqual(before,s)

    def test_fight_retains_verified_formation_at_setup_and_aim_can_be_diagonal(self):
        s=arena();ctx={"origin":ROOM,"breath_scene":"石掌位于战线15尺处，向右偏15尺。"}
        with patch("engine.checks.dice",side_effect=(20,1,1,1,1,1)):
            r.apply(s,[{"op":"start_combat","actors":["hero","companion","front","far","rear","outside"]}],travel_context=ctx)
        self.assertEqual(s["combat"]["breath_lanes"],{"front":15})
        before=copy.deepcopy(s)
        with patch("engine.checks.dice",return_value=1):breath(s,target="front")
        self.assertLess(r.actor(s,"front")["hp"],r.actor(before,"front")["hp"])
        self.assertEqual(r.actor(s,"companion")["hp"],r.actor(before,"companion")["hp"])
        self.assertEqual(r.actor(s,"far")["hp"],r.actor(before,"far")["hp"])

    def test_remembered_wall_and_unknown_side_or_height_require_fresh_position(self):
        s=arena();ctx={"origin":ROOM,"breath_scene":"澈与石掌之间有一道实墙。"}
        with patch("engine.checks.dice",side_effect=(20,1)):
            r.apply(s,[{"op":"start_combat","actors":["hero","front"]}],travel_context=ctx)
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"可及范围"):breath(s,target="front")
        with self.assertRaisesRegex(ValueError,"横向站位"):breath(s,direction=1,ctx={"origin":ROOM,"breath_scene":"绯站在高台。"})
        self.assertEqual(before,s)
        with patch("engine.checks.dice",return_value=1):breath(s,target="front",ctx={"origin":ROOM,"breath_scene":"澈与石掌之间已无障碍。"})
        self.assertLess(r.actor(s,"front")["hp"],r.actor(before,"front")["hp"])

    def test_dismissed_familiar_is_absent_even_if_owner_and_old_coordinate_are_present(self):
        from tests.test_familiar import seed
        s=seed();make(s,"战士","companion",race="龙裔",ancestry="金龙")
        room=s["scene_location"];s["scene_positions"]={room:{"hero":-5,"companion":0}}
        r.apply(s,[{"op":"cast","spell":"获得魔宠","ritual":True,"form":"猫头鹰","spirit":"精类","point":5}])
        r.apply(s,[{"op":"familiar","mode":"pocket"}])
        r.apply(s,[{"op":"spawn","id":"b","monster":"棕熊"}])
        s["scene_positions"][room]["b"]=10
        hp=r.actor(s,"hero_familiar")["hp"]
        breath(s,actor="companion",target="b")
        self.assertEqual(r.actor(s,"hero_familiar")["hp"],hp)


class DragonbornChat(unittest.TestCase):
    setUp=quick.QuickBuildTests.setUp

    def test_normal_chat_create_breathe_proof_persistence_and_retry(self):
        prompt=choice(quick.request(name="澈",race="龙裔",job="战士",bg="士兵"),"龙族先祖选蓝龙")
        campaign.run(str(uuid.uuid4()),prompt)
        with campaign.connection() as db:
            s,w=campaign.game(db);w["location"]=s["scene_location"]=ROOM
            r.apply(s,[{"op":"spawn","id":"b","name":"石掌","monster":"棕熊"}])
            s["scene_positions"]={ROOM:{"hero":0,"b":10}}
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
        key=str(uuid.uuid4());msg="我朝石掌喷出闪电吐息。"
        got=campaign.run(key,msg)
        self.assertEqual(campaign.run(key,msg),got)
        self.assertEqual(got["party"]["hero"]["dragon_breath"]["remaining"],0)
        self.assertEqual(got["messages"][-1]["stats"]["calls"],0)
        self.assertIn("吐息敏捷豁免",got["messages"][-1]["text"])
        self.assertTrue(any(row["id"]==r.dragonborn.REF for row in got["messages"][-1]["evidence"]))
        self.assertEqual(campaign.snapshot()["party"]["hero"]["choices"]["龙族先祖"],"蓝龙")

