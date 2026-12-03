"""DANH SÁCH PHÁT tự động trên YouTube (Du xin 21/11/2026: "hoàn thành các kênh một cách chuyên nghiệp").

Mỗi video đăng xong (kể cả đang hẹn giờ — video riêng tư trong danh sách công khai chỉ hiện khi tới giờ công khai) vào
một danh sách theo DẠNG video (learning.video_kind): bản đồ / cuộc đua / biểu đồ / bài báo, video dài vào "tổng hợp".
Lý do: người xem xem hết một video thì danh sách đưa tiếp video cùng loại (giờ xem — nhánh YPP Du chọn), trang kênh
có các mục rõ ràng thay vì một dòng video lẫn lộn.

Tên + mô tả danh sách ở cấu hình kênh (publish.youtube.playlists; xoá mục đó = tắt). Danh sách được tạo (công khai)
lần đầu cần tới, id nhớ ở state "playlist_<dạng>"; video đã vào danh sách nhớ ở "playlisted_<id video>" — chạy lại
không thêm trùng. Quota YouTube: tạo danh sách 50, thêm một video 50 đơn vị (hạn mức 10.000/ngày).

  python -m src.publish.playlists            -> xem video nào sẽ vào danh sách nào (không đổi gì)
  python -m src.publish.playlists --apply    -> tạo danh sách + thêm các video đã đăng
"""
import argparse
import logging
import re

import requests

from .. import db, lang
from . import metadata

log = logging.getLogger(__name__)
API = "https://www.googleapis.com/youtube/v3"
LONG = "tong-hop"
# SERIES cố định (24/11/2026 kênh Hàn; 04/12/2026 thêm Bản đồ 34 tỉnh kênh Việt): ý tưởng có tiền tố tiêu đề này
# tách thành danh sách phát RIÊNG (không trộn vào ban-do chung), mô tả mở bằng tên series + hashtag + link danh sách.
# Các dạng cố định khác (ban-do, cuoc-dua, bieu-do) giữ nguyên danh sách phát đã có trên kênh và hiện huy hiệu tập (#N)
# qua trường `badge` trong cấu hình kênh.
SERIES = [
    ("thang-nay", "이번 달 통계"),
    ("han-quoc", "한국 지도"),
    ("tinh-thanh", "Bản đồ Việt Nam:"),
]
PLAYLIST_URL = "https://www.youtube.com/playlist?list="


def config(cfg: dict) -> dict:
    return ((cfg.get("publish") or {}).get("youtube") or {}).get("playlists") or {}


def series_of(idea_title, cfg: dict):
    """Khoá series của một ý tưởng (theo tiền tố tiêu đề do nguồn bảng số tự đặt), hoặc None."""
    title = str(idea_title or "")
    return next((key for key, prefix in SERIES if title.startswith(prefix) and key in config(cfg)), None)


def with_series(con, meta: dict, idea_title, cfg: dict) -> dict:
    """Mô tả video mở bằng dòng series + hashtag + link danh sách phát nếu đã có (hỗ trợ cả kênh Hàn lẫn kênh Việt)."""
    key = series_of(idea_title, cfg)
    if not key:
        return meta
    name = config(cfg)[key]["title"]
    ko = lang.code() == "ko" or bool(re.search(r"[가-힣]", name))
    if ko:
        slug = re.sub(r"[^a-zA-Z0-9가-힣]", "", name)
        line = f"▶ 시리즈 「{name}」" + (f" #{slug}" if slug else "")
        more = "전체 보기"
    else:
        tag = metadata.to_hashtag(name)
        line = f"▶ Loạt bài 「{name}」" + (f" {tag}" if len(tag) > 2 else "")
        more = "Xem trọn bộ"
    pid = db.get_state(con, f"playlist_{key}")
    if pid:
        line += f"\n{more}: {PLAYLIST_URL}{pid}"
    return metadata.prepend_line(meta, line)        # giữ trần 5.000 ký tự của mô tả


def series_badge(con, script_id: int, cfg: dict) -> str:
    """Nhãn huy hiệu tập trên góc phải video ('Bản đồ 34 tỉnh · #3' | '지도로 보는 한국 · #5'), hoặc '' nếu không thuộc
    series / danh sách có `badge`. Dựng lại video cũ vẫn giữ nguyên số tập của chính nó."""
    from ..learning import video_kind
    if not script_id or not config(cfg):
        return ""
    row = con.execute("SELECT i.title, i.source_name FROM scripts s JOIN ideas i ON i.id = s.idea_id WHERE s.id = ?",
                      (script_id,)).fetchone()
    if not row:
        return ""
    s_key = series_of(row[0], cfg)
    key = s_key or video_kind(row[0], row[1])
    entry = config(cfg).get(key)
    if not entry or (not s_key and not entry.get("badge")):
        return ""
    label = str(entry.get("badge") or entry["title"]).strip()
    made = con.execute(
        "SELECT v.script_id, i.title, i.source_name FROM videos v JOIN scripts s ON s.id = v.script_id"
        " JOIN ideas i ON i.id = s.idea_id WHERE v.script_id IS NOT NULL AND COALESCE(v.status, '') != 'rejected'"
        " ORDER BY v.id ASC").fetchall()
    seen_scripts = []
    for sid, title, src_name in made:
        k_item = series_of(title, cfg) or video_kind(title, src_name)
        if k_item == key and sid not in seen_scripts:
            seen_scripts.append(sid)
    ep = (seen_scripts.index(script_id) + 1) if script_id in seen_scripts else (len(seen_scripts) + 1)
    return f"{label} · #{ep}"


SUBSCRIBE_URL = "https://www.youtube.com/channel/{}?sub_confirmation=1"


def with_subscribe(con, meta: dict, get_id=None) -> dict:
    """Dòng mời đăng ký ở ĐẦU mô tả, link `?sub_confirmation=1` (bấm vào là YouTube hiện hộp xác nhận đăng ký). Lý do
    (24/11/2026): ~1 người đăng ký / 1.000 lượt xem ở cả hai kênh. ID kênh lấy qua API một lần, nhớ ở state "channel_id"
    (không commit ID kênh). Không lấy được -> giữ nguyên mô tả."""
    cid = db.get_state(con, "channel_id")
    if not cid:
        try:
            if get_id is None:
                from . import youtube
                get_id = lambda: youtube.my_channel_id(youtube.access_token())
            cid = get_id()
        except Exception as exc:
            log.warning("Chưa lấy được ID kênh cho link đăng ký: %s", exc)
            return meta
        if not cid:
            return meta
        db.set_state(con, "channel_id", cid)
    line = lang.pick(vi="🔔 Theo dõi kênh để xem mỗi ngày một câu chuyện số liệu: ",
                     ko="🔔 매일 숫자 이야기 — 구독하기: ") + SUBSCRIBE_URL.format(cid)
    return metadata.prepend_line(meta, line)        # giữ trần 5.000 ký tự của mô tả


def kind_of(con, video: dict, cfg: dict = None) -> str:
    """Danh sách của video: video dài (không có kịch bản) -> "tong-hop"; Shorts -> series (SERIES) nếu có, không thì
    learning.video_kind của ý tưởng."""
    from ..learning import video_kind
    if not video.get("script_id"):
        return LONG
    row = con.execute("SELECT i.title, i.source_name FROM scripts s JOIN ideas i ON i.id = s.idea_id WHERE s.id = ?",
                      (video["script_id"],)).fetchone()
    if not row:
        return "bieu-do"
    return series_of(row[0], cfg or {}) or video_kind(row[0], row[1])


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _check(r) -> dict:
    if r.status_code >= 400:
        raise RuntimeError(f"YouTube {r.status_code}: {r.text[:300]}")
    return r.json() if r.text else {}


def ensure(con, kind: str, cfg: dict, token: str, http=requests) -> str:
    """id danh sách phát của một dạng video; chưa có thì tìm danh sách CÙNG TÊN trên kênh (lần chạy trước lỗi giữa
    chừng) rồi mới tạo mới. Dạng không có trong cấu hình -> None."""
    want = config(cfg).get(kind)
    if not want:
        return None
    key = f"playlist_{kind}"
    pid = db.get_state(con, key)
    if pid:
        return pid
    page = None
    while not pid:
        params = {"part": "snippet", "mine": "true", "maxResults": 50, **({"pageToken": page} if page else {})}
        body = _check(http.get(f"{API}/playlists", params=params, headers=_headers(token), timeout=30))
        pid = next((it["id"] for it in body.get("items", []) if it["snippet"]["title"] == want["title"]), None)
        page = body.get("nextPageToken")
        if not page:
            break
    if not pid:
        snippet = {"title": want["title"], "description": want.get("description", ""), "defaultLanguage": lang.code()}
        from . import yt_quota
        yt_quota.spend("insert")
        body = _check(http.post(f"{API}/playlists", params={"part": "snippet,status"}, headers=_headers(token),
                                json={"snippet": snippet, "status": {"privacyStatus": "public"}}, timeout=30))
        pid = body["id"]
        log.info("Tạo danh sách phát %s: %s", want["title"], pid)
    db.set_state(con, key, pid)
    return pid


def add(con, video: dict, cfg: dict, token: str = None, http=requests) -> str:
    """Thêm một video đã có trên YouTube vào danh sách của dạng nó (lên ĐẦU danh sách: mới nhất trước). -> id danh
    sách, hoặc None nếu tắt / video chưa lên YouTube / dạng không có danh sách."""
    if not config(cfg) or not video.get("youtube_id"):
        return None
    done = db.get_state(con, f"playlisted_{video['id']}")
    if done:
        return done
    if token is None:
        from . import youtube
        token = youtube.access_token()
    pid = ensure(con, kind_of(con, video, cfg), cfg, token, http)
    if not pid:
        return None
    from . import yt_quota
    yt_quota.spend("insert")
    r = http.post(f"{API}/playlistItems", params={"part": "snippet"}, headers=_headers(token), timeout=30,
                  json={"snippet": {"playlistId": pid, "position": 0,
                                    "resourceId": {"kind": "youtube#video", "videoId": video["youtube_id"]}}})
    if r.status_code == 409 or "videoAlreadyInPlaylist" in (r.text or ""):
        log.info("Video #%s đã có trong danh sách %s", video["id"], pid)
    else:
        _check(r)
    db.set_state(con, f"playlisted_{video['id']}", pid)
    return pid


def pending(con) -> list:
    """Video đã lên YouTube mà chưa vào danh sách phát nào, cũ trước."""
    rows = con.execute("SELECT * FROM videos WHERE youtube_id IS NOT NULL AND youtube_id != '' ORDER BY id").fetchall()
    return [dict(r) for r in rows if not db.get_state(con, f"playlisted_{r['id']}")]


def backfill(con, cfg: dict, token: str = None, http=requests) -> int:
    """Bổ sung mọi video còn thiếu (đăng tay, lỗi lúc đăng, video có trước khi có tính năng này). -> số video đã thêm."""
    todo = pending(con) if config(cfg) else []
    if not todo:
        return 0
    if token is None:
        from . import youtube
        token = youtube.access_token()
    n = 0
    for v in todo:
        try:
            if add(con, v, cfg, token, http):
                n += 1
        except Exception as exc:
            log.warning("Chưa thêm được video #%s vào danh sách phát: %s", v["id"], exc)
    return n


def main():
    from dotenv import load_dotenv
    from ..review import load_config
    ap = argparse.ArgumentParser(description="Danh sách phát YouTube theo dạng video")
    ap.add_argument("--apply", action="store_true", help="tạo danh sách + thêm video (mặc định chỉ xem trước)")
    a = ap.parse_args()
    load_dotenv(db.DB_PATH.parent.parent / ".env")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cfg, con = load_config(), db.connect()
    pl = config(cfg)
    for v in pending(con):
        kind = kind_of(con, v, cfg)
        print(f"#{v['id']} {v['youtube_id']} [{kind}] -> {pl.get(kind, {}).get('title', '(không có danh sách)')}"
              f" | {v['title']}")
    if a.apply:
        print("Đã thêm", backfill(con, cfg), "video")


if __name__ == "__main__":
    main()
