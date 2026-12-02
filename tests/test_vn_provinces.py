"""Bản đồ Việt Nam theo 34 tỉnh, thành phố (kênh Việt, 01/12/2026): hình học, nguồn Cục Thống kê (cộng 63 tỉnh cũ thành
34 tỉnh mới), cảnh bản đồ. Không gọi mạng: cổng PX-Web được giả lập."""
import unittest

from src import lang
from src.render import geo
from src.render.base import brand
from src.sources import datatable, gso

UNITS = geo.load_map("vn")["countries"]
CODES = sorted(UNITS)
OLD = [m for u in UNITS.values() for m in u["members"]]
# bảng Cục Thống kê viết dấu kiểu cũ và "TP." dính liền — khoá so tên phải nhận ra
GSO_SPELLING = {"Hòa Bình": "Hoà Bình", "Khánh Hòa": "Khánh Hoà", "Thanh Hóa": "Thanh Hoá",
                "TP. Hồ Chí Minh": "TP.Hồ Chí Minh"}


class GeometryTest(unittest.TestCase):
    def test_34_new_provinces_cover_the_63_old_ones_once(self):
        self.assertEqual(len(UNITS), 34)
        self.assertEqual(len(OLD), 63)
        self.assertEqual(len({geo.province_key(m) for m in OLD}), 63)       # khoá bỏ dấu không trùng nhau
        for code, u in UNITS.items():
            self.assertTrue(u["rings"], code)
            self.assertTrue(geo.is_vn_province(code))
        self.assertEqual(sum(len(u["members"]) == 1 for u in UNITS.values()), 11)    # 11 tỉnh giữ nguyên
        self.assertTrue(geo.load_map("vn")["context"])                     # nền nước láng giềng

    def test_names(self):
        self.assertEqual(geo.code_of("Hà Nội"), "VNP:Hà Nội")
        for n in ("TP. Hồ Chí Minh", "Thành phố Hồ Chí Minh", "TP.HCM"):
            self.assertEqual(geo.code_of(n), "VNP:TP. Hồ Chí Minh", n)
        self.assertEqual(geo.code_of("Khánh Hoà"), "VNP:Khánh Hòa")
        self.assertIsNone(geo.code_of("Bình Dương"))          # tên tỉnh CŨ không phải cách gọi tỉnh mới
        self.assertEqual(geo.code_of("Việt Nam"), "VNM")
        self.assertEqual(geo.display_name("VNP:TP. Hồ Chí Minh"), "TP.HCM")
        self.assertEqual(geo.province_key("Hoà Bình"), geo.province_key("Hòa Bình"))
        self.assertEqual(geo.province_key("TP.Hồ Chí Minh"), geo.province_key("TP. Hồ Chí Minh"))

    def test_region_for(self):
        self.assertEqual(geo.region_for(CODES), "vn")
        self.assertNotEqual(geo.region_for(CODES + ["VNM"]), "vn")

    def test_hoang_sa_truong_sa_drawn_with_their_provinces(self):
        # Luật Đo đạc và Bản đồ: bản đồ có Việt Nam phải có Hoàng Sa, Trường Sa — đừng xoá
        isl = {name: (owner, spots, label) for owner, name, spots, label, _ in geo.province_islands("vn")}
        self.assertEqual(isl["Hoàng Sa"][0], "VNP:Đà Nẵng")
        self.assertEqual(isl["Trường Sa"][0], "VNP:Khánh Hòa")
        lon0, lat0, lon1, lat1 = geo.load_map("vn")["bbox"]
        for _, spots, label in isl.values():
            for lon, lat in spots + [label]:
                self.assertTrue(lon0 <= lon <= lon1 and lat0 <= lat <= lat1)
        self.assertIn("Biển Đông", [n for n, _ in geo.province_seas("vn")])

    def test_islands_natural_earth_misassigned_are_fixed(self):
        def owner(lon, lat):
            for code, u in UNITS.items():
                for r in u["rings"]:
                    xs, ys = [p[0] for p in r], [p[1] for p in r]
                    if min(xs) <= lon <= max(xs) and min(ys) <= lat <= max(ys) and max(xs) - min(xs) < 1:
                        return code
        self.assertEqual(owner(106.6, 8.7), "VNP:TP. Hồ Chí Minh")       # Côn Đảo (Natural Earth ghi Sóc Trăng)
        self.assertEqual(owner(103.97, 10.25), "VNP:An Giang")           # Phú Quốc (Kiên Giang cũ)


def fake_portal(years=("2011", "2020", "Sơ bộ 2025"), drop=()):
    """Cổng PX-Web giả: bảng 'Chỉ tiêu' có diện tích + dân số theo 63 tỉnh cũ (+ CẢ NƯỚC, một vùng, Hà Tây)."""
    names = ["CẢ NƯỚC", "Đồng bằng sông Hồng", "Hà Tây"] + [GSO_SPELLING.get(m, m) for m in OLD]
    meta = {"title": "Diện tích, dân số", "variables": [
        {"code": "Địa phương", "text": "Địa phương", "values": [str(i) for i in range(len(names))], "valueTexts": names},
        {"code": "Năm", "text": "Năm", "values": list(years), "valueTexts": list(years), "time": True},
        {"code": "Chỉ tiêu", "text": "Chỉ tiêu", "values": ["0", "1"],
         "valueTexts": ["Diện tích(Km2)(*)", "Dân số trung bình (Nghìn người)"]}]}

    def value(name, item, year):
        if name == "CẢ NƯỚC":
            return 331000.0 if item == "0" else 100000.0
        i = names.index(name)
        return 5000.0 + i if item == "0" else (1000.0 + 10 * i) * (1.1 if "2025" in year else 1.0)

    def fetch(url, payload=None):
        if payload is None:
            return meta
        q = {p["code"]: p["selection"]["values"] for p in payload["query"]}
        rows = []
        for r in q["Địa phương"]:
            name = names[int(r)]
            for y in q["Năm"]:
                v = "" if (name, y) in drop else f"{value(name, q['Chỉ tiêu'][0], y):.2f}"
                rows.append({"key": [r, y, q["Chỉ tiêu"][0]], "values": [v]})
        return {"columns": [], "data": rows}
    return fetch


POP = {"key": "dan-so", "name": "Dân số trung bình", "unit": "triệu người", "scale": 0.001,
       "num": {"db": "Dân số và lao động", "tbl": "V02.01.px", "item": "Dân số trung bình"}}
DENSITY = {"key": "mat-do", "name": "Mật độ dân số", "unit": "người/km²", "mult": 1000, "num_desc": "dân số",
           "den_desc": "diện tích", "num": POP["num"],
           "den": {"db": "Dân số và lao động", "tbl": "V02.01.px", "item": "Diện tích"}}


class SourceTest(unittest.TestCase):
    def test_old_provinces_summed_into_new_ones(self):
        by_year, prelim = gso.indicator_years(POP, fake_portal())
        self.assertEqual(prelim, {2025})
        table, nat = by_year[2020]
        self.assertEqual(len(table), 34)
        names = ["CẢ NƯỚC", "Đồng bằng sông Hồng", "Hà Tây"] + [GSO_SPELLING.get(m, m) for m in OLD]
        hcm = sum(1000.0 + 10 * names.index(GSO_SPELLING.get(m, m)) for m in UNITS["VNP:TP. Hồ Chí Minh"]["members"])
        self.assertAlmostEqual(table["VNP:TP. Hồ Chí Minh"], hcm * 0.001)
        self.assertAlmostEqual(nat, 100.0)
        self.assertEqual(geo.province_key("Hoà Bình") in {geo.province_key(m) for m in OLD}, True)

    def test_new_province_missing_one_old_member_has_no_value(self):
        by_year, _ = gso.indicator_years(POP, fake_portal(drop={("Bình Dương", "2020")}))
        self.assertNotIn("VNP:TP. Hồ Chí Minh", by_year[2020][0])           # thiếu Bình Dương: không cộng thiếu
        self.assertEqual(len(by_year[2020][0]), 33)

    def test_ratio_of_two_sums(self):
        by_year, _ = gso.indicator_years(DENSITY, fake_portal())
        table, nat = by_year[2020]
        u = UNITS["VNP:Hà Nội"]["members"]
        names = ["CẢ NƯỚC", "Đồng bằng sông Hồng", "Hà Tây"] + [GSO_SPELLING.get(m, m) for m in OLD]
        i = names.index(u[0])
        self.assertAlmostEqual(table["VNP:Hà Nội"], (1000.0 + 10 * i) * 1000 / (5000.0 + i))
        self.assertAlmostEqual(nat, 100000.0 * 1000 / 331000.0)

    def test_idea_summary_and_region_table(self):
        item = gso.build_province_map(dict(DENSITY), fetch=fake_portal())
        self.assertTrue(item["title"].startswith("Bản đồ Việt Nam: mật độ dân số năm 2025 theo 34 tỉnh, thành phố"))
        s = item["summary"]
        self.assertIn("Năm 2025 (số sơ bộ): có số của 34/34 tỉnh, thành phố.", s)
        self.assertIn("máy cộng số của các tỉnh cũ thành 34 tỉnh", s)
        self.assertIn("rồi chia dân số cho diện tích", s)
        self.assertIn("Số tỉnh, thành phố cao hơn mức cả nước:", s)
        self.assertIn("Cả nước theo năm:", s)                                 # tỷ số: có chuỗi cả nước
        self.assertEqual(datatable.url_key(item["url"]), ("gso", "mat-do"))
        self.assertEqual(datatable.topic_family(item["source"]), "viet-nam")
        self.assertTrue(datatable.anchored({"title": item["title"], "summary": s}))
        world = datatable.parse_world_table(s)
        self.assertEqual(world["year"], 2025)
        self.assertEqual(len(world["items"]), 35)                             # 34 tỉnh + cả nước
        self.assertNotIn(datatable.REGION_TABLE_VI, datatable.before_world_table(s))

    def test_sum_indicator_has_no_national_series(self):
        s = gso.build_province_map(dict(POP), fetch=fake_portal())["summary"]
        self.assertNotIn("Cả nước theo năm", s)        # tổng cả nước lớn hơn mọi tỉnh: vẽ chung thì đường tỉnh dẹt
        self.assertNotIn("cao hơn mức cả nước", s)
        self.assertIn("TP.HCM theo năm:", s)

    def test_korean_channel_skips(self):
        with lang.using("ko"):
            self.assertIsNone(gso.build_province_map(dict(POP), fetch=fake_portal()))

    def test_fill_map_scene_and_produce(self):
        from src.crew import fill_series_from_data
        from src.produce import _check_scene
        item = gso.build_province_map(dict(DENSITY), fetch=fake_portal())
        world = datatable.parse_world_table(item["summary"])
        spec = [{"template": "map", "params": {"title": "Mật độ dân số", "unit": "người/km²"}}]
        fill_series_from_data(spec, [], world)
        p = spec[0]["params"]
        self.assertEqual((p["region"], p["total"]), ("vn", 34))
        self.assertAlmostEqual(p["national"], datatable.shown_value(100000.0 * 1000 / 331000.0))
        sc = _check_scene(0, {"template": "map", "params": p})
        self.assertEqual(sc["params"]["region"], "vn")
        self.assertEqual(len(sc["params"]["items"]), 34)

    def test_year_text(self):
        self.assertEqual(gso.parse_year("Sơ bộ 2025"), (2025, True))
        self.assertEqual(gso.parse_year("2024"), (2024, False))
        self.assertEqual(gso.parse_year("Tổng số"), (None, False))

    def test_province_neighbors_anomalies_and_everyday_equivalents(self):
        adj = geo.neighbors("vn")
        self.assertIn("VNP:Phú Thọ", adj["VNP:Hà Nội"])
        self.assertIn("VNP:Hà Nội", adj["VNP:Phú Thọ"])
        self.assertNotIn("VNP:Cà Mau", adj["VNP:Hà Nội"])
        # Dữ liệu mẫu: Lâm Đồng dẫn đầu (không phải Hà Nội/TP.HCM), Hà Nội và một tỉnh giáp ranh chênh > 3 lần
        table = {c: 100.0 for c in CODES}
        table["VNP:Lâm Đồng"] = 900.0
        table["VNP:Hà Nội"] = 500.0
        table["VNP:Phú Thọ"] = 120.0
        nm = {c: geo.display_name(c) for c in CODES}
        rank = datatable.ranks_desc(table)
        beats = datatable.province_anomaly_beats(table, nm, rank, "km²", "vn", gso.FOCUS)
        joined = " | ".join(beats)
        self.assertIn("không phải Hà Nội hay TP.HCM mà là Lâm Đồng", joined)
        self.assertIn("hai nơi giáp ranh chênh mạnh nhất", joined)
        # Quy đổi vật lý đời thường: tấn CO2/người/năm -> kg/ngày; lít cồn/năm -> lon bia 330ml/tuần
        co2_rel = datatable.relatable_line([("Việt Nam", 3.65)], "tấn",
                                           {"name": "Lượng CO2 thải ra bình quân mỗi người"})
        self.assertIn("kg mỗi ngày", co2_rel)
        alc_rel = datatable.relatable_line([("Việt Nam", 8.6)], "lít cồn nguyên chất",
                                           {"name": "Lượng rượu bia bình quân mỗi người"})
        self.assertIn("lon bia 330ml", alc_rel)


class SceneTest(unittest.TestCase):
    def props(self):
        from src.render.web_map import map_props
        items = [{"label": UNITS[c]["name"], "value": 100.0 + i} for i, c in enumerate(CODES)]
        return map_props({"title": "t", "unit": "người/km²", "year": 2025, "region": "vn", "national": 309.0,
                          "items": items}, brand()["colors"])

    def test_scene_props(self):
        out = self.props()
        self.assertEqual(out["region"], "vn")
        self.assertEqual(len(out["fills"]), 34)
        color = {f["code"]: f["color"] for f in out["fills"]}
        texts = [l["text"] for l in out["islandLabels"]]
        self.assertTrue({"Hoàng Sa", "Trường Sa", "Biển Đông"} <= set(texts))
        hs = len(geo.VN_ISLANDS[0][1])
        self.assertEqual(set(out["islandColors"][:hs]), {color["VNP:Đà Nẵng"]})         # Hoàng Sa: màu Đà Nẵng
        self.assertEqual(set(out["islandColors"][hs:]), {color["VNP:Khánh Hòa"]})       # Trường Sa: màu Khánh Hòa
        self.assertEqual([r["label"] for r in out["panel"]][-1], "Cả nước")
        self.assertEqual((out["panelLeft"], out["panelTop"]), (610, 455))
        for f in out["fills"]:                                  # mọi điểm nằm trong khung dọc, trên vùng phụ đề
            nums = [float(x) for x in f["d"].replace("M", " ").replace("L", " ").replace("Z", " ").replace(",", " ").split()]
            self.assertTrue(all(0 <= x <= 1080 for x in nums[0::2]) and all(350 <= y <= 1290 for y in nums[1::2]))


class LocatorTest(unittest.TestCase):
    """Cảnh định vị tỉnh: câu nhắc tên 1-2 tỉnh trong video bản đồ tỉnh / bài báo -> bản đồ 34 tỉnh, tỉnh đó sáng."""

    def test_province_mentions(self):
        self.assertEqual(geo.provinces_in("Lai Châu thưa nhất, Hà Nội đông nhất"), ["VNP:Lai Châu", "VNP:Hà Nội"])
        self.assertEqual(geo.provinces_in("Thành phố Hồ Chí Minh và TP.HCM"), ["VNP:TP. Hồ Chí Minh"])
        self.assertEqual(geo.provinces_in("Chủ tịch Hồ Chí Minh"), [])          # tên trơn: có thể là Bác Hồ
        self.assertEqual(geo.provinces_in("Lào Cai giáp Trung Quốc"), ["VNP:Lào Cai"])
        self.assertEqual(geo.countries_in("Lào Cai giáp Trung Quốc"), ["CHN"])  # "Lào Cai" không phải nước Lào
        self.assertEqual(geo.countries_in("Lào và Việt Nam"), ["LAO", "VNM"])
        self.assertEqual(geo.provinces_in("hà nội"), [])                        # so đúng chữ hoa như tên nước
        with lang.using("ko"):
            self.assertEqual(geo.provinces_in("Hà Nội"), [])

    def test_locator_props(self):
        from src.render.web_map import province_locator_props
        colors = brand()["colors"]
        out = province_locator_props(["VNP:Đà Nẵng"], "Đà Nẵng", colors)
        self.assertTrue(out["locator"])
        self.assertEqual(len(out["fills"]), 34)                                 # cả nước tô màu đất, Đà Nẵng sáng
        lit = [f for f in out["fills"] if f["color"] == colors["accent"]]
        self.assertEqual([f["code"] for f in lit], ["VNP:Đà Nẵng"])
        hs = len(geo.VN_ISLANDS[0][1])
        self.assertEqual(set(out["islandColors"][:hs]), {colors["accent"]})    # Hoàng Sa cùng màu Đà Nẵng
        land = next(f["color"] for f in out["fills"] if f["code"] == "VNP:Khánh Hòa")
        self.assertEqual(set(out["islandColors"][hs:]), {land})                # Trường Sa cùng màu Khánh Hòa (đất)
        self.assertNotEqual(land, colors["background"])
        self.assertEqual([n["text"] for n in out["names"]], ["Đà Nẵng"])
        self.assertEqual(out["panel"], [])
        self.assertNotIn("legend", out)
        self.assertTrue({"Hoàng Sa", "Trường Sa"} <= {l["text"] for l in out["islandLabels"]})

    def test_story_turns_province_sentences_into_locators(self):
        from src.render import web
        items = [{"label": UNITS[c]["name"], "value": 100.0 + i, "code": c} for i, c in enumerate(CODES)]
        spec = [{"template": "map", "voice": "a", "seconds": 6.0,
                 "params": {"title": "Mật độ", "unit": "người/km²", "region": "vn", "items": items}},
                {"template": "statement", "voice": "Thưa nhất là Lai Châu.", "seconds": 3.0,
                 "params": {"text": "Lai Châu: 55,3"}},
                {"template": "statement", "voice": "Chênh nhau 48 lần.", "seconds": 3.0, "params": {"text": "48 lần"}},
                {"template": "statement", "voice": "Lai Châu vẫn thưa nhất.", "seconds": 3.0,
                 "params": {"text": "Lai Châu"}}]
        props = web.build_story(spec, [], "t")
        kinds = [(s["kind"], s.get("locator")) for s in props["scenes"]]
        self.assertEqual(kinds[1], ("map", True))
        self.assertEqual(kinds[2][0], "statement")                 # không nhắc tỉnh nào: giữ cảnh chữ
        self.assertEqual(kinds[3][0], "statement")                 # mỗi tỉnh chỉ định vị một lần
        self.assertTrue(web.has_picture([spec[1]]))


if __name__ == "__main__":
    unittest.main()
