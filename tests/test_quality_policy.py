"""Nâng chất lượng video + tuân thủ chính sách (01/12/2026):
- kho bảng số không cạn: chỉ số CHƯA dùng đi trước, chủ đề tuần không ghim chỉ số đã dùng, ý tưởng cũ chưa thành video
  được làm lại (ca thật 27-30/11: cả tuần 0 ý tưởng số liệu -> chỉ còn video bài báo toàn chữ);
- cảnh ĐỊNH VỊ cho video bài báo (bản đồ, vẫn luôn có Hoàng Sa / Trường Sa | Dokdo);
- bậc số tiếng Hàn ("1.3 십억 km" -> "13억 km");
- cổng lời khuyên (sức khoẻ / tài chính);
- nhạc YouTube Audio Library chỉ trên YouTube."""
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from src import claims, lang, learning
from src.render import geo, web
from src.sources import datatable, worldbank

IND = [{"code": c} for c in ("A", "B", "C", "D")]


class RotationTest(unittest.TestCase):
    def test_unused_first_then_oldest_used(self):
        used = {"A": "2026-10-20", "B": "2026-09-29", "C": "2026-11-25"}
        got = worldbank.todays_indicators(IND, 2, date(2026, 12, 1), used=used)
        self.assertEqual(got[0]["code"], "D")                   # chưa dùng
        self.assertEqual(got[1]["code"], "B")                   # dùng lâu nhất
        # C dùng 6 ngày trước: gọi lại chỉ ra đúng địa chỉ cũ (trùng) -> không gọi (03/12/2026)
        self.assertEqual([i["code"] for i in worldbank.todays_indicators(IND, 4, date(2026, 12, 1), used=used)],
                         ["D", "B", "A"])

    def test_used_priority_does_not_take_the_slot(self):
        # ca thật 29-30/11: chủ đề tuần ghim cùng chỉ số đã có trong kho mỗi ngày -> 0 ý tưởng mới
        got = worldbank.todays_indicators(IND, 1, date(2026, 12, 1), priority=["B"], used={"B": "2026-11-29"})
        self.assertNotEqual(got[0]["code"], "B")
        got = worldbank.todays_indicators(IND, 1, date(2026, 12, 1), priority=["C"], used={"B": "2026-11-29"})
        self.assertEqual(got[0]["code"], "C")                   # ưu tiên CHƯA dùng vẫn đi trước

    def test_without_used_rotation_is_unchanged(self):
        self.assertEqual(worldbank.todays_indicators(IND, 2, date(2026, 12, 1)),
                         worldbank.todays_indicators(IND, 2, date(2026, 12, 1), used={}))

    def test_url_keys(self):
        self.assertEqual(datatable.url_key("https://data.worldbank.org/indicator/SP.DYN.TFRT.IN?locations=VN-KR&end=2024"),
                         ("wb", "SP.DYN.TFRT.IN"))
        self.assertEqual(datatable.url_key(
            "https://data.worldbank.org/indicator/NY.GDP.PCAP.CD?locations=VN-KR-JP-CN&end=2024"),
            ("wb_race", "NY.GDP.PCAP.CD"))
        self.assertEqual(datatable.url_key("https://data.worldbank.org/indicator/SP.DYN.LE00.IN?view=map&year=2024"),
                         ("wb_world", "SP.DYN.LE00.IN"))
        self.assertEqual(datatable.url_key("https://ourworldindata.org/grapher/median-age?tab=map&time=2023#cu12"),
                         ("owid", "median-age"))
        self.assertEqual(datatable.url_key(
            "https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1B8000F#nam-2025"), ("kosis", "DT_1B8000F"))
        self.assertIsNone(datatable.url_key("https://www.sciencedaily.com/releases/2026/11/x.htm"))


def _db():
    from src import db
    with mock.patch.object(db, "DB_PATH", Path(tempfile.mkdtemp()) / "t.db"):
        return db.connect()


class ReviveTest(unittest.TestCase):
    URL = "https://ourworldindata.org/grapher/median-age?tab=map&time=2023"

    def _idea(self, con, created, made=False):
        cur = con.execute("INSERT INTO ideas (title, title_norm, source_name, source_url, status, created_at)"
                          " VALUES ('x', 'x', ?, ?, 'rejected', ?)", (datatable.OWID_SOURCE, self.URL, created))
        if made:
            sid = con.execute("INSERT INTO scripts (idea_id, status) VALUES (?, 'verified')", (cur.lastrowid,)).lastrowid
            con.execute("INSERT INTO videos (script_id, file) VALUES (?, 'f.mp4')", (sid,))
        con.commit()

    def _insert(self, con):
        from src import db
        return db.insert_raw_ideas(con, [{"title": "Bản đồ thế giới: tuổi trung vị", "summary": "s",
                                          "url": self.URL, "source": datatable.OWID_SOURCE}])

    def test_old_idea_never_made_comes_back(self):
        con = _db()
        self._idea(con, (datetime.now(timezone.utc) - timedelta(days=40)).isoformat())
        self.assertEqual(self._insert(con), 1)
        self.assertEqual(con.execute("SELECT count(*) FROM ideas").fetchone()[0], 2)
        self.assertEqual(con.execute("SELECT count(*) FROM ideas WHERE source_url = ?", (self.URL,)).fetchone()[0], 1)

    def test_recent_or_made_idea_stays_deduplicated(self):
        con = _db()
        self._idea(con, (datetime.now(timezone.utc) - timedelta(days=5)).isoformat())
        self.assertEqual(self._insert(con), 0)
        con = _db()
        self._idea(con, (datetime.now(timezone.utc) - timedelta(days=60)).isoformat(), made=True)
        self.assertEqual(self._insert(con), 0)                  # đã thành video: không làm lại cùng số liệu

    def test_used_keys_counts_recent_and_made(self):
        con = _db()
        self._idea(con, (datetime.now(timezone.utc) - timedelta(days=40)).isoformat())
        self.assertEqual(datatable.used_keys(con), {})          # cũ, chưa thành video: coi như chưa dùng
        con = _db()
        self._idea(con, (datetime.now(timezone.utc) - timedelta(days=2)).isoformat())
        self.assertIn("median-age", datatable.used_keys(con)["owid"])


class KoreanUnitsTest(unittest.TestCase):
    def test_rebase(self):
        with lang.using("ko"):
            self.assertEqual(lang.ko_rebase(1.3, "십억 km"), (13.0, "억 km"))
            v, u = lang.ko_rebase(2.5, "백만 명")
            self.assertEqual((round(v), u), (250, "만 명"))
            self.assertEqual(lang.ko_rebase(5.0, "백만 톤"), (5.0, "백만 톤"))   # cách viết thống kê thường gặp
            self.assertEqual(lang.ko_rebase(3.0, "%"), (3.0, "%"))
        self.assertEqual(lang.ko_rebase(1.3, "십억 km"), (1.3, "십억 km"))     # kênh Việt: không đụng

    def test_produce_rebases_big_number(self):
        from src import produce
        with lang.using("ko"):
            sc = produce._check_scene(0, {"template": "big_number", "voice": "13억 km",
                                          "params": {"title": "거리", "value": 1.3, "suffix": "십억 km"}})
        self.assertEqual(sc["params"]["suffix"], "억 km")
        self.assertAlmostEqual(sc["params"]["value"], 13.0)
        self.assertEqual(int(sc["params"].get("decimals") or 0), 0)


class AdviceTest(unittest.TestCase):
    def test_vietnamese(self):
        bad = ["Bạn nên ngủ trước 11 giờ.", "Hãy giảm đường trong bữa ăn.", "Đừng uống quá 3 cốc cà phê mỗi ngày.",
               "Mọi người nên đầu tư vào vàng."]
        ok = ["Hãy cùng xem bản đồ.", "Hãy tưởng tượng 100 người.", "Người thức khuya có nguy cơ cao hơn 70%.",
              "Tỷ lệ này cao gấp 3 lần Hàn Quốc.", "Thuốc mới giảm 60% cholesterol xấu trong thử nghiệm."]
        self.assertEqual(len(claims.advice_problems(bad)), len(bad))
        self.assertEqual(claims.advice_problems(ok), [])

    def test_korean(self):
        with lang.using("ko"):
            bad = ["커피를 하루 3잔 이하로 줄이세요.", "일찍 자는 게 좋습니다.", "매일 30분 걷기를 추천합니다."]
            ok = ["지도를 보세요.", "한국은 215개국 중 214위입니다.", "몇 위일지 생각해 보세요."]
            self.assertEqual(len(claims.advice_problems(bad)), len(bad))
            self.assertEqual(claims.advice_problems(ok), [])

    def test_learning_kind(self):
        msg = claims.advice_problems(["Bạn nên ngủ sớm."])[0]
        self.assertEqual(learning.kind_of(msg), "loi_khuyen")

    def test_blocks_script(self):
        from src import crew
        script = {"scenes": [{"voice": "Người thức khuya có nguy cơ cao hơn 70%."},
                             {"voice": "Vì vậy bạn nên ngủ trước 11 giờ."}]}
        self.assertTrue(any(p.startswith("lời khuyên") for p in crew.content_problems(script, "")))


class CountriesTest(unittest.TestCase):
    def test_vietnamese_names(self):
        self.assertEqual(geo.countries_in("Các nhà khoa học Nhật Bản và Mỹ"), ["JPN", "USA"])
        self.assertEqual(geo.countries_in("Anh ấy nói về thẩm mỹ"), [])          # đại từ, "mỹ" thường
        self.assertEqual(geo.countries_in("Ý tưởng mới"), [])
        self.assertEqual(geo.countries_in("Guinea-Bissau"), ["GNB"])

    def test_korean_names(self):
        with lang.using("ko"):
            self.assertEqual(geo.countries_in("일본의 편의점"), ["JPN"])
            self.assertEqual(geo.countries_in("한국인 연구진"), ["KOR"])
            self.assertEqual(geo.countries_in("인도적 지원"), [])


class LocatorTest(unittest.TestCase):
    def setUp(self):
        self.colors = web.brand()["colors"]

    def test_asia_locator_keeps_archipelagos_and_has_no_numbers(self):
        # Đừng xoá: bản đồ nào có Việt Nam cũng phải có Hoàng Sa, Trường Sa (kể cả cảnh định vị)
        from src.render.web_map import locator_props
        m = locator_props(["JPN"], "Robot Nhật Bản", self.colors)
        self.assertEqual(m["region"], "asia")
        self.assertEqual({l["text"] for l in m["islandLabels"]}, {"Hoàng Sa", "Trường Sa"})
        self.assertEqual([f["code"] for f in m["fills"]], ["JPN"])
        self.assertNotIn("legend", m)
        self.assertNotIn("callouts", m)
        self.assertEqual([n["text"] for n in m["names"]], [geo.display_name("JPN")])
        for n in m["names"]:
            self.assertTrue(0 < n["x"] < 1080 and 300 < n["y"] < 1400)

    def test_vietnam_locator_islands_same_color(self):
        from src.render.web_map import locator_props
        m = locator_props(["VNM"], "Việt Nam", self.colors)
        vn = next(f for f in m["fills"] if f["code"] == "VNM")
        self.assertEqual(m["islandColor"], vn["color"])

    def test_world_locator_has_inset_without_panel(self):
        from src.render.web_map import locator_props
        m = locator_props(["USA"], "Mỹ", self.colors)
        self.assertEqual(m["region"], "world")
        self.assertEqual({l["text"] for l in m["inset"]["labels"]}, {"Hoàng Sa", "Trường Sa"})
        self.assertNotIn("panel", m)
        self.assertNotIn("ranksShown", m)
        name = m["names"][0]
        self.assertLess(name["x"], 540)                           # Mỹ ở nửa trái, không rơi sang Canada/Alaska

    def test_korean_locator_has_dokdo(self):
        from src.render.web_map import locator_props
        with lang.using("ko"):
            m = locator_props(["JPN"], "일본", self.colors)
            self.assertIn("독도", {l["text"] for l in m["islandLabels"]})

    def test_article_statement_becomes_locator(self):
        spec = [{"template": "statement", "seconds": 3.0, "voice": "Một cửa hàng ở Nhật Bản dùng robot.",
                 "params": {"text": "Robot ở Nhật Bản"}},
                {"template": "big_number", "seconds": 3.0, "voice": "Mỗi ngày 1.800 chai.",
                 "params": {"title": "Chai mỗi ngày", "value": 1800, "suffix": "chai"}},
                {"template": "statement", "seconds": 3.0, "voice": "Nhật Bản thiếu lao động.",
                 "params": {"text": "Nhật Bản thiếu người"}}]
        from tests.test_web import _timed
        props = web.build_story(spec, _timed(spec), "t_loc")
        kinds = [s["kind"] for s in props["scenes"]]
        self.assertEqual(kinds, ["map", "big_number", "statement"])   # mỗi nước định vị MỘT lần

    def test_data_video_keeps_statements(self):
        from tests.test_web import _spec, _timed
        spec = _spec()
        props = web.build_story(spec, _timed(spec), "t_loc2", render_clip=lambda sc, i: Path(__file__))
        self.assertEqual(props["scenes"][1]["kind"], "statement")


class YearNumberTest(unittest.TestCase):
    def test_year_big_numbers_are_not_grouped(self):
        # ca thật video #19 kênh Việt: "Năm bắt đầu nghiên cứu 2.020", "Phủ sóng toàn quốc 2.027"
        self.assertTrue(web.is_year_number(2020, "Năm bắt đầu nghiên cứu", ""))
        self.assertTrue(web.is_year_number(2027, "Phủ sóng toàn quốc", "", "Robot sẽ phủ sóng toàn quốc vào năm 2027."))
        self.assertTrue(web.is_year_number(2024, "출생아", "", "2024년 출생아는"))
        self.assertFalse(web.is_year_number(2020, "Số chai", "chai", "xếp 2.020 chai"))
        self.assertFalse(web.is_year_number(1800, "Sản lượng mỗi ngày", "", "xếp 1.800 chai"))
        self.assertFalse(web.is_year_number(2020.5, "Năm", ""))


class MusicRightsTest(unittest.TestCase):
    def test_file_for(self):
        from src.publish import music_rights
        tmp = Path(tempfile.mkdtemp())
        with mock.patch.object(music_rights, "OUTPUT", tmp), mock.patch.object(music_rights, "ROOT", tmp):
            video = {"id": 1, "script_id": 7, "file": "output/final_7.mp4"}
            self.assertEqual(music_rights.file_for(video, "youtube", {}), tmp / "output/final_7.mp4")
            self.assertEqual(music_rights.file_for(video, "facebook", {}), tmp / "output/final_7.mp4")  # chưa có bản sạch
            (tmp / "nomusic_7.mp4").write_bytes(b"x")
            self.assertEqual(music_rights.file_for(video, "facebook", {}), tmp / "nomusic_7.mp4")
            self.assertEqual(music_rights.file_for(video, "tiktok", {}), tmp / "nomusic_7.mp4")
            cfg = {"publish": {"music_platforms": ["youtube", "facebook"]}}
            self.assertEqual(music_rights.file_for(video, "facebook", cfg), tmp / "output/final_7.mp4")
            self.assertEqual(music_rights.file_for({**video, "script_id": None}, "facebook", {}),
                             tmp / "output/final_7.mp4")             # video dài: chỉ YouTube


class NoMusicCaptionTest(unittest.TestCase):
    DESC = "Nguồn: OWID\nNhạc nền: Osaka Rain — ALBIS\n#숫자세계"

    def test_credit_removed_only_when_file_has_no_music(self):
        from src.publish import music_rights
        tmp = Path(tempfile.mkdtemp())
        video = {"id": 1, "script_id": 7, "file": "output/final_7.mp4"}
        with mock.patch.object(music_rights, "OUTPUT", tmp), mock.patch.object(music_rights, "ROOT", tmp):
            self.assertIn("Nhạc nền", music_rights.caption_for(self.DESC, video, "tiktok", {}))   # đăng bản có nhạc
            (tmp / "nomusic_7.mp4").write_bytes(b"x")
            out = music_rights.caption_for(self.DESC, video, "tiktok", {})
            self.assertNotIn("Nhạc nền", out)
            self.assertIn("Nguồn: OWID", out)
            self.assertIn("Nhạc nền", music_rights.caption_for(self.DESC, video, "youtube", {}))


class TikTokCoverTest(unittest.TestCase):
    def _hint(self, scenes):
        from src import review
        tmp = Path(tempfile.mkdtemp())
        (tmp / "data" / "render").mkdir(parents=True)
        (tmp / "data" / "render" / "web_7.props.json").write_text(
            '{"duration": 20, "scenes": %s}' % scenes, encoding="utf-8")
        with mock.patch.object(review, "ROOT", tmp):
            return review.tiktok_cover_hint({"id": 1, "script_id": 7})

    def test_points_to_richest_scene(self):
        hint = self._hint('[{"kind": "statement", "start": 0, "end": 3}, {"kind": "map", "start": 3, "end": 9}]')
        self.assertIn("8,7", hint)
        self.assertIn("bản đồ", hint)

    def test_text_only_video_has_no_hint(self):
        self.assertEqual(self._hint('[{"kind": "statement", "start": 0, "end": 3}]'), "")
        from src import review
        self.assertEqual(review.tiktok_cover_hint({"id": 1, "script_id": 999999}), "")      # chưa có props


class VoiceDirectionTest(unittest.TestCase):
    def test_38_models_get_style_via_interactions(self):
        import base64
        from src.audio import tts
        sent = []

        class R:
            status_code = 200

            def json(self):
                return {"steps": [{"type": "model_output", "content": [
                    {"type": "audio", "mime_type": "audio/wav", "data": base64.b64encode(b"RIFFx").decode()}]}]}

        def fake(url, **kw):
            sent.append((url, kw))
            return R()
        out = Path(tempfile.mkdtemp()) / "v.wav"
        env = {"TTS_MODEL": "gemini-3.8-flash-tts", "TTS_MODEL_FALLBACKS": "", "GEMINI_API_KEY": "k", "TTS_STYLE": ""}
        with mock.patch.dict("os.environ", env), mock.patch.object(tts.requests, "post", side_effect=fake):
            tts._spent.clear()
            tts.synth("Việt Nam đứng thứ 91.", out)
        url, kw = sent[0]
        self.assertTrue(url.endswith("/interactions"))
        item = kw["json"]["input"][0]["content"][0]
        self.assertEqual(item["text"], "Việt Nam đứng thứ 91.")              # lời đọc nguyên văn, không chèn chỉ dẫn
        self.assertEqual(item["annotations"][0]["style"], tts.DEFAULT_DIRECTION)
        self.assertEqual(kw["headers"], {"x-goog-api-key": "k"})                # khoá ở header, không lọt vào URL
        self.assertEqual(out.read_bytes(), b"RIFFx")

    def test_older_models_keep_generate_content(self):
        from src.audio import tts
        self.assertFalse(tts.uses_interactions("gemini-3.1-flash-tts-preview"))
        self.assertTrue(tts.uses_interactions("gemini-3.8-flash-lite-tts"))


class LyriaPoolTest(unittest.TestCase):
    CFG = {"music": {"generate": {"enabled": True, "per_week": 4, "target_per_mood": 2}}}

    def _post(self, calls):
        import base64

        class R:
            status_code = 200
            text = ""

            def json(self):
                return {"steps": [{"type": "model_output", "content": [
                    {"type": "text", "text": "{}"}, {"type": "audio", "data": base64.b64encode(b"ID3x").decode()}]}]}

        def fake(url, headers=None, json=None, timeout=None):
            calls.append(json)
            return R()
        return fake

    def test_refill_fills_fewest_moods_and_respects_week_and_target(self):
        from src import gemini_paid
        from src.audio import lyria, music
        tmp = Path(tempfile.mkdtemp())
        (tmp / "calm-Osaka Rain - ALBIS.mp3").write_bytes(b"x")
        calls = []
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        with mock.patch.object(gemini_paid, "available", return_value=True), \
                mock.patch.object(gemini_paid, "key", return_value="k"), \
                mock.patch.object(gemini_paid, "record"):
            made = lyria.refill(self.CFG, tmp, now, post=self._post(calls))
            self.assertEqual(len(made), 4)                                  # per_week
            self.assertEqual(sorted(music.mood_of_file(p) for p in made), ["bright", "calm", "calm", "serious"])
            self.assertTrue(all("Instrumental only" in c["input"] and c["model"] == "lyria-3.5" for c in calls))
            self.assertEqual(lyria.refill(self.CFG, tmp, now, post=self._post(calls)), [])   # tuần này đủ rồi
            later = lyria.refill(self.CFG, tmp, now + timedelta(days=7), post=self._post(calls))
            self.assertEqual(len(later), 2)                                 # còn thiếu tới target_per_mood = 2
            self.assertEqual(lyria.refill(self.CFG, tmp, now + timedelta(days=14), post=self._post(calls)), [])
        self.assertEqual(lyria.refill({"music": {}}, tmp, now), [])         # chưa bật: không gọi gì

    def test_recitation_block_is_retried(self):
        # ca thật 01/12/2026: lượt đầu bị chặn "recitation", cùng kiểu mô tả gọi lại thì qua
        from src import gemini_paid
        from src.audio import lyria
        tmp = Path(tempfile.mkdtemp())
        calls, ok = [], self._post([])

        class Blocked:
            status_code = 400
            text = '{"error":{"message":"Request blocked due to copyright/recitation content.","code":"recitation"}}'

        def flaky(url, headers=None, json=None, timeout=None):
            calls.append(json)
            return Blocked() if len(calls) == 1 else ok(url, headers, json, timeout)
        cfg = {"music": {"generate": {"enabled": True, "per_week": 1, "target_per_mood": 5}}}
        with mock.patch.object(gemini_paid, "available", return_value=True), \
                mock.patch.object(gemini_paid, "key", return_value="k"), mock.patch.object(gemini_paid, "record"):
            made = lyria.refill(cfg, tmp, datetime(2026, 12, 1, tzinfo=timezone.utc), post=flaky)
        self.assertEqual((len(made), len(calls)), (1, 2))

    def test_generated_tracks_are_preferred_and_credited(self):
        from src.audio import music
        tracks = [{"name": "calm-Osaka Rain - ALBIS.mp3", "mood": "calm"},
                  {"name": "calm-Lyria 20261201-1 - Google Lyria.mp3", "mood": "calm"}]
        pick = music.choose_track(tracks, "calm", {}, "s", prefer_generated=True, limit=3)
        self.assertTrue(music.is_generated(pick["name"]))
        busy = {"calm-Lyria 20261201-1 - Google Lyria.mp3": 3}
        self.assertFalse(music.is_generated(music.choose_track(tracks, "calm", busy, "s", True, 3)["name"]))
        self.assertIn("AI", music.credit("calm-Lyria 20261201-1 - Google Lyria.mp3"))

    def test_generated_track_unlocks_music_on_all_platforms(self):
        import json
        from src.publish import music_rights
        tmp = Path(tempfile.mkdtemp())
        (tmp / "data" / "render" / "audio_7").mkdir(parents=True)
        (tmp / "data" / "render" / "audio_7" / "meta.json").write_text(
            json.dumps({"music": "calm-Lyria 20261201-1 - Google Lyria.mp3"}), encoding="utf-8")
        (tmp / "nomusic_7.mp4").write_bytes(b"x")
        video = {"id": 1, "script_id": 7, "file": "output/final_7.mp4"}
        with mock.patch.object(music_rights, "OUTPUT", tmp), mock.patch.object(music_rights, "ROOT", tmp):
            self.assertEqual(music_rights.file_for(video, "facebook", {}), tmp / "output/final_7.mp4")
            self.assertIn("Nhạc nền", music_rights.caption_for("Nhạc nền: nhạc do AI tạo (Google Lyria)", video,
                                                               "tiktok", {}))

    def test_korean_narration_gets_mood(self):
        from src.audio import music
        self.assertEqual(music.pick_mood("지진과 홍수로 사망자가 늘었습니다"), "serious")
        self.assertEqual(music.pick_mood("한국이 일본을 추월하며 1위 기록"), "bright")


if __name__ == "__main__":
    unittest.main()
