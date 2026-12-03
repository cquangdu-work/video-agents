"""Agent TIKTOK (kênh Hàn, nâng cấp 01/12/2026) — mỗi Chủ nhật đọc số liệu video TikTok qua Display API (`video.list`).

Vì sao tách điều kiện quyền: token ban đầu của kênh Hàn chỉ xin `user.info.basic,video.upload` (đẩy nháp vào hộp thư).
Khi bật thêm Display API (`video.list`) trong app Sandbox TikTok và cấp lại bằng `/tiktok stats`, agent này tự hoạt động:
  - đo lượt xem, lượt thích, bình luận, chia sẻ và thời lượng từng bài đã đăng trên TikTok;
  - theo dõi điều kiện Creator Rewards (100.000 lượt xem / 30 ngày, số bài ≥ 60 giây);
  - học sở thích người xem TikTok (`learning.update_preferences`, key `tk_preferences`) và phát hiện bài đột biến
    (`growth.apply_breakouts`).
Chưa có quyền `video.list` -> tự nghỉ, không báo lỗi.
"""
import logging
from datetime import datetime, timezone

from .analysis import learned as store
from .utils import norm_title, similarity

log = logging.getLogger("tk_insights")

STORE_KEY = "tiktok"
MAX_AGE_DAYS = 60


def _data() -> dict:
    try:
        d = store.load_learned().get(STORE_KEY)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save(d: dict) -> None:
    store.set_learned(STORE_KEY, d)   # đọc-sửa-ghi trong khoá; file hỏng thì báo lỗi


def _vn(n) -> str:
    return f"{int(round(float(n or 0))):,}".replace(",", ".")


def match_db_videos(con, items: list, now: datetime) -> list:
    """Ghép các bài đọc từ TikTok với bảng `videos` của kênh (so tiêu đề chuẩn hoá) để học theo mảng / dạng video."""
    db_rows = con.execute("SELECT id, script_id, title FROM videos WHERE script_id IS NOT NULL"
                          " AND status IN ('approved', 'publishing', 'published') ORDER BY id DESC LIMIT 120").fetchall()
    candidates = [(r["id"], r["script_id"], r["title"], norm_title(r["title"] or "")) for r in db_rows]
    out, used_ids = [], set()
    for it in items:
        created = int(it.get("create_time") or 0)
        age = (now.timestamp() - created) / 86400 if created else 0.0
        if age < 0 or age > MAX_AGE_DAYS:
            continue
        raw_title = str(it.get("title") or "").splitlines()[0].strip()
        nt = norm_title(raw_title)
        best_vid, best_sid, best_sim = None, None, 0.0
        for vid, sid, db_title, db_nt in candidates:
            if vid in used_ids or not nt or not db_nt:
                continue
            sim = 1.0 if (nt == db_nt or nt in db_nt or db_nt in nt) else similarity(raw_title, db_title)
            if sim > best_sim:
                best_vid, best_sid, best_sim = vid, sid, sim
        views = int(it.get("view_count") or 0)
        likes = int(it.get("like_count") or 0)
        comments = int(it.get("comment_count") or 0)
        shares = int(it.get("share_count") or 0)
        dur = float(it.get("duration") or 0)
        row = {
            "tiktok_id": str(it.get("id") or ""),
            "id": best_vid if best_sim >= 0.5 else None,
            "script_id": best_sid if best_sim >= 0.5 else None,
            "title": raw_title[:80] or str(it.get("id") or ""),
            "age_days": round(age, 2),
            "duration": dur,
            "views": views,
            "interactions": likes + comments + shares,
            "shares": shares,
        }
        if row["id"] is not None:
            used_ids.add(row["id"])
        out.append(row)
    return out


def update(con, cfg: dict, now: datetime = None, fetch=None) -> list:
    """Chạy trong lượt Phân tích Chủ nhật khi kênh bật TikTok."""
    from . import growth, learning
    from .publish import tiktok
    if not ((cfg.get("publish") or {}).get("tiktok") or {}).get("enabled") or not tiktok.ready():
        return []
    now = now or datetime.now(timezone.utc)
    latest = {"at": now.isoformat(timespec="seconds"), "notes": []}
    if not tiktok.has_scope(tiktok.STATS_SCOPE):
        latest["notes"].append("Token TikTok chưa có quyền video.list — bật Display API trong app Sandbox rồi gửi"
                               " /tiktok stats để agent đọc lượt xem TikTok.")
        _save({"latest": latest})
        return report_lines(latest)
    try:
        items = (fetch or tiktok.list_videos)(max_count=20)
    except Exception as exc:
        latest["notes"].append(f"Không đọc được danh sách video TikTok: {str(exc)[:120]}")
        _save({"latest": latest})
        return report_lines(latest)
    rows = match_db_videos(con, items, now)
    mature = [r for r in rows if r["age_days"] >= 2 and r.get("script_id")]
    latest["measured"] = len(rows)
    latest["views_30d"] = sum(r["views"] for r in rows if r["age_days"] <= 30)
    latest["over_60s"] = sum(1 for r in rows if r["duration"] >= 60)
    if len(mature) >= 3:
        prefs = learning.update_preferences(con, mature, now, key="tk_preferences")
        latest["prefs_metric"] = prefs.get("metric") if prefs else None
    latest["breakouts"] = ["TikTok — " + n for n in growth.apply_breakouts(con, growth.find_breakouts(mature), now)]
    latest["top"] = [{"id": r["id"], "title": r["title"][:60], "views": r["views"], "interactions": r["interactions"]}
                     for r in sorted(rows, key=lambda r: -r["views"])[:3]]
    _save({"latest": latest})
    return report_lines(latest)


def report_lines(latest: dict) -> list:
    if not latest:
        return []
    lines = ["", "🎵 TikTok (agent TikTok):"]
    if latest.get("measured") is not None:
        lines.append(f"  30 ngày qua: {_vn(latest.get('views_30d', 0))} / 100.000 lượt xem (ngưỡng Creator Rewards) ·"
                     f" {latest.get('over_60s', 0)}/{latest['measured']} bài ≥ 60 giây")
    for t in latest.get("top") or []:
        tag = f"#{t['id']} " if t.get("id") else ""
        lines.append(f"  • {tag}“{t['title']}”: {_vn(t['views'])} lượt xem, {_vn(t['interactions'])} tương tác")
    for b in latest.get("breakouts") or []:
        lines.append(f"  🚀 Đột biến: {b}")
    for n in latest.get("notes") or []:
        lines.append(f"  ℹ️ {n}")
    return lines
