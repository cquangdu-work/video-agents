"""Test gói tự đăng Naver Clip (src/publish/naver.py) — không gọi mạng, Telegram giả.

    python -m unittest tests.test_naver -v
"""
import json
from datetime import datetime, timezone
from unittest import mock

from src import db, review
from src import telegram_bot as tg
from src.publish import naver
from tests.test_phase4 import CFG, DbCase, cb, text

NAVER_CFG = json.loads(json.dumps(CFG))
NAVER_CFG["daily"] = {"utc_offset_hours": 9}
NAVER_CFG["publish"]["naver"] = {"enabled": True, "videos_per_day": 1, "mission": {"clips": 10, "posts": 15},
                                 "remind_days": 5}
DESC = ("2024년 한국 출산율은 0.75명이에요.\n▶ 시리즈 「이번 달 통계」 #이번달통계\n"
        "전체 보기: https://www.youtube.com/playlist?list=PL1\n출처: KOSIS — https://kosis.kr/statHtml/x?a=1&b=2\n배경음악: New Land — ALBIS (YouTube 오디오 보관함)\n"
        "#출산율 #한국 #Shorts #숫자세계 #통계 #인구 #저출산")
NOW = datetime(2026, 12, 10, 3, tzinfo=timezone.utc)          # 12:00 giờ Hàn


class NaverCase(DbCase):
    def setUp(self):
        super().setUp()
        self.sent = []
        for name in ("send_message", "send_document", "answer_callback", "clear_buttons"):
            p = mock.patch.object(tg, name, side_effect=lambda *a, _n=name, **k: self.sent.append((_n, a, k)) or 77)
            p.start(); self.addCleanup(p.stop)
        for attr, val in (("ROOT", self.root), ("OUTPUT", self.root / "output")):
            p = mock.patch.object(naver, attr, val); p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(review, "load_config", return_value=NAVER_CFG); p.start(); self.addCleanup(p.stop)
        (self.root / "output").mkdir()
        (self.root / "output" / "final_6.mp4").write_bytes(b"release")
        self.vid = self.new_video()
        self.con.execute("UPDATE videos SET title = ?, description = ?, status = 'published' WHERE id = ?",
                         ("한국 출산율 0.75명, 215개국 중 214위", DESC, self.vid))
        self.con.commit()

    def video(self):
        return db.get_video(self.con, self.vid)

    def add_post(self):
        img = self.root / "igpost_6.jpg"
        img.write_bytes(b"jpg")
        db.update_video(self.con, self.vid, ig_post="한국 출산율이 0.75명이에요.\n\n출처: KOSIS", ig_post_image=str(img))

    def docs(self):
        return [c[1][0] for c in self.sent if c[0] == "send_document"]

    def texts(self):
        return [c[1][0] for c in self.sent if c[0] == "send_message"]


class ClipTextTest(NaverCase):
    def test_clip_text_is_ready_to_paste(self):
        t = naver.clip_text(self.video())
        self.assertTrue(t.startswith("한국 출산율 0.75명, 215개국 중 214위"))
        self.assertNotIn("youtube.com", t)                   # link YouTube không hợp Naver
        self.assertNotIn("://", t)                           # app Clip hiện link thành chuỗi chữ dài (ảnh Du gửi)
        self.assertIn("\n출처: KOSIS\n", t)
        self.assertNotIn("#Shorts", t)
        self.assertNotIn("배경음악", t)                       # bản Naver không có nhạc nền
        self.assertIn("#출산율 #한국 #숫자세계 #통계 #인구", t)  # tối đa 5 hashtag
        self.assertNotIn("#저출산", t)
        self.assertTrue(t.endswith(naver.AI_NOTE))          # luật chương trình: ghi rõ phần dùng AI
        self.assertLessEqual(len(t), naver.CLIP_TEXT_MAX)
        self.assertNotIn("\n\n\n", t)

    def test_description_ai_line_is_replaced_not_repeated(self):
        v = dict(self.video(), description="설명\n\nAI 음성으로 제작했습니다. 모든 수치는 게시 전에 출처와 대조했습니다.\n#숫자세계")
        t = naver.clip_text(v)
        self.assertNotIn("AI 음성으로", t)
        self.assertEqual(t.count("AI"), naver.AI_NOTE.count("AI"))

    def test_post_source_line_is_set_by_code(self):
        """Ca thật 01/12/2026: bài viết kèm video #19 ghi "출처: 숫자세계" (tên kênh, không phải nguồn)."""
        img = self.root / "i.jpg"; img.write_bytes(b"x")
        v = dict(self.video(), ig_post="LAP1-B 은하의 산소량은 태양의 240분의 1이에요.\n\n출처: 숫자세계\n\n#숫자세계 #우주",
                 ig_post_image=str(img))
        from src import lang
        text, _ = naver.post_parts(v, "ScienceDaily Top")
        self.assertNotIn("숫자세계\n", text.split("#")[0])
        self.assertIn(lang.pick(vi="Nguồn: ", ko="출처: ") + "ScienceDaily Top\n\n#숫자세계 #우주\n\n※ AI", text)


class PackageTest(NaverCase):
    def test_package_uses_the_no_music_version_and_is_sent_once(self):
        (self.root / "output" / "naver_6.mp4").write_bytes(b"voice only")
        self.add_post()
        self.assertTrue(naver.send_package(self.con, self.video(), NAVER_CFG, NOW))
        self.assertEqual([p.name for p in self.docs()], ["naver_6.mp4", "igpost_6.jpg"])
        texts = self.texts()
        self.assertEqual(len(texts), 2)                                       # chữ video + chữ bài, để chép
        self.assertTrue(texts[1].startswith("한국 출산율이 0.75명이에요.") and texts[1].endswith(naver.AI_NOTE))
        buttons = [c[2].get("buttons") for c in self.sent if c[0] == "send_message"]
        self.assertEqual([b[0][0][1] for b in buttons], [f"nv:{self.vid}", f"np:{self.vid}"])
        self.sent.clear()
        self.assertFalse(naver.send_package(self.con, self.video(), NAVER_CFG, NOW))   # mỗi video một lần
        self.assertEqual(self.sent, [])

    def test_falls_back_to_release_file_and_says_so(self):
        naver.send_package(self.con, self.video(), NAVER_CFG, NOW)
        (doc, kw) = [(c[1][0], c[2]) for c in self.sent if c[0] == "send_document"][0]
        self.assertEqual(doc.name, "final_6.mp4")
        self.assertIn("CÓ nhạc nền", kw["caption"])

    def test_one_video_package_a_day_but_posts_always(self):
        self.assertTrue(naver.send_package(self.con, self.video(), NAVER_CFG, NOW))
        other = dict(self.video(), id=self.vid + 100, ig_post=None, fb_post=None)       # Shorts thứ hai cùng ngày
        self.sent.clear()
        self.assertFalse(naver.send_package(self.con, other, NAVER_CFG, NOW))       # hết suất video, không có bài
        img = self.root / "p.jpg"; img.write_bytes(b"x")
        with_post = dict(other, id=self.vid + 200, ig_post="둘째 글", ig_post_image=str(img))
        self.assertTrue(naver.send_package(self.con, with_post, NAVER_CFG, NOW))    # bài ảnh vẫn gửi
        self.assertEqual([p.name for p in self.docs()], ["p.jpg"])

    def test_post_with_wrong_scale_is_held_back(self):
        """Ca thật 01/12/2026: bài ảnh đã duyệt của video #19 ghi 13억 (nguồn: 13 billion = 130억)."""
        self.con.execute("UPDATE ideas SET summary = 'LAP1-B formed 13 billion years ago.' WHERE id = 1")
        self.con.commit()
        img = self.root / "i.jpg"; img.write_bytes(b"x")
        db.update_video(self.con, self.vid, ig_post="13억 년 전 은하예요.\n\n출처: X", ig_post_image=str(img))
        (self.root / "output" / "naver_6.mp4").write_bytes(b"voice only")
        naver.send_package(self.con, self.video(), NAVER_CFG, NOW)
        self.assertEqual([p.name for p in self.docs()], ["naver_6.mp4"])          # chỉ video, không bài sai
        self.assertTrue(any("lệch bậc đơn vị" in t for t in self.texts()))
        self.assertEqual(naver.pending(self.con, NAVER_CFG, NOW), ([self.vid], []))   # bài không gửi: không chờ đăng

    def test_sent_post_counts_as_one_package(self):
        """Khoá "naver_sentpost_<id>" không được đếm như một gói (LIKE 'naver_pkg_%' từng khớp nhầm khoá khác)."""
        self.add_post()
        (self.root / "output" / "naver_6.mp4").write_bytes(b"voice only")
        naver.send_package(self.con, self.video(), NAVER_CFG, NOW)
        self.assertEqual(naver.packages_today(self.con, NAVER_CFG, NOW), 1)
        self.assertEqual(naver.pending(self.con, NAVER_CFG, NOW), ([self.vid], [self.vid]))

    def test_post_only_package_does_not_use_up_the_video_slot(self):
        # 03/12/2026: không có file video (hoặc đã đủ suất video) mà vẫn gửi bài ảnh -> trước đây cũng ghi naver_pkg_
        self.add_post()
        (self.root / "output" / "final_6.mp4").unlink()
        self.assertTrue(naver.send_package(self.con, self.video(), NAVER_CFG, NOW))   # không có file video nào
        self.assertEqual(naver.packages_today(self.con, NAVER_CFG, NOW), 0)
        self.assertEqual(naver.pending(self.con, NAVER_CFG, NOW), ([], [self.vid]))

    def test_failed_telegram_send_is_not_counted(self):
        (self.root / "output" / "naver_6.mp4").write_bytes(b"voice only")
        with mock.patch.object(naver.tg, "send_document", return_value=None):
            self.assertFalse(naver.send_package(self.con, self.video(), NAVER_CFG, NOW))
        self.assertEqual(naver.packages_today(self.con, NAVER_CFG, NOW), 0)

    def test_category_suggested_per_video(self):
        ncfg = {"category": "인문, 교양", "category_rules": [{"category": "과학", "match": "ScienceDaily|은하"},
                                                          {"category": "경제", "match": "GDP"}, {"category": "x", "match": "("}]}
        self.assertEqual(naver.category_for(self.con, self.video(), ncfg), "인문, 교양")       # tiêu đề về 출산율
        self.assertEqual(naver.category_for(self.con, dict(self.video(), title="130억 년 전 은하"), ncfg), "과학")
        self.con.execute("UPDATE ideas SET source_name = 'ScienceDaily Top' WHERE id = 1"); self.con.commit()
        self.assertEqual(naver.category_for(self.con, self.video(), ncfg), "과학")              # theo tên nguồn
        cfg = json.loads(json.dumps(NAVER_CFG)); cfg["publish"]["naver"].update(ncfg)
        (self.root / "output" / "naver_6.mp4").write_bytes(b"voice only")
        naver.send_package(self.con, self.video(), cfg, NOW)
        self.assertIn("카테고리: 과학", [c[2]["caption"] for c in self.sent if c[0] == "send_document"][0])

    def test_disabled_or_long_video_sends_nothing(self):
        off = json.loads(json.dumps(NAVER_CFG)); off["publish"]["naver"]["enabled"] = False
        self.assertFalse(naver.send_package(self.con, self.video(), off, NOW))
        self.assertFalse(naver.send_package(self.con, dict(self.video(), script_id=None), NAVER_CFG, NOW))
        self.assertEqual(self.sent, [])


class ProgressTest(NaverCase):
    def test_marks_count_once_per_month(self):
        self.assertIn("1/10 video · 0/15 bài — chưa đạt", naver.mark(self.con, "clip", 1, NAVER_CFG, NOW))
        self.assertIn("1/10 video", naver.mark(self.con, "clip", 1, NAVER_CFG, NOW))      # bấm lại: không đếm 2 lần
        for i in range(2, 11):
            line = naver.mark(self.con, "clip", i, NAVER_CFG, NOW)
        self.assertIn("10/10 video · 0/15 bài — ✅ đạt nhiệm vụ cơ bản", line)
        # sang tháng sau: đếm lại từ đầu
        self.assertEqual(naver.progress(self.con, NAVER_CFG, datetime(2027, 1, 2, 3, tzinfo=timezone.utc)), (0, 0))

    def test_buttons_and_command(self):
        review.handle_update(self.con, cb(f"nv:{self.vid}"), NAVER_CFG)
        self.assertEqual(naver.progress(self.con, NAVER_CFG)[0], 1)
        self.assertTrue(any("Naver Clip tháng" in t for t in self.texts()))
        self.sent.clear()
        review.handle_update(self.con, text("/naver"), NAVER_CFG)
        self.assertIn("1/10 video", self.texts()[0])
        (self.root / "output" / "naver_6.mp4").write_bytes(b"voice only")
        review.handle_update(self.con, text(f"/naver {self.vid}"), NAVER_CFG)      # gửi lại gói
        self.assertEqual([p.name for p in self.docs()], ["naver_6.mp4"])

    def test_month_end_reminder_once_a_day_only_when_behind(self):
        naver.send_package(self.con, self.video(), NAVER_CFG, datetime(2026, 12, 20, 3, tzinfo=timezone.utc))
        self.sent.clear()
        self.assertFalse(naver.remind(self.con, NAVER_CFG, datetime(2026, 12, 20, 3, tzinfo=timezone.utc)))  # còn sớm
        late = datetime(2026, 12, 28, 3, tzinfo=timezone.utc)                                               # còn 4 ngày
        self.assertTrue(naver.remind(self.con, NAVER_CFG, late))
        self.assertIn("Còn 4 ngày", self.texts()[0])
        self.assertIn(f"#{self.vid}", self.texts()[0])                     # gói đã gửi mà chưa đăng
        self.assertFalse(naver.remind(self.con, NAVER_CFG, late))         # mỗi ngày một lần
        for i in range(15):
            naver.mark(self.con, "post", 500 + i, NAVER_CFG, late)
        self.assertFalse(naver.remind(self.con, NAVER_CFG, datetime(2026, 12, 29, 3, tzinfo=timezone.utc)))  # đã đạt

    def test_auto_package_pauses_once_monthly_mission_is_complete_and_human_voice_updates_ai_note(self):
        self.add_post()
        (self.root / "output" / "naver_6.mp4").write_bytes(b"voice")
        for i in range(10):
            naver.mark(self.con, "clip", 700 + i, NAVER_CFG, NOW)
        for i in range(15):
            naver.mark(self.con, "post", 800 + i, NAVER_CFG, NOW)
        self.sent.clear()
        # Đã đủ 10 clip + 15 bài trong tháng -> không tự đẩy thêm gói làm phiền Du mỗi ngày
        self.assertFalse(naver.send_package(self.con, self.video(), NAVER_CFG, NOW))
        self.assertEqual(self.sent, [])
        # Nhưng Du gọi /naver <id> (force=True) thì vẫn gửi kèm dòng ghi chú giọng thật khi đã tự thu
        meta_dir = self.root / "data" / "render" / "audio_6"
        meta_dir.mkdir(parents=True, exist_ok=True)
        (meta_dir / "meta.json").write_text('{"human_voice": true}', encoding="utf-8")
        self.assertTrue(naver.send_package(self.con, self.video(), NAVER_CFG, NOW, force=True))
        self.assertTrue(any(naver.AI_NOTE_HUMAN in t for t in self.texts()))
        self.assertFalse(any(naver.AI_NOTE in t for t in self.texts()))
