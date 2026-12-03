"""Giọng đọc bằng Gemini TTS (quyết định của Du 11/11/2026: giọng AI trước,
sau này muốn đổi sang giọng nhân bản của Du thì chỉ thay file này).

Chống "giọng máy đều đều" (luật chính sách): mỗi câu được kèm chỉ dẫn phong cách
đọc, và model TTS thế hệ mới tự nhấn nhá theo nội dung.
"""
import base64
from contextlib import contextmanager
import logging
import os
import time
import wave
from pathlib import Path

import requests

from ..filelock import atomic_write_bytes

log = logging.getLogger(__name__)

# QUAN TRỌNG: gemini-3.8-flash-tts đọc NGUYÊN VĂN mọi chữ trong text — đã thử
# chỉ dẫn phong cách cả tiếng Việt lẫn tiếng Anh đều bị đọc ra loa. Vì vậy chỉ
# gửi đúng nội dung; muốn đổi chất giọng thì đổi TTS_VOICE trong .env.
STYLE = ""

# CHỈ ĐẠO GIỌNG (01/12/2026, Du chọn mẫu C sau khi nghe A/B): tài liệu Gemini 3.8 TTS — chỉ dẫn phong cách KHÔNG đặt
# trong text (sẽ bị đọc ra loa, như ghi chú trên) mà trong `speech_metadata.style` của Interactions API. Trước đó giọng
# chưa từng được chỉ đạo ("giọng máy đều đều không chỉnh" là điều chính sách YouTube nhắc). Model khác (3.1, 2.5) vẫn đi
# đường generateContent cũ. Đổi chỉ dẫn cố định: TTS_STYLE trong .env; để trống thì tự chỉnh sắc thái theo tâm trạng
# lời đọc (calm / bright / serious, cùng bộ từ khoá với nhạc nền src/audio/music.py).
DEFAULT_DIRECTION = ("Clear, curious documentary narrator. Warm and lively, natural conversational pace, "
                     "light emphasis on the key numbers, never monotone.")
MOOD_DIRECTIONS = {
    "calm": DEFAULT_DIRECTION,
    "bright": ("Clear, upbeat documentary narrator. Warm, energetic and engaging conversational pace, "
               "crisp emphasis on breakthrough numbers and milestones, never monotone."),
    "serious": ("Clear, measured documentary narrator. Calm, grounded and earnest tone, "
                "deliberate pacing with thoughtful weight on key statistics, never sensational or monotone."),
}
INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
_forced_mood = None


@contextmanager
def using_mood(mood: str):
    """Giữ sắc thái của cả kịch bản cho mọi lần gọi synth bên trong (kể cả câu lẻ đọc bù)."""
    global _forced_mood
    prev = _forced_mood
    _forced_mood = mood
    try:
        yield
    finally:
        _forced_mood = prev


def uses_interactions(model: str) -> bool:
    return str(model).startswith("gemini-3.8")


def direction(text: str = "", mood: str = None) -> str:
    custom = os.getenv("TTS_STYLE", "").strip()
    if custom:
        return custom
    picked = mood or _forced_mood
    if not picked and text:
        from .music import pick_mood
        picked = pick_mood(text)
    return MOOD_DIRECTIONS.get(picked or "calm", DEFAULT_DIRECTION)


def _post(model: str, key: str, text: str, voice: str, timeout: int, mood: str = None):
    """Một lượt gọi TTS. Model 3.8: Interactions API + chỉ đạo giọng; model cũ: generateContent."""
    if uses_interactions(model):
        body = {"model": model,
                "input": [{"type": "user_input", "content": [{"type": "text", "text": text, "annotations": [
                    {"type": "speech_metadata", "style": direction(text, mood)}]}]}],
                "response_format": {"type": "audio"},
                "generation_config": {"speech_config": [{"voice": voice}]}}
        return requests.post(INTERACTIONS_URL, headers={"x-goog-api-key": key}, json=body, timeout=timeout)
    body = {"contents": [{"parts": [{"text": STYLE + text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
    return requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                         headers={"x-goog-api-key": key}, json=body, timeout=timeout)


def _audio(model: str, data: dict) -> bytes:
    """Âm thanh WAV trong câu trả lời (hai API trả về hai khuôn khác nhau). Không có -> KeyError/IndexError."""
    if uses_interactions(model):
        part = next(c for step in data["steps"] for c in step.get("content") or [] if c.get("type") == "audio")
        return base64.b64decode(part["data"])
    return base64.b64decode(data["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])

MAX_TRIES = 3            # số lần thử mỗi model khi lỗi là nhất thời (quá tải, quota phút)
MAX_WAIT = 150           # giây — trần cho một lần chờ


class QuotaExhausted(RuntimeError):
    """MỌI model TTS đều hết quota. Đây là lỗi TẠM THỜI của dịch vụ, không phải tại
    kịch bản: assemble bắt lỗi này để thoát bằng mã riêng, daily không tính là hỏng."""


# Model đã cạn quota trong tiến trình này -> các cảnh sau bỏ qua luôn, khỏi chờ lại.
# (Mỗi lượt assemble là một tiến trình mới nên sang hôm sau tập này tự rỗng.)
_spent = set()
_paid_ok = {True}        # rỗng = key trả phí đã chạm trần / hết tiền trong tiến trình này (src/gemini_paid.py)


def _model_chain() -> list:
    """Model chính + dự phòng. Free tier giới hạn quota THEO NGÀY cho TỪNG model,
    nên khi một model cạn (429 dai dẳng) thì nhảy sang model khác, bucket khác."""
    chain = [os.getenv("TTS_MODEL", "gemini-3.8-flash-lite-tts")]
    chain += [m.strip() for m in os.getenv("TTS_MODEL_FALLBACKS", "").split(",") if m.strip()]
    return chain


def _quota_info(resp) -> tuple:
    """Đọc thân lỗi 429 của Gemini -> (cạn quota NGÀY?, số giây API bảo chờ, mô tả ngắn).

    Thân lỗi có dạng {"error": {"message": ..., "details": [
        {"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]},
        {"retryDelay": "34s"}]}}
    Quota NGÀY thì chờ vài phút vô ích (tới khoảng 16-17h giờ Hàn mới hồi) -> đổi model
    ngay. Quota PHÚT thì chờ đúng số giây API báo là qua. Đọc không ra thì trả về
    (False, None, ...) để bên gọi xử lý kiểu thận trọng: chờ rồi thử lại.
    """
    try:
        err = resp.json().get("error", {})
        details = [d for d in err.get("details", []) if isinstance(d, dict)]
    except (ValueError, AttributeError):
        return False, None, (getattr(resp, "text", "") or "")[:160]
    quota_ids, delay = [], None
    for d in details:
        quota_ids += [str(v.get("quotaId", "")) for v in d.get("violations", [])
                      if isinstance(v, dict)]
        if "retryDelay" in d:
            try:
                delay = float(str(d["retryDelay"]).rstrip("s"))
            except ValueError:
                pass
    daily = any("PerDay" in q for q in quota_ids)
    note = ", ".join(q for q in quota_ids if q) or str(err.get("message", ""))[:160]
    return daily, delay, note


def synth(text: str, out_path: Path, timeout: int = 120) -> Path:
    """Một câu/đoạn -> file WAV. Thử lại khi quá tải; cạn quota thì đổi model dự phòng.

    Các model cùng tên giọng (TTS_VOICE) nghe gần nhau nhưng không giống hệt —
    một video lỡ trộn 2 model vẫn nghe ổn, có log warning để biết mà nghe lại kỹ.
    """
    voice = os.getenv("TTS_VOICE", "Kore")
    key = os.getenv("GEMINI_API_KEY")
    chain = _model_chain()
    last = "chưa gọi được model nào"
    for model in chain:
        if model in _spent:
            continue
        if model != chain[0]:
            log.warning("TTS dùng model dự phòng: %s", model)
        for attempt in range(MAX_TRIES):
            wait = 45 * (attempt + 1)
            try:
                r = _post(model, key, text, voice, timeout)
            except requests.RequestException as exc:      # rớt mạng, quá giờ
                # Chỉ ghi TÊN lỗi: nội dung lỗi của requests chứa cả URL kèm khoá API
                why = type(exc).__name__
                last = f"{model}: {why}"
                log.warning("TTS %s lỗi mạng (%s) — chờ %ds thử lại", model, why, wait)
                time.sleep(wait)
                continue
            if r.status_code == 200:
                try:
                    audio = _audio(model, r.json())                    # audio/wav sẵn
                except (KeyError, IndexError, TypeError, ValueError, StopIteration):
                    # Thỉnh thoảng model trả 200 mà không kèm âm thanh -> thử lại như quá tải
                    last = f"{model}: trả về 200 nhưng không có âm thanh"
                    log.warning("TTS %s không trả âm thanh — chờ %ds thử lại", model, wait)
                    time.sleep(wait)
                    continue
                # ghi nguyên tử (03/12/2026): file giọng cụt vì sập giữa lúc ghi sẽ bị lượt sau coi là "đã có giọng"
                atomic_write_bytes(out_path, audio)
                return out_path
            if r.status_code == 429:
                daily, delay, note = _quota_info(r)
                last = f"{model}: HTTP 429 ({note})"
                if daily:
                    log.warning("TTS %s hết quota NGÀY (%s) — bỏ qua model này", model, note)
                    _spent.add(model)
                    break
                if attempt == MAX_TRIES - 1:
                    # Chờ đủ kiểu vẫn 429 -> coi như cạn, để các cảnh sau khỏi chờ lại
                    log.warning("TTS %s vẫn 429 sau %d lần (%s) — bỏ qua model này",
                                model, MAX_TRIES, note)
                    _spent.add(model)
                    break
                if delay is not None:
                    wait = min(delay + 2, MAX_WAIT)
                log.warning("TTS %s chạm giới hạn (%s) — chờ %.0fs thử lại", model, note, wait)
                time.sleep(wait)
            elif r.status_code >= 500:                    # máy chủ quá tải: chờ là qua
                last = f"{model}: HTTP {r.status_code}"
                log.warning("TTS %s quá tải (HTTP %d) — chờ %ds thử lại",
                            model, r.status_code, wait)
                time.sleep(wait)
            else:   # 400/403/404: sai tên model, khoá hỏng... thử lại cũng vậy -> model kế
                last = f"{model}: HTTP {r.status_code} {r.text[:200]}"
                log.warning("TTS %s từ chối (HTTP %d): %s", model, r.status_code, r.text[:200])
                break
    # Mọi model miễn phí cạn quota NGÀY -> đọc bằng key trả phí (tín dụng Google AI Pro, src/gemini_paid.py) thay vì
    # chờ lượt chạy bù buổi chiều. Một video ~1 lượt gọi (đọc gộp cả bài).
    spent = [m for m in chain if m in _spent]
    if spent and _paid_ok:
        from .. import gemini_paid
        if gemini_paid.available():
            try:
                r = _post(chain[0], gemini_paid.key(), text, voice, timeout)
            except requests.RequestException as exc:
                r, last = None, f"{chain[0]} (trả phí): {type(exc).__name__}"
            if r is not None and r.status_code == 200:
                try:
                    audio = _audio(chain[0], r.json())
                    atomic_write_bytes(out_path, audio)
                    gemini_paid.record("tts")
                    log.warning("TTS: hết hạn mức miễn phí — đã đọc bằng key trả phí (%s)", chain[0])
                    return out_path
                except (KeyError, IndexError, TypeError, ValueError, StopIteration):
                    last = f"{chain[0]} (trả phí): 200 nhưng không có âm thanh"
            elif r is not None:
                last = f"{chain[0]} (trả phí): HTTP {r.status_code} {r.text[:120]}"
                if r.status_code == 402 or gemini_paid.is_depleted(r.text):
                    gemini_paid.mark_depleted()
                    _paid_ok.clear()
                elif r.status_code == 429:
                    _paid_ok.clear()                     # key trả phí cũng chạm trần: thôi trong tiến trình này
            log.warning("TTS bằng key trả phí không thành: %s", last)
    # Có model cạn quota -> chạy lại sau là được (kể cả khi model dự phòng khác bị
    # lỗi kiểu khác, ví dụ ghi sai tên): báo "tạm thời". Còn lại mới là hỏng thật.
    if spent:
        raise QuotaExhausted(f"Hết quota TTS ({', '.join(spent)}). Lỗi cuối: {last}")
    raise RuntimeError(f"TTS thất bại trên mọi model: {last}")


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()
