"""Hạn mức YouTube Data API — DÙNG CHUNG giữa hai kênh (24/11/2026).

Hai kênh chạy cùng một project Google (một client OAuth, một API key) nên chung một trần 10.000 đơn vị/ngày,
ngày tính theo giờ Thái Bình Dương (đặt lại lúc 0:00 PT = 17:00 giờ Hàn mùa đông). Kênh Hàn lên 2 video/ngày thì
thứ Bảy (thêm hai video dài) ước ~10.300 đơn vị — vượt trần. Bộ đếm này ghi các lệnh ĐẮT (tải video 1.600, tìm kiếm
100, hình thu nhỏ / thêm vào danh sách phát 50) vào MỘT file chung cho cả hai thư mục kênh trên VM; lệnh đọc 1 đơn vị
không đếm (chừa biên `UPLOAD_CEILING`). Tải video mà vượt trần -> bot giữ video lại, tải sau khi hạn mức đặt lại
(review.retry_quota_waits), giờ công khai vẫn theo khung giờ như thường.

Đây là ƯỚC TÍNH phía mình (giá theo bảng chi phí của YouTube Data API); số thật xem ở Google Cloud Console -> APIs &
Services -> YouTube Data API v3 -> Quotas. Lỗi đọc/ghi file không bao giờ chặn việc đăng."""
import json
import logging
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger(__name__)

COSTS = {"upload": 1600, "search": 100, "thumbnail": 50, "insert": 50}
LIMIT = 10_000
UPLOAD_CEILING = 9_000          # chừa ~1.000 đơn vị cho các lệnh đọc 1 đơn vị (danh sách video, thống kê...)
KEEP_DAYS = 14


def path() -> Path:
    """File đếm chung: YT_QUOTA_FILE, mặc định ~/.local/share/video-agents/yt_quota.json (cùng user trên VM -> cả
    hai thư mục kênh ghi vào một chỗ)."""
    return Path(os.getenv("YT_QUOTA_FILE") or "~/.local/share/video-agents/yt_quota.json").expanduser()


def _pacific(now: datetime = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return now.astimezone(ZoneInfo("America/Los_Angeles"))
    except Exception:                       # máy không có dữ liệu múi giờ (Windows thiếu tzdata): giờ chuẩn PST
        return now.astimezone(timezone(timedelta(hours=-8)))


def quota_day(now: datetime = None) -> str:
    return _pacific(now).strftime("%Y-%m-%d")


def reset_at(now: datetime = None) -> datetime:
    """Lúc hạn mức đặt lại kế tiếp (0:00 giờ Thái Bình Dương), dạng UTC."""
    p = _pacific(now)
    nxt = (p + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return nxt.astimezone(timezone.utc)


def _update(fn):
    """Đọc-sửa-ghi file đếm, có khoá file (hai kênh có thể ghi cùng lúc) trên Linux."""
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a+", encoding="utf-8") as f:
        try:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
        except ImportError:                 # Windows (máy phát triển): không khoá
            pass
        f.seek(0)
        try:
            data = json.loads(f.read() or "{}")
        except ValueError:
            data = {}
        out = fn(data)
        f.seek(0)
        f.truncate()
        f.write(json.dumps(data))
        return out


def _read() -> dict:
    """Chỉ ĐỌC file đếm (khoá đọc): used() / breakdown() trước 03/12/2026 đi qua _update — mỗi lần hỏi là một lần khoá
    ghi + xoá trắng + ghi lại file."""
    try:
        with open(path(), encoding="utf-8") as f:
            try:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_SH)
            except ImportError:
                pass
            return json.loads(f.read() or "{}")
    except FileNotFoundError:
        return {}


_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _caller() -> str:
    """Ai gọi spend: "<kênh>/<module>" (vd "ko/youtube_check") — để biết việc nào ăn hạn mức (01/12/2026: 7 ngày liền
    dùng 5.250-8.900 trên trần 9.000 mà file chỉ có tổng)."""
    try:
        mod = sys._getframe(2).f_globals.get("__name__", "?").rsplit(".", 1)[-1]
    except ValueError:
        mod = "?"
    try:
        from .. import lang
        return f"{lang.code()}/{mod}"
    except Exception:
        return mod


def spend(kind: str, n: int = 1, now: datetime = None) -> None:
    """Ghi n lệnh loại `kind` (COSTS) vào ngày hạn mức hiện tại, kèm phần chia theo kênh / module gọi
    (khoá "by": {ngày: {"vi/youtube_check search": đơn vị}}). Lỗi -> chỉ ghi log."""
    cost = COSTS.get(kind, 1) * n
    day = quota_day(now)
    label = f"{_caller()} {kind}"

    def add(data):
        data[day] = int(data.get(day, 0)) + cost
        by = data.setdefault("by", {})
        by.setdefault(day, {})
        by[day][label] = int(by[day].get(label, 0)) + cost
        days = sorted(k for k in data if _DAY.match(k))
        for old in days[:-KEEP_DAYS]:
            data.pop(old, None)
        for old in [d for d in by if d not in data]:
            by.pop(old, None)
    try:
        _update(add)
    except Exception as exc:
        log.warning("Không ghi được bộ đếm hạn mức YouTube: %s", exc)


def used(now: datetime = None) -> int:
    try:
        return int(_read().get(quota_day(now), 0))
    except Exception as exc:
        log.warning("Không đọc được bộ đếm hạn mức YouTube: %s", exc)
        return 0


def can_upload(now: datetime = None) -> bool:
    return used(now) + COSTS["upload"] <= UPLOAD_CEILING


def breakdown(days: int = 7, now: datetime = None) -> list:
    """[(ngày, tổng, {việc: đơn vị})] của `days` ngày hạn mức gần nhất (mới nhất cuối)."""
    try:
        data = _read()
    except Exception as exc:
        log.warning("Không đọc được bộ đếm hạn mức YouTube: %s", exc)
        return []
    today = quota_day(now)
    keys = [k for k in sorted(data) if _DAY.match(k) and k <= today][-days:]
    return [(k, int(data[k]), dict((data.get("by") or {}).get(k) or {})) for k in keys]


def week_line(now: datetime = None) -> str:
    """Một dòng cho báo cáo tuần: hạn mức 7 ngày (chung hai kênh) và việc nào ăn nhiều nhất."""
    rows = breakdown(7, now)
    if not rows:
        return ""
    peak = max(rows, key=lambda r: r[1])
    by = {}
    for _, _, parts in rows:
        for k, v in parts.items():
            by[k] = by.get(k, 0) + v
    total = sum(by.values())
    top = sorted(by.items(), key=lambda kv: -kv[1])[:4]
    tail = (" — nhiều nhất: " + ", ".join(f"{k} {100 * v / total:.0f}%" for k, v in top)) if total else ""
    return (f"🔌 Hạn mức YouTube API (chung hai kênh, trần {UPLOAD_CEILING:,}/ngày): trung bình"
            f" {sum(r[1] for r in rows) / len(rows):,.0f}/ngày, cao nhất {peak[1]:,} ({peak[0]}){tail}")


if __name__ == "__main__":
    for day, total, parts in breakdown(14):
        print(day, total, ", ".join(f"{k} {v}" for k, v in sorted(parts.items(), key=lambda kv: -kv[1])))
