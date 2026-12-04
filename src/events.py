"""LỊCH SỰ KIỆN (04/12/2026): video số liệu ra ĐÚNG DỊP người xem đang nghĩ tới.

Vì sao: Du thấy số liệu "đều là của các năm trước, người xem có thể sẽ không quan tâm". Một cách làm video có cảm giác
"bây giờ" mà không cần tin nóng: biết trước lịch (Tết / 설날, Ngày Quốc tế Phụ nữ, Ngày Trái Đất, 어버이날, Ngày Dân số
Thế giới…). Trong cửa sổ của một dịp, bảng số hợp với dịp đó được lấy TRƯỚC xoay vòng, ý tưởng khớp dịp được cộng điểm,
và Biên kịch được dặn có thể nối một câu với dịp.

Không tốn quota: không gọi model, không tìm kiếm — chỉ là cấu hình ngày + mã chỉ số. Cùng cơ chế `priority` với chủ đề
tuần (src/themes.py) và chủ đề được yêu cầu (src/topics.py). Mỗi dịp chỉ ưu tiên tới khi đủ `shorts` Shorts khớp dịp (mặc
định 2), để một dịp 10 ngày không chiếm hết kênh. Bài học 03/12 vẫn giữ: dịp chỉ cho THỜI ĐIỂM, góc giữ người xem vẫn
là chi tiết ngược cảm nhận (datatable.story_tension vẫn cộng / trừ điểm như thường).

Cấu hình (channel*.yaml, mục `events`), mỗi dịp:
    key        khoá ngắn                       name   tên dịp như người xem gọi (KHÔNG ghi ngày bằng số — xem hint)
    on         "MM-DD" lặp mỗi năm, hoặc
    dates      ["YYYY-MM-DD", ...] cho dịp theo âm lịch (Tết / 설날 / 추석 đổi ngày mỗi năm)
    lead_days  bắt đầu ưu tiên trước ngày đó bao nhiêu ngày (mặc định 7)   after_days  còn ưu tiên sau ngày đó (mặc định 1)
    shorts     số Shorts khớp dịp thì thôi ưu tiên (mặc định 2)
    wb / owid / kosis / gso   mã chỉ số / slug / mã bảng / khoá bảng lấy trước xoay vòng
    words      từ khoá: ý tưởng có từ này ở tiêu đề / đầu tóm tắt là "khớp dịp"
"""
from datetime import date, datetime, timedelta, timezone

DEFAULT_LEAD = 7
DEFAULT_AFTER = 1
DEFAULT_SHORTS = 2
MATCH_CHARS = 400          # như themes.matches: tiêu đề + phần đầu tóm tắt ("Chỉ số: …"), trước bảng mọi nước


def _tz(cfg: dict):
    return timezone(timedelta(hours=float(((cfg or {}).get("daily") or {}).get("utc_offset_hours", 9))))


def today_of(cfg: dict, now: datetime = None) -> date:
    """Ngày theo giờ của kênh."""
    return (now or datetime.now(timezone.utc)).astimezone(_tz(cfg)).date()


def occurrences(ev: dict, around: date) -> list:
    """Các ngày diễn ra của một dịp quanh `around` (năm trước, năm nay, năm sau — cửa sổ có thể vắt qua năm mới)."""
    days = []
    for d in ev.get("dates") or []:
        try:
            days.append(date.fromisoformat(str(d)))
        except ValueError:
            continue
    on = str(ev.get("on") or "")
    if on:
        try:
            month, day = (int(x) for x in on.split("-"))
            days += [date(y, month, day) for y in (around.year - 1, around.year, around.year + 1)]
        except ValueError:
            pass
    return sorted(set(days))


def window(ev: dict, day: date) -> tuple:
    return (day - timedelta(days=int(ev.get("lead_days", DEFAULT_LEAD))),
            day + timedelta(days=int(ev.get("after_days", DEFAULT_AFTER))))


def active(cfg: dict, today: date = None) -> list:
    """[(dịp, ngày diễn ra)] đang trong cửa sổ ưu tiên."""
    today = today or today_of(cfg)
    out = []
    for ev in (cfg or {}).get("events") or []:
        if not isinstance(ev, dict) or not ev.get("key"):
            continue
        for day in occurrences(ev, today):
            start, end = window(ev, day)
            if start <= today <= end:
                out.append((ev, day))
                break
    return out


def matches(ev: dict, title, summary="") -> bool:
    """Ý tưởng khớp dịp: tiêu đề hoặc phần đầu tóm tắt chứa một từ khoá của dịp (so chữ thường)."""
    text = f"{title or ''} {str(summary or '')[:MATCH_CHARS]}".lower()
    return any(str(w).lower() in text for w in ev.get("words") or [])


def shorts_in_window(con, cfg: dict, ev: dict, day: date) -> int:
    """Số Shorts ĐÃ GỬI DUYỆT từ đầu cửa sổ của dịp mà khớp dịp."""
    start = datetime.combine(window(ev, day)[0], datetime.min.time(), _tz(cfg))
    rows = con.execute("SELECT i.title, i.summary FROM videos v JOIN scripts s ON s.id = v.script_id"
                       " JOIN ideas i ON i.id = s.idea_id WHERE v.script_id IS NOT NULL AND v.tg_message_id IS NOT NULL"
                       " AND v.created_at >= ?", (start.astimezone(timezone.utc).isoformat(timespec="seconds"),))
    return sum(1 for r in rows if matches(ev, r["title"], r["summary"]))


def wanted(con, cfg: dict, today: date = None) -> list:
    """[(dịp, ngày)] đang trong cửa sổ và CÒN thiếu Shorts khớp dịp."""
    return [(ev, day) for ev, day in active(cfg, today)
            if shorts_in_window(con, cfg, ev, day) < int(ev.get("shorts", DEFAULT_SHORTS))]


def _merge(old, new) -> list:
    return list(dict.fromkeys(list(old or []) + list(new or [])))


def with_events(cfg: dict, events: list) -> dict:
    """Bản sao cấu hình: bảng số của các dịp đang ưu tiên lấy TRƯỚC xoay vòng (`priority` của từng nguồn)."""
    if not events:
        return cfg
    src = dict(cfg.get("sources") or {})
    want = {k: _merge([], [x for ev, _ in events for x in ev.get(k) or []]) for k in ("wb", "owid", "kosis", "gso")}
    if want["wb"] and isinstance(src.get("worldbank"), dict):
        wb = dict(src["worldbank"])
        wb["priority"] = _merge(wb.get("priority"), want["wb"])
        for sub in ("races", "world"):
            if isinstance(wb.get(sub), dict):
                wb[sub] = {**wb[sub], "priority": _merge(wb[sub].get("priority"), want["wb"])}
        src["worldbank"] = wb
    for name, key in (("owid", "owid"), ("kosis", "kosis"), ("gso", "gso")):
        if want[key] and isinstance(src.get(name), dict):
            src[name] = {**src[name], "priority": _merge(src[name].get("priority"), want[key])}
    return {**cfg, "sources": src}


def matching(events: list, title, summary=""):
    """(dịp, ngày) đầu tiên mà ý tưởng khớp, hoặc None."""
    return next(((ev, day) for ev, day in events or [] if matches(ev, title, summary)), None)


def hint(ev: dict) -> str:
    """Câu dặn Biên kịch (nối vào "Góc" của ý tưởng). KHÔNG chứa chữ số: "Góc" được tính là nguồn hợp lệ của con số ở
    khâu dựng cảnh (crew.design_scenes) — "8/3" sẽ cho số 8 và 3 lọt cổng chống bịa số."""
    return (f" Video ra đúng dịp {ev.get('name') or ev.get('key')}: có thể nối MỘT câu với dịp này (ở câu mở đầu hoặc câu"
            " kết), gọi dịp bằng TÊN, không ghi ngày tháng bằng số, không nêu nguyên nhân, không thêm số ngoài bảng.")


def weekly_lines(cfg: dict, today: date = None, days: int = 21) -> list:
    """Mục "📅 Dịp sắp tới" của báo cáo tuần: dịp nào bắt đầu được ưu tiên trong `days` ngày tới."""
    today = today or today_of(cfg)
    soon = []
    for ev in (cfg or {}).get("events") or []:
        if not isinstance(ev, dict) or not ev.get("key"):
            continue
        for day in occurrences(ev, today):
            start, end = window(ev, day)
            if end >= today and start <= today + timedelta(days=days):
                soon.append((day, ev))
                break
    if not soon:
        return []
    lines = ["", "📅 Dịp sắp tới (bảng số hợp dịp được lấy trước, ý tưởng khớp dịp được cộng điểm):"]
    for day, ev in sorted(soon, key=lambda p: p[0]):
        codes = ", ".join(str(x) for k in ("wb", "owid", "kosis", "gso") for x in ev.get(k) or [])
        lines.append(f"  • {day:%d/%m} {ev.get('name') or ev['key']} — {codes or 'chưa gắn chỉ số'}")
    return lines
