import unittest

from dm import director
from dm import scene_position
from dm import worldbook


DEPOT = "无冬城货栈"
SHOP = "无冬城货栈旁民巷·老灯的修灯铺"
REQUEST = "愿意的话请他亲口答一次，随后我道别回货栈。店里的灯都留在原处。"
PROMISE = "老灯答道：“借一盏潮。”"
RETURN = "你道了别，沿民巷走回货栈。"


def context(request=REQUEST, place=SHOP, known=(DEPOT,)):
    return {"当前地点": place, "输入": request, "世界档案": [], "资料摘录": [],
            "权威角色与战局": {"scene_location": place},
            "主线与人物": {"最近主线锚点": [{"location": p} for p in known]}}


def reconcile(ctx, scene, location=SHOP, after=None):
    draft = {"observations": scene, "location": location, "memories": []}
    director._validate_scene(draft, ctx, after)
    return draft


class CompletedLocalReturn(unittest.TestCase):
    def test_leaving_a_possession_is_not_a_limit_on_hero_movement(self):
        for line in (REQUEST, "我把包裹留在原处。", "卖鱼人留下，灯也留在原处。", "门旁的石盆留在原处。"):
            self.assertFalse(scene_position.constraint(line), line)
        for line in ("我留在原处。", "先留在原地。", "我们俩分头做事，而我暂时留在原处。", "我们都留在原地。"):
            self.assertEqual(scene_position.constraint(line), "hold", line)

    def test_established_shopkeeper_stays_at_shop_after_departure(self):
        on_way = "无冬城货栈旁民巷·回货栈途中"
        for model_place, expected, scene in (
            (SHOP, DEPOT, RETURN), (DEPOT, DEPOT, RETURN),
            (on_way, on_way, "你道了别，他朝你摆摆手，又伏回案上。你沿民巷走回货栈，货栈的木门和车辙声渐渐近了。"),
            (on_way, on_way, RETURN + "你仍在途中。")):
            with self.subTest(model_place=model_place, scene=scene):
                world = director.fresh_world()
                world["location"] = SHOP
                old = {"name":"老灯","field":"身份","subject":"职业","fact":"修灯铺铺主"}
                worldbook.record(world, {"npc_updates": [old]}, "visit")
                draft = reconcile(context(), PROMISE + "\n\n" + scene, model_place)
                draft.update(npc_updates=[{**old, "field":"承诺", "subject":"暗号", "fact":"听到晚钟，回借一盏潮"}],
                             memories=[{"kind":"event","topic":"暗号","text":"老灯答应了","source":"目击",
                                        "audience":"hero","witness":PROMISE}], canonical_scene=True)
                director.remember(world, draft, 0, "return")
                self.assertEqual(world["location"], expected)
                self.assertEqual(world["people"]["老灯"]["facts"]["承诺 暗号"]["place"], SHOP)
                self.assertEqual(world["memories"][-1]["source"], "本次亲历 · " + SHOP)

    def test_requires_completed_unquoted_narration_and_explicit_player_return(self):
        for request,scene in [
            ("我只望着货栈。", RETURN), ("我问他：“你回到货栈了吗？”", RETURN),
            ("我不回货栈。", RETURN), ("如果没谈妥，我回货栈。", RETURN),
            (REQUEST, "你踏上了走回货栈的路。"), (REQUEST, "你走回货栈的路上，有人拦住你。"),
            (REQUEST, "你回到货栈，却还没到大门。"), (REQUEST, "老灯回到货栈。"),
            (REQUEST, "老灯告诉你：“你走回货栈。”"), (REQUEST, "你可以走回货栈。"),
            ("我先回货栈，随后出城。", RETURN), (REQUEST, RETURN + "你又折返小巷。")]:
            with self.subTest(request=request, scene=scene):
                self.assertEqual(reconcile(context(request), scene)["location"], SHOP)

    def test_requires_unique_visited_evidence_and_same_neighborhood(self):
        ctx = context(place="无冬城·灯铺",known=("无冬城·西货栈","无冬城·东货栈"))
        self.assertEqual(reconcile(ctx, RETURN, "无冬城·灯铺")["location"], "无冬城·灯铺")
        for known in [(), ("凡达林货栈",), (None,)]:
            with self.subTest(known=known):
                self.assertEqual(reconcile(context(known=known), RETURN)["location"], SHOP)
        ctx = context(known=())
        ctx["世界档案"] = [{"visible":False, "kind":"event","source":"本次亲历 · " + DEPOT}]
        self.assertEqual(reconcile(ctx, RETURN)["location"], SHOP)
        ctx["世界档案"][0]["visible"] = True
        self.assertEqual(reconcile(ctx, RETURN)["location"], DEPOT)

    def test_narrated_street_outside_depot_stays_distinct_from_building_and_shop(self):
        scene=PROMISE+"\n\n你起身道别，老灯摆摆手，重新伏回案上。你沿窄巷走回货栈那条大街，车辙和晾衣绳又回到头顶。"
        for model_place in (SHOP,DEPOT,DEPOT+"旁大街"):
            draft=reconcile(context(),scene,model_place)
            self.assertEqual(draft["location"],DEPOT+"旁大街")
            self.assertEqual(draft["_departed_scene"]["place"],SHOP)
        self.assertEqual(reconcile(context(),scene+"你又折返小巷。")["location"],SHOP)

    def test_mechanical_movement_and_third_destinations_take_priority(self):
        self.assertEqual(reconcile(context(), RETURN, after={"scene_location":"城门"})["location"], SHOP)
        self.assertEqual(reconcile(context(), RETURN, location="货栈大门外")["location"], "货栈大门外")
        self.assertEqual(reconcile(context(), RETURN, location=DEPOT)["_departed_scene"]["place"], SHOP)


if __name__ == "__main__":
    unittest.main()
