"""Kiểm thử 4 gói nâng cấp tăng View & Sub (04/12/2026):
1. B1+B2: Series cố định kênh Việt + hạng thế giới Hàn, huy hiệu tập (#N) góc phải, CTA thẻ cuối hẹn tập kế tiếp có thật;
2. A1: Điểm độ nghịch lý định lượng (datatable.story_tension) + hạ ưu tiên chủ đề bão hoà mặt báo ở kênh Hàn;
3. A2: Thẻ Banner Hook khung 0 (web.banner_hook_of) + đăng ký số vào `shown` cho Kiểm định + cỡ chữ bản đồ;
4. B3: Bình luận đầu mời gõ tên tỉnh/quận + tra bảng gốc tự động trong agent Cộng đồng (cả tỉnh cũ sáp nhập & >2500 ký tự).
"""
import json
import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from src import community, daily, db, lang, qc
from src.publish import first_comment, playlists
from src.render import web, web_map
from src.sources import datatable


class QuietCase(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.WARNING)
        self.addCleanup(logging.disable, logging.NOTSET)


class SeriesAndNextCtaTest(QuietCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(db, "DB_PATH", Path(self.tmp.name) / "t.db")
        p.start()
        self.addCleanup(p.stop)
        self.con = db.connect()
        self.addCleanup(self.con.close)
        self.vi_cfg = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "channel.yaml").read_text("utf-8"))
        self.ko_cfg = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "channel_ko.yaml").read_text("utf-8"))

    def _add_script(self, title: str, summary: str, source: str = "Cục Thống kê Việt Nam", score: float = 20.0) -> int:
        db.insert_raw_ideas(self.con, [{"title": title, "summary": summary,
                                        "url": f"https://example.com/{len(title)}_{hash(title)}",
                                        "source": source, "lang": "vi"}], 0.99)
        iid = self.con.execute("SELECT id FROM ideas ORDER BY id DESC LIMIT 1").fetchone()[0]
        db.set_status(self.con, iid, "selected", scores={"total": score})
        body = yaml.safe_dump([
            {"voice": "Năm 2025 Hà Nội đạt 2.636 người trên mỗi km vuông, cao gấp 10 lần trung bình 34 tỉnh mới."},
            {"voice": "Trong đó TP. Hồ Chí Minh đạt 1.980 người và Hải Phòng đạt 1.420 người trên mỗi km vuông."},
            {"voice": "Cả nước đạt 302 người, còn Lai Châu chỉ 54 người trên mỗi km vuông mà thôi."},
            {"voice": "Mật độ 2.636 của Hà Nội có làm bạn bất ngờ khi nhìn bản đồ 34 tỉnh mới?"},
            {"voice": "Thêm một câu diễn giải đủ độ dài tối thiểu hơn bảy mươi từ của kịch bản chuẩn hằng ngày."},
            {"voice": "Câu kết nhắc lại con số 2.636 để khép trọn vòng lặp cho người xem."},
        ], allow_unicode=True)
        sid = db.save_script(self.con, iid, [], body)
        self.con.execute("UPDATE scripts SET status = 'verified' WHERE id = ?", (sid,))
        self.con.commit()
        return sid

    def test_vietnam_and_korea_series_lines_and_episode_badges(self):
        with lang.using("vi"):
            self.assertEqual(playlists.series_of("Bản đồ Việt Nam: mật độ dân số năm 2025 theo 34 tỉnh", self.vi_cfg),
                             "tinh-thanh")
            # Bản đồ thế giới / cuộc đua giữ nguyên danh sách phát ban-do / cuoc-dua sẵn có (không tách trùng),
            # nhưng vẫn có huy hiệu tập (#N) qua trường `badge`
            self.assertIsNone(playlists.series_of("Bản đồ thế giới: tuổi thọ năm 2024 — Việt Nam thứ 91/212", self.vi_cfg))
            db.set_state(self.con, "playlist_tinh-thanh", "PL_VN34")
            meta = playlists.with_series(self.con, {"description": "Thân bài"},
                                         "Bản đồ Việt Nam: mật độ dân số năm 2025", self.vi_cfg)
            self.assertIn("▶ Loạt bài 「Bản đồ 34 tỉnh mới」 #bando34tinhmoi", meta["description"])
            self.assertIn("Xem trọn bộ: https://www.youtube.com/playlist?list=PL_VN34", meta["description"])

            s1 = self._add_script("Bản đồ Việt Nam: dân số năm 2025 theo 34 tỉnh", "Chỉ số: Dân số (triệu người).")
            self.assertEqual(playlists.series_badge(self.con, s1, self.vi_cfg), "Bản đồ 34 tỉnh · #1")
            vid1 = db.upsert_video(self.con, s1, "output/final_1.mp4", "T1", "D1", [], [])
            self.assertTrue(vid1)
            # Dựng lại chính kịch bản đã có video -> giữ nguyên tập #1
            self.assertEqual(playlists.series_badge(self.con, s1, self.vi_cfg), "Bản đồ 34 tỉnh · #1")
            s2 = self._add_script("Bản đồ Việt Nam: diện tích năm 2025 theo 34 tỉnh", "Chỉ số: Diện tích (km²).")
            self.assertEqual(playlists.series_badge(self.con, s2, self.vi_cfg), "Bản đồ 34 tỉnh · #2")
            sw = self._add_script("Bản đồ thế giới: tuổi thọ năm 2024 — Việt Nam thứ 91/212",
                                  "Chỉ số: Tuổi thọ (tuổi).", source="World Bank Open Data")
            self.assertEqual(playlists.series_badge(self.con, sw, self.vi_cfg), "Việt Nam thứ mấy? · #1")

        with lang.using("ko"):
            self.con.execute("DELETE FROM videos")
            self.con.commit()
            sk = self._add_script("세계 지도: 2024년 산림 면적 비율 — 한국 23위", "지표: 산림(%).", source="World Bank Open Data")
            self.assertEqual(playlists.series_badge(self.con, sk, self.ko_cfg), "한국은 세계 몇 위? · #1")

    def test_next_episode_cta_reads_real_queued_script_or_next_indicator(self):
        with lang.using("vi"):
            s1 = self._add_script("Bản đồ Việt Nam: mật độ dân số năm 2025",
                                  "Chỉ số: Mật độ dân số (người/km²). Nguồn: Cục Thống kê.", score=25.0)
            s2 = self._add_script("Bản đồ thế giới: lượng CO2 năm 2024 — Việt Nam thứ 91/212",
                                  "Chỉ số: Lượng CO2 thải ra bình quân mỗi người (tấn). Nguồn: OWID.",
                                  source="Our World in Data", score=22.0)
            cta = daily.next_episode_cta(self.con, s1, self.vi_cfg)
            self.assertIn("Tập tiếp (19h):", cta)
            self.assertIn("Lượng CO2", cta)
            # Khi không còn kịch bản chờ thứ hai -> lấy chỉ số kế tiếp từ vòng xoay cấu hình
            self.con.execute("DELETE FROM scripts WHERE id = ?", (s2,))
            self.con.commit()
            fallback_cta = daily.next_episode_cta(self.con, s1, self.vi_cfg)
            self.assertIn("Tập tiếp (19h):", fallback_cta)


class StoryTensionTest(QuietCase):
    def test_rewards_counterintuitive_ranks_and_overtakes(self):
        with lang.using("vi"):
            # Việt Nam lọt top 16/90 thế giới (lệch mạnh so với hạng GDP ~58%) + vượt Thái Lan
            high = {
                "title": "Cuộc đua điện mặt trời: Việt Nam bứt tốc",
                "summary": ("Chỉ số: Sản lượng điện mặt trời (TWh).\n"
                            "Hạng thế giới thật năm 2025: Việt Nam thứ 16 trong 90 nước và vùng lãnh thổ có số liệu.\n"
                            "Việt Nam: hạng 9 năm 2015, hạng 2 năm 2025 — vượt Thái Lan, Malaysia.\n"
                            "Điểm nhấn:\n• Giai đoạn Việt Nam leo hạng mạnh nhất: 2018–2020, từ hạng 9 lên hạng 2."),
            }
            flat = {
                "title": "Bản đồ thế giới: chỉ số trung bình",
                "summary": ("Chỉ số: Một chỉ số bình thường (điểm).\n"
                            "Việt Nam: 50 — cao thứ 118 trên 204 nước và vùng lãnh thổ."),
            }
            self.assertGreaterEqual(datatable.story_tension(high), 3.0)
            self.assertEqual(datatable.story_tension(flat), 0.0)

    def test_penalizes_saturated_national_korean_topics_but_spares_sgg_and_fresh(self):
        with lang.using("ko"):
            saturated = {
                "title": "세계 지도: 2024년 합계출산율 — 한국 215개국 중 214위",
                "summary": "지표: 합계출산율(명).\n한국: 0.75명 — 215개 국가·지역 중 낮은 순으로 2위 (높은 순으로 214위).",
            }
            forest = {
                "title": "세계 지도: 2024년 산림 면적 비율 — 한국 209개국 중 23위",
                "summary": "지표: 산림 면적 비율(%).\n한국: 64.4% — 209개 국가·지역 중 높은 순으로 23위.",
            }
            sgg_birth = {
                "title": "한국 지도: 2024년 시군구별 합계출산율",
                "summary": f"지표: 합계출산율(명).\n{datatable.SGG_TABLE_KO} 2024 (지도 색칠용): 서울 강남구 0.54; 전남 영광군 1.65.",
            }
            fresh_birth = {
                "title": "이번 달 통계: 출생아 수",
                "summary": f"{datatable.FRESH_MARK}: 2026년 9월.\n지표: 출생아 수(명).",
            }
            self.assertLess(datatable.story_tension(saturated), 0.0)
            self.assertGreater(datatable.story_tension(forest), 1.0)
            self.assertGreaterEqual(datatable.story_tension(sgg_birth), 0.0)
            self.assertGreaterEqual(datatable.story_tension(fresh_birth), 0.0)


class BannerHookAndVisualSafetyTest(QuietCase):
    def test_banner_hook_and_badge_digits_registered_for_qc(self):
        spec = [
            {"template": "map", "seconds": 5.0,
             "voice": "Trong 212 nước, Việt Nam đứng thứ mấy về khí thải CO2 mỗi người? Thứ 91, ngay giữa bảng.",
             "params": {"title": "Khí thải CO2", "unit": "tấn", "region": "asia", "year": 2024,
                        "items": [{"label": "Việt Nam", "value": 3.69}, {"label": "Hàn Quốc", "value": 11.4},
                                  {"label": "Nhật Bản", "value": 8.1}]}},
            {"template": "big_number", "seconds": 3.5, "voice": "Thứ 91 trên 212 quốc gia.",
             "params": {"title": "Thứ hạng Việt Nam", "value": 91, "suffix": "/212"}},
        ]
        timed = [("Trong", 0.0, 0.3), ("212", 0.3, 0.7), ("Thứ", 5.0, 5.4), ("91", 5.4, 6.0)]
        props = web.build_story(spec, timed, "t_banner",
                                series_badge="Bản đồ 34 tỉnh · #7",
                                next_cta="Tập tiếp (19h): Ly hôn trên 100 kết hôn · Theo dõi")
        self.assertEqual(props["seriesBadge"], "Bản đồ 34 tỉnh · #7")
        self.assertIn("?", props["bannerHook"])
        self.assertLessEqual(len(props["bannerHook"]), 62)
        self.assertIn("100 kết hôn", props["finding"]["cta"])
        # Kiểm định (qc.real_issue) KHÔNG báo lỗi sai số với số tập (#7, 34) hay số trong CTA (19, 100)
        from src.utils import digits_of
        allowed_first = qc.param_digits(spec[0]["params"])
        for v in spec[0]["shown"]:
            allowed_first |= digits_of(v)
        self.assertFalse(qc.real_issue({"ok": False, "kind": "number", "image_number": "34"}, spec[0]["voice"], allowed_first))
        self.assertFalse(qc.real_issue({"ok": False, "kind": "number", "image_number": "7"}, spec[0]["voice"], allowed_first))

        allowed_last = qc.param_digits(spec[-1]["params"])
        for v in spec[-1]["shown"]:
            allowed_last |= digits_of(v)
        self.assertFalse(qc.real_issue({"ok": False, "kind": "number", "image_number": "100"}, spec[-1]["voice"], allowed_last))
        self.assertFalse(qc.real_issue({"ok": False, "kind": "number", "image_number": "19"}, spec[-1]["voice"], allowed_last))

    def test_korean_decimal_not_split_in_banner_hook(self):
        with lang.using("ko"):
            spec = [{"voice": "한국 기대수명 83.6세, 싱가포르를 앞질렀습니다. 2024년 기록입니다."}]
            self.assertEqual(web.banner_hook_of(spec), "한국 기대수명 83.6세, 싱가포르를 앞질렀습니다")


class ProvinceLookupCommentAndCommunityTest(QuietCase):
    def test_first_comment_invites_province_and_sgg_lookup(self):
        provinces = [f"Tỉnh {k} {100 + k}" for k in range(1, 33)] + ["Hà Nội 2.636", "TP. Hồ Chí Minh 1.980", "Cả nước 302"]
        summary_vi = (f"Chỉ số: Mật độ dân số (người/km²).\nCao nhất: Hà Nội 2.636 người/km².\n"
                      f"{datatable.REGION_TABLE_VI} 2025 (máy dùng để tô bản đồ): " + "; ".join(provinces) + ".")
        with lang.using("vi"):
            comments = [first_comment.text_for({"id": i, "script_id": 5}, "Cục Thống kê Việt Nam",
                                               "Bản đồ Việt Nam: mật độ dân số", summary_vi) for i in range(3)]
        self.assertEqual(len(set(comments)), 3)
        self.assertTrue(all("Hà Nội hạng 1/34" in c and "TP. Hồ Chí Minh hạng 2/34" in c for c in comments), comments)

        sggs = [f"경북 군{k} {10 + k}" for k in range(1, 10)] + ["서울 강남구 54.2", "부산 해운대구 38.1", "전국 35.0"]
        summary_ko = (f"지표: 1인 가구 비율(%).\n가장 높은 곳: 서울 관악구 61.4%.\n"
                      f"{datatable.SGG_TABLE_KO} 2025 (지도 색칠용): " + "; ".join(sggs) + ".")
        with lang.using("ko"):
            c_ko = first_comment.text_for({"id": 0, "script_id": 5}, "KOSIS", "한국 지도", summary_ko)
        self.assertIn("서울 강남구 1위", c_ko)
        self.assertIn("원자료", c_ko)

    def test_community_looks_up_merged_old_province_and_tail_beyond_2500_chars(self):
        # Tạo phần đầu dài > 2.600 ký tự để chắc chắn bảng vùng nằm ngoài mốc cắt 2.500 cũ
        padding = "Diễn giải mở rộng. " * 150
        rows = ["TP. Hồ Chí Minh 13,8", "Hà Nội 8,7", "Hải Phòng 4,1", "Nghệ An 3,5", "Đà Nẵng 3,1", "Cả nước 101,3"]
        summary = (f"Chỉ số: Dân số trung bình (triệu người).\n{padding}\n"
                   f"{datatable.REGION_TABLE_VI} 2025 (máy dùng để tô bản đồ): " + "; ".join(rows) + ".")
        self.assertGreater(summary.index(datatable.REGION_TABLE_VI), 2600)
        with lang.using("vi"):
            # Hỏi bằng tên TỈNH CŨ trước sáp nhập ("Bình Dương" -> thuộc TP. Hồ Chí Minh sau sáp nhập)
            ctx = community.lookup_table_context("Bình Dương đứng hạng mấy vậy ad?", summary)
            self.assertIn("TP. Hồ Chí Minh", ctx)
            self.assertIn("Bình Dương cũ", ctx)
            self.assertIn("hạng 1/5", ctx)
            # draft_reply cho phép đúng con số hạng + giá trị từ bảng cuối tóm tắt dù nằm sau ký tự 2.500
            reply = community.draft_reply(
                {"id": "c1", "text": "Nghệ An hạng mấy vậy kênh?"},
                {"title": "Bản đồ 34 tỉnh", "summary": summary},
                {},
                run=lambda *a, **k: "Nghệ An đạt 3,5 triệu người, đứng hạng 4/5 trên bảng năm 2025 nhé!",
            )
            self.assertIn("hạng 4/5", reply)

        with lang.using("ko"):
            ko_rows = [f"강원 지역{k} {10.0 + k * 0.1:.1f}" for k in range(200)] + ["경기 수원시 14.2", "전국 20.0"]
            ko_sum = f"지표: 고령인구 비율(%).\n{padding}\n{datatable.SGG_TABLE_KO} 2025 (지도 색칠용): " + "; ".join(ko_rows) + "."
            ctx_ko = community.lookup_table_context("수원시는 몇 위인가요?", ko_sum)
            self.assertIn("경기 수원시: 14.2%", ctx_ko)
            self.assertIn("201곳 중", ctx_ko)


if __name__ == "__main__":
    unittest.main()
