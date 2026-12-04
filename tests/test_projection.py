"""Ước tính năm nay + dự báo của Liên Hợp Quốc trong ý tưởng bản đồ OWID (owid.projection_lines, 04/12/2026) và hai cổng:
claims.projection_problems (câu nhắc năm dự báo phải nói "dự báo/ước tính") và cổng "nói như dự báo" không bắt nhầm."""
import logging
import unittest

from src import claims, crew, lang, learning, story
from src.sources import owid

THIS_YEAR = 2026
FOCUS = ["VNM", "KOR"]


def names(language):
    out = {f"C{i:03d}": f"Nước {i}" for i in range(120)}
    out.update(VNM="Việt Nam" if language == "vi" else "베트남", KOR="Hàn Quốc" if language == "vi" else "한국")
    return out


def tables():
    est, proj = {}, {}
    for i in range(120):
        for y in range(2013, 2024):
            est[(f"C{i:03d}", y)] = 20 + i * 0.3 + (y - 2013) * 0.1
        for y in (2024, 2025, 2026, 2030, 2050):
            proj[(f"C{i:03d}", y)] = 20 + i * 0.3 + (y - 2013) * 0.1
    for y in range(2013, 2024):
        est[("VNM", y)] = 30 + (y - 2013) * 0.24
        est[("KOR", y)] = 38 + (y - 2013) * 0.65
    proj.update({("VNM", 2026): 33.904, ("VNM", 2030): 35.686, ("VNM", 2050): 40.23,
                 ("KOR", 2026): 46.186, ("KOR", 2030): 48.473, ("KOR", 2050): 56.723})
    return est, proj


CHART = {"slug": "median-age", "kind": "map", "name": "Tuổi trung vị của dân số", "unit": "tuổi",
         "projection": [2030, 2050]}


def build(language, with_proj=True):
    est, proj = tables()
    with lang.using(language):
        chart = dict(CHART, name="인구 중위연령", unit="세") if language == "ko" else CHART
        focus = ["KOR", "VNM"] if language == "ko" else FOCUS     # kênh Hàn neo Hàn Quốc
        return owid.build_map(chart, est, names(language), focus, THIS_YEAR, proj if with_proj else None)


class BuildTest(unittest.TestCase):
    def test_summary_gets_estimate_and_projections_with_world_rank(self):
        item = build("vi")
        lines = item["summary"].split("\n")
        self.assertTrue(lines[0].startswith("Chỉ số: Tuổi trung vị"))
        self.assertTrue(lines[1].startswith(owid.PROJ_MARK["vi"]))
        self.assertIn("số thực đo đến năm 2023", lines[1])
        self.assertTrue(lines[2].startswith("• Năm 2026 (ước tính): Việt Nam 33,9 tuổi, cao thứ"))
        self.assertTrue(lines[4].startswith("• Năm 2050 (dự báo): Việt Nam 40,2 tuổi"))
        self.assertIn("Hàn Quốc 56,7 tuổi", lines[4])
        with lang.using("vi"):
            self.assertEqual(owid.parse_projection(item["summary"]), {"observed": 2023, "years": {2026, 2030, 2050}})
        self.assertTrue(item["url"].endswith("&un_proj=2026"))              # góc mới, khác bản đồ số thực đo đã làm
        plain = build("vi", with_proj=False)
        self.assertNotIn(owid.PROJ_MARK["vi"], plain["summary"])
        self.assertNotIn("un_proj", plain["url"])

    def test_korean_channel(self):
        item = build("ko")
        with lang.using("ko"):
            proj = owid.parse_projection(item["summary"])
        self.assertEqual(proj["observed"], 2023)
        self.assertEqual(proj["years"], {2026, 2030, 2050})
        self.assertIn("• 2050년(전망): 한국 56.7세", item["summary"])

    def test_years_before_the_last_measured_year_are_not_projections(self):
        est, proj = tables()
        with lang.using("vi"):
            lines = owid.projection_lines(CHART, proj, names("vi"), FOCUS, 2026, THIS_YEAR)
        self.assertEqual(len(lines), 3)                                      # đầu mục + 2030 + 2050 (2026 đã đo)
        with lang.using("vi"):
            self.assertEqual(owid.projection_lines(CHART, {}, names("vi"), FOCUS, 2023, THIS_YEAR), [])


class GateTest(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.WARNING)
        self.addCleanup(logging.disable, logging.NOTSET)

    def test_projection_years_must_be_called_projections(self):
        summary = build("vi")["summary"]
        with lang.using("vi"):
            bad = claims.projection_problems(["Năm 2050, người Việt Nam có tuổi trung vị 40,2 tuổi."], summary)
            self.assertEqual(len(bad), 1)
            self.assertEqual(learning.kind_of(bad[0]), "du_bao_thieu")
            for ok in ("Liên Hợp Quốc dự báo năm 2050 tuổi trung vị Việt Nam là 40,2.",
                       "Ước tính năm 2026, Việt Nam 33,9 tuổi.",
                       "Năm 2023, tuổi trung vị Việt Nam là 32,4."):                  # năm thực đo: không xét
                self.assertEqual(claims.projection_problems([ok], summary), [], ok)
            self.assertEqual(claims.projection_problems(["Năm 2050, 40,2 tuổi."], build("vi", False)["summary"]), [])
            script = {"scenes": [{"voice": "Năm 2050, Hàn Quốc 56,7 tuổi."}]}
            self.assertIn("du_bao_thieu", {learning.kind_of(p) for p in crew.content_problems(script, summary)})

    def test_future_wording_gate_allows_real_projection_sentences(self):
        with_proj, plain = build("vi")["summary"], build("vi", False)["summary"]
        line = "Từ năm 2023, tuổi trung vị Việt Nam sẽ tăng lên 40,2 tuổi vào năm 2050."
        with lang.using("vi"):
            self.assertFalse([p for p in claims.wording_problems([line], with_proj) if "nói như dự báo" in p])
            self.assertTrue([p for p in claims.wording_problems([line], plain) if "nói như dự báo" in p])
            # câu toàn năm đã ghi nhận vẫn bị bắt dù có mục dự báo
            self.assertTrue([p for p in claims.wording_problems(["Năm 2023 sẽ đạt 32,4 tuổi."], with_proj)
                             if "nói như dự báo" in p])

    def test_korean_gates(self):
        summary = build("ko")["summary"]
        with lang.using("ko"):
            self.assertTrue(claims.projection_problems(["2050년 한국 중위연령은 56.7세예요."], summary))
            self.assertEqual(claims.projection_problems(["유엔 전망으로 2050년 한국은 56.7세예요."], summary), [])
            line = "2023년부터 한국 중위연령은 2050년 56.7세가 될 것으로 전망돼요."
            self.assertFalse([p for p in claims.wording_problems([line], summary) if "nói như dự báo" in p])


class CurrentYearTest(unittest.TestCase):
    def test_current_year_is_fresh_not_stale(self):
        from datetime import date
        this = date.today().year
        self.assertFalse(story.data_year_in(f"Năm {this}, Liên Hợp Quốc ước tính 46,2 tuổi."))
        self.assertTrue(story.data_year_in(f"Năm {this - 1}, Hàn Quốc 0,8 con."))


if __name__ == "__main__":
    unittest.main()
