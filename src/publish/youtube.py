"""Đăng video lên YouTube qua Data API v3 — chỉ dùng `requests`, không cần thư viện Google.

Lệnh (chạy trên máy CÓ TRÌNH DUYỆT, một lần duy nhất):
    python -m src.publish.youtube auth       # Du đăng nhập, cấp quyền -> lưu token
    python -m src.publish.youtube whoami     # kiểm tra token đang trỏ vào kênh nào
    python -m src.publish.youtube status <video_id>   # xem chế độ hiển thị thực tế

Cách hoạt động của OAuth ở đây:
  1. `auth` mở trình duyệt tới trang cấp quyền của Google; Google trả một "mã" về
     http://127.0.0.1:<cổng> — một web server tí hon do chính lệnh này dựng lên.
  2. Đổi mã lấy REFRESH TOKEN (sống lâu) và lưu vào .secrets/youtube_token.json.
  3. Mỗi lần upload, đổi refresh token lấy access token (sống 1 giờ) rồi gọi API.
  VM không có trình duyệt -> chạy `auth` trên laptop rồi chép file token sang VM.

Hai cái bẫy đã biết (xem README):
  - App OAuth để trạng thái "Testing" thì refresh token CHẾT SAU 7 NGÀY.
  - Tài liệu Google: video upload từ dự án API chưa qua audit bị khoá riêng tư.
    Vì vậy upload() luôn trả về chế độ hiển thị THỰC TẾ để bên gọi báo cho Du.
"""
import argparse
import base64
import hashlib
import json
import logging
import os
import re
import secrets
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent.parent
TOKEN_PATH = ROOT / ".secrets" / "youtube_token.json"

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
API_URL = "https://www.googleapis.com/youtube/v3"

# Xin luôn quyền đọc số liệu cho agent Phân tích (bước sau) để Du chỉ phải cấp quyền 1 lần.
# youtube.force-ssl (Du đồng ý 19/11/2026): agent Cộng đồng đăng câu trả lời bình luận SAU KHI Du bấm ✅
# trên Telegram. YouTube không có quyền hẹp hơn cho việc này — Google ghi nó là "xem, sửa, xoá video,
# bình luận, phụ đề"; code chỉ dùng nó ở reply_comment.
FORCE_SSL = "https://www.googleapis.com/auth/youtube.force-ssl"
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    FORCE_SSL,
]


class YouTubeAuthError(RuntimeError):
    """Chưa cấp quyền, hoặc token hết hạn/bị thu hồi — cần Du chạy lại `auth`."""


class YouTubeUploadError(RuntimeError):
    pass


def _client() -> tuple:
    cid, secret = os.getenv("YT_CLIENT_ID"), os.getenv("YT_CLIENT_SECRET")
    if not cid or not secret:
        raise YouTubeAuthError("Thiếu YT_CLIENT_ID / YT_CLIENT_SECRET trong .env")
    return cid, secret


# ------------------------------------------------------------------ OAuth
# Gia hạn bằng điện thoại: Google chuyển về địa chỉ này -> điện thoại báo "không kết nối được"
# (127.0.0.1 là chính điện thoại), nhưng MÃ cấp quyền nằm sẵn trên thanh địa chỉ: Du chép
# địa chỉ đó gửi bot Telegram, bot trên VM đổi mã lấy token. App OAuth loại "Desktop" cho
# phép mọi cổng 127.0.0.1, nên không cần máy nào thật sự nghe ở cổng này.
PHONE_REDIRECT = "http://127.0.0.1:8765"


def _pkce() -> tuple:
    """(verifier, challenge) của PKCE: mã bị lộ giữa đường cũng không đổi được token nếu
    không có verifier — verifier chỉ nằm trên máy xin quyền."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def auth_url(redirect: str, state: str, challenge: str) -> str:
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": _client()[0], "redirect_uri": redirect, "response_type": "code",
        "scope": " ".join(SCOPES), "state": state,
        "access_type": "offline",     # xin refresh token
        "prompt": "consent",          # luôn hỏi lại để chắc chắn được cấp refresh token
        "code_challenge": challenge, "code_challenge_method": "S256",
    })


def _exchange_and_save(code: str, verifier: str, redirect: str) -> Path:
    """Đổi mã cấp quyền lấy refresh token và lưu vào TOKEN_PATH (chỉ chủ file đọc được)."""
    cid, secret = _client()
    r = requests.post(TOKEN_URL, timeout=30, data={
        "client_id": cid, "client_secret": secret, "code": code,
        "code_verifier": verifier, "grant_type": "authorization_code",
        "redirect_uri": redirect})
    body = r.json()
    if "refresh_token" not in body:
        # KHÔNG đưa nguyên body vào lời báo lỗi: có thể chứa access_token sống, lời báo lỗi đi thẳng lên Telegram
        why = body.get("error_description") or body.get("error") or f"trả về các trường {', '.join(sorted(body))}"
        raise YouTubeAuthError(f"Không nhận được refresh token: {why}")
    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(json.dumps({
        "refresh_token": body["refresh_token"], "scope": body.get("scope", ""),
        "obtained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }, indent=2), encoding="utf-8")
    try:
        TOKEN_PATH.chmod(0o600)      # Linux: chỉ chủ file đọc được (Windows bỏ qua)
    except OSError:
        pass
    return TOKEN_PATH


def start_phone_auth() -> dict:
    """Bước 1 của gia hạn qua Telegram -> {"url", "state", "verifier"} (bên gọi giữ state + verifier)."""
    state = secrets.token_urlsafe(16)
    verifier, challenge = _pkce()
    return {"url": auth_url(PHONE_REDIRECT, state, challenge), "state": state, "verifier": verifier}


def finish_phone_auth(pasted: str, state: str, verifier: str) -> Path:
    """Bước 2: Du dán địa chỉ "http://127.0.0.1:8765/?state=...&code=..." -> lưu token mới."""
    m = re.search(r"https?://127\.0\.0\.1:8765/?\?\S+", pasted or "")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(m.group(0) if m else "").query)
    if q.get("error"):
        raise YouTubeAuthError(f"Google từ chối: {q['error'][0]}")
    if not q.get("code"):
        raise YouTubeAuthError("Không thấy mã trong địa chỉ — chép nguyên cả dòng địa chỉ")
    if q.get("state", [""])[0] != state:
        raise YouTubeAuthError("Link cấp quyền này đã cũ — gửi /capquyen để lấy link mới")
    return _exchange_and_save(q["code"][0], verifier, PHONE_REDIRECT)


def token_age_days(now: datetime = None):
    """Token đã cấp được bao nhiêu ngày (None nếu chưa có token). App OAuth ở chế độ
    Testing thì refresh token chết sau 7 ngày — bot dùng số này để nhắc gia hạn."""
    try:
        got = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))["obtained_at"]
    except (OSError, ValueError, KeyError):
        return None
    return ((now or datetime.now(timezone.utc)) - datetime.fromisoformat(got)).total_seconds() / 86400


def authorize(open_browser: bool = True) -> Path:
    """Luồng cấp quyền một lần (Authorization Code + PKCE, redirect về 127.0.0.1)."""
    import http.server
    import webbrowser

    state = secrets.token_urlsafe(16)
    verifier, challenge = _pkce()
    got = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            got.update(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("Xong. Quay lại cửa sổ dòng lệnh.".encode("utf-8"))

        def log_message(self, *args):   # không in log HTTP (có chứa mã cấp quyền)
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)   # cổng 0 = hệ điều hành tự chọn
    redirect = f"http://127.0.0.1:{server.server_port}"
    url = auth_url(redirect, state, challenge)
    print("Mở link này trong trình duyệt, đăng nhập và CHỌN ĐÚNG KÊNH (Brand Account):\n")
    print(url + "\n")
    if open_browser:
        webbrowser.open(url)
    while "code" not in got and "error" not in got:
        server.handle_request()
    server.server_close()

    if got.get("error"):
        raise YouTubeAuthError(f"Google từ chối: {got['error'][0]}")
    if got.get("state", [""])[0] != state:
        raise YouTubeAuthError("state không khớp — huỷ để an toàn, chạy lại lệnh auth")
    return _exchange_and_save(got["code"][0], verifier, redirect)


def access_token() -> str:
    """Đổi refresh token lấy access token dùng trong 1 giờ."""
    cid, secret = _client()
    if not TOKEN_PATH.exists():
        raise YouTubeAuthError("Chưa cấp quyền YouTube — chạy: python -m src.publish.youtube auth")
    refresh = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))["refresh_token"]
    r = requests.post(TOKEN_URL, timeout=30, data={
        "client_id": cid, "client_secret": secret,
        "refresh_token": refresh, "grant_type": "refresh_token"})
    body = r.json()
    if r.status_code != 200 or "access_token" not in body:
        if body.get("error") == "invalid_grant":
            raise YouTubeAuthError(
                "Refresh token hết hạn hoặc bị thu hồi — chạy lại lệnh auth. Nếu cứ 7 ngày "
                "lại bị: app OAuth đang ở trạng thái Testing, cần chuyển sang In production.")
        raise YouTubeAuthError(f"Không lấy được access token: {body.get('error_description', body)}")
    return body["access_token"]


# ---------------------------------------------------------------- Hẹn giờ
def publish_times(cfg: dict) -> list:
    """Các khung giờ đăng ("HH:MM" giờ địa phương) của một nền tảng: `publish_times_local` (danh sách — kênh Hàn
    2 video/ngày từ 24/11/2026: 12:00 + 19:00) hoặc một `publish_time_local` như trước."""
    times = cfg.get("publish_times_local") or ([cfg["publish_time_local"]] if cfg.get("publish_time_local") else [])
    return [str(t) for t in times]


def compute_publish_at(yt_cfg: dict, now: datetime = None, taken=(), times=None):
    """Khung giờ TRỐNG sớm nhất (cách hiện tại ≥ 15 phút) -> chuỗi UTC "…Z"; không cấu hình giờ -> None.

    Mỗi khung giờ một video: khung đã có video khác hẹn (`taken`: các giờ UTC dạng "…Z") thì sang khung kế tiếp
    trong ngày, hết khung thì sang ngày sau. Ca thật 21/11: Du duyệt hai video kênh Hàn cùng lúc -> cả hai hẹn 19:00
    cùng ngày, giành lượt xem của nhau. `times`: thứ tự ƯU TIÊN trong một ngày (mặc định publish_times(yt_cfg) —
    đã xếp theo giờ); Facebook đưa khung agent Facebook chọn lên đầu."""
    times = list(times or publish_times(yt_cfg))
    if not times:
        return None
    tz = timezone(timedelta(hours=float(yt_cfg.get("utc_offset_hours", 7))))
    local = (now or datetime.now(timezone.utc)).astimezone(tz)
    taken = {str(t) for t in taken or () if t}
    for d in range(400):
        day = (local + timedelta(days=d)).date()
        for hhmm in times:
            hour, minute = (int(x) for x in str(hhmm).split(":"))
            target = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
            if target < local + timedelta(minutes=15):
                continue
            iso = target.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if iso not in taken:
                return iso
    return None


def can_set_thumbnails(get=None):
    """Kênh đã mở tính năng TRUNG CẤP chưa (xác minh số điện thoại — mở hình thu nhỏ tự chọn, video trên 15 phút)?
    Đọc qua longUploadsStatus (cùng tầng tính năng): "allowed" = đã mở. Không đọc được -> None (cứ thử gắn).
    Ca thật 21/11: kênh Hàn chưa xác minh được vì số điện thoại của Du đã xác minh đủ 2 kênh/năm."""
    try:
        r = (get or requests.get)(f"{API_URL}/channels", timeout=30, params={"part": "status", "mine": "true"},
                                  headers={"Authorization": f"Bearer {access_token()}"})
        st = ((r.json().get("items") or [{}])[0]).get("status") or {}
    except Exception:
        return None
    if "longUploadsStatus" not in st:
        return None
    return st["longUploadsStatus"] == "allowed"


def set_thumbnail(video_id: str, path: Path, post=None) -> dict:
    """Gắn hình thu nhỏ tự dựng (video dài hằng tuần). JPEG/PNG ≤ 2 MB; kênh phải xác minh số điện thoại (kênh Việt
    đã có: longUploadsStatus=allowed). 50 đơn vị quota."""
    path = Path(path)
    kind = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    from . import yt_quota
    yt_quota.spend("thumbnail")
    r = (post or requests.post)("https://www.googleapis.com/upload/youtube/v3/thumbnails/set", timeout=120,
                                params={"videoId": video_id, "uploadType": "media"},
                                headers={"Authorization": f"Bearer {access_token()}", "Content-Type": kind},
                                data=path.read_bytes())
    if r.status_code != 200:
        raise YouTubeUploadError(f"Không gắn được hình thu nhỏ ({r.status_code}): {r.text[:300]}")
    return r.json()


def reschedule(video_id: str, publish_at: str) -> dict:
    """Đổi giờ hẹn công khai của một video đang hẹn (giữ nguyên các thuộc tính trạng thái khác)."""
    cur = get_status(video_id)
    if not cur:
        raise YouTubeUploadError(f"Không thấy video {video_id} trên kênh")
    keep = {k: cur[k] for k in ("embeddable", "license", "publicStatsViewable",
                                "selfDeclaredMadeForKids", "containsSyntheticMedia") if k in cur}
    r = requests.put(f"{API_URL}/videos", timeout=30, params={"part": "status"},
                     headers={"Authorization": f"Bearer {access_token()}"},
                     json={"id": video_id, "status": dict(keep, privacyStatus="private", publishAt=publish_at)})
    if r.status_code != 200:
        raise YouTubeUploadError(f"Không đổi được giờ hẹn ({r.status_code}): {r.text[:300]}")
    return r.json().get("status", {})


def _next_publish_at(yt_cfg: dict, now: datetime = None):
    """Giờ công khai kế tiếp theo cấu hình (vd "19:00" giờ Việt Nam) -> chuỗi UTC.

    Trả về None nếu không cấu hình hẹn giờ. Luôn cách hiện tại ít nhất 15 phút.
    Dùng độ lệch UTC cố định thay vì tên múi giờ: Việt Nam không đổi giờ mùa hè,
    và Python trên Windows không có sẵn dữ liệu múi giờ.
    """
    hhmm = yt_cfg.get("publish_time_local")
    if not hhmm:
        return None
    tz = timezone(timedelta(hours=float(yt_cfg.get("utc_offset_hours", 7))))
    now = (now or datetime.now(timezone.utc)).astimezone(tz)
    hour, minute = (int(x) for x in str(hhmm).split(":"))
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target < now + timedelta(minutes=15):
        target += timedelta(days=1)
    return target.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------ Upload
def build_body(title: str, description: str, tags: list, yt_cfg: dict,
               publish_at: str = None) -> dict:
    """Phần metadata của lệnh upload. Tách riêng để test được mà không cần mạng."""
    privacy = yt_cfg.get("privacy", "private")
    status = {
        "privacyStatus": privacy,
        "selfDeclaredMadeForKids": bool(yt_cfg.get("made_for_kids", False)),
        "containsSyntheticMedia": bool(yt_cfg.get("contains_synthetic_media", True)),
    }
    if publish_at:
        # YouTube chỉ cho hẹn giờ với video đang ở chế độ riêng tư
        status["privacyStatus"] = "private"
        status["publishAt"] = publish_at
    # Ngôn ngữ theo KÊNH đang chạy: trước 26/11/2026 ghi cứng "vi" nên mọi video kênh Hàn bị YouTube
    # coi là tiếng Việt (nhãn ngôn ngữ dùng cho tìm kiếm, phụ đề tự động, phân phối theo ngôn ngữ)
    from .. import lang
    snippet = {"title": title, "description": description,
               "categoryId": str(yt_cfg.get("category_id", "27")),
               "defaultLanguage": lang.code(), "defaultAudioLanguage": lang.code()}
    if tags:                       # API báo lỗi 400 nếu gửi tags rỗng
        snippet["tags"] = tags
    return {"snippet": snippet, "status": status}


def upload(path: Path, title: str, description: str, tags: list, yt_cfg: dict,
           max_retries: int = 5, publish_at: str = None) -> dict:
    """Upload kiểu "resumable": xin một phiên upload rồi đẩy file; đứt mạng thì hỏi
    YouTube đã nhận tới byte nào và gửi tiếp từ đó (không gửi lại từ đầu).
    publish_at: giờ hẹn có sẵn (thay video đã hẹn — tools/replace_scheduled.py); bỏ trống thì
    tính theo cấu hình.

    Trả về {"id", "url", "privacy" (thực tế), "requested_privacy", "publish_at"}.
    """
    path = Path(path)
    size = path.stat().st_size
    token = access_token()
    publish_at = publish_at or compute_publish_at(yt_cfg)
    body = build_body(title, description, tags, yt_cfg, publish_at)

    from . import yt_quota                 # hạn mức dùng chung hai kênh: ghi 1.600 đơn vị (tính cả lần hỏng)
    yt_quota.spend("upload")
    r = requests.post(
        UPLOAD_URL, timeout=60,
        params={"uploadType": "resumable", "part": "snippet,status",
                "notifySubscribers": str(bool(yt_cfg.get("notify_subscribers", True))).lower()},
        headers={"Authorization": f"Bearer {token}",
                 "X-Upload-Content-Type": "video/mp4",
                 "X-Upload-Content-Length": str(size)},
        json=body)
    if r.status_code != 200 or "Location" not in r.headers:
        raise YouTubeUploadError(f"Không mở được phiên upload ({r.status_code}): {r.text[:300]}")
    session = r.headers["Location"]

    sent, resp = 0, None
    for attempt in range(max_retries + 1):
        try:
            with open(path, "rb") as fh:
                fh.seek(sent)
                resp = requests.put(
                    session, data=fh, timeout=600,
                    headers={"Authorization": f"Bearer {token}",
                             "Content-Type": "video/mp4",
                             "Content-Length": str(size - sent),
                             "Content-Range": f"bytes {sent}-{size - 1}/{size}"})
            if resp.status_code in (200, 201):
                break
            if resp.status_code < 500 and resp.status_code != 308:
                raise YouTubeUploadError(f"Upload bị từ chối ({resp.status_code}): {resp.text[:300]}")
        except requests.RequestException as exc:
            log.warning("Upload đứt (lần %d): %s", attempt + 1, type(exc).__name__)
        if attempt == max_retries:
            raise YouTubeUploadError("Upload thất bại sau nhiều lần thử")
        time.sleep(min(2 ** attempt, 30))
        # Hỏi YouTube đã nhận tới đâu: trả 308 kèm header Range: bytes=0-N. Mạng còn chập chờn thì lần hỏi này cũng đứt
        # (03/12/2026: trước đây nằm ngoài try -> cả phiên upload hỏng ngay ở lần đứt đầu tiên) -> lượt sau hỏi lại
        try:
            q = requests.put(session, timeout=60,
                             headers={"Authorization": f"Bearer {token}",
                                      "Content-Length": "0", "Content-Range": f"bytes */{size}"})
        except requests.RequestException as exc:
            log.warning("Hỏi tiến độ upload lỗi (lần %d): %s", attempt + 1, type(exc).__name__)
            continue
        if q.status_code in (200, 201):          # hoá ra lần trước đã xong
            resp = q
            break
        if q.status_code == 308:
            rng = q.headers.get("Range")
            sent = int(rng.rsplit("-", 1)[1]) + 1 if rng else 0
        else:
            raise YouTubeUploadError(f"Phiên upload hỏng ({q.status_code}): {q.text[:300]}")

    video = resp.json()
    actual = video.get("status", {}).get("privacyStatus")
    return {"id": video["id"], "url": f"https://youtube.com/shorts/{video['id']}",
            "privacy": actual, "requested_privacy": body["status"]["privacyStatus"],
            "publish_at": publish_at}


def get_status(video_id: str) -> dict:
    """Chế độ hiển thị + tình trạng xử lý hiện tại của một video trên kênh."""
    r = requests.get(f"{API_URL}/videos", timeout=30,
                     params={"part": "status", "id": video_id},
                     headers={"Authorization": f"Bearer {access_token()}"})
    r.raise_for_status()
    items = r.json().get("items", [])
    return items[0]["status"] if items else {}


def privacy_statuses(video_ids: list, token: str = None) -> dict:
    """{id video: chế độ hiển thị} của các video TRÊN KÊNH MÌNH (token chủ kênh nên thấy cả video riêng tư; 1 đơn vị /
    50 video). Video không còn trên YouTube (đã xoá / bị gỡ) -> "deleted"."""
    token = token or access_token()
    out = {}
    for i in range(0, len(video_ids), 50):
        chunk = video_ids[i:i + 50]
        r = requests.get(f"{API_URL}/videos", timeout=30, params={"part": "status", "id": ",".join(chunk)},
                         headers={"Authorization": f"Bearer {token}"})
        r.raise_for_status()
        got = {it["id"]: (it.get("status") or {}).get("privacyStatus") for it in r.json().get("items", [])}
        out.update({vid: got.get(vid) or "deleted" for vid in chunk})
    return out


def unschedule(video_id: str) -> dict:
    """Bỏ giờ hẹn công khai, để video RIÊNG TƯ vô thời hạn (không xoá — xoá thì Du tự làm).
    Cập nhật phần status là ghi đè cả phần đó, nên chép lại mọi thuộc tính đang có trừ publishAt."""
    cur = get_status(video_id)
    if not cur:
        raise YouTubeUploadError(f"Không thấy video {video_id} trên kênh")
    keep = {k: cur[k] for k in ("embeddable", "license", "publicStatsViewable",
                                "selfDeclaredMadeForKids", "containsSyntheticMedia") if k in cur}
    r = requests.put(f"{API_URL}/videos", timeout=30, params={"part": "status"},
                     headers={"Authorization": f"Bearer {access_token()}"},
                     json={"id": video_id, "status": dict(keep, privacyStatus="private")})
    if r.status_code != 200:
        raise YouTubeUploadError(f"Không bỏ hẹn giờ được ({r.status_code}): {r.text[:300]}")
    return r.json().get("status", {})


def whoami() -> dict:
    """Kênh mà token đang trỏ vào — kiểm tra đã chọn đúng Brand Account chưa."""
    r = requests.get(f"{API_URL}/channels", timeout=30,
                     params={"part": "snippet", "mine": "true"},
                     headers={"Authorization": f"Bearer {access_token()}"})
    r.raise_for_status()
    items = r.json().get("items", [])
    if not items:
        return {}
    return {"id": items[0]["id"], "title": items[0]["snippet"]["title"],
            "country": items[0]["snippet"].get("country")}


# -------------------------------------------------- Số liệu (agent Phân tích)
ANALYTICS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
_METRICS_FULL = ("views,engagedViews,averageViewDuration,averageViewPercentage,"
                 "likes,comments,shares,subscribersGained")
_METRICS_CORE = "views,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained"


def _report(token: str, **params) -> dict:
    r = requests.get(ANALYTICS_URL, timeout=30, params={"ids": "channel==MINE", **params},
                     headers={"Authorization": f"Bearer {token}"})
    if r.status_code != 200:
        raise YouTubeUploadError(f"Analytics API {r.status_code}: {r.text[:200]}")
    return r.json()


def analytics_video(video_id: str, start: str, end: str, token: str) -> dict:
    """Số liệu riêng tư của MỘT video trong khoảng ngày (YYYY-MM-DD): lượt xem, % xem
    trung bình, giây xem trung bình... Chỉ chủ kênh (OAuth) mới lấy được.

    Thử bộ chỉ số đầy đủ trước; API từ chối tổ hợp đó thì lùi về bộ cốt lõi.
    """
    for metrics in (_METRICS_FULL, _METRICS_CORE):
        try:
            data = _report(token, startDate=start, endDate=end, metrics=metrics,
                           filters=f"video=={video_id}")
        except YouTubeUploadError:
            if metrics == _METRICS_CORE:
                raise
            continue
        rows = data.get("rows") or []
        if not rows:
            return {}
        names = [h["name"] for h in data["columnHeaders"]]
        return dict(zip(names, rows[0]))
    return {}


def analytics_retention(video_id: str, start: str, end: str, token: str) -> list:
    """Đường giữ chân người xem: [(vị trí 0..1 trong video, tỷ lệ còn xem), ...].
    Trống nếu video còn quá ít lượt xem (YouTube không trả đường này)."""
    data = _report(token, startDate=start, endDate=end, metrics="audienceWatchRatio",
                   dimensions="elapsedVideoTimeRatio", filters=f"video=={video_id}",
                   sort="elapsedVideoTimeRatio")
    return [(float(a), float(b)) for a, b in (data.get("rows") or [])]


def comment_threads(video_id: str, token: str = None, api_key: str = None, page_token: str = None) -> dict:
    """Một trang bình luận gốc của một video, MỚI NHẤT trước (agent Cộng đồng). Chỉ ĐỌC, bằng API key:
    token OAuth hiện có (youtube.readonly) KHÔNG đủ — commentThreads đòi youtube.force-ssl (đo 19/11/2026:
    403 insufficientPermissions), quyền đó còn cho đăng/xoá bình luận nên chưa xin."""
    params = {"part": "snippet", "videoId": video_id, "maxResults": 100, "order": "time",
              "textFormat": "plainText"}
    if page_token:
        params["pageToken"] = page_token
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    else:
        params["key"] = api_key
    r = requests.get(f"{API_URL}/commentThreads", params=params, headers=headers, timeout=30)
    if r.status_code == 403 and "commentsDisabled" in r.text:
        return {"items": []}                     # video tắt bình luận
    r.raise_for_status()
    return r.json()


def has_scope(scope: str) -> bool:
    """Token đang lưu đã được Du cấp quyền này chưa (Google cho bỏ tích từng quyền lúc cấp)."""
    try:
        return scope in json.loads(TOKEN_PATH.read_text(encoding="utf-8")).get("scope", "").split()
    except (OSError, ValueError):
        return False


def reply_comment(parent_id: str, text: str, token: str) -> str:
    """Đăng một câu trả lời dưới bình luận `parent_id` (tên kênh đứng tên). CHỈ gọi sau khi Du bấm ✅
    trên Telegram (src/review.py). Tốn 50 đơn vị quota. Trả về id bình luận mới."""
    r = requests.post(f"{API_URL}/comments", params={"part": "snippet"}, timeout=30,
                      headers={"Authorization": f"Bearer {token}"},
                      json={"snippet": {"parentId": parent_id, "textOriginal": text}})
    if r.status_code in (401, 403) and ("insufficient" in r.text.lower() or "PERMISSION_DENIED" in r.text):
        raise YouTubeAuthError("Token chưa có quyền đăng bình luận — gửi /capquyen cho bot, tích cả quyền"
                               " quản lý bình luận, rồi bấm ✅ lại")
    if r.status_code != 200:
        raise YouTubeUploadError(f"Không đăng được trả lời ({r.status_code}): {r.text[:200]}")
    return r.json().get("id", "")


def post_comment(video_id: str, text: str, token: str) -> str:
    """Đăng một bình luận GỐC dưới video của kênh (tên kênh đứng tên) — bình luận đầu tiên do code ghép từ mẫu
    (src/publish/first_comment.py, Du đồng ý 26/11/2026). Tốn 50 đơn vị quota. Trả về id chuỗi bình luận."""
    r = requests.post(f"{API_URL}/commentThreads", params={"part": "snippet"}, timeout=30,
                      headers={"Authorization": f"Bearer {token}"},
                      json={"snippet": {"videoId": video_id,
                                        "topLevelComment": {"snippet": {"textOriginal": text}}}})
    if r.status_code in (401, 403) and ("insufficient" in r.text.lower() or "PERMISSION_DENIED" in r.text):
        raise YouTubeAuthError("Token chưa có quyền đăng bình luận — gửi /capquyen cho bot")
    if r.status_code != 200:
        raise YouTubeUploadError(f"Không đăng được bình luận ({r.status_code}): {r.text[:200]}")
    return r.json().get("id", "")


def my_channel_id(token: str) -> str:
    """ID kênh của token hiện tại (1 đơn vị quota). Không commit ID kênh vào repo — chỉ lưu ở DB trên VM."""
    r = requests.get(f"{API_URL}/channels", timeout=30, params={"part": "id", "mine": "true"},
                     headers={"Authorization": f"Bearer {token}"})
    r.raise_for_status()
    items = r.json().get("items") or []
    return items[0]["id"] if items else ""


def channel_stats(token: str) -> dict:
    """Số liệu công khai của kênh (người đăng ký, lượt xem, số video) — agent Tăng trưởng."""
    r = requests.get(f"{API_URL}/channels", timeout=30, params={"part": "statistics", "mine": "true"},
                     headers={"Authorization": f"Bearer {token}"})
    r.raise_for_status()
    items = r.json().get("items") or []
    st = items[0].get("statistics", {}) if items else {}
    return {"subscribers": int(st.get("subscriberCount", 0)), "views": int(st.get("viewCount", 0)),
            "videos": int(st.get("videoCount", 0))}


def report_rows(token: str, start: str, end: str, metrics: str, dimensions: str = None, **extra) -> list:
    """Một báo cáo Analytics của cả kênh -> [{tên cột: giá trị}] (agent Hiểu YouTube)."""
    params = dict(startDate=start, endDate=end, metrics=metrics, **extra)
    if dimensions:
        params["dimensions"] = dimensions
    data = _report(token, **params)
    names = [h["name"] for h in data.get("columnHeaders") or []]
    return [dict(zip(names, row)) for row in data.get("rows") or []]


def video_channels(video_ids: list, token: str = None, api_key: str = None) -> dict:
    """{id video: {"channel_id", "channel", "title"}} — kênh của các video (Data API, 1 đơn vị/50 video)."""
    out = {}
    for i in range(0, len(video_ids), 50):
        params = {"part": "snippet", "id": ",".join(video_ids[i:i + 50])}
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        else:
            params["key"] = api_key
        r = requests.get(f"{API_URL}/videos", params=params, headers=headers, timeout=30)
        r.raise_for_status()
        for item in r.json().get("items", []):
            sn = item.get("snippet", {})
            out[item["id"]] = {"channel_id": sn.get("channelId", ""), "channel": sn.get("channelTitle", ""),
                               "title": sn.get("title", "")}
    return out


def channel_report(token: str, start: str, end: str) -> dict:
    """Số liệu cả kênh trong khoảng ngày, tách Shorts / video dài (chiều creatorContentType):
    {"shorts": {...}, "long": {...}, "all": {...}} với views, minutes, subs_gained, subs_lost.
    API không nhận chiều này thì chỉ có "all"."""
    metrics = "views,estimatedMinutesWatched,subscribersGained,subscribersLost"
    keys = ("views", "minutes", "subs_gained", "subs_lost")
    out = {"all": dict.fromkeys(keys, 0)}
    try:
        data = _report(token, startDate=start, endDate=end, metrics=metrics, dimensions="creatorContentType")
        for row in data.get("rows") or []:
            kind = {"shorts": "shorts", "videoondemand": "long"}.get(str(row[0]).lower().replace("_", ""), "other")
            vals = dict(zip(keys, (int(float(x or 0)) for x in row[1:5])))
            out[kind] = {k: out.get(kind, {}).get(k, 0) + v for k, v in vals.items()}
            out["all"] = {k: out["all"][k] + v for k, v in vals.items()}
        return out
    except YouTubeUploadError:
        data = _report(token, startDate=start, endDate=end, metrics=metrics)
        rows = data.get("rows") or []
        if rows:
            out["all"] = dict(zip(keys, (int(float(x or 0)) for x in rows[0][:4])))
        return out


def public_stats(video_ids: list, api_key: str) -> dict:
    """Số liệu CÔNG KHAI (xem/thích/bình luận) bằng API key thường — dùng khi chưa cấp
    quyền OAuth (vd đang đăng tay). Trả về {video_id: {"views", "likes", "comments"}}."""
    out = {}
    for i in range(0, len(video_ids), 50):          # API cho tối đa 50 id mỗi lần
        r = requests.get(f"{API_URL}/videos", timeout=30,
                         params={"part": "statistics", "id": ",".join(video_ids[i:i + 50]),
                                 "key": api_key})
        r.raise_for_status()
        for item in r.json().get("items", []):
            st = item.get("statistics", {})
            out[item["id"]] = {"views": int(st.get("viewCount", 0)),
                               "likes": int(st.get("likeCount", 0)),
                               "comments": int(st.get("commentCount", 0))}
    return out


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    from dotenv import load_dotenv
    load_dotenv()
    ap = argparse.ArgumentParser(description="Cấp quyền / kiểm tra kết nối YouTube")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("auth", help="Cấp quyền một lần (cần trình duyệt)")
    a.add_argument("--no-browser", action="store_true", help="Chỉ in link, không tự mở")
    sub.add_parser("whoami", help="Token đang trỏ vào kênh nào")
    s = sub.add_parser("status", help="Xem chế độ hiển thị thực tế của một video")
    s.add_argument("video_id")
    args = ap.parse_args()
    try:
        if args.cmd == "auth":
            print(f"Đã lưu token: {authorize(open_browser=not args.no_browser)}")
            print("Kênh:", whoami())
        elif args.cmd == "whoami":
            print(whoami() or "Tài khoản này chưa có kênh YouTube")
        else:
            print(get_status(args.video_id) or "Không thấy video (sai id hoặc khác kênh)")
    except (YouTubeAuthError, YouTubeUploadError) as exc:
        sys.exit(f"LỖI: {exc}")


if __name__ == "__main__":
    main()
