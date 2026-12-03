"""Kho nhạc nền TỰ TẠO bằng Google Lyria (Du chốt "cách B" 01/12/2026).

Vì sao: kho cũ chỉ 12 bài YouTube Audio Library, (1) bài nào cũng lặp lại qua hàng chục video — trang chính sách spam
của YouTube nêu "cùng nhạc nền lặp lại qua nhiều video" là dấu hiệu sản xuất hàng loạt; (2) giấy phép thư viện chỉ chắc
chắn trên YouTube nên Reels / Instagram / TikTok phải đăng bản KHÔNG nhạc (src/publish/music_rights.py). Điều khoản
Gemini API (đọc 01/12/2026): "Google won't claim ownership over that content" — người dùng chịu trách nhiệm, Google có
thể tạo nội dung tương tự cho người khác. Bài tự tạo dùng được trên mọi nền tảng.

Cách làm (tiết kiệm): KHÔNG tạo nhạc cho từng video — mỗi tuần (lượt Phân tích Chủ nhật) tạo thêm vài bài vào thư mục
nhạc chung của hai kênh (assets/music/ là liên kết dùng chung), tới khi mỗi tâm trạng đủ `target_per_mood` bài thì
dừng; music.choose_track ưu tiên bài tự tạo. Lyria không có gói miễn phí -> key TRẢ PHÍ (src/gemini_paid.py, chung trần
ngày / tháng, hết số dư thì ngừng, không trừ thẻ). Giá ghi trong bảng giá: lyria-3.5 ~$0,08 / bài.

API (tài liệu chính thức): POST /v1beta/interactions {"model", "input": "<mô tả>"} — độ dài và "không lời" chỉ điều
khiển bằng mô tả; kết quả MP3 (mặc định) ở steps[].content[] có type "audio", có dấu SynthID.
"""
import base64
import logging
import random
from datetime import datetime, timezone
from pathlib import Path

import requests

from .music import GENERATED_TAG as TAG, MOODS, MUSIC_DIR, scan_library

log = logging.getLogger(__name__)

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
API_REVISION = "2026-05-20"
MODEL = "lyria-3.5"
BASE = ("Instrumental only, no vocals, no singing, no spoken words. Background music for a short data-visualization "
        "explainer video: steady and unobtrusive under a narrator, no sudden drops, no loud hits, smooth ending, "
        "about 90 seconds long.")
PALETTES = {
    "calm": ["soft piano and warm pads, 80 BPM", "gentle acoustic guitar and light marimba, 90 BPM",
             "lo-fi electric piano with soft brushed drums, 85 BPM", "airy synth arpeggios over a subtle pulse, 95 BPM",
             "felt piano and soft strings, curious and thoughtful, 88 BPM"],
    "bright": ["upbeat plucked synths with light percussion, 112 BPM", "positive acoustic guitar strums and claps, 115 BPM",
               "playful marimba and round bass, 105 BPM", "modern light pop with piano chords, 118 BPM",
               "bouncy pizzicato strings and glockenspiel, 110 BPM"],
    "serious": ["low strings and sparse piano, reflective, 70 BPM", "dark ambient pads with a slow heartbeat pulse, 72 BPM",
                "minimal cello and piano, thoughtful and restrained, 76 BPM",
                "restrained synth bass with soft ticking percussion, 84 BPM", "solemn felt piano with distant pads, 68 BPM"],
}


RECITATION_TRIES = 3


def generated(folder: Path = MUSIC_DIR) -> list:
    return [t for t in scan_library(folder) if TAG in t["name"]]


def prompt_for(mood: str, seed: str) -> str:
    rng = random.Random(seed)
    return f"{mood.capitalize()} mood: {rng.choice(PALETTES[mood])}. {BASE}"


def file_name(mood: str, day: str, k: int) -> str:
    """'calm-Lyria 20261201-1 - Google Lyria.mp3' — tiền tố tâm trạng như kho cũ (music.mood_of_file)."""
    return f"{mood}-Lyria {day}-{k} - {TAG}.mp3"


def generate(prompt: str, out_path: Path, post=None, timeout: int = 300) -> Path:
    """Một bài -> file MP3. Lỗi -> ngoại lệ (người gọi ghi log, không làm hỏng lượt chạy)."""
    from .. import gemini_paid
    if not gemini_paid.available():
        raise RuntimeError("key trả phí chưa có / đã chạm trần ngày-tháng / hết số dư")
    r = (post or requests.post)(URL, headers={"x-goog-api-key": gemini_paid.key(), "Api-Revision": API_REVISION},
                                json={"model": MODEL, "input": prompt}, timeout=timeout)
    if r.status_code != 200:
        if r.status_code == 402 or gemini_paid.is_depleted(r.text):
            gemini_paid.mark_depleted()
        raise RuntimeError(f"Lyria HTTP {r.status_code}: {r.text[:200]}")
    data = r.json()
    audio = next(c["data"] for step in data.get("steps") or [] if step.get("type") == "model_output"
                 for c in step.get("content") or [] if c.get("type") == "audio")
    gemini_paid.record("music")
    # ghi nguyên tử: kênh kia đang chọn nhạc không bao giờ thấy file mp3 ghi dở
    from ..filelock import atomic_write_bytes
    atomic_write_bytes(out_path, base64.b64decode(audio))
    return out_path


def refill(cfg: dict, folder: Path = MUSIC_DIR, now: datetime = None, post=None) -> list:
    """Thêm bài cho tuần này (cấu hình `music.generate`: per_week, target_per_mood). Tâm trạng ít bài nhất làm trước.
    Hai kênh dùng chung thư mục nhạc: kênh chạy sau trong tuần thấy bài của kênh trước nên không tạo trùng."""
    g = ((cfg or {}).get("music") or {}).get("generate") or {}
    if not g.get("enabled", False):
        return []
    now = now or datetime.now(timezone.utc)
    # Khoá cả lượt (03/12/2026): hai kênh chạy trùng giờ (sau khi VM khởi động lại, timer bị lỡ chạy dồn) thì cùng thấy
    # "tuần này chưa có bài" -> tạo gấp đôi (tốn gấp đôi tiền) và ghi đè cùng tên file. Kênh sau chờ, rồi mới đếm bài.
    from ..filelock import locked
    folder.mkdir(parents=True, exist_ok=True)
    with locked(folder / ".lyria"):
        return _refill(g, folder, now, post)


def _refill(g: dict, folder: Path, now: datetime, post) -> list:
    per_week, target = int(g.get("per_week", 6)), int(g.get("target_per_mood", 16))
    year, week, _ = now.isocalendar()
    have = generated(folder)

    def this_week(t) -> bool:
        try:
            d = datetime.strptime(t["name"].split("Lyria ")[1][:8], "%Y%m%d")
            return d.isocalendar()[:2] == (year, week)
        except (IndexError, ValueError):
            return False

    budget = per_week - sum(1 for t in have if this_week(t))
    count = {m: sum(1 for t in have if t["mood"] == m) for m in MOODS}
    made, day = [], now.strftime("%Y%m%d")
    while budget > 0:
        mood = min(MOODS, key=lambda m: (count[m], MOODS.index(m)))
        if count[mood] >= target:
            break
        k = 1
        while (folder / file_name(mood, day, k)).exists():
            k += 1
        path = folder / file_name(mood, day, k)
        ok = False
        for attempt in range(RECITATION_TRIES):
            try:
                generate(prompt_for(mood, f"{day}-{mood}-{k}-{attempt}"), path, post=post)
                ok = True
                break
            except Exception as exc:
                # "recitation": Google chặn bài tạo ra giống bài có sẵn — NGẪU NHIÊN (đo 01/12/2026: cùng kiểu mô tả, lượt
                # sau lại qua) -> thử phối khí khác. Lỗi khác (hết tiền, trần, mạng): dừng cả lượt.
                log.warning("Không tạo được nhạc Lyria (%s, lần %d): %s", mood, attempt + 1, exc)
                if "recitation" not in str(exc):
                    break
        if not ok:
            break
        log.info("Nhạc Lyria mới: %s", path.name)
        made.append(path)
        count[mood] += 1
        budget -= 1
    return made


def main():
    import argparse
    import sys
    from dotenv import load_dotenv
    from ..main import load_config
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")
    ap = argparse.ArgumentParser(description="Kho nhạc nền tự tạo (Google Lyria)")
    ap.add_argument("cmd", choices=["status", "refill"])
    args = ap.parse_args()
    if args.cmd == "refill":
        for p in refill(load_config()):
            print("+", p.name)
    have = generated()
    print("Bài tự tạo:", {m: sum(1 for t in have if t["mood"] == m) for m in MOODS})


if __name__ == "__main__":
    main()
