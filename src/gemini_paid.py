"""KHOÁ GEMINI TRẢ PHÍ làm lớp dự phòng CUỐI (01/12/2026, Du: "tận dụng hệ sinh thái Google AI Pro").

Gói Google AI Pro của Du KHÔNG tăng hạn mức Gemini API (hạn mức cao hơn chỉ có trong giao diện web AI Studio — trang
chính thức aistudio.google.com/docs/google-ai-plans), nhưng có **$10 tín dụng Google Cloud mỗi tháng** (Google
Developer Program premium; mỗi đợt còn hạn 12 tháng) dùng được cho MỌI key Gemini API trả phí. Muốn nhận: AI Studio ->
"Claim free API credits" -> gắn Cloud Billing kiểu TRẢ TRƯỚC (mua tối thiểu $5 — thành số dư, không phải phí) -> key
của project đó lên Tier 1. Hết số dư thì key ngừng (HTTP 402) và KHÔNG tự trừ thẻ trừ khi bật tự nạp: trần chi tiêu
cứng có sẵn.

Dự án dùng key đó (`.env` GEMINI_API_KEY_PAID) CHỈ khi model miễn phí hết hạn mức NGÀY (Biên kịch 20 lượt/ngày, TTS
~15 lượt/ngày — đo 11-19/11), không dùng khi model miễn phí chỉ quá tải tạm thời:
  - crew._run_single_task: mục "<model>@paid" trong chuỗi model chỉ được thử sau khi chính <model> miễn phí hết hạn
    mức ngày (Biên kịch không phải lùi về bản lite viết kém — 0/8 bản đạt, đo 19/11);
  - audio.tts.synth: mọi model TTS miễn phí cạn -> đọc bằng key trả phí, khỏi chờ lượt chạy bù buổi chiều.
Hai lớp an toàn: trần số lượt gọi trả phí mỗi ngày + mỗi tháng (GEMINI_PAID_DAILY_MAX 40, GEMINI_PAID_MONTHLY_MAX 300, CHUNG hai kênh — một file đếm
như hạn mức YouTube) và số dư trả trước. Gặp 402 / "prepayment" -> ngừng dùng key tới hết ngày, báo Du mỗi ngày một lần.
Chưa có key -> mọi thứ chạy như trước.
"""
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

ENV = "GEMINI_API_KEY_PAID"
SUFFIX = "@paid"
# Du xin "đặt hạn mức để không phát sinh chi phí" (01/12/2026): ước một lượt Biên kịch ~1 xu, một lượt TTS ~1-3 xu
# -> 300 lượt/tháng ≈ dưới $10 tín dụng hằng tháng. Trần THẬT là số dư trả trước + trần chi tiêu tháng trên AI Studio;
# đây là lớp phía code để dây chuyền tự dừng dùng key trả phí trước khi chạm các trần đó.
DEFAULT_DAILY_MAX = 40
DEFAULT_MONTHLY_MAX = 300
# Dấu hiệu HẾT TIỀN thật. KHÔNG có chữ "billing" trơn: lời báo 429 (quá tải phút / hết hạn mức) tiêu chuẩn của Gemini
# là "You exceeded your current quota, please check your plan and billing details" — khớp "billing" từng tắt oan key
# trả phí cả ngày (kiểm tra 03/12/2026). "402" phải đứng riêng (không phải mảnh của mã / mốc giờ).
DEPLETED = re.compile(r"(?<![\w.])402(?![\w.])|PAYMENT_REQUIRED|prepayment|credits are depleted"
                      r"|billing account (?:is |has been )?(?:disabled|closed|not active|inactive|suspended)", re.I)


def key() -> str:
    return (os.getenv(ENV) or "").strip()


def path() -> Path:
    """File đếm chung hai kênh (cùng user trên VM): GEMINI_PAID_FILE, mặc định ~/.local/share/video-agents/."""
    return Path(os.getenv("GEMINI_PAID_FILE") or "~/.local/share/video-agents/gemini_paid.json").expanduser()


def _day(now: datetime = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")


def _update(fn):
    """Đọc-sửa-ghi file đếm có khoá file (Linux); lỗi đọc/ghi không bao giờ chặn việc chạy."""
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a+", encoding="utf-8") as f:
        try:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
        except ImportError:
            pass
        f.seek(0)
        try:
            data = json.loads(f.read() or "{}")
        except ValueError:
            data = {}
        out = fn(data)
        f.seek(0)
        f.truncate()
        f.write(json.dumps(data, ensure_ascii=False))
        return out


def _read() -> dict:
    """Đọc file đếm với khoá ĐỌC: _update ghi đè tại chỗ (truncate rồi write) — đọc không khoá đúng lúc đó ra "{}" và
    tưởng hôm nay chưa gọi lượt nào (vượt trần)."""
    try:
        with open(path(), encoding="utf-8") as f:
            try:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_SH)
            except ImportError:
                pass
            return json.loads(f.read() or "{}")
    except (OSError, ValueError):
        return {}


def daily_max() -> int:
    try:
        return int(os.getenv("GEMINI_PAID_DAILY_MAX") or DEFAULT_DAILY_MAX)
    except ValueError:
        return DEFAULT_DAILY_MAX


def monthly_max() -> int:
    try:
        return int(os.getenv("GEMINI_PAID_MONTHLY_MAX") or DEFAULT_MONTHLY_MAX)
    except ValueError:
        return DEFAULT_MONTHLY_MAX


def used(now: datetime = None) -> int:
    return int((_read().get("calls") or {}).get(_day(now), 0))


def used_month(now: datetime = None, data: dict = None) -> int:
    month = _day(now)[:7]
    calls = ((_read() if data is None else data).get("calls") or {})
    return sum(int(v) for d, v in calls.items() if d.startswith(month))


def available(now: datetime = None) -> bool:
    """Có key, hôm nay chưa báo hết tiền, chưa chạm trần lượt gọi ngày / tháng."""
    if not key():
        return False
    data = _read()
    if data.get("depleted") == _day(now):
        return False
    return (int((data.get("calls") or {}).get(_day(now), 0)) < daily_max()
            and used_month(now, data) < monthly_max())


def record(kind: str, now: datetime = None) -> None:
    """Ghi một lượt gọi trả phí (kind: writer | tts | llm) — báo cáo tuần đếm từ đây."""
    day = _day(now)

    def add(data):
        calls = data.setdefault("calls", {})
        calls[day] = int(calls.get(day, 0)) + 1
        kinds = data.setdefault("kinds", {}).setdefault(day, {})
        kinds[kind] = int(kinds.get(kind, 0)) + 1
        for d in sorted(calls)[:-60]:                    # giữ 60 ngày
            calls.pop(d, None)
            data["kinds"].pop(d, None)
    try:
        _update(add)
    except OSError as exc:
        log.warning("Không ghi được bộ đếm Gemini trả phí: %s", exc)


def is_depleted(text) -> bool:
    """Lời báo lỗi của key trả phí có phải "hết số dư / thanh toán hỏng" không (429 quá tải thường thì KHÔNG)."""
    return bool(DEPLETED.search(str(text or "")))


def mark_depleted(now: datetime = None, notify: bool = True) -> None:
    """Key trả phí hết tiền / lỗi thanh toán: ngừng dùng tới hết ngày, báo Du (mỗi ngày một lần)."""
    day = _day(now)

    def mark(data):
        first = data.get("depleted") != day
        data["depleted"] = day
        return first
    try:
        first = _update(mark)
    except OSError:
        first = True
    log.warning("Key Gemini trả phí báo hết tiền / lỗi thanh toán — ngừng dùng tới hết ngày")
    if first and notify:
        try:
            from . import telegram_bot as tg
            tg.send_message("💳 Key Gemini trả phí (tín dụng Google AI Pro) báo HẾT số dư / lỗi thanh toán — hôm nay"
                            " dây chuyền chỉ chạy bằng hạn mức miễn phí. Xem số dư: AI Studio -> Billing / Spend."
                            " Tín dụng $10 của tháng sau tự cộng vào (nếu đã bật Auto-apply).")
        except Exception as exc:
            log.warning("Không báo được Du qua Telegram: %s", exc)


def week_line(now: datetime = None) -> str:
    """Một dòng cho báo cáo tuần: lượt gọi trả phí 7 ngày qua (cả hai kênh)."""
    from datetime import timedelta
    if not key():
        return ""
    now = now or datetime.now(timezone.utc)
    days = {(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)}
    data = _read()
    total = sum(int(v) for d, v in (data.get("calls") or {}).items() if d in days)
    kinds = {}
    for d, ks in (data.get("kinds") or {}).items():
        if d in days:
            for k, v in ks.items():
                kinds[k] = kinds.get(k, 0) + int(v)
    detail = ", ".join(f"{k} {v}" for k, v in sorted(kinds.items()))
    return (f"💳 Gemini trả phí (tín dụng AI Pro, cả hai kênh): {total} lượt 7 ngày qua"
            + (f" ({detail})" if detail else "")
            + f"; tháng này {used_month(now, data)}/{monthly_max()} lượt, trần {daily_max()} lượt/ngày.")


def paid_variant(model: str) -> str:
    return model + SUFFIX


def split(model: str) -> tuple:
    """"gemini/x@paid" -> ("gemini/x", True)."""
    return (model[:-len(SUFFIX)], True) if model.endswith(SUFFIX) else (model, False)
