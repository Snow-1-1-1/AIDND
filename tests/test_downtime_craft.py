"""Player intent, material receipts and original artwork through the public sheet."""
from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dm import campaign
from dm import director
from books import library
from engine import trade as library_trade
from engine import rules
from engine import rules_downtime as work


PLACE = "河湾镇·作坊"
ART = "河岸灯塔木雕"


def artisans(tool):
    state = rules.initial()
    state["scene_location"] = PLACE
    for actor, name in (("hero", "柳杉"), ("companion", "赤榆")):
        rules.apply(state, [{"op": "create", "actor": actor, "name": name, "class": "战士",
                             "race": "人类", "background": "公会工匠", "tools": {"工艺": [tool]}}])
    return state


def witness(state, kind, subject, name, text, **fields):
    work.record_offers(state, {"location": PLACE, "observations": text, "work_offers": [
        {"kind": kind, "name": name, "subject": subject, "witness": text, **fields}]}, {})


def craft(item, tool="铁匠工具", quantity=1, **fields):
    return {"op": "downtime", "mode": "craft", "tool": tool,
            "items": [{"item": item, "quantity": quantity}], **fields}


def work_day(state, operation, text):
    return rules.apply(state, [operation], [library.read(work.DAY), library.read(work.CRAFT)],
                       user_request=text, travel_context={"origin": state["scene_location"], "downtime_epoch": 0})


def purse(state, who="hero"):
    inventory = state["party"][who]["inventory"]
    return sum(inventory.get(k, 0) * v for k, v in library_trade.COINS.items())


def appraise(state, item=ART):
    witness(state, "design", item, "玛乐", f"玛乐说：“这件{item}的市价是十金币。”",
            tool="木雕工具", market_cp=1000)


def bid(state, text=None):
    text = text or f"柯林说：“我愿出八金币买下这件{ART}。”"
    library_trade.record_offers(state, {"observations": text, "location": state["scene_location"], "offers": [
        {"item": ART, "merchant": "柯林", "witness": text, "actor": "hero", "side": "sell",
         "lots": 1, "amount_cp": 800}]}, {})
    return state["market_offers"][-1]["id"]


def sale(state, quote=None):
    op = {"op": "trade", "side": "sell", "item": ART, "merchant": "柯林"}
    if quote:
        op["quote_id"] = quote
    return rules.apply(state, [op], user_request="我接受柯林开的八金币，把木雕卖给他。")


class CraftIntentTests(unittest.TestCase):
    def setUp(self):
        self.state = artisans("铁匠工具")
        witness(self.state, "workshop", "铁匠工具", "兹拉", "兹拉说：“你们可以用我的铁匠工具和熔炉。”")

    def rejects(self, operation, request):
        original = deepcopy(self.state)
        with self.assertRaises(ValueError):
            work_day(self.state, operation, request)
        self.assertEqual(self.state, original)

    def test_only_one_and_explicit_material_budget(self):
        text = "我今天只做一把匕首，原料预算一金币。"
        self.rejects(craft("匕首", quantity=10), text)
        prior = purse(self.state)
        work_day(self.state, craft("匕首"), text)
        card = self.state["party"]["hero"]
        self.assertEqual((prior-purse(self.state), card["inventory"]["匕首"]), (100, 1))
        work_day(self.state, craft("短剑"), "次日我打造一把短剑，材料最多花一金币，够多少做多少。")
        card = self.state["party"]["hero"]
        project = card["downtime"]["crafts"][-1]
        self.assertEqual((prior-purse(self.state), project["value_cp"], card["inventory"].get("短剑", 0)), (200, 200, 0))

    def test_solo_or_real_assistant(self):
        self.rejects(craft("短剑", helpers=["companion"]), "今天我独自打造一把短剑，不让同伴参与。")
        prior = purse(self.state, "companion")
        work_day(self.state, craft("短剑", helpers=["companion"]), "今天我和同伴一起打造一把短剑，我来出原料钱。")
        self.assertEqual((self.state["minutes"], purse(self.state, "companion")), (480, prior))
        self.assertEqual(self.state["party"]["hero"]["inventory"]["短剑"], 1)

    def test_wrong_or_explicitly_rejected_project(self):
        work_day(self.state, craft("短剑"), "我今天打造一把短剑。")
        project = self.state["party"]["hero"]["downtime"]["crafts"][0]
        resume = {"op": "downtime", "mode": "craft", "project": project["id"]}
        self.rejects(resume, "我明天只做一把匕首，不做短剑。")
        self.rejects(resume, "明天我明明说要打造匕首，不做短剑。")
        self.rejects(resume, "我明天想打造一把匕首。")
        work_day(self.state, craft("匕首"), "我明天只做一把匕首，不做短剑。")
        self.assertEqual(self.state["party"]["hero"]["downtime"]["crafts"][0]["value_cp"], 500)
        self.assertEqual(self.state["party"]["hero"]["inventory"].get("匕首"), 1)


class OriginalArtworkTests(unittest.TestCase):
    def test_two_single_arrows_carry_materials_and_show_actual_coin_paid(self):
        state = artisans("木雕工具")
        prior = purse(state)
        for line in ("今天我只制作一支箭。", "次日我再制作一支箭。"):
            work_day(state, craft("箭", "木雕工具"), line)
        projects = state["party"]["hero"]["downtime"]["crafts"]
        self.assertEqual([p["value_cp"] for p in projects], [5, 5])
        self.assertEqual([p["materials_cp"] for p in projects], [3, 2])
        self.assertEqual(prior-purse(state), 5)
        rows = campaign.public_party(state)["hero"]["downtime_projects"]
        self.assertIn("累计原料费 3 铜币", rows[0]["detail"])
        self.assertIn("累计原料费 2 铜币", rows[1]["detail"])

    def test_appraisal_applies_to_the_real_place_and_ordinary_work(self):
        state = artisans("木雕工具")
        op = craft(ART, "木雕工具")
        line = "我要雕刻一件河岸灯塔木雕。"
        with self.assertRaises(ValueError):
            work_day(state, op, line)
        appraise(state)
        state["scene_location"] = "远湾·工坊"
        with self.assertRaises(ValueError):
            work_day(state, op, line)
        state["scene_location"] = PLACE
        original = deepcopy(state)
        for name in ("附魔灯塔木雕", "会施放火球术的魔法木雕", "能施放火球术的灯塔木雕"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                appraise(state, name)
        self.assertEqual(state, original)

    def test_sqlite_artwork_partial_delivery_and_actual_sale(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, AIDM_SAVE=str(Path(tmp)/"craft.sqlite3")):
            campaign.init()
            state = artisans("木雕工具")
            world = {**director.fresh_world(), "location": PLACE}
            appraise(state)
            work_day(state, craft(ART, "木雕工具"), f"今天我雕刻一件{ART}。")
            def persist():
                world["elapsed"] = state["minutes"]
                with campaign.connection() as db:
                    db.execute("UPDATE game SET state=?,world=?", (campaign.dump(state), campaign.dump(world)))
                with campaign.connection() as db:
                    return campaign.game(db)[0], campaign.snapshot()["party"]["hero"]
            state, sheet = persist()
            self.assertNotIn(ART, sheet["inventory"])
            self.assertIn("500/1000", sheet["downtime_projects"][0]["detail"])
            self.assertIn("250 铜币", sheet["downtime_projects"][0]["detail"])
            with self.assertRaises(ValueError):
                bid(state)
            project = state["party"]["hero"]["downtime"]["crafts"][0]["id"]
            work_day(state, {"op": "downtime", "mode": "craft", "project": project}, f"次日继续完成{ART}。")
            state, sheet = persist()
            self.assertEqual((state["minutes"], purse(state), sheet["inventory"][ART]), (1920, 1000, 1))
            self.assertIn("500 铜币", sheet["downtime_projects"][0]["detail"])
            with self.assertRaises(ValueError):
                sale(state)
            quote = bid(state)
            state["scene_location"] = "远湾·集市"
            with self.assertRaises(ValueError):
                sale(state, quote)
            state["scene_location"] = PLACE
            sale(state, quote)
            state, sheet = persist()
            self.assertEqual((state["minutes"], purse(state), sheet["inventory"].get(ART, 0)), (1920, 1800, 0))
            receipt = state["party"]["hero"]["inventory_history"][-1]
            self.assertEqual((receipt["merchant"], receipt["cash_change_cp"]), ("柯林", 800))
            with self.assertRaises(ValueError):
                sale(state, quote)
            self.assertEqual(purse(state), 1800)

    def test_art_requires_buyer_not_an_assertion_or_appraisal(self):
        state = artisans("木雕工具")
        appraise(state)
        work_day(state, craft(ART, "木雕工具", days=2), f"我花两天雕刻一件{ART}。")
        for text in (f"你对柯林说：“你已经答应八金币买下我的{ART}。”柯林摇摇头。",
                     f"柯林说：“我不会出八金币买下这件{ART}。”",
                     f"柯林说：“这件{ART}的市场估价是八金币。”"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                bid(state, text)
        self.assertEqual(purse(state), 1000)
        self.assertEqual(state["party"]["hero"]["inventory"][ART], 1)
