"""Đăng Reels lên INSTAGRAM (kênh tiếng Hàn 숫자세계, Du xin 20/11/2026) — chỉ sau khi Du bấm ✅.

Vì sao đi đường "Facebook Login" (tài khoản Instagram chuyên nghiệp LIÊN KẾT với một Trang Facebook): đọc tài liệu
Meta 20/11/2026 — đường "Instagram Login" (graph.instagram.com) CHỈ nhận video ở một địa chỉ web công khai
(video_url), không tải file lên được, mà VM không công khai file; tải thẳng file (resumable upload qua
rupload.facebook.com) chỉ có ở đường Facebook Login. Đường này dùng lại TOKEN TRANG của src/publish/facebook.py
(gửi "/facebook <token>" cho bot của kênh Hàn, tích thêm instagram_basic + instagram_content_publish) — Trang chỉ để
liên kết, kênh Hàn không đăng gì lên Trang đó.

Luồng (tài liệu Meta, Graph API v27):
  1. POST graph.facebook.com/<ver>/<ig-user-id>/media  media_type=REELS, upload_type=resumable, caption,
     share_to_feed, is_ai_generated  -> id "hộp chứa" (container), sống 24 giờ
  2. POST rupload.facebook.com/ig-api-upload/<ver>/<container-id>  (gửi nguyên file; header offset, file_size)
  3. GET  /<container-id>?fields=status_code  tới khi FINISHED (ERROR / EXPIRED -> lỗi)
  4. POST /<ig-user-id>/media_publish  creation_id=<container-id>  -> id bài
API KHÔNG hẹn giờ được -> bot tự đăng đúng giờ (review.publish_instagram_due, chạy trong vòng lặp của bot duyệt).
Giới hạn 100 bài/24 giờ — kênh đăng 1 video/ngày.
"""
import logging
import time
from pathlib import Path

import requests

from . import facebook

log = logging.getLogger(__name__)

RUPLOAD = f"https://rupload.facebook.com/ig-api-upload/{facebook.VERSION}"
NEEDED = ("instagram_basic", "instagram_content_publish")
MAX_SECONDS = 15 * 60                  # Reels qua API: 3 giây - 15 phút, tối đa 300 MB


class InstagramError(RuntimeError):
    pass


class InstagramPending(InstagramError):
    """Đã tải xong nhưng Meta chưa xử lý xong trong lúc chờ: lần thử sau đăng tiếp ĐÚNG hộp chứa này (`cid`)."""

    def __init__(self, msg: str, cid: str):
        super().__init__(msg)
        self.cid = cid


# Bước tải file (rupload) xử lý video NGAY trong yêu cầu, chỉ đợi ~34 giây rồi trả "ProcessingFailedError" (đo 02/12/2026
# trên VM, video #21 dài 56,6 giây). Không phải do mạng: gửi theo đoạn thì 3 MB lên trong 1 giây, chỉ đoạn cuối (lúc Meta
# bắt đầu xử lý) treo đúng 34 giây. Thời gian xử lý theo độ dài x độ phân giải: video 24-35 giây qua ngay; 39-53 giây lỗi
# 1-3 lần rồi qua; 56,6 giây bản 1080p lỗi mọi lần và hộp chứa treo IN_PROGRESS mãi (50+ phút). Bản 1080p nén nhẹ (crf 28)
# cũng lỗi ở bước tải nhưng vài phút sau thành FINISHED; bản 720p (crf 21) qua thẳng trong 31,5 giây.
# -> Lỗi này chưa chắc là thất bại: chờ hộp chứa SLOW_WAIT giây; chưa xong thì đăng bản nhẹ 720p (light_copy).
SLOW_PROCESSING = "ProcessingFailedError"
SLOW_WAIT = 180
LIGHT_HEIGHT = 1280
LIGHT_CRF = 21


def ready() -> bool:
    """Đã kết nối Trang (token Trang) với đủ quyền Instagram."""
    return facebook.connected() and all(facebook.can(p) for p in NEEDED)


def account(get=None) -> dict:
    """Tài khoản Instagram chuyên nghiệp liên kết với Trang -> {"id", "username"}. Chưa liên kết -> InstagramError."""
    body = facebook.graph_get(facebook.page_id(), get, fields="instagram_business_account{id,username}")
    acc = body.get("instagram_business_account") or {}
    if not acc.get("id"):
        raise InstagramError("Trang Facebook chưa liên kết tài khoản Instagram chuyên nghiệp — vào Instagram: Cài đặt"
                             " → Tài khoản → chuyển sang tài khoản Chuyên nghiệp, rồi liên kết với Trang")
    return {"id": str(acc["id"]), "username": acc.get("username", "")}


def container_status(cid: str, token: str, get=None) -> str:
    """Trạng thái một hộp chứa: IN_PROGRESS | FINISHED | PUBLISHED | ERROR | EXPIRED ("" nếu không đọc được)."""
    try:
        body = facebook._check((get or requests.get)(f"{facebook.GRAPH}/{cid}", timeout=30, params={
            "fields": "status_code,status", "access_token": token}))
    except facebook.FacebookUploadError:
        return ""
    return str(body.get("status_code") or "")


def light_copy(path: Path) -> Path:
    """Bản nhẹ cho Instagram: 720x1280, cùng tiếng. Dựng một lần, lần sau dùng lại (cùng thư mục với bản gốc)."""
    import subprocess
    path = Path(path)
    dst = path.with_name(f"ig720_{path.name}")
    if dst.exists() and dst.stat().st_mtime >= path.stat().st_mtime and dst.stat().st_size > 0:
        return dst
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-vf", f"scale=-2:{LIGHT_HEIGHT}:flags=lanczos",
                    "-c:v", "libx264", "-preset", "medium", "-crf", str(LIGHT_CRF), "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", "-c:a", "copy", str(dst)], check=True, timeout=900,
                   stdin=subprocess.DEVNULL)
    return dst


def _upload(path: Path, caption: str, ai_generated: bool, ig: str, token: str, post) -> tuple:
    """Tạo hộp chứa + tải file lên. -> (mã hộp chứa, slow): slow=True khi Meta hết giờ trả lời (SLOW_PROCESSING)."""
    created = facebook._check(post(f"{facebook.GRAPH}/{ig}/media", timeout=60, data={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption[:2200], "share_to_feed": "true",
        "is_ai_generated": "true" if ai_generated else "false", "access_token": token}))
    cid = str(created["id"])
    size = Path(path).stat().st_size
    try:
        with open(path, "rb") as fh:
            up = facebook._check(post(f"{RUPLOAD}/{cid}", data=fh, timeout=900, headers={
                "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)}))
    except facebook.FacebookUploadError as exc:
        if SLOW_PROCESSING not in str(exc):
            raise
        log.warning("Instagram: Meta xử lý %s quá lâu trong lúc tải (%s) — chờ hộp chứa %s",
                    Path(path).name, SLOW_PROCESSING, cid)
        return cid, True
    if up.get("success") is False:
        raise InstagramError(f"Tải video lên Instagram không thành công: {up}")
    return cid, False


def upload_reel(path: Path, caption: str, ai_generated: bool = True, wait_seconds: int = 600,
                get=None, post=None, pending: str = None, light=None) -> dict:
    """Đăng một Reel. -> {"id", "url"}. Lỗi quyền -> facebook.FacebookAuthError; lỗi khác -> InstagramError.

    1. Tải bản gốc (1080p). Meta hết giờ xử lý (SLOW_PROCESSING) -> chờ hộp chứa SLOW_WAIT giây; xong thì đăng.
    2. Chưa xong -> đăng bản nhẹ 720p (`light`, mặc định light_copy) ở hộp chứa mới.
    pending: hộp chứa của lần thử trước (InstagramPending.cid) — còn sống thì chờ / đăng tiếp chính nó, không tải lại.
    Chưa xong trong `wait_seconds` -> InstagramPending mang mã hộp chứa để lần sau dùng tiếp."""
    get, post = get or requests.get, post or requests.post
    tok = facebook._token()
    token = tok["page_token"]
    ig = account(get)["id"]
    if pending:
        st = container_status(pending, token, get)
        if st == "PUBLISHED":
            raise InstagramError(f"Hộp chứa {pending} đã được đăng trước đó — kiểm trang Instagram rồi ghi tay mã bài")
        if st in ("FINISHED", "IN_PROGRESS"):
            log.info("Instagram: dùng tiếp hộp chứa %s của lần trước (%s)", pending, st)
            return _finish(ig, pending, token, get, post, wait_seconds, interval=20)
        log.info("Instagram: hộp chứa %s của lần trước không dùng được (%s) — tải lại", pending, st or "?")
    cid, slow = _upload(path, caption, ai_generated, ig, token, post)
    if slow:
        st = _wait(cid, token, get, SLOW_WAIT, interval=20)
        if st == "FINISHED":
            return _publish(ig, cid, token, get, post)
        small = (light or light_copy)(Path(path))
        log.warning("Instagram: hộp chứa %s vẫn %s sau %d giây — đăng bản nhẹ %s", cid, st, SLOW_WAIT, Path(small).name)
        cid, _ = _upload(small, caption, ai_generated, ig, token, post)
    return _finish(ig, cid, token, get, post, wait_seconds, interval=20)


def _wait(cid: str, token: str, get, wait_seconds: int, interval: int) -> str:
    """Hỏi trạng thái hộp chứa tới khi xong / lỗi / hết giờ. -> trạng thái cuối cùng."""
    deadline, status = time.time() + wait_seconds, "IN_PROGRESS"
    while True:
        status = str(facebook._check(get(f"{facebook.GRAPH}/{cid}", timeout=30, params={
            "fields": "status_code,status", "access_token": token})).get("status_code") or status)
        if status in ("FINISHED", "PUBLISHED", "ERROR", "EXPIRED") or time.time() >= deadline:
            return status
        time.sleep(interval)


def _finish(ig: str, cid: str, token: str, get, post, wait_seconds: int, interval: int) -> dict:
    """Chờ "hộp chứa" xử lý xong (FINISHED) rồi đăng (media_publish). -> {"id", "url"}.
    Hết `wait_seconds` mà vẫn IN_PROGRESS -> InstagramPending (lần thử sau chờ tiếp đúng hộp chứa này)."""
    status = _wait(cid, token, get, wait_seconds, interval)
    if status in ("ERROR", "EXPIRED"):
        raise InstagramError(f"Instagram xử lý lỗi: {status}")
    if status not in ("FINISHED", "PUBLISHED"):
        raise InstagramPending(f"Instagram xử lý quá {wait_seconds} giây (trạng thái {status})", cid)
    return _publish(ig, cid, token, get, post)


def _publish(ig: str, cid: str, token: str, get, post) -> dict:
    media = facebook._check(post(f"{facebook.GRAPH}/{ig}/media_publish", timeout=60,
                                 data={"creation_id": cid, "access_token": token}))
    mid = str(media["id"])
    try:
        link = facebook._check(get(f"{facebook.GRAPH}/{mid}", timeout=30, params={
            "fields": "permalink", "access_token": token})).get("permalink", "")
    except Exception:
        link = ""
    return {"id": mid, "url": link or f"https://www.instagram.com/{account(get).get('username', '')}"}


def hosted_url(path: Path, get=None, post=None) -> str:
    """Địa chỉ web công khai của một ảnh trên máy: Instagram chỉ nhận ẢNH qua image_url (không tải thẳng được như
    video), còn VM không công khai file. Cách không cần máy chủ riêng: tải lên Trang Facebook liên kết dạng ảnh TẠM
    không đăng (published=false, temporary=true — như bài hẹn giờ của facebook.post_photo: không hiện trên Trang, tự hết
    hạn) rồi lấy địa chỉ CDN của Meta."""
    get, post = get or requests.get, post or requests.post
    tok = facebook._token()
    page, token = tok["page_id"], tok["page_token"]
    with open(path, "rb") as fh:
        photo = facebook._check(post(f"{facebook.GRAPH}/{page}/photos", timeout=120,
                                     files={"source": (Path(path).name, fh)},
                                     data={"published": "false", "temporary": "true", "access_token": token}))
    images = facebook._check(get(f"{facebook.GRAPH}/{photo['id']}", timeout=30, params={
        "fields": "images", "access_token": token})).get("images") or []
    if not images:
        raise InstagramError("Không lấy được địa chỉ ảnh từ Facebook")
    return max(images, key=lambda i: int(i.get("width") or 0))["source"]


def post_image(path: Path, caption: str, wait_seconds: int = 120, get=None, post=None) -> dict:
    """Đăng một bài ẢNH (JPEG — Instagram không nhận PNG qua API). -> {"id", "url"}. Dùng cho bài giới thiệu kênh."""
    get, post = get or requests.get, post or requests.post
    token = facebook._token()["page_token"]
    ig = account(get)["id"]
    url = hosted_url(path, get, post)
    created = facebook._check(post(f"{facebook.GRAPH}/{ig}/media", timeout=60, data={
        "image_url": url, "caption": caption[:2200], "access_token": token}))
    return _finish(ig, str(created["id"]), token, get, post, wait_seconds, interval=5)


def caption(video: dict, cfg: dict) -> str:
    """Chú thích = tiêu đề + mô tả YouTube, bỏ #Shorts (như Facebook)."""
    return facebook.caption(video)
