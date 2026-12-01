"""Nhạc nền CHỈ trên nền tảng được phép (01/12/2026, Du: "đảm bảo không bị vi phạm quy tắc").

Nhạc nền của kênh tải từ YouTube Audio Library. Trang chính thức của thư viện (support.google.com/youtube/answer/3376882,
đọc 01/12/2026) chỉ nói nhạc "copyright-safe" với Content ID của YouTube, và ghi rõ YouTube không hướng dẫn về các vấn
đề nhạc có thể gặp NGOÀI nền tảng — không có câu nào cho phép dùng trên Facebook / Instagram / TikTok / Naver. Trước đó
mọi Reel Facebook / Instagram và bản nháp TikTok đều mang nhạc này (chỉ Naver Clip đã dùng bản không nhạc).

Vì vậy: YouTube nhận bản phát hành (có nhạc); nền tảng khác nhận bản KHÔNG nhạc nền (cùng hình, giọng + âm hiệu ứng do
code tự tổng hợp), assemble dựng cùng lúc bằng một lượt ffmpeg. Muốn mở lại cho nền tảng nào (khi có nhạc được cấp
phép cho nơi đó): thêm tên vào `publish.music_platforms` trong cấu hình kênh. TikTok: Du có thể chọn nhạc có bản
quyền của chính TikTok trong app khi đăng từ hộp thư.

Ngoại lệ (Du chốt cách B 01/12/2026): video dùng bài nhạc TỰ TẠO bằng Google Lyria (src/audio/lyria.py, ghi trong
data/render/audio_<id>/meta.json) đăng bản có nhạc ở mọi nền tảng. Naver Clip vẫn nhận bản không nhạc (Naver không tính
clip "phần lớn do AI tạo" — bớt một phần AI).
"""
import logging
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT = ROOT / "output"
DEFAULT_PLATFORMS = ("youtube",)

log = logging.getLogger(__name__)


def music_platforms(cfg: dict) -> tuple:
    value = ((cfg or {}).get("publish") or {}).get("music_platforms")
    return tuple(value) if isinstance(value, (list, tuple)) else DEFAULT_PLATFORMS


def generated_track(script_id) -> bool:
    """Video dùng bài nhạc TỰ TẠO (Google Lyria, src/audio/lyria.py) -> đăng bản có nhạc ở mọi nền tảng được."""
    import json
    from ..audio.music import is_generated
    try:
        meta = json.loads((ROOT / "data" / "render" / f"audio_{script_id}" / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return is_generated(meta.get("music"))


def no_music_path(script_id) -> Path:
    """Bản không nhạc nền của một Short (assemble.py dựng)."""
    return OUTPUT / f"nomusic_{script_id}.mp4"


MUSIC_LINE = ("배경음악:", "Nhạc nền:")        # dòng ghi công nhạc trong mô tả YouTube (src/publish/metadata.py)


def without_music_credit(text: str) -> str:
    """Bỏ dòng ghi công nhạc nền — chú thích đi kèm bản KHÔNG nhạc (ghi công bài không có trong video là sai)."""
    return "\n".join(l for l in str(text or "").splitlines() if not l.strip().startswith(MUSIC_LINE)).strip()


def caption_for(text: str, video: dict, platform: str, cfg: dict) -> str:
    """Chú thích khớp với file thật đem đăng: bản không nhạc -> bỏ dòng ghi công nhạc."""
    return text if file_for(video, platform, cfg) == ROOT / video["file"] else without_music_credit(text)


def file_for(video: dict, platform: str, cfg: dict) -> Path:
    """File đem đăng lên `platform`. Nền tảng không được dùng nhạc mà chưa có bản không nhạc (video dựng trước 01/12/2026,
    hoặc dựng bằng engine dự phòng Manim) -> bản phát hành, kèm cảnh báo trong log."""
    main = ROOT / video["file"]
    if platform in music_platforms(cfg) or not video.get("script_id") or generated_track(video["script_id"]):
        return main
    clean = no_music_path(video["script_id"])
    if clean.exists():
        return clean
    old = OUTPUT / f"naver_{video['script_id']}.mp4"          # tên cũ (chỉ kênh Hàn dựng, trước 01/12/2026)
    if old.exists():
        return old
    log.warning("Video #%s chưa có bản không nhạc nền — %s nhận bản có nhạc", video.get("id"), platform)
    return main
