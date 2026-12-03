"""Kênh liên lạc với Du qua Telegram — gửi kịch bản/video và NHẬN nút bấm duyệt.

Dùng thẳng Bot API qua HTTP (requests) cho nhẹ, không cần thư viện bot:
  - gửi:  sendMessage / sendVideo / sendDocument (kèm nút bấm inline)
  - nhận: getUpdates kiểu "long polling" — bot hỏi Telegram "có gì mới không?" và
          Telegram giữ kết nối tới khi có sự kiện. Không cần mở cổng/webhook trên VM.
"""
import html
import json
import logging
import os
import re
from pathlib import Path

import requests

from .redact import scrub

log = logging.getLogger(__name__)

CAPTION_MAX = 1024       # giới hạn chú thích kèm video/file của Telegram
MESSAGE_MAX = 4096


def chat_id() -> str:
    return str(os.getenv("TELEGRAM_CHAT_ID") or "")


def _call(method: str, files: dict = None, http_timeout: int = 20, **params):
    """Gọi một hàm Bot API. Trả về trường "result" hoặc None nếu lỗi (đã ghi log)."""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        log.warning("Thiếu TELEGRAM_BOT_TOKEN — bỏ qua %s", method)
        return None
    url = f"https://api.telegram.org/bot{token}/{method}"
    params = {k: v for k, v in params.items() if v is not None}
    # chữ gửi Du cũng qua bộ che khoá (src/redact.py): nhiều chỗ gửi nguyên lời báo lỗi {exc}, trong đó có thể có địa chỉ
    # gọi kèm ?key= / ?access_token=
    for k in ("text", "caption"):
        if isinstance(params.get(k), str):
            params[k] = scrub(params[k])
    try:
        if files:
            # Gửi file phải dùng multipart -> các tham số dạng object phải tự đóng JSON
            data = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list))
                        else str(v).lower() if isinstance(v, bool) else v)
                    for k, v in params.items()}
            r = requests.post(url, data=data, files=files, timeout=http_timeout)
        else:
            r = requests.post(url, json=params, timeout=http_timeout)
        body = r.json()
        if not body.get("ok"):
            _log_level(method)("Telegram %s lỗi: %s", method, body.get("description"))
            return None
        return body.get("result")
    except Exception as exc:
        # KHÔNG in exc nguyên văn kèm URL: URL chứa token của bot
        _log_level(method)("Telegram %s lỗi kết nối: %s", method, type(exc).__name__)
        return None


def _log_level(method: str):
    """getUpdates (bot hỏi tin mới mỗi vài chục giây) gặp mạng chập chờn là chuyện thường — vòng lặp tự hỏi lại ngay;
    ghi CẢNH BÁO để nhật ký lỗi thật không bị lấp (24/11/2026: 18 dòng ERROR/30 giờ toàn là loại này)."""
    return log.warning if method == "getUpdates" else log.error


def keyboard(rows: list) -> dict:
    """[[("✅ Duyệt", "ok:3"), ("❌ Loại", "no:3")]] -> cấu trúc nút bấm inline."""
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row]
                                for row in rows]}


def send_message(text: str, buttons: list = None, as_html: bool = False,
                 reply_to: int = None):
    """Gửi tin nhắn chữ. Trả về message_id (truthy) hoặc None nếu không gửi được."""
    if not chat_id():
        log.warning("Thiếu TELEGRAM_CHAT_ID — không gửi được")
        return None
    limit = MESSAGE_MAX - 96
    res = _call("sendMessage", chat_id=chat_id(), text=cut_html(text, limit) if as_html else text[:limit],
                disable_web_page_preview=True,
                parse_mode="HTML" if as_html else None,
                reply_markup=keyboard(buttons) if buttons else None,
                reply_to_message_id=reply_to)
    if res is None and as_html:
        # Telegram từ chối HTML (thẻ lạ trong chữ do model viết...): gửi lại dạng chữ thường — thà mất định dạng còn hơn
        # mất tin (gói đăng thủ công / TikTok)
        plain = html.unescape(re.sub(r"<[^>]+>", "", text))
        res = _call("sendMessage", chat_id=chat_id(), text=plain[:limit], disable_web_page_preview=True,
                    reply_markup=keyboard(buttons) if buttons else None, reply_to_message_id=reply_to)
    return res["message_id"] if res else None


_TAG = re.compile(r"<(/?)([a-zA-Z-]+)[^>]*>")


def cut_html(text: str, limit: int) -> str:
    """Cắt tin HTML về `limit` ký tự mà không làm đứt thẻ / ký tự thoát (03/12/2026: cắt thô "[:4000]" giữa
    <code>…</code> của mô tả dài -> Telegram trả 400, tin gói đăng bị rớt). Thẻ còn mở thì đóng lại."""
    if len(text) <= limit:
        return text
    cut = text[:limit - 40]                                   # chừa chỗ cho các thẻ đóng
    cut = re.sub(r"<[^>]*$", "", cut)                         # thẻ bị cắt dở
    cut = re.sub(r"&[#a-zA-Z0-9]*$", "", cut)                 # ký tự thoát bị cắt dở (&amp; -> &am)
    stack = []
    for m in _TAG.finditer(cut):
        name = m.group(2).lower()
        if m.group(1):
            if name in stack:
                stack = stack[:len(stack) - 1 - stack[::-1].index(name)]
        else:
            stack.append(name)
    return cut + "…" + "".join(f"</{t}>" for t in reversed(stack))


def split_text(text: str, limit: int = MESSAGE_MAX - 96) -> list:
    """Cắt tin dài thành nhiều tin ở chỗ xuống dòng (ưu tiên dòng trống — ranh giới giữa hai mục báo cáo). Dòng nào
    tự nó dài quá thì cắt cứng."""
    parts, cur = [], ""
    for para in str(text or "").split("\n\n"):
        block = para if not cur else "\n\n" + para
        if len(cur) + len(block) <= limit:
            cur += block
            continue
        if cur:
            parts.append(cur)
            cur = ""
        for line in para.split("\n"):
            piece = line if not cur else "\n" + line
            if len(cur) + len(piece) <= limit:
                cur += piece
                continue
            if cur:
                parts.append(cur)
            while len(line) > limit:
                parts.append(line[:limit])
                line = line[limit:]
            cur = line
    if cur.strip():
        parts.append(cur)
    return parts or [""]


def send_long(text: str):
    """Gửi tin có thể dài hơn giới hạn Telegram (báo cáo tuần ~7.000 ký tự, đo 29/11/2026 — trước đó phần cuối bị
    cắt mất). Trả message_id tin cuối, hoặc None nếu có tin không gửi được."""
    last = None
    for part in split_text(text):
        last = send_message(part)
        if not last:
            return None
    return last


def _send_file(method: str, field: str, path: Path, caption: str, buttons: list, **extra):
    if not chat_id():
        log.warning("Thiếu TELEGRAM_CHAT_ID — không gửi được")
        return None
    with open(path, "rb") as fh:
        res = _call(method, files={field: (Path(path).name, fh)}, http_timeout=180,
                    chat_id=chat_id(), caption=(caption or "")[:CAPTION_MAX],
                    reply_markup=keyboard(buttons) if buttons else None, **extra)
    return res["message_id"] if res else None


def send_video(path: Path, caption: str = "", buttons: list = None):
    """Gửi video xem được ngay trong Telegram (để duyệt). Trả về message_id."""
    return _send_file("sendVideo", "video", path, caption, buttons, supports_streaming=True)


def send_photo(path: Path, caption: str = "", buttons: list = None, reply_to: int = None):
    """Gửi ẢNH (xem trước bài viết Facebook). Trả về message_id."""
    return _send_file("sendPhoto", "photo", path, caption, buttons, reply_to_message_id=reply_to)


def send_document(path: Path, caption: str = "", buttons: list = None):
    """Gửi FILE GỐC (Telegram không nén lại) — dùng khi Du cần tải về để tự đăng."""
    return _send_file("sendDocument", "document", path, caption, buttons)


def download_file(file_id: str, dest: Path) -> Path:
    """Tải một file từ Telegram về đĩa (vd tin nhắn thoại Du tự thu để lồng tiếng thật cho video).
    Không in URL chứa token vào log nếu lỗi."""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("Thiếu TELEGRAM_BOT_TOKEN")
    info = _call("getFile", file_id=file_id)
    file_path = (info or {}).get("file_path")
    if not file_path:
        raise RuntimeError("Telegram không trả đường dẫn file")
    url = f"https://api.telegram.org/file/bot{token}/{file_path}"
    try:
        r = requests.get(url, timeout=120)
        r.raise_for_status()
    except Exception as exc:
        raise RuntimeError(f"Tải file Telegram lỗi ({type(exc).__name__})") from None
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return dest


def get_updates(offset: int = 0, timeout: int = 50):
    """Lấy sự kiện mới (nút bấm, tin nhắn). None = lỗi mạng, [] = không có gì mới."""
    # timeout = số giây Telegram giữ kết nối chờ sự kiện; HTTP phải chờ lâu hơn thế
    return _call("getUpdates", http_timeout=timeout + 15, offset=offset, timeout=timeout,
                 allowed_updates=["callback_query", "message"])


def answer_callback(callback_id: str, text: str = "") -> None:
    """Tắt vòng xoay "đang tải" trên nút vừa bấm, kèm một dòng thông báo nhỏ."""
    _call("answerCallbackQuery", callback_query_id=callback_id, text=text[:190])


def clear_buttons(message_id: int) -> None:
    """Gỡ nút khỏi tin nhắn đã xử lý xong — tránh bấm nhầm lần hai."""
    _call("editMessageReplyMarkup", chat_id=chat_id(), message_id=message_id,
          reply_markup={"inline_keyboard": []})


def delete_message(message_id) -> None:
    """Xoá một tin trong cuộc trò chuyện (vd tin Du gửi có chứa token). Lỗi thì bỏ qua."""
    if message_id:
        _call("deleteMessage", chat_id=chat_id(), message_id=message_id)


def code(text: str) -> str:
    """Bọc chữ trong <code> (chế độ HTML): trên điện thoại chạm một cái là copy."""
    return f"<code>{html.escape(str(text))}</code>"


def format_script_message(idea: dict, script: dict, factcheck: dict) -> str:
    hooks = "\n".join(f"  {i+1}. {h}" for i, h in enumerate(script.get("hooks", [])))
    scenes = "\n".join(
        f"  🎬 {s['voice']}\n     [{s['visual']}]" for s in script.get("scenes", [])
    )
    fc = "✅ Kiểm chứng ĐẠT" if factcheck.get("pass") else "⚠️ Có điểm chưa kiểm chứng được"
    fails = [v for v in factcheck.get("verdicts", []) if not v.get("ok")]
    fc_detail = "\n".join(f"  ⚠️ {v['claim']} — {v['note']}" for v in fails)
    return (
        f"📝 {idea['title']}\n"
        f"📐 Góc: {idea['angle']}\n"
        f"🔗 Nguồn: {idea['source_url']}\n\n"
        f"HOOK (chọn 1):\n{hooks}\n\n"
        f"KỊCH BẢN:\n{scenes}\n\n"
        f"{fc}\n{fc_detail}"
    )
