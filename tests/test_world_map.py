"""Test bản đồ thế giới: file ranh giới, phép chiếu, công cụ dựng, ý tưởng "Việt Nam đứng thứ
mấy thế giới" từ World Bank, và đường đi của số liệu từ tóm tắt tới cảnh bản đồ. Không gọi mạng.

    python -m unittest discover -s tests -v
"""
import importlib.util
import logging
import unittest
from unittest import mock

from src import crew, produce, qc
from src.render import geo
from src.sources import datatable
from src.sources import worldbank as wb

from tests.test_map import ROOT, CFG

LE = {"code": "SP.DYN.LE00.IN", "name": "Tuổi thọ trung bình", "unit": "tuổi"}


def load_world_tool():
    spec = importlib.util.spec_from_file_location("build_world_map", ROOT / "tools" / "build_world_map.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_world(n: int = 120) -> tuple:
    """Bảng giả n nước: Việt Nam giữa bảng, Hàn Quốc gần đầu, kèm tên tiếng Việt."""
    names = {f"C{i:03d}": f"Nước số {i}" for i in range(n - 2)}
    names.update({"VNM": "Việt Nam", "KOR": "Hàn Quốc", "SGP": "Singapore", "THA": "Thái Lan",
                  "LAO": "Lào", "KHM": "Campuchia", "PHL": "Philippines"})
    table = {c: 50.0 + (i % 30) for i, c in enumerate(sorted(names))}     # tối đa 79 < Hàn Quốc
    table.update({"VNM": 74.7, "KOR": 83.6, "SGP": 83.3, "THA": 76.4, "LAO": 69.0,
                  "KHM": 70.8, "PHL": 69.8})
    return table, names


class WorldFileTest(unittest.TestCase):
    def test_world_file_has_the_countries_with_vietnamese_names(self):
        w = geo.load_map("world")
        self.assertEqual(w["projection"], "equal_earth")
        self.assertIn("Natural Earth", w["source"])                          # ghi rõ nguồn/giấy phép
        c = w["countries"]
        self.assertGreater(len(c), 200)
        for code, name in (("VNM", "Việt Nam"), ("KOR", "Hàn Quốc"), ("USA", "Mỹ"), ("NOR", "Na Uy"),
                           ("SGP", "Singapore"), ("TWN", "Đài Loan (Trung Quốc)"),
                           ("AUS", "Úc")):      # ca thật 18/11: từng mang tên "Quần đảo Ashmore và Cartier"
            self.assertEqual(c[code]["name"], name)
        self.assertNotIn("ATA", c)                                           # bỏ châu Nam Cực

    def test_borders_follow_vietnams_point_of_view(self):
        # Việt Nam không công nhận Kosovo, Somaliland, Bắc Síp -> nằm trong nước chủ quyền
        c = geo.load_map("world")["countries"]
        for code in ("KOS", "SOL", "CYN", "KAS"):
            self.assertNotIn(code, c)
        self.assertTrue(any(18 < lon < 22 and 42 < lat < 43.5 for r in c["SRB"]["rings"] for lon, lat in r))

    def test_every_name_leads_back_to_its_own_code(self):
        # bảng số trong tóm tắt ghi TÊN; bản đồ tô theo MÃ -> tên nào cũng phải tra ngược đúng
        for code, country in geo.load_map("world")["countries"].items():
            self.assertEqual(geo.code_of(country["name"]), code, country["name"])

    def test_no_country_is_painted_over_the_two_vietnamese_archipelagos(self):
        for code, country in geo.load_map("world")["countries"].items():
            for ring in country["rings"]:
                self.assertFalse(any(111.1 <= lon <= 112.8 and 15.7 <= lat <= 17.1 for lon, lat in ring), code)
                self.assertFalse(any(111.4 <= lon <= 116.0 and 7.6 <= lat <= 11.5 for lon, lat in ring), code)

    def test_zoom_box_shows_both_archipelagos_and_their_names(self):
        # bản đồ thế giới quá nhỏ để đọc tên hai quần đảo -> ô phóng to phải chứa trọn chúng
        lon0, lat0, lon1, lat1 = geo.INSET_BBOX
        for name, spots, (lab_lon, lab_lat), _ in geo.VN_ISLANDS:
            self.assertTrue(all(lon0 < lon < lon1 and lat0 < lat < lat1 for lon, lat in spots), name)
            self.assertTrue(lon0 < lab_lon < lon1 and lat0 < lab_lat < lat1, name)
        box = geo.country_box("VNM")
        self.assertTrue(lon0 < box[0] and box[2] < lon1 and lat0 < box[1] and box[3] < lat1)

    def test_region_is_asia_only_when_every_country_is_in_asia(self):
        self.assertEqual(geo.region_for(["VNM", "KOR", "JPN"]), "asia")
        self.assertEqual(geo.region_for(["VNM", "KOR", "DEU"]), "world")


class ProjectionTest(unittest.TestCase):
    def test_equal_earth_keeps_the_centre_and_is_symmetric(self):
        self.assertEqual(geo.equal_earth(0, 0), (0.0, 0.0))
        x, y = geo.equal_earth(100, 30)
        self.assertEqual(geo.equal_earth(-100, -30), (-x, -y))
        self.assertAlmostEqual(geo.equal_earth(180, 0)[0], 2.7064, places=3)  # giá trị chuẩn

    def test_world_projection_fits_the_box_north_up_east_right(self):
        w, h = geo.projected_size(8.6, 4.6, "world")
        self.assertAlmostEqual(w, 8.6, places=6)
        self.assertLessEqual(h, 4.6)
        to_xy = geo.projector(8.6, 4.6, (0.0, 1.85), "world")
        hanoi, seoul, paris = to_xy(105.8, 21.0), to_xy(127.0, 37.6), to_xy(2.35, 48.9)
        self.assertGreater(seoul[0], hanoi[0]); self.assertGreater(seoul[1], hanoi[1])
        self.assertLess(paris[0], hanoi[0])
        self.assertAlmostEqual(to_xy(0, 13)[0], 0.0, places=9)


class WorldToolTest(unittest.TestCase):
    def feature(self, adm, vn=None, iso=None, eh=None, ring=None, name_vi=None):
        ring = ring or [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
        return {"properties": {"ADM0_A3": adm, "ADM0_A3_VN": vn or adm, "ISO_A3": iso or adm,
                               "ISO_A3_EH": eh or iso or adm, "NAME_VI": name_vi or adm, "NAME": adm},
                "geometry": {"type": "Polygon", "coordinates": [ring]}}

    def test_merges_by_vietnam_view_uses_iso_codes_and_keeps_tiny_countries(self):
        tool = load_world_tool()
        tiny = [[103.8, 1.25], [104.0, 1.25], [104.0, 1.45], [103.8, 1.45], [103.8, 1.25]]
        out = tool.build({"features": [
            self.feature("SRB", ring=[[19, 42], [23, 42], [23, 46], [19, 46], [19, 42]], name_vi="Serbia"),
            self.feature("KOS", vn="SRB", iso="-99", eh="-99",
                         ring=[[20, 42], [21, 42], [21, 43], [20, 43], [20, 42]], name_vi="Kosovo"),
            self.feature("NOR", iso="-99", eh="NOR", name_vi="Na Uy"),
            self.feature("SDS", iso="SSD", name_vi="Nam Sudan"),
            self.feature("ATA", ring=[[0, -89], [10, -89], [10, -70], [0, -70], [0, -89]]),
            self.feature("SGP", ring=tiny, name_vi="Singapore"),
            self.feature("USA", name_vi="Hoa Kỳ")]})
        c = out["countries"]
        self.assertEqual(sorted(c), ["NOR", "SGP", "SRB", "SSD", "USA"])
        self.assertEqual(len(c["SRB"]["rings"]), 2)                          # Kosovo nằm trong Serbia
        self.assertEqual(c["USA"]["name"], "Mỹ")                             # tên quen thuộc thay "Hoa Kỳ"
        self.assertIn("Hoa Kỳ", c["USA"]["aliases"])
        self.assertTrue(c["SGP"]["rings"])                                   # nước nhỏ không biến mất

    def test_dependency_sharing_the_iso_code_does_not_take_the_countrys_name(self):
        # Natural Earth: quần đảo Ashmore và Cartier có ADM0_A3 riêng (ATC) nhưng mã ISO là AUS.
        # Nó đứng SAU Úc trong file gốc -> từng ghi đè tên Úc. Đảo thứ tự cũng phải ra "Úc".
        tool = load_world_tool()
        isles = self.feature("ATC", iso="AUS", ring=[[123, -12.5], [123.5, -12.5], [123.5, -12], [123, -12],
                                                     [123, -12.5]], name_vi="Quần đảo Ashmore và Cartier")
        aus = self.feature("AUS", ring=[[113, -39], [153, -39], [153, -11], [113, -11], [113, -39]], name_vi="Úc")
        for feats in ([aus, isles], [isles, aus]):
            c = tool.build({"features": feats})["countries"]
            self.assertEqual(list(c), ["AUS"])
            self.assertEqual(c["AUS"]["name"], "Úc")


class WorldTableFormatTest(unittest.TestCase):
    def test_ranks_go_from_high_to_low_and_ties_share_a_place(self):
        self.assertEqual(datatable.ranks_desc({"a": 5, "b": 9, "c": 5, "d": 1}),
                         {"b": 1, "a": 2, "c": 2, "d": 4})

    def test_world_table_line_reads_back(self):
        named = {"Hồng Kông (Trung Quốc)": 85.44, "Việt Nam": 74.7, "Nam Sudan": -1.234, "Mỹ": 85321.4}
        line = datatable.world_table_line(2024, named)
        got = datatable.parse_world_table("Chỉ số: X.\n" + line)
        self.assertEqual(got["year"], 2024)
        self.assertEqual({i["label"]: i["value"] for i in got["items"]},
                         {"Hồng Kông (Trung Quốc)": 85.4, "Việt Nam": 74.7, "Nam Sudan": -1.23, "Mỹ": 85321})
        self.assertIsNone(datatable.parse_world_table("không có bảng"))


class BuildWorldItemTest(unittest.TestCase):
    def test_idea_tells_where_vietnam_stands_and_carries_the_full_table(self):
        table, names = fake_world()
        history = {"VNM": [(1990, 70.0), (1995, 71.0), (2024, 74.7)],
                   "KOR": [(1990, 72.0), (1997, 74.9), (2024, 83.6)]}
        item = wb.build_world_item(LE, 2024, table, names, ["VNM", "KOR"], history)
        rank = datatable.ranks_desc(table)
        s = item["summary"]
        self.assertIn(f"Việt Nam thứ {rank['VNM']}/{len(table)}", item["title"])
        self.assertIn(f"Việt Nam: 74,7 tuổi — cao thứ {rank['VNM']} trên {len(table)} nước", s)
        self.assertIn("1. Hàn Quốc — 83,6 tuổi", s)
        self.assertIn("Trong 6 nước Đông Nam Á có số liệu, Việt Nam đứng thứ 3; cao nhất là Singapore", s)
        self.assertIn("Hàn Quốc hơn Việt Nam 8,9 tuổi", s)                  # chênh ít: "hơn", không "gấp 1,12 lần"
        self.assertIn("Việt Nam năm 2024 (74,7 tuổi) tương đương Hàn Quốc năm 1997 (74,9 tuổi)"
                      " — cách nhau 27 năm", s)
        self.assertEqual([x["label"] for x in datatable.parse_series(s)], ["Việt Nam", "Hàn Quốc"])
        world = datatable.parse_world_table(s)
        self.assertEqual(len(world["items"]), len(table))
        self.assertTrue(item["url"].endswith("year=2024"))

    def test_bottom_half_is_told_from_the_bottom(self):
        # Ca thật 12/11 (tỷ suất sinh): "Hàn Quốc cao thứ 213 trên 214 (cao hơn 0%...)"
        table, names = fake_world()
        table["KOR"] = 0.75
        s = wb.build_world_item(LE, 2024, table, names, ["VNM", "KOR"], {})["summary"]
        self.assertIn(f"Hàn Quốc: 0,75 tuổi — thấp thứ 1 trên {len(table)} nước và vùng lãnh thổ"
                      f" (tức cao thứ {len(table)})", s)
        self.assertNotIn("cao hơn 0%", s)

    def test_gaps_between_two_percentages_are_percentage_points(self):
        table, names = fake_world()
        table.update({"VNM": 20.0, "KOR": 25.5})
        item = wb.build_world_item({"code": "X", "name": "Tỷ lệ", "unit": "%"}, 2024, table, names,
                                   ["VNM", "KOR"], {})
        self.assertIn("Hàn Quốc hơn Việt Nam 5,5 điểm phần trăm", item["summary"])

    def test_too_few_countries_or_no_vietnam_gives_no_idea(self):
        table, names = fake_world(50)
        self.assertIsNone(wb.build_world_item(LE, 2024, table, names, ["VNM", "KOR"], {}))
        table, names = fake_world()
        del table["VNM"]
        self.assertIsNone(wb.build_world_item(LE, 2024, table, names, ["VNM", "KOR"], {}))

    def test_year_is_the_latest_with_enough_countries_and_vietnam(self):
        by_year = {2022: {f"C{i}": 1 for i in range(200)} | {"VNM": 1},
                   2023: {f"C{i}": 1 for i in range(190)},                    # thiếu Việt Nam
                   2024: {f"C{i}": 1 for i in range(40)} | {"VNM": 1}}         # mới có 41 nước
        self.assertEqual(wb.pick_world_year(by_year), 2022)
        self.assertIsNone(wb.pick_world_year({}))

    def test_fetch_keeps_only_countries_on_the_map(self):
        rows = [{"countryiso3code": "VNM", "date": "2024", "value": 74.7},
                {"countryiso3code": "WLD", "date": "2024", "value": 73.3},     # "Thế giới": không phải nước
                {"countryiso3code": "KOR", "date": "2024", "value": None}]
        r = mock.Mock(status_code=200); r.json.return_value = [{"page": 1}, rows]
        with mock.patch.object(wb.requests, "get", return_value=r):
            self.assertEqual(wb.fetch_world_table("SP.DYN.LE00.IN", {"VNM", "KOR"}), {2024: {"VNM": 74.7}})

    def test_busy_server_gets_a_longer_wait_for_the_big_query(self):
        # Đo thật 12/11: truy vấn mọi nước treo rồi 502 vài phút trong lúc máy chủ tính, sau đó trả ngay
        rows = [{"countryiso3code": "VNM", "date": "2024", "value": 74.7}]
        ok = mock.Mock(status_code=200); ok.json.return_value = [{"page": 1}, rows]
        busy = mock.Mock(status_code=502)
        answers = [wb.requests.Timeout("treo"), busy, ok]

        def get(*a, **kw):
            x = answers.pop(0)
            if isinstance(x, Exception):
                raise x
            return x
        with mock.patch.object(wb.requests, "get", get), mock.patch.object(wb.time, "sleep") as nap:
            self.assertEqual(wb.fetch_world_table("X", {"VNM"}), {2024: {"VNM": 74.7}})
        self.assertEqual([c.args[0] for c in nap.call_args_list], [wb.WORLD_PAUSE, wb.WORLD_PAUSE])
        always_busy = mock.Mock(status_code=502)
        always_busy.raise_for_status.side_effect = wb.requests.HTTPError("502")
        with mock.patch.object(wb.requests, "get", return_value=always_busy), \
                mock.patch.object(wb.time, "sleep"), self.assertRaises(wb.requests.HTTPError):
            wb.fetch_world_table("X", {"VNM"})


class WorldSceneTest(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.WARNING); self.addCleanup(logging.disable, logging.NOTSET)

    def test_territories_keep_their_official_vietnamese_names_on_charts(self):
        # ca thật kịch bản #7: model rút "Hồng Kông (Trung Quốc)" thành "Hồng Kông"
        spec = produce.validate_spec([
            {"template": "bar_chart", "params": {"title": "Top", "items": [
                {"label": "Monaco", "value": 86.5}, {"label": "Hồng Kông", "value": 85.4},
                {"label": "Đài Loan", "value": 81.0}]}},
            {"template": "versus", "params": {"title": "So", "left": {"label": "Ma Cao", "value": 1},
                                              "right": {"label": "Việt Nam", "value": 2}}}], CFG)
        self.assertEqual([i["label"] for i in spec[1]["params"]["items"]],
                         ["Monaco", "Hồng Kông (Trung Quốc)", "Đài Loan (Trung Quốc)"])
        self.assertEqual(spec[2]["params"]["left"]["label"], "Ma Cao (Trung Quốc)")
        self.assertEqual(spec[2]["params"]["right"]["label"], "Việt Nam")

    def test_map_scene_is_filled_from_the_world_table_with_ranks(self):
        named = {"Việt Nam": 74.7, "Hàn Quốc": 83.6, "Nhật Bản": 84.7, "Đức": 81.0, "Chad": 55.2,
                 "Na Uy": 83.6}
        world = datatable.parse_world_table(datatable.world_table_line(2024, named))
        spec = [{"template": "map", "params": {"title": "Tuổi thọ", "items": [{"label": "Việt Nam", "value": 1}]}}]
        self.assertEqual(crew.fill_series_from_data(spec, [], world), 1)
        spec = produce.validate_spec(spec, CFG)
        p = spec[1]["params"]
        self.assertEqual((p["region"], p["year"], p["total"]), ("world", 2024, 6))
        ranks = {i["code"]: i["rank"] for i in p["items"]}
        self.assertEqual((ranks["JPN"], ranks["KOR"], ranks["NOR"], ranks["VNM"]), (1, 2, 2, 5))
        allowed = qc.param_digits(p)                                         # "cao thứ 5/6" không bị coi là sai số
        self.assertTrue({"5", "6", "2024", "747"} <= allowed)


class RichSceneTimeTest(unittest.TestCase):
    """Ca thật kịch bản #7: bản đồ thế giới chia câu mở đầu với cảnh chữ, chỉ được 2,3 giây."""
    Q = "Tuổi thọ của Việt Nam năm 2024 đạt bao nhiêu?"          # 10 từ ≈ 2,9 giây

    def test_short_map_is_reported_with_how_many_words_it_needs(self):
        spec = [{"template": "statement", "seconds": 3, "voice": self.Q},
                {"template": "map", "seconds": 4, "voice": self.Q},
                {"template": "big_number", "seconds": 3, "voice": "Việt Nam đạt 74,7 tuổi."}]
        got = crew.short_rich_scenes(spec, 3.4)
        self.assertEqual(len(got), 1)
        self.assertIn("cảnh 2 (map)", got[0]); self.assertIn("≥ 18 từ", got[0])
        long_voice = " ".join(["từ"] * 20)
        self.assertEqual(crew.short_rich_scenes([{"template": "map", "seconds": 4, "voice": long_voice}], 3.4), [])

    def test_statement_sharing_a_sentence_with_a_map_gives_way_and_no_words_are_lost(self):
        spec = [{"template": "intro"},
                {"template": "statement", "seconds": 3, "voice": self.Q},
                {"template": "map", "seconds": 4, "voice": self.Q},
                {"template": "statement", "seconds": 3, "voice": "Câu khác."},
                {"template": "big_number", "seconds": 3, "voice": "Câu ba."},
                {"template": "statement", "seconds": 3, "voice": "Câu ba."}]
        got = crew.make_room_for_rich(spec)
        self.assertEqual([s["template"] for s in got], ["intro", "map", "statement", "big_number", "statement"])
        self.assertEqual(got[1]["voice"], self.Q)


class VisualFirstTest(unittest.TestCase):
    """01/12/2026: mở bằng bản đồ / cuộc đua ~43% người xem không lướt qua (kênh Hàn), mở bằng chữ ~23%."""
    HOOK = "Hàn Quốc đứng thứ 23 trong 209 nước về tỷ lệ rừng."
    MAP = {"title": "Tỷ lệ rừng", "region": "world", "items": [{"label": "Hàn Quốc", "value": 64.1, "code": "KOR"}]}

    def test_hook_moves_onto_the_map_right_after_it_and_no_words_are_lost(self):
        spec = [{"template": "intro"},
                {"template": "statement", "seconds": 3, "voice": self.HOOK, "params": {"text": "Thứ 23"}},
                {"template": "map", "seconds": 5, "voice": "Câu hai.", "params": self.MAP},
                {"template": "big_number", "seconds": 3, "voice": "Câu ba.", "params": {"value": 64.1}}]
        got = crew.visual_first(spec)
        self.assertEqual([s["template"] for s in got], ["intro", "map", "big_number"])
        self.assertEqual(got[1]["voice"], f"{self.HOOK} Câu hai.")     # gộp: bản đồ không tô lại lần hai
        self.assertEqual(got[1]["seconds"], 8)
        self.assertEqual(spec[2]["voice"], "Câu hai.")                  # spec gốc không bị sửa

    def test_far_visual_is_copied_to_the_front_and_kept_in_place(self):
        spec = [{"template": "big_number", "seconds": 2, "voice": self.HOOK, "params": {"value": 23}},
                {"template": "statement", "seconds": 2, "voice": self.HOOK, "params": {"text": "Rừng"}},
                {"template": "percent", "seconds": 3, "voice": "Câu hai.", "params": {"value": 64.1}},
                {"template": "bar_race", "seconds": 6, "voice": "Câu ba dài.", "params": {"years": [1990, 2020]}}]
        got = crew.visual_first(spec)
        self.assertEqual([s["template"] for s in got], ["bar_race", "percent", "bar_race"])
        self.assertEqual((got[0]["voice"], got[0]["seconds"], got[0].get("lead")), (self.HOOK, 4.0, True))
        got[0]["params"]["years"].append(2030)
        self.assertEqual(got[2]["params"]["years"], [1990, 2020])        # bản sao riêng, không dính hình gốc
        # bản sao ở đầu: hình còn quay lại sau nên không bị luật "≥ 5 giây" bắt, không bị đổi thành đường
        self.assertEqual(crew.short_rich_scenes(got[:1], 3.4), [])
        self.assertEqual(crew.short_race_to_line(got[:1], 3.4)[0]["template"], "bar_race")

    def test_picture_sharing_the_opening_sentence_comes_first(self):
        # ca thật video Hàn #10: câu mở đầu chia cho cảnh chữ (hiện trước) và biểu đồ đường
        spec = [{"template": "statement", "seconds": 2, "voice": self.HOOK, "params": {"text": "3배"}},
                {"template": "line_chart", "seconds": 3, "voice": self.HOOK, "params": {"title": "출산율"}},
                {"template": "versus", "seconds": 3, "voice": "Câu hai."}]
        got = crew.visual_first(spec)
        self.assertEqual([s["template"] for s in got], ["line_chart", "statement", "versus"])
        self.assertEqual([s["voice"] for s in got[:2]], [self.HOOK, self.HOOK])

    def test_nothing_changes_when_video_opens_on_a_picture_or_has_none(self):
        opens = [{"template": "map", "seconds": 5, "voice": self.HOOK, "params": self.MAP},
                 {"template": "statement", "seconds": 3, "voice": "Câu hai."}]
        self.assertEqual(crew.visual_first(opens), opens)
        article = [{"template": "statement", "seconds": 3, "voice": self.HOOK},
                   {"template": "versus", "seconds": 3, "voice": "Câu hai."}]
        self.assertEqual(crew.visual_first(article), article)
        self.assertEqual(crew.visual_first([]), [])


class MapSceneBuildTest(unittest.TestCase):
    """Dựng cảnh bản đồ (không render: chặn play/wait) cho cả hai nhánh. Lỗi thật 12/11: biến
    thứ hạng đặt tên `low` đè lên màu `low` của thang màu -> mọi bản đồ thế giới sập."""

    def build(self, params):
        from manim import Text
        from src.render.templates import MapScene
        scene = MapScene(params=params, seconds=3)
        seen = []
        with mock.patch.object(scene, "play", lambda *a, **k: seen.extend(x.mobject for x in a)), \
                mock.patch.object(scene, "wait"):
            scene.construct()
        # Manim bỏ dấu cách trong .text -> so sánh không dấu cách
        return [m.text for g in seen + scene.mobjects for m in g.get_family() if isinstance(m, Text)]

    def assertShown(self, phrase, texts):
        self.assertIn(phrase.replace(" ", ""), texts)

    def test_world_map_with_korea_at_the_bottom(self):
        items = [{"label": "Việt Nam", "value": 1.9, "code": "VNM"}, {"label": "Hàn Quốc", "value": 0.75, "code": "KOR"},
                 {"label": "Chad", "value": 6.03, "code": "TCD"}, {"label": "Đức", "value": 1.4, "code": "DEU"}]
        texts = self.build({"title": "Sinh", "unit": "con", "region": "world", "year": 2024, "decimals": 2,
                            "items": items})
        self.assertShown("thấp thứ 1/4", texts)                      # Hàn Quốc: nửa dưới -> đếm từ dưới
        self.assertShown("cao thứ 2/4", texts)                       # Việt Nam
        self.assertShown("Cao nhất: Chad", texts)
        self.assertShown("Hoàng Sa", texts); self.assertShown("Trường Sa", texts)   # ô phóng to luôn có tên

    def test_asia_map_still_builds(self):
        texts = self.build({"title": "GDP", "unit": "USD", "region": "asia", "items": [
            {"label": "Việt Nam", "value": 5066}, {"label": "Hàn Quốc", "value": 36227},
            {"label": "Ấn Độ", "value": 2702.5}]})
        self.assertShown("Hoàng Sa", texts)


class BarChartLayoutTest(unittest.TestCase):
    def test_last_bar_and_unit_stay_above_the_subtitles(self):
        # Ca thật #7: 5 cột thì cột cuối đè chữ "tuổi"; 6 cột thì rơi vào vùng phụ đề (y≈-5,2)
        from manim import Rectangle, Text
        from src.render.templates import BarChart
        for n in (3, 5, 6):
            scene = BarChart(params={"title": "T", "unit": "tuổi", "items": [
                {"label": f"N{i}", "value": 90 - i} for i in range(n)]}, seconds=1)
            seen = []                       # không dựng thật: ghi lại vật thể của từng hiệu ứng
            with mock.patch.object(scene, "play", lambda *a, **k: seen.extend(x.mobject for x in a)), \
                    mock.patch.object(scene, "wait"):
                scene.construct()
            flat = [m for g in seen for m in g.get_family()]
            unit = [m for m in flat if isinstance(m, Text) and m.text == "tuổi"][0]
            bars = [m for m in flat if isinstance(m, Rectangle)]
            self.assertEqual(len(bars), n)
            self.assertGreater(min(b.get_bottom()[1] for b in bars), unit.get_top()[1], n)
            self.assertGreater(unit.get_bottom()[1], -4.6, n)                # trên vùng phụ đề


if __name__ == "__main__":
    unittest.main()
