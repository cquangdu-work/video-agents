"""Lịch sự kiện (src/events.py, 04/12/2026): cửa sổ ưu tiên, `priority` cho nguồn bảng số, khớp ý tưởng, cấu hình hai kênh."""
import re
import unittest
from datetime import date
from unittest import mock

import yaml

from src import events

CFG = {"daily": {"utc_offset_hours": 9},
       "events": [{"key": "cuoi-nam", "name": "tổng kết cuối năm", "on": "12-31", "lead_days": 12,
                   "wb": ["NY.GDP.MKTP.KD.ZG"], "words": ["tăng trưởng gdp"]},
                  {"key": "tet", "name": "Tết Nguyên đán", "dates": ["2027-02-06"], "lead_days": 10, "after_days": 3,
                   "wb": ["SP.URB.TOTL.IN.ZS"], "owid": ["rice-production"], "gso": ["ket-hon-1000-dan"],
                   "words": ["thành thị", "gạo"]}],
       "sources": {"worldbank": {"priority": ["X"], "races": {}, "world": {"priority": []}},
                   "owid": {}, "kosis": {}, "gso": {"priority": ["dan-so"]}}}


class WindowTest(unittest.TestCase):
    def keys(self, day):
        return [ev["key"] for ev, _ in events.active(CFG, day)]

    def test_windows_cross_the_new_year(self):
        self.assertEqual(self.keys(date(2026, 12, 18)), [])
        self.assertEqual(self.keys(date(2026, 12, 19)), ["cuoi-nam"])          # 31/12 - 12 ngày
        self.assertEqual(self.keys(date(2027, 1, 1)), ["cuoi-nam"])            # sau ngày 1 ngày
        self.assertEqual(self.keys(date(2027, 1, 2)), [])
        self.assertEqual(self.keys(date(2027, 1, 27)), ["tet"])                # Tết âm lịch theo `dates`
        self.assertEqual(self.keys(date(2027, 2, 9)), ["tet"])
        self.assertEqual(self.keys(date(2027, 2, 10)), [])

    def test_priority_goes_to_every_data_source_without_dropping_old_ones(self):
        both = events.active(CFG, date(2027, 1, 1)) + [(CFG["events"][1], date(2027, 2, 6))]
        src = events.with_events(CFG, both)["sources"]
        self.assertEqual(src["worldbank"]["priority"], ["X", "NY.GDP.MKTP.KD.ZG", "SP.URB.TOTL.IN.ZS"])
        self.assertEqual(src["worldbank"]["world"]["priority"], ["NY.GDP.MKTP.KD.ZG", "SP.URB.TOTL.IN.ZS"])
        self.assertEqual(src["worldbank"]["races"]["priority"], ["NY.GDP.MKTP.KD.ZG", "SP.URB.TOTL.IN.ZS"])
        self.assertEqual(src["owid"]["priority"], ["rice-production"])
        self.assertEqual(src["gso"]["priority"], ["dan-so", "ket-hon-1000-dan"])
        self.assertNotIn("priority", src["kosis"])
        self.assertIs(events.with_events(CFG, []), CFG)
        self.assertEqual(CFG["sources"]["worldbank"]["priority"], ["X"])         # cấu hình gốc không bị sửa

    def test_matching_and_hint(self):
        tet = [(CFG["events"][1], date(2027, 2, 6))]
        self.assertTrue(events.matching(tet, "Tỷ lệ dân số sống ở thành thị: Việt Nam và Hàn Quốc", ""))
        self.assertTrue(events.matching(tet, "Cuộc đua", "Chỉ số: Sản lượng gạo (triệu tấn)."))
        self.assertIsNone(events.matching(tet, "Tuổi thọ trung bình", "Chỉ số: Tuổi thọ (tuổi)."))
        hint = events.hint(CFG["events"][1])
        self.assertIn("Tết Nguyên đán", hint)
        self.assertFalse(re.search(r"\d", hint))         # "Góc" là nguồn hợp lệ của con số ở khâu dựng cảnh

    def test_a_occasion_stops_being_wanted_once_it_has_enough_shorts(self):
        day = date(2027, 2, 1)
        with mock.patch.object(events, "shorts_in_window", return_value=1):
            self.assertEqual([ev["key"] for ev, _ in events.wanted(None, CFG, day)], ["tet"])
        with mock.patch.object(events, "shorts_in_window", return_value=2):
            self.assertEqual(events.wanted(None, CFG, day), [])

    def test_weekly_lines_list_upcoming_occasions(self):
        lines = events.weekly_lines(CFG, date(2026, 12, 4))
        self.assertTrue(any("31/12 tổng kết cuối năm" in x for x in lines), lines)
        self.assertFalse(any("Tết" in x for x in lines))
        self.assertEqual(events.weekly_lines({"events": []}, date(2026, 12, 4)), [])


class DailyOrderTest(unittest.TestCase):
    """Kịch bản khớp dịp được dựng trước, tới khi dịp đủ Short (đi trọn đường qua daily.pick_candidates + DB thật)."""

    def test_occasion_scripts_first_until_enough(self):
        from datetime import datetime, timedelta, timezone
        from src import daily, db
        from tests.test_daily import DailyCase
        now = datetime.now(timezone.utc)
        today = events.today_of(CFG, now)
        tet = {**CFG["events"][1], "dates": [(today + timedelta(days=3)).isoformat()]}      # dịp 3 ngày nữa
        cfg = {**CFG, "events": [tet], "daily": {"utc_offset_hours": 9, "videos_per_day": 2, "max_script_age_days": 3},
               "publish": {"youtube": {"utc_offset_hours": 9}}}
        case = DailyCase("run")
        case.setUp()
        self.addCleanup(case.doCleanups)
        con = case.con

        def idea(sid, title):
            con.execute("UPDATE ideas SET title = ?, summary = '' WHERE id = ?", (title, sid))
            con.commit()
        with mock.patch.object(daily, "load_config", lambda: cfg):
            case.script(1, 30); idea(1, "Tuổi thọ trung bình: Việt Nam và Hàn Quốc")
            case.script(2, 10); idea(2, "Tỷ lệ dân số sống ở thành thị: Việt Nam và Hàn Quốc")
            self.assertEqual([c["id"] for c in daily.pick_candidates(con, cfg, now)][0], 2)    # khớp dịp: dựng trước
            for sid in (3, 4):
                case.script(sid, 5); idea(sid, "Sản lượng gạo")
                vid = db.upsert_video(con, sid, "f.mp4", "T", "D", [], [])
                db.update_video(con, vid, tg_message_id=10)
            con.commit()
            self.assertEqual(events.wanted(con, cfg, today), [])                       # đủ 2 Short khớp dịp
            self.assertEqual([c["id"] for c in daily.pick_candidates(con, cfg, now)][0], 1)


class ConfigTest(unittest.TestCase):
    """Mỗi dịp của hai kênh: tên không có chữ số, ngày đọc được, mọi mã chỉ số có thật trong nguồn của kênh."""

    def test_both_channels(self):
        for path in ("config/channel.yaml", "config/channel_ko.yaml"):
            with open(path, encoding="utf-8") as f:
                cfg = yaml.safe_load(f)
            src = cfg["sources"]
            wb = {i["code"] for i in src["worldbank"]["indicators"]}
            owid = {c["slug"] for c in (src.get("owid") or {}).get("charts") or []}
            gso = {t["key"] for t in (src.get("gso") or {}).get("tables") or []}
            evs = cfg["events"]
            self.assertTrue(evs, path)
            for ev in evs:
                self.assertFalse(re.search(r"\d", ev["name"]), ev)
                self.assertTrue(events.occurrences(ev, date(2027, 1, 1)), ev)
                self.assertTrue(ev.get("words"), ev)
                self.assertTrue(set(ev.get("wb") or []) <= wb, (path, ev["key"], set(ev.get("wb") or []) - wb))
                self.assertTrue(set(ev.get("owid") or []) <= owid, (path, ev["key"]))
                self.assertTrue(set(ev.get("gso") or []) <= gso, (path, ev["key"]))
            # mỗi tháng có ít nhất một dịp trong năm? không bắt buộc — chỉ kiểm không trùng khoá
            self.assertEqual(len({ev["key"] for ev in evs}), len(evs))


if __name__ == "__main__":
    unittest.main()
