"""Bot duyệt bị tắt ngang lúc đang đăng (src/review.py: recover_interrupted, _Shutdown) — 03/12/2026.

    python -m unittest tests.test_review_recovery -v
"""
import unittest
from unittest import mock

from src import db, review
from src import telegram_bot as tg
from tests.test_phase4 import DbCase


class RecoverTest(DbCase):
    def setUp(self):
        super().setUp()
        self.sent = []
        p = mock.patch.object(tg, "send_message", lambda text, buttons=None, **kw: self.sent.append((text, buttons)))
        p.start(); self.addCleanup(p.stop)

    def test_stuck_markers_are_released_and_du_decides(self):
        vid = self.new_video()
        db.transition_video(self.con, vid, "pending_review", "approved")
        db.transition_video(self.con, vid, "approved", "publishing")          # YouTube đang tải thì bị tắt
        db.set_state(self.con, f"fb_publish_{vid}", "uploading")
        db.set_state(self.con, f"ig_{vid}", "uploading")
        db.set_state(self.con, f"igpost_{vid}", "posting")
        db.set_state(self.con, f"ig_prep_{vid}", "3")                         # bộ đếm, không phải chốt
        db.update_video(self.con, vid, instagram_due="2026-12-03T10:00:00Z", ig_post_due="2026-12-03T03:30:00Z")
        got = review.recover_interrupted(self.con)
        self.assertEqual(sorted(w for _, w in got),
                         ["Reel Facebook", "Reel Instagram", "YouTube", "bài viết Instagram"])
        self.assertEqual(db.get_state(self.con, f"fb_publish_{vid}"), "")
        self.assertEqual(db.get_state(self.con, f"ig_prep_{vid}"), "3")
        v = db.get_video(self.con, vid)
        self.assertEqual(v["status"], "approved")                             # nút "retry" dùng lại được
        self.assertIsNone(v["instagram_due"])                                 # không TỰ đăng lại (có thể đã lên)
        self.assertIsNone(v["ig_post_due"])
        buttons = [b[0][0][1] for _, b in self.sent]
        self.assertEqual(sorted(buttons), sorted([f"fb:{vid}", f"ig:{vid}", f"ip:{vid}", f"retry:{vid}"]))
        self.assertEqual(review.recover_interrupted(self.con), [])            # lần sau không báo lại

    def test_finished_posts_are_left_alone(self):
        vid = self.new_video()
        db.set_state(self.con, f"fb_publish_{vid}", "1234567890")            # mã Reel đã đăng
        self.assertEqual(review.recover_interrupted(self.con), [])
        self.assertEqual(db.get_state(self.con, f"fb_publish_{vid}"), "1234567890")


class FirstCommentRetryTest(DbCase):
    def test_public_video_without_comment_is_retried_a_few_times(self):
        from datetime import datetime, timezone
        from src.publish import first_comment
        vid = self.new_video()
        db.update_video(self.con, vid, status="published", youtube_id="yt1", youtube_privacy="public")
        cfg = {"publish": {"youtube": {"first_comment": True}}}
        now = datetime.now(timezone.utc)
        answers = ["", "", "c1"]                       # lỗi hai lần (mạng / hạn mức) rồi được
        with mock.patch.object(first_comment, "post", lambda con, video, cfg: answers.pop(0)):
            self.assertEqual(review.retry_first_comments(self.con, cfg, now), [])
            self.assertEqual(review.retry_first_comments(self.con, cfg, now), [])
            self.assertEqual(review.retry_first_comments(self.con, cfg, now), [vid])
        db.set_state(self.con, f"yt_comment_{vid}", "c1")
        with mock.patch.object(first_comment, "post", side_effect=AssertionError("không được đăng lại")):
            self.assertEqual(review.retry_first_comments(self.con, cfg, now), [])


class ShutdownTest(unittest.TestCase):
    def test_idle_exits_now_busy_finishes_first(self):
        s = review._Shutdown()
        with self.assertRaises(SystemExit):
            s.handler(15, None)                                               # đang chờ Telegram: thoát ngay

        def upload():
            s.handler(15, None)                                               # lệnh dừng tới giữa lúc tải lên
            return "xong"
        self.assertEqual(s.run(upload), "xong")                               # việc dở vẫn làm xong
        self.assertTrue(s.stop)
        self.assertEqual(s.busy, 0)


if __name__ == "__main__":
    unittest.main()
