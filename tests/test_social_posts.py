"""Test bài viết Facebook kèm video (kênh Việt, src/fb_post.py) và Instagram Reels (kênh Hàn,
src/publish/instagram.py) — không gọi mạng, không gọi LLM.

    python -m unittest tests.test_social_posts -v
"""
import json
import os
import time
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import requests

from src import db, fb_post, review
from src import telegram_bot as tg
from src.publish import facebook, instagram
from tests.test_phase4 import CFG, DbCase, cb, text

SUMMARY = ("지표: x. Tỷ lệ che phủ rừng (%). Năm 2024: Việt Nam 47,2%; Hàn Quốc 64,4%.\n"
           "Việt Nam theo năm: 1990: 28,8; 2024: 47,2.\nHàn Quốc theo năm: 1990: 67,9; 2024: 64,4.")
IDEA = {"title": "Tỷ lệ che phủ rừng: Việt Nam và Hàn Quốc", "summary": SUMMARY, "source_name": "World Bank Open Data"}
VOICES = ["Rừng Việt Nam tăng từ 28,8% lên 47,2% trong 34 năm.", "Hàn Quốc vẫn cao hơn: 64,4%."]
GOOD = ("Rừng Việt Nam tăng từ 28,8% năm 1990 lên 47,2% năm 2024 — gần gấp rưỡi chỉ sau một thế hệ.\n\n"
        "Trong cùng thời gian, Hàn Quốc vẫn giữ mức 64,4%, cao hơn Việt Nam. Nghĩa là cứ 10 mét vuông đất ở Việt Nam"
        " thì gần 5 mét vuông là rừng.\n\nBạn nghĩ nơi bạn sống đã xanh hơn so với 10 năm trước chưa?\n\n"
        "Nguồn: World Bank Open Data")


def resp(body, status=200):
    return types.SimpleNamespace(status_code=status, text=json.dumps(body), json=lambda: body)


class FbPostTextTest(unittest.TestCase):
    def test_gates(self):
        self.assertEqual(fb_post.problems(GOOD, IDEA, VOICES), [])
        bad = fb_post.problems(GOOD.replace("47,2% năm 2024", "52,9% năm 2024"), IDEA, VOICES)
        self.assertTrue(any("không có trong nguồn" in p for p in bad))
        self.assertTrue(any("link" in p for p in fb_post.problems(GOOD + " https://x.com", IDEA, VOICES)))
        self.assertTrue(any("độ dài" in p for p in fb_post.problems("Ngắn quá.", IDEA, VOICES)))
        # câu hỏi mở cuối bài không được thành lời khuyên (03/12/2026: bài viết từng không qua cổng lời khuyên)
        advice = GOOD.replace("Bạn nghĩ nơi bạn sống đã xanh hơn so với 10 năm trước chưa?",
                              "Vì vậy bạn nên trồng thêm cây quanh nhà.")
        self.assertTrue(any(p.startswith("lời khuyên") for p in fb_post.problems(advice, IDEA, VOICES)))

    def test_draft_retries_then_gives_up(self):
        answers = iter([GOOD.replace("47,2%", "99%"), GOOD + "\n#rung #moitruong"])
        got = fb_post.draft(IDEA, VOICES, {"channel": {"name": "K", "description": "d"}},
                            run=lambda **k: next(answers))
        self.assertEqual(got, GOOD)                              # dòng hashtag model tự chèn bị gọt
        self.assertEqual(fb_post.draft(IDEA, VOICES, {"channel": {"name": "K", "description": "d"}},
                                       run=lambda **k: "Sai lầm! 99% người không biết."), "")
        # dòng nguồn do code đặt (ca thật 01/12/2026: model ghi tên KÊNH làm nguồn)
        got = fb_post.draft(IDEA, VOICES, {"channel": {"name": "K", "description": "d"}},
                            run=lambda **k: GOOD.replace("Nguồn: World Bank Open Data", "Nguồn: Thế giới qua con số"))
        self.assertEqual(got, GOOD)

    def test_hashtags_and_frame_choice(self):
        cfg = {"publish": {"hashtags_fixed": ["#thegioiquaconso", "#Shorts"]}}
        self.assertTrue(fb_post.with_hashtags("Bài", cfg).endswith("#thegioiquaconso"))
        props = {"duration": 30, "scenes": [{"kind": "statement", "start": 0, "end": 3},
                                            {"kind": "big_number", "start": 3, "end": 7},
                                            {"kind": "map", "start": 7, "end": 13}]}
        self.assertEqual(fb_post.pick_frame(props), (381, "map"))      # (13 - 0,3) * 30


class FacebookPhotoApiTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        p = mock.patch.object(facebook, "TOKEN_PATH", self.dir / "fb.json"); p.start(); self.addCleanup(p.stop)
        facebook._save({"id": "123", "name": "Kênh", "access_token": "PAGE"})
        self.img = self.dir / "a.jpg"; self.img.write_bytes(b"\xff\xd8x")

    def test_scheduled_photo_post_follows_the_documented_flow(self):
        calls = []

        def post(url, data=None, files=None, **kw):
            calls.append((url, data, files))
            return resp({"id": "PH1"} if url.endswith("/photos") else {"id": "123_999"})
        at = int(time.time()) + 3600
        res = facebook.post_photo(self.img, "Bài viết", at, post=post)
        self.assertEqual(res, {"id": "123_999", "scheduled": True})
        (u1, d1, f1), (u2, d2, _) = calls
        self.assertTrue(u1.endswith("/123/photos") and "source" in f1)
        self.assertEqual((d1["published"], d1["temporary"]), ("false", "true"))
        self.assertTrue(u2.endswith("/123/feed"))
        self.assertEqual(json.loads(d2["attached_media"]), [{"media_fbid": "PH1"}])
        self.assertEqual((d2["scheduled_publish_time"], d2["unpublished_content_type"]), (at, "SCHEDULED"))

    def test_immediate_post_and_bad_time(self):
        res = facebook.post_photo(self.img, "Bài", None, post=lambda u, **k: resp({"id": "PH", "post_id": "123_1"}))
        self.assertEqual(res, {"id": "123_1", "scheduled": False})
        with self.assertRaises(ValueError):
            facebook.post_photo(self.img, "Bài", int(time.time()) + 60, post=lambda *a, **k: resp({}))


class BotPostTest(DbCase):
    def setUp(self):
        super().setUp()
        self.sent = []
        for name in ("send_message", "send_video", "send_photo", "send_document", "answer_callback",
                     "clear_buttons"):
            p = mock.patch.object(tg, name, side_effect=lambda *a, _n=name, **k: self.sent.append((_n, a, k)) or 77)
            p.start(); self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {"FACEBOOK_APP_ID": "a", "TIKTOK_CLIENT_KEY": ""}); p.start(); self.addCleanup(p.stop)
        facebook._save({"id": "123", "name": "Kênh", "access_token": "PAGE"})
        self.vid = self.new_video()
        self.img = self.root / "post.jpg"; self.img.write_bytes(b"x")
        self.cfg = json.loads(json.dumps(CFG))
        self.cfg["publish"]["facebook"] = {"enabled": True, "video_state": "PUBLISHED", "utc_offset_hours": 7,
                                           "posts": {"enabled": True, "post_time_local": "11:30"}}

    def msgs(self):
        return [c[1][0] for c in self.sent if c[0] == "send_message"]

    def test_preview_edit_and_publish_once(self):
        with mock.patch.object(fb_post, "draft", return_value="Bài gốc"), \
                mock.patch.object(fb_post, "image_4x5", return_value=self.img):
            review.prepare_fb_post(self.con, self.vid, 6, {"title": "t", "summary": "s"}, [{"voice": "v"}], self.cfg, 50)
        v = db.get_video(self.con, self.vid)
        self.assertTrue(v["fb_post"].startswith("Bài gốc"))
        self.assertIn("send_photo", [c[0] for c in self.sent])
        # Du trả lời tin xem trước bằng câu khác -> thành nội dung bài
        review.handle_update(self.con, text("Bài Du viết lại", reply_to=v["fb_post_msg"]), self.cfg)
        self.assertTrue(db.get_video(self.con, self.vid)["fb_post"].startswith("Bài Du viết lại"))
        with mock.patch.object(facebook, "upload_reel", return_value={"video_id": "R", "url": "u", "state": "PUBLISHED",
                                                                      "status": "ready"}), \
                mock.patch.object(facebook, "post_photo", return_value={"id": "123_9", "scheduled": True}) as pp:
            review.handle_update(self.con, cb(f"ok:{self.vid}"), self.cfg)
            review.handle_update(self.con, cb(f"fp:{self.vid}"), self.cfg)          # bấm lại: không đăng đôi
        self.assertEqual(pp.call_count, 1)
        self.assertTrue(pp.call_args.args[1].startswith("Bài Du viết lại"))
        self.assertGreater(pp.call_args.args[2], time.time() + 600)
        self.assertEqual(db.get_video(self.con, self.vid)["fb_post_id"], "123_9")
        self.assertIn("hẹn đăng lúc 11:30", self.msgs()[-1])

    def test_no_post_when_disabled_or_gates_fail(self):
        self.cfg["publish"]["facebook"]["posts"]["enabled"] = False
        with mock.patch.object(fb_post, "draft") as d:
            review.prepare_fb_post(self.con, self.vid, 6, {}, [], self.cfg, 50)
        d.assert_not_called()
        self.cfg["publish"]["facebook"]["posts"]["enabled"] = True
        with mock.patch.object(fb_post, "draft", return_value=""), mock.patch.object(fb_post, "image_4x5") as im:
            review.prepare_fb_post(self.con, self.vid, 6, {}, [], self.cfg, 50)
        im.assert_not_called()
        self.assertIn("chỉ đăng Reel", self.msgs()[-1])

    def test_facebook_and_instagram_share_one_post(self):
        """Kênh Hàn bật cả Trang Facebook (21/11/2026): một lần viết, một bản xem trước, một lần trả lời sửa cả hai;
        Instagram giữ bộ hashtag riêng (thêm hashtag chủ đề)."""
        facebook._save({"id": "123", "name": "Kênh", "access_token": "PAGE"},
                       permissions=list(facebook.NEEDED) + list(instagram.NEEDED))
        self.cfg["publish"]["instagram"] = {"enabled": True, "publish_time_local": "19:00", "utc_offset_hours": 9,
                                            "posts": {"enabled": True, "post_time_local": "12:30"}}
        with mock.patch.object(fb_post, "draft", return_value="Bài chung") as d, \
                mock.patch.object(fb_post, "image_4x5", return_value=self.img) as im:
            review.prepare_fb_post(self.con, self.vid, 6, {"title": "t", "summary": "s"}, [{"voice": "v"}], self.cfg, 50)
            review.prepare_ig_post(self.con, self.vid, 6, {"title": "t", "summary": "s"}, [{"voice": "v"}], self.cfg,
                                   50, tags=["điện tái tạo"])
        self.assertEqual((d.call_count, im.call_count), (1, 1))                     # một lần viết, một ảnh
        v = db.get_video(self.con, self.vid)
        self.assertEqual(v["ig_post_msg"], v["fb_post_msg"])
        self.assertEqual(v["ig_post_image"], v["fb_post_image"])
        self.assertIn("#điệntáitạo", v["ig_post"])
        self.assertNotIn("#điệntáitạo", v["fb_post"])
        review.handle_update(self.con, text("Du viết lại", reply_to=v["fb_post_msg"]), self.cfg)
        v = db.get_video(self.con, self.vid)
        self.assertTrue(v["fb_post"].startswith("Du viết lại") and v["ig_post"].startswith("Du viết lại"))
        self.assertIn("#điệntáitạo", v["ig_post"])                                  # hashtag Instagram còn nguyên
        self.assertIn("Facebook + Instagram", self.msgs()[-1])

    def test_scheduled_facebook_post_can_be_edited_after_approval_and_scale_gate_blocks_typos(self):
        self.con.execute("UPDATE ideas SET summary = 'LAP1-B formed 13 billion years ago.' WHERE id = 1")
        self.con.commit()
        with mock.patch.object(fb_post, "draft", return_value="Bài gốc"), \
                mock.patch.object(fb_post, "image_4x5", return_value=self.img):
            review.prepare_fb_post(self.con, self.vid, 6, {"title": "t", "summary": "s"}, [{"voice": "v"}], self.cfg, 50)
        with mock.patch.object(facebook, "upload_reel", return_value={"video_id": "R", "url": "u", "state": "PUBLISHED",
                                                                      "status": "ready"}), \
                mock.patch.object(facebook, "post_photo", return_value={"id": "123_9", "scheduled": True}):
            review.handle_update(self.con, cb(f"ok:{self.vid}"), self.cfg)
        v = db.get_video(self.con, self.vid)
        # Gõ sai bậc đơn vị (13억 thay vì 130억 = 13 billion) -> bị chặn, không sửa bậy lên Facebook
        with mock.patch.object(facebook, "update_post") as upd:
            review.handle_update(self.con, text("13억 년 전 은하예요.", reply_to=v["fb_post_msg"]), self.cfg)
            upd.assert_not_called()
        self.assertIn("lệch bậc đơn vị", self.msgs()[-1])
        # Bản sửa đúng sau khi đã bấm ✅ -> gọi thẳng Graph API cập nhật bài đang hẹn giờ
        with mock.patch.object(facebook, "update_post", return_value=True) as upd:
            review.handle_update(self.con, text("130억 년 전 은하예요.", reply_to=v["fb_post_msg"]), self.cfg)
            upd.assert_called_once()
        self.assertTrue(db.get_video(self.con, self.vid)["fb_post"].startswith("130억 년 전"))
        self.assertIn("đã cập nhật bài hẹn giờ", self.msgs()[-1])


class InstagramTest(DbCase):
    def setUp(self):
        super().setUp()
        self.sent = []
        for name in ("send_message", "answer_callback", "clear_buttons"):
            p = mock.patch.object(tg, name, side_effect=lambda *a, _n=name, **k: self.sent.append((_n, a, k)) or 77)
            p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(instagram.time, "sleep"); p.start(); self.addCleanup(p.stop)
        facebook._save({"id": "123", "name": "Trang", "access_token": "PAGE"},
                       permissions=list(facebook.NEEDED) + list(instagram.NEEDED))
        self.vid = self.new_video()
        (self.root / "output").mkdir(exist_ok=True)

    def test_upload_flow(self):
        video = self.root / "v.mp4"; video.write_bytes(b"\0" * 500)
        posts, polls = [], iter(["IN_PROGRESS", "FINISHED"])

        def get(url, params=None, **kw):
            if url.endswith("/123"):
                return resp({"instagram_business_account": {"id": "IG1", "username": "sujasegye"}})
            if "fields" in (params or {}) and params["fields"].startswith("status_code"):
                return resp({"status_code": next(polls)})
            return resp({"permalink": "https://www.instagram.com/reel/abc/"})

        def post(url, data=None, headers=None, **kw):
            posts.append((url, data if isinstance(data, dict) else None, headers))
            if url.endswith("/IG1/media"):
                return resp({"id": "C1"})
            if "rupload" in url:
                return resp({"success": True})
            return resp({"id": "M1"})
        res = instagram.upload_reel(video, "Chú thích", get=get, post=post)
        self.assertEqual(res, {"id": "M1", "url": "https://www.instagram.com/reel/abc/"})
        create, upload, publish = posts
        self.assertEqual((create[1]["media_type"], create[1]["upload_type"], create[1]["is_ai_generated"]),
                         ("REELS", "resumable", "true"))
        self.assertTrue(upload[0].endswith("/ig-api-upload/v27.0/C1"))
        self.assertEqual((upload[2]["Authorization"], upload[2]["file_size"]), ("OAuth PAGE", "500"))
        self.assertEqual(publish[1]["creation_id"], "C1")

    def _fake_meta(self, polls, upload_status=200):
        """get/post giả của Meta: polls = chuỗi trạng thái hộp chứa lần lượt trả về — "FINISHED", "IN_PROGRESS" hoặc
        "LOST" (= FINISHED nhưng video_status báo Meta không lưu được file, như ca thật 02/12/2026)."""
        posts, polls = [], iter(polls)
        lost = {"uploading_phase": {"status": "error", "bytes_transferred": 0, "errors": [
            {"code": 1363008, "message": "OIL Error[FILE_NOT_FOUND: 6]: File not found."}]},
            "processing_phase": {"status": "error"}}

        def get(url, params=None, **kw):
            if url.endswith("/123"):
                return resp({"instagram_business_account": {"id": "IG1", "username": "sujasegye"}})
            if "fields" in (params or {}) and params["fields"].startswith("status_code"):
                st = next(polls)
                return resp({"status_code": "FINISHED", "video_status": lost} if st == "LOST" else {"status_code": st})
            return resp({"permalink": "https://www.instagram.com/reel/abc/"})

        def post(url, data=None, headers=None, **kw):
            posts.append(url)
            if url.endswith("/IG1/media"):
                return resp({"id": "C%d" % len(posts)})
            if "rupload" in url:
                if upload_status != 200:
                    return resp({"debug_info": {"retriable": False, "type": "ProcessingFailedError",
                                                "message": "Request processing failed"}}, upload_status)
                return resp({"success": True})
            return resp({"id": "M1"})
        return get, post, posts

    def test_lost_file_fails_fast_and_is_never_published(self):
        """Ca thật 02/12/2026 (#21): rupload trả 400 ProcessingFailedError, hộp chứa báo FINISHED nhưng video_status ghi
        FILE_NOT_FOUND -> báo lỗi ngay (không chờ 10 phút), KHÔNG gọi media_publish lên một hộp chứa rỗng."""
        video = self.root / "v.mp4"; video.write_bytes(b"\0" * 500)
        get, post, posts = self._fake_meta(["LOST"], upload_status=400)
        with self.assertRaisesRegex(instagram.InstagramError, "phía Meta"):
            instagram.upload_reel(video, "x", get=get, post=post)
        self.assertFalse(any("media_publish" in u for u in posts))

    def test_late_answer_with_intact_container_is_waited_out(self):
        video = self.root / "v.mp4"; video.write_bytes(b"\0" * 500)
        get, post, posts = self._fake_meta(["IN_PROGRESS", "IN_PROGRESS", "FINISHED"], upload_status=400)
        self.assertEqual(instagram.upload_reel(video, "x", get=get, post=post)["id"], "M1")

    def test_already_published_container_is_never_published_again(self):
        # 03/12/2026: hộp chứa đã PUBLISHED (lượt trước mất câu trả lời) -> lấy bài mới nhất, không gọi media_publish
        get, post, posts = self._fake_meta(["PUBLISHED"])

        def get2(url, params=None, **kw):
            if url.endswith("/IG1/media"):
                return resp({"data": [{"id": "M9", "permalink": "https://www.instagram.com/reel/m9/"}]})
            return get(url, params=params, **kw)
        with mock.patch.object(facebook, "_token", return_value={"page_id": "123", "page_token": "PAGE"}):
            res = instagram.publish_container("C1", get=get2, post=post)
        self.assertEqual(res["id"], "M9")
        self.assertFalse(any("media_publish" in u for u in posts))

    def test_network_error_after_publishing_does_not_trigger_a_repost(self):
        get, post, posts = self._fake_meta(["FINISHED", "PUBLISHED"])

        def flaky_post(url, **kw):
            if "media_publish" in url:
                posts.append(url)
                raise requests.ConnectionError("đứt mạng lúc chờ trả lời")
            return post(url, **kw)

        def get2(url, params=None, **kw):
            if url.endswith("/IG1/media"):
                return resp({"data": [{"id": "M7", "permalink": "https://www.instagram.com/reel/m7/"}]})
            return get(url, params=params, **kw)
        with mock.patch.object(facebook, "_token", return_value={"page_id": "123", "page_token": "PAGE"}):
            self.assertEqual(instagram.publish_container("C1", get=get2, post=flaky_post)["id"], "M7")

    def test_rate_limit_is_not_an_auth_error(self):
        # ca thật 03/12/2026 12:47 giờ Hàn: "Application request limit reached" (mã 4, kiểu OAuthException)
        r = resp({"error": {"message": "Application request limit reached", "type": "OAuthException", "code": 4}}, 403)
        with self.assertRaises(facebook.FacebookRateLimitError) as ctx:
            facebook._check(r)
        self.assertNotIsInstance(ctx.exception, facebook.FacebookAuthError)
        self.assertIsInstance(ctx.exception, facebook.FacebookUploadError)      # vòng đăng tự thử lại sau
        with self.assertRaises(facebook.FacebookAuthError):
            facebook._check(resp({"error": {"message": "Session expired", "type": "OAuthException", "code": 190}}, 400))

    def test_other_upload_errors_still_fail(self):
        video = self.root / "v.mp4"; video.write_bytes(b"\0" * 500)
        get, post, _ = self._fake_meta([])

        def bad_post(url, data=None, headers=None, **kw):
            if "rupload" in url:
                return resp({"error": {"message": "Invalid file", "code": 1}}, 400)
            return post(url, data=data, headers=headers, **kw)
        with self.assertRaises(facebook.FacebookUploadError):
            instagram.upload_reel(video, "x", get=get, post=bad_post)

    def _ig_cfg(self):
        cfg = json.loads(json.dumps(CFG))
        cfg["publish"]["instagram"] = {"enabled": True, "publish_time_local": "19:00", "utc_offset_hours": 9}
        db.transition_video(self.con, self.vid, "pending_review", "approved")
        db.update_video(self.con, self.vid, instagram_due="2026-12-02T10:00:00Z")
        return cfg

    def test_reel_is_uploaded_ahead_and_only_published_at_due_time(self):
        cfg = self._ig_cfg()
        morning = datetime(2026, 12, 2, 0, 0, tzinfo=timezone.utc)          # 09:00 giờ Hàn, đăng lúc 19:00
        with mock.patch.object(review, "_ig_file_and_caption", return_value=(self.root / "v.mp4", "x")), \
                mock.patch.object(instagram, "prepare_reel", side_effect=[instagram.InstagramError("Meta"), "C5"]) as prep, \
                mock.patch.object(instagram, "publish_container", return_value={"id": "M5", "url": "u"}) as pub, \
                mock.patch.object(instagram, "upload_reel") as up:
            self.assertEqual(review.prepare_instagram_due(self.con, cfg, morning), [])             # Meta lỗi
            self.assertEqual(review.prepare_instagram_due(self.con, cfg, morning + timedelta(minutes=30)), [self.vid])
            self.assertEqual(review.prepare_instagram_due(self.con, cfg, morning + timedelta(hours=1)), [])  # đã có
            self.assertEqual(prep.call_count, 2)
            self.assertEqual(review.publish_instagram_due(self.con, cfg, morning + timedelta(hours=9)), [])  # chưa tới giờ
            pub.assert_not_called()
            self.assertEqual(review.publish_instagram_due(self.con, cfg, morning + timedelta(hours=10, minutes=1)),
                             [self.vid])
        pub.assert_called_once_with("C5")
        up.assert_not_called()                                                # tới giờ không phải tải gì
        self.assertEqual(db.get_video(self.con, self.vid)["instagram_id"], "M5")
        self.assertEqual(db.get_state(self.con, f"ig_cid_{self.vid}"), "")

    def test_broken_prepared_container_falls_back_to_fresh_upload(self):
        cfg = self._ig_cfg()
        at = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)
        db.set_state(self.con, f"ig_cid_{self.vid}", f"C5|{at.isoformat()}")
        with mock.patch.object(review, "_ig_file_and_caption", return_value=(self.root / "v.mp4", "x")), \
                mock.patch.object(instagram, "publish_container", side_effect=instagram.InstagramError("hỏng")), \
                mock.patch.object(instagram, "upload_reel", return_value={"id": "M6", "url": "u"}) as up:
            self.assertEqual(review.publish_instagram_due(self.con, cfg, at + timedelta(hours=9, minutes=5)), [self.vid])
        up.assert_called_once()
        # hộp chứa quá 24 giờ thì không thử đăng, tải lại luôn
        db.update_video(self.con, self.vid, instagram_id=None)
        db.set_state(self.con, f"ig_{self.vid}", "")
        db.set_state(self.con, f"ig_cid_{self.vid}", f"C7|{(at - timedelta(hours=30)).isoformat()}")
        with mock.patch.object(review, "_ig_file_and_caption", return_value=(self.root / "v.mp4", "x")), \
                mock.patch.object(instagram, "publish_container") as pub, \
                mock.patch.object(instagram, "upload_reel", return_value={"id": "M7", "url": "u"}):
            review.publish_instagram_due(self.con, cfg, at + timedelta(hours=9, minutes=5))
        pub.assert_not_called()

    def test_not_linked_account(self):
        with self.assertRaisesRegex(instagram.InstagramError, "chưa liên kết"):
            instagram.account(get=lambda url, params=None, **kw: resp({}))

    def test_scheduled_by_the_bot_and_posted_once(self):
        cfg = json.loads(json.dumps(CFG))
        cfg["publish"]["instagram"] = {"enabled": True, "publish_time_local": "19:00", "utc_offset_hours": 9}
        db.transition_video(self.con, self.vid, "pending_review", "approved")
        review.schedule_instagram(self.con, db.get_video(self.con, self.vid), cfg)
        due = db.get_video(self.con, self.vid)["instagram_due"]
        self.assertTrue(due)
        with mock.patch.object(instagram, "upload_reel", return_value={"id": "M1", "url": "u"}) as up:
            self.assertEqual(review.publish_instagram_due(self.con, cfg, datetime.now(timezone.utc)), [])   # chưa tới giờ
            later = datetime.fromisoformat(due.replace("Z", "+00:00")) + timedelta(minutes=1)
            self.assertEqual(review.publish_instagram_due(self.con, cfg, later), [self.vid])
            self.assertEqual(review.publish_instagram_due(self.con, cfg, later), [])                        # một lần
        self.assertEqual(up.call_count, 1)
        self.assertEqual(db.get_video(self.con, self.vid)["instagram_id"], "M1")

    def test_transient_error_retried_before_asking_du(self):
        """30/11: Meta báo ProcessingFailedError ở bước tải file, bấm thử lại sau ít phút thì được."""
        cfg = json.loads(json.dumps(CFG))
        cfg["publish"]["instagram"] = {"enabled": True, "publish_time_local": "19:00", "utc_offset_hours": 9}
        db.transition_video(self.con, self.vid, "pending_review", "approved")
        t = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
        db.update_video(self.con, self.vid, instagram_due="2026-11-30T10:00:00Z")
        err = facebook.FacebookUploadError("Facebook lỗi 400: ProcessingFailedError")
        steps = [0]
        for m in review.IG_RETRY_MINUTES:
            steps.append(steps[-1] + m + 1)
        with mock.patch.object(instagram, "upload_reel", side_effect=err) as up:
            for minutes in steps:
                review.publish_instagram_due(self.con, cfg, t + timedelta(minutes=minutes))
                if minutes != steps[-1]:
                    self.assertFalse([c for c in self.sent if "Instagram lỗi" in c[1][0]])   # chưa làm phiền Du
            self.assertEqual(up.call_count, len(steps))
        self.assertGreaterEqual(steps[-1], 6 * 60)             # tự thử trải ra hàng giờ (Meta lỗi theo đợt)
        alerts = [c for c in self.sent if "Instagram lỗi" in c[1][0]]
        self.assertEqual(len(alerts), 1)                       # chỉ báo Du sau lượt tự thử cuối
        self.assertIn(f"đã tự thử {len(steps)} lần", alerts[0][1][0])
        self.assertIsNone(db.get_video(self.con, self.vid)["instagram_due"])
        self.assertEqual(db.get_state(self.con, f"ig_try_{self.vid}"), "0")   # Du bấm thử lại -> lại đủ lượt tự thử

    def test_not_ready_is_mentioned_once_a_day(self):
        facebook._save({"id": "123", "name": "Trang", "access_token": "PAGE"}, permissions=list(facebook.NEEDED))
        cfg = json.loads(json.dumps(CFG))
        cfg["publish"]["instagram"] = {"enabled": True, "publish_time_local": "19:00", "utc_offset_hours": 9}
        for _ in range(2):
            review.schedule_instagram(self.con, db.get_video(self.con, self.vid), cfg)
        self.assertEqual(sum("instagram_content_publish" in c[1][0] for c in self.sent), 1)
        self.assertIsNone(db.get_video(self.con, self.vid)["instagram_due"])


class SlotCollisionTest(DbCase):
    """Ca thật 21/11: hai video duyệt cùng lúc -> cùng hẹn 19:00 một ngày. Video sau phải lùi sang ngày kế tiếp."""

    def test_next_free_day(self):
        from src.publish import youtube
        cfg = {"publish_time_local": "19:00", "utc_offset_hours": 9}
        now = datetime(2026, 11, 21, 1, 0, tzinfo=timezone.utc)                 # 10:00 giờ Hàn
        first = youtube.compute_publish_at(cfg, now)
        self.assertEqual(first, "2026-11-21T10:00:00Z")
        self.assertEqual(youtube.compute_publish_at(cfg, now, taken={first}), "2026-11-22T10:00:00Z")
        self.assertEqual(youtube.compute_publish_at(cfg, now, taken={first, "2026-11-22T10:00:00Z"}),
                         "2026-11-23T10:00:00Z")

    def test_taken_times_per_platform(self):
        future = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0)
        past = (datetime.now(timezone.utc) - timedelta(days=1)).replace(microsecond=0)
        z = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
        db.set_state(self.con, "yt_publish_at_7", z(future))
        db.set_state(self.con, "yt_publish_at_8", z(past))                      # đã qua: không chiếm khung
        db.set_state(self.con, "yt_publish_at_9", "")                          # đã soát xong
        self.assertEqual(review._taken_times(self.con, "youtube"), {z(future)})
        db.update_video(self.con, self.new_video(), instagram_due=z(future), facebook_at=future.isoformat())
        self.assertEqual(review._taken_times(self.con, "instagram"), {z(future)})
        self.assertEqual(review._taken_times(self.con, "facebook"), {z(future)})

    def test_long_video_does_not_take_a_shorts_slot(self):
        """Video dài thứ Bảy (script_id rỗng) chiếm 19:00 thì Shorts hôm đó vẫn đăng 19:00 — không thì mọi Shorts sau
        đó lùi một ngày."""
        z = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
        at1 = z((datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0))
        at2 = z((datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0))
        short = self.new_video()                                              # Shorts (có script_id)
        long_id = db.upsert_video(self.con, None, "output/long_1.mp4", "Tuần qua", "Mô tả", [], [])
        db.set_state(self.con, f"yt_publish_at_{short}", at1)
        db.set_state(self.con, f"yt_publish_at_{long_id}", at2)
        self.assertEqual(review._taken_times(self.con, "youtube"), {at1})
        self.assertEqual(review._taken_times(self.con, "youtube", long=True), {at2})


class FacebookAccessReminderTest(DbCase):
    def test_expiry_is_saved_and_reminded_once_a_day_in_the_last_week(self):
        facebook._save({"id": "123", "name": "Trang", "access_token": "PAGE"})
        expires = int(time.time()) + 5 * 86400

        def get(url, params=None, **kw):
            if url.endswith("/oauth/access_token"):
                return resp({"access_token": "APP"})
            return resp({"data": {"type": "PAGE", "expires_at": 0, "data_access_expires_at": expires}})
        with mock.patch.dict(os.environ, {"FACEBOOK_APP_ID": "a", "FACEBOOK_APP_SECRET": "s"}):
            facebook.remember_data_access_expiry(get)
        self.assertAlmostEqual(facebook.data_access_days_left(), 5, delta=0.1)
        sent = []
        with mock.patch.object(tg, "send_message", side_effect=lambda t, **k: sent.append(t) or 1):
            self.assertTrue(review.remind_facebook_access(self.con))
            self.assertFalse(review.remind_facebook_access(self.con))          # cùng ngày: không nhắc lại
            later = datetime.now(timezone.utc) - timedelta(days=30)            # còn 35 ngày: chưa nhắc
            self.assertFalse(review.remind_facebook_access(self.con, later))
        self.assertIn("/facebook", sent[0])


class InstagramAgentTest(DbCase):
    def setUp(self):
        super().setUp()
        from src.analysis import learned
        self.learned = learned

    def test_weekly_measure_and_learn(self):
        from src import ig_insights, learning
        facebook._save({"id": "123", "name": "Trang", "access_token": "PAGE"},
                       permissions=list(facebook.NEEDED) + list(instagram.NEEDED) + ["instagram_manage_insights"])
        cfg = {"publish": {"instagram": {"enabled": True}}}
        now = datetime.now(timezone.utc)
        for k in range(101, 105):                             # 4 Reel đã đăng 5 ngày trước
            self.con.execute("INSERT INTO ideas (id,title,title_norm,source_url,source_name) VALUES (?,?,?,?,?)",
                             (k, f"세계 지도: x{k}", f"x{k}", f"u{k}", "World Bank Open Data"))
            self.con.execute("INSERT INTO scripts (id,idea_id,body,status) VALUES (?,?,?,'verified')",
                             (k, k, "- voice: 한국 23위입니다\n"))
            self.con.execute("INSERT INTO videos (id,script_id,file,title,status,instagram_id,instagram_due)"
                             " VALUES (?,?,?,?,'published',?,?)",
                             (k, k, "f", f"V{k}", f"IG{k}", (now - timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ")))
        self.con.commit()
        views = {"IG101": 300, "IG102": 400, "IG103": 350, "IG104": 9000}

        def get(url, params=None, **kw):
            if url.endswith("/123"):
                return resp({"instagram_business_account": {"id": "U1", "username": "sujasegye"}})
            if url.endswith("/U1"):
                return resp({"followers_count": 210, "media_count": 4, "username": "sujasegye"})
            mid = url.rsplit("/", 2)[-2]
            return resp({"data": [{"name": "views", "values": [{"value": views[mid]}]},
                                  {"name": "reels_skip_rate", "values": [{"value": 40.0}]},
                                  {"name": "ig_reels_avg_watch_time", "values": [{"value": 15000}]},
                                  {"name": "total_interactions", "values": [{"value": 12}]}]})
        with mock.patch("src.fb_insights._duration", return_value=30.0):
            text = "\n".join(ig_insights.update(self.con, cfg, now, get=get))
        self.assertIn("@sujasegye: 210 người theo dõi", text)
        self.assertIn("#104 “V104”: 9.000 lượt xem", text)
        self.assertIn("Lướt qua trong 3 giây đầu: trung bình 40,0%", text)
        self.assertIn("🚀 Đột biến: #104", text)
        prefs = learning.preferences("ig_preferences")
        self.assertEqual(prefs["metric"], "engaged_pct")          # 100 - tỷ lệ lướt qua 3 giây đầu
        self.assertEqual(ig_insights.watch_seconds(15000, 30.0), 15.0)  # mili giây đoán ra từ độ dài video

    def test_off_or_not_ready(self):
        from src import ig_insights
        self.assertEqual(ig_insights.update(self.con, {"publish": {}}), [])
        self.assertEqual(ig_insights.update(self.con, {"publish": {"instagram": {"enabled": True}}}), [])


if __name__ == "__main__":
    unittest.main()


class IgPostTest(DbCase):
    """Bài viết Instagram mỗi ngày ngoài Reel (kênh Hàn, Du xin 21/11/2026): soạn lúc gửi duyệt, ✅ là duyệt cả bài,
    bot đăng khi tới giờ 12:30 giờ Hàn, mỗi video một lần, mỗi khung giờ một bài."""

    def setUp(self):
        super().setUp()
        self.sent = []
        for name in ("send_message", "send_video", "send_photo", "send_document", "answer_callback",
                     "clear_buttons"):
            p = mock.patch.object(tg, name, side_effect=lambda *a, _n=name, **k: self.sent.append((_n, a, k)) or 88)
            p.start(); self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {"TIKTOK_CLIENT_KEY": ""}); p.start(); self.addCleanup(p.stop)
        facebook._save({"id": "123", "name": "Trang", "access_token": "PAGE"},
                       permissions=list(facebook.NEEDED) + list(instagram.NEEDED))
        self.vid = self.new_video()
        self.img = self.root / "ig.jpg"; self.img.write_bytes(b"x")
        self.cfg = json.loads(json.dumps(CFG))
        self.cfg["publish"].update(
            facebook={"enabled": False}, tiktok={"enabled": False}, hashtags_fixed=["#숫자세계", "#Shorts"],
            instagram={"enabled": True, "publish_time_local": "19:00", "utc_offset_hours": 9,
                       "posts": {"enabled": True, "post_time_local": "12:30"}})

    def msgs(self):
        return [c[1][0] for c in self.sent if c[0] == "send_message"]

    def test_prepare_edit_schedule_and_publish_once(self):
        with mock.patch.object(fb_post, "draft", return_value="본문 첫 줄") as d, \
                mock.patch.object(fb_post, "image_4x5", return_value=self.img), \
                mock.patch("src.crew.translate_for_review", return_value="bản dịch"):
            review.prepare_ig_post(self.con, self.vid, 6, {"title": "t", "summary": "s"}, [{"voice": "v"}], self.cfg,
                                   50, tags=["재생 에너지", "OECD"])
        self.assertEqual(d.call_args.kwargs["platform"], "instagram")
        v = db.get_video(self.con, self.vid)
        self.assertTrue(v["ig_post"].startswith("본문 첫 줄"))
        self.assertIn("#숫자세계 #재생에너지 #OECD", v["ig_post"])               # cố định + chủ đề, bỏ #Shorts
        self.assertNotIn("#Shorts", v["ig_post"])
        self.assertIn("send_photo", [c[0] for c in self.sent])
        # Du trả lời tin xem trước bằng câu khác -> thành nội dung bài
        review.handle_update(self.con, text("Du viết lại", reply_to=v["ig_post_msg"]), self.cfg)
        self.assertTrue(db.get_video(self.con, self.vid)["ig_post"].startswith("Du viết lại"))
        review.handle_update(self.con, cb(f"ok:{self.vid}"), self.cfg)              # ✅ -> hẹn giờ
        v = db.get_video(self.con, self.vid)
        due = datetime.fromisoformat(v["ig_post_due"].replace("Z", "+00:00"))
        self.assertEqual((due.hour, due.minute), (3, 30))                           # 12:30 giờ Hàn
        self.assertTrue(any("Bài viết Instagram" in m and "12:30" in m for m in self.msgs()))
        with mock.patch.object(instagram, "post_image", return_value={"id": "IGP", "url": "https://ig/p/1"}) as pi:
            self.assertEqual(review.publish_ig_posts_due(self.con, self.cfg, due - timedelta(minutes=5)), [])
            self.assertEqual(review.publish_ig_posts_due(self.con, self.cfg, due + timedelta(minutes=1)), [self.vid])
            self.assertEqual(review.publish_ig_posts_due(self.con, self.cfg, due + timedelta(hours=1)), [])
        self.assertEqual(pi.call_count, 1)
        self.assertTrue(pi.call_args.args[1].startswith("Du viết lại"))
        self.assertEqual(db.get_video(self.con, self.vid)["ig_post_id"], "IGP")

    def test_disabled_or_gate_failure_means_no_post(self):
        self.cfg["publish"]["instagram"]["posts"]["enabled"] = False
        with mock.patch.object(fb_post, "draft") as d:
            review.prepare_ig_post(self.con, self.vid, 6, {}, [], self.cfg, 50)
        d.assert_not_called()
        self.cfg["publish"]["instagram"]["posts"]["enabled"] = True
        with mock.patch.object(fb_post, "draft", return_value=""), mock.patch.object(fb_post, "image_4x5") as im:
            review.prepare_ig_post(self.con, self.vid, 6, {}, [], self.cfg, 50)
        im.assert_not_called()
        self.assertIn("chỉ đăng Reel", self.msgs()[-1])

    def test_failure_offers_retry_button_that_posts_now(self):
        db.update_video(self.con, self.vid, ig_post="bài", ig_post_image=str(self.img),
                        ig_post_due="2026-11-21T03:30:00Z")
        db.transition_video(self.con, self.vid, "pending_review", "approved")
        now = datetime(2026, 11, 21, 4, tzinfo=timezone.utc)
        with mock.patch.object(instagram, "post_image", side_effect=RuntimeError("503")):
            review.publish_ig_posts_due(self.con, self.cfg, now)
        self.assertIsNone(db.get_video(self.con, self.vid)["ig_post_due"])         # không tự thử lại liên tục
        self.assertEqual(self.sent[-1][2]["buttons"][0][0][1], f"ip:{self.vid}")
        with mock.patch.object(instagram, "post_image", return_value={"id": "IGP2", "url": "u"}) as pi:
            review.handle_update(self.con, cb(f"ip:{self.vid}"), self.cfg)
        self.assertEqual(pi.call_count, 1)
        self.assertEqual(db.get_video(self.con, self.vid)["ig_post_id"], "IGP2")

    def test_one_post_per_slot(self):
        db.update_video(self.con, self.vid, ig_post_due="2026-11-22T03:30:00Z")
        with mock.patch("src.review.datetime") as dt:
            dt.now.return_value = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
            dt.fromisoformat = datetime.fromisoformat
            self.assertEqual(review._taken_times(self.con, "ig_post"), {"2026-11-22T03:30:00Z"})


class IgImageTest(unittest.TestCase):
    def test_crop_is_4x5_from_the_top(self):
        from PIL import Image
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            full = Path(d) / "f.jpg"
            im = Image.new("RGB", (1080, 1920), "black")
            im.paste((255, 0, 0), (0, 0, 1080, 60))                                  # dải đỏ: phải bị cắt bỏ
            im.save(full)

            def fake_image(sid, out):
                Path(out).write_bytes(full.read_bytes())
                return Path(out)
            with mock.patch.object(fb_post, "image", side_effect=fake_image):
                out = fb_post.image_4x5(6, Path(d) / "ig.jpg")
            got = Image.open(out)
            self.assertEqual(got.size, (1080, 1350))
            self.assertLess(got.getpixel((540, 5))[0], 60)                           # dải đỏ ở đỉnh đã bị bỏ
            self.assertFalse((Path(d) / "ig_full.jpg").exists())

    def test_korean_instagram_prompt_asks_for_korean_source_line(self):
        from src import lang
        seen = []
        cfg = {"channel": {"name": "숫자세계", "description": "kênh dữ liệu"}, "policy_rules": ""}
        with lang.using("ko"):
            fb_post.draft({"summary": "s"}, ["v"], cfg, run=lambda **k: seen.append(k["description"]) or "",
                          platform="instagram")
        self.assertIn("INSTAGRAM", seen[0])
        self.assertIn("출처:", seen[0])
        self.assertIn("TIẾNG HÀN", seen[0])
        self.assertNotIn('"Nguồn:', seen[0])
