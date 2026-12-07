from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from dm import campaign
from dm import director
from books import library
from engine import rules
from dm import spell_copy
from tests.test_rules import make


class SpellCopyTests(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial()
        c=make(self.s)
        c["inventory"].update({"金币":100,"易容术卷轴":1,"导师法术书（易容术、警报术）":1})
        self.op={"op":"scribe","spell":"易容术","item":"易容术卷轴"}

    def test_preparing_the_whole_new_list_takes_time_and_requires_the_wizards_book(self):
        rules.apply(self.s,[{"op":"rest","kind":"long"}])
        c=self.s["party"]["hero"]
        c["inventory"]["法术书"]=0
        op={"op":"prepare","prepared":["获得魔宠","护盾术"]}
        before=deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"研读"):rules.apply(self.s,[op])
        self.assertEqual(before,self.s)
        rules.apply(self.s,[{"op":"prepare","prepared":c["prepared"]}])
        self.s["party"]["hero"]["inventory"]["法术书"]=1
        rules.apply(self.s,[op])
        self.assertEqual(self.s["minutes"],before["minutes"]+2)
        self.assertEqual(self.s["party"]["hero"]["prepared"],op["prepared"])
        with self.assertRaisesRegex(ValueError,"已经更换"):rules.apply(self.s,[{"op":"prepare","prepared":["法师护甲"]}])
        with self.assertRaisesRegex(ValueError,"由引擎计时"):
            campaign.reconcile_action_time({"ops":[op,{"op":"advance","minutes":2}]},"我准备这两个法术")

    def test_two_characters_can_prepare_together_or_in_order(self):
        make(self.s,"牧师","companion")
        rules.apply(self.s,[{"op":"rest","kind":"long"}])
        later=deepcopy(self.s);sequential=deepcopy(self.s);start=self.s["minutes"]
        ops=[{"op":"prepare","prepared":["获得魔宠","护盾术"]},
             {"op":"prepare","actor":"companion","prepared":["疗伤术","命令术"]}]
        rules.apply(self.s,ops,user_request="我们同时各自准备法术")
        self.assertEqual(self.s["minutes"],start+2)
        c=self.s["party"]["companion"]
        self.assertEqual(c["prepared"],["疗伤术"])
        self.assertIn("命令术",c["domain_spells"])
        rules.apply(sequential,ops,user_request="我先准备，然后轮到同伴")
        self.assertEqual(sequential["minutes"],start+3)
        rules.apply(later,[ops[0],{"op":"advance","minutes":1}])
        with self.assertRaisesRegex(ValueError,"长休结束"):rules.apply(later,[ops[1]])

    def test_preparation_sums_spell_ranks_and_divine_classes_have_their_own_rules(self):
        c=self.s["party"]["hero"];c["xp"]=900
        rules.apply(self.s,[{"op":"level","subclass":"塑能学派"},{"op":"level","spells":["蛛网术","迷踪步"]},{"op":"rest","kind":"long"}])
        start=self.s["minutes"]
        rules.apply(self.s,[{"op":"prepare","prepared":["蛛网术","护盾术"]}])
        self.assertEqual(self.s["minutes"],start+3)
        for job in rules.build.PREPARATION_SOURCES:
            hit,entry=rules.build.preparation_source({"class":job},{})
            self.assertIn(entry["quote"],hit["text"])
            self.assertRegex(entry["quote"],r"1\s*分钟")
        for job in ("德鲁伊","圣武士"):
            s=rules.initial();c=make(s,job)
            if job=="圣武士":
                c["xp"]=300;rules.apply(s,[{"op":"level"}])
            rules.apply(s,[{"op":"rest","kind":"long"},{"op":"prepare","prepared":["疗伤术"]}])
            self.assertEqual(s["minutes"],481)
            self.assertEqual(s["party"]["hero"]["prepared"],["疗伤术"])

    def test_explicit_list_uses_class_text_and_preserves_cantrips_at_the_chat_table(self):
        from dm import daily_magic
        world={**director.fresh_world(),"location":"旅店客房"}
        rules.apply(self.s,[{"op":"rest","kind":"long"}])
        for msg in ("我今天准备护盾术，然后去追小偷。","我把今天的准备法术改成护盾术，可以吗？","如果房间安全，我今天准备护盾术"):
            self.assertIsNone(daily_magic.checkpoint(msg,self.s,world,[]))
        result=daily_magic.checkpoint("长休刚刚结束，我研读自己的法术书，把今天的准备法术改成获得魔宠和护盾术，只准备这两个。",self.s,world,[])
        self.assertEqual(result["evidence"][0]["id"],"phb:r114-1250")
        self.assertEqual(self.s["minutes"],482)
        self.assertIn("火焰箭",result["plan"]["road_scene"]["observations"])

    def test_scroll_consumed_on_failure_and_fee_time_committed(self):
        with patch("engine.checks.dice",return_value=1) as die:
            out=rules.apply(self.s,[self.op,{"op":"advance","minutes":5,"when":"failure"}])
        c=self.s["party"]["hero"]
        self.assertEqual((die.call_count,self.s["minutes"],c["inventory"]["金币"],c["inventory"]["易容术卷轴"]),(1,125,50,0))
        self.assertNotIn("易容术",c["spells"])
        self.assertEqual((self.s["rolls"][-1]["dc"],self.s["rolls"][-1]["check_actor"]),(11,"hero"))
        self.assertIn("没能",str(out))
        self.assertFalse(c["transcriptions"][-1]["success"])

    def test_success_learns_without_preparing_or_spending_a_slot(self):
        initial=deepcopy(self.s["party"]["hero"])
        with patch("engine.checks.dice",return_value=16):
            rules.apply(self.s,[self.op])
        c=self.s["party"]["hero"]
        self.assertEqual(c["slots"],initial["slots"])
        self.assertEqual(c["prepared"],initial["prepared"])
        self.assertIn("易容术",c["spellbooks"]["法师"]["spells"])
        self.assertTrue(self.s["rolls"][-1]["success"])

    def test_ordinary_spellbook_retained_and_school_discount(self):
        c=self.s["party"]["hero"];c["xp"]=300
        rules.apply(self.s,[{"op":"level","subclass":"幻术学派","spells":["警报术","鉴定术"]}])
        before=deepcopy(self.s["party"]["hero"])
        book="导师法术书（易容术、警报术）"
        with patch("engine.checks.dice",side_effect=AssertionError("抄另一法术书不掷卷轴检定")):
            rules.apply(self.s,[{**self.op,"item":book}])
        c=self.s["party"]["hero"]
        self.assertEqual((self.s["minutes"],c["inventory"]["金币"],c["inventory"][book]),(60,75,1))
        self.assertEqual(c["prepared"],before["prepared"])
        refs=spell_copy.proof({**self.op,"item":book},before)
        self.assertTrue(any("幻术学者" in e["title"] for e in refs))
        for e in refs:self.assertIn(e["quote"],library.read(e["id"])["text"])

    def test_all_eight_schools_quote_and_charge_the_same_discount(self):
        schools={"防护":"防护善恶","咒法":"油腻术","预言":"通晓语言","附魔":"魅惑人类",
                 "塑能":"燃烧之手","幻术":"易容术","死灵":"虚假生命","变化":"羽落术"}
        for school,spell in schools.items():
            with self.subTest(school=school):
                state=deepcopy(self.s)
                state["party"]["hero"]["xp"]=300
                rules.apply(state,[{"op":"level","subclass":school+"学派","spells":["警报术","鉴定术"]}])
                book=f"导师法术书（{spell}）"
                state["party"]["hero"]["inventory"][book]=1
                request=f"把{book}中的{spell}抄入我的法术书"
                before=deepcopy(state)
                quote=spell_copy.checkpoint(request+"需要多久和多少金币？",state,director.fresh_world(),[])
                self.assertEqual(before,state)
                self.assertIn("60 分钟、25 金币",quote["fixed_reply"])
                self.assertTrue(any(school+"学者" in e["title"] for e in quote["evidence"]))
                rules.apply(state,[spell_copy.parse(request)],user_request=request)
                hero=state["party"]["hero"]
                self.assertEqual((state["minutes"],hero["inventory"]["金币"],hero["inventory"][book]),(60,75,1))
                self.assertIn(spell,hero["spellbooks"]["法师"]["spells"])

    def test_wrong_written_source_level_duplicate_and_missing_funds_are_atomic(self):
        for item,name in (("写着易容术的杯子","易容术"),("高等复原术卷轴","复原术"),("卷轴（易容术、警报术）","易容术"),
                          ("火球术卷轴","火球术"),("法师护甲卷轴","法师护甲"),("法术卷轴（易容术","易容术")):
            self.s["party"]["hero"]["inventory"][item]=1
            before=deepcopy(self.s)
            with self.subTest(item=item),self.assertRaises(ValueError):rules.apply(self.s,[{**self.op,"item":item,"spell":name}])
            self.assertEqual(self.s,before)
        self.s["party"]["hero"]["inventory"]["金币"]=0
        before=deepcopy(self.s)
        with self.assertRaises(ValueError):rules.apply(self.s,[self.op])
        self.assertEqual(before,self.s)

    def test_ritual_feat_success_records_in_ritual_book_only(self):
        state=rules.initial()
        c=make(state,"战士",race="变体人类",feat="仪式施法者",abilities=dict(str=15,dex=8,con=13,int=14,wis=12,cha=10),
               feat_choices={"spell_class":"法师","rituals":["侦测魔法","获得魔宠"]})
        c["inventory"].update({"法术卷轴（鉴定术）":1,"金币":50})
        with patch("engine.checks.dice",return_value=20):
            rules.apply(state,[{"op":"scribe","spell":"鉴定术","item":"法术卷轴（鉴定术）","ritual":True}])
        c=state["party"]["hero"]
        self.assertEqual(c["gift_spells"]["鉴定术"]["source"],"仪式施法者")
        self.assertEqual(c["transcriptions"][-1]["book"],"仪式书")
        self.assertNotIn("法师",c["spellbooks"])

    def test_ritual_transcription_keeps_independent_innate_cast_after_reload(self):
        from dm.player_catalog import spellbook
        import json
        c=self.s["party"]["hero"]
        rules.build.take_feat(c,"仪式施法者",{"spell_class":"法师","rituals":["获得魔宠","鉴定术"]})
        rules.build.innate(c,"警报术",1,"cha","魔法学徒","魔法学徒·警报术")
        op={"op":"scribe","spell":"警报术","item":"导师法术书（易容术、警报术）","ritual":True}
        rules.apply(self.s,[op])
        card=json.loads(json.dumps(self.s["party"]["hero"]))
        for ritual,ability,source in [(True,"int","仪式施法者"),(False,"cha","魔法学徒")]:
            ctx=rules.build.spell_context(card,{"innate":True,"ritual":ritual},"警报术")
            self.assertEqual(ctx[1:3],(ability,source))
        entry=next(row for row in spellbook(card) if row["name"]=="警报术")
        self.assertTrue({"仪式施法者","魔法学徒"}<=set(entry["origins"]))
        before=deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"新仪式"):rules.apply(self.s,[op])
        self.assertEqual(before,self.s)

    def test_old_card_recovers_rituals_only_from_confirmed_records(self):
        card=self.s["party"]["hero"]
        rules.build.take_feat(card,"仪式施法者",{"spell_class":"法师","rituals":["侦测魔法","鉴定术"]})
        card.pop("ritual_book_entries")
        for name in ("侦测魔法","警报术"):
            card["gift_spells"].pop(name,None)
            rules.build.innate(card,name,1,"cha","魔法学徒","魔法学徒·"+name)
        card["transcriptions"]=[
            {"spell":"警报术","book":"仪式书","success":True},
            {"spell":"浮空碟","book":"仪式书","success":False},
            {"spell":"获得魔宠","book":"法术书","success":True}]
        before=deepcopy(card["inventory"])
        rules.build.init_card(card)
        self.assertEqual(set(card["ritual_book_entries"]),{"警报术","侦测魔法","鉴定术"})
        self.assertEqual(card["gift_spells"]["警报术"]["source"],"魔法学徒")
        self.assertEqual(card["inventory"],before)
        restored=deepcopy(card)
        rules.build.init_card(card)
        self.assertEqual(card,restored)

    def test_chat_replay_and_reopening_show_evidence_and_same_roll(self):
        for q in ("我把易容术卷轴抄进法术书。","我把易容术卷轴上的易容术抄到我的法术书。","我从易容术卷轴上把易容术抄到法术书里。"):
            self.assertEqual(spell_copy.parse(q),{**self.op,"actor":"hero","ritual":False})
        for q in ("如果成功率高，我才把易容术卷轴抄进法术书。","我把易容术卷轴抄进法术书，可以吗？","我把易容术卷轴抄进法术书，然后赶路。"):
            self.assertIsNone(spell_copy.parse(q))
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,AIDM_SAVE=str(Path(d)/"copy.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                w={**director.fresh_world(),"location":"旅店内室"}
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(w)))
            text="我把易容术卷轴抄进法术书。";tid=str(uuid.uuid4())
            with patch("dm.deepseek.ask",side_effect=AssertionError("明确的安静抄录本地结算")),patch("engine.checks.dice",return_value=2) as die:
                cap="最多花50金币，我只有一个半小时，我把易容术卷轴抄进法术书。"
                refused=campaign.run(str(uuid.uuid4()),cap)
                self.assertIn("超出你给的时间",refused["messages"][-1]["text"])
                self.assertEqual(refused["minutes"],0)
                self.assertEqual(refused["party"]["hero"]["inventory"]["易容术卷轴"],1)
                self.assertEqual(die.call_count,0)
                too_costly="我把易容术卷轴抄进法术书，最多用两个小时，预算49金币。"
                denied=campaign.run(str(uuid.uuid4()),too_costly)
                self.assertIn("超出你给的预算",denied["messages"][-1]["text"])
                self.assertEqual(denied["minutes"],0)
                self.assertEqual(denied["party"]["hero"]["inventory"],refused["party"]["hero"]["inventory"])
                self.assertEqual(die.call_count,0)
                allowed="我最多花五十枚金币，我把易容术卷轴抄进法术书，最多用两个小时。"
                a=campaign.run(tid,allowed)
                b=campaign.run(tid,allowed)
                again=campaign.run(str(uuid.uuid4()),text)
            self.assertEqual((a["minutes"],b["minutes"],again["minutes"],die.call_count),(120,120,120,1))
            e=a["messages"][-1]["evidence"]
            self.assertTrue({spell_copy.BOOK,spell_copy.SCROLL}<={v["id"] for v in e})
            self.assertEqual(again["party"]["hero"]["transcriptions"],a["party"]["hero"]["transcriptions"])
            self.assertFalse(b["party"]["hero"]["transcriptions"][0]["success"])
            self.assertEqual(again["messages"][-1]["stats"]["calls"],0)

    def test_copying_alarm_does_not_start_an_alarm_in_the_room(self):
        from dm.simple_cast import quiet_scene
        w={**director.fresh_world(),"location":"抄写室"}
        self.assertTrue(quiet_scene(self.s,w,[{"role":"assistant","text":"闻溪已将警报术抄入法术书。"}]))
        self.assertFalse(quiet_scene(self.s,w,[{"role":"assistant","text":"守卫听见了走廊里响起的警报。"}]))
        self.assertFalse(quiet_scene(self.s,w,[{"role":"assistant","text":"楼下的警报术突然发出响声。"}]))

    def test_price_question_changes_nothing_and_explicit_cap_is_enforced(self):
        w=director.fresh_world();before=deepcopy(self.s)
        text="如果我把易容术卷轴抄进法术书需要多久、多少钱？失败了卷轴还在吗？"
        ck=spell_copy.checkpoint(text,self.s,w,[])
        self.assertIn("50 金币",ck["fixed_reply"])
        self.assertIn("DC 11",ck["fixed_reply"])
        self.assertEqual(before,self.s)
        for req in ("抄录易容术，我只用半个小时。","抄录易容术，最多花30金币。",
                    "抄录易容术，我只有一个半小时。","抄录易容术，最多用1.5小时。",
                    "抄录易容术，至多一小时五十九分钟。","抄录易容术，不超过一钟头半。"):
            with self.assertRaisesRegex(ValueError,"超出"):rules.apply(self.s,[self.op],user_request=req)
            self.assertEqual(before,self.s)
        with patch("engine.checks.dice",return_value=16):
            rules.apply(self.s,[self.op],user_request="抄录易容术，我只有一小时又六十分钟。")
        self.assertEqual(self.s["minutes"],120)

    def test_planner_cannot_double_charge_or_replace_the_internal_roll(self):
        q="我把易容术卷轴抄进法术书。"
        for extra in ({"op":"advance","minutes":120},{"op":"item","item":"金币","quantity":-50},
                      {"op":"item","item":"易容术卷轴","quantity":-1},{"op":"check","dc":1,"skill":"奥秘","reason":"抄录"}):
            with self.subTest(extra=extra),self.assertRaises(ValueError):campaign.reconcile_action_time({"ops":[self.op,extra]},q)
        other="然后等待一小时"
        good={"ops":[self.op,{"op":"advance","minutes":60,"additional_for":other}]}
        campaign.reconcile_action_time(good,q+other)
        self.assertEqual(len(good["ops"]),2)

    def test_conversational_scroll_quote_matches_final_time_and_fee(self):
        world=director.fresh_world()
        request="我把易容术卷轴抄进法术书"
        before=deepcopy(self.s)
        for question in ("，多少钱，耗时多久？","，要花多长时间和多少金币？"):
            quote=spell_copy.checkpoint(request+question,self.s,world,[])
            self.assertEqual(self.s,before)
            self.assertIn("120 分钟、50 金币",quote["fixed_reply"])
            self.assertIn("DC 11",quote["fixed_reply"])
        with patch("engine.checks.dice",return_value=16):
            rules.apply(self.s,[spell_copy.parse(request)],user_request=request)
        hero=self.s["party"]["hero"]
        self.assertEqual(self.s["minutes"]-before["minutes"],120)
        self.assertEqual(before["party"]["hero"]["inventory"]["金币"]-hero["inventory"]["金币"],50)
        self.assertEqual(hero["inventory"]["易容术卷轴"],0)

    def test_affordability_question_compares_budget_and_real_purse_without_spending(self):
        card=self.s["party"]["hero"]
        card["inventory"].update({"金币":4,"铂金币":4,"银币":59,"铜币":9})
        before=deepcopy(self.s)
        for ask,expected in (("我把易容术卷轴抄进法术书，我的钱够不够？","钱袋还差 1 铜币"),
                             ("预算49金币，我把易容术卷轴抄进法术书，这些钱够吗？","预算还差 1 金币")):
            result=spell_copy.checkpoint(ask,self.s,director.fresh_world(),[])
            self.assertIn(expected,result["fixed_reply"])
            self.assertEqual(self.s,before)

    def test_personal_reading_resumes_after_familiar_senses_end(self):
        c=self.s["party"]["hero"]
        c["inventory"].update({"10gp木炭焚香与香草":1,"黄铜盆":1})
        self.s["scene_location"]="室内"
        self.s["scene_positions"]={"室内":{"hero":0}}
        rules.apply(self.s,[{"op":"cast","spell":"获得魔宠","ritual":True,"form":"猫头鹰","spirit":"精类","point":5},
                            {"op":"familiar","mode":"senses"}])
        before=deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"读到原本"):rules.apply(self.s,[self.op])
        self.assertEqual(self.s,before)
        rules.clock(self.s,.1)
        with patch("engine.checks.dice",return_value=15):rules.apply(self.s,[self.op])
        self.assertEqual(self.s["party"]["hero"]["familiar"]["presence"],"present")
        self.assertTrue(self.s["party"]["hero"]["transcriptions"][0]["success"])

    def test_copy_crossing_goodberry_expiry_preserves_other_recipient_and_supply(self):
        make(self.s,"德鲁伊",role="companion")
        self.s["scene_location"]="图书馆"
        self.s["scene_positions"]={"图书馆":{"hero":0,"companion":5}}
        rules.apply(self.s,[{"op":"equip","actor":"companion","main":"","off":"","shield":False},
                            {"op":"cast","actor":"companion","spell":"神莓术","quantity":3},
                            {"op":"berry","mode":"give","actor":"companion","target":"hero","quantity":1}])
        rules.clock(self.s,1380)
        book="导师法术书（易容术、警报术）"
        rules.apply(self.s,[{**self.op,"item":book}])
        self.assertEqual([self.s["party"][key]["inventory"]["失效的神莓"] for key in ("hero","companion")],[1,2])
        self.assertIn("易容术",self.s["party"]["hero"]["spells"])

    def test_still_active_hex_modifies_scroll_check_and_does_not_destroy_an_extra_scroll(self):
        make(self.s,"邪术师",role="companion")
        for _ in range(4):
            self.s["party"]["companion"]["xp"]=6500
            rules.apply(self.s,[{"op":"level","actor":"companion","asi":["int","wis"]}])
        self.s["scene_location"]="抄写室"
        self.s["scene_positions"]={"抄写室":{"hero":0,"companion":5}}
        rules.apply(self.s,[{"op":"cast","actor":"companion","target":"hero","spell":"脆弱诅咒","ability":"int","rank":3}])
        with patch("engine.checks.dice",side_effect=[19,1]):
            rules.apply(self.s,[self.op])
        self.assertEqual(self.s["rolls"][-1]["advantage"],-1)
        self.assertEqual(self.s["rolls"][-1]["faces"],[19,1])
        self.assertFalse(self.s["party"]["hero"]["transcriptions"][0]["success"])
        self.assertEqual(self.s["party"]["hero"]["inventory"]["易容术卷轴"],0)
