"""Cầu nối Python -> engine dựng hình Remotion (thư mục render-web/).

Python vẫn làm chủ mọi thứ quan trọng: số liệu (lấy từ bảng gốc), mốc thời gian (từ giọng
đọc thật + Whisper), lời phụ đề (từ kịch bản). File này chỉ đóng gói chúng thành một JSON
"props" rồi gọi `npx remotion render`. Phía Remotion không tự sinh con số nào.

    words = words_from_ass(Path("data/render/subs.ass"))
    render(props, Path("out.mp4"))
"""
import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

from .. import lang
from . import geo
from .base import brand

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent.parent
WEB = ROOT / "render-web"

_ASS_LINE = re.compile(r"^Dialogue: \d+,(\d+):(\d\d):(\d\d\.\d\d),(\d+):(\d\d):(\d\d\.\d\d),[^,]*,[^,]*,"
                       r"[^,]*,[^,]*,[^,]*,[^,]*,(.*)$")
_TAG = re.compile(r"\{[^}]*\}")


def _secs(h, m, s) -> float:
    return int(h) * 3600 + int(m) * 60 + float(s)


def words_from_ass(path: Path) -> list:
    """Đọc lại phụ đề .ass mà src/audio/subtitles.py đã ghi (mỗi dòng = một cụm, từ đang đọc
    được tô màu) -> [{"w": từ, "s": bắt đầu, "e": kết thúc, "c": số cụm}].
    Dùng cho video đã dựng trước khi assemble lưu sẵn words.json."""
    out, chunk, last_plain = [], -1, None
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        m = _ASS_LINE.match(line)
        if not m:
            continue
        start, end, text = _secs(*m.group(1, 2, 3)), _secs(*m.group(4, 5, 6)), m.group(7)
        plain = _TAG.sub("", text)
        if plain != last_plain:
            chunk, last_plain = chunk + 1, plain
        hit = re.search(r"\{\\c&H0003B7FF&\}([^{]*)\{", text)   # từ được tô = từ đang đọc
        if hit:
            out.append({"w": hit.group(1).strip(), "s": round(start, 3), "e": round(end, 3), "c": chunk})
    return out


def find_word(words: list, pattern: str, after: float = 0.0, before: float = 1e9):
    """Mốc bắt đầu của từ đầu tiên khớp `pattern` (regex, không phân biệt hoa thường) trong khoảng
    [after, before). Dùng để cho hình xuất hiện ĐÚNG lúc lời đọc nói tới."""
    rx = re.compile(pattern, re.I)
    for w in words:
        if after <= w["s"] < before and _word_hits(rx, w["w"]):
            return w["s"]
    return None


_WORD_TAIL = re.compile(r"[%‰]?[가-힣]{0,4}")


def _word_hits(rx, word: str) -> bool:
    """Từ của lời đọc khớp mẫu: cả từ, hoặc mẫu + đuôi % / chữ Hàn (đơn vị, trợ từ). 03/12/2026: so khớp NGUYÊN từ
    trượt với "68,6%", "83.7세입니다.", "인공지능이" -> chú thích số + tiếng thụp và mục Orbit không bao giờ bám đúng lời
    đọc ở kênh Hàn và với số %. Số không được khớp phần đầu của số dài hơn ("68" không khớp "68,6")."""
    w = word.strip(".,?!:;\"'“”()")
    m = rx.match(w)
    if not m:
        return False
    rest = w[m.end():]
    if rest[:1].isdigit() or (rest[:1] in (".", ",") and rest[1:2].isdigit()):
        return False
    return bool(_WORD_TAIL.fullmatch(rest))


def scene_spans(spec: list) -> list:
    """Spec đã có thời lượng thật (script_<id>_final.yaml) -> [(bắt đầu, kết thúc, cảnh)]."""
    t, out = 0.0, []
    for sc in spec:
        out.append((round(t, 3), round(t + float(sc["seconds"]), 3), sc))
        t += float(sc["seconds"])
    return out


_PALETTE_RULES = [
    ("nature", re.compile(
        r"khí hậu|ấm lên|nhiệt độ|co2|khí thải|ô nhiễm|pm2\.?5|rừng|che phủ|điện mặt trời|năng lượng tái tạo|"
        r"thủy điện|thuỷ điện|điện gió|than đá|nông nghiệp|lúa gạo|hạt điều|thủy sản|thuỷ sản|"
        r"기후|온난화|탄소|이산화탄소|초미세먼지|산림|재생에너지|태양광|풍력|석탄|농업|양식", re.I)),
    ("demography", re.compile(
        r"dân số|mức sinh|tỷ suất sinh|tuổi thọ|65 tuổi|già hóa|già hoá|tử vong|sức khỏe|sức khoẻ|y tế|béo phì|"
        r"hút thuốc|giáo dục|đi học|đại học|"
        r"인구|출산|출생|혼인|기대수명|고령|65세|영아|사망|의료|비만|흡연|교육|취학|1인\s*가구", re.I)),
]


def palette_for(spec: list = None) -> str:
    """Tên bảng sắc độ nền ('default' | 'nature' | 'demography') theo chủ đề của spec."""
    if not spec:
        return "default"
    parts = []
    for sc in spec:
        if isinstance(sc, dict):
            p = sc.get("params") or {}
            parts += [str(p.get("title") or ""), str(p.get("text") or ""), str(sc.get("voice") or "")]
    hay = " ".join(parts)
    for name, rx in _PALETTE_RULES:
        if rx.search(hay):
            return name
    return "default"


def brand_props(spec: list = None) -> dict:
    b = brand()
    pal = ((b.get("palettes") or {}).get(palette_for(spec))) or {}
    # tên kênh ở logo góc theo ngôn ngữ kênh (brand.yaml intro.text_<mã>; thiếu thì tên kênh Việt)
    return {**b["colors"], **pal, "channel": b["intro"].get(f"text_{lang.code()}") or b["intro"]["text"]}


def node_env() -> tuple:
    """(lệnh npx, biến môi trường) để chạy Remotion.

    REMOTION_NODE_DIR (trong .env, ví dụ ~/.local/node24/bin) = dùng bộ Node RIÊNG của dự án, đặt
    lên đầu PATH. Lý do (19/11/2026): Node 20 hệ thống trên VM đã hết hạn hỗ trợ từ 4/2026, nhưng
    máy còn chạy dịch vụ khác của Du — nâng Node hệ thống có thể làm hỏng dịch vụ đó. Không đặt
    biến (hoặc thư mục không tồn tại) thì dùng Node trên PATH như trước."""
    env = dict(os.environ)
    node_dir = Path(os.getenv("REMOTION_NODE_DIR", "") or "~/__none__").expanduser()
    if os.getenv("REMOTION_NODE_DIR") and node_dir.is_dir():
        env["PATH"] = str(node_dir) + os.pathsep + env.get("PATH", "")
    path = env.get("PATH")
    npx = shutil.which("npx", path=path) or shutil.which("npx.cmd", path=path) or "npx"
    return npx, env


def render(props: dict, out: Path, concurrency: int = 3, crf: int = 23, composition: str = "Story") -> Path:
    """Ghi props ra JSON rồi gọi Remotion. Lần đầu trên máy mới cần `npm ci` trong render-web/.
    crf 23: video 72 giây ở mức mặc định (18) nặng 36 MB — sát trần 50 MB của bot Telegram."""
    out.parent.mkdir(parents=True, exist_ok=True)
    props_path = out.with_suffix(".props.json")
    props_path.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")
    npx, env = node_env()
    cmd = [npx, "remotion", "render", "src/index.ts", composition, str(out.resolve()),
           f"--props={props_path.resolve()}", f"--concurrency={concurrency}", f"--crf={crf}",
           "--enforce-audio-track", "--log=error"]
    log.info("Remotion render -> %s", out.name)
    subprocess.run(cmd, cwd=WEB, check=True, env=env)
    return out


# =====================================================================================
# Dịch SPEC (đúng khuôn engine Manim, src/produce.py) -> props của engine Remotion.
# Không đổi gì phía Biên kịch/Sản xuất: cùng spec, chỉ đổi cách vẽ.
# =====================================================================================

_YEAR_WORD = re.compile(r"\bnăm\b|년|연도|\byear", re.I)


def is_year_number(value: float, title: str, suffix: str, voice: str = "") -> bool:
    """Số lớn là MỐC NĂM ("Năm bắt đầu nghiên cứu: 2020", lời đọc "…năm 2027") -> hiện "2020", không "2.020". Không
    đơn vị (hoặc đơn vị "năm"/"년"), và tiêu đề nói về năm hoặc lời đọc gọi số đó là năm; "2.020 chai" là số đếm."""
    s = str(suffix or "").strip().lower()
    if not (float(value).is_integer() and 1800 <= value <= 2100 and s in ("", "năm", "년")):
        return False
    y = str(int(value))
    return bool(_YEAR_WORD.search(str(title or "") + " " + s)
                or re.search(rf"\bnăm\s+{y}\b|{y}\s*년|\b(?:in|since)\s+{y}\b", str(voice or ""), re.I))


LOCATOR_MIN_SECONDS = 1.8    # cảnh định vị tô + hiện tên trong ~0,9 giây (MapView, s.locator)
MAX_LOCATED = 3              # tối đa bấy nhiêu NƯỚC được định vị trong một video (mỗi nước một lần)
# Cảnh có HÌNH (bản đồ, cuộc đua, biểu đồ, thanh so găng có cờ, vòng %) — cảnh chữ / số lớn trên nền trống không tính
PICTURE_KINDS = {"map", "bar_race", "line_chart", "bar_chart", "versus", "percent", "scatter"}


def has_picture(spec: list) -> bool:
    """Video có ít nhất một cảnh hình, hoặc một câu nhắc tên 1-2 nước (cảnh định vị) / ≥ 3 khái niệm cụ thể (sơ đồ orbit).
    Daily không dựng video bài báo toàn chữ (01/12/2026: 6/6 video 30/11 là chữ + số trên nền xanh đậm, xem kém nhất)."""
    for sc in spec or []:
        if not isinstance(sc, dict):
            continue
        if sc.get("template") in PICTURE_KINDS:
            return True
        if sc.get("template") == "statement":
            p = sc.get("params") or {}
            text, voice = str(p.get("text") or ""), str(sc.get("voice") or "")
            if 1 <= len(geo.countries_in(f"{text} {voice}")) <= 2 or 1 <= len(geo.provinces_in(f"{text} {voice}")) <= 2:
                return True
            if len(orbit_concepts(text, voice)) >= 3:
                return True
    return False
WEB_KINDS = {"intro", "statement", "big_number", "versus", "bar_chart", "percent", "line_chart",
             "map", "bar_race", "orbit", "scatter"}
CLIPS = WEB / "public" / "clips"
FLAGS = WEB / "public" / "flags"
FLAG_SRC = WEB / "node_modules" / "flag-icons" / "flags" / "4x3"
ISO2_PATH = ROOT / "assets" / "geo" / "iso3_to_iso2.json"
# Không cắm cờ riêng: đi theo cách gọi tên/ranh giới của Việt Nam trong src/render/geo.py
# (Đài Loan, Hồng Kông, Ma Cao ghi "(Trung Quốc)"; Kosovo, Tây Sahara không công nhận là nước).
NO_FLAG = {"TWN", "HKG", "MAC", "XKX", "KOS", "ESH"}

# (mẫu tìm trong câu viết thường, tên icon ở render-web/src/components/Icons.tsx).
# Thứ tự = ưu tiên: cụm cụ thể đứng trước cụm chung ("điện mặt trời" trước "điện").
ICON_KEYWORDS = [
    (r"điện mặt trời|năng lượng mặt trời", "sun"),
    (r"điện thoại|di động|thuê bao|smartphone", "smartphone"),
    (r"internet|mạng xã hội|trực tuyến|online|wifi", "wifi"),
    (r"xăng|dầu mỏ|nhiên liệu|than đá", "fuel"),
    (r"điện năng|tiêu thụ điện|\bđiện\b|năng lượng|kwh", "zap"),
    (r"khí thải|co2|ô nhiễm|nhà máy|công nghiệp|sản xuất|chế tạo", "factory"),
    (r"rừng|cây xanh|che phủ", "trees"),
    (r"nông nghiệp|lúa|gạo|lương thực|nông dân", "wheat"),
    (r"nhiệt độ|nắng nóng|khí hậu|ấm lên", "thermometer"),
    (r"nước sạch|nguồn nước", "droplets"),
    (r"giáo dục|học sinh|sinh viên|trường học|đại học|biết chữ", "graduation-cap"),
    (r"bệnh viện|bác sĩ|y tế", "hospital"),
    (r"sức khỏe|sức khoẻ|tuổi thọ|bệnh|tử vong", "heart-pulse"),
    (r"mức sinh|sinh con|trẻ em|em bé|sơ sinh", "baby"),
    (r"thành thị|đô thị|thành phố", "building"),
    (r"nhà ở|căn hộ|bất động sản", "house"),
    (r"xuất khẩu|nhập khẩu|thương mại|hàng hóa|hàng hoá|cảng biển", "ship"),
    (r"\bfdi\b|đầu tư|nguồn vốn|dòng vốn", "landmark"),
    (r"ngân hàng|tài chính|thanh toán", "wallet"),
    (r"du lịch|máy bay|hàng không|sân bay", "plane"),
    (r"ô tô|xe máy|giao thông|xe hơi", "car"),
    (r"đường sắt|tàu hỏa|tàu hoả|metro", "train"),
    (r"công nghệ|máy tính|\bchip\b|bán dẫn", "cpu"),
    (r"trí tuệ nhân tạo|robot|chatgpt", "bot"),
    (r"mua sắm|bán lẻ|cửa hàng|tiêu dùng", "shopping-cart"),
    (r"dân số|người dân|cư dân|lao động|việc làm", "users"),
    (r"hạ tầng|mạng lưới", "network"),
    (r"bùng nổ|cất cánh|bứt phá|vươn lên", "rocket"),
    (r"\bgdp\b|kinh tế|tăng trưởng|thu nhập|giàu", "trending-up"),
    (r"giảm mạnh|sụt giảm|lao dốc|tụt", "trending-down"),
    (r"tiền lương|\busd\b|đô la|chi tiêu|giá cả", "coins"),
    (r"thế giới|toàn cầu|quốc tế", "globe"),
    (r"khoảng cách|chênh lệch|so với|gấp", "arrow-left-right"),
    (r"thập kỷ|thời gian|kéo dài|năm qua", "hourglass"),
    (r"mục tiêu|cột mốc", "target"),
    (r"ý tưởng|phát minh|sáng tạo", "lightbulb"),
]
# Kênh tiếng Hàn (20/11/2026): cùng bộ icon, từ khoá tiếng Hàn (so chuỗi con: trợ từ dính liền danh từ)
ICON_KEYWORDS_KO = [
    (r"태양광|태양에너지", "sun"), (r"휴대폰|스마트폰|이동통신|휴대전화", "smartphone"),
    (r"인터넷|온라인|와이파이|SNS", "wifi"), (r"석유|휘발유|연료|석탄", "fuel"),
    (r"전력|전기|에너지|kwh", "zap"), (r"배출|이산화탄소|co2|오염|공장|제조|산업", "factory"),
    (r"산림|숲|나무", "trees"), (r"농업|쌀|식량|농민", "wheat"), (r"기온|폭염|기후|온난화", "thermometer"),
    (r"식수|수자원", "droplets"), (r"교육|학생|대학|학교|취학", "graduation-cap"), (r"병원|의사|의료", "hospital"),
    (r"건강|기대수명|수명|질병|사망", "heart-pulse"), (r"출산|출생|아기|영아|신생아|아이", "baby"),
    (r"도시|도심", "building"), (r"주택|아파트|부동산", "house"), (r"수출|수입|무역|항구", "ship"),
    (r"투자|자본", "landmark"), (r"은행|금융|결제", "wallet"), (r"관광|여행|항공|공항", "plane"),
    (r"자동차|전기차|교통|신차", "car"), (r"철도|기차|지하철", "train"), (r"기술|컴퓨터|반도체|칩", "cpu"),
    (r"인공지능|로봇", "bot"), (r"소비|소매|쇼핑", "shopping-cart"), (r"인구|국민|근로|일자리|노동", "users"),
    (r"급증|도약|성장세", "rocket"), (r"gdp|경제|성장|소득", "trending-up"), (r"급감|하락|감소", "trending-down"),
    (r"임금|달러|지출|물가", "coins"), (r"세계|글로벌|국제", "globe"), (r"격차|차이|배", "arrow-left-right"),
    (r"년간|기간|세월", "hourglass"), (r"목표", "target"),
]
# không dùng \b phía sau: "2024년" (chữ Hàn là ký tự \w) không có ranh giới từ -> kênh Hàn không bao giờ bắt được năm
# Cảnh mở đầu chạy hình trước chừng này giây (render-web/src/Story.tsx HOOK_HEAD — đổi thì đổi cả hai)
HOOK_HEAD = 0.6
_YEAR = re.compile(r"(?<![\w.,])(1[89]\d\d|20\d\d)(?=년|[^\w.,]|[.,](?!\d)|$)")


def pick_icon(*texts):
    """Icon minh hoạ cho một câu, chọn theo từ khoá (không có từ khoá nào thì không icon)."""
    raw = " ".join(str(t or "") for t in texts)
    if re.search(r"\bAI\b", raw):              # "AI" viết hoa; "ai" thường là đại từ "ai"
        return "bot"
    low = raw.lower()
    for rx, icon in (ICON_KEYWORDS_KO if lang.code() == "ko" else ICON_KEYWORDS):
        if re.search(rx, low):
            return icon
    return None


_ORBIT_SKIP = {"arrow-left-right", "hourglass", "trending-up", "trending-down"}


def orbit_concepts(*texts) -> list:
    """[(vị trí xuất hiện, icon, cụm từ khớp)] của các khái niệm hình ảnh cụ thể trong một câu (không trùng icon)."""
    raw = " ".join(str(t or "") for t in texts)
    hits = []
    ai = re.search(r"(?<![A-Za-z])AI(?![A-Za-z])", raw)
    if ai:
        hits.append((ai.start(), "bot", "AI"))
    low = raw.lower()
    table = ICON_KEYWORDS_KO if lang.code() == "ko" else ICON_KEYWORDS
    for rx, icon in table:
        if icon in _ORBIT_SKIP:
            continue
        m = re.search(rx, low)
        if m:
            phrase = raw[m.start():m.end()].strip()
            hits.append((m.start(), icon, phrase))
    hits.sort(key=lambda h: h[0])
    seen, out = set(), []
    for pos, icon, phrase in hits:
        if icon not in seen:
            seen.add(icon)
            out.append((pos, icon, phrase[:18]))
    return out


def orbit_items(text: str, voice: str, words: list, start: float, end: float) -> list:
    """≥ 3 khái niệm cụ thể trong câu -> danh sách mục của cảnh Orbit, bật ra đúng mốc từ Whisper (hoặc rải đều trước 60% cảnh)."""
    dur = max(end - start, 0.5)
    concepts = orbit_concepts(voice, text)[:5]
    if len(concepts) < 3:
        return []
    out = []
    for k, (_, icon, phrase) in enumerate(concepts):
        first_w = phrase.split()[0] if phrase.split() else phrase
        at = find_word(words, re.escape(first_w), after=start, before=start + 0.62 * dur) if first_w else None
        if at is None:
            at = start + 0.12 + k * (0.45 * dur / max(len(concepts), 1))
        label = phrase[:1].upper() + phrase[1:] if lang.code() != "ko" else phrase
        out.append({"icon": icon, "label": label, "at": round(at, 3)})
    return out


def _clean_label(label) -> tuple:
    """'Việt Nam (2024)' -> ('Việt Nam', 2024); 'Hàn Quốc' -> ('Hàn Quốc', None)."""
    s = " ".join(str(label or "").split())
    m = re.search(r"\s*\((\d{4})\)\s*$", s)
    return (s[:m.start()].strip(), int(m.group(1))) if m else (s, None)


_iso2 = None


def flag_of(label):
    """Mã cờ (ISO 2 chữ, viết thường) của một nhãn nước; chép file cờ vào public/flags nếu thiếu."""
    global _iso2
    from .geo import code_of
    if _iso2 is None:
        try:
            _iso2 = json.loads(ISO2_PATH.read_text(encoding="utf-8"))
        except OSError:
            _iso2 = {}
    name = _clean_label(label)[0]
    code = code_of(name) if name else None
    iso = _iso2.get(code) if code and code not in NO_FLAG else None
    if not iso:
        return None
    dst = FLAGS / f"{iso}.svg"
    if not dst.exists():
        src = FLAG_SRC / f"{iso}.svg"
        if not src.exists():
            return None
        FLAGS.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, dst)
    return iso


def _color(label, colors: dict, fallback: str) -> str:
    from .templates import country_color_key
    key = country_color_key(_clean_label(label)[0])
    return colors[key] if key else colors[fallback]


def _valued(side: dict, decimals: int, colors: dict, fallback: str) -> dict:
    from .templates import label_decimals
    v = float(side["value"])
    return {"label": str(side.get("label", "")), "value": v, "dec": label_decimals(v, decimals),
            "color": _color(side.get("label"), colors, fallback), "flag": flag_of(side.get("label"))}


def caption_words(timed: list) -> list:
    """[(từ, bắt đầu, kết thúc)] -> [{"w","s","e","c"}], chia cụm ĐÚNG như phụ đề .ass cũ."""
    from ..audio.subtitles import chunk_words
    out = []
    for c, chunk in enumerate(chunk_words(timed)):
        for w, s, e in chunk:
            out.append({"w": w, "s": round(float(s), 3), "e": round(float(e), 3), "c": c})
    return out


def _significant(text) -> set:
    stop = {"của", "trên", "người", "năm", "và", "với", "các", "những", "mỗi", "dân", "lần"}
    return {w for w in re.findall(r"\w+", str(text or "").lower()) if len(w) >= 3 and w not in stop}


def build_world(spec: list, colors: dict):
    """Biểu đồ chính của video = cảnh line_chart ĐẦU TIÊN (số do crew.fill_series_from_data chép
    từ bảng gốc). Không có line_chart thì video không có biểu đồ chính."""
    from .templates import chart_series
    first = next((sc for sc in spec if sc.get("template") == "line_chart"), None)
    if not first:
        return None
    p = first.get("params") or {}
    lines = chart_series(p, colors)
    if not lines or not all(len(xs) == len(ys) and len(xs) >= 2 for _, xs, ys, _ in lines):
        return None
    labels = [lbl for lbl, *_ in lines]
    anchor = lang.pick(vi="việt nam", ko="한국")          # nước "của ta" được tô đậm
    emph = next((i for i, l in enumerate(labels) if l.strip().lower() == anchor), 0)
    dec = int(p.get("decimals", 2) or 0)
    series = [{"label": lbl or str(p.get("title", "")), "color": color, "flag": flag_of(lbl) if lbl else None,
               "xs": [int(x) if float(x).is_integer() else float(x) for x in xs],
               "ys": [float(y) for y in ys], "emphasis": i == emph, "dec": dec}
              for i, (lbl, xs, ys, color) in enumerate(lines)]
    y_max = max(max(s["ys"]) for s in series)
    if y_max <= 0:
        return None
    unit = str(p.get("unit") or "")
    world = {"series": series, "title": str(p.get("title", "")), "minX": min(s["xs"][0] for s in series),
             "maxX": max(s["xs"][-1] for s in series), "yMax": y_max, "unit": unit}
    y_min = min(min(s["ys"]) for s in series)
    if y_min < 0:
        # tăng trưởng GDP / lạm phát có năm ÂM (03/12/2026: khung nhìn cũ bắt đầu ở -7% yMax -> đường bị cắt mất phần dưới 0)
        world["yMin"] = y_min
    per = re.search(r"(?:/|trên)\s*100\s*(?:dân|người)", unit + " " + str(p.get("title", "")))
    noun = re.split(r"\s*(?:/|trên)\s*100", unit)[0].strip() if per else ""
    if per and noun and y_max > 105:
        world["reference"] = {"y": 100, "label": lang.pick(vi=f"100 = mỗi người 1 {noun}", ko=f"100 = 1인당 1{noun}")}
    gap = gap_of(series, unit)
    if gap:
        world["gap"] = gap
    return world


def gap_of(series: list, unit: str):
    """KHOẢNG CÁCH ở năm cuối giữa đường được nhấn và đường kia -> ngoặc đo trên biểu đồ khi vẽ xong (24/11/2026, Du:
    "chuyển động phải giúp hiểu số liệu"). Tỷ lệ %: chênh bao nhiêu điểm phần trăm; còn lại: gấp mấy lần (1,2-1.000 lần,
    như datatable.ratio_phrase). Số tính từ chính chuỗi số trên hình. Không đủ điều kiện -> None."""
    from ..sources.datatable import MAX_RATIO
    if len(series) < 2:
        return None
    a = next((i for i, s in enumerate(series) if s["emphasis"]), 0)
    b = next(i for i in range(len(series)) if i != a)
    x = max(series[a]["xs"][-1], series[b]["xs"][-1])
    if series[a]["xs"][-1] != x or series[b]["xs"][-1] != x:
        return None
    va, vb = series[a]["ys"][-1], series[b]["ys"][-1]
    hi, lo = (a, b) if va >= vb else (b, a)
    name = lambda i: series[i]["label"]
    if unit.strip().startswith("%"):
        d = abs(va - vb)
        if d < 1:
            return None
        num = lang.readable(d)
        label = lang.pick(vi=f"{name(hi)} hơn {name(lo)} {num} điểm %", ko=f"{name(hi)}, {name(lo)}보다 {num}%p 높음")
        return {"a": a, "b": b, "x": x, "value": lang.pick(vi=f"{num} điểm %", ko=f"{num}%p"), "label": label,
                "number": d}
    if min(va, vb) <= 0:
        return None
    r = max(va, vb) / min(va, vb)
    if not 1.2 <= r <= MAX_RATIO:
        return None
    num = lang.readable(r)
    label = lang.pick(vi=f"{name(hi)} gấp {num} lần {name(lo)}", ko=f"{name(hi)}: {name(lo)}의 {num}배")
    return {"a": a, "b": b, "x": x, "value": lang.pick(vi=f"×{num}", ko=f"{num}배"), "label": label, "number": r}


# Số trong câu: 1.234,5 | 1,234.5 | 9,71 | 44.5 (kèm đơn vị ngay sau nếu có)
_NUM = re.compile(r"\d[\d.,]*\d|\d")
_UNIT_AFTER = re.compile(r"^\s?(%p|%|điểm phần trăm|lần|배|위|세|명|년|tuổi|người|USD|đô la|달러|kWh|tấn|톤|만|억|조)")
# cụm phân số: "2명 중 1명", "10곳 중 3곳", "3분의 1" | "cứ 3 người thì 2", "cứ 10 phụ nữ thì gần 6"
_FRACTION = re.compile(r"\d+\s*\S{0,3}\s*중\s*(?:거의\s*)?\d+|\d+\s*분의\s*\d+"
                       r"|cứ\s+\d+\s+[^\d,.]{1,20}?\s+thì\s+(?:gần\s+|hơn\s+)?\d+", re.I)


def banner_hook_of(spec: list) -> str:
    """Tiêu đề nổi bật cho khung 0–3 giây đầu (04/12/2026): rút nguyên văn câu đầu tiên của lời mở đầu đã qua cổng
    kiểm chứng để người xem 35-65+ tắt tiếng vẫn đọc được ngay câu hỏi / xung đột số liệu."""
    hook = next((str(sc.get("voice") or "").strip() for sc in spec if str(sc.get("voice") or "").strip()), "")
    if not hook:
        return ""
    first = re.split(r"(?<=[?!])\s+|(?<!\d)\.(?!\d)\s+", hook, maxsplit=1)[0].strip()
    limit = 38 if lang.code() == "ko" else 62
    if len(first) <= limit:
        return first.rstrip(".")
    parts = [p.strip() for p in re.split(r"\s*[—–:;]\s*|\s*,\s*", first) if p.strip()]
    if len(parts) >= 2:
        with_q = next((p for p in parts if "?" in p and len(p) <= limit), "")
        if with_q:
            return with_q
        joined = parts[0]
        for p in parts[1:]:
            if len(joined) + 2 + len(p) <= limit:
                joined = f"{joined}, {p}"
            else:
                break
        if re.search(r"\d|\?", joined) and len(joined) <= limit:
            return joined.rstrip(".")
    cut = first[:limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:-–")
    return (cut or first[:limit - 1]) + "…"


def finding_of(spec: list, duration: float, cta: str = None):
    """PHÁT HIỆN ĐÁNG NHỚ của video (24/11/2026, Du: "mỗi video phải có một phát hiện đáng nhớ", "hình ảnh phải đẹp
    ngay cả khi tắt âm thanh"): câu mở đầu — điều mạnh nhất, máy đã chọn trong 3 phương án và đã qua MỌI cổng kiểm
    số — kèm con số chính của nó, hiện thành thẻ lớn trong ~3 giây cuối video. Không viết thêm chữ hay số mới.
    Con số chính = số đầu tiên KHÔNG phải mốc năm (ưu tiên số có đơn vị %, lần, 위...). Không có số -> None."""
    hook = next((str(sc.get("voice") or "").strip() for sc in spec if str(sc.get("voice") or "").strip()), "")
    if not hook or duration < 8:
        return None
    cands = []
    # số nằm trong cụm PHÂN SỐ không đứng riêng được: "2명 중 1명" -> thẻ hiện to "2명" (ca thật 24/11, bản đồ 시군구 —
    # con số đáng nhớ là 49.2%, không phải "2명")
    fractions = [m.span() for m in _FRACTION.finditer(hook)]
    for m in _NUM.finditer(hook):
        if any(a <= m.start() < b for a, b in fractions):
            continue
        tok = m.group().rstrip(".,")
        unit = _UNIT_AFTER.match(hook[m.end():])
        year = re.fullmatch(r"(19|20)\d\d", tok) and not (unit and unit.group(1) in ("%", "%p", "lần", "배"))
        if year:
            continue
        cands.append((0 if unit else 1, m.start(), tok + (unit.group(0) if unit else "")))
    # chỉ có mốc năm ("Việt Nam 2024 mới bằng Hàn Quốc 1991"): thẻ vẫn hiện câu phát hiện, không có số lớn
    value = min(cands)[2].strip() if cands else ""
    span = min(3.2, max(2.2, 0.08 * duration))
    default_cta = lang.pick(vi="Theo dõi để xem mỗi ngày một câu chuyện số liệu", ko="구독하고 매일 숫자 이야기 보기")
    return {"value": value, "text": hook, "start": round(duration - span, 3), "end": round(duration, 3),
            "label": lang.pick(vi="ĐIỀU ĐÁNG NHỚ", ko="핵심 한 줄"),
            # thẻ cuối mời theo dõi: ưu tiên lịch hẹn tập kế tiếp có thật (daily.next_episode_cta), không có thì mẫu chung
            "cta": str(cta).strip() if cta and str(cta).strip() else default_cta}


def _same_series(p: dict, world: dict, colors: dict) -> bool:
    from .templates import chart_series
    lines = chart_series(p, colors)
    return [(lbl or str(p.get("title", "")), [float(y) for y in ys]) for lbl, _, ys, _ in lines] == \
        [(s["label"], s["ys"]) for s in world["series"]]


def _match_points(world: dict, label, value: float, decimals: int, hints: set) -> list:
    """Điểm số liệu THẬT (chuỗi, năm) có giá trị bằng `value` (làm tròn như trên hình).
    Chỉ trả về khi xác định được DUY NHẤT một điểm — không chắc thì thôi, không đoán."""
    name, year = _clean_label(label)
    cands = [i for i, s in enumerate(world["series"]) if name and s["label"].lower() == name.lower()]
    if not cands and not name:
        cands = list(range(len(world["series"])))
    pts = [(i, x) for i in cands for x, y in zip(world["series"][i]["xs"], world["series"][i]["ys"])
           if round(y, decimals) == round(float(value), decimals)]
    if year:
        pts = [p for p in pts if p[1] == year]
    elif len(pts) > 1 and hints:
        pts = [p for p in pts if p[1] in hints] or pts
    return pts if len(pts) == 1 else []


def _nice_ticks(y_max: float, y_min: float = 0.0) -> list:
    """Mọi vạch chia trục y mà ChartWorld có thể vẽ (để Kiểm định không coi là số lạ); y_min < 0: cả vạch âm."""
    out = set()
    span = y_max - min(y_min, 0.0)
    # CÙNG dãy bước với niceStep (render-web/src/lib/series.ts) — 03/12/2026: dãy cũ dừng ở 10.000 nên trục của số
    # > 480.000 (dân số, GDP) không có vạch nào được tính, Kiểm định coi số trên trục là "số lạ"
    for step in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000,
                 20000, 50000, 100000, 200000, 500000, 1e6, 2e6, 5e6, 1e7, 2e7, 5e7, 1e8, 1e9, 1e10, 1e11, 1e12):
        n = int(span * 1.25 / step)
        if 1 <= n <= 60:
            out |= {round(k * step, 6) for k in range(n + 1)}
            if y_min < 0:
                out |= {round(-k * step, 6) for k in range(1, int(-y_min * 1.25 / step) + 2)}
    return sorted(out)


def _axis_bounds(vals: list) -> tuple:
    lo, hi = min(vals), max(vals)
    if lo == hi:
        return lo - 1.0, hi + 1.0
    span = hi - lo
    lo_b = 0.0 if 0.0 <= lo <= 0.35 * hi else lo - 0.12 * span
    return round(lo_b, 6), round(hi + 0.14 * span, 6)


SCATTER_BOX = (155, 475, 985, 1215)       # trái, trên, phải, dưới — cùng BOX của render-web/src/scenes/Scatter.tsx


def _text_px(text: str, size: float) -> float:
    """Ước bề ngang chữ đậm: chữ Hàn / Hán rộng gần 1 em, chữ Latin có dấu ~0,6 em."""
    return sum(size * (0.98 if ord(ch) >= 0x1100 else 0.6) for ch in str(text))


def _place_scatter_labels(pts: list) -> None:
    """Đặt nhãn tên từng chấm sao cho không đè nhãn khác / chấm khác / mép khung (thử 8 vị trí quanh chấm).

    Vì sao (chạy thử 02/12/2026): cách cũ xen kẽ trên/dưới theo tung độ làm "Việt Nam" đè "Trung Quốc", "Mỹ" đè
    "Vương quốc Anh" — các nước hay tụm một góc. Nước tâm điểm (strong) đặt trước và LUÔN có nhãn; nước còn lại hết
    chỗ thì chỉ hiện chấm (hideLabel) — chấm không tên còn hơn hai tên chồng lên nhau không đọc được.
    Ghi vào mỗi điểm: lx (mốc ngang), ly (mép trên), ax ("start" = nhãn bên phải mốc, "end" = bên trái, "middle")."""
    left, top, right, bottom = SCATTER_BOX
    dots = [(p["_px"], p["_py"], 20 if p["strong"] else 13) for p in pts]
    placed = []

    def box(ax, x, y, w, h):
        x0 = x if ax == "start" else (x - w if ax == "end" else x - w / 2)
        return x0, y, x0 + w, y + h

    def inside(b):
        return b[0] >= left + 4 and b[2] <= 1064 and b[1] >= top + 4 and b[3] <= bottom - 4

    def clash(b, own):
        if any(b[0] < q[2] + 8 and q[0] < b[2] + 8 and b[1] < q[3] + 4 and q[1] < b[3] + 4 for q in placed):
            return True
        return any(k != own and b[0] - r < cx < b[2] + r and b[1] - r < cy < b[3] + r
                   for k, (cx, cy, r) in enumerate(dots))

    for k in sorted(range(len(pts)), key=lambda k: (not pts[k]["strong"], k)):
        p = pts[k]
        size = 32 if p["strong"] else 25
        w = _text_px(p["label"], size) + (((38 if p["strong"] else 30) + 8) if p.get("flag") else 0)
        if p["strong"]:
            w = max(w, _text_px(f"{p['xShown']} · {p['yShown']}", 23))
        h = 68 if p["strong"] else 32           # lineHeight 1.2 (Scatter.tsx): tên + dòng giá trị | chỉ tên
        cx, cy, r = dots[k]
        cands = [("start", cx + r + 8, cy - h / 2), ("end", cx - r - 8, cy - h / 2),
                 ("start", cx + 4, cy - r - 4 - h), ("start", cx + 4, cy + r + 4),
                 ("end", cx - 4, cy - r - 4 - h), ("end", cx - 4, cy + r + 4),
                 ("middle", cx, cy - r - 6 - h), ("middle", cx, cy + r + 6)]
        fits = [c for c in cands if inside(box(*c, w, h))]
        pick = next((c for c in fits if not clash(box(*c, w, h), k)), None)
        if pick is None:
            if not p["strong"]:
                p["hideLabel"] = True
                continue
            pick = (fits or cands)[0]
        placed.append(box(*pick, w, h))
        p.update(ax=pick[0], lx=round(pick[1], 1), ly=round(pick[2], 1))


def scatter_props(p: dict, colors: dict) -> dict:
    """Tham số biểu đồ tương quan 2 chiều `scatter`: tính khung trục, trung vị chia 4 góc phần tư, cờ và vị trí đặt nhãn."""
    import statistics
    from .base import fmt_num
    from .templates import country_color_key, label_decimals
    raw = [it for it in (p.get("items") or []) if isinstance(it, dict) and "x" in it and "y" in it]
    if len(raw) < 3:
        raise ValueError("scatter cần ít nhất 3 điểm")
    x_dec = int(p.get("xDecimals", p.get("decimals", 1)) or 0)
    y_dec = int(p.get("yDecimals", p.get("decimals", 1)) or 0)
    xs = [float(it["x"]) for it in raw]
    ys = [float(it["y"]) for it in raw]
    x_min, x_max = _axis_bounds(xs)
    y_min, y_max = _axis_bounds(ys)
    pts = []
    for it in raw[:12]:
        lbl = str(it.get("label") or "")
        xv, yv = float(it["x"]), float(it["y"])
        key = country_color_key(_clean_label(lbl)[0])
        col = colors.get(key, colors["accent"]) if key else colors["text"]
        bl, bt, br, bb = SCATTER_BOX         # bản cũ dùng chiều cao 745 trong khi khung Remotion cao 740
        px = bl + (xv - x_min) / max(x_max - x_min, 1e-9) * (br - bl)
        py = bb - (yv - y_min) / max(y_max - y_min, 1e-9) * (bb - bt)
        pts.append({
            "label": lbl, "x": xv, "y": yv,
            "xShown": fmt_num(xv, label_decimals(xv, x_dec)),
            "yShown": fmt_num(yv, label_decimals(yv, y_dec)),
            "color": col, "strong": bool(key), "flag": flag_of(lbl),
            "_px": px, "_py": py,
        })
    _place_scatter_labels(pts)
    for pt in pts:
        pt.pop("_px", None)
        pt.pop("_py", None)
    year = int(p["year"]) if p.get("year") else None
    ticks = _nice_ticks(max(abs(x_max), 1.0)) + _nice_ticks(max(abs(y_max), 1.0)) + ([year] if year else [])
    return {
        "title": str(p.get("title") or ""),
        "xLabel": str(p.get("xLabel") or ""), "xUnit": str(p.get("xUnit") or ""),
        "yLabel": str(p.get("yLabel") or ""), "yUnit": str(p.get("yUnit") or ""),
        "year": year,
        "xMin": x_min, "xMax": x_max, "yMin": y_min, "yMax": y_max,
        "medX": round(statistics.median(xs), 6), "medY": round(statistics.median(ys), 6),
        "items": pts,
        "ticksShown": ticks,
    }


def build_story(spec: list, timed_words: list, script_id, render_clip=None, caption_size=None, opening=None,
                series_badge: str = None, next_cta: str = None) -> dict:
    """Spec đã có thời lượng thật + từ có mốc thời gian -> props cho Remotion.

    render_clip(scene, index) -> Path: dựng một cảnh bằng Manim (bản đồ, cuộc đua...) để lồng vào;
    không truyền thì cảnh chưa có bản Remotion sẽ báo lỗi (assemble lùi về Manim cả video).
    caption_size: cỡ chữ phụ đề (px) của phong cách đang thử nghiệm (src/style.py); None = mặc định 80.
    series_badge: nhãn loạt bài + số tập góc phải trên (playlists.series_badge).
    next_cta: câu hẹn tập kế tiếp có thật ở thẻ cuối (daily.next_episode_cta).
    Mỗi cảnh trong spec được gắn thêm "shown": các con số engine này có thể hiện (Kiểm định đọc)."""
    from ..utils import number_values
    from .base import fmt_num
    from .templates import highlights, label_decimals
    b_props = brand_props(spec)
    colors = {**brand()["colors"], **{k: b_props[k] for k in ("background", "surface") if k in b_props}}
    words = caption_words(timed_words)
    world = build_world(spec, colors)

    def numbers_of(w) -> list:
        """Mọi con số một biểu đồ có thể hiện (số liệu, năm, vạch chia) — cho Kiểm định."""
        if not w:
            return []
        out = []
        for s in w["series"]:
            out += s["xs"] + [round(y, s["dec"]) for y in s["ys"]]
        gap = [round(w["gap"]["number"], 2)] if w.get("gap") else []
        return out + _nice_ticks(w["yMax"], w.get("yMin", 0.0)) + ([100] if w.get("reference") else []) + gap

    def callout_for(w, start, end):
        """Con số chốt: giá trị cuối của một đường mà lời đọc cảnh này nói ra -> chú thích lớn
        đúng mốc của từ đó (chuỗi nhấn mạnh — Việt Nam — được xét trước)."""
        for k in sorted(range(len(w["series"])), key=lambda k: not w["series"][k]["emphasis"]):
            s = w["series"][k]
            last = fmt_num(s["ys"][-1], label_decimals(s["ys"][-1], s["dec"]))
            at = find_word(words, re.escape(last), after=start, before=end)
            if at is not None:
                add_sfx("thump", at, 0.45)
                return {"s": k, "value": last, "at": at, "label": f"{w['unit']} · {s['xs'][-1]}".strip(" ·")}
        return None

    badge = str(series_badge or "").strip()
    world_numbers = numbers_of(world) + (sorted(number_values(badge)) if badge else [])
    scenes, sfx, t = [], [], 0.0
    drawn = world["minX"] if world else 0
    clip_dir = CLIPS / str(script_id)
    if clip_dir.exists():
        shutil.rmtree(clip_dir)

    def add_sfx(name, at, vol):
        if all(abs(at - x["at"]) > 0.45 for x in sfx):     # không dồn tiếng hiệu ứng sát nhau
            sfx.append({"name": name, "at": round(max(at, 0), 3), "volume": vol})

    prev_family, bar_charts, orbits = None, 0, 0
    race_pops = []          # chỉ số trong sfx của tiếng vượt hạng thuộc cảnh đang xét
    # video BÀI BÁO (không biểu đồ / bản đồ / cuộc đua nào): câu nhắc tên nước -> cảnh định vị (web_map.locator_props)
    article = not world and not any(sc.get("template") in ("map", "bar_race", "line_chart", "scatter") for sc in spec)
    # video BẢN ĐỒ TỈNH (kênh Việt, 01/12/2026): câu nhắc tên 1-2 tỉnh, thành phố -> cảnh định vị tỉnh (cả video bài báo)
    province_video = any(sc.get("template") == "map" and (sc.get("params") or {}).get("region") == "vn" for sc in spec)
    located = set()
    for i, sc in enumerate(spec):
        tpl, p = sc.get("template"), dict(sc.get("params") or {})
        start, end = round(t, 3), round(t + float(sc["seconds"]), 3)
        t, dur = end, end - start
        voice = str(sc.get("voice") or "")
        hints = {int(y) for y in _YEAR.findall(" ".join([str(p.get("title", "")), voice]))}
        dec = int(p.get("decimals", 0) or 0)
        kind = tpl if tpl in WEB_KINDS else "clip"
        source = str(p.get("source") or "")
        if lang.code() == "ko":
            # kênh Hàn: model hay ghi thêm "(149th out of 194)", "(Median 31%)" vào nguồn -> chân hình lẫn tiếng
            # Anh (ca thật 20/11). Bỏ phần trong ngoặc có chữ Latin, giữ năm "(2024)" / "(1990-2024)".
            source = re.sub(r"\s*\((?=[^)]*[A-Za-z])[^)]*\)", "", source).strip()
        out = {"start": start, "end": end, "source": source, "kind": kind}
        extra_shown = []
        if tpl == "line_chart" and (not world or not _same_series(p, world, colors)):
            # line_chart thứ hai mang số liệu khác biểu đồ chính: biểu đồ riêng chỉ trong cảnh này;
            # số liệu hỏng (không dựng được) thì mới lùi về Manim
            solo = build_world([sc], colors)
            if solo:
                kind = out["kind"] = "line_solo"
                chart = {"mode": "full", "drawTo": solo["maxX"]}
                co = callout_for(solo, start, end)
                if co:
                    chart["callout"] = co
                out.update(title=str(p.get("title", "")), world=solo, chart=chart)
                extra_shown = numbers_of(solo)
                add_sfx("rise", start + 0.08 * dur, 0.28)
            else:
                kind = out["kind"] = "clip"
        if kind in ("map", "bar_race"):
            from .web_map import map_props, race_props
            try:
                if kind == "map":
                    out.update(map_props(p, colors))
                    extra_shown = out.pop("ranksShown", [])
                    add_sfx("rise", start + 0.35, 0.22)
                else:
                    out.update(race_props(p, colors, flag_of))
                    extra_shown = out.pop("ranksShown", [])
                    add_sfx("rise", start + 0.5, 0.22)
                    ends = out.get("legEnds") or []
                    span = max(0.75 * dur, 1.0) - 0.5
                    for ev in out.get("overtakes") or []:
                        k_leg = int(ev["leg"])
                        a0 = ends[k_leg - 1] if 0 < k_leg < len(ends) else k_leg / max(len(ends), 1)
                        a1 = ends[k_leg] if k_leg < len(ends) else (k_leg + 1) / max(len(ends), 1)
                        n_before = len(sfx)
                        add_sfx("pop", start + 0.5 + 0.5 * (a0 + a1) * span, 0.26)
                        if len(sfx) > n_before:
                            race_pops.append(n_before)
            except Exception as exc:          # số liệu lạ: dựng cảnh đó bằng Manim như trước
                log.warning("Cảnh %d (%s) không dựng được bằng Remotion (%s) — dùng Manim", i + 1, tpl, exc)
                kind = out["kind"] = "clip"
        if kind == "scatter":
            try:
                out.update(scatter_props(p, colors))
                extra_shown = out.pop("ticksShown", [])
                add_sfx("rise", start + 0.25, 0.24)
            except Exception as exc:
                log.warning("Cảnh %d (scatter) không dựng được bằng Remotion (%s) — dùng Manim", i + 1, exc)
                kind = out["kind"] = "clip"

        if kind == "statement" and (article or province_video) and dur >= LOCATOR_MIN_SECONDS \
                and len(located) < MAX_LOCATED:
            text = str(p.get("text") or voice)
            prov = geo.provinces_in(text + " " + voice)
            if 1 <= len(prov) <= 2 and not set(prov) & located:
                from .web_map import province_locator_props
                try:
                    out.update(province_locator_props(prov, text, colors))
                    kind = out["kind"] = "map"
                    located |= set(prov)
                    add_sfx("rise", start + 0.3, 0.2)
                except Exception as exc:
                    log.info("Cảnh %d: không định vị được %s (%s)", i + 1, prov, exc)
        if kind == "statement" and article and dur >= LOCATOR_MIN_SECONDS and len(located) < MAX_LOCATED:
            text = str(p.get("text") or voice)
            codes = geo.countries_in(text + " " + voice)
            if 1 <= len(codes) <= 2 and not set(codes) & located:
                from .web_map import locator_props
                try:
                    out.update(locator_props(codes, text, colors))
                    kind = out["kind"] = "map"
                    located |= set(codes)
                    add_sfx("rise", start + 0.3, 0.2)
                except Exception as exc:          # nước không có trên bản đồ: giữ cảnh chữ
                    log.info("Cảnh %d: không định vị được %s (%s)", i + 1, codes, exc)
        if kind == "statement" and article and dur >= 2.2 and orbits < 2:
            text = str(p.get("text") or voice)
            o_items = orbit_items(text, voice, words, start, end)
            if len(o_items) >= 3:
                used_icons = {it["icon"] for it in o_items}
                hub = "lightbulb" if "lightbulb" not in used_icons else "globe"
                out.update(kind="orbit", title=text[:64], centerIcon=hub, items=o_items)
                kind = "orbit"
                orbits += 1
                for it in o_items[:3]:
                    add_sfx("pop", it["at"], 0.22)
        if kind == "statement":
            text = str(p.get("text") or voice)
            out.update(text=text, style=int(p.get("style") or 0), n=p.get("n"),
                       icon=pick_icon(text, voice), highlights=highlights(text))
            if world and drawn > world["minX"]:
                # Biểu đồ chính đã vẽ: GIỮ nó ở nửa dưới, chữ gọn ở nửa trên (19/11/2026 — cảnh chữ nền
                # trống chiếm 1/3 thời lượng và là chỗ người xem bỏ đi, số đo video #6, #7)
                out.update(chart={"mode": "panel", "drawTo": drawn}, compact=True, icon=None)
            if out["icon"]:
                add_sfx("pop", start + 0.05, 0.28)
        elif kind == "big_number":
            v = float(p["value"])
            title, suffix = str(p.get("title", "")), str(p.get("suffix") or "")
            out.update(title=title, value=v, dec=label_decimals(v, dec), suffix=suffix,
                       color=colors.get(p.get("color", "accent"), colors["accent"]))
            if is_year_number(v, title, suffix, voice):
                out["year"] = True
            named = [s for s in (world or {}).get("series", []) if s["label"].lower() in title.lower()]
            if len(named) == 1:
                out["flag"] = named[0]["flag"]
            # chỉ gắn vào biểu đồ chính khi đơn vị/tiêu đề cùng chủ đề (tránh "6 năm" trùng số 6)
            if world and _significant(suffix + " " + title) & _significant(world["unit"] + " " + world["title"]):
                pts = _match_points(world, named[0]["label"] if len(named) == 1 else "", v, out["dec"], hints)
                if pts:
                    drawn = max(drawn, pts[0][1])
                    out["chart"] = {"mode": "panel", "drawTo": drawn, "focus": [{"s": pts[0][0], "x": pts[0][1]}]}
            if "chart" not in out:
                low = (title + " " + suffix).lower()
                share = "%" in suffix and 1 <= v <= 100 and re.search(
                    r"dân số|người|lao động|hộ gia đình|trẻ em|phụ nữ|học sinh|인구|근로자|가구|어린이|여성|학생|성인", low)
                per100 = re.search(r"(?:/|trên)\s*100\s*(?:dân|người)", low) and 1 <= v <= 160
                icon = pick_icon(title, suffix)
                if share:
                    out["isotype"] = {"mode": "share", "count": round(v), "noun": lang.pick(vi="người", ko="명")}
                elif per100 and icon:
                    out["isotype"] = {"mode": "per100", "count": round(v), "icon": icon, "noun": suffix}
            add_sfx("tick", start + 0.05 * dur, 0.3)
        elif kind == "versus":
            left, right = _valued(p["left"], dec, colors, "accent"), _valued(p["right"], dec, colors, "text")
            out.update(title=str(p.get("title", "")), left=left, right=right, suffix=str(p.get("suffix") or ""))
            if world:
                pl = _match_points(world, left["label"], left["value"], left["dec"], hints)
                pr = _match_points(world, right["label"], right["value"], right["dec"], hints)
                if pl and pr:
                    drawn = max(drawn, pl[0][1], pr[0][1])
                    out["chart"] = {"mode": "panel", "drawTo": drawn,
                                    "focus": [{"s": pl[0][0], "x": pl[0][1]}, {"s": pr[0][0], "x": pr[0][1]}]}
            add_sfx("tick", start + 0.05 * dur, 0.3)
        elif kind == "bar_chart":
            items = sorted(p.get("items") or [], key=lambda it: -float(it["value"]))[:6]
            # xen kẽ thanh ngang / cột đứng (video #18 có 6 cảnh xếp hạng cùng một khuôn)
            out.update(title=str(p.get("title", "")), unit=str(p.get("unit") or ""), style=bar_charts % 2,
                       items=[_valued(it, dec, colors, "accent" if k == 0 else "muted") for k, it in enumerate(items)])
            bar_charts += 1
            add_sfx("tick", start + 0.05 * dur, 0.3)
        elif kind == "percent":
            v = max(0.0, min(float(p["value"]), 100.0))
            out.update(title=str(p.get("title", "")), value=v, dec=label_decimals(v, dec),
                       label=str(p.get("label") or ""))
            add_sfx("tick", start + 0.05 * dur, 0.3)
        elif kind == "line_chart":
            to = max(s["xs"][-1] for s in world["series"])
            new_draw = to > drawn
            drawn = max(drawn, to)
            state = {"mode": "full", "drawTo": drawn}
            co = callout_for(world, start, end)
            if co:
                state["callout"] = co
            out.update(title=str(p.get("title", "")), chart=state)
            if new_draw:
                add_sfx("rise", start + 0.08 * dur, 0.28)
        elif kind == "clip":
            out = {k: v for k, v in out.items() if k in ("start", "end", "source", "kind")}
            if render_clip is None:
                raise ValueError(f"cảnh {i + 1}: template '{tpl}' chưa có bản Remotion")
            clip_dir.mkdir(parents=True, exist_ok=True)
            dst = clip_dir / f"scene_{i:02d}.mp4"
            shutil.copy(render_clip(sc, i), dst)
            out["src"] = f"clips/{script_id}/{dst.name}"

        family = "text" if kind in ("statement", "intro") else kind
        if prev_family and family != prev_family:
            add_sfx("whoosh", start - 0.15, 0.25)
        prev_family = family
        if voice.strip() and not any(s.get("hook") for s in scenes):
            out["hook"] = True          # cảnh mở đầu: chữ hiện đủ ngay khung đầu (render-web HookContext)
            # hình cảnh mở đầu chạy trước HOOK_HEAD giây (Story.tsx) -> tiếng vượt hạng của cuộc đua cũng sớm theo
            for k in race_pops:
                sfx[k]["at"] = round(max(start, sfx[k]["at"] - HOOK_HEAD), 3)
        race_pops = []
        scenes.append(out)
        sc["shown"] = world_numbers + extra_shown

    sources = [s["source"] for s in scenes if s.get("source")]
    props = {"brand": b_props, "duration": round(t, 3), "scenes": scenes, "words": words,
             "source": max(set(sources), key=sources.count) if sources else "", "sfx": sfx, "world": world}
    if badge:
        props["seriesBadge"] = badge
    banner_hook = banner_hook_of(spec)
    if banner_hook:
        props["bannerHook"] = banner_hook
        hook_idx = next((idx for idx, s in enumerate(scenes) if s.get("hook")), None)
        if hook_idx is not None and hook_idx < len(spec):
            spec[hook_idx]["shown"] = list(spec[hook_idx].get("shown") or []) + sorted(number_values(banner_hook))
    finding = finding_of(spec, t, cta=next_cta)
    if finding:
        props["finding"] = finding
        if opening and float(opening) > 0:        # thẻ mở đầu (núm "opening" của src/style.py), tối đa nửa cảnh đầu
            first = scenes[0]["end"] - scenes[0]["start"] if scenes else 0
            props["opening"] = round(min(float(opening), max(0.8, 0.6 * first)), 2)
        add_sfx("thump", finding["start"] + 0.15, 0.4)
        if spec:                       # số của thẻ phát hiện + lời hẹn CTA đã kiểm — cho Kiểm định biết
            extra_nums = sorted(number_values(finding.get("cta", "")))
            try:
                extra_nums.append(lang.parse(_NUM.search(finding["value"]).group()))
            except (AttributeError, ValueError):
                pass
            if extra_nums:
                spec[-1]["shown"] = list(spec[-1].get("shown") or []) + extra_nums
    if caption_size:
        props["captionSize"] = int(round(float(caption_size)))
    if lang.code() != "vi":       # Remotion đọc để chọn phông chữ + kiểu viết số (render-web/src/lib/locale.ts)
        props["lang"] = lang.code()
    return props
