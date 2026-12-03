"""Kho ý tưởng + kịch bản trên SQLite (file data/pipeline.db, tự tạo khi chạy lần đầu).

Vòng đời một ý tưởng (cột status):
    raw -> candidate -> selected -> scripted -> verified -> sent
    (bị loại ở bước nào thì thành 'rejected', kèm lý do)

Vòng đời một video (bảng videos, giai đoạn 4):
    pending_review -> approved -> published
                   -> rejected
    Chỉ Du bấm nút trên Telegram mới chuyển được pending_review -> approved.
"""
import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .utils import norm_title, similarity

log = logging.getLogger(__name__)

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "pipeline.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ideas (
    id          INTEGER PRIMARY KEY,
    title       TEXT NOT NULL,
    title_norm  TEXT NOT NULL,
    summary     TEXT,
    angle       TEXT,
    source_name TEXT,
    source_url  TEXT UNIQUE,
    lang        TEXT,
    status      TEXT DEFAULT 'raw',
    reject_reason TEXT,
    scores      TEXT,            -- JSON: {"curiosity": 4, ...}
    created_at  TEXT
);
CREATE TABLE IF NOT EXISTS scripts (
    id          INTEGER PRIMARY KEY,
    idea_id     INTEGER REFERENCES ideas(id),
    hooks       TEXT,            -- JSON: 3 phương án câu mở đầu
    body        TEXT,
    factcheck   TEXT,            -- JSON: [{"claim":..., "sources":[...], "ok":true}]
    status      TEXT DEFAULT 'draft',
    created_at  TEXT
);
CREATE TABLE IF NOT EXISTS videos (
    id            INTEGER PRIMARY KEY,
    script_id     INTEGER UNIQUE REFERENCES scripts(id),
    file          TEXT NOT NULL,   -- đường dẫn tương đối tới bản phát hành
    title         TEXT,
    description   TEXT,
    tags          TEXT,            -- JSON: ["dữ liệu", ...]
    qc            TEXT,            -- JSON: kết quả agent Kiểm định lúc gửi duyệt
    status        TEXT DEFAULT 'pending_review',
    review_note   TEXT,            -- Du trả lời tin nhắn video -> ghi chú/lý do loại
    tg_message_id INTEGER,         -- tin nhắn Telegram chứa video (để khớp câu trả lời)
    youtube_id    TEXT,
    youtube_url   TEXT,
    youtube_privacy TEXT,          -- chế độ hiển thị YouTube THỰC TẾ trả về
    created_at    TEXT,
    decided_at    TEXT,
    published_at  TEXT
);
CREATE TABLE IF NOT EXISTS video_stats (   -- mỗi lần agent Phân tích đo là một dòng
    id           INTEGER PRIMARY KEY,
    video_id     INTEGER REFERENCES videos(id),
    fetched_at   TEXT,
    source       TEXT,            -- analytics (OAuth, đủ chỉ số) | public (chỉ xem/thích/bình luận)
    views        INTEGER,
    likes        INTEGER,
    comments     INTEGER,
    shares       INTEGER,
    subs_gained  INTEGER,
    avg_view_sec REAL,
    avg_view_pct REAL,            -- % video được xem trung bình ("tỷ lệ xem hết")
    retention    TEXT,            -- JSON: [[vị trí 0..1, tỷ lệ còn xem], ...]
    engaged_views INTEGER         -- lượt xem QUA ĐƯỢC vài giây đầu (Shorts: phần còn lại là lướt đi)
);
CREATE TABLE IF NOT EXISTS learning_events (  -- bộ nhớ tự học (src/learning.py)
    id        INTEGER PRIMARY KEY,
    at        TEXT,
    source    TEXT,       -- gate (cổng code bắt lỗi) | du (Du duyệt/loại/ghi chú) | outcome (kết quả kịch bản)
    kind      TEXT,       -- loại: lỗi đọc bảng, hook "Vì sao", ... / approve, reject, note / verified, draft
    stage     TEXT,       -- writer | final | spec | review
    detail    TEXT,       -- câu ví dụ / ghi chú
    idea_id   INTEGER,
    script_id INTEGER
);
CREATE TABLE IF NOT EXISTS video_styles (   -- phong cách dựng từng video (src/style.py: thử nghiệm tự học)
    script_id INTEGER PRIMARY KEY,
    assigned  TEXT,       -- JSON: mức được gán cho từng núm (tốc độ đọc, nhạc, nhịp cảnh, cỡ phụ đề)
    applied   TEXT,       -- JSON: giá trị THẬT đã dùng (khác mức gán thì video không tính cho núm đó)
    at        TEXT
);
CREATE TABLE IF NOT EXISTS topic_requests (   -- chủ đề được yêu cầu làm sớm (src/topics.py)
    id         INTEGER PRIMARY KEY,
    key        TEXT,      -- "wb:<mã chỉ số>" | "owid:<slug>"; NULL = kênh chưa có nguồn (danh sách mong muốn)
    topic      TEXT,      -- chủ đề theo lời người yêu cầu
    origin     TEXT,      -- viewer (bình luận) | du (/chude) | breakout (video đột biến)
    detail     TEXT,
    status     TEXT,      -- pending | queued | wish
    created_at TEXT,
    queued_at  TEXT
);
CREATE TABLE IF NOT EXISTS comments (   -- bình luận người xem (agent Cộng đồng, src/community.py)
    id           TEXT PRIMARY KEY,   -- id luồng bình luận YouTube
    youtube_id   TEXT,
    video_id     INTEGER,            -- videos.id của mình
    author       TEXT,
    text         TEXT,
    published_at TEXT,
    likes        INTEGER,
    kind         TEXT,               -- cau_hoi | de_xuat | bao_loi | khen | che | khac
    topic        TEXT,
    matched      TEXT,               -- khoá chủ đề khớp (đề xuất)
    reply        TEXT,               -- nháp trả lời cho Du
    fetched_at   TEXT,
    status       TEXT,               -- new (chờ Du) | posting | posted | skipped | done (khen/khác)
    tg_message_id INTEGER,           -- tin Telegram có nút ✅ Đăng / ❌ Bỏ của bình luận này
    posted_id    TEXT,               -- id câu trả lời đã đăng
    posted_at    TEXT
);
CREATE TABLE IF NOT EXISTS fb_stats (   -- số liệu Reels trên Trang Facebook (agent Facebook, src/fb_insights.py)
    video_id     INTEGER PRIMARY KEY,   -- videos.id của mình (mỗi video một dòng, lần đo mới nhất)
    facebook_id  TEXT,
    fetched_at   TEXT,
    age_days     REAL,
    duration_s   REAL,
    plays        INTEGER,   -- blue_reels_play_count (không tính xem lại)
    reach        INTEGER,   -- post_impressions_unique
    avg_watch_s  REAL,      -- post_video_avg_time_watched (gồm cả xem lại, có thể dài hơn video)
    view_time_s  REAL,
    followers    INTEGER,   -- người theo dõi Trang nhờ Reel này
    reactions    INTEGER,
    social       INTEGER,   -- bình luận + chia sẻ
    hold_quarter REAL       -- % lượt phát còn xem ở 1/4 video (đường giữ chân)
);
CREATE TABLE IF NOT EXISTS yt_news (   -- tin chính thức của YouTube đã đọc (agent Tin YouTube, src/yt_news.py)
    id        TEXT PRIMARY KEY,   -- link bài / video
    source    TEXT,
    title     TEXT,
    link      TEXT,
    published TEXT,
    relevant  INTEGER,            -- 1 = ảnh hưởng tới kênh (model lọc)
    impact    TEXT,               -- cao | vua | thap
    summary   TEXT,
    action    TEXT,
    seen_at   TEXT
);
CREATE TABLE IF NOT EXISTS craft_sources (   -- nguồn agent Học nghề YouTube đã đọc / xem (src/yt_craft.py)
    id           TEXT PRIMARY KEY,   -- link trang / bài, hoặc "yt:<id video>"
    layer        TEXT,               -- chinh_thuc | thuc_chien
    kind         TEXT,               -- page | article | video
    source       TEXT,               -- tên nguồn (kênh / trang) — đơn vị đếm "nguồn độc lập"
    title        TEXT,
    link         TEXT,
    published    TEXT,
    content_hash TEXT,               -- trang chính thức: mã băm bản chữ lần đọc gần nhất
    content      TEXT,               -- trang chính thức: bản chữ, để so câu thêm / bớt khi trang đổi
    status       TEXT,
    read_at      TEXT,
    changed_at   TEXT
);
CREATE TABLE IF NOT EXISTS craft_lessons (   -- bài học rút từ các nguồn đó (model trích, code ép khuôn)
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id   TEXT,
    layer       TEXT,
    source      TEXT,
    kind        TEXT,
    topic       TEXT,                -- yt_craft.TOPICS
    claim       TEXT,                -- câu tiếng Việt
    quote       TEXT,                -- câu nguyên văn làm căn cứ
    evidence    TEXT,                -- chinh_thuc | so_lieu | kinh_nghiem | y_kien
    shorts      INTEGER,             -- 1 = áp dụng cho Shorts
    verified    INTEGER,             -- 1/0 = tìm thấy / không thấy câu nguyên văn trong bài; NULL = video
    supports    TEXT,                -- JSON: mã các điều trong yt_craft.CLAIMS nguồn ủng hộ
    contradicts TEXT,                -- JSON: mã các điều nguồn nói ngược
    published   TEXT,
    at          TEXT,
    mapped      INTEGER,             -- 1 = đã qua lượt gắn vào điều cần kiểm (yt_craft.map_lessons)
    useful      INTEGER              -- 0 = lượt gắn chấm "kênh này không dùng được" (không hiện trong báo cáo)
);
CREATE TABLE IF NOT EXISTS channel_snapshots (   -- số đăng ký kênh khác, chụp mỗi tuần (src/analysis/rising.py)
    channel_id TEXT,
    day        TEXT,
    title      TEXT,
    subs       INTEGER,
    views      INTEGER,
    videos     INTEGER,
    PRIMARY KEY (channel_id, day)
);
CREATE TABLE IF NOT EXISTS state (   -- ô nhớ nhỏ: vị trí đọc Telegram, v.v.
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


# Cột thêm SAU khi DB đã có dữ liệu: CREATE TABLE IF NOT EXISTS không thêm cột vào bảng cũ
_ADDED_COLUMNS = [("video_stats", "engaged_views", "INTEGER"),       # 19/11/2026
                  # bảng comments tạo sáng 19/11 chưa có các cột duyệt-đăng trả lời (chiều 19/11)
                  ("comments", "status", "TEXT"), ("comments", "tg_message_id", "INTEGER"),
                  ("comments", "posted_id", "TEXT"), ("comments", "posted_at", "TEXT"),
                  # Facebook Reels (20/11/2026): id Reel + giờ đăng + khung giờ đang thử; bình luận Facebook
                  ("videos", "facebook_id", "TEXT"), ("videos", "facebook_at", "TEXT"),
                  ("videos", "facebook_slot", "TEXT"),
                  ("comments", "platform", "TEXT"), ("comments", "link", "TEXT"),
                  # bài viết Facebook kèm video (src/fb_post.py, 20/11/2026): chữ, ảnh, tin Telegram xem trước, id bài
                  ("videos", "fb_post", "TEXT"), ("videos", "fb_post_image", "TEXT"),
                  ("videos", "fb_post_msg", "INTEGER"), ("videos", "fb_post_id", "TEXT"),
                  # Instagram Reels (kênh Hàn): id bài + giờ hẹn đăng
                  ("videos", "instagram_id", "TEXT"), ("videos", "instagram_due", "TEXT"),
                  # bài viết Instagram kèm video (kênh Hàn, 21/11/2026): chữ, ảnh 4:5, tin xem trước, id bài, giờ hẹn
                  ("videos", "ig_post", "TEXT"), ("videos", "ig_post_image", "TEXT"),
                  ("videos", "ig_post_msg", "INTEGER"), ("videos", "ig_post_id", "TEXT"),
                  ("videos", "ig_post_due", "TEXT"),
                  # agent Học nghề (29/11/2026): bảng tạo buổi chiều, cột gắn-điều-cần-kiểm thêm sau lượt chạy thử đầu
                  ("craft_lessons", "mapped", "INTEGER"), ("craft_lessons", "useful", "INTEGER"),
                  # học nghề cả Facebook / Instagram / TikTok (01/12/2026): nguồn + bài học nói về nền tảng nào
                  # (NULL = youtube, các dòng có từ trước)
                  ("craft_sources", "platform", "TEXT"), ("craft_lessons", "platform", "TEXT")]


# Chỉ mục cho các truy vấn hay chạy (lọc theo trạng thái + thời gian; số liệu theo video)
_INDEXES = """
CREATE INDEX IF NOT EXISTS ix_ideas_status ON ideas(status, created_at);
CREATE INDEX IF NOT EXISTS ix_scripts_status ON scripts(status, created_at);
CREATE INDEX IF NOT EXISTS ix_videos_status ON videos(status, created_at);
CREATE INDEX IF NOT EXISTS ix_video_stats_video ON video_stats(video_id, fetched_at);
"""
_READY = set()            # DB (đường dẫn) đã kiểm schema trong tiến trình này


def connect() -> sqlite3.Connection:
    """Mở DB. Nhiều tiến trình cùng ghi (bot duyệt chạy suốt + daily + weekly + sao lưu) nên (03/12/2026):
    - WAL: người đọc không chặn người ghi và ngược lại; busy_timeout 30 giây thay cho mặc định 5 giây — trước đây một
      lần "database is locked" lúc daily đang ghi là đủ làm sập vòng lặp bot duyệt;
    - kiểm schema (15 CREATE TABLE + PRAGMA table_info từng bảng) MỘT lần mỗi tiến trình thay vì mỗi lần mở."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    key = str(DB_PATH)
    fresh = key == ":memory:" or key not in _READY or not Path(DB_PATH).exists()
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout = 30000")
    if fresh:
        try:
            con.execute("PRAGMA journal_mode = WAL")
        except sqlite3.OperationalError as exc:       # tiến trình khác đang giữ khoá: lần sau bật, không chặn việc chạy
            log.warning("Chưa bật được WAL cho DB: %s", exc)
        con.executescript(_SCHEMA)
        for table, col, kind in _ADDED_COLUMNS:
            if col not in {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
                con.commit()
        con.executescript(_INDEXES)
        _READY.add(key)
    con.execute("PRAGMA synchronous = NORMAL")         # an toàn với WAL, ghi nhanh hơn
    return con


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _free_stale_url(con, url: str, now: datetime = None) -> bool:
    """Ý tưởng bảng số CÙNG địa chỉ đã có từ hơn datatable.REVIVE_DAYS ngày mà CHƯA từng thành video -> đổi địa chỉ của
    dòng cũ (thêm "#cu<id>", giữ lịch sử, kịch bản cũ vẫn trỏ đúng) để ý tưởng được nạp lại thành dòng MỚI (id mới:
    main chỉ đọc 60 ý tưởng thô mới nhất). Không thì một chỉ số đã bị Biên tập bỏ qua một lần là mất vĩnh viễn."""
    from .sources.datatable import REVIVE_DAYS
    if not url:
        return False
    since = ((now or datetime.now(timezone.utc)) - timedelta(days=REVIVE_DAYS)).isoformat(timespec="seconds")
    cur = con.execute(
        "UPDATE ideas SET source_url = source_url || '#cu' || id WHERE source_url = ? AND created_at < ?"
        " AND NOT EXISTS (SELECT 1 FROM scripts s JOIN videos v ON v.script_id = s.id WHERE s.idea_id = ideas.id)",
        (url, since))
    return cur.rowcount > 0


def insert_raw_ideas(con, items, sim_threshold: float = 0.55) -> int:
    """Nạp ý tưởng thô, bỏ qua cái đã có (trùng URL hoặc tiêu đề quá giống).

    Trả về số ý tưởng mới thực sự được thêm.

    Ý tưởng từ BẢNG SỐ (World Bank, KOSIS, OWID) chỉ chống trùng bằng URL (mỗi bảng × năm số liệu
    một URL): tiêu đề của chúng cùng một khuôn ("Bản đồ thế giới: … năm 2024 — Việt Nam thứ …"),
    so độ giống tiêu đề thì "lượng thịt" và "lượng cá" bị coi là trùng (0,8) và bị loại oan.
    """
    from .sources.datatable import is_data_source
    existing = [r["title"] for r in con.execute("SELECT title FROM ideas")]
    added = 0
    for it in items:
        if not is_data_source(it.get("source")) and any(
                similarity(it["title"], old) >= sim_threshold for old in existing):
            continue
        if is_data_source(it.get("source")):
            _free_stale_url(con, it.get("url", ""))
        try:
            con.execute(
                "INSERT INTO ideas (title, title_norm, summary, source_name, source_url, lang, created_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (it["title"], norm_title(it["title"]), it.get("summary", ""),
                 it.get("source", ""), it.get("url", ""), it.get("lang", ""), _now()),
            )
            existing.append(it["title"])
            added += 1
        except sqlite3.IntegrityError:   # trùng source_url: ý tưởng đã có trong kho
            pass
        # trạng thái nguồn gắn với ý tưởng (vd mốc tháng KOSIS đã ra ý tưởng): chỉ ghi khi ý tưởng ĐÃ ở trong kho
        for key, value in (it.get("state") or {}).items():
            set_state(con, key, value)
    con.commit()
    return added


def todays_raw(con, limit: int = 60):
    rows = con.execute(
        "SELECT * FROM ideas WHERE status='raw' ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]


def stuck_candidates(con, max_age_days: float = 3, now: datetime = None) -> list:
    """Ý tưởng đã được Săn ý tưởng chọn ('candidate') nhưng lượt chạy SẬP trước khi xử lý xong — lượt sau phải nhặt lại.
    Ca thật 22/11/2026 kênh Hàn: khoá Gemini bị chặn NGAY SAU bước Săn ý tưởng -> 6 ứng viên kẹt ở 'candidate', lượt
    chạy lại chỉ đọc ý tưởng 'raw' (đều đã xét) nên ra 0 kịch bản. Chỉ nhặt ứng viên trong `max_age_days` ngày."""
    since = ((now or datetime.now(timezone.utc)) - timedelta(days=max_age_days)).isoformat(timespec="seconds")
    rows = con.execute("SELECT * FROM ideas WHERE status='candidate' AND created_at >= ? ORDER BY id DESC",
                       (since,)).fetchall()
    return [dict(r) for r in rows]


def set_status(con, idea_id: int, status: str, reason: str = None, scores: dict = None,
               angle: str = None):
    con.execute(
        "UPDATE ideas SET status=?, reject_reason=COALESCE(?, reject_reason),"
        " scores=COALESCE(?, scores), angle=COALESCE(?, angle) WHERE id=?",
        (status, reason, json.dumps(scores, ensure_ascii=False) if scores else None,
         angle, idea_id),
    )
    con.commit()


def save_script(con, idea_id: int, hooks, body: str, factcheck=None, status: str = "draft") -> int:
    cur = con.execute(
        "INSERT INTO scripts (idea_id, hooks, body, factcheck, status, created_at) VALUES (?,?,?,?,?,?)",
        (idea_id, json.dumps(hooks, ensure_ascii=False), body,
         json.dumps(factcheck, ensure_ascii=False) if factcheck else None, status, _now()),
    )
    con.commit()
    return cur.lastrowid


# ------------------------------------------------------------ Giai đoạn 4
def recent_hooks(con, n: int = 8) -> list:
    """Câu mở đầu (lời cảnh 1) của n kịch bản mới nhất — Biên kịch phải mở khác đi."""
    import yaml
    out = []
    for r in con.execute("SELECT body FROM scripts ORDER BY id DESC LIMIT ?", (n,)):
        try:
            scenes = yaml.safe_load(r["body"] or "") or []
            if scenes and isinstance(scenes[0], dict) and scenes[0].get("voice"):
                out.append(str(scenes[0]["voice"]))
        except yaml.YAMLError:
            continue
    return out


def recent_endings(con, n: int = 8) -> list:
    """Câu kết (lời cảnh cuối) của n kịch bản mới nhất — câu kết mới không được lặp khuôn (story.ending_repeat_problem)."""
    import yaml
    out = []
    for r in con.execute("SELECT body FROM scripts ORDER BY id DESC LIMIT ?", (n,)):
        try:
            scenes = [s for s in yaml.safe_load(r["body"] or "") or [] if isinstance(s, dict)]
        except yaml.YAMLError:
            continue
        if scenes and scenes[-1].get("voice"):
            out.append(str(scenes[-1]["voice"]))
    return out


def get_script_with_idea(con, script_id: int):
    """Kịch bản + ý tưởng gốc của nó (tiêu đề, góc, nguồn) — agent Đăng bài cần cả hai."""
    row = con.execute(
        "SELECT s.id, s.idea_id, s.body, s.hooks, s.status AS script_status, s.factcheck,"
        " i.title, i.angle, i.summary, i.source_url, i.source_name"
        " FROM scripts s JOIN ideas i ON i.id = s.idea_id WHERE s.id = ?", (script_id,)
    ).fetchone()
    return dict(row) if row else None


_VIDEO_FIELDS = {
    "file", "title", "description", "tags", "qc", "status", "review_note",
    "tg_message_id", "youtube_id", "youtube_url", "youtube_privacy",
    "decided_at", "published_at", "facebook_id", "facebook_at", "facebook_slot",
    "fb_post", "fb_post_image", "fb_post_msg", "fb_post_id", "instagram_id", "instagram_due",
    "ig_post", "ig_post_image", "ig_post_msg", "ig_post_id", "ig_post_due",
}


def upsert_video(con, script_id: int, file: str, title: str, description: str,
                 tags: list, qc: list) -> int:
    """Tạo (hoặc làm mới) bản ghi video ở trạng thái chờ duyệt.

    Dựng lại cùng một kịch bản thì ghi đè bản cũ và đưa về pending_review —
    TRỪ KHI bản cũ đã đăng: lúc đó từ chối, tránh đăng trùng.
    """
    old = con.execute("SELECT id, status FROM videos WHERE script_id=?", (script_id,)).fetchone()
    payload = (file, title, description, json.dumps(tags, ensure_ascii=False),
               json.dumps(qc, ensure_ascii=False))
    if old:
        if old["status"] == "published":
            raise ValueError(f"Kịch bản #{script_id} đã đăng rồi — không gửi duyệt lại.")
        con.execute(
            "UPDATE videos SET file=?, title=?, description=?, tags=?, qc=?,"
            " status='pending_review', review_note=NULL, tg_message_id=NULL,"
            " decided_at=NULL, created_at=? WHERE id=?", payload + (_now(), old["id"]))
        con.commit()
        return old["id"]
    cur = con.execute(
        "INSERT INTO videos (script_id, file, title, description, tags, qc, created_at)"
        " VALUES (?,?,?,?,?,?,?)", (script_id,) + payload + (_now(),))
    con.commit()
    return cur.lastrowid


def get_video(con, video_id: int):
    row = con.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()
    if not row:
        return None
    v = dict(row)
    v["tags"] = json.loads(v["tags"] or "[]")
    v["qc"] = json.loads(v["qc"] or "[]")
    return v


def update_video(con, video_id: int, **fields):
    bad = set(fields) - _VIDEO_FIELDS
    if bad:
        raise ValueError(f"Cột không hợp lệ: {bad}")
    sets = ", ".join(f"{k}=?" for k in fields)
    con.execute(f"UPDATE videos SET {sets} WHERE id=?", (*fields.values(), video_id))
    con.commit()


def transition_video(con, video_id: int, from_status: str, to_status: str) -> bool:
    """Đổi trạng thái CHỈ KHI video đang ở đúng from_status. Trả về True nếu đổi được.

    Đây là cái chốt chống đăng trùng: bấm nút Duyệt hai lần (hoặc Telegram gửi
    lặp một sự kiện) thì lần thứ hai thấy trạng thái đã khác -> không làm gì.
    """
    stamp = {"approved": "decided_at", "rejected": "decided_at",
             "published": "published_at"}.get(to_status)
    sql = "UPDATE videos SET status=?" + (f", {stamp}=?" if stamp else "") + " WHERE id=? AND status=?"
    args = (to_status,) + ((_now(),) if stamp else ()) + (video_id, from_status)
    cur = con.execute(sql, args)
    con.commit()
    return cur.rowcount == 1


def get_state(con, key: str, default: str = None):
    row = con.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_state(con, key: str, value) -> None:
    con.execute("INSERT INTO state (key, value) VALUES (?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
    con.commit()


def save_video_stats(con, video_id: int, source: str, stats: dict, retention: list = None) -> None:
    con.execute(
        "INSERT INTO video_stats (video_id, fetched_at, source, views, likes, comments, shares,"
        " subs_gained, avg_view_sec, avg_view_pct, retention, engaged_views)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (video_id, _now(), source, stats.get("views"), stats.get("likes"), stats.get("comments"),
         stats.get("shares"), stats.get("subs_gained"), stats.get("avg_view_sec"),
         stats.get("avg_view_pct"), json.dumps(retention) if retention else None,
         stats.get("engaged_views")))
    con.commit()
