"""Test nguồn ghép cặp 2 chỉ số (`src/sources/paired.py`) và biểu đồ tương quan 2 chiều `scatter`."""
from datetime import date
from pathlib import Path
import unittest
from unittest import mock

import yaml

from src import assets_db, crew, lang, produce, qc, second_source
from src.render import web
from src.sources import datatable, paired

ROOT = Path(__file__).resolve().parent.parent

PAIR = {
    "x": {"slug": "daily-per-capita-caloric-supply", "name": "Lượng calo bình quân mỗi người một ngày",
          "unit": "kcal", "origin": "FAO"},
    "y": {"slug": "share-of-adults-defined-as-obese", "name": "Tỷ lệ người trưởng thành béo phì",
          "unit": "%", "origin": "WHO"},
}


def _fake_tables(n=30, year=2023):
    names = {"VNM": "Việt Nam", "KOR": "Hàn Quốc", "JPN": "Nhật Bản", "USA": "Mỹ", "DEU": "Đức"}
    xt, yt = {}, {}
    # Phần lớn các nước: calo cao -> béo phì cao (cùng chiều)
    for i in range(1, n + 1):
        code = f"C{i:02d}"
        names[code] = f"Nước {i}"
        xt[(code, year)] = 2000.0 + i * 50.0
        yt[(code, year)] = 8.0 + i * 1.1
    # Việt Nam, Hàn Quốc, Nhật Bản: Nhật Bản ăn khá nhiều calo nhưng béo phì rất thấp (ngược xu hướng)
    xt[("VNM", year)], yt[("VNM", year)] = 2950.0, 2.1
    xt[("KOR", year)], yt[("KOR", year)] = 3520.0, 6.8
    xt[("JPN", year)], yt[("JPN", year)] = 3480.0, 4.5
    xt[("USA", year)], yt[("USA", year)] = 3860.0, 41.9
    xt[("DEU", year)], yt[("DEU", year)] = 3550.0, 22.3
    return xt, yt, names


class PairedSourceTest(unittest.TestCase):
    def test_builds_two_dimensional_story_and_protects_number_gates(self):
        xt, yt, names = _fake_tables()
        item = paired.build_pair_item(PAIR, xt, yt, names, {"major": ["USA", "JPN", "DEU", "KOR", "VNM"]},
                                      ["VNM", "KOR"], 2026)
        self.assertIsNotNone(item)
        self.assertIn("Việt Nam đứng ở đâu?", item["title"])
        s = item["summary"]
        self.assertIn("tương quan hạng", s)
        self.assertIn("Việt Nam năm 2023:", s)
        self.assertIn("nước ngược xu hướng rõ nhất:", s)
        # Bảng scatter cuối bài bị tách khỏi phần cho Biên kịch đọc -> unsourced_numbers không bị lọt số ngoài bài
        self.assertNotIn(datatable.SCATTER_TABLE, datatable.before_world_table(s))
        sc = datatable.parse_scatter_table(s)
        self.assertEqual(sc["year"], 2023)
        self.assertGreaterEqual(len(sc["items"]), 6)
        self.assertEqual(datatable.url_key(item["url"]),
                         ("paired", "daily-per-capita-caloric-supply+share-of-adults-defined-as-obese"))
        # Cổng unsourced_numbers: câu dùng đúng số nêu ở phần trên thì ĐẠT, số bịa bị bắt
        good_script = {"scenes": [{"voice": "Năm 2023 Việt Nam ở mức 2.950 kcal và 2,1%."}]}
        bad_script = {"scenes": [{"voice": "Năm 2023 Việt Nam ở mức 9.999 kcal."}]}
        self.assertEqual(crew.unsourced_numbers(good_script, item, s), [])
        self.assertEqual(crew.unsourced_numbers(bad_script, item, s), ["9.999"])
        # Nguồn 2 nhận diện đúng OWID
        res = second_source.check({"source_name": item["source"], "summary": s})
        self.assertEqual(res["status"], "none")
        self.assertIn("FAO", res["summary"])

    def test_scatter_line_is_not_read_as_a_one_value_table(self):
        # 03/12/2026: "Việt Nam 2.800 / 74" từng ra nhãn "Việt Nam 2.800 /", giá trị 74 (nhiễu claims.data_table)
        line = datatable.scatter_table_line(2022, "GDP", "USD", "Tuổi thọ", "năm",
                                            [("Việt Nam", 2800, 74), ("Hàn Quốc", 33000, 84), ("Nhật Bản", 34000, 85)])
        self.assertIsNone(datatable.parse_world_table("Phần kể chuyện.\n" + line))
        self.assertIsNotNone(datatable.parse_scatter_table("Phần kể chuyện.\n" + line))

    def test_indicator_names_with_parentheses_still_give_a_scatter(self):
        """Ca lỗi 02/12/2026: tên "Chỉ số phát triển con người (HDI)" -> regex cũ dừng ở ")" đầu tiên, 2/4 cặp mỗi kênh
        (mọi cặp có HDI) không bao giờ có biểu đồ tương quan."""
        xt, yt, names = _fake_tables()
        pair = {"x": {"slug": "annual-working-hours-per-worker", "name": "Số giờ làm việc mỗi năm", "unit": "giờ"},
                "y": {"slug": "human-development-index", "name": "Chỉ số phát triển con người (HDI)", "unit": "điểm"}}
        item = paired.build_pair_item(pair, xt, yt, names, {}, ["VNM", "KOR"], 2026)
        sc = datatable.parse_scatter_table(item["summary"])
        self.assertIsNotNone(sc)
        self.assertEqual(sc["yLabel"], "Chỉ số phát triển con người (HDI)")
        self.assertEqual(sc["yUnit"], "điểm")
        with lang.using("ko"):
            names_ko = dict(names, VNM="베트남", KOR="한국")
            pair_ko = {"x": {"slug": "a", "name": "근로시간", "unit": "시간"},
                       "y": {"slug": "b", "name": "인간개발지수(HDI)", "unit": "점"}}
            item = paired.build_pair_item(pair_ko, xt, yt, names_ko, {}, ["KOR"], 2026)
            self.assertEqual(datatable.parse_scatter_table(item["summary"])["yLabel"], "인간개발지수(HDI)")

    def test_no_outlier_claim_without_a_trend_and_chart_spans_both_axes(self):
        xt, yt, names = {}, {}, {"VNM": "Việt Nam"}
        # 30 nước, X và Y không liên quan (hoán vị xáo trộn) -> |rho| nhỏ: không có "xu hướng" để nói ai "ngược"
        perm = [(i * 7) % 30 for i in range(30)]
        for i in range(30):
            code = f"C{i:02d}"
            names[code] = f"Nước {i}"
            xt[(code, 2023)], yt[(code, 2023)] = 100.0 + i, 50.0 + perm[i] * (1 if i % 2 else -0.5)
        xt[("VNM", 2023)], yt[("VNM", 2023)] = 110.0, 40.0
        item = paired.build_pair_item(PAIR, xt, yt, names, {}, ["VNM"], 2026)
        self.assertIn("phân hoá", item["summary"])
        self.assertNotIn("ngược xu hướng", item["summary"])
        # 12 chấm phải gồm nước thấp nhất / cao nhất của CẢ HAI trục (khung trục tính từ các chấm được vẽ)
        common = set(names)
        xs = {c: xt[(c, 2023)] for c in common}
        ys = {c: yt[(c, 2023)] for c in common}
        chosen = paired.select_scatter_countries(common, xs, ys, ["VNM"], ["USA", "CHN"])
        self.assertEqual(len(chosen), paired.SCATTER_LIMIT)
        for pick in (max(xs, key=xs.get), min(xs, key=xs.get), max(ys, key=ys.get), min(ys, key=ys.get)):
            self.assertIn(pick, chosen)
        self.assertEqual(chosen, paired.select_scatter_countries(set(common), xs, ys, ["VNM"], ["USA", "CHN"]))

    def test_korean_channel_pair_idea(self):
        xt, yt, names = _fake_tables()
        names.update(KOR="한국", JPN="일본", USA="미국", VNM="베트남", DEU="독일")
        pair_ko = {
            "x": {"slug": "daily-per-capita-caloric-supply", "name": "1인당 하루 칼로리 공급량", "unit": "kcal", "origin": "FAO"},
            "y": {"slug": "share-of-adults-defined-as-obese", "name": "성인 비만율", "unit": "%", "origin": "WHO"},
        }
        with lang.using("ko"):
            item = paired.build_pair_item(pair_ko, xt, yt, names, {"major": ["USA", "JPN", "DEU", "KOR"]},
                                          ["KOR", "JPN"], 2026)
            self.assertIsNotNone(item)
            self.assertIn("한국의 위치는?", item["title"])
            sc = datatable.parse_scatter_table(item["summary"])
            self.assertEqual(sc["year"], 2023)
            self.assertNotIn(datatable.SCATTER_TABLE_KO, datatable.before_world_table(item["summary"]))

    def test_scatter_scene_end_to_end_and_license(self):
        xt, yt, names = _fake_tables()
        item = paired.build_pair_item(PAIR, xt, yt, names, {"major": ["USA", "JPN", "DEU", "KOR", "VNM"]},
                                      ["VNM", "KOR"], 2026)
        sc_data = datatable.parse_scatter_table(item["summary"])
        spec = [{"template": "statement", "voice": "Câu mở đầu ngắn.", "seconds": 2.5, "params": {"text": "Mở đầu"}},
                {"template": "scatter", "voice": "Hai chỉ số có mối liên hệ bất ngờ trên bản đồ tương quan.",
                 "seconds": 6.0, "params": {"title": "Calo và béo phì", "source": "Our World in Data"}}]
        filled = crew.fill_series_from_data(spec, [], None, sc_data)
        self.assertEqual(filled, 1)
        checked = produce._check_scene(1, spec[1])
        self.assertIsNotNone(checked)
        self.assertGreaterEqual(len(checked["params"]["items"]), 6)
        # visual_first đưa cảnh scatter lên mở đầu khi cảnh 1 là chữ
        reordered = crew.visual_first(spec)
        self.assertEqual(reordered[0]["template"], "scatter")
        self.assertTrue(web.has_picture([checked]))
        props = web.build_story([checked], [("Hai", 0.0, 0.5), ("chỉ", 0.5, 1.0)], "t_scatter")
        scene_prop = props["scenes"][0]
        self.assertEqual(scene_prop["kind"], "scatter")
        self.assertTrue(any(pt["strong"] for pt in scene_prop["items"]))
        self.assertIn(2023, checked["shown"])
        # Kho chất liệu có giấy phép cho template scatter
        import sqlite3
        con = sqlite3.connect(":memory:")
        assets_db.init_assets(con)
        row = con.execute("SELECT license FROM assets WHERE name='scatter'").fetchone()
        self.assertEqual(row[0], "own-code")
        con.close()

    def test_scatter_labels_never_overlap(self):
        """Chạy thử 02/12/2026: nhãn "Việt Nam" đè "Trung Quốc", "Mỹ" đè "Vương quốc Anh" khi các nước tụm một góc."""
        # 8 nước tụm sát nhau quanh (2.100, 0,75) + 4 nước rải rác
        items = [{"label": n, "x": 2100 + 15 * k, "y": 0.75 + 0.004 * k}
                 for k, n in enumerate(["Việt Nam", "Trung Quốc", "Ấn Độ", "Brazil", "Mỹ", "Đức", "Pháp", "Hàn Quốc"])]
        items += [{"label": "Nhật Bản", "x": 1600, "y": 0.92}, {"label": "Vương quốc Anh", "x": 1500, "y": 0.94},
                  {"label": "Nước A", "x": 2400, "y": 0.55}, {"label": "Nước B", "x": 1300, "y": 0.6}]
        pts = web.scatter_props({"title": "t", "items": items, "yDecimals": 2}, web.brand()["colors"])["items"]
        boxes = []
        for p in pts:
            if p.get("hideLabel"):
                self.assertFalse(p["strong"])                # nước tâm điểm luôn có tên
                continue
            size = 32 if p["strong"] else 25
            w = web._text_px(p["label"], size) + ((46 if p["strong"] else 38) if p.get("flag") else 0)
            if p["strong"]:
                w = max(w, web._text_px(f"{p['xShown']} · {p['yShown']}", 23))
            h = 68 if p["strong"] else 32
            x0 = p["lx"] if p["ax"] == "start" else (p["lx"] - w if p["ax"] == "end" else p["lx"] - w / 2)
            box = (x0, p["ly"], x0 + w, p["ly"] + h)
            for q in boxes:
                self.assertFalse(box[0] < q[2] and q[0] < box[2] and box[1] < q[3] and q[1] < box[3],
                                 f"nhãn {p['label']} đè nhãn khác")
            boxes.append(box)
        self.assertTrue(any(p["strong"] and p["label"] == "Việt Nam" and "lx" in p for p in pts))
        self.assertTrue(any(p.get("hideLabel") for p in pts))    # cụm quá chật: có nước chỉ hiện chấm

    def test_configured_pairs_in_both_channels_are_valid_and_use_verified_slugs(self):
        owid_slugs = {c["slug"] for fn in ("channel.yaml", "channel_ko.yaml")
                      for c in yaml.safe_load((ROOT / "config" / fn).read_text(encoding="utf-8"))["sources"]["owid"]["charts"]}
        for fname in ("channel.yaml", "channel_ko.yaml"):
            cfg = yaml.safe_load((ROOT / "config" / fname).read_text(encoding="utf-8"))
            p_cfg = cfg["sources"]["paired"]
            self.assertGreaterEqual(len(p_cfg["pairs"]), 3, fname)
            keys = set()
            for p in p_cfg["pairs"]:
                x, y = p["x"], p["y"]
                self.assertNotEqual(x["slug"], y["slug"], fname)
                self.assertIn(x["slug"], owid_slugs, f"{fname}: {x['slug']} chưa có trong owid.charts")
                self.assertIn(y["slug"], owid_slugs, f"{fname}: {y['slug']} chưa có trong owid.charts")
                k = f"{x['slug']}+{y['slug']}"
                self.assertNotIn(k, keys, fname)
                keys.add(k)


if __name__ == "__main__":
    unittest.main()
