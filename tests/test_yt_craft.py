"""Test agent Học nghề YouTube (src/yt_craft.py) + agent Kênh đang lên (src/analysis/rising.py) — không gọi mạng,
không gọi LLM thật. Số liệu giả theo những gì đo được trên VM ngày 29/11/2026.

    python -m unittest tests.test_yt_craft -v
"""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from src import db, learning, review, yt_craft
from src import telegram_bot as tg
from src.analysis import learned, rising
from tests.test_channel_agents import CFG, OWNER

NOW = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
YPP_TEXT = ("Starting February 1, 2027, we are introducing updates to the YouTube Partner Program (YPP). To continue"
            " fully monetizing your content, review and accept the updated terms in YouTube Studio by January 31, 2027."
            " The YouTube Partner Program gives creators greater access to YouTube resources and monetization features."
            " Shorts creators can join with 1,000 subscribers and 10 million valid public Shorts views in 90 days."
            " Channels must follow the YouTube channel monetization policies, including the inauthentic content"
            " policy that covers mass-produced or repetitive content.")


def page(text: str, title: str = "YouTube Partner Program overview - YouTube Help") -> bytes:
    return (f"<html><head><title>{title}</title><script>var x = 1;</script></head><body><nav>Menu Help</nav>"
            f"<div class='article-content-container'><p>{text}</p></div><footer>Google</footer></body></html>"
            ).encode("utf-8")


def yt_feed(entries) -> bytes:
    rows = "".join(
        f"<entry><id>yt:video:{vid}</id><yt:videoId>{vid}</yt:videoId><title>{title}</title>"
        f"<link rel='alternate' href='https://www.youtube.com/watch?v={vid}'/><published>{pub}</published>"
        f"<media:group><media:description>d</media:description><media:community>"
        f"<media:statistics views='{views}'/></media:community></media:group></entry>"
        for vid, title, pub, views in entries)
    return ("<?xml version='1.0' encoding='UTF-8'?><feed xmlns='http://www.w3.org/2005/Atom'"
            " xmlns:yt='http://www.youtube.com/xml/schemas/2015' xmlns:media='http://search.yahoo.com/mrss/'>"
            f"<title>c</title>{rows}</feed>").encode("utf-8")


def rss(entries) -> bytes:
    rows = "".join(f"<item><title>{t}</title><link>{link}</link><pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate>"
                   f"<description>{d}</description></item>" for t, link, d in entries)
    return f"<?xml version='1.0'?><rss version='2.0'><channel><title>f</title>{rows}</channel></rss>".encode("utf-8")


class Resp:
    def __init__(self, payload, status=200):
        self.status_code, self.payload = status, payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(self.payload)}]}}]}


def lesson(topic, claim, quote="", evidence="kinh_nghiem", supports=(), contradicts=(), shorts=True):
    return {"topic": topic, "claim": claim, "quote": quote, "evidence": evidence, "shorts": shorts,
            "supports": list(supports), "contradicts": list(contradicts)}


class Case(unittest.TestCase):
    def setUp(self):
        import logging
        logging.disable(logging.WARNING); self.addCleanup(logging.disable, logging.NOTSET)
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for target, attr, val in [(db, "DB_PATH", self.root / "t.db"),
                                  (learned, "LEARNED_PATH", self.root / "learned.yaml")]:
            p = mock.patch.object(target, attr, val); p.start(); self.addCleanup(p.stop)
        # file đếm hạn mức YouTube RIÊNG cho từng test (04/12/2026): tests/__init__.py chỉ đặt một file cho cả lượt test
        # -> test_search_respects_shared_quota ghi 4 lượt tải vào ngày NOW và RisingTest (cùng ngày NOW) tưởng hết
        # hạn mức, bỏ bước tìm kiếm — chạy riêng thì qua, chạy cả file thì đỏ
        p = mock.patch.dict(os.environ, {"YT_QUOTA_FILE": str(self.root / "yt_quota.json")})
        p.start(); self.addCleanup(p.stop)
        self.con = db.connect(); self.addCleanup(self.con.close)
        self.sent = []

    def add_lesson(self, source, supports=(), contradicts=(), evidence="kinh_nghiem", layer="thuc_chien",
                   verified=None, shorts=1, published="2026-10-01T00:00:00+00:00", claim="điều gì đó đủ dài",
                   platform=None):
        self.con.execute("INSERT INTO craft_lessons (source_id, layer, source, kind, topic, claim, quote, evidence,"
                         " shorts, verified, supports, contradicts, published, at, platform)"
                         " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (f"id-{source}-{claim}", layer, source, "video", "mo_dau", claim, "", evidence, shorts,
                          verified, json.dumps(list(supports)), json.dumps(list(contradicts)), published,
                          NOW.isoformat(), platform))
        self.con.commit()


# ------------------------------------------------------------------ trích bài học
class QuoteAndCleanTest(Case):
    def test_quote_must_be_in_the_text(self):
        self.assertTrue(yt_craft.quote_found("review and accept the updated terms in YouTube Studio", YPP_TEXT))
        # model hay đổi chút dấu câu / chữ hoa, bỏ một từ ở cuối — vẫn tính là có
        self.assertTrue(yt_craft.quote_found("Review and accept the updated terms in YouTube Studio by January",
                                             YPP_TEXT))
        self.assertFalse(yt_craft.quote_found("post three Shorts every day to beat the algorithm", YPP_TEXT))
        self.assertFalse(yt_craft.quote_found("YouTube Partner Program", YPP_TEXT))       # < 5 từ: không làm căn cứ

    def test_clean_forces_schema(self):
        item = {"id": "u", "layer": "thuc_chien", "kind": "article", "source": "Tubefilter"}
        raw = {"lessons": [
            lesson("mo_dau", "Giây đầu quyết định người xem ở lại hay lướt qua.",
                   "review and accept the updated terms in YouTube Studio", "so_lieu", ["giay_dau", "bia"],
                   ["giay_dau", "gio_dang"]),
            lesson("camera", "Dùng máy quay tốt hơn để được đề xuất nhiều."),          # chủ đề lạ -> bỏ
            lesson("tieu_de", "ngắn"),                                                 # câu quá ngắn -> bỏ
            dict(lesson("tieu_de", "Tiêu đề Shorts không quan trọng bằng giây đầu.", "x y z"), evidence="chinh_thuc")]}
        out = yt_craft.clean_lessons(raw, item, YPP_TEXT)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["supports"], ["giay_dau"])          # mã lạ bị bỏ
        self.assertEqual(out[0]["contradicts"], ["gio_dang"])       # không vừa ủng hộ vừa nói ngược cùng một điều
        self.assertTrue(out[0]["verified"])
        self.assertEqual(out[1]["evidence"], "y_kien")              # nguồn thực chiến không được tự nhận "chính thức"
        self.assertFalse(out[1]["verified"])
        official = yt_craft.clean_lessons(raw, dict(item, layer="chinh_thuc"), YPP_TEXT)
        self.assertEqual({les["evidence"] for les in official}, {"chinh_thuc"})
        self.assertIsNone(yt_craft.clean_lessons(raw, item)[0]["verified"])      # video: không có bản chữ để soát
        self.assertEqual(yt_craft.clean_lessons([{"topic": "x"}, "rác"], item), [])
        # Ca thật 01/12/2026: bài từ maily.so / gpters.org bị model để nguyên câu tiếng Hàn trong "claim" -> loại
        ko_raw = {"lessons": [lesson("tang_truong", "유튜브 구독자는 1,000명까지만 신경 쓰면 충분합니다.")]}
        self.assertEqual(yt_craft.clean_lessons(ko_raw, item), [])

    def test_api_key_never_reaches_the_log(self):
        err = RuntimeError("503 Server Error: Service Unavailable for url: https://generativelanguage.googleapis.com"
                           "/v1beta/models/m:generateContent?key=AQ.Ab8SECRETSECRET")
        self.assertNotIn("SECRET", yt_craft.scrub(err))
        self.assertIn("key=***", yt_craft.scrub(err))

    def test_relevance_filter(self):
        self.assertTrue(yt_craft.relevant({"title": "100일 동안 매일 쇼츠를 올려봤습니다 (수익 전부 공개)"}))
        self.assertTrue(yt_craft.relevant({"title": "YouTube Literally Just Changed the Algorithm"}))
        # thử thật 29/11: tìm "kinh nghiệm làm youtube shorts" ra video dạy reup và làm phim AI hàng loạt
        self.assertFalse(yt_craft.relevant({"title": "Thực Chiến 3 Ngày Xây Kênh YOUTUBE Bật Kiếm Tiền - Share Key REUP"}))
        self.assertFalse(yt_craft.relevant({"title": "Tuyệt Chiêu Tạo Video AI Bằng Google Flow Kiếm Tiền YouTube"}))
        self.assertFalse(yt_craft.relevant({"title": "Thi Thử IOE Cấp Trường Lớp 5"}))


# ------------------------------------------------------------------ trang chính thức
class OfficialPageTest(Case):
    PAGE = {"name": "Điều kiện YPP", "url": "https://support.google.com/youtube/answer/72851?hl=en"}

    def fake_post(self, calls, lessons=None, change=None):
        def post(url, headers=None, json=None, timeout=None):
            text = json["contents"][0]["parts"][-1]["text"]
            calls.append(text)
            if "vừa thay đổi" in text:
                return Resp(change or {"summary": "YPP có điều khoản mới từ 1/2/2027", "impact": "cao", "action": "đọc"})
            return Resp({"lessons": lessons if lessons is not None else [
                lesson("kiem_tien", "Phải chấp nhận điều khoản YPP mới trước 31/1/2027 để tiếp tục kiếm tiền.",
                       "review and accept the updated terms in YouTube Studio by January 31, 2027"),
                lesson("kiem_tien", "Nội dung sản xuất hàng loạt, lặp lại không được kiếm tiền.",
                       "inauthentic content policy that covers mass-produced or repetitive content",
                       supports=["khong_theo_mau"])]})
        return post

    def test_first_read_then_same_then_changed(self):
        calls = []
        res = yt_craft.check_page(self.con, self.PAGE, get=lambda u: page(YPP_TEXT), post=self.fake_post(calls))
        self.assertEqual(res["status"], "new")
        rows = self.con.execute("SELECT * FROM craft_lessons").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["evidence"] for r in rows}, {"chinh_thuc"})
        self.assertTrue(all(r["verified"] == 1 for r in rows))
        self.assertNotIn("var x", calls[0])                      # chỉ phần bài, không script / menu
        # tuần sau: trang y hệt -> không gọi model
        res = yt_craft.check_page(self.con, self.PAGE, get=lambda u: page(YPP_TEXT), post=self.fake_post(calls))
        self.assertEqual((res["status"], len(calls)), ("same", 1))
        # trang đổi một câu về kiếm tiền -> tóm tắt phần đổi, báo khẩn, bài học cũ của trang được thay
        new_text = YPP_TEXT + " Starting March 2027, channels that use AI voices must disclose synthetic content."
        res = yt_craft.check_page(self.con, self.PAGE, get=lambda u: page(new_text),
                                  post=self.fake_post(calls, lessons=[]))
        self.assertEqual(res["status"], "changed")
        self.assertEqual(res["added"], ["Starting March 2027, channels that use AI voices must disclose synthetic"
                                        " content."])
        self.assertTrue(res["urgent"])
        self.assertIn("+ Starting March 2027", calls[-2])        # model chỉ thấy câu thêm / bớt
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM craft_lessons").fetchone()[0], 0)

    def test_minor_edit_and_missing_page(self):
        calls = []
        yt_craft.check_page(self.con, self.PAGE, get=lambda u: page(YPP_TEXT), post=self.fake_post(calls))
        res = yt_craft.check_page(self.con, self.PAGE, get=lambda u: page(YPP_TEXT.replace("2027.", "2027 .")),
                                  post=self.fake_post(calls))
        self.assertEqual(res["status"], "minor")
        self.assertEqual(len(calls), 1)
        gone = yt_craft.check_page(self.con, {"name": "x", "url": "u2"}, post=self.fake_post(calls),
                                   get=lambda u: page("Sorry " * 80, "Sorry, this page can't be found. - YouTube Help"))
        self.assertEqual(gone["status"], "failed")

    def test_change_without_policy_words_is_not_urgent(self):
        calls = []
        yt_craft.check_page(self.con, self.PAGE, get=lambda u: page(YPP_TEXT), post=self.fake_post(calls))
        new_text = YPP_TEXT + " You can now find this setting in the new left menu of YouTube Studio on desktop."
        res = yt_craft.check_page(self.con, self.PAGE, get=lambda u: page(new_text),
                                  post=self.fake_post(calls, lessons=[]))
        self.assertFalse(res["urgent"])          # model chấm "cao" nhưng câu đổi không nói chuyện kiếm tiền / chính sách


# ------------------------------------------------------------------ bảng đồng thuận
class BoardTest(Case):
    def test_independent_sources_and_weights(self):
        for _ in range(5):                                 # một kênh nói 5 lần vẫn là MỘT nguồn
            self.add_lesson("vidIQ", ["giay_dau"])
        b = yt_craft.board(self.con, NOW)["giay_dau"]
        self.assertEqual((b["status"], b["for"]), ("chua_du", ["vidIQ"]))
        self.add_lesson("Think Media", ["giay_dau"], evidence="so_lieu")
        self.add_lesson("Creator Insider", ["giay_dau"], evidence="chinh_thuc", layer="chinh_thuc")
        b = yt_craft.board(self.con, NOW)["giay_dau"]
        self.assertEqual(b["status"], "dong_thuan")
        self.assertTrue(b["official"] and b["use"])
        self.assertEqual(b["for"][0], "Creator Insider")
        self.assertAlmostEqual(b["support"], round((3.0 + 2.0 + 1.0) * 0.8, 1))   # video: 0,8

    def test_unverified_long_only_and_old_sources(self):
        self.add_lesson("Blog A", ["giay_dau"], evidence="so_lieu", verified=0)       # câu trích không có trong bài
        self.add_lesson("Blog B", ["giay_dau"], evidence="so_lieu", shorts=0)         # chỉ nói về video dài
        self.add_lesson("Blog C", ["khong_cau_thua"], evidence="so_lieu", verified=1,
                        published="2023-01-01T00:00:00+00:00")                       # cũ: nửa trọng số
        b = yt_craft.board(self.con, NOW)
        self.assertEqual(b["giay_dau"]["support"], 0)
        self.assertEqual(b["khong_cau_thua"]["support"], 1.0)

    def test_disputed_and_contradicted(self):
        self.add_lesson("A", ["gio_dang"], evidence="so_lieu", verified=1)
        self.add_lesson("B", contradicts=["gio_dang"], evidence="so_lieu", verified=1)
        self.assertEqual(yt_craft.board(self.con, NOW)["gio_dang"]["status"], "tranh_cai")
        for s in ("C", "D"):
            self.add_lesson(s, contradicts=["hashtag_it"], evidence="so_lieu", verified=1)
        self.assertEqual(yt_craft.board(self.con, NOW)["hashtag_it"]["status"], "nguoc")

    def test_advice_only_from_consensus_and_not_against_own_data(self):
        for s, ev in (("A", "so_lieu"), ("B", "so_lieu")):
            self.add_lesson(s, ["giay_dau", "tieu_de_shorts", "gio_dang"], evidence=ev, verified=1)
        own = {"tieu_de_shorts": ("kênh mình: 40% lượt xem từ tìm kiếm", "nguoc")}
        data = {"board": yt_craft.board(self.con, NOW, own)}
        w, p, m = yt_craft.writer_block(data), yt_craft.producer_block(data), yt_craft.metadata_block(data)
        self.assertIn(yt_craft.CLAIMS["giay_dau"]["advice"]["writer"], w)
        self.assertIn(yt_craft.CLAIMS["giay_dau"]["advice"]["producer"], p)
        self.assertEqual(m, "")                      # số kênh mình nói ngược -> không thành lời dặn
        self.assertNotIn("giờ đăng", (w + p + m).lower())        # điều chiến lược: chỉ báo Du
        self.assertIn("luật kiểm chứng số liệu", w)

    def test_writer_lessons_carry_the_craft_block(self):
        for s in ("A", "B"):
            self.add_lesson(s, ["khong_theo_mau"], evidence="so_lieu", verified=1)
        learned.save_learned({"craft": {"board": yt_craft.board(self.con, NOW)}})
        text = learning.writer_lessons(self.con, {"source_name": "World Bank Open Data"}, CFG)
        self.assertIn("KINH NGHIỆM NGHỀ YOUTUBE", text)
        self.assertIn("khung câu của video trước", text)

    def test_own_evidence_from_measured_numbers(self):
        for k, (views, engaged) in enumerate([(1200, 400), (1250, 500), (1180, 300), (1300, 420), (5000, 2600)], 1):
            self.con.execute("INSERT INTO scripts (id, idea_id, status) VALUES (?, 1, 'verified')", (k,))
            self.con.execute("INSERT INTO videos (id, script_id, file, status) VALUES (?,?,'f','published')", (k, k))
            db.save_video_stats(self.con, k, "analytics", {"views": views, "engaged_views": engaged})
        learned.save_learned({"platform": {"latest": {"traffic": [{"source": "SHORTS", "views": 2534, "pct": 98.3},
                                                                  {"source": "YT_SEARCH", "views": 18, "pct": 0.7}]}}})
        own = yt_craft.own_evidence(self.con)
        self.assertIn("trung vị 33%", own["giay_dau"][0])
        self.assertEqual(own["thu_nhom_nho"][1], "ung_ho")             # 4/5 video dừng quanh ~1.250 lượt
        self.assertEqual(own["tieu_de_shorts"][1], "ung_ho")
        self.assertIn("98,3%", own["tieu_de_shorts"][0])


# ------------------------------------------------------------------ chọn nguồn + một lượt Chủ nhật
CRAFT_CFG = {**CFG, "yt_craft": {
    "official_pages": [OfficialPageTest.PAGE],
    "official_channels": [{"name": "Creator Insider", "id": "UCofficial"}],
    "practice_channels": [{"name": "vidIQ", "id": "UCvidiq"}, {"name": "Film Booth", "id": "UCfilm"}],
    "practice_feeds": [{"name": "Tubefilter", "url": "https://tube.example/feed"}],
    "practice_queries": [{"q": "kinh nghiệm làm youtube shorts", "lang": "vi", "region": "VN"}],
    "watch_per_week": 4, "read_per_week": 2}}


def fake_get(url):
    if "UCofficial" in url:
        return yt_feed([("off00000001", "Shorts recommendations explained", "2026-11-20T00:00:00+00:00", 9000),
                        ("off00000002", "Live shopping update", "2026-11-21T00:00:00+00:00", 9000)])
    if "UCvidiq" in url:
        return yt_feed([("vid00000001", "YouTube Shorts algorithm in 2026", "2026-11-10T00:00:00+00:00", 90000),
                        ("vid00000002", "How to grow a new channel", "2026-11-12T00:00:00+00:00", 50000),
                        ("vid00000003", "My camera gear for YouTube", "2026-11-12T00:00:00+00:00", 99000)])
    if "UCfilm" in url:
        return yt_feed([("film0000001", "Thumbnail hacks YouTubers use", "2023-06-14T00:00:00+00:00", 219806)])
    if "tube.example/feed" in url:
        return rss([("YouTube Shorts views now count every play", "https://tube.example/a1", "creators"),
                    ("Netflix earnings", "https://tube.example/a2", "tv")])
    if "tube.example/a1" in url:
        return page("YouTube says Shorts views now count every time a Short starts to play or replay. " * 6,
                    "Tubefilter")
    if "support.google.com" in url:
        return page(YPP_TEXT)
    raise AssertionError(url)


def fake_search(c, now):
    return [{"id": "yt:loc00000001", "video_id": "loc00000001", "layer": "thuc_chien", "kind": "video",
             "source": "Làm Youtube", "title": "YouTube không đề xuất video của bạn – Sai ở chỗ này",
             "link": "https://www.youtube.com/watch?v=loc00000001", "published": "2026-10-01T00:00:00Z",
             "views": 1000, "local": True},
            {"id": "yt:loc00000002", "video_id": "loc00000002", "layer": "thuc_chien", "kind": "video",
             "source": "H2Dev", "title": "Share Key REUP bật kiếm tiền", "link": "x", "published": "", "views": 999,
             "local": True}]


class WeeklyRunTest(Case):
    def post(self, url, headers=None, json=None, timeout=None):
        parts = json["contents"][0]["parts"]
        text = parts[-1]["text"]
        if "BÀI HỌC:\n" in text:                  # lượt gắn: mọi bài học ủng hộ "giây đầu", mã bịa bị bỏ
            self.mapped.append(text)
            n = text.split("BÀI HỌC:\n", 1)[1].count("\n") + 1
            return Resp({"map": [{"i": k, "supports": ["giay_dau", "ma_bia"]} for k in range(1, n + 1)]})
        video = next((p["file_data"]["file_uri"] for p in parts if "file_data" in p), None)
        self.watched.append(video or text[:80])
        self.assertNotIn("DANH SÁCH ĐIỀU CẦN KIỂM", text)      # lượt trích không thấy danh sách (không chép, không gắn)
        return Resp({"lessons": [lesson("mo_dau", "Hai giây đầu quyết định Shorts có được đẩy tiếp hay không.",
                                        "the first two seconds decide", "so_lieu")]})

    def setUp(self):
        super().setUp()
        self.watched, self.mapped = [], []

    def test_mapping_pass_and_remap_when_claims_change(self):
        yt_craft.update(self.con, CRAFT_CFG, NOW, get=fake_get, post=self.post, search=fake_search)
        rows = self.con.execute("SELECT supports, mapped FROM craft_lessons").fetchall()
        self.assertTrue(rows and all(r["mapped"] == 1 and json.loads(r["supports"]) == ["giay_dau"] for r in rows))
        self.assertEqual(len(self.mapped), 1)                  # một lượt gọi cho cả mẻ bài học
        # tuần sau, danh sách điều cần kiểm không đổi: không gắn lại
        yt_craft.update(self.con, CRAFT_CFG, NOW + timedelta(days=7), get=fake_get, post=self.post)
        self.assertEqual(len(self.mapped), 1)
        # thêm một điều cần kiểm -> mọi bài học cũ được gắn lại, không phải đọc lại nguồn
        extra = {"topic": "giu_chan", "shorts": True, "stages": ("strategy",), "text": "Điều mới để thử."}
        with mock.patch.dict(yt_craft.CLAIMS, {"dieu_moi": extra}):
            yt_craft.update(self.con, CRAFT_CFG, NOW + timedelta(days=14), get=fake_get, post=self.post)
        self.assertEqual(len(self.mapped), 2)
        self.assertIn("dieu_moi: Điều mới để thử.", self.mapped[-1])

    def test_mapping_survives_wrong_shapes(self):
        """Chạy thật 29/11: model trả "supports": true -> cả agent sập. Sai khuôn thì bài học coi như không gắn mã."""
        def post(url, headers=None, json=None, timeout=None):
            text = json["contents"][0]["parts"][-1]["text"]
            if "BÀI HỌC:\n" in text:
                return Resp({"map": [{"i": 1, "supports": True, "contradicts": "giay_dau", "useful": True},
                                     {"i": 2, "supports": None, "contradicts": {"x": 1}}, "rác"]})
            return self.post(url, headers, json, timeout)
        yt_craft.update(self.con, CRAFT_CFG, NOW, get=fake_get, post=post, search=fake_search)
        rows = self.con.execute("SELECT supports, contradicts, mapped FROM craft_lessons ORDER BY id").fetchall()
        self.assertTrue(rows and all(r["mapped"] == 1 for r in rows))
        self.assertEqual((json.loads(rows[0]["supports"]), json.loads(rows[0]["contradicts"])), ([], ["giay_dau"]))
        self.assertEqual(yt_craft._codes(["giay_dau", "giay_dau", "ma_bia", 3]), ["giay_dau"])

    def test_one_sunday(self):
        self.watched = []
        lines = yt_craft.update(self.con, CRAFT_CFG, NOW, get=fake_get, post=self.post, search=fake_search,
                                send=self.sent.append)
        videos = [w for w in self.watched if w and w.startswith("https://www.youtube.com")]
        # chính thức trước (video livestream bị lọc), rồi video cùng thị trường (video reup bị lọc), rồi kênh dạy làm
        # YouTube — mỗi kênh một video trước; video đồ nghề máy quay bị lọc; video > 18 tháng bị bỏ
        self.assertEqual(videos, ["https://www.youtube.com/watch?v=off00000001",
                                  "https://www.youtube.com/watch?v=loc00000001",
                                  "https://www.youtube.com/watch?v=vid00000001",
                                  "https://www.youtube.com/watch?v=vid00000002"])
        sources = {r["source"] for r in self.con.execute("SELECT source FROM craft_sources")}
        self.assertEqual(sources, {"YouTube Help", "Creator Insider", "Làm Youtube", "vidIQ", "Tubefilter"})
        data = learned.load_learned()["craft"]
        self.assertEqual(data["board"]["giay_dau"]["status"], "dong_thuan")     # 4 nguồn video, có YouTube
        self.assertIn("📚 Học nghề YouTube (tuần này xem 4 video, đọc 1 bài, soát 1 trang", lines[1])
        self.assertTrue(any("Đồng thuận" in x for x in lines))
        self.assertEqual(self.sent, [])                    # trang chính thức đọc lần đầu: không có gì để báo khẩn
        # tuần sau: không đọc lại nguồn đã đọc, không tìm lại (28 ngày)
        self.watched = []
        with mock.patch.object(yt_craft, "search_practice", side_effect=AssertionError("tìm lại quá sớm")):
            yt_craft.update(self.con, CRAFT_CFG, NOW + timedelta(days=7), get=fake_get, post=self.post)
        self.assertEqual([w for w in self.watched if w and w.startswith("https://")], [])

    def test_broken_video_retried_once_then_dropped(self):
        item = yt_craft.link_item("https://www.youtube.com/watch?v=private0001")
        bad = lambda url, **kw: Resp({}, status=403)                            # video riêng tư / bị chặn
        self.assertIsNone(yt_craft.read_item(self.con, item, post=bad))
        self.assertEqual(yt_craft._seen(self.con, [item["id"]]), set())          # tuần sau thử lại
        self.assertIsNone(yt_craft.read_item(self.con, item, post=bad))
        self.assertEqual(yt_craft._seen(self.con, [item["id"]]), {item["id"]})   # hai lần lỗi: thôi

    def test_stops_when_gemini_is_down(self):
        calls = []
        down = lambda url, **kw: calls.append(1) or Resp({}, status=400)
        yt_craft.update(self.con, {**CRAFT_CFG, "yt_craft": {**CRAFT_CFG["yt_craft"], "official_pages": []}}, NOW,
                        get=fake_get, post=down, search=fake_search)
        self.assertEqual(len(calls), 3 * 2)                # 3 nguồn × (lần đầu + thử lại) rồi dừng

    def test_search_by_relevance_without_news_or_other_platforms(self):
        seen = []

        def get_json(**p):
            seen.append(p)
            return {"items": [
                {"id": {"videoId": "a" * 11}, "snippet": {"channelTitle": "VTC NEWS", "title": "Làng Youtube triệu đô"}},
                {"id": {"videoId": "b" * 11}, "snippet": {"channelTitle": "Truyền Hữu",
                                                          "title": "Hướng Dẫn Bật Kiếm Tiền Trang Cá Nhân Facebook"}},
                {"id": {"videoId": "c" * 11}, "snippet": {"channelTitle": "Làm Youtube",
                                                          "title": "YouTube không đề xuất video của bạn"}}]}
        out = yt_craft.search_practice(CRAFT_CFG["yt_craft"], NOW, get_json=get_json)
        self.assertEqual([o["source"] for o in out], ["Làm Youtube"])
        self.assertEqual((seen[0]["order"], seen[0]["regionCode"]), ("relevance", "VN"))

    def test_useless_lessons_hidden_from_report(self):
        def post(url, headers=None, json=None, timeout=None):
            text = json["contents"][0]["parts"][-1]["text"]
            if "BÀI HỌC:\n" in text:
                return Resp({"map": [{"i": 1, "useful": False}, {"i": 2, "useful": True}]})
            return Resp({"lessons": [lesson("kiem_tien", "Nhiều người vẫn sẵn sàng mua vé sự kiện trực tiếp giá cao."),
                                     lesson("mo_dau", "Ba giây đầu của Shorts phải cho người xem lý do ở lại.")]})
        yt_craft.read_item(self.con, yt_craft.link_item("https://youtu.be/abcdefghijk"), post=post)
        yt_craft.map_lessons(self.con, post)
        self.assertEqual([g["claim"] for g in yt_craft.new_lessons(self.con)],
                         ["Ba giây đầu của Shorts phải cho người xem lý do ở lại."])

    def test_search_respects_shared_quota(self):
        from src.publish import yt_quota
        yt_quota.spend("upload", 4, now=NOW)                     # hôm nay đã tải 4 video = 6.400 đơn vị
        called = []
        out = yt_craft.search_practice(CRAFT_CFG["yt_craft"], NOW, get_json=lambda **p: called.append(p) or {})
        self.assertEqual((out, called), ([], []))

    def test_du_link_is_read_now_and_leaves_the_queue(self):
        self.watched = []
        yt_craft.queue_link("xem cái này https://youtu.be/abcdefghijk nhé")
        msgs = yt_craft.process_queue(self.con, send=self.sent.append, post=self.post)
        self.assertEqual(self.watched, ["https://www.youtube.com/watch?v=abcdefghijk"])
        self.assertIn("1 điều áp dụng được", msgs[0])
        self.assertEqual(yt_craft._data().get("queue"), [])
        with self.assertRaises(ValueError):
            yt_craft.queue_link("không có link")

    def test_balance_shares_the_watch_slots(self):
        def v(i, layer="thuc_chien", **kw):
            return {"id": f"yt:{i}", "layer": layer, "source": kw.pop("source", f"s{i}"), "title": str(i),
                    "views": kw.pop("views", 0), "published": kw.pop("published", ""), **kw}
        vids = [v(1, "chinh_thuc", published="2026-11-01"), v(2, "chinh_thuc", published="2026-11-20"),
                v(3, "chinh_thuc", published="2026-11-25"), v(4, local=True), v(5, local=True), v(6, local=True),
                v(7, source="vidIQ", views=900), v(8, source="vidIQ", views=800), v(9, source="Think", views=10),
                v(10, from_du=True)]
        got = [x["id"] for x in yt_craft.balance(vids, 6)]
        self.assertEqual(got, ["yt:10", "yt:3", "yt:2", "yt:4", "yt:5", "yt:7"])
        got = [x["id"] for x in yt_craft.balance(vids, 8)]
        self.assertEqual(got[-2:], ["yt:9", "yt:8"])        # kênh khác trước, video thứ hai của vidIQ sau


# ------------------------------------------------------------------ Telegram
class TelegramTest(Case):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"TELEGRAM_CHAT_ID": OWNER}); env.start(); self.addCleanup(env.stop)
        p = mock.patch.object(tg, "send_message", side_effect=lambda t, **k: self.sent.append(t) or 1)
        p.start(); self.addCleanup(p.stop)

    def test_split_long_report(self):
        report = "\n".join(["📊 Báo cáo tuần"] + [f"dòng {k} " + "x" * 90 for k in range(60)]
                           + ["", "🧠 Tự học:"] + [f"học {k}" for k in range(30)])
        parts = tg.split_text(report, 1000)
        self.assertTrue(all(len(p) <= 1000 for p in parts))
        self.assertEqual("\n".join(parts).replace("\n\n", "\n"), report.replace("\n\n", "\n"))
        self.assertTrue(tg.send_long(report))
        self.assertGreater(len(self.sent), 1)                # trước 29/11: một tin, phần cuối bị cắt mất

    def test_commands(self):
        self.assertTrue(review._handle_craft(self.con, "/hocnghe"))
        self.assertIn("chưa học gì", self.sent[-1])
        self.assertTrue(review._handle_craft(self.con, "/Học nghề"))
        self.assertFalse(review._handle_craft(self.con, "/hoc không dùng từ chúng ta"))     # vẫn là lệnh dạy luật
        with mock.patch.object(yt_craft, "process_queue") as proc:
            self.assertTrue(review._handle_craft(self.con, "/hocnghe them https://youtu.be/abcdefghijk",
                                                 background=False))
        proc.assert_called_once()
        self.assertEqual(yt_craft._data()["queue"], ["https://youtu.be/abcdefghijk"])
        self.assertIn("Đã nhận", self.sent[-1])


# ------------------------------------------------------------------ kênh đang lên
RISING_CFG = {**CFG, "rising": {"region": "VN", "categories": [28], "queries": [{"q": "so sánh các nước", "lang": "vi"}],
                                "min_subs": 1000, "top": 3, "watch_per_week": 2}}


def short(vid, title, secs, views, ch="UCnew", name="Kênh Mới", pub="2026-11-20T00:00:00Z"):
    return {"id": vid, "snippet": {"title": title, "channelId": ch, "channelTitle": name, "publishedAt": pub},
            "statistics": {"viewCount": str(views)}, "contentDetails": {"duration": f"PT{secs}S"}}


class RisingTest(Case):
    def fake_get(self, endpoint, **p):
        self.calls.append((endpoint, p.get("chart") or p.get("q") or p.get("id", "")[:20]))
        if endpoint == "videos" and p.get("chart") == "mostPopular":
            return {"items": [short("t1", "Việt Nam đứng thứ mấy về dân số?", 40, 500_000),
                              short("t2", "Bài giảng dài", 1800, 900_000, ch="UClong", name="Dài"),
                              # chạy thật 29/11: video lan truyền lạc thị trường / lạc ngách lọt vào bảng
                              short("t3", "Não funcionou o ranking do mundo", 15, 9_000_000, ch="UCpt", name="PT"),
                              short("t4", "Samsung Galaxy S27 Ultra #noads", 10, 24_000_000, ch="UCphone", name="M")]}
        if endpoint == "search":
            return {"items": [{"id": {"videoId": "s1"}}]}
        if endpoint == "videos":
            return {"items": [short("s1", "So sánh GDP các nước", 28, 2_000_000, ch="UCold", name="Kênh Cũ",
                                    pub="2026-11-01T00:00:00Z")]}
        if endpoint == "channels":
            return {"items": [
                {"id": "UCnew", "snippet": {"title": "Kênh Mới", "publishedAt": "2026-05-29T00:00:00Z"},
                 "statistics": {"subscriberCount": "60000", "viewCount": "9000000", "videoCount": "120"},
                 "contentDetails": {"relatedPlaylists": {"uploads": "UUnew"}}},
                {"id": "UCold", "snippet": {"title": "Kênh Cũ", "publishedAt": "2015-01-01T00:00:00Z"},
                 "statistics": {"subscriberCount": str(self.old_subs), "viewCount": "1", "videoCount": "900"},
                 "contentDetails": {"relatedPlaylists": {"uploads": "UUold"}}}]}
        if endpoint == "playlistItems":
            return {"items": [{"contentDetails": {"videoId": f"n{k}"}} for k in range(8)]}
        raise AssertionError(endpoint)

    def setUp(self):
        super().setUp()
        self.calls, self.old_subs = [], 200_000
        # quét kênh: 7 Shorts thường ~45 giây, 1 Short đột biến 22 giây có số trong tiêu đề
        items = [short(f"n{k}", "Dân số các nước châu Á", 45, 10_000, pub=f"2026-11-{10 + k}T00:00:00Z")
                 for k in range(7)]
        items.append(short("n7", "Top 10 nước giàu nhất 2026", 22, 400_000, pub="2026-11-18T00:00:00Z"))
        self.scan_items = items
        orig = self.fake_get

        def get(endpoint, **p):
            if endpoint == "videos" and p.get("id", "").startswith("n0"):
                self.calls.append(("videos", "scan"))
                return {"items": self.scan_items}
            return orig(endpoint, **p)
        self.get = get

    def watch_post(self, url, headers=None, json=None, timeout=None):
        return mock.Mock(raise_for_status=lambda: None, json=lambda: {"candidates": [{"content": {"parts": [{
            "text": '{"first_line": "Top 10", "hook_type": "thu_hang", "first_second": "bản đồ thế giới", "cuts": 13,'
                    ' "on_screen_text": true, "ending": "keu_goi", "topic": "nước giàu"}'}]}}]})

    def test_first_week_then_real_growth(self):
        lines = rising.update(self.con, RISING_CFG, NOW, get=self.get, post=self.watch_post)
        data = learned.load_learned()["rising"]
        # tuần đầu: chỉ kênh mới lập (6 tháng, 60.000 người đăng ký ~ 10.000/tháng); kênh cũ chờ có lịch sử
        self.assertEqual([t["id"] for t in data["top"]], ["UCnew"])
        top = data["top"][0]
        self.assertEqual(top["basis"], "từ khi lập")
        self.assertEqual(top["best"]["id"], "n7")
        self.assertIn("ngắn hơn video thường (22 so với 45 giây)", top["why"])
        self.assertIn("tiêu đề có số 100% (video thường 0%)", top["why"])
        # video dài, video tiếng Bồ Đào Nha, video điện thoại "#noads" trong bảng xu hướng: không vào danh sách theo dõi
        self.assertEqual(set(data["panel"]), {"UCnew", "UCold"})
        self.assertEqual(data["hits"][0]["id"], "s1")                    # nhiều lượt xem / ngày nhất
        self.assertIn("mở bằng thứ hạng / kỷ lục", data["hits"][0]["watch"])
        self.assertTrue(any("Kênh đang lên ở thị trường Việt Nam" in x for x in lines))
        self.assertTrue(any("tuần đầu" in x for x in lines))
        # 14 ngày sau: kênh cũ tăng 200.000 -> 230.000 -> tăng thật trong 28 ngày, xếp trên kênh mới
        self.old_subs = 230_000
        self.calls = []
        rising.update(self.con, RISING_CFG, NOW + timedelta(days=14), get=self.get, post=self.watch_post)
        data = learned.load_learned()["rising"]
        self.assertEqual([t["id"] for t in data["top"]][0], "UCold")
        self.assertEqual((data["top"][0]["basis"], data["top"][0]["rate"]), ("28 ngày", 60_000))
        self.assertIn(("search", "so sánh các nước"), self.calls)           # đúng 14 ngày: tìm lại
        self.calls = []
        rising.update(self.con, RISING_CFG, NOW + timedelta(days=21), get=self.get, post=self.watch_post)
        self.assertNotIn("search", [c[0] for c in self.calls])               # chưa tới hạn: chỉ đọc lại lượt xem

    def test_market_facts_feed_the_board(self):
        data = {"hits": [{"seconds": s} for s in (22, 28, 35, 40)],
                "watched": {f"v{k}": {"seconds": 30, "cuts": 19} for k in range(3)},
                "top": [{"per_week": w} for w in (5, 9, 14)]}
        facts = rising.market_facts(data)
        self.assertIn("trung vị 31,5 giây (4 video)", facts["hit_seconds"])
        self.assertIn("~1,5 giây/lần", facts["hit_shot"])
        self.assertIn("trung vị 9 Shorts/tuần", facts["rising_per_week"])
        self.assertEqual(rising.market_facts({"hits": [{"seconds": 20}]}), {})


# ------------------------------------------------------------------ nền tảng khác (01/12/2026)
PLAT_CFG = {**CFG, "yt_craft": {
    "official_pages": [], "practice_channels": [], "practice_feeds": [], "practice_queries": [],
    "platforms": {
        "enabled": ["facebook", "instagram"], "watch_per_week": 1, "read_per_week": 2,
        "official_pages": {"facebook": [{"name": "Facebook Reels AI", "url": "https://meta.example/fb-reels",
                                         "source": "Meta Transparency Center", "render": "js"}],
                           "tiktok": [{"name": "TikTok đề xuất", "url": "https://tiktok.example/recommend"}]},
        "practice_feeds": [{"name": "Social Media Today", "url": "https://smt.example/feed"}],
        "practice_channels": [{"name": "SME", "id": "UCsme"}],
        "practice_queries": [{"q": "instagram reels algorithm", "lang": "en", "platform": "instagram"},
                             {"q": "tiktok algorithm", "lang": "en", "platform": "tiktok"}]}}}
META_TEXT = ("Facebook Reels AI system. The system predicts how likely you are to watch a reel, like it, share it or"
             " follow the creator. Reels with watermarks from other apps and unoriginal reposts are shown lower. ") * 4


def plat_get(url):
    if "smt.example/feed" in url:
        return rss([("Instagram Shares New Tips on Reels Reach", "https://smt.example/ig-reach", "x"),
                    ("TikTok Updates Creator Rewards Eligibility", "https://smt.example/tt", "x"),
                    ("Facebook Adds Reels Insights for Creators", "https://smt.example/fb-insights", "x"),
                    ("Meta Ads Cost Optimization Tips for Facebook", "https://smt.example/fb-ads", "x"),
                    ("LinkedIn adds new creator analytics", "https://smt.example/li", "x")])
    if "UCsme" in url:
        return yt_feed([("sme00000001", "How to Grow on Instagram With Reels in 2027", "2026-11-25T00:00:00+00:00", 5000),
                        ("sme00000002", "We Sold Nothing After Our Sale", "2026-11-26T00:00:00+00:00", 9000)])
    if "smt.example/" in url:
        return page("Instagram says sends per reach is the strongest signal for reaching new people with Reels. " * 6,
                    "Social Media Today")
    if "meta.example/fb-reels" in url:
        return page(META_TEXT, "Facebook Reels")
    raise AssertionError(url)


class PlatformTest(Case):
    def test_sources_are_split_by_platform(self):
        # ca thật 01/12: tin Social Media Today trộn mọi mạng xã hội — chỉ giữ bài về nền tảng kênh dùng, về cách làm
        self.assertEqual(yt_craft._assign({"title": "Instagram Shares New Tips on Reels Reach", "layer": "thuc_chien"},
                                          ["facebook", "instagram"]), "instagram")
        self.assertIsNone(yt_craft._assign({"title": "TikTok Updates Creator Rewards", "layer": "thuc_chien"},
                                           ["facebook", "instagram"]))
        self.assertFalse(yt_craft.relevant({"title": "Meta Ads Cost Optimization Tips for Facebook",
                                            "platform": "facebook"}))
        self.assertFalse(yt_craft.relevant({"title": "Instagram adds new fonts to Stories", "platform": "instagram"}))
        # từ khoá tìm của một nền tảng: video phải nhắc tên nền tảng (không thì có thể là video về YouTube)
        self.assertIsNone(yt_craft._assign({"title": "The algorithm explained", "layer": "thuc_chien",
                                            "platform": "instagram"}, ["instagram"]))
        self.assertEqual(yt_craft.guess_platform("https://buffer.com/resources/instagram-trial-reels/"), "instagram")
        self.assertEqual(yt_craft.guess_platform("YouTube Shorts vs TikTok"), "youtube")

    def test_gather_gives_each_platform_its_own_quota(self):
        pc = yt_craft.platforms_cfg(PLAT_CFG)
        self.assertEqual(pc["enabled"], ["facebook", "instagram"])
        search = lambda c, now: [{"id": "yt:igs00000001", "video_id": "igs00000001", "layer": "thuc_chien",
                                  "kind": "video", "source": "Later", "title": "Instagram Reels algorithm 2027",
                                  "link": "l", "published": "2026-11-01T00:00:00Z", "views": 1000,
                                  "platform": "instagram"}]
        out = yt_craft.gather_platforms(self.con, pc, {}, NOW, get=plat_get, search=search)
        self.assertEqual([a["link"] for a in out["facebook"][1]], ["https://smt.example/fb-insights"])
        self.assertEqual([a["link"] for a in out["instagram"][1]], ["https://smt.example/ig-reach"])
        self.assertEqual(len(out["instagram"][0]), 1)                       # suất 1 video / tuần / nền tảng
        self.assertEqual(out["facebook"][0], [])

    def test_render_js_pages_use_the_browser(self):
        with mock.patch.object(yt_craft, "_render", return_value=page(META_TEXT)) as r, \
                mock.patch.object(yt_craft, "_get", side_effect=AssertionError("tải thường")):
            yt_craft._fetch({"url": "u", "render": "js"})
        r.assert_called_once_with("u")
        with mock.patch.object(yt_craft, "_get", return_value=b"x") as g:
            yt_craft._fetch({"url": "u2"})
        g.assert_called_once_with("u2")

    def test_board_counts_votes_only_for_the_right_platform(self):
        # Instagram góp phiếu cho điều CHUNG của video ngắn, không cho điều riêng YouTube / TikTok
        self.add_lesson("Instagram Help", ["giay_dau", "tieu_de_shorts", "tt_mot_phut"], evidence="chinh_thuc",
                        layer="chinh_thuc", verified=1, platform="instagram")
        b = yt_craft.board(self.con, NOW)
        self.assertEqual(b["giay_dau"]["for"], ["Instagram Help"])
        self.assertEqual((b["tieu_de_shorts"]["for"], b["tt_mot_phut"]["for"]), ([], []))
        self.add_lesson("TikTok Support", ["tt_mot_phut"], evidence="chinh_thuc", layer="chinh_thuc", verified=1,
                        platform="tiktok")
        self.assertEqual(yt_craft.board(self.con, NOW)["tt_mot_phut"]["status"], "dong_thuan")

    def test_post_advice_reaches_only_its_platform(self):
        for s in ("Buffer", "Hootsuite"):
            self.add_lesson(s, ["cau_tuong_tac"], evidence="so_lieu", verified=1, platform="facebook")
        data = {"board": yt_craft.board(self.con, NOW)}
        self.assertIn("câu tương tác", yt_craft.post_block("facebook", data))
        self.assertIn("BÀI VIẾT FACEBOOK", yt_craft.post_block("facebook", data))
        self.assertEqual(yt_craft.metadata_block(data), "")                   # tiêu đề YouTube không nhận
        self.assertEqual(yt_craft.writer_block(data), "")

    def test_mapping_shows_and_accepts_only_the_platform_claims(self):
        item = {"id": "smt:1", "layer": "thuc_chien", "kind": "article", "source": "SMT", "platform": "tiktok"}
        yt_craft._store_lessons(self.con, item, [{"topic": "kiem_tien", "claim": "Creator Rewards cần video trên 1 phút.",
                                                  "quote": "", "evidence": "y_kien", "shorts": True, "verified": None,
                                                  "supports": [], "contradicts": []}])
        prompts = []

        def post(url, headers=None, json=None, timeout=None):
            prompts.append(json["contents"][0]["parts"][-1]["text"])
            return Resp({"map": [{"i": 1, "supports": ["tt_mot_phut", "tieu_de_shorts", "giay_dau"]}]})
        yt_craft.map_lessons(self.con, post)
        self.assertIn("cách làm TikTok", prompts[0])
        self.assertIn("tt_mot_phut:", prompts[0])
        self.assertNotIn("tieu_de_shorts:", prompts[0])                       # điều riêng YouTube: không đưa model
        row = self.con.execute("SELECT supports, platform FROM craft_lessons").fetchone()
        self.assertEqual((json.loads(row["supports"]), row["platform"]), (["tt_mot_phut", "giay_dau"], "tiktok"))

    def test_sunday_run_reads_platform_pages_and_reports_them(self):
        calls = []

        def post(url, headers=None, json=None, timeout=None):
            text = json["contents"][0]["parts"][-1]["text"]
            calls.append(text)
            if "BÀI HỌC:\n" in text:
                return Resp({"map": []})
            return Resp({"lessons": [lesson("phan_phoi", "Reels có watermark của ứng dụng khác bị xếp thấp hơn.",
                                            "Reels with watermarks from other apps and unoriginal reposts are shown"
                                            " lower")]})
        with mock.patch.object(rising, "market_facts", return_value={}):
            lines = yt_craft.update(self.con, PLAT_CFG, NOW, get=plat_get, post=post, send=self.sent.append,
                                    search=lambda c, now: [])
        page_row = self.con.execute("SELECT platform, status FROM craft_sources WHERE id = ?",
                                    ("https://meta.example/fb-reels",)).fetchone()
        self.assertEqual(tuple(page_row), ("facebook", "read"))
        self.assertTrue(any("CHÍNH THỨC của Meta (Facebook)" in c for c in calls))
        # trang TikTok không đọc: kênh không bật TikTok
        self.assertIsNone(self.con.execute("SELECT 1 FROM craft_sources WHERE id = ?",
                                           ("https://tiktok.example/recommend",)).fetchone())
        self.assertIn("📚 Học nghề YouTube + Facebook, Instagram", lines[1])
        self.assertTrue(any("[Facebook] Reels có watermark" in x for x in lines))

    def test_own_evidence_video_length_for_tiktok(self):
        for k, secs in enumerate((25.6, 48.0, 61.5), 1):
            self.con.execute("INSERT INTO scripts (id, idea_id, status) VALUES (?, 1, 'verified')", (k,))
            self.con.execute("INSERT INTO videos (id, script_id, file, status, qc) VALUES (?,?,'f','published',?)",
                             (k, k, json.dumps([{"name": "Độ dài", "value": f"{secs}s", "ok": True}])))
        own = yt_craft.own_evidence(self.con)
        self.assertEqual(own["tt_mot_phut"][0], "kênh mình: 1/3 video dài hơn 1 phút (dài nhất 62 giây)")


# ------------------------------------------------------------------ kinh nghiệm thực chiến trên web (01/12/2026)
class RawResp:
    def __init__(self, data, status=200):
        self.status_code, self.data = status, data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"{self.status_code} Client Error")

    def json(self):
        return self.data


GROUNDED = {"candidates": [{"content": {"parts": [{"text": "tóm tắt"}]}, "groundingMetadata": {
    "webSearchQueries": ["youtube shorts subs per 1000 views"],
    "groundingChunks": [{"web": {"uri": "https://redir/1", "title": "reddit.com"}},
                        {"web": {"uri": "https://redir/2", "title": "snsboost.kr"}},
                        {"web": {"uri": "https://redir/3", "title": "posteverywhere.ai"}},
                        {"web": {"uri": "https://redir/4", "title": "youtube.com"}},
                        {"web": {"uri": "https://redir/1", "title": "reddit.com"}}]}}]}
REAL = {"https://redir/1": "https://www.reddit.com/r/NewTubers/comments/kvbtgi/how_i_gained_20k_subs/?tl=vi",
        "https://redir/2": "https://snsboost.kr/blog/10",
        "https://redir/3": "https://posteverywhere.ai/blog/youtube-shorts-strategy?utm_source=x",
        "https://redir/4": "https://www.youtube.com/watch?v=abcdefghij1"}
WEB_CFG = {**CFG, "yt_craft": {"official_pages": [], "practice_channels": [], "practice_feeds": [],
                               "practice_queries": [], "web_read_per_week": 4, "web_watch_per_week": 1,
                               "web_queries": [{"platform": "youtube", "lang": "en", "q": "subs per 1000 views"}]}}


class WebExperienceTest(Case):
    def setUp(self):
        super().setUp()
        env = {"GEMINI_API_KEY_PAID": "PAIDKEY", "GEMINI_PAID_FILE": str(self.root / "paid.json"),
               "GEMINI_API_KEY": "FREEKEY"}
        p = mock.patch.dict(os.environ, env); p.start(); self.addCleanup(p.stop)
        self.calls = []

    def fake_get(self, url):
        if "oembed" in url:
            return json.dumps({"author_name": "Kênh Kinh Nghiệm"}).encode()
        if "reddit.com" in url:
            raise RuntimeError("403 Client Error: Blocked")
        if "posteverywhere" in url:
            return page("Post Everywhere says hooks matter for Shorts retention in the first second. " * 6, "Blog")
        raise AssertionError(url)

    def post(self, url, headers=None, json=None, timeout=None):
        tools = [list(t)[0] for t in json.get("tools") or []]
        self.calls.append((headers["x-goog-api-key"], tools))
        if "google_search" in tools:
            return RawResp(GROUNDED)
        if "url_context" in tools:
            text = json["contents"][0]["parts"][-1]["text"]
            ok = "reddit.com" in text
            return RawResp({"candidates": [{
                "content": {"parts": [{"text": "```json\n" + __import__("json").dumps({"lessons": [
                    lesson("nguoi_xem", "Kênh nhỏ được khoảng một người đăng ký cho mỗi 100 lượt xem.",
                           "About 1 sub per 100 views.", "kinh_nghiem")]}) + "\n```"}]},
                "urlContextMetadata": {"urlMetadata": [{"retrievedUrl": "x", "urlRetrievalStatus":
                                                        "URL_RETRIEVAL_STATUS_SUCCESS" if ok else
                                                        "URL_RETRIEVAL_STATUS_ERROR"}]}}]})
        if "BÀI HỌC:\n" in json["contents"][0]["parts"][-1]["text"]:
            return Resp({"map": []})
        return Resp({"lessons": [lesson("mo_dau", "Câu mở đầu quyết định người xem có ở lại không.",
                                        "hooks matter for Shorts retention in the first second", "y_kien")]})

    def test_source_names_and_clean_urls(self):
        self.assertEqual(yt_craft.source_of(REAL["https://redir/1"]), "Reddit r/NewTubers #kvbtgi")
        self.assertEqual(yt_craft.source_of("https://m.blog.naver.com/PostView.naver?blogId=abc&logNo=1"),
                         "blog.naver.com/abc")
        self.assertEqual(yt_craft.source_of("https://blog.naver.com/xyz/223"), "blog.naver.com/xyz")
        self.assertEqual(yt_craft.source_of("https://medium.com/@kim/post-1"), "medium.com/@kim")
        self.assertEqual(yt_craft.clean_url(REAL["https://redir/1"]),
                         "https://www.reddit.com/r/NewTubers/comments/kvbtgi/how_i_gained_20k_subs/")
        self.assertEqual(yt_craft.clean_url(REAL["https://redir/3"]), "https://posteverywhere.ai/blog/youtube-shorts-strategy")
        # bài trên blog.naver.com không phải bài về Naver Clip
        self.assertEqual(yt_craft.guess_platform("https://blog.naver.com/abc/1"), "youtube")
        # trang danh sách Reddit trộn bài nhiều người (chạy thật 01/12: r/NewTubers/best/) -> bỏ
        self.assertIsNone(yt_craft.web_item("https://www.reddit.com/r/NewTubers/best/", {"platform": "youtube"}))

    def test_discover_with_paid_key_skips_sellers(self):
        items = yt_craft.web_discover(WEB_CFG["yt_craft"]["web_queries"][0], post=self.post,
                                      resolve=REAL.get, get=self.fake_get)
        self.assertEqual(self.calls, [("PAIDKEY", ["google_search"])])
        by = {it["source"]: it for it in items}
        self.assertEqual(set(by), {"Reddit r/NewTubers #kvbtgi", "posteverywhere.ai", "Kênh Kinh Nghiệm"})  # bán sub: bỏ
        self.assertEqual(by["Reddit r/NewTubers #kvbtgi"]["layer"], "cong_dong")
        self.assertEqual(by["posteverywhere.ai"]["layer"], "web")
        self.assertEqual(by["Kênh Kinh Nghiệm"]["kind"], "video")
        from src import gemini_paid
        self.assertEqual(gemini_paid.used(), 1)

    def test_no_paid_key_no_search(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY_PAID": ""}):
            self.assertEqual(yt_craft.web_discover({"q": "x"}, post=self.post, resolve=REAL.get), [])
        self.assertEqual(self.calls, [])

    def test_blocked_page_is_read_by_google_with_free_key(self):
        item = yt_craft.web_item(yt_craft.clean_url(REAL["https://redir/1"]), {"platform": "youtube"})
        lessons = yt_craft.read_item(self.con, item, get=self.fake_get, post=self.post)
        self.assertEqual(self.calls, [("FREEKEY", ["url_context"])])     # đọc URL: khoá MIỄN PHÍ
        self.assertEqual(len(lessons), 1)
        row = self.con.execute("SELECT layer, verified, source FROM craft_lessons").fetchone()
        self.assertEqual(tuple(row), ("cong_dong", None, "Reddit r/NewTubers #kvbtgi"))   # không soát được -> như video
        # Google cũng không đọc được -> thất bại, tuần sau thử lại
        other = yt_craft.web_item("https://posteverywhere.ai/x", {"platform": "youtube"})
        with mock.patch.object(yt_craft, "_get", side_effect=RuntimeError("403")):
            self.assertIsNone(yt_craft.read_item(self.con, other, post=self.post))

    def test_marketing_pages_weigh_half(self):
        self.add_lesson("posteverywhere.ai", ["giay_dau"], evidence="so_lieu", verified=1)
        self.con.execute("UPDATE craft_lessons SET layer = 'web'")
        self.add_lesson("Reddit r/NewTubers #a", ["giay_dau"], evidence="so_lieu", verified=1, layer="cong_dong")
        b = yt_craft.board(self.con, NOW)["giay_dau"]
        self.assertEqual(b["support"], 1.0 + 2.0)

    def test_deep_research_report_becomes_its_sources(self):
        doc = "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit?usp=sharing"
        text = ("Báo cáo...\nNguồn trích dẫn\n1. How I grew, https://www.reddit.com/r/NewTubers/comments/aa11/x/ (truy cập)"
                "\n2. https://blog.naver.com/kimdata/2231 .\n3. https://docs.google.com/document/d/zzz\n"
                "4. https://www.reddit.com/r/NewTubers/comments/aa11/x/").encode()
        data = {"queue": [doc, "https://example.com/a"]}
        msgs = yt_craft.expand_reports(data, get=lambda u: text if "export?format=txt" in u else b"")
        self.assertEqual(data["queue"], ["https://www.reddit.com/r/NewTubers/comments/aa11/x/",
                                         "https://blog.naver.com/kimdata/2231", "https://example.com/a"])
        self.assertIn("lấy 2 nguồn", msgs[0])
        data = {"queue": [doc]}
        msgs = yt_craft.expand_reports(data, get=lambda u: (_ for _ in ()).throw(RuntimeError("401")))
        self.assertEqual(data["queue"], [])
        self.assertIn("Bất kỳ ai có đường liên kết", msgs[0])
        self.assertIn("Deep Research", yt_craft.deep_research_prompts())

    def test_sunday_run_reads_web_sources(self):
        with mock.patch.object(rising, "market_facts", return_value={}):
            lines = yt_craft.update(self.con, WEB_CFG, NOW, get=self.fake_get, post=self.post,
                                    search=lambda c, now: [], resolve=REAL.get)
        rows = {r["source"]: r["layer"] for r in self.con.execute("SELECT source, layer FROM craft_sources")}
        self.assertEqual(rows.get("Reddit r/NewTubers #kvbtgi"), "cong_dong")
        self.assertEqual(rows.get("posteverywhere.ai"), "web")
        self.assertTrue(any("🔎 Tìm trên web" in x for x in lines), lines)
        # tuần sau: chưa tới hạn tìm lại, nguồn đã đọc không đọc lại
        self.calls = []
        with mock.patch.object(rising, "market_facts", return_value={}):
            yt_craft.update(self.con, WEB_CFG, NOW + timedelta(days=3), get=self.fake_get, post=self.post,
                            search=lambda c, now: [], resolve=REAL.get)
        self.assertNotIn(("PAIDKEY", ["google_search"]), self.calls)

    def test_subs_rate_is_put_next_to_practitioners_numbers(self):
        for k, (views, subs) in enumerate([(1200, 1), (1500, 0), (900, 0), (1300, 1)], 1):
            self.con.execute("INSERT INTO scripts (id, idea_id, status) VALUES (?, 1, 'verified')", (k,))
            self.con.execute("INSERT INTO videos (id, script_id, file, status) VALUES (?,?,'f','published')", (k, k))
            db.save_video_stats(self.con, k, "analytics", {"views": views, "subs_gained": subs})
        self.assertEqual(yt_craft.subs_rate(self.con), (0.41, 4))
        self.assertIn("0,41 người đăng ký / 1.000 lượt xem", yt_craft.own_evidence(self.con)["chuyen_doi_sub"][0])



class PublicUrlTest(unittest.TestCase):
    def test_internal_addresses_are_never_fetched(self):
        # 03/12/2026: link Du gửi / báo cáo Deep Research được đọc bằng Chromium --no-sandbox trên VM
        for url in ("http://169.254.169.254/opc/v2/instance/", "http://127.0.0.1:8765/", "http://10.0.0.5/x",
                    "http://192.168.1.1/", "file:///etc/passwd", "ftp://203.0.113.9/"):
            with self.assertRaises(ValueError, msg=url):
                yt_craft.public_url(url)
        self.assertEqual(yt_craft.public_url("https://8.8.8.8/x"), "https://8.8.8.8/x")


if __name__ == "__main__":
    unittest.main()
