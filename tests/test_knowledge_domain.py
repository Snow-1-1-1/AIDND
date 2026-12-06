from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from dm import campaign
from dm import director
from engine import knowledge_domain as knowledge
from books import library
from engine import rules
from tests.test_rules import make


class JackOfAllTradesTests(unittest.TestCase):
    def test_chat_and_sheet_agree_with_character_and_book(self):
        from benches.bench_alarm import host
        from tests.test_progressions import career
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{"AIDM_SAVE":str(Path(folder)/"chat.db"),"MODEX_REVIEWER_API_KEY":""}):
            campaign.init()
            state=career("吟游诗人","逸闻学院",9)
            make(state,"战士","companion")
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=? WHERE id=1",(campaign.dump(state),))
                before=campaign.game(db)
            with host() as client:
                for question,expected in (("我的万事通加多少？","+2"),("同伴的万事通解锁了吗？","吟游诗人 2 级")):
                    result=client.post("/api/turn",json={"id":str(uuid.uuid4()),"text":question}).raise_for_status().json()
                    msg=result["messages"][-1]
                    self.assertEqual(result["party"]["hero"]["jack_of_all_trades"]["bonus"],2)
                    self.assertNotIn("jack_of_all_trades",result["party"]["companion"])
                    self.assertEqual(msg["stats"]["calls"],0)
                    self.assertIn(expected,msg["text"])
                    ref=msg["evidence"][0]
                    self.assertIn(ref["quote"],library.read("phb:r54-0")["text"])
            with campaign.connection() as db:self.assertEqual(campaign.game(db),before)

    def test_checks_saves_initiative_and_temporary_proficiency(self):
        from tests.test_progressions import career
        from engine.rules_images import investigation
        state=career("吟游诗人","逸闻学院",5)
        card=state["party"]["hero"]
        with patch("engine.checks.dice",return_value=10):
            for ability,skill,saving,expected in [
                ("int",None,False,1),("int",None,True,0),
                ("cha",card["skills"][0],False,6 if card["skills"][0] in card["expertise"] else 3)]:
                rules.resolve_check(state,{"ability":ability,"skill":skill,"save":saving,"dc":12},[])
                self.assertEqual(state["rolls"][-1]["total"],10+rules.mod(card,ability)+expected)
            rules.apply(state,[{"op":"spawn","id":"g","monster":"地精"},{"op":"start_combat","actors":["hero","g"]}])
            self.assertEqual(state["combat"]["initiative_totals"]["hero"],11+rules.mod(card,"dex"))
        card["skills"]=[s for s in card["skills"] if s!="调查"]
        self.assertEqual(investigation(card),rules.mod(card,"int")+1)
        card["effects"].append({"name":knowledge.AGES,"source":knowledge.AGES_REF,"subject":"调查"})
        self.assertEqual(investigation(card),rules.mod(card,"int")+3)


def cleric(level=2):
    state=rules.initial()
    make(state,"牧师",subclass="知识领域",background="士兵",
         choices={"知识祝福":["历史","自然"],"知识祝福语言":["精灵语","地精语"]})
    if level>1:
        state["party"]["hero"]["xp"]=14000
        for new_level in range(2,level+1):
            rules.apply(state,[{"op":"level",**({"asi":["wis","wis"]} if new_level==4 else {})}])
    return state


def use(state,**selected):
    return rules.apply(state,[{"op":"feature","name":"岁月知识",**selected}])


def check(state,**kwargs):
    with patch("engine.checks.dice",return_value=10):
        rules.apply(state,[{"op":"check","ability":"dex","dc":12,"reason":"实际操作",**kwargs}])
    return state["rolls"][-1]


class KnowledgeTests(unittest.TestCase):
    def test_lock_modifier_cites_the_feature_which_supplies_training(self):
        from dm.handbook_service import sheet_answer_with_evidence
        from tests.test_progressions import career
        priest=cleric()
        use(priest,tool="盗贼工具")
        for state,ref,label,bonus in ((priest,knowledge.AGES_REF,"岁月知识",2),
                                      (career("吟游诗人","逸闻学院",9),rules.bardic.JACK_SOURCE,"万事通",2),
                                      (career("战士","勇士",7),"phb:p72-s19:1","运动健将",2)):
            with self.subTest(label=label):
                answer,evidence=sheet_answer_with_evidence("我用盗贼工具开锁，加值是多少？",state)
                self.assertIn(label,answer)
                self.assertIn(f"加值为 {rules.mod(state['party']['hero'],'dex')+bonus:+d}",answer)
                self.assertEqual(evidence[-1]["id"],ref)
                self.assertIn(label,evidence[-1]["quote"])

    def test_skill_modifier_query_agrees_with_roll_and_does_not_roll(self):
        from dm import handbook_service as handbook
        s=cleric()
        use(s,skill="隐匿")
        for name,prompt in (("历史","我的历史检定加值是多少？"),("隐匿","我现在的潜行加值有多少？")):
            before=deepcopy(s)
            with patch("engine.checks.dice",side_effect=AssertionError("询问不掷骰")):
                reply,refs=handbook.sheet_answer_with_evidence(prompt,s)
                expected=knowledge.BLESSING_REF if name=="历史" else knowledge.AGES_REF
                self.assertEqual([ref["id"] for ref in refs],[expected])
            self.assertEqual(s,before)
            self.assertIn("专精" if name=="历史" else "岁月知识",reply)
            roll=check(s,ability=rules.SKILL[name],skill=name)
            self.assertIn(f"为 {roll['total']-10:+d}（",reply)
            sheet=campaign.public_party(s)["hero"]["base_skill_modifiers"]
            self.assertEqual(set(sheet),set(rules.SKILL))
            self.assertEqual(sheet[name],roll["total"]-10)
        self.assertIsNone(handbook.sheet_answer("我做一次历史检定。",s))

    def test_sheet_distinguishes_skill_expertise_and_temporary_training(self):
        from dm import handbook_service as handbook
        s=cleric()
        use(s,skill="隐匿")
        reply=handbook.sheet_answer("我现在擅长哪些技能？",s)
        self.assertIn("历史",reply)
        self.assertIn("临时技能熟练项：隐匿，还剩 10 分钟",reply)
        expertise=handbook.sheet_answer("我的技能专精有哪些？",s)
        self.assertIn("历史",expertise)
        self.assertNotIn("隐匿",expertise)
        rules.apply(s,[{"op":"advance","minutes":10}])
        self.assertNotIn("临时技能熟练项",handbook.sheet_answer("我现在擅长哪些技能？",s))

    def test_store_name_works_from_channel_request_through_expiry(self):
        from dm import handbook_service as handbook
        s=cleric()
        result=knowledge.checkpoint("我发动岁月知识，选择整套龙棋。",s,{"location":"营地"})
        card=s["party"]["hero"]
        self.assertIn("龙棋","".join(result["outcomes"]))
        self.assertEqual(knowledge.current(card)["subject"],"龙棋")
        self.assertIn("龙棋，还剩 10 分钟",handbook.sheet_answer("我现在有哪些工具熟练项？",s))
        self.assertNotIn("临时工具熟练项",handbook.sheet_answer("我建卡时选了哪些职业工具？",s))
        self.assertEqual(knowledge.checking_tool("我用整套龙棋进行智力检定。",s),"龙棋")
        self.assertIsNone(knowledge.checking_tool("我用整副纸牌进行智力检定。",s))
        card["inventory"]["整套龙棋"]=1
        self.assertEqual(check(s,tool="整套龙棋",ability="int")["knowledge_proficiency"],"tool")
        rules.apply(s,[{"op":"advance","minutes":10}])
        self.assertNotIn("临时工具熟练项",handbook.sheet_answer("我现在有哪些工具熟练项？",s))
        self.assertNotIn("knowledge_proficiency",check(s,tool="整套龙棋",ability="int"))

    def test_permanent_choices_from_creation_and_duplicate_sources(self):
        s=cleric(1);c=s["party"]["hero"]
        self.assertEqual(c["choices"]["知识祝福语言"],["精灵语","地精语"])
        self.assertTrue({"精灵语","地精语"}<=set(c["languages"]))
        self.assertEqual(len(c["languages"]),len(set(c["languages"])))
        self.assertEqual(check(s,ability="int",skill="历史")["total"],10+rules.mod(c,"int")+2*rules.proficiency(c))
        for choice in (["通用语","地精语"],["精灵语"],["精灵语","精灵语"],["秘密古语","精灵语"]):
            other=rules.initial()
            with self.subTest(choice=choice),self.assertRaises(ValueError):
                make(other,"牧师",subclass="知识领域",choices={"知识祝福语言":choice})
            self.assertFalse(other["party"])

    def test_original_card_selects_missing_languages_only_once(self):
        s=cleric(1);c=s["party"]["hero"]
        missing=c["choices"].pop("知识祝福语言")
        c["languages"]=[n for n in c["languages"] if n not in missing]
        self.assertEqual(knowledge.sheet(c)["knowledge_domain"]["languages"],[])
        op={"op":"feature","name":"知识祝福","languages":["地精语","精灵语"]}
        rules.apply(s,[op]);rules.apply(s,[op])
        self.assertEqual(s["party"]["hero"]["languages"].count("地精语"),1)
        before=deepcopy(s)
        with self.assertRaises(ValueError):rules.apply(s,[{**op,"languages":["巨人语","半身人语"]}])
        self.assertEqual(s,before)

    def test_one_temporary_tool_checks_two_abilities_but_never_supplies_an_item(self):
        s=cleric();c=s["party"]["hero"];original=c["tools"][:]
        use(s,tool="木雕工具")
        self.assertEqual(s["party"]["hero"]["tools"],original)
        before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"实际可用"):check(s,tool="木雕工具")
        self.assertEqual(s,before)
        s["party"]["hero"]["inventory"]["木雕工具"]=1
        for ability in ("dex","str"):
            rolled=check(s,tool="木雕工具",ability=ability)
            self.assertEqual(rolled["total"],10+rules.mod(c,ability)+rules.proficiency(c))
            self.assertEqual(rolled["knowledge_proficiency"],"tool")
        rules.apply(s,[{"op":"advance","minutes":10}])
        self.assertIsNone(knowledge.current(s["party"]["hero"]))
        self.assertEqual(check(s,tool="木雕工具")["total"],10+rules.mod(c,"dex"))

    def test_gaming_proficiency_matches_printed_sets_and_background_items(self):
        for training,physical in (("龙棋","整套龙棋"),("骰子","骨骰"),("扑克牌","纸牌"),("三龙牌","整副三龙牌")):
            with self.subTest(item=physical):
                s=cleric()
                card=s["party"]["hero"]
                card["tools"]=[training]
                card["inventory"]={physical:1}
                expected=10+rules.mod(card,"int")+rules.proficiency(card)
                for requested in (training,physical):
                    self.assertEqual(check(s,tool=requested,ability="int")["total"],expected)
                s["party"]["hero"]["inventory"]={"作弊骰子":1}
                with self.assertRaisesRegex(ValueError,"实际可用"):
                    check(s,tool=requested,ability="int")

    def test_skill_expertise_and_saving_throws_use_only_applicable_proficiency(self):
        s=cleric();c=s["party"]["hero"];use(s,skill="历史")
        self.assertEqual(check(s,skill="历史",ability="int")["total"],10+rules.mod(c,"int")+2*rules.proficiency(c))
        saving=check(s,skill="历史",save=True,ability="int")
        self.assertEqual(saving["total"],10+rules.mod(c,"int"))
        self.assertNotIn("knowledge_proficiency",saving)
        self.assertEqual(check(s,skill="巧手")["total"],10+rules.mod(c,"dex"))
        self.assertNotIn("巧手",c["skills"])

    def test_concurrent_uses_do_not_stack_and_other_characters_get_their_own_training(self):
        s=cleric(6)
        make(s,"战士",role="companion")
        use(s,skill="巧手");use(s,skill="表演")
        c=s["party"]["hero"];before=deepcopy(s)
        self.assertEqual(knowledge.current(c)["subject"],"表演")
        self.assertEqual(check(s,skill="巧手")["total"],10+rules.mod(c,"dex"))
        self.assertNotIn("knowledge_proficiency",check(s,actor="companion",skill="表演"))
        with self.assertRaises(ValueError):use(s,skill="医药")
        rules.apply(s,[{"op":"rest","kind":"short"}])
        self.assertEqual(s["party"]["hero"]["resources"]["引导神力"]["remaining"],2)
        self.assertIsNone(knowledge.current(s["party"]["hero"]))
        self.assertEqual(before["party"]["hero"]["resources"]["引导神力"]["remaining"],0)

    def test_turn_resource_level_and_invalid_selections_are_atomic(self):
        low=cleric(1)
        with self.assertRaises(ValueError):use(low,tool="木雕工具")
        s=cleric()
        for data in ({},{"tool":"木雕工具","skill":"巧手"},{"tool":"巨斧"},{"skill":"天界语"}):
            old=deepcopy(s)
            with self.subTest(data=data),self.assertRaises(ValueError):use(s,**data)
            self.assertEqual(s,old)
        with self.assertRaisesRegex(ValueError,"另扣"):
            rules.apply(s,[{"op":"feature","name":"岁月知识","skill":"巧手"},{"op":"resource","name":"引导神力"}])
        rules.apply(s,[{"op":"spawn","monster":"地精","id":"foe"},{"op":"start_combat","actors":["foe","hero"]}])
        while s["combat"]["order"][s["combat"]["index"]]!="hero":rules.apply(s,[{"op":"turn"}])
        use(s,skill="察觉")
        self.assertEqual(s["combat"]["budgets"]["hero"]["action"],0)
        before=deepcopy(s)
        with self.assertRaises(ValueError):rules.apply(s,[{"op":"use","name":"闪避"}])
        self.assertEqual(before,s)

    def test_a_real_vehicle_or_a_witnessed_workshop_supplies_a_tool_not_a_bonus(self):
        s=cleric();c=s["party"]["hero"]
        use(s,tool="水运载具");c=s["party"]["hero"]
        with self.assertRaisesRegex(ValueError,"实际可用"):check(s,tool="水运载具")
        c["inventory"]["划艇"]=1
        self.assertEqual(check(s,tool="水运载具")["total"],10+rules.mod(c,"dex")+rules.proficiency(c))
        s["downtime_offers"]=[{"kind":"workshop","subject":"木雕工具","place":"工坊","epoch":0,"students":[c["id"]]}]
        op={"op":"check","tool":"木雕工具","ability":"str","reason":"雕刻结实的练习木料","dc":10}
        with self.assertRaises(ValueError):rules.apply(s,[op],travel_context={"origin":"别处","downtime_epoch":0})
        with self.assertRaises(ValueError):rules.apply(s,[op],travel_context={"origin":"工坊","downtime_epoch":1})
        with patch("engine.checks.dice",return_value=11):
            rules.apply(s,[op],travel_context={"origin":"工坊","downtime_epoch":0})
        self.assertEqual(s["rolls"][-1]["total"],11+rules.mod(c,"str"))

    def test_stabilizing_a_companion_uses_the_current_medicine_training(self):
        s=cleric();make(s,"战士",role="companion")
        s["scene_location"]="营地";s["scene_positions"]={"营地":{"hero":0,"companion":5}}
        c=s["party"]["hero"];c["skills"]=[skill for skill in c["skills"] if skill!="医药"]
        use(s,skill="医药")
        s["party"]["companion"].update(status="dying",hp=0,death_fail=1)
        face=10-rules.mod(c,"wis")-rules.proficiency(c)
        with patch("engine.checks.dice",return_value=face):
            rules.apply(s,[{"op":"stabilize","target":"companion"}])
        self.assertEqual(s["rolls"][-1]["total"],10)
        self.assertEqual(s["rolls"][-1]["knowledge_proficiency"],"skill")
        self.assertEqual(s["party"]["companion"]["status"],"stable")

    def test_multiclass_gets_knowledge_at_cleric_levels_and_a_temporary_skill_expires_in_travel(self):
        s=rules.initial()
        c=make(s,"战士",abilities={"str":15,"dex":10,"con":12,"int":8,"wis":14,"cha":13})
        c["xp"]=900
        rules.apply(s,[{"op":"level","class":"牧师","subclass":"知识领域","choices":{"知识祝福语言":["地精语","半身人语"]}}])
        self.assertEqual(s["party"]["hero"]["choices"]["知识祝福语言"],["地精语","半身人语"])
        with self.assertRaises(ValueError):use(s,skill="求生")
        rules.apply(s,[{"op":"level","class":"牧师"}]);use(s,skill="求生")
        c=s["party"]["hero"]
        skill=rules.rules_travel.skill_bonus
        self.assertEqual(skill(c,"森林"),rules.mod(c,"wis")+rules.proficiency(c))
        rules.apply(s,[{"op":"advance","minutes":10}])
        c=s["party"]["hero"];self.assertEqual(skill(c,"森林"),rules.mod(c,"wis"))

    def test_chat_build_selection_review_activation_and_identical_retry(self):
        name="请为主角「知秋」建卡：种族为人类，职业为牧师，背景为士兵。子职选知识领域。知识祝福技能选历史、自然。知识祝福语言选精灵语、地精语。其余按手册快速建卡。"
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"knowledge.sqlite3")),patch("dm.deepseek.ask",side_effect=AssertionError("这些精确指令应在本地核实")):
            campaign.init();turn=lambda msg:campaign.run(str(uuid.uuid4()),msg)
            first=turn(name);hero=first["party"]["hero"]
            self.assertEqual(hero["knowledge_domain"]["skills"],["历史","自然"])
            self.assertIn(knowledge.BLESSING_REF,[r["id"] for r in first["messages"][-1]["evidence"]])
            self.assertIn("精灵语",turn("我的知识祝福有哪些语言和技能？")["messages"][-1]["text"])
            with campaign.connection() as db:
                state,world=campaign.game(db);state["party"]["hero"]["xp"]=300;rules.apply(state,[{"op":"level"}])
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
            key=str(uuid.uuid4());msg="我用引导神力施展岁月知识，选择木雕工具。"
            used=campaign.run(key,msg);again=campaign.run(key,msg)
            self.assertEqual(used["party"],again["party"])
            self.assertEqual(used["party"]["hero"]["resources"]["引导神力"]["remaining"],0)
            self.assertIn("还剩 10 分钟",turn("我现在凭岁月知识熟练什么？还剩多久？")["messages"][-1]["text"])
            for e in used["messages"][-1]["evidence"]:self.assertIn(e["quote"],library.read(e["id"])["text"])
