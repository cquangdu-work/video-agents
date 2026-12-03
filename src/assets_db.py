"""Kho chất liệu (giai đoạn 2) — nằm chung file SQLite với kho ý tưởng.

Mỗi chất liệu (template đồ họa, nhạc, minh họa...) có: thẻ, giấy phép, nhật ký
sử dụng. Luật chống lặp theo CLAUDE.md: một chất liệu không được dùng quá
max_uses_per_week lần/tuần.
"""
import logging
import sqlite3
from datetime import datetime, timedelta, timezone

from .db import connect  # dùng chung connection/schema với kho ý tưởng

log = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL,          -- template | music | illustration | font
    name       TEXT UNIQUE NOT NULL,
    tags       TEXT,                   -- phân cách bằng dấu phẩy
    license    TEXT NOT NULL,          -- bắt buộc rõ giấy phép (luật chính sách)
    note       TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS asset_uses (
    id         INTEGER PRIMARY KEY,
    asset_name TEXT NOT NULL,
    video_ref  TEXT,                   -- id video / tên file dùng chất liệu này
    used_at    TEXT
);
"""

# Template code của chính dự án -> giấy phép tự có. Nhạc/hình ngoài PHẢI ghi nguồn.
BUILTIN_TEMPLATES = [
    ("template", "intro",      "nhận diện,intro",            "own-code", "Intro 1 giây mở đầu mọi video"),
    ("template", "big_number", "số lớn,đếm,ấn tượng",        "own-code", "Một con số khổng lồ đếm từ 0"),
    ("template", "bar_chart",  "so sánh,xếp hạng,biểu đồ",   "own-code", "Thanh ngang mọc dần theo giá trị"),
    ("template", "versus",     "việt-hàn,đối đầu,so sánh",   "own-code", "Hai cột số đối đầu (VN đỏ - KR xanh)"),
    ("template", "line_chart", "xu hướng,thời gian,biểu đồ", "own-code", "Đường xu hướng tự vẽ dần"),
    ("template", "statement",  "câu dẫn,chuyển tiếp,chữ",    "own-code", "Câu chữ lớn cho cảnh không có số liệu (3 kiểu bố cục xoay vòng)"),
    ("template", "percent",    "tỷ lệ,phần trăm,vòng tròn",  "own-code", "Vòng tròn tô dần tới X%"),
    ("template", "bar_race",   "cuộc đua,xếp hạng,nhiều nước", "own-code", "Cuộc đua số liệu: thanh ngang đổi chỗ qua các năm"),
    ("template", "map",        "bản đồ,châu Á,thế giới",     "own-code", "Bản đồ châu Á hoặc thế giới tô màu theo số liệu (choropleth)"),
    ("template", "scatter",    "tương quan,2 chiều,biểu đồ",  "own-code", "Biểu đồ tương quan 2 chỉ số (trục X-Y, cờ quốc gia)"),
    ("map",      "asia_map",   "bản đồ,châu Á,ranh giới",    "public-domain (Natural Earth, naturalearthdata.com)",
     "assets/geo/asia.json — Natural Earth 1:50m, cắt bằng tools/build_asia_map.py"),
    ("map",      "world_map",  "bản đồ,thế giới,ranh giới",  "public-domain (Natural Earth, naturalearthdata.com)",
     "assets/geo/world.json — Natural Earth 1:50m, góc nhìn Việt Nam, dựng bằng tools/build_world_map.py"),
    # Engine dựng hình mới (Remotion, render-web/) — Du chốt dùng 16/11/2026
    ("engine",   "remotion_engine", "dựng hình,react",      "Remotion Free License (cá nhân/công ty ≤3 người, remotion.dev/docs/license)",
     "render-web/ — engine dựng hình bằng React, render bằng Chrome Headless Shell"),
    ("template", "chart_world", "biểu đồ chính,camera,xuyên cảnh", "own-code",
     "Biểu đồ chính sống xuyên các cảnh: toàn màn hình / thu xuống nửa dưới / ẩn (render-web ChartWorld)"),
    ("font",     "be_vietnam_pro", "font,nhận diện",          "SIL OFL 1.1 (Google Fonts)", "Be Vietnam Pro qua @remotion/google-fonts"),
    ("illustration", "lucide_icons", "icon,minh hoạ,hình người", "ISC (lucide.dev)", "Icon cảnh chữ, lưới hình người"),
    ("illustration", "flag_icons", "cờ,quốc gia",            "MIT (github.com/lipis/flag-icons)", "Cờ các nước trên biểu đồ, so găng"),
    ("sfx",      "sfx_synth",  "âm thanh hiệu ứng",          "own-code (tổng hợp bằng ffmpeg, tools/make_web_assets.py)",
     "render-web/public/sfx: vút, bụp, tích, thụp, vọt"),
    # 03/12/2026: chất liệu thêm từ 20/11 mà chưa đăng ký (kr_map đã dùng ở kênh Hàn)
    ("map",      "kr_map",     "bản đồ,Hàn Quốc,17 시도",     "public-domain (Natural Earth 1:10m admin 1, naturalearthdata.com)",
     "assets/geo/kr_provinces.json — tools/build_kr_provinces.py"),
    ("map",      "kr_sgg_map", "bản đồ,Hàn Quốc,시군구",       "CC BY 3.0 (geoBoundaries gbOpen KOR ADM2 2020, www.geoboundaries.org)"
     " — BẮT BUỘC ghi công: mô tả video có dòng 지도 경계 (src/publish/metadata.map_credit)",
     "assets/geo/kr_sgg.json — tools/build_kr_sgg.py"),
    ("map",      "vn_map",     "bản đồ,Việt Nam,34 tỉnh",     "public-domain (Natural Earth 1:10m admin 1, naturalearthdata.com)",
     "assets/geo/vn_provinces.json — 63 tỉnh cũ gộp thành 34 (tools/build_vn_provinces.py)"),
    ("template", "orbit",      "khái niệm,sơ đồ,bài báo",    "own-code", "Sơ đồ động ≥ 3 khái niệm quanh một tâm (render-web Orbit)"),
    ("font",     "noto_sans_kr", "font,chữ Hàn",             "SIL OFL 1.1 (Google Fonts)", "Noto Sans KR qua @remotion/google-fonts (kênh Hàn)"),
]


def init_assets(con: sqlite3.Connection = None):
    con = con or connect()
    con.executescript(_SCHEMA)
    for kind, name, tags, lic, note in BUILTIN_TEMPLATES:
        con.execute(
            "INSERT OR IGNORE INTO assets (kind, name, tags, license, note, created_at)"
            " VALUES (?,?,?,?,?,?)",
            (kind, name, tags, lic, note, datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
    con.commit()
    return con


def record_use(con, asset_name: str, video_ref: str):
    con.execute(
        "INSERT INTO asset_uses (asset_name, video_ref, used_at) VALUES (?,?,?)",
        (asset_name, video_ref, datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
    con.commit()


def uses_last_week(con, asset_name: str) -> int:
    since = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(timespec="seconds")
    row = con.execute(
        "SELECT COUNT(*) FROM asset_uses WHERE asset_name=? AND used_at>=?",
        (asset_name, since),
    ).fetchone()
    return row[0]


def check_rotation(con, asset_names: list, max_uses_per_week: int = 4) -> list:
    """Trả về danh sách cảnh báo nếu video sắp dựng lạm dụng chất liệu cũ.

    (intro là nhận diện kênh, được miễn.)
    """
    warnings = []
    for name in set(asset_names) - {"intro"}:
        n = uses_last_week(con, name)
        if n >= max_uses_per_week:
            warnings.append(f"'{name}' đã dùng {n} lần trong 7 ngày (trần {max_uses_per_week})")
    return warnings
