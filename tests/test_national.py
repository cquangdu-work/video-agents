"""Số MỚI NHẤT của nước người xem (src/sources/national.py) + cổng chặn đọc số cũ (claims.stale_home_problems) + câu mở đầu
không đọc năm của số liệu (story.hook_score, đặc điểm tự học "hook_nam") — 04/12/2026."""
import logging
import unittest
from datetime import date
from unittest import mock

from src import claims, crew, lang, learning, story
from src.sources import national, worldbank
from src.sources.datatable import OWID_SOURCE, WB_SOURCE

KR_TFR = [(2015, 1.239), (2016, 1.172), (2017, 1.052), (2018, 0.977), (2019, 0.918), (2020, 0.837), (2021, 0.808),
          (2022, 0.778), (2023, 0.721), (2024, 0.748)]
JP_TFR = [(y, 1.45 - 0.03 * (y - 2015)) for y, _ in KR_TFR]
KOSIS_TFR = {2021: 0.808, 2022: 0.778, 2023: 0.721, 2024: 0.748, 2025: 0.799}
VN_TFR = [(2015, 2.0), (2016, 1.99), (2017, 1.98), (2018, 1.97), (2019, 1.96), (2020, 1.957), (2021, 1.942),
          (2022, 1.927), (2023, 1.913), (2024, 1.895)]
GSO_TFR = {2022: 2.01, 2023: 1.96, 2024: 1.91, 2025: 1.93}
KO_SPEC = {"keys": ["SP.DYN.TFRT.IN"], "kind": "kosis", "org": "101", "tbl": "DT_1B81A21", "item": "합계출산율"}
VI_SPEC = {"keys": ["SP.DYN.TFRT.IN"], "kind": "gso", "db": "Dân số và lao động", "tbl": "V02.16.px"}


def ko_item():
    with lang.using("ko"):
        return worldbank.build_item({"code": "SP.DYN.TFRT.IN", "name": "합계출산율", "unit": "명"},
                                    [{"iso3": "KOR", "iso2": "KR", "name": "한국"},
                                     {"iso3": "JPN", "iso2": "JP", "name": "일본"}], {"KOR": KR_TFR, "JPN": JP_TFR})


def vi_item():
    with lang.using("vi"):
        return worldbank.build_item({"code": "SP.DYN.TFRT.IN", "name": "Tổng tỷ suất sinh", "unit": "con mỗi phụ nữ"},
                                    [{"iso3": "VNM", "iso2": "VN", "name": "Việt Nam"},
                                     {"iso3": "KOR", "iso2": "KR", "name": "Hàn Quốc"}],
                                    {"VNM": VN_TFR, "KOR": KR_TFR})


class Base(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.WARNING)
        self.addCleanup(logging.disable, logging.NOTSET)
        national._CACHE.clear()
        self.addCleanup(national._CACHE.clear)

    def fetchers(self, kosis=None, gso=None, prelim=()):
        return mock.patch.object(national, "FETCHERS", {
            "kosis": lambda spec: (dict(kosis or {}), set(prelim)),
            "gso": lambda spec: (dict(gso or {}), set(prelim))})


class AnnotateTest(Base):
    def test_korean_tfr_gets_the_newer_kosis_number(self):
        item = ko_item()
        with lang.using("ko"), self.fetchers(kosis=KOSIS_TFR):
            self.assertEqual(national.refresh([item], {"indicators": [KO_SPEC]}), 1)
            lines = item["summary"].split("\n")
            self.assertTrue(lines[0].startswith("지표: 합계출산율"))        # dòng "Chỉ số:" vẫn đứng đầu
            self.assertTrue(lines[1].startswith(national.MARK["ko"]))
            upd = national.parse_update(item["summary"])
        self.assertEqual((upd["home"], upd["year"], upd["value"], upd["old_year"], upd["old_value"]),
                         ("한국", 2025, 0.8, 2024, 0.75))
        self.assertIn("통계청 KOSIS", upd["source"])
        self.assertIn("2024년 기준", crew.KO_WRITER)              # lời nhắc Biên kịch dặn nói rõ năm của thứ hạng

    def test_vietnamese_tfr_gets_the_preliminary_gso_number(self):
        item = vi_item()
        with lang.using("vi"), self.fetchers(gso=GSO_TFR, prelim=[2025]):
            national.refresh([item], {"indicators": [VI_SPEC]})
            upd = national.parse_update(item["summary"])
        self.assertEqual((upd["home"], upd["year"], upd["value"], upd["old_year"]), ("Việt Nam", 2025, 1.93, 2024))
        self.assertIn("số sơ bộ", item["summary"])
        self.assertEqual(upd["source"], "Cục Thống kê Việt Nam")

    def test_different_definitions_are_not_mixed(self):
        # Hàn Quốc 65+ theo đăng ký cư trú (KOSIS 20,0) khác World Bank (19,27) — đo thật 04/12
        item = ko_item()
        before = item["summary"]
        with lang.using("ko"), self.fetchers(kosis={2023: 0.80, 2024: 0.82, 2025: 0.85}):
            self.assertEqual(national.refresh([item], {"indicators": [KO_SPEC]}), 0)
        self.assertEqual(item["summary"], before)

    def test_nothing_newer_or_same_spoken_value_adds_nothing(self):
        for kosis in ({2023: 0.721, 2024: 0.748},                  # không có năm mới hơn
                      {2023: 0.721, 2024: 0.748, 2025: 0.7501}):     # năm mới nhưng đọc lên vẫn là 0.75
            item = ko_item()
            national._CACHE.clear()
            with lang.using("ko"), self.fetchers(kosis=kosis):
                self.assertEqual(national.refresh([item], {"indicators": [KO_SPEC]}), 0)

    def test_world_map_and_owid_urls_are_matched_and_errors_do_not_crash(self):
        item = ko_item()
        item["url"] = "https://data.worldbank.org/indicator/SP.DYN.TFRT.IN?view=map&year=2024"
        other = dict(ko_item(), url="https://ourworldindata.org/grapher/median-age?tab=map&time=2023",
                     source=OWID_SOURCE)
        article = {"title": "x", "summary": "한국 연도별: 2020: 1; 2024: 2.", "url": "https://news.example/1"}

        def boom(spec):
            raise RuntimeError("KOSIS lỗi 30")
        with lang.using("ko"), self.fetchers(kosis=KOSIS_TFR):
            self.assertEqual(national.refresh([item, other, article], {"indicators": [KO_SPEC]}), 1)
        with lang.using("ko"), mock.patch.object(national, "FETCHERS", {"kosis": boom}):
            national._CACHE.clear()
            fresh = ko_item()
            self.assertEqual(national.refresh([fresh], {"indicators": [KO_SPEC]}), 0)   # lỗi nguồn: giữ nguyên
        self.assertIsNone(national.parse_update(other["summary"]))
        self.assertEqual(national.refresh([item], {}), 0)                                 # kênh không khai: bỏ qua

    def test_both_channel_configs_declare_verified_tables(self):
        import yaml
        for path, kind in (("config/channel.yaml", "gso"), ("config/channel_ko.yaml", "kosis")):
            with open(path, encoding="utf-8") as f:
                specs = yaml.safe_load(f)["sources"]["national"]["indicators"]
            self.assertTrue(specs)
            self.assertTrue(all(s["kind"] == kind and s["keys"] for s in specs), path)


class StaleGateTest(Base):
    def annotated(self, language):
        item = ko_item() if language == "ko" else vi_item()
        with lang.using(language), self.fetchers(kosis=KOSIS_TFR, gso=GSO_TFR):
            national.refresh([item], {"indicators": [KO_SPEC if language == "ko" else VI_SPEC]})
        return item["summary"]

    def test_korean_old_number_alone_is_blocked(self):
        summary = self.annotated("ko")
        with lang.using("ko"):
            bad = claims.stale_home_problems(["2024년 한국 출산율은 0.75명이에요."], summary)
            self.assertEqual(len(bad), 1)
            self.assertEqual(learning.kind_of(bad[0]), "so_cu")
            # số mới + số năm cũ để giải thích thứ hạng: được
            self.assertEqual(claims.stale_home_problems(["2025년 한국 출산율은 0.8명이에요.",
                                                         "2024년 기준 0.75명으로 215개국 중 214위예요."], summary), [])
            self.assertEqual(claims.stale_home_problems(["2025년 0.8명이에요."], summary), [])
            self.assertEqual(claims.stale_home_problems(["2024년 한국 출산율은 0.75명이에요."], ko_item()["summary"]),
                             [])                                    # tóm tắt không có số mới hơn: không xét
            script = {"scenes": [{"voice": "215개국 중 214위, 한국 출산율 0.75명입니다."}]}
            self.assertIn("so_cu", {learning.kind_of(p) for p in crew.content_problems(script, summary)})

    def test_vietnamese_old_number_alone_is_blocked(self):
        summary = self.annotated("vi")
        with lang.using("vi"):
            self.assertTrue(claims.stale_home_problems(["Năm 2024, phụ nữ Việt Nam sinh trung bình 1,90 con."], summary))
            self.assertEqual(claims.stale_home_problems(["Năm 2025, con số là 1,93 con."], summary), [])
            # "1,9" cũng là cách làm tròn đúng của số mới 1,93 -> không bắt (không báo nhầm câu đúng)
            self.assertEqual(claims.stale_home_problems(["Phụ nữ Việt Nam sinh trung bình 1,9 con."], summary), [])
            # "1" (số nguyên) không phải cách đọc của 1,9 — câu "thứ 1" không bị bắt nhầm
            self.assertEqual(claims.stale_home_problems(["Việt Nam đứng thứ 1 trong nhóm."], summary), [])


class HookYearTest(unittest.TestCase):
    def test_recent_data_year_is_not_a_number_and_costs_a_little(self):
        today = date.today().year
        with lang.using("ko"):
            self.assertTrue(story.data_year_in(f"{today - 2}년 한국 출산율 0.75명"))
            self.assertFalse(story.data_year_in("지금 한국은 1980년 일본 수준"))
            with_year = story.hook_score(f"{today - 2}년 한국 출산율 0.75명, 일본의 절반입니다")
            without = story.hook_score("한국 출산율 0.75명, 일본의 절반입니다")
            self.assertEqual(with_year, without - story.YEAR_HOOK_PENALTY)
        with lang.using("vi"):
            # mốc năm QUÁ KHỨ để so vẫn là con số: hook "bằng Hàn Quốc năm 1991" không mất điểm
            past = story.hook_score("Việt Nam hôm nay mới bằng Hàn Quốc năm 1991 về điện.")
            only_year = story.hook_score(f"Việt Nam năm {today - 2} và điện năng của Hàn Quốc.")
            self.assertGreater(past, only_year)

    def test_learning_measures_hooks_with_and_without_the_data_year(self):
        today = date.today().year
        with lang.using("vi"):
            f = learning.features(f"Năm {today - 1}, Việt Nam đứng thứ 91.", "Bản đồ thế giới: CO2", WB_SOURCE)
            g = learning.features("Việt Nam đứng thứ 91 về CO2.", "Bản đồ thế giới: CO2", WB_SOURCE)
            h = learning.features(f"Năm {today - 1}, sao lớn nuốt sao nhỏ.", "Sao", "ScienceDaily")
        self.assertEqual((f["hook_nam"], g["hook_nam"]), ("co", "khong"))
        self.assertNotIn("hook_nam", h)                     # bài báo: không xét
        self.assertIn("hook_nam", learning.FEATURE_TYPES)


if __name__ == "__main__":
    unittest.main()
