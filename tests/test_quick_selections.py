import copy
import unittest
import uuid
from unittest.mock import patch

from dm import campaign
from dm import director
from books import library
from dm import player_catalog
from dm import quick_build as qb
from engine import rules
from tests import test_quick_build as base


def choice(text,*fields):
    return text.replace("其余按手册快速建卡","。".join(fields)+"。保留以上自选，其余按手册快速建卡")


class QuickSelectionTests(unittest.TestCase):
    setUp=base.QuickBuildTests.setUp

    def test_structured_creation_for_each_class(self):
        for job in qb.CLASS:
            state=rules.initial()
            op={"op":"create","name":"赤焰","class":job,"race":"人类","background":"士兵"}
            if job=="术士":
                op.update(race="龙裔",ancestry="红龙",subclass="龙族血脉",dragon_ancestor="红龙",known=["燃烧之手","护盾术"])
            text="赤焰，士兵出身，"+op["race"]+job+"。红龙血统，燃烧之手和护盾术。其余按手册。"
            with self.subTest(job=job),patch("dm.deepseek.ask",return_value={"mode":"create","operation":op}),patch.object(qb,"parse",side_effect=AssertionError):
                qb.setup_dialogue(text,state,director.fresh_world(),[])
                hero=state["party"]["hero"]
                self.assertEqual(hero["class"],job)
                if job=="术士":
                    self.assertEqual(hero["choices"]["巨龙先祖"],["红龙"])
                    self.assertTrue(set(op["known"])<=set(hero["spells"]))

    def test_named_focus_from_catalog_through_chat_to_inventory(self):
        jobs=player_catalog.catalog()["groups"]["class"]
        for job,index,items in (("德鲁伊",4,rules.DRUID_FOCI),("牧师",5,rules.HOLY_FOCI),("法师",1,rules.ARCANE_FOCI)):
            catalog=next(row for row in jobs if row["name"]==job)
            for item in items:
                with self.subTest(job=job,item=item):
                    gear=qb.equipment_groups(job)
                    gear[index]=item.split("（",1)[0]
                    self.assertIn(gear[index],catalog["gear"][index].split("|"))
                    field="起始装备选"+"、".join(gear).replace("+","和").replace("*","×")
                    result=qb.checkpoint(choice(base.request(race="人类",job=job,bg="士兵"),field),rules.initial(),director.fresh_world())
                    self.assertEqual(result["state"]["party"]["hero"]["inventory"][item],1)
        with self.assertRaisesRegex(ValueError,"装备组"):
            rules.starting_gear("法师","士兵",["长棍","紫衫魔杖","学者套组","法术书"])

    def test_delegated_focus_validates_transcription_and_consent(self):
        text="我想开个叫云杉的人类德鲁伊，智者背景，带紫衫魔杖。其余按手册建好，作为主角。"
        fields=dict(name="云杉",race="人类",background="智者",role="主角",confirmed=True)
        for change in ({},{"confirmed":False},{"name":"旁人"}):
            state=rules.initial()
            with patch("dm.deepseek.ask",return_value={**fields,**change}):
                result=qb.delegated_focus(text,state,director.fresh_world())
            if change:
                self.assertIsNone(result)
                self.assertFalse(state["party"])
            else:
                self.assertEqual(state["party"]["hero"]["inventory"]["紫衫魔杖"],1)
                self.assertIn("phb:p150",[row["id"] for row in result["evidence"]])

    def test_delegated_build_preserves_all_named_spells(self):
        text="主角云杉，人类德鲁伊，智者背景，带紫衫魔杖，学橡棍术和神导术，准备神莓术，其余按手册建好。"
        fields=dict(name="云杉",race="人类",background="智者",role="主角",confirmed=True)
        for cantrips in (["橡棍术","神导术"],["橡棍术"],["光亮术","神导术"]):
            state=rules.initial()
            groups={"职业戏法":cantrips,"今日准备":["神莓术"]}
            with patch("dm.deepseek.ask",return_value={**fields,"spell_groups":groups}):
                result=qb.delegated_focus(text,state,director.fresh_world())
            if cantrips==["橡棍术","神导术"]:
                hero=state["party"]["hero"]
                self.assertEqual(hero["prepared"],["神莓术"])
                self.assertEqual(hero["inventory"]["紫衫魔杖"],1)
                self.assertEqual(hero["spells"][:2],cantrips)
            else:
                self.assertIsNone(result)
                self.assertFalse(state["party"])

    def test_delegated_wizard_fills_book_but_keeps_prepared_subset(self):
        text="请给主角澄星建卡，人类法师智者，带水晶，法术书里要警报术和护盾术，今天只准备护盾术，其余代选。"
        fields=dict(name="澄星",race="人类",background="智者",role="主角",confirmed=True,
                    spell_groups={"法术书一环法术":["警报术","护盾术"],"今日准备":["护盾术"]})
        state=rules.initial()
        with patch("dm.deepseek.ask",return_value=fields):
            qb.delegated_focus(text,state,director.fresh_world())
        hero=state["party"]["hero"]
        book=[s for s in hero["spells"] if rules.spells_for(hero)[s]==1]
        self.assertEqual(len(set(book)),6)
        self.assertEqual(book[:2],["警报术","护盾术"])
        self.assertEqual(hero["prepared"],["护盾术"])
        self.assertEqual(hero["inventory"]["水晶（奥术法器）"],1)

    def test_delegated_cantrip_without_focus_uses_class_limit(self):
        state=rules.initial()
        text="我想开个叫冬青的人类法师当主角，智者背景。戏法点名修复术，其余按手册建好。"
        fields=dict(name="冬青",race="人类",background="智者",role="主角",confirmed=True,
                    spell_groups={"职业戏法":["修复术"]})
        with patch("dm.deepseek.ask",return_value=fields):
            result=qb.delegated_focus(text,state,director.fresh_world())
        hero=state["party"]["hero"]
        cantrips=[n for n in hero["spells"] if rules.spells_for(hero)[n]==0]
        self.assertEqual(len(set(cantrips)),3)
        self.assertEqual(cantrips[0],"修复术")
        for name in cantrips:self.assertIn(name,result["fixed_reply"])

    def test_delegated_sorcerer_preserves_explicit_ancestor(self):
        text="请为主角青焰建卡，人类术士智者，选龙族血脉，蓝龙先祖，其余按手册。"
        fields=dict(name="青焰",race="人类",background="智者",role="主角",
                    confirmed=True,subclass="龙族血脉",dragon_ancestor="蓝龙")
        for change in ({},{"dragon_ancestor":"红龙"},{"subclass":"狂野魔法"}):
            state=rules.initial()
            with patch("dm.deepseek.ask",return_value={**fields,**change}):
                result=qb.delegated_focus(text,state,director.fresh_world())
            if change:
                self.assertFalse(state["party"])
            else:
                hero=state["party"]["hero"]
                self.assertEqual(hero["choices"]["巨龙先祖"],["蓝龙"])
                self.assertEqual(hero["subclass"],"龙族血脉")
                self.assertIn("闪电",result["fixed_reply"])

    def test_invalid_subclass_requests_quote_class_table_without_creating(self):
        for job,sub,expected in (("法师","预言学派","第 2 级"),("战士","战斗大师","第 3 级"),("牧师","龙族血脉","生命领域")):
            with self.subTest(job=job,sub=sub):
                text=f"我想开个叫星禾的人类{job}当主角，背景智者，子职我选{sub}，其他按手册帮我建好。"
                state=rules.initial()
                with patch("dm.deepseek.ask",side_effect=AssertionError("unexpected call")):
                    out=qb.delegated_focus(text,state,director.fresh_world())
                self.assertIn(expected,out["fixed_reply"])
                self.assertTrue(out["evidence"][0]["quote"])
                self.assertEqual(state["party"],{})

    def test_subclass_correction_applies_only_to_the_pending_prompt(self):
        state=rules.initial()
        world=director.fresh_world()
        request="我想开个叫星禾的人类牧师当同伴，背景智者，子职我选龙族血脉，其他按手册帮我建好。"
        out=qb.delegated_focus(request,state,world)
        self.assertIsNone(qb.resume_subclass("那就选生命领域。",state,world,[{"text":"另一场对话"}]))
        recent=[{"text":out["fixed_reply"]}]
        out=qb.resume_subclass("那就选战斗大师。",state,world,recent)
        self.assertFalse(state["party"])
        qb.resume_subclass("那就选生命领域。",state,world,[{"text":out["fixed_reply"]}])
        hero=state["party"]["companion"]
        self.assertEqual((hero["name"],hero["subclass"],hero["background"]),("星禾","生命领域","智者"))
        self.assertNotIn("pending_subclass_build",state)

    def test_unknown_subclass_can_be_corrected_without_guessing(self):
        request="我想开个叫星禾的人类牧师当主角，背景智者，子职我选择生名领域，其他按手册帮我建好。"
        world=director.fresh_world()
        state=rules.initial()
        with patch("dm.deepseek.ask",side_effect=AssertionError("unexpected call")):
            invalid=qb.delegated_focus(request,state,world)
            self.assertIn("生名领域",invalid["fixed_reply"])
            self.assertIn("生命领域",invalid["fixed_reply"])
            self.assertFalse(state["party"])
            qb.resume_subclass("那就选择生命领域。",state,world,[{"text":invalid["fixed_reply"]}])
            self.assertEqual(state["party"]["hero"]["subclass"],"生命领域")
            self.assertIsNone(qb.delegated_focus(request.replace("生名领域","死亡领域"),rules.initial(),world))

    def test_level_one_skill_choices_survive_for_each_class(self):
        for job,(_,_,_,n,skill_pool) in rules.CLASS.items():
            with self.subTest(job=job):
                pool=list(rules.SKILL) if skill_pool=="*" else skill_pool.split()
                available=[s for s in pool if s not in rules.BACKGROUND["士兵"].split()]
                picks=available[-n:]
                ck=qb.checkpoint(choice(base.request(race="人类",job=job,bg="士兵"),"职业技能选"+"、".join(picks)),
                                 rules.initial(),director.fresh_world())
                card=ck["state"]["party"]["hero"]
                expected=rules.BACKGROUND["士兵"].split()+picks
                self.assertEqual(card["skills"][:len(expected)],expected)
                if job in qb.rules_catalog.PHB_CLASSES:self.assertTrue(any("熟练项" in r["title"] and "技能" in r["quote"] for r in ck["evidence"]))
                self.assertIn("、".join(picks),ck["fixed_reply"])

    def test_full_spell_selections_for_all_six_level_one_casting_classes(self):
        jobs=player_catalog.catalog()["groups"]["class"]
        for option in jobs:
            m=option["magic"]
            if not m:continue
            job=option["name"]
            with self.subTest(job=job):
                pool=rules.spells_for({"class":job,"subclass":m["default_subclass"]})
                domain=m["domain"].get(m["default_subclass"],[])
                groups=[[s for s in pool if pool[s]==rank and s not in domain] for rank in (0,1)]
                n=m["known"] or m["prepared_limits"]["人类"]
                cantrips,leveled=groups[0][-m["cantrips"]:],groups[1][-n:]
                label={"prepared":"今日准备","known":"已知一环法术","book":"法术书一环法术"}[m["mode"]]
                fields=["职业戏法选"+"、".join(cantrips),label+"选"+"、".join(leveled)]
                if m["mode"]=="book":
                    prepared=list(reversed(leveled))[:m["prepared_limits"]["人类"]]
                    fields.append("今日准备选"+"、".join(prepared))
                else:prepared=leveled
                ck=qb.checkpoint(choice(base.request(race="人类",job=job,bg="士兵"),*fields),rules.initial(),director.fresh_world())
                card=ck["state"]["party"]["hero"]
                self.assertEqual(card["spells"],cantrips+leveled)
                self.assertEqual(card["prepared"],prepared)
                for s in cantrips+leveled:self.assertTrue(any(s in ref["title"] for ref in ck["evidence"]),s)
                for ref in ck["evidence"]:
                    self.assertIn(ref["quote"],library.read(ref["id"])["text"])
                self.assertTrue(any("戏法Cantrips" in r["title"] or r["id"].startswith("tce:") and "习得两个戏法" in r["quote"] for r in ck["evidence"]))

    def test_source_limited_subclass_options(self):
        ck=qb.checkpoint(choice(base.request(race="人类",job="牧师"),"子职选生命领域"),rules.initial(),director.fresh_world())
        priest=ck["state"]["party"]["hero"]
        self.assertEqual(priest["subclass"],"生命领域")
        self.assertFalse(set(priest["domain_spells"])&set(priest["prepared"]))
        self.assertEqual(len(priest["prepared"]),4)
        ck=qb.checkpoint(choice(base.request(race="人类",job="邪术师"),"子职选邪魔","已知一环法术选燃烧之手、命令术"),rules.initial(),director.fresh_world())
        self.assertEqual(ck["state"]["party"]["hero"]["prepared"],["燃烧之手","命令术"])

    def test_incomplete_contradictory_or_unapproved_picks_remain_with_dm(self):
        wizard=base.request(race="人类",job="法师",bg="智者")
        for text in [choice(wizard,"今日准备选光亮术"),choice(wizard,"职业技能选奥秘、历史"),
                     choice(wizard,"职业技能选调查"),choice(wizard,"职业技能选调查、调查"),
                     choice(wizard,"职业戏法选光亮术、火球术、冷冻射线"),choice(wizard,"职业戏法选火焰箭"),
                     choice(wizard,"今日准备选燃烧之手、魅惑人类、羽落术、法师护甲、魔法飞弹"),choice(wizard,"已知一环法术选睡眠术"),
                     choice(wizard,"法术书一环法术选睡眠术、法师护甲"),choice(wizard,"子职选幻术学派"),
                     choice(wizard,"今日准备选魔法飞弹、睡眠术、护盾术、法师护甲"),
                     choice(wizard,"职业技能选调查、宗教","职业技能选洞悉、医药"),choice(wizard,"我要研究隐秘雷法"),
                     choice(wizard,"职业技能选调查、宗教").replace("其余按手册快速建卡","请问还需要什么"),
                     choice(base.request(race="人类",job="牧师"),"子职选生命领域","今日准备选祝福术、疗伤术、造水术、曳光弹"),
                     choice(base.request(race="人类",job="战士"),"职业戏法选火焰箭")]:
            with self.subTest(text=text):
                state=rules.initial();world=director.fresh_world();before=copy.deepcopy((state,world))
                self.assertIsNone(qb.checkpoint(text,state,world))
                self.assertEqual((state,world),before)

    def test_sqlite_replays_exact_custom_list_and_preserves_party_and_story(self):
        other=campaign.run(str(uuid.uuid4()),base.request(role="同伴"))
        wizard=base.request(race="人类",job="法师",bg="智者")
        text=choice(wizard,"职业技能选调查、宗教","今日准备选睡眠术、法师护甲、羽落术、魔法飞弹")
        key=str(uuid.uuid4());game=campaign.run(key,text);hero=game["party"]["hero"]
        self.assertEqual(hero["prepared"],["睡眠术","法师护甲","羽落术","魔法飞弹"])
        self.assertEqual(set(hero["spells"]),set(qb.QUICK_SPELLS["法师"].split()))
        self.assertEqual(game["party"]["companion"],other["party"]["companion"])
        self.assertEqual(game["location"],"冒险启程前");self.assertEqual(game["journal"],[])
        self.assertEqual(game["messages"][-1]["stats"]["calls"],0)
        self.assertEqual(campaign.run(key,text),game)
        self.assertEqual(campaign.snapshot(),game)

    def test_complete_alternative_gear_for_every_class(self):
        for job,groups in rules.START.items():
            with self.subTest(job=job):
                items=[]
                for group in groups.split(","):
                    parts=group.split("|")[-1].split("+")
                    items.append("+".join({"军用":"战锤","军用近战":"战锤","简易":"匕首","简易近战":"匕首","乐器":"长笛"}.get(p,p) for p in parts))
                field="起始装备选"+"、".join(s.replace("+","和").replace("*","×") for s in items)
                fields=[field,"子职选生命领域"] if job=="牧师" else [field]
                t=choice(base.request(race="山地矮人",job=job,bg="士兵"),*fields)
                ck=qb.checkpoint(t,rules.initial(),director.fresh_world())
                self.assertIsNotNone(ck,job)
                self.assertEqual(ck["state"]["party"]["hero"]["inventory"],rules.starting_gear(job,"士兵",items))
                if job in qb.rules_catalog.PHB_CLASSES:self.assertTrue(any("装备Equipment" in ref["title"] for ref in ck["evidence"]))

    def test_array_point_buy_languages_and_changed_spell_preparation_capacity(self):
        warrior=base.request(race="人类",job="战士",bg="士兵")
        text=choice(warrior,"标准数组属性选智力8、感知12、力量13、体质14、敏捷15、魅力10","额外语言选地精语")
        first=campaign.run(str(uuid.uuid4()),text)
        hero=first["party"]["hero"]
        self.assertEqual(hero["abilities"],dict(str=14,dex=16,con=15,int=9,wis=13,cha=11))
        self.assertEqual(hero["languages"],["通用语","地精语"])
        wizard=base.request(role="同伴",race="人类",job="法师",bg="士兵")
        stats="27点购点属性选力量15、敏捷15、体质15、智力8、感知8、魅力8"
        second=campaign.run(str(uuid.uuid4()),choice(wizard,stats,"今日准备选魔法飞弹"))
        ally=second["party"]["companion"]
        self.assertEqual(ally["abilities"],dict(str=16,dex=16,con=16,int=9,wis=9,cha=9))
        self.assertEqual(ally["prepared"],["魔法飞弹"])
        self.assertEqual(second["party"]["hero"],hero)
        self.assertEqual(second["messages"][-1]["stats"]["calls"],0)
        self.assertTrue(any("27 点可花费" in e["quote"] for e in second["messages"][-1]["evidence"]))
        priest=base.request(race="人类",job="牧师",bg="士兵")
        ck=qb.checkpoint(choice(priest,stats,"子职选生命领域"),rules.initial(),director.fresh_world())
        c=ck["state"]["party"]["hero"]
        self.assertEqual(len(c["prepared"]),1)
        self.assertFalse(set(c["prepared"])&set(c["domain_spells"]))

    def test_unspecified_or_illegal_attributes_equipment_and_languages_do_not_create(self):
        warrior=base.request(race="人类",job="战士",bg="士兵")
        one_point=choice(warrior,"27点购点属性选力量9、敏捷8、体质8、智力8、感知8、魅力8")
        approved=qb.checkpoint(one_point,rules.initial(),{"location":"冒险启程前","epoch":0})
        origin=approved["state"]["party"]["hero"]["ability_generation"]
        self.assertEqual((origin["method"],origin["spent"],27-origin["spent"]),("point_buy",1,26))
        for fields in [("标准数组属性选力量15、敏捷14",),("标准数组属性选力量15、敏捷15、体质15、智力8、感知8、魅力8",),
                       ("27点购点属性选力量15、敏捷15、体质15、智力14、感知8、魅力8",),
                       ("27点购点属性选力量7、敏捷8、体质8、智力8、感知8、魅力8",),
                       ("起始装备选链甲、军用和盾牌、手斧×2、探索套组",),("起始装备选链甲、长剑和盾牌",),
                       ("起始装备选板甲、长剑和盾牌、手斧×2、探索套组",),("起始装备选链甲、护符和盾牌、手斧×3、探索套组",),
                       ("额外语言选地精语、巨人语",),("额外语言选通用语",),("额外语言选深渊语",),("额外语言选待定",)]:
            with self.subTest(fields=fields):
                state=rules.initial()
                self.assertIsNone(qb.checkpoint(choice(warrior,*fields),state,director.fresh_world()))
                self.assertFalse(state["party"])

    def test_guided_drafts_and_incomplete_picks_cannot_commit_a_turn_or_advance_the_story(self):
        text="我想为主角建卡。名字选阿青。职业选法师。法术选护盾术。请保留这些选择，按手册带我完成剩余步骤。"
        cases=[text,text+"身高与体重按手册掷骰。",text+"身高171.5厘米，体重61公斤。",choice(base.request(race="人类",job="法师"),"职业戏法选光亮术")]
        for text in cases:
            self.assertTrue(qb.guidance_only(text))
            with patch("dm.retrieval.look_up",side_effect=AssertionError("按职业直接读取手册")), patch("dm.narration.resolve",side_effect=AssertionError("草稿无需生成剧情")), patch("dm.planning.plan_ops",side_effect=AssertionError("不应擅自建卡")):
                game=campaign.run(str(uuid.uuid4()),text)
            self.assertFalse(game["party"])
            self.assertEqual((game["journal"],game["minutes"],game["location"]),([],0,"冒险启程前"))
            self.assertIn("建卡草稿",game["messages"][-1]["text"])
            self.assertEqual(game["messages"][-1]["stats"]["calls"],0)
            self.assertTrue(game["messages"][-1]["evidence"])
            self.assertNotIn("马车",game["messages"][-1]["text"])
        self.assertFalse(qb.guidance_only("我想为主角建卡。然后与车夫交易。请保留这些选择，按手册带我完成剩余步骤。"))

    def test_draft_explains_subclass_level_and_owner(self):
        text="我想为主角建卡。职业选法师。子职选旧日支配者。请保留这些选择，按手册带我完成剩余步骤。"
        game=campaign.run(str(uuid.uuid4()),text)
        message=game["messages"][-1]
        self.assertIn("邪术师在本职业第 1 级",message["text"])
        self.assertIn("当前职业选的是法师",message["text"])
        self.assertTrue(any("你的宗主" in ref["quote"] for ref in message["evidence"]))
        self.assertEqual(message["stats"]["calls"],0)
        self.assertFalse(game["party"])

    def test_draft_distinguishes_feat_prerequisite_and_racial_grant(self):
        text="我想为主角建卡。种族选高等精灵。首级专长选防御式决斗。请保留这些选择，按手册带我完成剩余步骤。"
        game=campaign.run(str(uuid.uuid4()),text)
        message=game["messages"][-1]
        self.assertIn("当前所选种族没有这项起始专长",message["text"])
        self.assertIn("敏捷 13 或更高",message["text"])
        self.assertTrue(any("获得一项自选的专长" in ref["quote"] for ref in message["evidence"]))
        self.assertEqual(message["stats"]["calls"],0)
        self.assertFalse(game["party"])

    def test_draft_distinguishes_spell_level_class_and_patron(self):
        for job,picks,expected in (("法师","法术选火球术、治愈真言。",("3 环","不在法师一级")),
                                   ("邪术师","法术选燃烧之手。",("需要选择邪魔",)),
                                   ("邪术师","子职选旧日支配者。法术选燃烧之手。",("不在邪术师一级",))):
            text=f"我想为主角建卡。职业选{job}。{picks}请保留这些选择，按手册带我完成剩余步骤。"
            game=campaign.run(str(uuid.uuid4()),text)
            message=game["messages"][-1]
            for snippet in expected:self.assertIn(snippet,message["text"])
            self.assertTrue(any("火球术" in ref["title"] or "燃烧之手" in ref["title"] for ref in message["evidence"]))
            self.assertEqual(message["stats"]["calls"],0)
            self.assertFalse(game["party"])

    def test_domain_spells_in_drafts_match_the_level_one_table(self):
        for domain,spells in rules.DOMAIN.items():
            with self.subTest(domain=domain):
                text=f"我想为主角建卡。职业选牧师。子职选{domain}。今日准备选无。请保留这些选择，按手册带我完成剩余步骤。"
                game=campaign.run(str(uuid.uuid4()),text)
                message=game["messages"][-1]
                self.assertIn("不占每日准备名额",message["text"])
                row=next(p["quote"] for p in message["evidence"] if p["quote"].startswith("1st ") and "领域法术" in p["title"])
                for spell in spells.split()[:2]:
                    self.assertIn(spell,message["text"])
                    self.assertIn(spell,row)
                self.assertEqual(message["stats"]["calls"],0)
                self.assertFalse(game["party"])

    def test_patron_expanded_choices_in_draft_and_created_card(self):
        from engine.rules_paths import PATRON
        for patron,options in PATRON.items():
            with self.subTest(patron=patron):
                first,second=options.split()[:2]
                text=f"我想为主角建卡。职业选邪术师。子职选{patron}。请保留这些选择，按手册带我完成剩余步骤。"
                result=campaign.run(str(uuid.uuid4()),text)
                message=result["messages"][-1]
                self.assertIn("2 个起始已知法术",message["text"])
                table=next(row["quote"] for row in message["evidence"] if "扩展法术" in row["title"])
                for spell in (first,second):self.assertIn(spell,table)
                self.assertEqual(message["stats"]["calls"],0)
                self.assertFalse(result["party"])
                picks=choice(base.request(race="人类",job="邪术师"),"子职选"+patron,"已知一环法术选"+first+"、巫术箭")
                built=qb.checkpoint(picks,rules.initial(),director.fresh_world())
                card=built["state"]["party"]["hero"]
                self.assertIn(first,card["spells"])
                self.assertNotIn(second,card["spells"])

    def test_wizard_draft_preparation_uses_the_selected_spellbook(self):
        for label in ("法术","法术书一环法术"):
            text=f"我想为主角建卡。职业选法师。{label}选护盾术、魔法飞弹。今日准备选护盾术、睡眠术。请保留这些选择，按手册带我完成剩余步骤。"
            result=campaign.run(str(uuid.uuid4()),text)
            message=result["messages"][-1]
            self.assertIn("要准备「睡眠术」",message["text"])
            self.assertNotIn("要准备「护盾术」",message["text"])
            proof=next(p for p in message["evidence"] if p["id"]=="phb:r114-1250")
            self.assertIn(proof["quote"],library.read(proof["id"])["text"])
            self.assertEqual(message["stats"]["calls"],0)
            self.assertFalse(result["party"])
