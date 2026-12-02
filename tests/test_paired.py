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
