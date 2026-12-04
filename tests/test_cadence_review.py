"""Tổng kết nhịp đăng (src/analysis/cadence.py): cửa sổ 48 giờ từ số theo ngày PT, 4 chỉ số trước / sau."""
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

from src.analysis import cadence


def _utc(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


class WindowTest(unittest.TestCase):
    # 12:00 giờ Hàn 25/11 = 03:00 UTC 25/11 = 19:00 giờ Thái Bình Dương 24/11
    AT = _utc("2026-11-25T03:00:00")
    DAILY = {date(2026, 11, 24): 500, date(2026, 11, 25): 300, date(2026, 11, 26): 120, date(2026, 11, 27): 50}

    def test_48h_takes_whole_publish_day_and_part_of_the_last(self):
        # 24/11 trọn (mọi lượt sau lúc công khai) + 25/11 trọn + 19/24 của 26/11
        v = cadence.window_views(self.DAILY, self.AT, 48, date(2026, 11, 27))
        self.assertAlmostEqual(v, 500 + 300 + 120 * 19 / 24)

    def test_incomplete_window_is_none(self):
        self.assertIsNone(cadence.window_views(self.DAILY, self.AT, 48, date(2026, 11, 25)))

    def test_missing_day_counts_as_zero(self):
        v = cadence.window_views({date(2026, 11, 24): 40}, self.AT, 48, date(2026, 11, 30))
        self.assertEqual(v, 40)


def _video(i, at, v48, v7d, engaged=40, apv=70):
    return {"id": i, "public_at": _utc(at), "v48": v48, "v7d": v7d, "engaged_pct": engaged, "avg_view_pct": apv}


class SummaryTest(unittest.TestCase):
    def setUp(self):
        since = date(2026, 11, 25)
        self.videos = [_video(1, "2026-11-21T10:00:00", 800, 1200, 45, 80),
                       _video(2, "2026-11-22T10:00:00", 900, 1300, 47, 75),
                       _video(3, "2026-11-23T10:00:00", 700, 5000, 50, 90),        # bùng nổ
                       _video(4, "2026-11-25T03:00:00", 400, 600, 30, 60),
                       _video(5, "2026-11-25T10:00:00", 500, 700, 35, 65),
                       _video(6, "2026-11-26T03:00:00", 450, None, 20, 55)]         # chưa đủ 7 ngày
        daily = {date(2026, 11, 21) + timedelta(days=i): 1000 + 100 * i for i in range(10)}
        self.res = cadence.summarize(self.videos, daily, since, date(2026, 11, 30))

    def test_groups_and_metrics(self):
        b, a = self.res["before"], self.res["after"]
        self.assertEqual((b["n"], a["n"]), (3, 3))
        self.assertEqual(b["v48_median"], 800)
        self.assertEqual(a["v48_median"], 450)
        # cả kênh: trước = 21..24/11 (PT), sau = 25..30/11
        self.assertAlmostEqual(b["channel_per_day"], (1000 + 1100 + 1200 + 1300) / 4)
        self.assertEqual(a["channel_days"], 6)
        self.assertEqual(b["engaged_median"], 47)
        self.assertEqual(a["apv_median"], 60)

    def test_outliers_use_7_day_views_and_growth_threshold(self):
        # trung vị 7 ngày của 5 video đủ số = 1200 -> ngưỡng 3000
        self.assertEqual(self.res["threshold"], 3000)
        self.assertEqual(self.res["before"]["outlier_ids"], [3])
        self.assertEqual(self.res["after"]["outliers"], 0)
        self.assertEqual(self.res["after"]["judged"], 2)

    def test_report_has_the_four_metrics(self):
        lines = cadence.report_lines(self.res, date(2026, 11, 25), 2)
        text = "\n".join(lines)
        for key in ("48 giờ đầu", "Tổng lượt xem Shorts cả kênh", "Giữ chân", "bùng nổ"):
            self.assertIn(key, text)
        self.assertIn("mẫu nhỏ", text)              # 3 video mỗi nhóm
        self.assertIn("800", text)


class SectionTest(unittest.TestCase):
    CFG = {"daily": {"cadence_since": "2026-11-25", "cadence_review": "2026-12-13", "videos_per_day": 2}}

    def test_waits_for_review_date(self):
        with mock.patch.object(cadence, "collect") as col:
            self.assertEqual(cadence.section(self.CFG, [], "tok", _utc("2026-12-06T13:30:00")), [])
            col.assert_not_called()

    def test_runs_from_review_date(self):
        vids = SummaryTest()
        vids.setUp()
        with mock.patch.object(cadence, "collect", return_value=(vids.videos, {}, date(2026, 12, 10))):
            lines = cadence.section(self.CFG, [], "tok", _utc("2026-12-13T13:30:00"))
        self.assertTrue(lines and lines[0].startswith("📅 NHỊP ĐĂNG"))

    def test_needs_token_and_config(self):
        self.assertEqual(cadence.section({"daily": {}}, [], "tok", _utc("2026-12-20T00:00:00")), [])
        self.assertEqual(cadence.section(self.CFG, [], None, _utc("2026-12-20T00:00:00")), [])


if __name__ == "__main__":
    unittest.main()
