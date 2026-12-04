"""Engine Remotion (src/render/web.py): dịch spec -> props.

    python -m unittest tests.test_web -v
"""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.audio import music
from src.render import web

VN = {"label": "Việt Nam", "xs": [1960, 1990, 2010, 2024], "ys": [0.0, 0.0, 128.0, 128.0]}
KR = {"label": "Hàn Quốc", "xs": [1960, 1990, 2010, 2024], "ys": [0.0, 0.18, 104.0, 173.0]}


def _spec():
    chart = {"title": "Thuê bao di động trên 100 dân", "unit": "thuê bao", "decimals": 2,
             "xs": [1960, 1990, 2010, 2024], "series": [dict(VN), dict(KR)], "source": "World Bank"}
    return [
        {"template": "intro", "seconds": 1.2, "params": {}},
        {"template": "statement", "seconds": 3.0, "voice": "Chiếc điện thoại trong tay bạn.",
         "params": {"text": "Điện thoại trong tay bạn", "style": 0, "n": 1}},
        {"template": "versus", "seconds": 4.0, "voice": "Năm 2024 Việt Nam 128, Hàn Quốc 173.",
         "params": {"title": "Thuê bao năm 2024", "left": {"label": "Việt Nam", "value": 128},
                    "right": {"label": "Hàn Quốc", "value": 173}, "suffix": "thuê bao"}},
        {"template": "line_chart", "seconds": 4.0, "voice": "Đến 2024 Việt Nam đạt 128 thuê bao.",
         "params": chart},
        {"template": "big_number", "seconds": 3.0, "voice": "Khoảng cách chỉ là 6 năm.",
         "params": {"title": "Khoảng cách thời gian", "value": 6, "suffix": "năm"}},
        {"template": "map", "seconds": 5.0, "voice": "Cả châu Á.",
         "params": {"title": "Bản đồ", "unit": "thuê bao", "region": "asia", "year": 2024, "items": [
             {"label": "Việt Nam", "value": 128}, {"label": "Hàn Quốc", "value": 173},
             {"label": "Nhật Bản", "value": 170}]}},
        # line_chart thứ hai khác số liệu biểu đồ chính -> biểu đồ riêng chỉ trong cảnh này
        {"template": "line_chart", "seconds": 3.0, "voice": "Năm 2010 đạt 2,5.",
         "params": {"title": "Khác", "xs": [2000, 2010], "ys": [1.0, 2.5], "decimals": 1}},
        # số liệu hỏng (xs, ys lệch độ dài) -> dựng Manim lồng vào
        {"template": "line_chart", "seconds": 3.0, "voice": "Hỏng.",
         "params": {"title": "Hỏng", "xs": [2000, 2010, 2020], "ys": [1.0]}},
    ]


def _timed(spec):
    """Mốc giả: mỗi cảnh chia đều thời lượng cho các từ của nó."""
    out, t = [], 0.0
    for sc in spec:
        words = str(sc.get("voice") or "").split()
        for w in words:
            d = float(sc["seconds"]) / len(words)
            out.append((w, round(t, 3), round(t + d * 0.9, 3)))
            t += d
        if not words:
            t += float(sc["seconds"])
    return out


class TestNodeEnv(unittest.TestCase):
    """Node riêng của dự án (REMOTION_NODE_DIR) đứng đầu PATH; không có thì giữ Node hệ thống."""

    def test_project_node_goes_first_on_path(self):
        import os
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"REMOTION_NODE_DIR": d}):
            _, env = web.node_env()
            self.assertTrue(env["PATH"].startswith(d + os.pathsep))

    def test_missing_or_unset_dir_keeps_the_system_node(self):
        import os
        for value in ("/khong/co/thu/muc/nay", ""):
            with mock.patch.dict(os.environ, {"REMOTION_NODE_DIR": value}):
                _, env = web.node_env()
                self.assertEqual(env["PATH"], os.environ["PATH"])


class TestHelpers(unittest.TestCase):
    def test_pick_icon(self):
        self.assertEqual(web.pick_icon("Thuê bao di động tăng mạnh"), "smartphone")
        self.assertEqual(web.pick_icon("Điện mặt trời bùng nổ"), "sun")      # cụm cụ thể thắng "điện"
        self.assertEqual(web.pick_icon("Ứng dụng AI trong y tế"), "bot")      # AI viết hoa
        self.assertNotEqual(web.pick_icon("ai cũng có một chiếc"), "bot")     # "ai" là đại từ
        self.assertIsNone(web.pick_icon("Một câu không có từ khoá nào"))

    def test_clean_label_and_flags(self):
        self.assertEqual(web._clean_label("Việt Nam (2024)"), ("Việt Nam", 2024))
        self.assertEqual(web._clean_label(" Hàn  Quốc "), ("Hàn Quốc", None))
        self.assertEqual(web.flag_of("Việt Nam"), "vn")
        self.assertEqual(web.flag_of("Hàn Quốc (2018)"), "kr")
        self.assertIsNone(web.flag_of("Đài Loan (Trung Quốc)"))              # góc nhìn Việt Nam
        self.assertIsNone(web.flag_of("không phải nước nào"))

    def test_match_points_only_when_unique(self):
        world = web.build_world(_spec(), web.brand()["colors"])
        vn, kr = 0, 1
        self.assertEqual(web._match_points(world, "Việt Nam", 128, 0, set()), [])   # 2010 và 2024 đều 128
        self.assertEqual(web._match_points(world, "Việt Nam", 128, 0, {2024}), [(vn, 2024)])
        self.assertEqual(web._match_points(world, "Việt Nam (2010)", 128, 0, set()), [(vn, 2010)])
        self.assertEqual(web._match_points(world, "Hàn Quốc", 173, 0, set()), [(kr, 2024)])
        self.assertEqual(web._match_points(world, "Hàn Quốc", 999, 0, set()), [])
        self.assertEqual(web._match_points(world, "Hàn Quốc", 0.18, 2, set()), [(kr, 1990)])

    def test_mix_filter_with_sfx_has_three_inputs(self):
        f = music.mix_filter(60.0, -20.0, sfx=True)
        self.assertIn("[0:a]", f)
        self.assertIn("amix=inputs=3", f)
        self.assertTrue(f.endswith("[aout]"))
        self.assertIn("amix=inputs=2", music.mix_filter(60.0, -20.0))

    def test_words_from_ass_roundtrip(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            ass = tmp / "s.ass"
            ass.write_text(
                "[Events]\n"
                "Dialogue: 0,0:00:01.00,0:00:01.40,Word,,0,0,0,,{\\c&H0003B7FF&}Vì{\\c&H00D8EBF0&} sao\n"
                "Dialogue: 0,0:00:01.40,0:00:01.80,Word,,0,0,0,,Vì {\\c&H0003B7FF&}sao{\\c&H00D8EBF0&}\n"
                "Dialogue: 0,0:00:02.00,0:00:02.30,Word,,0,0,0,,{\\c&H0003B7FF&}128{\\c&H00D8EBF0&}\n",
                encoding="utf-8")
            w = web.words_from_ass(ass)
            self.assertEqual([x["w"] for x in w], ["Vì", "sao", "128"])
            self.assertEqual([x["c"] for x in w], [0, 0, 1])
            self.assertEqual(web.find_word(w, "128"), 2.0)
        finally:
            shutil.rmtree(tmp)


class TestBuildStory(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        p = mock.patch.object(web, "CLIPS", self.tmp / "clips")
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_maps_every_template(self):
        clip = self.tmp / "manim.mp4"
        clip.write_bytes(b"x")
        calls = []
        spec = _spec()
        props = web.build_story(spec, _timed(spec), "t1", render_clip=lambda sc, i: calls.append(i) or clip)
        st = props["scenes"]
        self.assertEqual([s["kind"] for s in st],
                         ["intro", "statement", "versus", "line_chart", "big_number", "map", "line_solo", "clip"])
        self.assertEqual(calls, [7])                       # chỉ cảnh số liệu hỏng dựng bằng Manim
        self.assertTrue((self.tmp / "clips" / "t1" / "scene_07.mp4").exists())
        self.assertEqual(set(st[7]), {"start", "end", "source", "kind", "src"})
        solo = st[6]
        self.assertEqual(solo["world"]["series"][0]["ys"], [1.0, 2.5])
        self.assertEqual(solo["chart"]["callout"]["value"], "2,5")      # lời đọc nói "2,5"
        self.assertIn(2.5, spec[6]["shown"])
        self.assertEqual(st[1]["icon"], "smartphone")
        # so găng 2024 nằm trên biểu đồ chính: 2 điểm số liệu thật, vẽ tới 2024
        self.assertEqual(st[2]["chart"], {"mode": "panel", "drawTo": 2024,
                                          "focus": [{"s": 0, "x": 2024}, {"s": 1, "x": 2024}]})
        self.assertEqual((st[2]["left"]["flag"], st[2]["right"]["flag"]), ("vn", "kr"))
        # line_chart: lời đọc nói "128" -> chú thích lớn đúng mốc của từ đó
        co = st[3]["chart"]["callout"]
        self.assertEqual((co["value"], co["s"]), ("128", 0))
        self.assertTrue(st[3]["start"] <= co["at"] < st[3]["end"])
        # "6 năm" không cùng chủ đề với biểu đồ -> không bị gắn nhầm vào điểm nào
        self.assertNotIn("chart", st[4])
        self.assertEqual(props["world"]["reference"]["y"], 100)
        # Kiểm định biết những số biểu đồ có thể hiện
        self.assertIn(173.0, spec[2]["shown"])
        self.assertIn(2010, spec[2]["shown"])
        # thời gian liền mạch
        self.assertTrue(all(a["end"] == b["start"] for a, b in zip(st, st[1:])))
        self.assertAlmostEqual(props["duration"], sum(sc["seconds"] for sc in spec), places=3)
        self.assertTrue(props["sfx"])

    def _world_map(self):
        items = [{"label": "Việt Nam", "value": 1.9, "code": "VNM"}, {"label": "Hàn Quốc", "value": 0.75, "code": "KOR"},
                 {"label": "Chad", "value": 6.03, "code": "TCD"}, {"label": "Đức", "value": 1.4, "code": "DEU"}]
        from src.render.web_map import map_props
        return map_props({"title": "Sinh", "unit": "con", "region": "world", "year": 2024, "decimals": 2,
                          "items": items}, web.brand()["colors"])

    def test_maps_always_show_vietnams_archipelagos(self):
        # Bản đồ có Việt Nam mà thiếu Hoàng Sa, Trường Sa là sai luật Việt Nam — đừng xoá test này
        from src.render.geo import VN_ISLANDS
        from src.render.web_map import map_props
        colors = web.brand()["colors"]
        spots = sum(len(s) for _, s, _, _ in VN_ISLANDS)
        asia = map_props({"title": "x", "region": "asia", "items": [
            {"label": "Việt Nam", "value": 5066}, {"label": "Hàn Quốc", "value": 36227},
            {"label": "Ấn Độ", "value": 2702.5}]}, colors)
        world = self._world_map()
        for m in (asia, world):
            self.assertEqual(len(m["islands"]), spots)
            vn = next(f for f in m["fills"] if f["code"] == "VNM")
            self.assertEqual(m["islandColor"], vn["color"])            # cùng màu Việt Nam
            for x, y in m["islands"]:
                self.assertTrue(0 <= x <= 1080 and 0 <= y <= 1920)
        self.assertEqual({l["text"] for l in asia["islandLabels"]}, {"Hoàng Sa", "Trường Sa"})
        # bản đồ thế giới quá nhỏ để ghi tên -> tên nằm trong ô phóng to, không tràn mép ô
        inset = world["inset"]
        self.assertEqual({l["text"] for l in inset["labels"]}, {"Hoàng Sa", "Trường Sa"})
        (x0, y0), (x1, y1) = inset["frame"]
        for x, y in inset["islands"]:
            self.assertTrue(x0 <= x <= x1 and y0 <= y <= y1)
        for l in inset["labels"]:
            self.assertTrue(x0 <= l["x"] <= x1 and y0 <= l["y"] <= y1)

    def test_bottom_right_stays_clear_of_shorts_buttons(self):
        # 05/12/2026: soát khung thật có mặt nạ giao diện Shorts — tên Hoàng Sa / Trường Sa trong ô phóng to và thang màu
        # 17 시도 từng nằm dưới nút Thích / Bình luận (dải ~175 px bên phải, từ y ~1000)
        from src.render.web_map import KR_LEGEND, SAFE_X_MAX, WORLD_PANEL_W, _label_width
        world = self._world_map()
        (x0, y0), (x1, y1) = world["inset"]["frame"]
        self.assertLessEqual(x1, SAFE_X_MAX)
        self.assertGreater(x0, 60 + WORLD_PANEL_W)                      # không đè bảng số bên trái
        self.assertEqual(world["panelWidth"], WORLD_PANEL_W)
        for l in world["inset"]["labels"]:
            right = l["x"] + (_label_width(l["text"], l["size"]) if l["anchor"] == "start" else 0)
            self.assertLessEqual(right, SAFE_X_MAX, l["text"])
        for x, _ in world["inset"]["islands"]:
            self.assertLessEqual(x, SAFE_X_MAX)
        # thang màu (MapRace.tsx: chữ 29 px ~0,6 em, khe 12 px) với hai số kiểu "2.3" / "98.6"
        legend_right = KR_LEGEND["left"] + 10 * KR_LEGEND["stop"] + 2 * 12 + 0.6 * 29 * len("2.3" + "98.6")
        self.assertLessEqual(legend_right, SAFE_X_MAX)

    def test_world_map_ranks_and_names(self):
        panel = {r["label"]: r["pos"] for r in self._world_map()["panel"]}
        self.assertEqual(panel["Việt Nam"], "cao thứ 2/4")
        self.assertEqual(panel["Hàn Quốc"], "thấp thứ 1/4")          # nửa dưới -> đếm từ dưới
        self.assertIn("Cao nhất: Chad", panel)

    def test_bar_race_shows_real_values_of_each_year(self):
        from src.render.web_map import race_props
        r = race_props({"title": "Đua", "years": [2000, 2010, 2020], "decimals": 1, "items": [
            {"label": "Việt Nam", "values": [402.5, 1300.0, 3586.0]},
            {"label": "Philippines", "values": [1050.0, 2200.0, 3400.0]},
            {"label": "Thái Lan", "values": [2007.0, 5000.0, 7001.3]}]},
            web.brand()["colors"], web.flag_of)
        vn = r["items"][0]
        self.assertEqual(vn["shown"], ["402,5", "1.300", "3.586"])          # đúng số bảng, kiểu Việt Nam
        self.assertTrue(vn["strong"])
        self.assertEqual(vn["flag"], "vn")
        self.assertFalse(r["items"][2]["strong"])
        # Việt Nam vượt Philippines ở chặng 1 (2010->2020) -> chặng 1 dài hơn chặng 0 để mắt kịp nhìn
        self.assertEqual(len(r["overtakes"]), 1)
        self.assertEqual(r["overtakes"][0]["leg"], 1)
        self.assertLess(r["legEnds"][0], 0.5)
        self.assertEqual(r["legEnds"][-1], 1.0)
        race_sc = {"template": "bar_race", "seconds": 6.0, "voice": "Việt Nam bứt lên vượt Philippines.",
                   "params": {"title": "Đua", "years": [2000, 2010, 2020], "items": [
                       {"label": "Việt Nam", "values": [402.5, 1300.0, 3586.0]},
                       {"label": "Philippines", "values": [1050.0, 2200.0, 3400.0]},
                       {"label": "Thái Lan", "values": [2007.0, 5000.0, 7001.3]}]}}
        props = web.build_story([race_sc], _timed([race_sc]), "t_race")
        self.assertIn("pop", [x["name"] for x in props["sfx"]])
        # Huy hiệu thứ hạng 1..N trên BarRace phải được ghi vào `shown` để Kiểm định không báo nhầm là số lạ
        self.assertTrue({1, 2, 3} <= set(race_sc["shown"]))

    def test_ranking_scenes_alternate_layouts(self):
        bars = {"template": "bar_chart", "seconds": 3, "voice": "Xếp hạng.",
                "params": {"title": "Hạng", "items": [{"label": "Việt Nam", "value": 3}, {"label": "Lào", "value": 1}]}}
        spec = [{"template": "intro", "seconds": 1.2, "params": {}}] + [dict(bars) for _ in range(3)]
        st = web.build_story(spec, _timed(spec), "t4")["scenes"]
        self.assertEqual([s["style"] for s in st[1:]], [0, 1, 0])

    def test_caption_size_of_the_style_experiment_reaches_remotion(self):
        bars = {"template": "bar_chart", "seconds": 3, "voice": "Xếp hạng.",
                "params": {"title": "Hạng", "items": [{"label": "Việt Nam", "value": 3}, {"label": "Lào", "value": 1}]}}
        self.assertNotIn("captionSize", web.build_story([dict(bars)], _timed([bars]), "t6"))   # mặc định 80
        self.assertEqual(web.build_story([dict(bars)], _timed([bars]), "t7", caption_size=88.0)["captionSize"], 88)

    def test_first_voiced_scene_is_the_hook_and_text_scenes_keep_the_chart(self):
        # 19/11/2026: không còn thẻ intro -> cảnh có lời đầu tiên là cảnh mở đầu; cảnh chữ SAU khi biểu
        # đồ chính đã vẽ thì giữ biểu đồ ở nửa dưới thay vì nền trống
        chart = _spec()[3]
        say = lambda v: {"template": "statement", "seconds": 3.0, "voice": v, "params": {"text": v}}
        spec = [say("Câu mở đầu có 128 thuê bao."), say("Câu chữ trước biểu đồ."), dict(chart),
                say("Câu chữ sau biểu đồ.")]
        st = web.build_story(spec, _timed(spec), "t5")["scenes"]
        self.assertEqual([bool(s.get("hook")) for s in st], [True, False, False, False])
        self.assertNotIn("chart", st[1])                       # chưa vẽ gì: không có nền biểu đồ
        self.assertEqual(st[3]["chart"]["mode"], "panel")
        self.assertTrue(st[3]["compact"])
        old = _spec()[:3]                                       # spec đời cũ còn intro: hook là cảnh sau intro
        st = web.build_story(old, _timed(old), "t6")["scenes"]
        self.assertEqual([bool(s.get("hook")) for s in st], [False, True, False])

    def test_theme_palettes_focus_origin_and_article_orbit_diagram(self):
        # 1. Bảng sắc độ nền đổi theo chủ đề để lưới video không trùng 1 màu nền cố định
        climate = [{"template": "statement", "seconds": 3, "voice": "Khí thải CO2 và điện mặt trời làm đổi khí hậu.",
                    "params": {"text": "Khí thải CO2 và điện mặt trời"}}]
        aging = [{"template": "statement", "seconds": 3, "voice": "Tỷ suất sinh giảm và dân số 65 tuổi tăng nhanh.",
                  "params": {"text": "Dân số già hoá"}}]
        self.assertEqual(web.palette_for(_spec()), "default")
        self.assertEqual(web.palette_for(climate), "nature")
        self.assertEqual(web.palette_for(aging), "demography")
        self.assertNotEqual(web.brand_props(climate)["background"], web.brand_props(aging)["background"])
        # 2. Bản đồ có tâm phóng focusOrigin về nước tâm điểm
        m = self._world_map()
        self.assertIn("focusOrigin", m)
        self.assertTrue(180 <= m["focusOrigin"][0] <= 900 and 480 <= m["focusOrigin"][1] <= 920)
        # 3. Video bài báo có câu nêu ≥ 3 khái niệm cụ thể -> thành sơ đồ động orbit (thay vì cảnh chữ đơn điệu)
        art = [{"template": "statement", "seconds": 4.0,
                "voice": "AI kết nối bệnh viện, trường học và giao thông bằng điện mặt trời.",
                "params": {"text": "Hệ thống mới trong thành phố"}}]
        self.assertTrue(web.has_picture(art))
        props = web.build_story(art, _timed(art), "t_orbit")
        sc = props["scenes"][0]
        self.assertEqual(sc["kind"], "orbit")
        self.assertGreaterEqual(len(sc["items"]), 3)
        self.assertTrue(all(sc["start"] <= it["at"] < sc["end"] for it in sc["items"]))

    def test_unsupported_without_clip_renderer_raises(self):
        spec = _spec()
        with self.assertRaises(ValueError):
            web.build_story(spec, _timed(spec), "t2", render_clip=None)

    def test_share_isotype_only_for_population_shares(self):
        spec = [{"template": "intro", "seconds": 1.2, "params": {}},
                {"template": "big_number", "seconds": 3, "voice": "38,8% dân số sống ở thành thị.",
                 "params": {"title": "Tỷ lệ dân số thành thị", "value": 38.8, "suffix": "%", "decimals": 1}},
                {"template": "big_number", "seconds": 3, "voice": "GDP tăng 16,2%.",
                 "params": {"title": "Tăng trưởng GDP", "value": 16.2, "suffix": "%", "decimals": 1}}]
        st = web.build_story(spec, _timed(spec), "t3")["scenes"]
        self.assertEqual(st[1]["isotype"], {"mode": "share", "count": 39, "noun": "người"})
        self.assertNotIn("isotype", st[2])                 # % tăng trưởng không phải "x/100 người"
        self.assertEqual((st[1]["dec"], st[1]["value"]), (1, 38.8))


if __name__ == "__main__":
    unittest.main()
