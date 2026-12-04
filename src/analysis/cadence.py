"""So sánh NHỊP ĐĂNG: giai đoạn trước / sau ngày đổi số Shorts mỗi ngày (daily.cadence_since).

Du yêu cầu 05/12/2026: kênh Hàn giữ 2 Shorts/ngày (từ 25/11) qua hai lượt đo Chủ nhật 06/12 và 13/12, rồi tổng kết
(daily.cadence_review = ngày bắt đầu đưa mục này vào báo cáo tuần) bằng 4 chỉ số giữa hai giai đoạn:

1. lượt xem 48 GIỜ ĐẦU của mỗi video (tính từ lúc công khai thật — snippet.publishedAt, không phải lúc tải lên);
2. TỔNG lượt xem Shorts mỗi ngày của cả kênh;
3. tỷ lệ GIỮ CHÂN: % lượt xem qua được vài giây đầu (engagedViews / views) và % thời lượng xem trung bình;
4. số video BÙNG NỔ mỗi tuần: lượt xem 7 ngày đầu >= 2,5 lần trung vị của kênh và >= 300 (cùng ngưỡng agent Tăng
   trưởng — growth.BREAKOUT_RATIO / BREAKOUT_MIN_VIEWS).

Số theo ngày lấy từ YouTube Analytics: ngày tính theo giờ Thái Bình Dương (PT), trễ 2-3 ngày. Cửa sổ N giờ đầu = CẢ ngày
công khai (mọi lượt của ngày đó đều xảy ra sau lúc công khai) + các ngày trọn + PHẦN của ngày cuối chia theo số giờ (giả
định lượt xem đều trong ngày cuối — lúc đó video đã qua đỉnh nên sai số nhỏ). Video chưa đủ số liệu cho cả cửa sổ thì bỏ.
Mẫu nhỏ (vài chục video) -> báo cáo ghi rõ số video mỗi nhóm; chỉ báo số, không tự đổi nhịp đăng.

    python -m src.analysis.cadence     # in bảng so sánh ngay (không gửi Telegram) — CHANNEL_CONFIG chọn kênh
"""
import logging
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

log = logging.getLogger("cadence")

PT = ZoneInfo("America/Los_Angeles")
ANALYTICS_LAG_DAYS = 3        # ngày PT gần nhất coi là đã đủ số
WINDOW_48H = 48.0
WINDOW_7D = 7 * 24.0


# ------------------------------------------------------------------ tính toán thuần (có test)
def window_views(daily: dict, public_at: datetime, hours: float, last_complete: date):
    """Lượt xem trong `hours` giờ đầu kể từ `public_at` (UTC), từ lượt xem theo ngày PT {date: views}.
    None nếu ngày cuối của cửa sổ chưa có đủ số (sau `last_complete`)."""
    start = public_at.astimezone(PT)
    end = start + timedelta(hours=hours)
    if end.date() > last_complete:
        return None
    total, d = 0.0, start.date()
    while d <= end.date():
        views = float(daily.get(d, 0) or 0)
        if d == end.date() and d != start.date():
            day_start = datetime(d.year, d.month, d.day, tzinfo=PT)
            total += views * (end - day_start).total_seconds() / 86400.0     # phần đầu của ngày cuối
        else:
            total += views              # ngày công khai: mọi lượt đều sau lúc công khai; ngày giữa: trọn ngày
        d += timedelta(days=1)
    return total


def _median(xs: list):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    mid = len(xs) // 2
    return xs[mid] if len(xs) % 2 else (xs[mid - 1] + xs[mid]) / 2


def _mean(xs: list):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def summarize(videos: list, channel_daily: dict, since: date, last_complete: date, utc_offset: float = 9) -> dict:
    """videos: [{"id", "public_at" (datetime UTC), "v48", "v7d", "engaged_pct", "avg_view_pct"}].
    channel_daily: {date PT: lượt xem Shorts cả kênh}. Trả về {"before": {...}, "after": {...}, "threshold": ...}.
    Giai đoạn chia theo NGÀY CỦA KÊNH (giờ địa phương, daily.utc_offset_hours): video 12:00 giờ Hàn 25/11 là 19:00
    giờ Thái Bình Dương 24/11 — chia theo ngày PT thì nó rơi nhầm vào giai đoạn trước."""
    local = lambda v: (v["public_at"].astimezone(timezone.utc) + timedelta(hours=utc_offset)).date()
    from ..growth import BREAKOUT_MIN_VIEWS, BREAKOUT_RATIO
    week_views = [v["v7d"] for v in videos if v.get("v7d") is not None]
    base = _median(week_views)
    threshold = max(BREAKOUT_RATIO * base, BREAKOUT_MIN_VIEWS) if base else None
    out = {"threshold": threshold, "median_7d": base}
    for key, group in (("before", [v for v in videos if local(v) < since]),
                       ("after", [v for v in videos if local(v) >= since])):
        if not group:
            out[key] = None
            continue
        first = min(local(v) for v in group)
        last_pub = max(local(v) for v in group)
        # ngày của giai đoạn: từ video đầu tới hết giai đoạn (giai đoạn sau: tới ngày PT đã đủ số gần nhất)
        end = (since - timedelta(days=1)) if key == "before" else last_complete
        days = [first + timedelta(days=i) for i in range((end - first).days + 1)]
        ch = [channel_daily[d] for d in days if d in channel_daily]
        pub_days = (last_pub - first).days + 1
        judged = [v for v in group if v.get("v7d") is not None]
        outliers = [v for v in judged if threshold is not None and v["v7d"] >= threshold]
        judged_days = ((max(local(v) for v in judged) - first).days + 1) if judged else 0
        out[key] = {
            "n": len(group), "first": first, "end": end, "per_day": len(group) / pub_days,
            "v48_median": _median([v.get("v48") for v in group]), "v48_mean": _mean([v.get("v48") for v in group]),
            "n48": sum(1 for v in group if v.get("v48") is not None),
            "channel_per_day": _mean(ch), "channel_days": len(ch),
            "engaged_median": _median([v.get("engaged_pct") for v in group]),
            "apv_median": _median([v.get("avg_view_pct") for v in group]),
            "n_ret": sum(1 for v in group if v.get("engaged_pct") is not None),
            "outliers": len(outliers), "judged": len(judged),
            "outliers_per_week": (len(outliers) / (judged_days / 7.0)) if judged_days else None,
            "outlier_ids": [v["id"] for v in outliers],
        }
    return out


def report_lines(res: dict, since: date, per_day_cfg: int) -> list:
    """Mục "Nhịp đăng" của báo cáo tuần (tiếng Việt — báo cáo tuần là cho Du)."""
    b, a = res.get("before"), res.get("after")
    if not b or not a:
        return []
    n0 = lambda x, d=0: "—" if x is None else f"{x:,.{d}f}".replace(",", "#").replace(".", ",").replace("#", ".")
    pct = lambda x: "—" if x is None else f"{x:.0f}%"
    def per_week(g):
        return "—" if g["outliers_per_week"] is None else n0(g["outliers_per_week"], 1)
    lines = [
        f"📅 NHỊP ĐĂNG — tổng kết trước / sau {since.strftime('%d/%m')} ({per_day_cfg} Short/ngày từ ngày đó)",
        f"  Trước: {b['n']} Shorts, {b['first'].strftime('%d/%m')}–{b['end'].strftime('%d/%m')} (thực tế"
        f" {n0(b['per_day'], 1)}/ngày) · Sau: {a['n']} Shorts, {a['first'].strftime('%d/%m')}–"
        f"{a['end'].strftime('%d/%m')} ({n0(a['per_day'], 1)}/ngày)",
        f"  1. Lượt xem 48 giờ đầu mỗi video (trung vị / trung bình): trước {n0(b['v48_median'])} / {n0(b['v48_mean'])}"
        f" ({b['n48']} video) · sau {n0(a['v48_median'])} / {n0(a['v48_mean'])} ({a['n48']} video)",
        f"  2. Tổng lượt xem Shorts cả kênh mỗi ngày (trung bình): trước {n0(b['channel_per_day'])}"
        f" ({b['channel_days']} ngày) · sau {n0(a['channel_per_day'])} ({a['channel_days']} ngày)",
        f"  3. Giữ chân (trung vị): qua vài giây đầu trước {pct(b['engaged_median'])} · sau {pct(a['engaged_median'])};"
        f" % thời lượng xem trước {pct(b['apv_median'])} · sau {pct(a['apv_median'])}"
        f" ({b['n_ret']} / {a['n_ret']} video có số)",
        f"  4. Video bùng nổ (7 ngày đầu ≥ {n0(res['threshold'])} lượt = 2,5 lần trung vị {n0(res['median_7d'])}):"
        f" trước {b['outliers']}/{b['judged']} video ({per_week(b)}/tuần) · sau {a['outliers']}/{a['judged']} video"
        f" ({per_week(a)}/tuần)" + (f" — #{', #'.join(map(str, b['outlier_ids'] + a['outlier_ids']))}"
                                    if b["outlier_ids"] or a["outlier_ids"] else ""),
    ]
    notes = []
    if min(b["n48"], a["n48"]) < 8:
        notes.append("mẫu nhỏ (< 8 video một nhóm): chênh dưới ~30% coi như chưa khác")
    notes.append("tổng lượt xem/ngày còn tăng theo số video tích luỹ của kênh — so cùng chiều với chỉ số 1 trước khi kết"
                 " luận")
    lines.append("  Lưu ý: " + "; ".join(notes) + ". Chỉ báo số, không tự đổi nhịp đăng (daily.videos_per_day).")
    return lines


# ------------------------------------------------------------------ lấy số từ YouTube
def _daily_views(token: str, start: date, end: date, video_id: str = None) -> dict:
    """{ngày PT: lượt xem} của một video, hoặc Shorts của cả kênh (video_id None)."""
    from ..publish import youtube
    params = dict(startDate=start.isoformat(), endDate=end.isoformat(), metrics="views", sort="day")
    if video_id:
        data = youtube._report(token, dimensions="day", filters=f"video=={video_id}", **params)
        return {date.fromisoformat(r[0]): int(float(r[1] or 0)) for r in data.get("rows") or []}
    try:
        data = youtube._report(token, dimensions="day,creatorContentType", **params)
        out = {}
        for r in data.get("rows") or []:
            if str(r[1]).lower().replace("_", "") == "shorts":
                d = date.fromisoformat(r[0])
                out[d] = out.get(d, 0) + int(float(r[2] or 0))
        return out
    except Exception as exc:             # API không nhận chiều creatorContentType -> cả kênh (kênh gần như chỉ có Shorts)
        log.info("Lượt xem theo ngày tách Shorts lỗi (%s) — dùng cả kênh", exc)
        data = youtube._report(token, dimensions="day", **params)
        return {date.fromisoformat(r[0]): int(float(r[1] or 0)) for r in data.get("rows") or []}


def _public_times(token: str, ids: list) -> dict:
    """{youtube_id: lúc công khai (UTC)} từ snippet.publishedAt (video hẹn giờ: lúc chuyển sang công khai)."""
    import requests
    from ..publish import youtube
    out = {}
    for i in range(0, len(ids), 50):
        r = requests.get(f"{youtube.API_URL}/videos", timeout=30, headers={"Authorization": f"Bearer {token}"},
                         params={"part": "snippet,status", "id": ",".join(ids[i:i + 50])})
        r.raise_for_status()
        for it in r.json().get("items") or []:
            if (it.get("status") or {}).get("privacyStatus") != "public":
                continue
            out[it["id"]] = datetime.fromisoformat(it["snippet"]["publishedAt"].replace("Z", "+00:00"))
    return out


def collect(rows: list, token: str, now: datetime) -> tuple:
    """rows = weekly.build_rows (Shorts có kịch bản + lần đo gần nhất). Trả về (videos, channel_daily, last_complete)."""
    last_complete = now.astimezone(PT).date() - timedelta(days=ANALYTICS_LAG_DAYS)
    shorts = [r for r in rows if r.get("script_id") and r.get("youtube_id")]
    public = _public_times(token, [r["youtube_id"] for r in shorts])
    videos = []
    for r in shorts:
        at = public.get(r["youtube_id"])
        if not at:
            continue
        start = at.astimezone(PT).date()
        try:
            daily = _daily_views(token, start, min(start + timedelta(days=8), last_complete), r["youtube_id"])
        except Exception as exc:
            log.warning("Lượt xem theo ngày của video #%s lỗi: %s", r.get("id"), exc)
            continue
        videos.append({"id": r["id"], "public_at": at,
                       "v48": window_views(daily, at, WINDOW_48H, last_complete),
                       "v7d": window_views(daily, at, WINDOW_7D, last_complete),
                       "engaged_pct": r.get("engaged_pct"), "avg_view_pct": r.get("avg_view_pct")})
    channel_daily = {}
    if videos:
        first = min(v["public_at"].astimezone(PT).date() for v in videos)
        channel_daily = _daily_views(token, first, last_complete)
    return videos, channel_daily, last_complete


def section(cfg: dict, rows: list, token: str, now: datetime = None) -> list:
    """Mục báo cáo tuần — chỉ từ ngày daily.cadence_review (tổng kết Du hẹn) trở đi, khi có token Analytics."""
    d = cfg.get("daily") or {}
    since, review = d.get("cadence_since"), d.get("cadence_review")
    now = now or datetime.now(timezone.utc)
    if not (since and review and token) or now.date() < date.fromisoformat(str(review)):
        return []
    videos, channel_daily, last_complete = collect(rows, token, now)
    res = summarize(videos, channel_daily, date.fromisoformat(str(since)), last_complete,
                    float(d.get("utc_offset_hours", 9)))
    return report_lines(res, date.fromisoformat(str(since)), int(d.get("videos_per_day", 1)))


def main():
    """In bảng so sánh ngay (bỏ qua mốc cadence_review) — không ghi DB, không gửi Telegram."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    from dotenv import load_dotenv
    load_dotenv(".env")
    from .. import db
    from ..main import load_config
    from ..publish import youtube
    from .weekly import build_rows, published_videos
    cfg = load_config()
    d = cfg.get("daily") or {}
    if not d.get("cadence_since"):
        sys.exit("Kênh này không đặt daily.cadence_since — không có gì để so.")
    now = datetime.now(timezone.utc)
    con = db.connect()
    rows = build_rows(con, published_videos(con), now)
    videos, channel_daily, last_complete = collect(rows, youtube.access_token(), now)
    since = date.fromisoformat(str(d["cadence_since"]))
    res = summarize(videos, channel_daily, since, last_complete, float(d.get("utc_offset_hours", 9)))
    lines = report_lines(res, since, int(d.get("videos_per_day", 1)))
    print("\n".join(lines) or "Chưa đủ video ở cả hai giai đoạn.")


if __name__ == "__main__":
    main()
