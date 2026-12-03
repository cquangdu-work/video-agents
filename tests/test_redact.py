"""Bộ che khoá / token chung (src/redact.py): log, traceback, tin Telegram không bao giờ mang khoá thật.

    python -m unittest tests.test_redact -v
"""
import io
import logging
import unittest
from unittest import mock

import src  # noqa: F401 — src/__init__.py gắn bộ che vào logging
from src import redact
from src import telegram_bot as tg

GKEY = "AIzaSyA1234567890abcdefghijklmnop"
META = "EAAGm0PX4ZCpsBAKZCabcdefghijklmnopqrstu"


class ScrubTest(unittest.TestCase):
    def test_request_errors_lose_their_secrets(self):
        cases = [
            f"Max retries exceeded with url: /v21.0/me/accounts?access_token={META}&fields=id",
            f"400 Client Error for url: https://x/v1beta/models/m:generateContent?key={GKEY}",
            "url: /youtube/v3/search?apiKey=abcDEF123&q=x",
            "url: /oauth/access_token?client_secret=s3cr3t&fb_exchange_token=EAAxyz123456789012345678901",
            '{"access_token": "ya29.a0AfH6SMBxxxxxxxxxxxxx", "refresh_token": "1//0gabcdefghijklmnopqrstuv"}',
            "https://api.telegram.org/bot123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw/sendMessage",
            "act.example-token-12345678",
        ]
        for text in cases:
            out = redact.scrub(text)
            for secret in (GKEY, META, "abcDEF123", "s3cr3t", "ya29.a0", "1//0g", "AAHdqTcv", "example-token"):
                self.assertNotIn(secret, out, out)

    def test_ordinary_text_is_untouched(self):
        for text in ("status_code=400", "kosis_seen_key=202608", "response_type=code&code_challenge=abc",
                     "client_key=awxyz&scope=video.upload", "Đăng Instagram lỗi"):
            self.assertEqual(redact.scrub(text), text)

    def test_log_messages_and_tracebacks_are_scrubbed(self):
        buf = io.StringIO()
        handler = logging.StreamHandler(buf)
        logger = logging.getLogger("test_redact")
        logger.addHandler(handler); self.addCleanup(logger.removeHandler, handler)
        try:
            raise RuntimeError(f"lỗi tại ?key={GKEY}")
        except RuntimeError as exc:
            logger.error("Gọi API lỗi: %s", exc, exc_info=True)
        self.assertIn("key=***", buf.getvalue())
        self.assertNotIn(GKEY, buf.getvalue())

    def test_telegram_text_is_scrubbed(self):
        sent = {}

        class R:
            def json(self):
                return {"ok": True, "result": {"message_id": 1}}

        def post(url, json=None, **kw):
            sent.update(json or {})
            return R()
        with mock.patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1"}), \
                mock.patch.object(tg.requests, "post", post):
            tg.send_message(f"⚠️ Chưa đăng được: url ?access_token={META}")
        self.assertNotIn(META, sent["text"])
        self.assertIn("access_token=***", sent["text"])


if __name__ == "__main__":
    unittest.main()
