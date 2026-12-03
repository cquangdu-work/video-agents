"""Test key Gemini trả phí làm lớp dự phòng cuối (src/gemini_paid.py) — không gọi mạng, không gọi model thật.

    python -m unittest tests.test_gemini_paid -v
"""
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from src import crew, gemini_paid
from src.audio import tts
from tests.test_assemble import DAY_LIMIT, OK, resp

NOW = datetime(2026, 12, 2, 1, tzinfo=timezone.utc)


class PaidCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        env = {"GEMINI_API_KEY_PAID": "PAIDKEY", "GEMINI_PAID_FILE": str(Path(self.tmp.name) / "p.json"),
               "GEMINI_PAID_DAILY_MAX": "3", "GEMINI_API_KEY": "FREEKEY", "WRITER_MODEL": "gemini/strong",
               "WRITER_MODEL_FALLBACKS": "", "MODEL": "gemini/lite", "MODEL_FALLBACKS": "gemini/lite2"}
        p = mock.patch.dict(os.environ, env); p.start(); self.addCleanup(p.stop)
        self.sent = []
        p = mock.patch("src.telegram_bot.send_message", side_effect=lambda *a, **k: self.sent.append(a[0]))
        p.start(); self.addCleanup(p.stop)


class CounterTest(PaidCase):
    def test_daily_cap_and_depleted(self):
        self.assertTrue(gemini_paid.available(NOW))
        for _ in range(3):
            gemini_paid.record("writer", NOW)
        self.assertFalse(gemini_paid.available(NOW))                     # chạm trần lượt / ngày
        self.assertTrue(gemini_paid.available(datetime(2026, 12, 3, 1, tzinfo=timezone.utc)))   # sang ngày mới
        gemini_paid.mark_depleted(NOW)
        gemini_paid.mark_depleted(NOW)
        self.assertEqual(len(self.sent), 1)                              # báo Du mỗi ngày một lần
        self.assertIn("3 lượt 7 ngày qua (writer 3); tháng này 3/300 lượt", gemini_paid.week_line(NOW))

    def test_monthly_cap(self):
        with mock.patch.dict(os.environ, {"GEMINI_PAID_DAILY_MAX": "100", "GEMINI_PAID_MONTHLY_MAX": "5"}):
            for day in (2, 3, 4):
                for _ in range(2):
                    gemini_paid.record("tts", datetime(2026, 12, day, 1, tzinfo=timezone.utc))
            self.assertFalse(gemini_paid.available(datetime(2026, 12, 5, 1, tzinfo=timezone.utc)))   # 6 ≥ 5
            self.assertTrue(gemini_paid.available(datetime(2027, 1, 1, 1, tzinfo=timezone.utc)))     # tháng mới

    def test_no_key_means_nothing_changes(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY_PAID": ""}):
            self.assertFalse(gemini_paid.available(NOW))
            self.assertEqual(crew.writer_chain(), ["gemini/strong", "gemini/lite", "gemini/lite2"])
            self.assertEqual(gemini_paid.week_line(NOW), "")

    def test_chains_put_the_paid_key_in_the_right_place(self):
        self.assertEqual(crew.writer_chain(), ["gemini/strong", "gemini/strong@paid", "gemini/lite", "gemini/lite2",
                                               "gemini/lite@paid"])
        self.assertTrue(gemini_paid.is_depleted("402 Payment Required: prepayment credits are depleted"))

    def test_rate_limit_is_not_depleted(self):
        """Lời báo 429 tiêu chuẩn của Gemini có chữ "billing" — không được tắt key trả phí cả ngày vì nó."""
        msg = ("litellm.RateLimitError: 429 RESOURCE_EXHAUSTED. You exceeded your current quota, please check your plan"
               " and billing details. For more information on this error, head to: https://ai.google.dev/gemini-api/"
               "docs/rate-limits. request id 84024021")
        self.assertFalse(gemini_paid.is_depleted(msg))
        self.assertFalse(gemini_paid.is_depleted("timestamp 1764024020.402"))
        self.assertTrue(gemini_paid.is_depleted("HTTP 402"))
        self.assertTrue(gemini_paid.is_depleted('{"status": "PAYMENT_REQUIRED"}'))
        self.assertTrue(gemini_paid.is_depleted("The billing account is disabled"))
        self.assertTrue(gemini_paid.is_depleted(RuntimeError("429 Your prepayment credits are depleted")))


class FakeCrewAI:
    """Giả crewai: mỗi lần kickoff trả lời theo (model, có key trả phí?)."""

    def __init__(self, answer):
        self.calls, self.answer = [], answer
        test = self

        class LLM:
            def __init__(self, model, api_key=None, **kw):
                self.model, self.api_key = model, api_key

        class Agent:
            def __init__(self, llm, **kw):
                self.llm = llm

        class Task:
            def __init__(self, agent, **kw):
                self.agent = agent

        class Crew:
            def __init__(self, agents, tasks, **kw):
                self.agent = agents[0]

            def kickoff(self):
                key = self.agent.llm.api_key
                test.calls.append((self.agent.llm.model, key))
                return test.answer(self.agent.llm.model, key)
        self.module = types.SimpleNamespace(LLM=LLM, Agent=Agent, Task=Task, Crew=Crew)


class CrewFallbackTest(PaidCase):
    def setUp(self):
        super().setUp()
        crew._skip_until.clear(); crew._daily_out.clear()
        self.addCleanup(crew._skip_until.clear); self.addCleanup(crew._daily_out.clear)
        p = mock.patch("time.sleep"); p.start(); self.addCleanup(p.stop)

    def run_with(self, answer):
        fake = FakeCrewAI(answer)
        with mock.patch.dict(sys.modules, {"crewai": fake.module}):
            out = crew._run_single_task("r", "g", "d", "e", models=crew.writer_chain())
        return out, fake.calls

    def test_free_writer_out_for_the_day_uses_the_same_model_paid(self):
        def answer(model, key):
            if model == "gemini/strong" and key is None:
                raise RuntimeError("429 RESOURCE_EXHAUSTED GenerateRequestsPerDayPerProjectPerModel-FreeTier")
            return f"{model}|{key}"
        out, calls = self.run_with(answer)
        self.assertEqual(out, "gemini/strong|PAIDKEY")                    # không lùi về bản lite viết kém
        self.assertEqual(gemini_paid.used(), 1)

    def test_overload_does_not_spend_money(self):
        def answer(model, key):
            if model == "gemini/strong":
                raise RuntimeError("503 UNAVAILABLE overloaded")
            return f"{model}|{key}"
        out, calls = self.run_with(answer)
        self.assertEqual(out, "gemini/lite|None")                         # quá tải tạm thời: lùi model MIỄN PHÍ
        self.assertNotIn("PAIDKEY", [k for _, k in calls])
        self.assertEqual(gemini_paid.used(), 0)

    def test_depleted_paid_key_falls_back_and_tells_du(self):
        def answer(model, key):
            if key == "PAIDKEY":
                raise RuntimeError("402 PAYMENT_REQUIRED prepayment credits are depleted")
            if model == "gemini/strong":
                raise RuntimeError("429 RESOURCE_EXHAUSTED PerDay")
            return f"{model}|{key}"
        out, calls = self.run_with(answer)
        self.assertEqual(out, "gemini/lite|None")
        self.assertFalse(gemini_paid.available())
        self.assertEqual(len(self.sent), 1)

    def test_all_free_models_resting_still_tries_the_last_free_model(self):
        """Mọi model miễn phí đang tạm nghỉ vì 503, mục "@paid" chưa đủ điều kiện: vẫn phải gọi đường lùi chót."""
        import time as _t
        for m in ("gemini/strong", "gemini/lite", "gemini/lite2"):
            crew._skip_until[m] = _t.time() + 600
        out, calls = self.run_with(lambda model, key: f"{model}|{key}")
        self.assertEqual(out, "gemini/lite2|None")
        self.assertEqual(gemini_paid.used(), 0)

    def test_yesterdays_daily_limit_does_not_open_the_paid_key_today(self):
        """Bot duyệt chạy nhiều ngày: model hết hạn mức HÔM QUA, hôm nay chỉ quá tải 503 -> không dùng key trả phí."""
        crew._daily_out["gemini/strong"] = "2000-01-01"

        def answer(model, key):
            if model == "gemini/strong" and key is None:
                raise RuntimeError("503 UNAVAILABLE overloaded")
            return f"{model}|{key}"
        out, calls = self.run_with(answer)
        self.assertEqual(out, "gemini/lite|None")
        self.assertNotIn("PAIDKEY", [k for _, k in calls])


class TtsPaidTest(PaidCase):
    def setUp(self):
        super().setUp()
        self.out = Path(self.tmp.name) / "v.wav"
        p = mock.patch.dict(os.environ, {"TTS_MODEL": "lite", "TTS_MODEL_FALLBACKS": "main"}); p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(tts.time, "sleep"); p.start(); self.addCleanup(p.stop)
        tts._spent.clear(); self.addCleanup(tts._spent.clear)
        tts._paid_ok.add(True); self.addCleanup(tts._paid_ok.add, True)
        self.keys = []

        def fake(url, headers=None, **kw):
            key = headers["x-goog-api-key"]                  # khoá ở header, không ở địa chỉ (03/12/2026)
            self.keys.append(key)
            return OK if key == "PAIDKEY" else DAY_LIMIT
        p = mock.patch.object(tts.requests, "post", side_effect=fake); p.start(); self.addCleanup(p.stop)

    def test_free_tts_out_for_the_day_reads_with_paid_key(self):
        self.assertEqual(tts.synth("Xin chào", self.out), self.out)
        self.assertEqual(self.keys, ["FREEKEY", "FREEKEY", "PAIDKEY"])      # hai model miễn phí cạn -> trả phí
        self.assertEqual(gemini_paid.used(), 1)

    def test_without_paid_key_it_still_waits_for_the_afternoon_retry(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY_PAID": ""}):
            with self.assertRaises(tts.QuotaExhausted):
                tts.synth("Xin chào", self.out)
        self.assertNotIn("PAIDKEY", self.keys)


if __name__ == "__main__":
    unittest.main()
