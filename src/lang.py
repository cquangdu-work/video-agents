"""NGÔN NGỮ + KÊNH (20/11/2026, Du chốt mở kênh tiếng Hàn).

Cùng một bộ code chạy được nhiều kênh: mỗi kênh là một file cấu hình (config/channel.yaml = kênh Việt,
config/channel_ko.yaml = kênh Hàn) và một thư mục chạy riêng trên VM (dữ liệu, token, video, .env riêng —
đều nằm ngoài git). Chọn kênh bằng biến môi trường CHANNEL_CONFIG (trong .env của thư mục đó); không đặt
thì là kênh Việt, nên kênh Việt chạy y như trước.

Ngôn ngữ của kênh (`channel.language`: vi | ko) quyết định:
- CÁCH VIẾT SỐ: Việt 1.234,5 · Hàn 1,234.5. Bảng số đưa cho Biên kịch phải đúng kiểu người xem đọc — người
  Hàn đọc "2.462" (kiểu Việt = hai nghìn bốn trăm) thành 2,462 (hai phẩy bốn), sai 1.000 lần, mà cổng chống bịa
  số so chữ số nên không bắt được.
- CÁCH NÓI SỐ LỚN: Việt nghìn/triệu/tỷ (bội 1.000) · Hàn 만/억/조 (bội 10.000) — cổng đối chiếu số phải thử
  cả các bội đó ("5,170만 명" = 51.700.000).
- Nhận dạng giọng (Whisper), chữ trong bảng số / lời nhắc model (giai đoạn sau).
"""
import contextvars
import functools
import os
import re
from contextlib import contextmanager
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = "config/channel.yaml"
SUPPORTED = ("vi", "ko")

LOCALES = {
    "vi": {"dec": ",", "thou": ".", "whisper": "vi", "name": "tiếng Việt",
           "scales": ((1e12, "nghìn tỷ"), (1e9, "tỷ"), (1e6, "triệu")), "about": "khoảng"},
    "ko": {"dec": ".", "thou": ",", "whisper": "ko", "name": "tiếng Hàn",
           "scales": ((1e12, "조"), (1e8, "억"), (1e4, "만")), "about": "약"},
}
# bội số khi đối chiếu "số viết gọn" với số trong bảng: 5 triệu = 5000000; 5,170만 = 51700000
SCALE_DIVISORS = {"vi": (1e3, 1e6, 1e9), "ko": (1e3, 1e4, 1e6, 1e8, 1e9, 1e12)}

# Ngôn ngữ tạm (lang.using) theo NGỮ CẢNH thực thi, không phải biến toàn cục (03/12/2026): bot duyệt chạy việc nền
# trong thread — biến toàn cục đổi tạm ở luồng chính (vd /chude so tên Việt) thì thread kia đọc nhầm ngôn ngữ.
_OVERRIDE = contextvars.ContextVar("lang_override", default=None)


def config_path() -> Path:
    """File cấu hình của kênh đang chạy: CHANNEL_CONFIG (biến môi trường, hoặc trong .env), mặc định kênh Việt.
    Đọc .env trực tiếp vì nhiều module tính đường dẫn lúc import, trước khi main() gọi load_dotenv."""
    name = os.getenv("CHANNEL_CONFIG") or _env_channel()
    p = Path(name or DEFAULT_CONFIG)
    return p if p.is_absolute() else ROOT / p


_ENV_SEEN = {}


def _env_channel():
    """CHANNEL_CONFIG trong .env, nhớ theo giờ sửa file (03/12/2026): kênh Việt không đặt biến này nên trước đây MỖI lần
    gọi lang.code() (định dạng số, chọn câu...) là một lần đọc + phân tích .env từ đĩa."""
    env = ROOT / ".env"
    try:
        mtime = env.stat().st_mtime
    except OSError:
        return None
    hit = _ENV_SEEN.get(str(env))
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        from dotenv import dotenv_values
        name = dotenv_values(env).get("CHANNEL_CONFIG")
    except Exception:
        name = None
    _ENV_SEEN[str(env)] = (mtime, name)
    return name


@functools.lru_cache(maxsize=8)
def _language_of(path: str) -> str:
    try:
        cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        code = str((cfg.get("channel") or {}).get("language") or "vi").lower()
    except (OSError, yaml.YAMLError):
        code = "vi"
    if code not in SUPPORTED:
        raise ValueError(f"Ngôn ngữ kênh chưa hỗ trợ: {code} (có: {', '.join(SUPPORTED)})")
    return code


def code() -> str:
    """Mã ngôn ngữ của kênh đang chạy ("vi" | "ko")."""
    return _OVERRIDE.get() or _language_of(str(config_path()))


@contextmanager
def using(language: str):
    """Tạm chạy như kênh ngôn ngữ khác (test, công cụ)."""
    if language not in SUPPORTED:
        raise ValueError(language)
    token = _OVERRIDE.set(language)
    try:
        yield
    finally:
        _OVERRIDE.reset(token)


def locale() -> dict:
    return LOCALES[code()]


# ------------------------------------------------------------------ viết số
def fixed(x: float, decimals: int = 0) -> str:
    """Số với ĐÚNG `decimals` chữ số lẻ theo kiểu của kênh: 1234567.8 -> '1.234.567,8' (vi) | '1,234,567.8' (ko)."""
    s = f"{x:,.{decimals}f}"
    loc = locale()
    return s.replace(",", "\0").replace(".", loc["dec"]).replace("\0", loc["thou"])


def readable(x: float) -> str:
    """Làm tròn vừa đủ để ĐỌC rồi viết theo kiểu của kênh: 36226.97 -> '36.227' | '36,227';
    83.74 -> '83,7' | '83.7'; 0.721 -> '0,72' | '0.72'. Bỏ số 0 thừa (8,90 -> 8,9)."""
    a = abs(x)
    decimals = 0 if a >= 100 else 1 if a >= 10 else 2
    s = f"{x:,.{decimals}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    loc = locale()
    return s.replace(",", "\0").replace(".", loc["dec"]).replace("\0", loc["thou"])


def spoken_scale(x: float) -> str:
    """Cách nói gọn của số rất lớn: 100987686 -> ' (khoảng 101 triệu)' | ' (약 1.01억)'; 51700000 (ko) ->
    ' (약 5,170만)'. Số nhỏ -> ''."""
    loc = locale()
    for size, word in loc["scales"]:
        if abs(x) >= size:
            scaled = x / size
            if code() == "ko":
                if size == 1e4:                            # 만: số nguyên, có dấu phẩy ngăn nghìn
                    return f" ({loc['about']} {fixed(round(scaled))}{word})"
                return f" ({loc['about']} {readable(scaled)}{word})"
            return f" ({loc['about']} {readable(scaled)} {word})"
    return ""


def parse(s: str) -> float:
    """Ngược lại readable/fixed theo kiểu của kênh: '36.227' (vi) | '36,227' (ko) -> 36227."""
    loc = locale()
    return float(str(s).strip().replace(loc["thou"], "").replace(loc["dec"], "."))


# ------------------------------------------------------------------ câu chữ do code viết
def pick(**variants) -> str:
    """Câu theo ngôn ngữ của kênh: pick(vi=f"...", ko=f"..."). Đặt hai bản cạnh nhau ngay chỗ dùng để
    bản Việt giữ nguyên từng chữ (test cũ, cổng đọc lại tóm tắt) và bản Hàn dễ soát. Thiếu bản -> bản Việt."""
    return variants.get(code(), variants["vi"])


_DIGIT_BATCHIM = set("013678")      # 영/일/삼/육/칠/팔 có phụ âm cuối; 이/사/오/구 không


def _batchim(word: str):
    """(có phụ âm cuối?, phụ âm cuối là ㄹ?) của chữ cuối — để chọn trợ từ tiếng Hàn."""
    w = str(word).rstrip(" )]%").strip()
    if not w:
        return False, False
    ch = w[-1]
    if "가" <= ch <= "힣":
        final = (ord(ch) - 0xAC00) % 28
        return final != 0, final == 8
    if ch.isdigit():
        return ch in _DIGIT_BATCHIM, ch in "178"            # 일/칠/팔 kết thúc bằng ㄹ
    return False, False


def josa(word: str, pair: str) -> str:
    """Gắn trợ từ đúng âm: josa("한국", "이/가") -> "한국이"; josa("일본", "은/는") -> "일본은";
    josa("미국", "을/를") -> "미국을"; josa("베트남", "으로/로") -> "베트남으로"."""
    has, rieul = _batchim(word)
    with_final, without = pair.split("/")
    if pair == "으로/로":
        return f"{word}{'로' if (not has or rieul) else '으로'}"
    return f"{word}{with_final if has else without}"


def with_unit(value: str, unit: str) -> str:
    """Số + đơn vị: tiếng Việt cách một dấu cách ("83,7 tuổi"); tiếng Hàn viết liền ("83.7세", "5,170만 명")."""
    unit = (unit or "").strip()
    if not unit:
        return value
    return f"{value}{unit}" if code() == "ko" else f"{value} {unit}"


# Bậc số kiểu Anh dịch thẳng sang tiếng Hàn ("1.3 십억 km" = 1,3 tỷ km): người Hàn nói "13억 km". Ca thật 30/11/2026
# kênh Hàn video #18 (nguồn tiếng Anh "1.3 billion km"): lời đọc "13억 km" nhưng cảnh số lớn hiện "1.3 / 십억 km".
_KO_REBASE = (("천억", 1000, "억"), ("백억", 100, "억"), ("십억", 10, "억"), ("천만", 1000, "만"), ("십만", 10, "만"))
_KO_COUNT = re.compile(r"\s*(명|개|건|대|원|마리|가구|회|곳|그루|채)\b")


def ko_rebase(value: float, unit: str) -> tuple:
    """Kênh Hàn: đổi đơn vị có bậc kiểu Anh về 만/억 -> (giá trị, đơn vị). (1.3, "십억 km") -> (13, "억 km");
    (2.5, "백만 명") -> (250, "만 명"). "백만 톤 / 백만 달러" giữ nguyên (cách viết thường gặp trong thống kê Hàn).
    Kênh khác hoặc đơn vị bình thường: trả nguyên."""
    unit = str(unit or "")
    if code() != "ko":
        return value, unit
    stripped = unit.lstrip()
    for prefix, factor, base in _KO_REBASE:
        if stripped.startswith(prefix):
            return value * factor, base + stripped[len(prefix):]
    if stripped.startswith("백만") and _KO_COUNT.match(stripped[2:]):
        return value * 100, "만" + stripped[2:]
    return value, unit


def scale_divisors() -> tuple:
    return SCALE_DIVISORS[code()]


def whisper_code() -> str:
    return locale()["whisper"]
