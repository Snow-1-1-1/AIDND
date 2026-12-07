import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from dm import campaign
from dm import deepseek
from dm import director
from books import library
from dm import quick_build
from engine import rules


def request(role="主角", name="朝露", race="木精灵", job="游侠", bg="化外之民"):
    return f"请为{role}「{name}」建卡：种族为{race}，职业为{job}，背景为{bg}。其余按手册快速建卡。"


class QuickBuildTests(unittest.TestCase):
    def test_soldier_gaming_training_independent_of_starting_set(self):
        for kit in ("游戏用具选纸牌。","起装方式选职业起始财富。"):
            state=rules.initial()
            text=request(job="战士",bg="士兵").replace("其余","赌具熟练选龙棋。"+kit+"其余")
            quick_build.checkpoint(text,state,director.fresh_world())
            card=state["party"]["hero"]
            self.assertIn("龙棋",card["tools"])
            self.assertNotIn("龙棋",card["inventory"])
            self.assertEqual(card["inventory"].get("纸牌",0),int("纸牌" in kit))

    def test_instrument_picker_uses_all_printed_item_names(self):
        import re
        from dm import player_catalog
        section=library.page("phb",154).split("乐器 musical instrument\n",1)[1].split("领航工具",1)[0]
        printed=re.findall(r"^(\S+) [a-z]",section,re.M)
        self.assertEqual([row["name"] for row in player_catalog.catalog()["groups"]["instrument"]],printed)
        for name in printed:
            with self.subTest(name=name):
                self.assertGreater(library.item(name)["price_cp"],0)
                state=rules.initial()
                text=request(job="吟游诗人",bg="艺人").replace("其余",f"职业工具选{name}。背景起始工具选{name}。其余")
                quick_build.checkpoint(text,state,director.fresh_world())
                hero=state["party"]["hero"]
                self.assertIn(name,hero["tools"])
                self.assertGreater(hero["inventory"][name],0)

    def test_read_tool_training_from_old_cards_without_assigning_missing_sources(self):
        from dm import handbook_service as handbook
        state=rules.initial()
        card={"name":"琴秋","class":"吟游诗人","tools":["鼓","长笛","扬琴","里拉琴"]}
        state["party"]["hero"]=card
        self.assertIn("鼓、长笛、扬琴、里拉琴",handbook.sheet_answer("我有哪些工具熟练项？",state))
        self.assertIn("没有单独记录",handbook.sheet_answer("我建卡时选了哪些职业工具？",state))
        card["choices"]={"职业工具":["里拉琴"]}
        self.assertIn("职业来源仅记录了一部分",handbook.sheet_answer("我的职业工具有哪些？",state))
        card["choices"]["职业工具"]=["长笛","扬琴","里拉琴"]
        self.assertNotIn("鼓",handbook.sheet_answer("我的职业工具有哪些？",state))
        self.assertEqual(handbook.sheet_answer("同伴有哪些工具熟练项？",state),"这张角色卡尚未建立。")

    def test_bard_partial_or_default_tools_keep_all_three_class_grants(self):
        for picks in ([],["里拉琴"],["里拉琴","长笛"]):
            state=rules.initial()
            text=request(job="吟游诗人",bg="艺人")
            if picks:text=text.replace("其余","职业工具选"+"、".join(picks)+"。其余")
            quick_build.checkpoint(text,state,director.fresh_world())
            hero=state["party"]["hero"]
            grants=hero["choices"]["职业工具"]
            self.assertEqual(grants[:len(picks)],picks)
            self.assertEqual(len(set(grants)),3)
            instruments=set(hero["tools"])&set(rules.INSTRUMENTS)
            self.assertTrue(set(grants)<=instruments)
            self.assertEqual(len(instruments-set(grants)),1)

    def test_selected_class_tools_with_background_training(self):
        for job,picks,bg in (("武僧",["制图工具"],"智者"),("吟游诗人",["扬琴","长笛","里拉琴"],"艺人")):
            state=rules.initial()
            text=request(job=job,bg=bg).replace("其余","职业工具选"+"、".join(picks)+"。其余")
            quick_build.checkpoint(text,state,director.fresh_world())
            hero=state["party"]["hero"]
            self.assertEqual(hero["choices"]["职业工具"],picks)
            self.assertTrue(set(picks)<=set(hero["tools"]))
            if job=="吟游诗人":self.assertEqual(len(set(hero["tools"])&set(rules.INSTRUMENTS)),4)

    def test_declined_linguist_language_cannot_be_granted_by_quick_creation(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"ruling.sqlite3")):
            campaign.init()
            question="我想为主角建卡。名字选青叶。种族选变体人类。职业选战士。背景选士兵。请依据本战役设定裁定是否允许我用语言学家专长选择天界语。"
            with patch("dm.deepseek.ask",return_value={"approved":[],"reply":"本次人物背景尚不足以支持天界语。"}):
                campaign.run(str(uuid.uuid4()),question)
            text=request(name="青叶",race="变体人类",job="战士",bg="士兵").replace("其余","首级专长选语言学家。专长语言选矮人语、地精语、天界语。其余")
            with patch("dm.deepseek.ask",side_effect=AssertionError("应沿用已保存的裁定")):
                result=campaign.run(str(uuid.uuid4()),text)
                self.assertNotIn("hero",result["party"])
                self.assertIn("尚未获准",result["messages"][-1]["text"])
                self.assertEqual(result["minutes"],0)
                result=campaign.run(str(uuid.uuid4()),text.replace("天界语","兽人语"))
                self.assertIn("兽人语",result["party"]["hero"]["languages"])

    def test_rolled_charm_receipt_opens_exact_table_row_once(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"charm.sqlite3")):
            campaign.init()
            turn=str(uuid.uuid4())
            text=request(job="战士",bg="海盗").replace("其余","水手护身符选按饰品表掷骰。其余")
            with patch("engine.checks.dice",return_value=100) as roll,patch("dm.deepseek.ask",side_effect=AssertionError):
                result=campaign.run(turn,text)
                self.assertEqual(result,campaign.run(turn,text))
                roll.assert_called_once_with(100)
            msg=result["messages"][-1]
            proof=next(e for e in msg["evidence"] if e["id"]=="phb:t-dice-160-0-2")
            self.assertIn(proof["quote"],library.read(proof["id"])["text"])
            item=proof["quote"].split(" ｜ ")[1]
            self.assertEqual(result["party"]["hero"]["inventory"][item],1)
            self.assertEqual(msg["faces_by_row"][next(i for i,line in enumerate(msg["rolls"]) if item in line)],[100])

    def test_wealth_question_before_creation_is_read_only(self):
        for label in ("起装方式","背景装备方式"):
            draft=f"我想为主角建卡。名字选秋。种族选人类。职业选武僧。背景选骗子。{label}选职业起始财富。请保留这些选择，按手册带我完成剩余步骤。"
            state=rules.initial()
            with patch("engine.checks.dice",side_effect=AssertionError("讨论不掷骰")):
                self.assertTrue(quick_build.guidance_only(draft))
                reply=quick_build.guided_checkpoint(draft,state,director.fresh_world())
            self.assertIn("5 至 20 金币",reply["fixed_reply"])
            self.assertIn("phb:r143-523",reply["plan"]["citations"])
            self.assertFalse(state["party"])
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"wealth.sqlite3")):
            campaign.init()
            with campaign.connection() as db:before=campaign.game(db)
            with patch("dm.deepseek.ask",side_effect=AssertionError("应从财富表读取")),patch("engine.checks.dice",side_effect=AssertionError("查询不掷骰")):
                msg=campaign.run(str(uuid.uuid4()),"请问武僧的起始财富是多少？")["messages"][-1]
            self.assertIn("5 至 20 金币",msg["text"])
            self.assertEqual(msg["evidence"][0]["quote"],"武僧 5d4 gp")
            with campaign.connection() as db:self.assertEqual(before,campaign.game(db))

    def test_standard_wealth_choice_records_chat_dice_and_wallet(self):
        text=request(job="战士",bg="骗子").replace("其余","起装方式选职业起始财富。其余")
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"game.sqlite3")):
            campaign.init()
            turn=str(uuid.uuid4())
            with patch("engine.checks.dice",return_value=2) as dice,patch("dm.deepseek.ask",side_effect=AssertionError("本地建卡")):
                campaign.run(turn,text)
                campaign.run(turn,text)
                self.assertEqual(dice.call_count,5)
            result=campaign.snapshot()
            self.assertEqual(result["party"]["hero"]["inventory"],{"金币":100})
            message=result["messages"][-1]
            self.assertTrue(any(e["id"]=="phb:r143-523" and e["quote"]=="战士 5d4×10 gp" for e in message["evidence"]))
            index=next(i for i,line in enumerate(message["rolls"]) if "起始财富" in line)
            self.assertEqual(message["faces_by_row"][index],[2]*5)

    def test_guild_merchant_training_is_independent_of_vehicle_choice(self):
        for training,kit in (("领航工具","骡子"),("额外语言","二轮货车")):
            state=rules.initial()
            picks=f"公会商人熟练项选{training}。背景起始工具选{kit}。"
            if training=="额外语言":picks+="额外语言选矮人语、地精语。"
            text=request(job="战士",bg="公会商人").replace("其余",picks+"其余")
            result=quick_build.checkpoint(text,state,director.fresh_world())
            c=state["party"]["hero"]
            self.assertEqual(c["inventory"][kit],1)
            self.assertNotIn("二轮货车" if kit=="骡子" else "骡子",c["inventory"])
            self.assertEqual("领航工具" in c["tools"],training=="领航工具")
            self.assertFalse(set(c["tools"]) & set(rules.build.ARTISAN))
            if training=="额外语言":self.assertTrue({"矮人语","地精语"}<=set(c["languages"]))
            self.assertTrue(any(ref["id"]=="phb:r133-1311" and "领航工具" in ref["quote"] for ref in result["evidence"]))

    def test_wizard_spell_aliases_in_creation_chat_and_references(self):
        q=request(race="人类",job="法师",bg="智者").replace("其余",
            "职业戏法选火焰弹和寒冰射线。法术书一环法术选「寻找魔宠」以及护盾术。今日准备选寻找魔宠。其余")
        result=campaign.run(str(uuid.uuid4()),q)
        card=result["party"]["hero"]
        self.assertEqual(card["prepared"],["获得魔宠"])
        msg=result["messages"][-1]
        for canonical in ("火焰箭","冷冻射线","获得魔宠","护盾术"):
            self.assertIn(canonical,card["spells"])
            self.assertTrue(any(canonical in e["title"] and e["quote"] in library.read(e["id"])["text"] for e in msg["evidence"]))
        self.assertEqual(msg["stats"]["calls"],0)
        self.assertIsNone(quick_build.selections("职业戏法选火焰弹和火焰箭"))

    def test_cleric_creation_with_explicit_automatic_spells_across_phb_domains(self):
        from tools import audit_progressions as audit
        tables=audit.spell_list(audit.sources())
        domains={name:(record,rows[1]) for (name,title),(record,rows) in tables.items() if title.endswith("领域法术")}
        self.assertEqual(len(domains),7)
        for domain,(record,automatic) in domains.items():
            with self.subTest(domain=domain):
                state=rules.initial()
                q=request(race="人类",job="牧师",bg="智者").replace("其余",
                    "子职选"+domain+"。今日准备选"+"、".join([*automatic,"治愈真言"])+"。其余")
                ck=quick_build.checkpoint(q,state,director.fresh_world())
                card=state["party"]["hero"]
                self.assertEqual(card["prepared"],["治愈真言"])
                self.assertEqual(list(card["domain_spells"]),automatic)
                self.assertIn("今日已准备 1/",ck["fixed_reply"])
                ref=next(e for e in ck["evidence"] if e["id"]==record.id)
                self.assertIn(ref["quote"],library.read(record.id)["text"])

    def test_first_level_cleric_and_druid_preparation_receipts(self):
        for job,sub in (("牧师","生命领域"),("德鲁伊",None)):
            base=request(race="人类",job=job,bg="智者")
            for picks in ("今日准备选无。","今日准备选治愈真言。",""):
                state=rules.initial()
                q=base.replace("其余",(f"子职选{sub}。" if sub else "")+picks+"其余")
                result=quick_build.checkpoint(q,state,director.fresh_world())
                card=state["party"]["hero"]
                daily=card["prepared"]
                self.assertIn(f"今日已准备 {len(daily)}/{rules.build.preparation_limit(card)}："+("、".join(daily) or "无"),result["fixed_reply"])
                if picks:self.assertEqual(daily,[] if "无" in picks else ["治愈真言"])
                if sub:
                    self.assertEqual(set(card["domain_spells"]),{"祝福术","疗伤术"})
                    self.assertIn("、".join(card["domain_spells"]),result["fixed_reply"])
                else:self.assertNotIn("始终准备",result["fixed_reply"])

    def test_wizard_receipt_separates_book_from_daily_preparation(self):
        base=request(race="人类",job="法师",bg="智者")
        for prep in ("","今日准备选无。","今日准备选护盾术。"):
            s=rules.initial()
            result=quick_build.checkpoint(base.replace("其余","法术书一环法术选护盾术。"+prep+"其余"),s,director.fresh_world())
            card=s["party"]["hero"]
            spells=[n for n in card["spells"] if rules.spells_for(card)[n]==1]
            self.assertEqual(len(spells),6)
            self.assertIn("法术书已收录 6 个一环法术："+ "、".join(spells),result["fixed_reply"])
            self.assertIn(f"今日已准备 {len(card['prepared'])}/{rules.build.preparation_limit(card)}："+("、".join(card["prepared"]) or "无"),result["fixed_reply"])
            if prep:self.assertEqual(card["prepared"],[] if "无" in prep else ["护盾术"])
            for sid in ("phb:r114-1164","phb:r114-1250"):
                ref=next(x for x in result["evidence"] if x["id"]==sid)
                self.assertIn(ref["quote"],library.read(sid)["text"])

    def test_partial_known_spell_selection_uses_handbook_quick_build_order(self):
        for job,choice,added in (("吟游诗人","睡眠术",["魅惑人类","侦测魔法","治愈真言"]),
                                 ("术士","睡眠术",["护盾术"]),("邪术师","巫术箭",["魅惑人类"])):
            with self.subTest(job=job):
                state=rules.initial()
                q=request(race="人类",job=job,bg="骗子").replace("其余",f"已知一环法术选{choice}。其余")
                result=quick_build.checkpoint(q,state,director.fresh_world())
                card=state["party"]["hero"]
                pool=rules.spells_for(card)
                self.assertEqual([s for s in card["spells"] if pool[s]==1],[choice,*added])
                self.assertIn("补齐的一环法术是"+"、".join(added),result["fixed_reply"])

    def test_chat_replaces_wrong_patron_spell_in_saved_build_draft(self):
        q=request(name="霍格",race="变体人类",job="邪术师",bg="骗子").replace("其余",
            "子职选旧日支配者。行骗道具选作弊骰子。已知一环法术选命令术、巫术箭。其余")
        def say(text):return campaign.run(str(uuid.uuid4()),text)
        for text in (q,"把命令术换成巫术箭"):
            self.assertNotIn("hero",say(text)["party"])
        reading=say("给我看看玩家手册里不谐低语的原文。")
        self.assertNotIn("hero",reading["party"])
        self.assertTrue(reading["messages"][-1]["evidence"])
        result=say("把命令术换成不谐低语")
        card=result["party"]["hero"]
        self.assertEqual((card["name"],card["subclass"],card["inventory"]["作弊骰子"]),("霍格","旧日支配者",1))
        self.assertEqual(set(card["spells"])&{"命令术","不谐低语","巫术箭"},{"不谐低语","巫术箭"})
        self.assertEqual(result["messages"][-1]["stats"]["calls"],0)
        with campaign.connection() as db:self.assertNotIn("pending_patron_spell",campaign.game(db)[0])

    def test_patron_spell_choices_and_wrong_patron_at_creation(self):
        base=request(name="霍格",race="变体人类",job="邪术师",bg="骗子").replace("其余","子职选旧日支配者。其余")
        for spell in ("","不谐低语","命令术"):
            state=rules.initial()
            q=base.replace("其余","已知一环法术选"+spell+"、巫术箭。其余") if spell else base
            result=quick_build.checkpoint(q,state,director.fresh_world())
            if spell=="命令术":
                self.assertNotIn("hero",state["party"])
                self.assertIn("请在角色卡中调整",result["fixed_reply"])
            else:
                known=state["party"]["hero"]["spells"]
                self.assertEqual("不谐低语" in known,bool(spell))
                self.assertNotIn("塔莎狂笑术",known)
            if spell:
                ref=next(e for e in result["evidence"] if e["id"]=="phb:r110-72")
                self.assertIn(ref["quote"],library.read(ref["id"])["text"])

    def test_fighter_style_creation_choices_record_the_selected_source(self):
        for name,sid in rules.build.FIGHTER_STYLE_REFS.items():
            state=rules.initial()
            text=request(job="战士").replace("其余",f"战斗风格选{name}。保留以上自选，其余")
            result=quick_build.checkpoint(text,state,director.fresh_world())
            self.assertEqual(state["party"]["hero"]["styles"],[name])
            self.assertTrue(any(ref["id"]==sid and ref["quote"] in library.read(sid)["text"] for ref in result["evidence"]))

    def test_background_money_and_containers_match_handbook(self):
        import re

        for background in rules.BACKGROUND_GEAR:
            with self.subTest(background=background):
                source = quick_build.creation_source("background", background)["text"]
                equipment = source.partition("装备：")[2].replace("\n", "")
                coins = int(re.search(r"(\d+)\s*gp", equipment).group(1))
                gear = rules.starting_gear("战士", background, None)
                self.assertEqual(gear["金币"], coins)
                for container in ("腰包", "钱袋"):
                    self.assertEqual(gear.get(container, 0), int(container in equipment))
        criminal = rules.starting_gear("战士", "罪犯", None)
        self.assertIn("普通服装", criminal)
        self.assertIn("深色连帽服装", criminal)
        self.assertIn("铁壶", rules.starting_gear("战士", "平民英雄", None))

    def test_acolyte_prayer_item_chat_choice(self):
        for choice in ("经轮", "祷告经书"):
            with self.subTest(choice=choice):
                state = rules.initial()
                text = request(bg="侍僧").replace("其余", f"祈祷用品选{choice}。其余")
                quick_build.checkpoint(text, state, director.fresh_world())
                card = state["party"]["hero"]
                self.assertEqual(card["choices"]["祈祷用品"], choice)
                self.assertEqual(card["inventory"][choice], 1)
                other = "经轮" if choice == "祷告经书" else "祷告经书"
                self.assertNotIn(other, card["inventory"])

    def test_background_item_labels_remain_distinct(self):
        for background, label, item in (("士兵","祈祷用品","纸牌"), ("侍僧","游戏用具","经轮")):
            state = rules.initial()
            text = request(bg=background).replace("其余", f"{label}选{item}。其余")
            reply = quick_build.checkpoint(text,state,director.fresh_world())["fixed_reply"]
            self.assertIn("请调整选择", reply)
            self.assertNotIn("hero", state["party"])

    def test_invalid_background_item_lists_choices_and_cites_equipment(self):
        for bg,label,choice,printed in (("士兵","游戏用具","纸牌","骨骰"),("侍僧","祈祷用品","经轮","经轮"),("骗子","行骗道具","作弊骰子","作弊骰子")):
            with self.subTest(bg=bg):
                state = rules.initial()
                text = request(bg=bg).replace("其余", f"{label}选钻石。其余")
                ck = quick_build.checkpoint(text,state,director.fresh_world())
                self.assertIn(choice, ck["fixed_reply"])
                self.assertIn(printed, ck["evidence"][0]["quote"])
                self.assertNotIn("hero", state["party"])

    def test_background_item_short_answer_finishes_original_build(self):
        text = request(bg="士兵").replace("其余", "游戏用具选钻石。其余")
        prompt = campaign.run(str(uuid.uuid4()), text)["messages"][-1]["text"]
        self.assertIn("骨骰、纸牌", prompt)
        key = str(uuid.uuid4())
        result = campaign.run(key, "我选纸牌。")
        self.assertEqual(result, campaign.run(key, "我选纸牌。"))
        card = result["party"]["hero"]
        self.assertEqual((card["name"],card["race"],card["class"]), ("朝露","木精灵","游侠"))
        self.assertEqual(card["inventory"]["纸牌"], 1)
        self.assertEqual(result["messages"][-1]["stats"]["calls"], 0)

    def test_soldier_game_set(self):
        for selected,other in (("骨骰","纸牌"),("纸牌","骨骰")):
            state = rules.initial()
            text = request(bg="士兵").replace("其余", f"游戏用具选{selected}。其余")
            quick_build.checkpoint(text,state,director.fresh_world())
            card = state["party"]["hero"]
            self.assertEqual(card["choices"]["游戏用具"], selected)
            self.assertEqual(card["inventory"][selected], 1)
            self.assertNotIn(other, card["inventory"])

    def test_sailor_and_pirate_receive_printed_gear(self):
        for background in ("水手", "海盗"):
            with self.subTest(background=background):
                state = rules.initial()
                quick_build.checkpoint(request(bg=background), state, director.fresh_world())
                bag = state["party"]["hero"]["inventory"]
                for item in ("挽缆栓（短棒）", "丝绳（50尺）", "护身符", "普通服装"):
                    self.assertEqual(bag[item], 1)
                self.assertEqual(bag["金币"], 10)
                pin = "挽缆栓（短棒）"
                rules.apply(state, [dict(op="equip", main=pin, off="")])
                self.assertEqual(state["party"]["hero"]["hands"]["main"], pin)
                for name in (pin, "挽索钉"):
                    self.assertEqual(rules.weapon_data(name), rules.weapon_data("短棒"))

    def test_knight_inherits_noble_gear_but_uses_retainers(self):
        source=quick_build.creation_source("background","贵族")["text"]
        for background,feature in (("贵族","特权地位"),("骑士","家仆")):
            with self.subTest(background=background):
                state=rules.initial()
                quick_build.checkpoint(request(bg=background),state,director.fresh_world())
                card=state["party"]["hero"]
                for item in ("高档服装","玺戒","血统证书卷轴"):
                    self.assertIn(item,source)
                    self.assertEqual(card["inventory"][item],1)
                self.assertEqual(card["inventory"]["金币"],25)
                self.assertEqual(card["background_feature"],feature)
                self.assertEqual(set(state["party"]),{"hero"})

    def test_racial_score_receipts_include_wrapped_adjustments(self):
        for race,parts in (("龙裔",("力量加 2","魅力加 1")),("半兽人",("力量加 2","体质加 1")),
                           ("半精灵",("魅力加 2","其他两项属性值各加 1")),("提夫林",("智力加 1","魅力加 2"))):
            with self.subTest(race=race):
                ref=quick_build.evidence({"race":race,"class":"战士","background":"士兵"})[0]
                self.assertIn(ref["quote"],library.read(ref["id"])["text"])
                for part in parts:self.assertIn(part,ref["quote"].replace("\n",""))
                self.assertNotIn("年龄",ref["quote"])

    def test_charlatan_kit_matches_receipt_and_printed_equipment(self):
        state=rules.initial()
        quick_build.checkpoint(request(name="霍格",race="人类",job="邪术师",bg="骗子"),state,director.fresh_world())
        card=state["party"]["hero"]
        self.assertEqual(card["choices"]["行骗道具"],"作弊骰子")
        self.assertEqual(card["inventory"]["作弊骰子"],1)
        self.assertNotIn("骗术道具",card["inventory"])
        for prop, printed, quantity in (("作弊骰子","作弊骰子",1),("彩色液体塞口瓶","塞口瓶子",10),
                                        ("暗号纸牌","暗号纸牌",1),("伪造的公爵玺戒","捏造的公爵玺戒",1)):
            with self.subTest(prop=prop):
                state=rules.initial()
                text=f"请为主角「霍格」建卡：种族为人类，职业为邪术师，背景为骗子。行骗道具选{prop}。保留以上自选，其余按手册快速建卡。"
                result=quick_build.checkpoint(text,state,director.fresh_world())
                ref=next(r for r in result["evidence"] if printed in r["quote"])
                self.assertIn(ref["quote"],library.read(ref["id"])["text"])
                self.assertIn("15 gp",ref["quote"])
                self.assertEqual(state["party"]["hero"]["inventory"][prop],quantity)

    def test_variant_warlock_can_depart_solo_after_saved_build(self):
        def say(text):return campaign.run(str(uuid.uuid4()),text)
        create=request(name="霍格",race="变体人类",job="邪术师",bg="骗子").replace("其余",
            "子职选旧日支配者。首级专长选幸运。种族加值选魅力、体质。种族技能选察觉。行骗道具选作弊骰子。其余")
        self.assertIn("主角卡尚未保存",say("我是一个人上路")["messages"][-1]["text"])
        say(create)
        with campaign.connection() as db:
            state,world=campaign.game(db)
            hero=state["party"]["hero"]
            self.assertEqual((hero["name"],hero["race"],hero["class"],hero["subclass"],hero["background"]),
                             ("霍格","变体人类","邪术师","旧日支配者","骗子"))
            self.assertIn("幸运",hero["feats"])
            self.assertIn("察觉",hero["skills"])
            self.assertEqual(hero["inventory"]["作弊骰子"],1)
            self.assertEqual(world["location"],"冒险启程前")
        say("请按战役书开始冒险")
        say("我接下委托，护送货车前往凡达林。赶路无事的几天直接略过，遇到需要我决定的事情就停下。")
        with campaign.connection() as db:
            state,world=campaign.game(db)
            self.assertEqual(list(state["party"]),["hero"])
            self.assertEqual(state["party"]["hero"]["id"],hero["id"])
            self.assertEqual(world["location"],"三猪小径 · 弯道")

    def test_cant_practice_advances_both_clocks_only_once(self):
        for role,name in (("主角","青杏"),("同伴","紫苏")):
            campaign.run(str(uuid.uuid4()),request(role,name,"人类","游荡者","士兵"))
        key=str(uuid.uuid4())
        q="我和同伴练习盗贼黑话传话，直接说需要三分钟。"
        result=campaign.run(key,q)
        self.assertEqual(result["minutes"],12)
        self.assertEqual(result,campaign.run(key,q))
        with campaign.connection() as db:self.assertEqual(campaign.game(db)[0]["minutes"],12)
        msg=result["messages"][-1]
        self.assertEqual(msg["stats"]["calls"],0)
        self.assertEqual(msg["evidence"][0]["id"],"phb:r96-497")

    def test_dragon_wings_chat_changes_persisted_sheet(self):
        from tests.test_progressions import career
        state=career("术士","龙族血脉",14)
        with campaign.connection() as db:
            db.execute("UPDATE game SET state=? WHERE id=1",(campaign.dump(state),))
        for command,extended in (("主角展开龙翼。",True),("我收起自己的龙翼。",False)):
            result=campaign.run(str(uuid.uuid4()),command)
            msg=result["messages"][-1]
            self.assertEqual(msg["stats"]["calls"],0)
            self.assertEqual(msg["evidence"][0]["id"],"phb:r103-114")
            self.assertEqual(campaign.snapshot()["party"]["hero"]["dragon_wings"]["extended"],extended)
        self.assertIsNone(campaign.dragon_wings_reply("我展开龙翼去追赶那艘船。",state,{}))

    def test_affinity_duration_chat_reads_game_clock(self):
        from tests.test_progressions import career
        state=career("术士","龙族血脉",6)
        hero=state["party"]["hero"]
        hero["effects"].append({"name":"元素亲和","element":"火焰","until":state["minutes"]+60,"source":"phb:r103-0"})
        rules.clock(state,12.5)
        for question,answer in (("我的元素亲和还能持续多久？","火焰抗性还剩 47.5 分钟"),
                                ("同伴的元素亲和抗性还在吗？","还没有这个位置的角色卡"),
                                ("我的元素亲和到期了吗？","当前没有生效的元素亲和抗性")):
            if "到期" in question:rules.clock(state,47.5)
            with campaign.connection() as db:
                _,world=campaign.game(db)
                world["elapsed"]=state["minutes"]
                db.execute("UPDATE game SET state=?,world=? WHERE id=1",(campaign.dump(state),campaign.dump(world)))
            snap=campaign.run(str(uuid.uuid4()),question)
            msg=snap["messages"][-1]
            self.assertIn(answer,msg["text"])
            self.assertEqual(msg["stats"]["calls"],0)
            self.assertEqual(snap["minutes"],state["minutes"])
            proof=msg["evidence"][0]
            self.assertEqual(proof["id"],"phb:r103-0")
            self.assertIn(proof["quote"],library.read(proof["id"])["text"])

    def test_sorcerer_ancestor_chat_round_trip(self):
        from fastapi.testclient import TestClient
        from app import app
        with TestClient(app,base_url="http://localhost") as client:
            create=request(race="龙裔",job="术士",bg="士兵").replace("其余","子职选龙族血脉。龙族先祖选绿龙。巨龙先祖选银龙。其余")
            def send(text):
                response=client.post("/api/turn",json={"id":str(uuid.uuid4()),"text":text})
                self.assertEqual(response.status_code,200,response.text)
                return response.json()
            built=send(create)
            card=built["party"]["hero"]
            self.assertEqual(card["choices"]["巨龙先祖"],["银龙"])
            self.assertIn("你选定的术士巨龙先祖是银龙，对应冷冻伤害",built["messages"][-1]["text"])
            self.assertEqual(card["choices"]["龙族先祖"],"绿龙")
            after=send("我的巨龙先祖是什么，对应什么伤害？")
            msg=after["messages"][-1]
            self.assertIn("银龙",msg["text"])
            self.assertIn("冷冻",msg["text"])
            self.assertEqual(msg["stats"]["calls"],0)
            self.assertEqual(msg["evidence"][0]["id"],"phb:r102-1563")
            self.assertEqual(client.get("/api/game").json()["party"],built["party"])
            companion=send(request(role="同伴",name="小溪",job="术士",bg="士兵").replace("其余","子职选龙族血脉。其余"))
            ancestor=companion["party"]["companion"]["choices"]["巨龙先祖"][0]
            receipt=companion["messages"][-1]
            self.assertIn("快速建卡代选的术士巨龙先祖是"+ancestor,receipt["text"])
            proof=next(p for p in receipt["evidence"] if p["id"]=="phb:r102-1563")
            self.assertIn(proof["quote"],library.read(proof["id"])["text"])
            self.assertIn("对应"+proof["quote"].split()[-1]+"伤害",receipt["text"])

    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env=patch.dict(os.environ,AIDM_SAVE=str(Path(directory.name)/"test.sqlite3"))
        env.start()
        self.addCleanup(env.stop)
        network=patch.object(deepseek,"ask",side_effect=AssertionError("Unexpected model call"))
        network.start()
        self.addCleanup(network.stop)
        campaign.init()

    def test_only_canonical_complete_opted_in_request_is_local(self):
        text=request()
        self.assertEqual(quick_build.parse(text)["name"],"朝露")
        self.assertEqual(quick_build.parse(text.replace("「","“").replace("」","”"))["name"],"朝露")
        for other in (request(race="精灵"),request(race="未定"),request(job="铁匠"),request(bg="未定"),
                      request(name="未命名"),request(name=""),request(role="NPC"),
                      text.replace("」","”"),text.replace("其余按手册快速建卡。",""),text+"然后去探险。",
                      text.replace("其余","力量和敏捷自选，其余"),text.replace("。其余","，选一个冰系法术。其余"),
                      text+"我还有哪些子职可选？","是否可以"+text,text.replace("背景为化外之民。","")):
            with self.subTest(text=other):
                self.assertIsNone(quick_build.parse(other))
        with patch.object(deepseek,"ask",return_value={"mode":"discuss","reply":"你希望选择哪些法术？"}) as routed:
            result=campaign.run(str(uuid.uuid4()),text+"我还想自选法术。")
            self.assertIn("哪些法术",result["messages"][-1]["text"])
            self.assertEqual(routed.call_args.kwargs["stage"],"建卡意图")
        self.assertFalse(campaign.snapshot()["party"])

    def test_both_party_members_persist_and_retries_are_idempotent(self):
        key=str(uuid.uuid4())
        with campaign.connection() as db:
            initial_state,initial_world=campaign.game(db)
        first=campaign.run(key,request())
        card=first["party"]["hero"]
        self.assertEqual((card["race"],card["class"],card["background"]),("木精灵","游侠","化外之民"))
        self.assertEqual(card["inventory"],rules.starting_gear("游侠","化外之民",None))
        self.assertEqual((first["location"],first["minutes"],first["journal"]),("冒险启程前",0,[]))
        with campaign.connection() as db:
            after_state,after_world=campaign.game(db)
            self.assertEqual(after_world,initial_world)
            self.assertEqual({k:v for k,v in after_state.items() if k!="party"},
                             {k:v for k,v in initial_state.items() if k!="party"})
        msg=first["messages"][-1]
        self.assertIn("何时出发",msg["text"])
        self.assertEqual(len(msg["evidence"]),5)
        self.assertTrue(any("敏捷加 2" in ref["quote"] for ref in msg["evidence"]))
        self.assertTrue(any("感知加 1" in ref["quote"] for ref in msg["evidence"]))
        for ref in msg["evidence"]:
            self.assertTrue(ref["id"].startswith("phb:"))
            self.assertIn(ref["quote"],library.read(ref["id"])["text"])
        self.assertEqual(msg["stats"]["calls"],0)
        self.assertEqual(first,campaign.run(key,request()))
        with self.assertRaises(campaign.Conflict):
            campaign.run(key,request(name="他人"))
        companion=campaign.run(str(uuid.uuid4()),request("同伴","拂晓","人类","法师","智者"))
        self.assertEqual(companion["party"]["hero"],card)
        wizard=companion["party"]["companion"]
        with campaign.connection() as db:
            self.assertEqual(campaign.game(db)[1],initial_world)
        self.assertEqual(companion["journal"],[])
        self.assertEqual(set(wizard["spells"]),set(quick_build.QUICK_SPELLS["法师"].split()))
        self.assertEqual(companion["messages"][-1]["stats"]["calls"],0)
        campaign.init()
        self.assertEqual(campaign.snapshot(),companion)
        with campaign.connection() as db:
            self.assertEqual(db.execute("select count(*) from turns where stage='done'").fetchone()[0],2)
            self.assertEqual(db.execute("select count(*) from api_calls").fetchone()[0],0)

    def test_dying_and_alive_slots_remain_intact_and_death_starts_new_epoch(self):
        campaign.run(str(uuid.uuid4()),request())
        for status in ("alive","dying","stable"):
            with campaign.connection() as db:
                state,world=campaign.game(db)
                state["party"]["hero"]["status"]=status
                db.execute("update game set state=?",(campaign.dump(state),))
            snapshot=campaign.run(str(uuid.uuid4()),request(name="继任者"))
            self.assertEqual(snapshot["party"]["hero"]["name"],"朝露")
            self.assertIn("已有朝露",snapshot["messages"][-1]["text"])
            with campaign.connection() as db:
                self.assertEqual((state,world),campaign.game(db))
        with campaign.connection() as db:
            state["party"]["hero"]["status"]="dead"
            db.execute("update game set state=?",(campaign.dump(state),))
        new=campaign.run(str(uuid.uuid4()),request(name="继任者"))
        self.assertEqual(new["party"]["hero"]["name"],"继任者")
        self.assertFalse(new["journal"])
        with campaign.connection() as db:
            state,world=campaign.game(db)
            self.assertEqual(world["epoch"],1)
            self.assertEqual([c["name"] for c in state["fallen"]],["朝露"])

    def test_companion_first_keeps_scene_and_rolled_scores_return_to_guidance(self):
        companion=campaign.run(str(uuid.uuid4()),request(role="同伴"))
        self.assertNotIn("hero",companion["party"])
        self.assertEqual(companion["location"],"冒险启程前")
        with campaign.connection() as db:
            state,world=campaign.game(db)
            rules.apply(state,[{"op":"roll_abilities","actor":"hero"}])
        scores=state["pending_abilities"]["hero"].copy()
        self.assertIsNone(quick_build.checkpoint(request(),state,world))
        self.assertEqual(state["pending_abilities"]["hero"],scores)

    def test_interrupted_commit_resumes_the_same_generated_character(self):
        key=str(uuid.uuid4())
        advance=campaign.advance
        def stop_after_save(action_id,old,new,checkpoint):
            advance(action_id,old,new,checkpoint)
            raise OSError("模拟提交前断开")
        with patch("dm.persistence.advance",side_effect=stop_after_save):
            with self.assertRaises(OSError):
                campaign.run(key,request())
        with campaign.connection() as db:
            ck=json.loads(db.execute("select checkpoint from turns where id=?",(key,)).fetchone()[0])
            expected=ck["state"]["party"]["hero"]["id"]
        self.assertFalse(campaign.snapshot()["party"])
        with patch("engine.characters.create",side_effect=AssertionError("重复建卡")):
            resumed=campaign.run(key,request())
        self.assertIsNone(resumed["pending"])
        self.assertEqual(resumed["party"]["hero"]["id"],expected)

    def test_every_selectable_option_has_exact_book_source_and_spell_suggestions(self):
        library.prepare()
        index=quick_build._sources(library._ready)
        for key,values in (("race",quick_build.RACE),("class",quick_build.CLASS),
                           ("background",[*quick_build.BACKGROUND,*quick_build.BG_VARIANTS])):
            for value in values:
                with self.subTest(key=key,value=value):
                    self.assertTrue(library.read(index[key,value])["kind"] in {"phb","tce","mpmm","ftd","bgg","scag"})
                    full=request(**{{"race":"race","class":"job","background":"bg"}[key]:value})
                    self.assertEqual(quick_build.parse(full)[key],value)
        for job,options in quick_build.QUICK_SPELLS.items():
            book="".join(library.read(index["class",job])["text"].split())
            for spell in options.split():
                self.assertIn(spell,book)
            ck=quick_build.checkpoint(request(role="同伴",job=job),rules.initial(),director.fresh_world())
            self.assertEqual(set(ck["state"]["party"]["companion"]["spells"]),set(options.split()))
