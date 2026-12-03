"""Cổng số liệu sau đợt kiểm tra 03/12/2026: chữ Hàn, dấu nhóm nghìn, bậc đơn vị, khớp lỏng của cổng chống bịa số.

Mỗi test là một lỗ đã tái hiện được bằng code trước khi sửa (cổng cho qua số sai / không chạy ở kênh Hàn).

    python -m unittest tests.test_number_gates -v
"""
import unittest

from src import claims, crew, lang
from src.utils import number_values, similarity, title_tokens

say = lambda *lines: {"scenes": [{"voice": line} for line in lines]}


class KoreanTextTest(unittest.TestCase):
    def test_years_glued_to_hangul_are_counted(self):
        # \b không có giữa "4" và "년" (chữ Hàn là ký tự \w) -> trước đây ra tập rỗng, cổng MAX_SPOKEN_YEARS vô hiệu
        got = crew.spoken_years(say("1990년 2000년 2010년 2020년, 2024년에 2025년까지"))
        self.assertEqual(got, {"1990", "2000", "2010", "2020", "2024", "2025"})
        self.assertGreater(len(got), crew.MAX_SPOKEN_YEARS)
        # số đếm có dấu nhóm / số thập phân không phải năm
        self.assertEqual(crew.spoken_years(say("1,950명, 1.950 người, chỉ số 2020.5")), set())
        self.assertEqual(crew.spoken_years(say("Năm 1990 và 2024.")), {"1990", "2024"})

    def test_korean_titles_have_keywords(self):
        self.assertEqual(similarity("한국 vs 일본 평균 수명 비교", "한국 vs 일본 평균 수명 비교"), 1.0)
        self.assertEqual(similarity("한국의 출산율, 세계 꼴찌", "한국 출산율 세계 꼴찌"), 1.0)     # bỏ trợ từ 의
        self.assertLess(similarity("한국 출산율 세계 꼴찌", "일본 GDP 세계 3위"), 0.55)
        self.assertIn("인구", title_tokens("인구가 줄어드는 나라"))
        # kênh Việt giữ nguyên luật cũ (từ ≤ 2 ký tự Latin bị bỏ)
        self.assertEqual(title_tokens("Tuổi thọ Việt Nam và Hàn Quốc"), {"tuoi", "tho", "viet", "nam", "han", "quoc"})


class GroupSeparatorTest(unittest.TestCase):
    def test_a_separator_needs_three_digits_after_it(self):
        self.assertEqual(number_values("1.3"), {1.3})              # không còn đọc thành 13
        self.assertEqual(number_values("1,3"), {1.3})
        self.assertEqual(number_values("2.462"), {2.462, 2462.0})  # mơ hồ thật: giữ cả hai cách đọc
        self.assertEqual(number_values("1,234.5"), {1234.5})
        self.assertEqual(number_values("2.549,55"), {2549.55})
        self.assertEqual(number_values("1.234.567"), {1234567.0})
        self.assertEqual(number_values("4,90"), {4.9})


class ScaleTest(unittest.TestCase):
    def test_ten_times_errors_are_caught(self):
        with lang.using("ko"):
            self.assertTrue(claims.scale_problems(["130억 년 전"], "about 1.3 billion years ago"))
            self.assertEqual(claims.scale_problems(["13억 년 전"], "about 1.3 billion years ago"), [])
            self.assertTrue(claims.scale_problems(["인구 5천만 명"], "population 5 million"))
            self.assertEqual(claims.scale_problems(["인구 5천만 명"], "population 50 million"), [])
        self.assertTrue(claims.scale_problems(["13 tỷ USD"], "đạt 1,3 tỷ USD"))
        self.assertEqual(claims.scale_problems(["1,3 tỷ USD"], "đạt 1,3 tỉ USD"), [])
        self.assertEqual(claims.scale_problems(["so sánh 2 tỉ lệ"], "2 billion"), [])

    def test_scale_gate_reads_the_full_article(self):
        # tóm tắt RSS không có câu chứa số lớn — chỉ toàn văn có
        with lang.using("ko"):
            got = crew.content_problems(say("130억 년 전 은하입니다."), "은하 발견", "formed 1.3 billion years ago")
        self.assertTrue(any("lệch bậc" in p for p in got))


class UnsourcedLooseMatchTest(unittest.TestCase):
    SRC = "Năm 2020, tỷ lệ là 2%, có 5 nhóm. Mỗi 100 người có 1 bác sĩ."

    def test_round_numbers_built_from_any_source_digit_are_caught(self):
        # trước 03/12/2026: bỏ số 0 ở đuôi -> "2000%", "50000", "1000000" đều khớp "2", "5", "1" của nguồn
        bad = say("Tăng 2000%, gấp 50000 lần, ảnh hưởng 1000000 người.")
        self.assertEqual(crew.unsourced_numbers(bad, {}, self.SRC), ["2000%", "50000", "1000000"])

    def test_real_unit_conversions_still_pass(self):
        idea = {"summary": "폭염 사망 54만 명; GDP 1.3 trillion; khoảng cách 259억 km; dân số 20,000,000"}
        ok = say("Có 540.000 người tử vong.", "GDP đạt 1.300 tỷ USD.", "Tàu cách 25 tỷ 900 triệu km.",
                 "Dân số 20 triệu người.")
        self.assertEqual(crew.unsourced_numbers(ok, idea, ""), [])
        with lang.using("ko"):
            self.assertEqual(crew.unsourced_numbers(say("130억 살 블랙홀입니다."), {},
                                                    "a 13-billion-year-old cosmic relic"), [])

    def test_per_hundred_phrasing_is_not_a_number_claim(self):
        src = "The global average is 23%."
        self.assertEqual(crew.unsourced_numbers(say("Cứ 100 người lớn thì có 23 người thấy cô đơn."), {}, src), [])
        with lang.using("ko"):
            self.assertEqual(crew.unsourced_numbers(say("1,000명당 23명입니다."), {}, src), [])
        # nhưng "gấp 100 lần" vẫn phải có trong nguồn
        self.assertEqual(crew.unsourced_numbers(say("Gấp 100 lần."), {}, src), ["100"])

    def test_invented_regional_figure_is_caught(self):
        # ca thật kịch bản #4 kênh Hàn (OWID): nguồn không hề nhắc Nam Mỹ, cổng cũ cho qua vì nguồn có chữ số "5"
        src = "Electricity demand per person has tripled in Asia since 2000; elsewhere it barely changed. 15 countries."
        with lang.using("ko"):
            self.assertEqual(crew.unsourced_numbers(say("남미 50% 증가, 유럽은 정체됐습니다."), {}, src), ["50%"])


if __name__ == "__main__":
    unittest.main()
