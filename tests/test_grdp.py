"""Dạng video "một tỉnh ngang cả một nước" (src/sources/grdp.py, 05/12/2026): dữ liệu niên giám, quy đổi USD cùng năm,
ghép nước trong ±10%, xoay vòng theo tỉnh, và cổng chặn câu "tỉnh ≈ nước" sai."""
import unittest
from datetime import date
from unittest import mock

from src import lang, learning
from src.sources import datatable, grdp

HCMC = "VNP:TP. Hồ Chí Minh"
YEARS = range(2020, 2026)


class DataFileTest(unittest.TestCase):
    """assets/data/vn_grdp.json (tools/build_vn_grdp.py) — số chốt đối chiếu tay với Niên giám thống kê 2025."""

    def test_vietnam_yearbook_numbers(self):
        d = grdp.vn_data()
        self.assertEqual(len(d["hist"]), 34)
        self.assertEqual(set(d["hist"][HCMC]), set(YEARS))
        # Biểu 43: 215,3 triệu đồng/người; Biểu 6: 13.803,8 nghìn người -> ~2.972 nghìn tỷ đồng
        self.assertAlmostEqual(d["hist"][HCMC][2025] / 1e12, 215.3 * 13803.8 / 1e3, places=3)
        self.assertEqual(d["status"], {2024: "sơ bộ", 2025: "ước tính"})
        for y in YEARS:            # tổng 34 tỉnh khớp cả nước (đo: lệch 0,1-1,0%)
            total = sum(h[y] for h in d["hist"].values())
            self.assertLess(abs(total / d["national"][y] - 1), 0.02, y)


# GDP USD giả (tỷ USD) + tỷ giá giả: đủ để kiểm phép tính mà không gọi World Bank
def _usd(values: dict, years=YEARS) -> dict:
    return {iso: {y: v * 1e9 for y in years} for iso, v in values.items()}


HOME_LCU = {"VNM": {y: 500e9 * 25000 for y in YEARS}}
COUNTRIES = {"VNM": 500, "LKA": 110, "MMR": 80, "KWT": 160, "MNG": 26, "BRN": 15, "LAO": 18}


class MathTest(unittest.TestCase):
    def test_conversion_is_world_bank_factor(self):
        rate = grdp.conversion({2024: 11_510_328.9e9}, {2024: 476.3245728e9})
        self.assertAlmostEqual(rate[2024], 24_164.9, delta=0.5)        # = PA.NUS.FCRF 2024 của World Bank

    def test_nearest_within_tolerance_only(self):
        pool = {"LKA": 110e9, "KWT": 160e9}
        self.assertEqual(grdp.nearest(119e9, pool)[0], "LKA")           # lệch 7,6%
        self.assertIsNone(grdp.nearest(140e9, pool))                    # 21% / 12,5% -> không nước nào
        self.assertEqual(grdp.neighbors(119e9, pool), (("KWT", 160e9), ("LKA", 110e9)))

    def test_year_needs_every_province_rate_and_comparators(self):
        hist = {"A": {2024: 1, 2025: 2}, "B": {2024: 1}}
        usd = _usd({c: 1 for c in "CDEFGHIJKL"})
        self.assertEqual(grdp.pick_year(hist, {2024: 1, 2025: 1}, usd, list("CDEFGHIJKL")), 2024)   # B thiếu 2025
        hist["B"][2025] = 1
        self.assertEqual(grdp.pick_year(hist, {2024: 1, 2025: 1}, usd, list("CDEFGHIJKL")), 2025)
        self.assertIsNone(grdp.pick_year(hist, {2024: 1, 2025: 1}, usd, list("CDEFGHIJKL"), min_year=2026))
        self.assertEqual(grdp.pick_year(hist, {2024: 1}, usd, list("CDEFGHIJKL")), 2024)            # 2025 thiếu tỷ giá

    def test_candidates_biggest_first_and_top_limited(self):
        hist = {"P1": {2025: 119e9 * 25000}, "P2": {2025: 60e9 * 25000}, "P3": {2025: 27e9 * 25000},
                "P4": {2025: 15.5e9 * 25000}}
        pool = {c: v * 1e9 for c, v in COUNTRIES.items() if c != "VNM"}
        got = grdp.candidates(hist, 2025, 25000, pool, top=3)
        self.assertEqual([c for c, _, _ in got], ["P1", "P3"])          # P2 (60) không có nước ±10%; P4 ngoài top 3
        self.assertEqual(got[0][2][0], "LKA")


def _vn_fixture():
    """vn_data thật (34 tỉnh) + World Bank giả: TP.HCM 2025 ~119 tỷ USD (tỷ giá 25.000)."""
    data = grdp.vn_data()
    rate = {y: 25000.0 for y in YEARS}
    return data, rate, _usd(COUNTRIES)


class IdeaTest(unittest.TestCase):
    def test_idea_has_pair_map_table_and_rotation_key(self):
        data, rate, usd = _vn_fixture()
        pool = {c: s[2025] for c, s in usd.items() if c != "VNM"}
        cands = grdp.candidates(data["hist"], 2025, rate[2025], pool)
        self.assertEqual(cands[0][0], HCMC)
        item = grdp.build_idea(data, 2025, rate, usd, "VNM", cands[0], cands[1:])
        s = item["summary"]
        self.assertIn("Kinh tế TP.HCM năm 2025 ngang cả nước Sri Lanka", item["title"])
        self.assertIn("tương đương Sri Lanka năm 2025", s)
        self.assertIn("(ước tính)", s)
        world = datatable.parse_world_table(s)                          # bản đồ 34 tỉnh tô bằng số USD
        self.assertEqual(world["year"], 2025)
        self.assertEqual(len(world["items"]), 35)                       # 34 tỉnh + cả nước
        self.assertEqual(datatable.url_key(item["url"]), ("grdp", grdp.key_of(HCMC, 2025)))
        self.assertTrue(datatable.anchored({"title": item["title"], "summary": s}))   # có "Việt Nam" ở đầu tóm tắt
        # phần máy đọc lại (bảng cổng so sánh) đứng SAU bảng bản đồ -> agent Sản xuất không thấy
        self.assertNotIn(grdp.GRDP_TABLE, datatable.before_world_table(s))
        table = grdp.parse_table(s)
        self.assertAlmostEqual(table["values"]["LKA"], 110)
        self.assertEqual(table["tolerance"], 0.10)

    def test_kosis_url_with_grdp_key_is_its_own_group(self):
        url = grdp.KR_URL + "#grdp=" + grdp.key_of("KR-41", 2025)
        self.assertEqual(datatable.url_key(url), ("grdp", "KR-41-2025"))

    def test_fetch_rotates_provinces_and_waits_for_min_year(self):
        data, _, usd = _vn_fixture()
        lcu = {"VNM": {y: usd["VNM"][y] * 25000 for y in YEARS}}
        cfg = {"per_day": 1, "comparators": list(COUNTRIES)}
        with mock.patch.object(grdp, "vn_data", return_value=data), \
                mock.patch.object(grdp, "wb_series", side_effect=lambda code, isos, start: lcu if code == grdp.WB_LCU
                                  else usd), \
                mock.patch.object(lang, "code", return_value="vi"):
            first = grdp.fetch_grdp(cfg, date(2026, 12, 5))
            self.assertEqual(len(first), 1)
            used = {grdp.key_of(HCMC, 2025): "2026-12-05T00:00:00"}
            second = grdp.fetch_grdp({**cfg, "used": used}, date(2026, 12, 6))
            self.assertNotEqual(second[0]["url"], first[0]["url"])
            self.assertEqual(grdp.fetch_grdp({**cfg, "min_year": 2026}, date(2026, 12, 6)), [])


class GateTest(unittest.TestCase):
    def setUp(self):
        data, rate, usd = _vn_fixture()
        pool = {c: s[2025] for c, s in usd.items() if c != "VNM"}
        cands = grdp.candidates(data["hist"], 2025, rate[2025], pool)
        self.summary = grdp.build_idea(data, 2025, rate, usd, "VNM", cands[0], cands[1:])["summary"]

    def check(self, text):
        return grdp.pair_problems([text], self.summary)

    def test_listed_pair_passes(self):
        self.assertEqual(self.check("Năm 2025, TP.HCM ngang cả nền kinh tế Sri Lanka."), [])
        self.assertEqual(self.check("Thành phố Hồ Chí Minh đã lớn hơn cả Myanmar."), [])

    def test_wrong_pairs_are_caught(self):
        wrong = self.check("TP.HCM ngang cả nền kinh tế Kuwait.")
        self.assertTrue(wrong and wrong[0].startswith("so sánh quy mô sai"), wrong)
        self.assertEqual(learning.kind_of(wrong[0]), "so_sanh")         # bộ tự học xếp đúng loại
        self.assertTrue(self.check("TP.HCM lớn hơn Kuwait.")[0].startswith("so sánh quy mô ngược chiều"))
        self.assertTrue(self.check("TP.HCM tương đương cả nước Cuba.")[0].startswith("so sánh quy mô không có căn cứ"))

    def test_sentence_without_province_name(self):
        # bản nháp thật 05/12/2026: "Quy mô này ngang ngửa cả nền kinh tế Sri Lanka" (đại từ thay TP.HCM)
        self.assertEqual(self.check("Quy mô này ngang ngửa cả nền kinh tế Sri Lanka 110 tỷ USD."), [])
        self.assertEqual(self.check("Quy mô của một tỉnh ngang ngửa cả Brunei."), [])        # Phú Thọ ~15,5
        wrong = self.check("Quy mô ấy ngang cả nước Kuwait.")
        self.assertTrue(wrong and wrong[0].startswith("so sánh quy mô sai"), wrong)
        self.assertEqual(self.check("Kinh tế thành phố vẫn nhỏ hơn Kuwait."), [])            # không phải câu "ngang"
        self.assertEqual(self.check("Việt Nam ngang Philippines về dân số."), [])            # câu về cả nước

    def test_shares_and_split_sentences_are_not_comparisons(self):
        self.assertEqual(self.check("TP.HCM bằng 23,1% nền kinh tế Việt Nam."), [])
        self.assertEqual(self.check("Tính bằng USD, TP.HCM có 119 tỷ, còn Kuwait 160 tỷ."), [])

    def test_not_a_grdp_idea(self):
        self.assertEqual(grdp.pair_problems(["TP.HCM ngang Kuwait."], "Việt Nam theo năm: 2020: 1."), [])


class GateKoTest(unittest.TestCase):
    SUMMARY = ("시도·국가별 경제 규모 2024 (억 달러; 같은 수준 = 차이 ≤ 10%; 비교 문장 검사용): 노르웨이 5,009; 경기 4,778;"
               " 베트남 4,763; 덴마크 4,245; 말레이시아 4,222; 서울 4,218.")

    def test_korean_sentences(self):
        with lang.using("ko"):
            check = lambda t: grdp.pair_problems([t], self.SUMMARY)
            self.assertEqual(check("경기도 경제는 베트남 전체와 맞먹는 규모예요."), [])
            self.assertEqual(check("노르웨이보다 경기도가 작아요."), [])
            self.assertTrue(check("서울 경제는 노르웨이와 비슷해요.")[0].startswith("so sánh quy mô sai"))
            self.assertTrue(check("경기도는 노르웨이보다 커요.")[0].startswith("so sánh quy mô ngược chiều"))


if __name__ == "__main__":
    unittest.main()
