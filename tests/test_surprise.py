"""Đề xuất sau bản phân tích YouTube Studio (03/12/2026): độ bất ngờ của thứ hạng (src/surprise.py), câu kết không
theo khuôn (story.ending_repeat_problem), khuyên trá hình bằng câu hỏi (claims.advice_problems), bình luận đầu tiên có
con số (publish/first_comment), đặc điểm tự học mới (learning.features)."""
import json
import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src import claims, crew, db, lang, learning, story, surprise
from src.analysis import learned
from src.publish import first_comment
from src.sources import datatable
from tests.test_stage1 import CFG, script

VI_MAP = ("Chỉ số: Lượng CO2 thải ra bình quân mỗi người (tấn). Nguồn: Our World in Data. Năm 2025: có số của 212 nước"
          " và vùng lãnh thổ.\nViệt Nam: 3,69 tấn — cao thứ 91 trên 212 nước và vùng lãnh thổ (cao hơn 57% số nơi có"
          " số liệu).\n5 nơi cao nhất: 1. Qatar — 31,5 tấn.\nSố liệu từng nước năm 2025: Qatar 31,5; Việt Nam 3,69.")
VI_LOW = ("Chỉ số: Tỷ lệ điện tái tạo (%). Nguồn: World Bank Open Data, mã X.\nViệt Nam: 9,7% — thấp thứ 46 trên 194"
          " nước và vùng lãnh thổ (tức cao thứ 149).")
VI_RACE = ("Chỉ số: Sản lượng điện mặt trời (TWh). Nguồn: Our World in Data. Cuộc đua giữa 10 nước.\nHạng thế giới thật"
           " năm 2025: Việt Nam thứ 16 trong 90 nước và vùng lãnh thổ có số liệu. Hạng 10 của Việt Nam trong cuộc đua"
           " chỉ là hạng trong nhóm.")
VI_PAIR = "Chỉ số: GDP bình quân đầu người (USD). Nguồn: World Bank.\nViệt Nam theo năm: 2020: 3.500; 2025: 5.066."
KO_MAP = ("지표: 산림 면적 비율(%). 출처: World Bank Open Data, 코드 AG.LND.FRST.ZS. 2024년: 209개 국가·지역 수치 있음.\n"
          "한국: 64.4% — 209개 국가·지역 중 높은 순으로 23위 (수치가 있는 곳의 89%보다 높음).\n"
          "일본: 68.3% — 209개 국가·지역 중 높은 순으로 20위.\n국가별 수치 2024: 한국 64.4; 일본 68.3.")
KO_LOW = ("지표: 합계출산율(명). 출처: World Bank Open Data.\n한국: 0.75명 — 215개 국가·지역 중 낮은 순으로 2위"
          " (높은 순으로 214위).")
KO_RACE = "지표: 태양광 발전량(TWh). 출처: Our World in Data.\n2025년 실제 세계 순위: 한국은 수치가 있는 90개 국가·지역 중 11위."


class Quiet(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.WARNING); self.addCleanup(logging.disable, logging.NOTSET)


class HomeRankTest(Quiet):
    def test_reads_world_rank_of_the_viewers_country(self):
        with lang.using("vi"):
            self.assertEqual(datatable.home_rank(VI_MAP), (91, 212))
            self.assertEqual(datatable.home_rank(VI_LOW), (149, 194))     # nửa dưới bảng: hạng từ cao xuống
            self.assertEqual(datatable.home_rank(VI_RACE), (16, 90))      # cuộc đua: hạng THẾ GIỚI, không phải hạng nhóm
            self.assertIsNone(datatable.home_rank(VI_PAIR))               # bảng hai nước: không có hạng
            self.assertIsNone(datatable.home_rank(KO_MAP))                # tóm tắt tiếng Hàn không phải của kênh Việt
        with lang.using("ko"):
            self.assertEqual(datatable.home_rank(KO_MAP), (23, 209))
            self.assertEqual(datatable.home_rank(KO_LOW), (214, 215))
            self.assertEqual(datatable.home_rank(KO_RACE), (11, 90))

    def test_indicator_name(self):
        self.assertEqual(datatable.indicator_name(VI_MAP), "Lượng CO2 thải ra bình quân mỗi người")
        self.assertEqual(datatable.indicator_name(KO_MAP), "산림 면적 비율")
        self.assertEqual(datatable.indicator_name("Chỉ số: Chỉ số phát triển con người (HDI) (điểm). Nguồn: UNDP."),
                         "Chỉ số phát triển con người (HDI)")
        self.assertEqual(datatable.indicator_name("Bài báo không có dòng chỉ số"), "")


class EstimateTest(Quiet):
    IDEAS = [{"id": 1, "summary": KO_MAP}, {"id": 2, "summary": KO_LOW}, {"id": 3, "summary": "bài báo"},
             {"id": 4, "summary": KO_RACE}]

    def run_with(self, answer):
        calls = []

        def fake(description, expected):
            calls.append(description)
            if isinstance(answer, Exception):
                raise answer
            return answer
        with lang.using("ko"):
            return surprise.estimate(self.IDEAS, run=fake), calls

    def test_gap_and_levels_are_computed_by_code(self):
        # người Hàn tưởng rừng của mình ở khoảng hạng 120 (thật 23) -> bất ngờ; sinh suất: đúng như báo chí nói
        got, calls = self.run_with(json.dumps([{"id": 1, "guess": 120, "quen": False},
                                               {"id": 2, "guess": 215, "quen": True},
                                               {"id": 4, "guess": 14, "quen": False}]))
        self.assertEqual(len(calls), 1)                             # MỘT lượt model cho cả lô
        self.assertNotIn("[3]", calls[0])                           # bài báo không có hạng: không hỏi
        self.assertEqual(got[1]["level"], "cao")
        self.assertAlmostEqual(got[1]["gap"], round(97 / 209, 3))
        self.assertEqual(got[2]["level"], "thap")
        self.assertEqual(got[4]["level"], "thap")                   # lệch 3/90 < 10%
        self.assertNotIn(3, got)

    def test_model_answer_shapes_and_failures(self):
        wrapped = json.dumps({"items": [{"id": "1", "guess": "300", "quen": False}]})
        got, _ = self.run_with(wrapped)
        self.assertEqual(got[1]["guess"], 209)                      # kẹp vào [1, số nước]
        by_id = json.dumps({"1": {"guess": 60, "quen": False}})
        self.assertEqual(self.run_with(by_id)[0][1]["level"], "vua")   # |60-23|/209 = 0,18
        self.assertEqual(self.run_with("không phải JSON")[0], {})
        self.assertEqual(self.run_with(RuntimeError("503"))[0], {})   # lỗi model: như chưa có tính năng
        self.assertEqual(surprise.estimate([{"id": 3, "summary": "bài báo"}], run=lambda *a: 1 / 0), {})

    def test_points_hint_and_stored_scores(self):
        high = {"rank": 23, "total": 209, "guess": 120, "quen": False, "gap": 0.46, "level": "cao"}
        self.assertGreater(surprise.points(high), 0)
        self.assertLess(surprise.points({"level": "thap"}), 0)
        self.assertEqual(surprise.points(None), 0)
        with lang.using("ko"):
            h = surprise.hint(high)
        self.assertIn("CAO hơn", h)
        self.assertIn("23/209", h)
        self.assertNotIn("120", h)            # con số đoán không có trong nguồn: đưa cho Biên kịch là mời bịa số
        self.assertIn("đừng mở bằng kết luận quen", surprise.hint({"level": "thap"}))
        self.assertEqual(surprise.hint({"level": "vua"}), "")
        self.assertEqual(surprise.of_scores({"total": 20, "surprise": high}), high)
        self.assertEqual(surprise.of_scores({"total": 20}), {})
        self.assertEqual(surprise.of_scores("hỏng"), {})


class EndingTest(Quiet):
    def test_korean_formula_ending_is_one_shape(self):
        # ca thật kênh Hàn: 15/20 câu kết "<số>, <danh từ>입니다."
        with lang.using("ko"):
            seen = ["0.75명, 214위 한국의 숫자입니다.", "15억 배 블랙홀, 우주의 비밀입니다.", "2위 한국 기대수명의 기록입니다."]
            self.assertEqual({story.ending_key(e) for e in seen}, {"…입니다"})
            s = {"scenes": [{"voice": "x"}] * 3 + [{"voice": "194개국 중 75위, 한국 태양광의 현주소입니다."}]}
            self.assertIn("lặp khuôn", story.ending_repeat_problem(s, seen))
            self.assertEqual(story.ending_repeat_problem(s, seen[:1]), "")          # trùng 1 lần là ngẫu nhiên
            q = {"scenes": [{"voice": "x"}] * 3 + [{"voice": "214위, 이 순위는 앞으로 바뀔까요?"}]}
            self.assertEqual(story.ending_repeat_problem(q, seen), "")
            self.assertEqual(story.ending_key("10년 뒤엔 몇 위일까요?"), "몇 위일까요?")

    def test_vietnamese_repeated_question_tail(self):
        with lang.using("vi"):
            recent = ["Hạng 91, theo bạn là cao hay thấp?", "Hạng 20 trên 181, theo bạn cao hay thấp?"]
            s = script()
            s["scenes"][-1]["voice"] = "Hạng 16 — bạn thấy cao hay thấp?"
            got = crew.script_problems(s, CFG, recent_endings=recent)
            self.assertIn("cau_ket_lap", {learning.kind_of(p) for p in got}, got)
            self.assertEqual(crew.script_problems(script(), CFG, recent_endings=recent), [])
            # cổng cuối (chỉ lỗi chặn) không giữ kịch bản vì câu kết
            self.assertEqual(crew.script_problems(s, CFG, include_soft=False, recent_endings=recent), [])

    def test_recent_endings_from_db(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(db, "DB_PATH", Path(tmp) / "t.db"):
            con = db.connect()
            try:
                for body in ("- voice: Mở\n- voice: Kết cũ\n", "- voice: Mở 2\n- voice: Kết mới?\n", "hỏng: ["):
                    db.save_script(con, None, [], body)
                self.assertEqual(db.recent_endings(con), ["Kết mới?", "Kết cũ"])
            finally:
                con.close()


class AdviceQuestionTest(Quiet):
    def test_health_money_choices_asked_as_questions_are_advice(self):
        with lang.using("vi"):
            bad = ["Bạn có chi 315 USD để giảm 65% cholesterol mà không cần tiêm?",          # kịch bản #109
                   "Bạn chọn thức khuya hay muốn giảm 70% nguy cơ nghỉ hưu?"]                # kịch bản #111
            for text in bad:
                got = claims.advice_problems([text])
                self.assertTrue(got, text)
                self.assertEqual(learning.kind_of(got[0]), "loi_khuyen")
            ok = ["Vị trí thứ 16, bạn có tin Việt Nam sẽ làm tốt hơn?", "Bạn ăn bao nhiêu kg hải sản mỗi năm?",
                  "Bạn có chi tiết nào bất ngờ không?", "Bạn chọn thức khuya hay dậy sớm."]   # câu khẳng định: luật cũ xét
            for text in ok:
                self.assertEqual(claims.advice_problems([text]), [], text)
        with lang.using("ko"):
            self.assertTrue(claims.advice_problems(["315달러를 내고 이 약을 선택하시겠어요?"]))
            self.assertEqual(claims.advice_problems(["214위, 이 순위는 앞으로 바뀔까요?"]), [])


class FirstCommentRankTest(Quiet):
    def test_question_names_the_rank_and_offers_two_choices(self):
        with lang.using("vi"):
            texts = [first_comment.text_for({"id": k, "script_id": 5}, "Our World in Data", "Bản đồ", VI_MAP)
                     for k in range(3)]
        self.assertEqual(len(set(texts)), 3)                               # xoay vòng, không thành khuôn
        self.assertTrue(all("91/212" in t for t in texts), texts)
        self.assertIn("lượng CO2 thải ra bình quân mỗi người", texts[0])   # chữ thường giữa câu
        self.assertIn("cao hay thấp", texts[0])
        with lang.using("ko"):
            t = first_comment.text_for({"id": 0, "script_id": 5}, "World Bank", "세계 지도", KO_MAP)
        self.assertIn("209개 국가·지역 중 23위", t)
        self.assertIn("높은가요, 낮은가요", t)

    def test_falls_back_without_a_rank(self):
        summary = VI_MAP.replace("— cao thứ 91 trên 212", "— đứng giữa bảng")
        with lang.using("vi"):
            t = first_comment.text_for({"id": 0, "script_id": 5}, "OWID", "Bản đồ", summary)
        self.assertIn("Thứ hạng của Việt Nam trên bản đồ thế giới", t)


class FeaturesTest(Quiet):
    def test_ending_and_surprise_features(self):
        scores = json.dumps({"total": 20, "surprise": {"level": "cao", "rank": 23, "total": 209, "guess": 120}})
        with lang.using("ko"):
            f = learning.features("209개국 중 23위", "세계 지도: 산림", "World Bank Open Data",
                                  ending="23위, 예상보다 높았나요?", scores=scores)
        self.assertEqual((f["ket"], f["bat_ngo"]), ("hoi", "cao"))
        f = learning.features("Mở", "Bài", "ScienceDaily", ending="Kết thúc.", scores=None)
        self.assertEqual(f["ket"], "khang_dinh")
        self.assertNotIn("bat_ngo", f)
        self.assertNotIn("ket", learning.features("Mở", "Bài", "ScienceDaily"))    # gọi kiểu cũ vẫn chạy

    def test_preferences_learn_the_new_features(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(db, "DB_PATH", Path(tmp) / "t.db"), \
                mock.patch.object(learned, "LEARNED_PATH", Path(tmp) / "learned.yaml"):
            con = db.connect()
            try:
                rows = []
                for k, (lvl, end, kept) in enumerate((("cao", "Hạng 23, bạn đoán trúng chưa?", 0.5),
                                                      ("thap", "Hạng 214 của Việt Nam.", 0.2),
                                                      ("cao", "Hạng 19, cao hay thấp?", 0.45),
                                                      ("thap", "Con số 0,75 của Việt Nam.", 0.25)), 1):
                    con.execute("INSERT INTO ideas (id, title, title_norm, source_url, source_name, scores)"
                                " VALUES (?,?,?,?,?,?)", (k, f"Bản đồ thế giới: {k}", f"t{k}", f"https://x/{k}",
                                                          "World Bank Open Data",
                                                          json.dumps({"total": 20, "surprise": {"level": lvl}})))
                    sid = db.save_script(con, k, [], f"- voice: Việt Nam đứng thứ {k}\n- voice: {end}\n")
                    rows.append({"script_id": sid, "engaged_pct": kept})
                con.commit()
                prefs = learning.update_preferences(con, rows)
            finally:
                con.close()
        self.assertGreater(prefs["bat_ngo"]["cao"]["mean"], prefs["bat_ngo"]["thap"]["mean"])
        self.assertEqual(prefs["ket"]["hoi"]["n"], 2)


if __name__ == "__main__":
    unittest.main()
