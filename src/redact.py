"""Che khoá API / token trong MỌI chữ đi ra khỏi tiến trình: log (journal của systemd), lỗi chưa bắt in ra stderr, tin
Telegram gửi Du (03/12/2026).

Vì sao cần lớp chung: lời báo lỗi của `requests` (HTTPError, ConnectionError, ReadTimeout) chứa nguyên địa chỉ gọi, kể
cả chuỗi truy vấn `?key=…` (Gemini, YouTube Data API) và `?access_token=…` (Graph API Facebook / Instagram). Trước đây
mỗi module tự che một kiểu (`yt_craft.scrub` chỉ che `key=`, phân biệt hoa thường) và nhiều chỗ ghi thẳng `{exc}` ra log
hoặc gửi ngược lên Telegram. `install()` (gọi trong src/__init__.py) gắn bộ che vào logging + excepthook của mọi tiến
trình `python -m src.…`, nên chỗ ghi log mới viết sau này cũng được che mà không phải nhớ.
"""
import logging
import re
import sys
import threading
import traceback

MASK = "***"
_PATTERNS = [
    # tham số trên địa chỉ / trong thân form: key=…, api_key=…, access_token=…, client_secret=…, code=… (mã OAuth)
    (re.compile(r"(?i)\b((?:api_?key|key|access_token|refresh_token|client_secret|fb_exchange_token|"
                r"input_token|id_token|code|password|secret)=)[^&\s'\"<>)\]},]+"), r"\1" + MASK),
    # JSON: "access_token": "…"
    (re.compile(r"(?i)([\"'](?:access_token|refresh_token|client_secret|id_token|page_token|api_?key)[\"']\s*:\s*"
                r"[\"'])[^\"']+"), r"\1" + MASK),
    (re.compile(r"(?i)(authorization['\"]?\s*[:=]\s*['\"]?bearer\s+)[\w.\-~+/=]+"), r"\1" + MASK),
    (re.compile(r"(?i)(x-goog-api-key['\"]?\s*[:=]\s*['\"]?)[\w\-]+"), r"\1" + MASK),
    (re.compile(r"\bbot\d{6,}:[\w-]{20,}"), "bot" + MASK),                 # token bot Telegram trong địa chỉ
    (re.compile(r"\bAIza[\w\-]{20,}"), "AIza" + MASK),                     # khoá Google API
    (re.compile(r"\bya29\.[\w\-.]{20,}"), "ya29." + MASK),                 # access token Google OAuth
    (re.compile(r"\b1//0[\w\-]{20,}"), "1//" + MASK),                      # refresh token Google OAuth
    (re.compile(r"\bEAA[A-Za-z0-9]{20,}"), "EAA" + MASK),                  # token Meta (Facebook / Instagram)
    (re.compile(r"\b(?:act|rft)\.[\w!*.\-]{20,}"), "tiktok." + MASK),      # token TikTok
]


def scrub(text) -> str:
    """Chuỗi đã che khoá / token (nhận cả exception)."""
    s = str(text if text is not None else "")
    for pat, repl in _PATTERNS:
        s = pat.sub(repl, s)
    return s


class _Record(logging.LogRecord):
    """Bản ghi log tự che: lời nhắn sau khi ghép tham số, và traceback (định dạng sẵn vào exc_text — Formatter dùng
    exc_text có sẵn thay vì tự định dạng lại)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.exc_info and self.exc_info[0] is not None and not self.exc_text:
            self.exc_text = scrub("".join(traceback.format_exception(*self.exc_info)).rstrip("\n"))

    def getMessage(self) -> str:
        return scrub(super().getMessage())


def _excepthook(exc_type, exc, tb):
    sys.stderr.write(scrub("".join(traceback.format_exception(exc_type, exc, tb))))


def _thread_excepthook(args):
    if args.exc_type is SystemExit:
        return
    name = getattr(args.thread, "name", "?")
    sys.stderr.write(f"Exception in thread {name}:\n"
                     + scrub("".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))))


def install() -> None:
    """Gắn bộ che vào logging và móc lỗi chưa bắt (cả trong thread) — gọi một lần, gọi lại vô hại."""
    if logging.getLogRecordFactory() is not _Record:
        logging.setLogRecordFactory(_Record)
    sys.excepthook = _excepthook
    threading.excepthook = _thread_excepthook
