import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import app
from books import adventure_maps as maps
from view.map_view import atlas


class MapTests(TestCase):
    def test_printed_player_pairs(self):
        mine = maps.catalog("lost_mine")
        self.assertEqual(len(mine), 7)
        self.assertEqual([m.title for m in mine if m.kind=="world"], ["剑湾"])
        self.assertTrue(all(m.exists and m.asset.name.endswith("(Player).webp") for m in mine))
        obelisk = maps.catalog("shattered_obelisk_full")
        self.assertGreater(len(obelisk), 20)
        self.assertTrue(all(m.asset.name.endswith("-player.webp") for m in obelisk))
        self.assertTrue(any("克拉格爪藏身之地" in m.title for m in obelisk))

    def test_custom_book_and_missing_assets(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            books = root/"adventures"
            books.mkdir()
            (books/"海岛.md").write_text(
                "![海岛区域图](img/adventure/Island/map.webp)![未标记版本](img/adventure/Island/map-player.webp)\n"
                "![水井地图](img/adventure/Island/well-map-player.webp)\n"
                "![徽章](img/adventure/Island/pin.webp)\n"
                "![恶意地图](img/adventure/Island/../other/map-player.webp)", encoding="utf8")
            with patch.object(maps.library,"BOOKS",root), patch.object(maps,"ROOT",root):
                book = next(iter(maps.adventure_registry.registry(root)))
                self.assertEqual(len(maps.catalog(book)),2)
                world = {"campaign_id":book,"location":"海岛营地"}
                result = atlas({},world)
                self.assertIn("img/adventure/Island/",result["missing_hint"])
                self.assertIsNone(result["world_map"]["url"])
                self.assertEqual(result["unlocked_locals"],[])
                image = root/"img/adventure/Island/map-player.webp"
                image.parent.mkdir(parents=True)
                image.touch()
                self.assertTrue(atlas({},world)["world_map"]["url"])

    def test_road_and_public_visits(self):
        place = "无冬城 · 货车旁 · 往凡达林 24里处"
        state = {"road_journey":{"at":place,"miles":12}}
        world = {"location":place,"memories":[{"kind":"secret","text":"克拉摩堡、回声洞"}]}
        messages = [{"role":"assistant","scene_place":"克拉摩堡","withheld":True},
                    {"role":"assistant","scene_place":"回声洞","scene_relay":True},
                    {"role":"user","text":"去克拉摩堡！"}]
        result = atlas(state,world,messages)
        pin = result["world_map"]["pin"]
        self.assertAlmostEqual(pin["x"],190/694)
        self.assertIn("12 里",pin["detail"])
        self.assertIsNone(result["local_map"])
        self.assertNotIn("克拉摩堡",json.dumps(result,ensure_ascii=False))
        self.assertNotIn("回声洞",json.dumps(result,ensure_ascii=False))
        bend = "三猪小径 · 弯道"
        arrival = atlas({"road_journey":{"at":bend,"miles":60}},{"location":bend})
        self.assertNotIn("地精",json.dumps(arrival,ensure_ascii=False))
        messages.append({"role":"assistant","scene_place":"克拉摩窝点 · 洞口"})
        for place in ("凡达林","巴森补给店","石丘旅馆","狮盾商行","沉睡巨人"):
            result=atlas(state,{"location":place},messages)
            self.assertEqual(result["local_map"]["title"],"凡达林")
            self.assertEqual(result["default_tab"],"local")
            self.assertEqual({m["title"] for m in result["unlocked_locals"]},{"凡达林","克拉摩窝点"})
        self.assertEqual(atlas({},{"location":"红标帮地窖"})["local_map"]["title"],"红标帮窝点")
        camp = atlas({"road_journey":{"at":"无冬城 · 货车旁 · 往凡达林 24里处","miles":24.0}},
                     {"location":"三猪小径 · 货车旁"})
        self.assertEqual(camp["world_map"]["pin"]["label"],"三猪小径 · 货车旁")
        self.assertAlmostEqual(camp["world_map"]["pin"]["x"],245/694)
        self.assertIn("24 里",camp["world_map"]["pin"]["detail"])
        self.assertEqual(atlas({},{"location":"三猪小径 · 货车旁"})["world_map"]["pin"]["label"],"三猪小径 · 货车旁")

    def test_read_only_image_route(self):
        client=TestClient(app,base_url="http://localhost")
        self.addCleanup(client.close)
        m=maps.catalog("lost_mine")[0]
        response=client.get(f"/api/maps/lost_mine/{m.id}")
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers["content-type"],"image/webp")
        self.assertEqual(response.content,m.file().read_bytes())
        for url in ("lost_mine/nothing","lost_mine/The%20Sword%20Coast.webp",
                    "lost_mine/..%2Fsecret.webp","unregistered/"+m.id):
            self.assertEqual(client.get("/api/maps/"+url).status_code,404)
