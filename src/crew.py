"""Các agent dùng LLM, điều phối bằng CrewAI (chạy tuần tự).

Luồng: Săn ý tưởng -> Biên tập -> Biên kịch -> Kiểm chứng.
Mỗi bước nhận đầu ra JSON của bước trước. Import crewai để trong hàm
để chế độ --dry-run không cần cài thư viện nặng này.

LLM lấy từ biến môi trường MODEL (chuẩn litellm, ví dụ gemini/gemini-2.5-flash).
"""
import copy
import json
import logging
import os
import re

from .utils import extract_json

log = logging.getLogger(__name__)


def _model_chain() -> list:
    """Model chính + các model dự phòng (free tier Gemini hay quá tải 503)."""
    from . import gemini_paid
    chain = [os.getenv("MODEL", "gemini/gemini-3.5-flash-lite")]
    chain += [m.strip() for m in os.getenv("MODEL_FALLBACKS", "").split(",") if m.strip()]
    if gemini_paid.key():                # đường lùi chót: model chính bằng key trả phí (tín dụng AI Pro)
        chain.append(gemini_paid.paid_variant(chain[0]))
    return chain


def writer_chain() -> list:
    """Chuỗi model cho Biên kịch: WRITER_MODEL (+ WRITER_MODEL_FALLBACKS) rồi mới tới chuỗi chung.

    Vì sao (19/11/2026): bản lite không viết nổi khổ 45-60 giây xen kẽ số/ý nghĩa — 0/8 bản nháp
    thật qua cổng chuẩn, câu nào cũng nhét một con số dù có khuôn cảnh. Chỉ Biên kịch dùng model mạnh
    hơn (vẫn gói miễn phí), các bước khác giữ bản lite cho đỡ tốn hạn mức ngày."""
    from . import gemini_paid
    chain = [m.strip() for m in [os.getenv("WRITER_MODEL", "")]
             + os.getenv("WRITER_MODEL_FALLBACKS", "").split(",") if m.strip()]
    if chain and gemini_paid.key():
        # model Biên kịch hết 20 lượt miễn phí/ngày -> CÙNG model bằng key trả phí, trước khi lùi về bản lite
        chain.insert(1, gemini_paid.paid_variant(chain[0]))
    return list(dict.fromkeys(chain + _model_chain()))


_skip_until = {}          # model -> thời điểm (time.time) tới đó thì bỏ qua: quá tải / hết hạn mức ngày
# model MIỄN PHÍ đã hết hạn mức ngày -> "ngày hạn mức" lúc đó; bản "@paid" của nó chỉ được dùng trong CÙNG ngày hạn mức.
# Lưu kèm ngày (03/12/2026): bot duyệt chạy liên tục nhiều ngày — tập cũ không bao giờ xoá nên từ hôm sau mọi lỗi 503
# tạm thời của model đó đều tràn sang key trả phí.
_daily_out = {}
SKIP_OVERLOADED = 600     # giây bỏ qua một model vừa quá tải 3 lần liền


def _quota_day(now: float = None) -> str:
    """Ngày hạn mức Gemini: hồi lúc nửa đêm giờ Thái Bình Dương = 08:00 UTC (giờ mùa đông; mùa hè lệch 1 tiếng — chỉ
    làm key trả phí được dùng sớm/muộn tối đa 1 tiếng)."""
    from datetime import datetime, timedelta, timezone
    t = datetime.fromtimestamp(now if now is not None else __import__("time").time(), timezone.utc)
    return (t - timedelta(hours=8)).strftime("%Y-%m-%d")


def _out_today(base: str) -> bool:
    return _daily_out.get(base) == _quota_day()


def _is_transient(exc: Exception) -> bool:
    s = str(exc)
    # "timed out"/Timeout: model mới đông khách có khi treo quá giờ thay vì báo 503 (đo 19/11)
    return any(k in s for k in ("503", "UNAVAILABLE", "overloaded", "429", "RESOURCE_EXHAUSTED",
                                "timed out", "Timeout", "timeout"))


def _run_single_task(role: str, goal: str, description: str, expected_output: str,
                     models: list = None) -> str:
    """Tạo một crew 1-agent-1-task rồi chạy. Đơn giản, dễ debug từng bước.

    Quá tải (503/429) thì chờ rồi thử lại, hết kiên nhẫn thì đổi model dự phòng.
    models: chuỗi model riêng (mặc định chuỗi chung MODEL + MODEL_FALLBACKS).
    """
    import time

    from crewai import LLM, Agent, Crew, Task

    from . import gemini_paid

    last_exc = None
    chain = models or _model_chain()
    # "Cầu dao" (19/11/2026): model vừa quá tải 3 lần / hết hạn mức ngày thì các lượt gọi SAU trong cùng
    # tiến trình bỏ qua nó luôn — trước đây lượt nào cũng chờ ~2 phút cho model đang 503 rồi mới lùi.
    # Model cuối chuỗi luôn được thử (đường lùi chót).
    def usable(m: str) -> bool:
        if _skip_until.get(m, 0) > time.time():
            return False
        base, paid = gemini_paid.split(m)
        # key trả phí: chỉ sau khi CHÍNH model đó (miễn phí) hết hạn mức ngày HÔM NAY, còn trần lượt / còn tiền
        return not paid or (_out_today(base) and gemini_paid.available())

    active = [m for m in chain if _skip_until.get(m, 0) <= time.time()]
    # Đường lùi chót: model MIỄN PHÍ cuối. Xét SAU khi bỏ các mục "@paid" chưa đủ điều kiện (03/12/2026): trước đây mọi
    # model miễn phí đang tạm nghỉ vì 503 mà danh sách còn mục "@paid" -> không rỗng -> vòng lặp bỏ qua hết, báo lỗi
    # mà chưa gọi model nào.
    if not any(usable(m) for m in active):
        active = [m for m in chain if not gemini_paid.split(m)[1]][-1:]
    for model in active:
        base, paid = gemini_paid.split(model)
        if paid and not usable(model):      # xét lại tại chỗ: model miễn phí ngay trước có thể vừa hết hạn mức ngày
            continue
        if paid:
            log.warning("%s hết hạn mức miễn phí — dùng key trả phí (tín dụng Google AI Pro)", base)
        for attempt in range(3):
            try:
                # timeout: model mới đông khách có khi treo hàng phút thay vì báo 503 -> coi là tạm thời
                extra = {"api_key": gemini_paid.key()} if paid else {}
                agent = Agent(role=role, goal=goal, backstory="",
                              llm=LLM(model=base, temperature=0.7, timeout=150, **extra), verbose=False)
                task = Task(description=description, expected_output=expected_output, agent=agent)
                out = str(Crew(agents=[agent], tasks=[task], verbose=False).kickoff())
                if paid:
                    gemini_paid.record("writer" if base == os.getenv("WRITER_MODEL") else "llm")
                return out
            except Exception as exc:
                if paid and gemini_paid.is_depleted(exc):
                    gemini_paid.mark_depleted()          # hết số dư trả trước: thôi dùng key trả phí hôm nay
                    last_exc = exc
                    break
                if not _is_transient(exc):
                    raise
                last_exc = exc
                if "per day" in str(exc) or "PerDay" in str(exc):
                    # hết hạn mức NGÀY (vd gemini-3-flash miễn phí chỉ 20 lượt/ngày, đo 19/11): chờ vô ích
                    log.warning("%s hết hạn mức ngày — chuyển model dự phòng", model)
                    _skip_until[model] = time.time() + 12 * 3600
                    if not paid:
                        _daily_out[base] = _quota_day()
                    break
                wait = 20 * (attempt + 1)
                log.warning("%s quá tải (lần %d) — chờ %ds rồi thử lại", model, attempt + 1, wait)
                time.sleep(wait)
        else:
            _skip_until[model] = time.time() + SKIP_OVERLOADED
        log.warning("Bỏ %s, chuyển model dự phòng tiếp theo", model)
    raise RuntimeError(f"Mọi model đều quá tải: {last_exc}")


# ---------------------------------------------------------------- Săn ý tưởng
def hunt_ideas(raw_items: list, cfg: dict) -> list:
    """Nhận ~30-60 ý tưởng thô, trả về các ứng viên có 'góc' rõ ràng."""
    from .utils import digit_set

    def numbers_in(i: dict) -> int:     # đếm con số có sẵn trong tiêu đề + tóm tắt
        return len(digit_set(f"{i['title']} {i['summary']}"))

    from . import lang
    # từ khoá chống trùng YouTube theo ngôn ngữ người xem của kênh (src/sources/youtube_check.py)
    lang_kw = lang.pick(vi="TIẾNG VIỆT", ko="TIẾNG HÀN")
    kw_example = lang.pick(vi="'tỷ suất sinh Hàn Quốc'", ko="'한국 출산율'")
    listing = "\n".join(
        f"- [{i['id']}] ({i['source_name']}, {i['lang']}, {numbers_in(i)} con số)"
        f" {i['title']} — {i['summary'][:150]}"
        for i in raw_items
    )
    out = _run_single_task(
        role="Thợ săn ý tưởng video khoa học dữ liệu",
        goal="Chọn ý tưởng độc đáo, tránh nội dung đại trà",
        description=f"""Kênh: {cfg['channel']['name']} — {cfg['channel']['description']}

Luật về "góc" (bắt buộc): {cfg['angle_rules']}

Danh sách ý tưởng thô hôm nay:
{listing}

Chọn tối đa {cfg['daily']['shortlist'] * 3} ý tưởng CÓ GÓC rõ nhất và minh họa được
bằng biểu đồ/bản đồ/số liệu. Với mỗi ý tưởng, viết góc cụ thể bằng tiếng Việt.
KÊNH DỰNG HÌNH BẰNG SỐ LIỆU: ưu tiên rõ rệt ý tưởng mà nguồn đã có sẵn nhiều con số cụ
thể (số lượng, tỷ lệ, số tiền, mốc năm — xem "N con số" ghi ở mỗi dòng). Ý tưởng thuần
quan điểm, định tính, không đo đếm được gì thì LOẠI dù nghe hay.
CẨN THẬN ĐƠN VỊ khi nhắc số liệu từ nguồn tiếng Hàn/Anh: 만 = 10.000 (54만 = 540.000),
억 = 100 triệu; million = triệu, billion = tỷ. Không chắc thì đừng ghi con số vào góc.""",
        expected_output="""JSON array, mỗi phần tử:
{"id": <id gốc>, "angle": "<góc cụ thể, 1-2 câu tiếng Việt>",
 "keyword": "<3-6 từ """ + lang_kw + """ nói đúng đề tài, như người xem gõ tìm trên YouTube,
             ví dụ """ + kw_example + """ — dùng để kiểm tra đã có ai làm chưa>",
 "reason": "<vì sao chọn>"}""",
    )
    try:
        picked = extract_json(out)
    except ValueError:
        picked = []
    # Model dự phòng hay trả sai khuôn: chỉ giữ phần tử đúng dạng, có id và góc
    return [c for c in (picked if isinstance(picked, list) else [])
            if isinstance(c, dict) and "id" in c and c.get("angle")]


# ------------------------------------------------------------------ Biên tập
def score_ideas(candidates: list, cfg: dict) -> list:
    """Chấm điểm 1-5 theo 5 tiêu chí, trả về kèm tổng điểm có trọng số."""
    w = cfg["scoring_weights"]
    listing = "\n".join(
        f"- [{c['id']}] {c['title']}\n  Góc: {c['angle']}" for c in candidates
    )
    out = _run_single_task(
        role="Biên tập viên kênh video dữ liệu",
        goal="Chấm điểm khách quan, giữ cân bằng chủ đề",
        description=f"""Chấm từng ý tưởng theo 5 tiêu chí, mỗi tiêu chí 1-5 điểm:
curiosity (độ tò mò), novelty (độ mới), verifiability (kiểm chứng được),
accessibility (ai cũng hiểu), visualizability (dễ minh họa bằng biểu đồ/bản đồ).

Danh sách:
{listing}""",
        expected_output="""JSON array: [{"id": <id>, "curiosity": n, "novelty": n,
"verifiability": n, "accessibility": n, "visualizability": n}]""",
    )
    scored = extract_json(out)
    for s in scored:
        s["total"] = round(sum(
            s[k] * w[k] for k in
            ("curiosity", "novelty", "verifiability", "accessibility", "visualizability")
        ), 1)
    return sorted(scored, key=lambda s: -s["total"])


def _formula_block() -> str:
    """Kiến thức nền cho Biên kịch: công thức rút từ đối thủ (config/formula.yaml)
    + bài học từ số liệu thật của chính kênh (data/learned.yaml, agent Phân tích ghi)."""
    from .analysis.formula import load_formula
    from .analysis.learned import load_learned
    from .story import safe_patterns
    block = ""
    f = load_formula()
    if f:
        # Khuôn TIÊU ĐỀ không đưa cho Biên kịch (model chép nguyên thành câu mở đầu: 11/18 kịch
        # bản mở bằng "Đừng… nữa!"); luật hook thì lọc bỏ các luật câu view (src/story.py)
        rules = safe_patterns(f.get("hook_rules", []))
        block += f"""
CÔNG THỨC rút từ video ăn khách của các kênh cùng mảng (tham khảo ý, KHÔNG chép khuôn chữ;
LUẬT HOOK bên dưới ưu tiên hơn):
- Luật viết hook: {'; '.join(rules) or '(không có)'}
"""
        # (Bỏ dòng "độ dài hay thắng" của đối thủ từ 19/11: độ dài kênh do Du chốt, 45-60 giây.)
    insights = load_learned().get("insights") or []
    if insights:
        block += ("\nBÀI HỌC TỪ SỐ LIỆU THẬT CỦA CHÍNH KÊNH NÀY (ưu tiên hơn công thức đối thủ):\n"
                  + "\n".join(f"- {i}" for i in insights) + "\n")
    return block


# ------------------------------------------------------------------ Biên kịch
# Khoảng chấp nhận: video đổi cảnh 2-4s -> 45-60s (Du chốt 19/11/2026) cần cỡ 12-19 cảnh.
SCRIPT_MIN_SCENES, SCRIPT_MAX_SCENES = 10, 22
WORDS_PER_SECOND = 3.4   # ĐO THẬT 11/2026 trên 3 video (giọng Gemini, tiếng Việt, tính cả
                         # nghỉ giữa câu): 3,2-3,5 từ/giây. Số cũ 2,7 làm video hụt ~20%.


def words_per_second(cfg: dict) -> float:
    return float(cfg.get("pacing", {}).get("words_per_second", WORDS_PER_SECOND))


def word_budget(cfg: dict) -> tuple:
    """(ít nhất, nhiều nhất) số từ lời đọc để video dài đúng video_seconds_min..max."""
    ch, wps = cfg["channel"], words_per_second(cfg)
    return int(ch["video_seconds_min"] * wps), int(ch["video_seconds_max"] * wps)


WORDS_OVER = 1.05        # dư tối đa so với trần từ. Đo 19/11: 223 từ, giọng chậm (3,2 từ/giây), đã đọc
                         # nhanh tối đa 1,12 lần vẫn ra 66,7 giây; 214 từ thì tệ nhất ~65 giây, thường ~60


def scene_budget(cfg: dict) -> tuple:
    """(ít nhất, nhiều nhất) số cảnh để Biên kịch nhắm tới: mỗi cảnh một câu ~12 từ. Trần tính
    sát trần số từ — đo 19/11: cho khoảng cảnh rộng (12-19) thì model viết 15 cảnh x 15 từ = 222 từ."""
    lo_words, hi_words = word_budget(cfg)
    # số từ mỗi cảnh: tiếng Việt ~12 từ (≈3,5 giây); tiếng Hàn đọc chậm theo cụm vì số đọc rất dài -> 4,5 cụm
    per = float(cfg.get("pacing", {}).get("words_per_scene", 12))
    # video ngắn (thử nghiệm độ dài 30 giây, 20/11) cần ít cảnh hơn: sàn 6 thay vì 10
    lo = max(6, int(-(-lo_words // per)))
    # trần cảnh tính theo câu DÀI NHẤT prompt cho phép (13 từ, không phải 12 trung bình): đo 21-24/11 kênh Việt —
    # 17 lần trong 3 ngày Biên kịch viết 182-195 từ khi trần là 170 (14 cảnh x 13 từ = 182), mỗi lần tốn một lượt viết lại
    return lo, max(lo, min(SCRIPT_MAX_SCENES, int(hi_words // (per * 13 / 12))))


SCRIPT_MIN_NUMBERS = 4   # kênh "Thế giới qua con số" — lời đọc ít số là hỏng từ gốc


def _script_stats(script: dict) -> tuple:
    from .utils import digit_set
    scenes = script.get("scenes", [])
    voice_all = " ".join(str(s.get("voice", "")) for s in scenes)
    words = sum(len(str(s.get("voice", "")).split()) for s in scenes)
    return len(scenes), words, len(digit_set(voice_all))


def clean_spoken(text) -> str:
    """Lời ĐỌC không được chứa thứ chỉ dành cho tiêu đề: hashtag, emoji, đuôi "| Tên kênh".
    Biên kịch hay lẫn câu mở đầu với tiêu đề YouTube ("...môi trường! #Shorts") và giọng
    đọc sẽ đọc cả "#Shorts" thành tiếng."""
    text = str(text or "")
    text = re.sub(r"\s*\|[^|]*$", "", text)                                  # "... | Thế giới qua con số"
    text = re.sub(r"#\w+", "", text)                                         # #Shorts
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️‍]", "", text)   # emoji
    return " ".join(text.split())


def unsourced_numbers(script: dict, idea: dict, source_text: str) -> list:
    """Những con số trong lời đọc KHÔNG tìm thấy trong bài nguồn (kể cả tiêu đề, tóm tắt).

    Agent Kiểm chứng chỉ soát danh sách "claims" do chính Biên kịch khai, nên con số bịa
    đặt ở chỗ khác lọt lưới. Ca thật 12/11/2026: câu mở đầu "Sai lầm 99% người ăn chay
    mắc phải..." — 11 con số còn lại đều có trong nguồn, riêng 99% là tự chế để câu view.
    Ở đây code tự đối chiếu, không nhờ LLM:
    - so theo chuỗi chữ số, bỏ dấu chấm/phẩy ("2.549,55" khớp "2,549.55");
    - quy đổi đơn vị so theo GIÁ TRỊ, tính cả từ bậc đi kèm ở hai phía ("540.000" khớp "54만", "20 triệu" khớp
      "20,000,000", "1.300 tỷ" khớp "1.3 trillion"). Trước 03/12/2026 chỉ "bỏ số 0 ở đuôi" hai bên: nguồn có "2000"
      hay "100" (bảng nào cũng có) là "2000%", "50000 lần", "1000000 người" bịa đều lọt;
    - số đếm thông thường từ 0 đến 10 (không kèm %) được miễn ("3 lý do", "2 nhóm").
    """
    from .claims import compound_number_starts, is_per_base, scaled_value_keys
    from .utils import digit_set, number_values
    pool = f"{source_text} {idea.get('title', '')} {idea.get('summary', '')}"
    have = digit_set(pool)
    values = scaled_value_keys(pool)           # mọi giá trị của nguồn, có và không nhân từ bậc đi kèm
    # Làm tròn ĐÚNG về số nguyên của một số có trong nguồn cũng được ("gấp 86,4 lần" đọc thành "gấp 86
    # lần"); làm tròn sai thì vẫn bị bắt (12,6 thành "12 lần"). Không lấy từ bảng mọi nước (200 số lẻ
    # phủ gần hết số nguyên hai chữ số — cổng sẽ lỏng)
    from .sources.datatable import before_world_table
    have |= {str(round(v)) for v in number_values(before_world_table(pool)) if v != int(v)}
    voice = " ".join(str(s.get("voice", "")) for s in script.get("scenes", []))
    compound = compound_number_starts(voice, values)     # "25 tỷ 900 triệu" = 259억 của nguồn
    out = []
    for m in re.finditer(r"\d[\d.,]*\d|\d", voice):
        raw = m.group(0)
        percent = voice[m.end():m.end() + 1] == "%"
        norm = re.sub(r"[.,]", "", raw)
        if not percent and raw.isdigit() and int(raw) <= 10:
            continue
        if norm in have or m.start() in compound or is_per_base(voice, m.start(), m.end()):
            continue
        if scaled_value_keys(voice[m.start():], first_only=True) & values:
            continue
        shown = raw + ("%" if percent else "")
        if shown not in out:
            out.append(shown)
    return out


def as_script(obj) -> dict:
    """Đưa câu trả lời của LLM về đúng dạng {"hooks": [...], "scenes": [...], "claims": [...]}.

    Model dự phòng (lúc model chính quá tải) hay trả sai khuôn: mảng cảnh trần, hoặc
    object bọc trong mảng. Ca thật 12/11/2026: trả mảng -> script.get() nổ, sập cả khâu
    ý tưởng. Không cứu được thì trả kịch bản rỗng — nó sẽ bị tính là hụt chuẩn và viết lại.
    """
    if isinstance(obj, list):
        if len(obj) == 1 and isinstance(obj[0], dict) and "scenes" in obj[0]:
            obj = obj[0]
        elif obj and all(isinstance(s, dict) and "voice" in s for s in obj):
            obj = {"scenes": obj}
    if not isinstance(obj, dict):
        obj = {}
    scenes = obj.get("scenes")
    obj["scenes"] = [s for s in scenes if isinstance(s, dict)] if isinstance(scenes, list) else []
    for key in ("hooks", "claims"):
        if not isinstance(obj.get(key), list):
            obj[key] = []
    for s in obj["scenes"]:                     # lời đọc sạch hashtag/emoji trước khi tới TTS
        s["voice"] = clean_spoken(s.get("voice"))
    obj["hooks"] = [clean_spoken(h) for h in obj["hooks"]]
    return obj


MAX_SPOKEN_YEARS = 5     # lời đọc nhắc quá nhiều mốc năm = đang đọc bảng số, không kể chuyện
                         # (thử 4 cho khổ 45-60 giây ngày 19/11: điểm nhấn có sẵn năm vượt nhau, năm
                         # đỉnh... nên 4/5 bản nháp thật bị chặn oan — giữ 5)

DATA_STORY = f"""
ĐÂY LÀ Ý TƯỞNG TỪ BẢNG SỐ LIỆU (không phải bài báo) — phần này ƯU TIÊN hơn dàn bài chung:
- Video sẽ có biểu đồ (đường, cuộc đua xếp hạng, bản đồ) vẽ TOÀN BỘ chuỗi năm. Vì vậy lời đọc
  KHÔNG đọc lần lượt từng mốc năm ("năm 1995 là..., năm 2000 là...") — người xem sẽ lướt đi ngay.
- Kể thành CÂU CHUYỆN: hook là điều bất ngờ nhất (ví dụ "Việt Nam hôm nay mới bằng Hàn Quốc năm X"
  — chỉ khi bảng có dòng "tương đương" ghi đúng năm X —, "tăng gấp N lần", "từ bét bảng lên hạng 7"),
  chứng minh ngay, rồi CHỌN 1-2 mục trong "Điểm nhấn" (máy đã tính sẵn từ bảng: năm hai nước vượt
  nhau, khoảng cách đầu–cuối, đỉnh, giai đoạn thay đổi nhanh nhất, mốc lớn, leo hạng) hợp nhất với
  hook. KHÔNG đọc hết danh sách điểm nhấn, KHÔNG kể lần lượt từng nước trong top 5 / 3 nơi thấp nhất
  (cần thì gói lại MỘT câu nêu nơi cao nhất và nơi thấp nhất). Bảng có XẾP HẠNG nhiều nước thì kể ai
  vượt ai (các dòng "hạng ... vượt ..." đã tính sẵn).
- Chỉ dùng 4-7 con số đắt nhất, tối đa {MAX_SPOKEN_YEARS} mốc năm khác nhau trong toàn bài.
- NĂM CỦA SỐ LIỆU không nằm ở câu mở đầu (người xem nghe "năm 2023" ngay giây đầu là thấy cũ, lướt đi): hook mở bằng
  điều bất ngờ, năm của số liệu nói MỘT lần ở phần thân ("số mới nhất, năm 2024"). Mốc năm QUÁ KHỨ dùng để so
  ("bằng Hàn Quốc năm 1991", "từ năm 1990") vẫn được đặt ở hook.
- Tóm tắt có dòng "Số mới hơn của cơ quan thống kê quốc gia": số HIỆN TẠI của nước người xem phải là số đó (kèm năm);
  thứ hạng thế giới và so sánh với nước khác vẫn theo năm của bảng chung — nói rõ năm ("xếp hạng theo số năm 2024").
  Đọc số cũ mà bỏ số mới là máy chặn.
- Câu nói Ý NGHĨA của con số: dùng mục "Cách nói dễ hình dung" nếu có ("cứ 5 người thì 2 người
  sống ở thành phố"). KHÔNG thêm con số ngoài bảng, KHÔNG nêu nguyên nhân hay bối cảnh lịch sử
  (chính sách, cải cách, mở cửa, sự kiện...) — bảng số không nói nguyên nhân, máy sẽ chặn. Không
  khuyên người xem làm gì.
- Hook KHÔNG hỏi "Vì sao…?"/"Tại sao…?" (kiểu d): bảng số không trả lời được vì sao, hỏi mà không
  đáp là hứa suông với người xem (máy chặn). Không nói "liên tục tăng/giảm" nếu dãy số có lúc đi ngược.
- Tóm tắt có mục "Dự báo của Liên Hợp Quốc": năm nay là ƯỚC TÍNH, các năm sau là DỰ BÁO — số "bây giờ và sắp tới"
  này dùng được cho hook ("Năm 2050, Liên Hợp Quốc dự báo…"), nhưng MỖI câu nhắc năm đó phải nói "ước tính"/"dự báo"
  (máy kiểm từng câu); thứ hạng thế giới của năm dự báo lấy đúng dòng trong mục đó.
- Đây là số liệu thống kê ĐÃ GHI NHẬN: KHÔNG gọi là "dự báo", không nói "dự kiến", "sẽ" cho các năm
  đã có trong bảng; không nói "nhất lịch sử" (bảng chỉ có từ năm đầu của nó); hiệu hai tỷ lệ % là
  "điểm phần trăm", không phải "%"; "A vượt B năm Y" chỉ khi điểm nhấn ghi đúng năm Y (máy kiểm cả bốn)."""


def spoken_years(script: dict) -> set:
    """Các mốc năm (1900-2099) được nhắc trong lời đọc."""
    voice = " ".join(str(s.get("voice", "")) for s in script.get("scenes", []))
    # KHÔNG dùng \b: chữ Hàn là ký tự \w nên "2024년" không có ranh giới từ sau "4" -> kênh Hàn trước 03/12/2026 luôn
    # ra tập rỗng (cổng MAX_SPOKEN_YEARS vô hiệu). Số 4 chữ số không dấu nhóm = năm (số đếm viết 1,950 / 1.950).
    return set(re.findall(r"(?<![\d.,])(?:19|20)\d{2}(?![.,]?\d)", voice))


MAX_NUMBER_RUN = 5      # câu có số đứng liền nhau tối đa (#16 đọc 21 câu số liền = đọc bảng;
                        # 5 vẫn được: kể theo dòng thời gian như Voyager 1977-1990-2012 đọc tự nhiên)


def script_problems(script: dict, cfg: dict, recent_openers=(), include_soft: bool = True,
                    recent_endings=()) -> list:
    """Kịch bản hụt chuẩn ở đâu -> danh sách lý do (rỗng = đạt). Dùng chung cho vòng
    viết lại của Biên kịch và cho main (kịch bản còn lỗi thì KHÔNG được đem đi dựng).
    include_soft=False (cổng cuối của main): bỏ các lỗi chỉ để NHẮC khi viết lại (câu đệm, lùi về
    quá khứ, câu kết chưa quay lại hook) — chúng làm video kém đi nhưng không đáng bỏ cả kịch bản."""
    from . import story
    lo_words, hi_words = word_budget(cfg)
    n, words, numbers = _script_stats(script)
    problems = []
    min_scenes = min(SCRIPT_MIN_SCENES, scene_budget(cfg)[0])     # video 30 giây: 7 cảnh là đủ
    if not min_scenes <= n <= SCRIPT_MAX_SCENES:
        problems.append(f"{n} cảnh (cần {min_scenes}-{SCRIPT_MAX_SCENES})")
    # Cho lệch quanh ngân sách từ: hụt 10% vẫn đủ dài; dư tới 5% thì assemble.fit_tempo đọc nhanh lên bù
    # (giọng chậm + khoảng lặng cuối câu ăn mất phần lớn biên đọc nhanh — xem WORDS_OVER)
    if not 0.9 * lo_words <= words <= WORDS_OVER * hi_words:
        problems.append(f"{words} từ (cần {lo_words}-{hi_words})")
    if numbers < SCRIPT_MIN_NUMBERS:
        problems.append(f"chỉ {numbers} con số trong lời đọc (cần ít nhất {SCRIPT_MIN_NUMBERS})")
    years = spoken_years(script)
    if len(years) > MAX_SPOKEN_YEARS:
        # Ca thật 12/11: kịch bản điện tiêu thụ đọc 9 mốc năm x 2 nước như đọc bảng
        problems.append(f"đọc lần lượt {len(years)} mốc năm như đọc bảng số — biểu đồ đã vẽ cả"
                        f" chuỗi năm, lời đọc chỉ giữ tối đa {MAX_SPOKEN_YEARS - 1} mốc đắt nhất")
    voices = [str(s.get("voice") or "") for s in script.get("scenes") or []]
    spelled = [w for v in voices for w in story.spelled_numbers(v)]
    if spelled:
        # Số viết bằng chữ lọt qua cổng chống bịa số và cổng đếm mốc năm -> bắt viết lại
        problems.append(f"{len(spelled)} con số viết bằng CHỮ ({', '.join(spelled[:3])}…) — phải viết"
                        " bằng CHỮ SỐ (\"73%\", \"2018\", \"8,9\"); giọng đọc tự đọc thành lời")
    foreign = sum(1 for v in voices if story.foreign_script(v))
    if foreign:
        problems.append(f"{foreign} câu còn chữ Hàn/Hán chưa dịch sang tiếng Việt")
    run = story.longest_number_run(script)
    if run > MAX_NUMBER_RUN:
        problems.append(f"{run} câu có số đứng liền nhau như đọc bảng — sau mỗi con số đắt phải có"
                        " câu nói nó nghĩa là gì")
    scenes = script.get("scenes") or []
    if scenes:
        hook = str(scenes[0].get("voice") or "")
        problems += [f"câu mở đầu: {why}" for why in story.hook_problems(hook)]
        if story.opener(hook) in set(recent_openers):
            problems.append(f"câu mở đầu lặp cách mở của video gần đây (“{story.opener(hook)}…”)"
                            " — video theo mẫu")
    hard, soft = story.opening_problems(script)
    problems += hard
    if include_soft:
        problems += soft
        ending = story.ending_problem(script)
        if ending:
            problems.append(ending)
        repeat = story.ending_repeat_problem(script, recent_endings)
        if repeat:
            problems.append(repeat)
    return problems


HOOK_GUIDE = """
LUẬT HOOK (cảnh 1 — quyết định người xem có ở lại không):
- Viết 3 PHƯƠNG ÁN hook thuộc 3 KIỂU KHÁC NHAU trong các kiểu sau; máy sẽ chấm và chọn câu mạnh
  nhất đặt vào cảnh 1:
  a) Đối lập bằng con số: "Hàn Quốc dùng điện gấp 5 lần Việt Nam — 30 năm trước thì ngược lại."
  b) Mốc thời gian: "Việt Nam hôm nay mới bằng Hàn Quốc năm 1991." — CHỈ KHI tóm tắt nguồn có sẵn
     dòng "… tương đương … năm …", và dùng ĐÚNG hai mốc năm của dòng đó. Không có dòng đó nghĩa là
     hai nước chưa từng ngang nhau: KHÔNG viết kiểu này (máy so từng câu "mới bằng" với bảng số).
  c) Thứ hạng bất ngờ: "Trong 214 nước, Việt Nam đứng đúng chính giữa."
  d) Câu hỏi có điều cụ thể (không phải câu hỏi chung chung): "Vì sao Hàn Quốc sinh ít con nhất
     thế giới dù giàu gấp 7 lần?"
  e) Điều ngược trực giác (phải có trong nguồn).
  f) Đố người xem, đáp án là CON SỐ trong bảng: "Trong 212 nước, Việt Nam đứng thứ mấy về khí thải CO2 mỗi
     người?" — rồi câu 2 trả lời NGAY ("Thứ 91, ngay giữa bảng."). Chỉ đố điều bảng số trả lời được (thứ hạng,
     gấp mấy lần); người xem ở lại chờ đáp án và hay đoán trong bình luận. Máy kiểm câu 2-3 phải có đáp án.
- 6-16 từ, có ít nhất một con số từ nguồn HOẶC một so sánh cụ thể. Hook là câu ĐỌC THÀNH TIẾNG:
  không hashtag, không emoji, không tên kênh.
- Hook phải NÓI RÕ ĐANG ĐO CÁI GÌ ("ô tô điện", "lao động nông nghiệp", "vốn FDI"): người lướt tới không
  biết video nói về gì trong 1-2 giây là lướt đi. Ca thật: "Năm 2018 Việt Nam xếp chót bảng nhưng năm 2025
  đã vượt qua Mỹ và Anh" (không nói xếp hạng gì) được 35 lượt xem; các hook nói rõ chủ đề được 400-1.235.
- CẤM (video theo mẫu và câu view bị YouTube cắt kiếm tiền): mở bằng "Đừng…", "Sai lầm…",
  "Bạn có biết…", "Hôm nay…", "Cùng tìm hiểu…"; các từ "sốc", "giật mình", "kinh hoàng", "không
  thể tin", "sự thật sẽ khiến bạn…"; câu hỏi chung chung kiểu "…đạt bao nhiêu?"."""


# ---------------------------------------------------------------- KÊNH TIẾNG HÀN (20/11/2026)
# Lời nhắc chung vẫn bằng tiếng Việt (đã được tinh chỉnh qua nhiều ca thật); khối dưới đây đổi NGÔN NGỮ ĐẦU RA
# và đưa ví dụ / khuôn cấm bằng tiếng Hàn. Các cổng code soát kịch bản tiếng Hàn ở src/claims_ko.py, src/story.py.
KO_WRITER = """

NGÔN NGỮ — KÊNH NÀY DÀNH CHO NGƯỜI HÀN (ưu tiên hơn mọi ví dụ tiếng Việt ở trên):
- "voice", "hooks", "claims" viết bằng TIẾNG HÀN tự nhiên như YouTuber Hàn kể chuyện (đuôi -요/-습니다/-죠, câu
  ngắn). Ví dụ tiếng Việt ở trên chỉ để hiểu ý — KHÔNG dịch nguyên văn.
- "Từ" = cụm cách nhau bởi dấu cách (어절). Mỗi cảnh CHỈ 3-5 cụm (tiếng Hàn đọc số rất dài: "2024년" =
  이천이십사년 — đo thật 1 cụm/giây, nên câu 5 cụm đã dài 5 giây). Ít năm, ít số lẻ trong một câu.
- Tóm tắt nguồn đã viết bằng tiếng Hàn, số theo kiểu Hàn: chép ĐÚNG dạng số trong đó (1,910시간, 0.75명, 36.7%).
  Chỉ dùng 만/억/조 khi tóm tắt đã ghi sẵn dạng đó (vd "약 5,170만"); không tự quy đổi đơn vị.
- Hiệu hai tỷ lệ % là "%p" (퍼센트포인트), không phải "%".
- Tên nước đúng như trong tóm tắt (한국, 일본, 중국...). So sánh bằng con số, giọng trung tính — không khơi gợi đối
  đầu dân tộc (한일/한중 감정).
- Ví dụ hook ĐÚNG KIỂU (không chép nguyên): a) "한국 기대수명 83.6세, 싱가포르를 앞질렀습니다." b) "지금 한국은 1980년 일본
  수준" — CHỈ khi tóm tắt có dòng "같은 수준" ghi đúng hai năm đó. c) "129개국 중 73위, 한국 근로시간의 의외의 순위". f) đố: "209개국 중 한국 산림 비율은 몇 위일까요?" rồi câu 2
  trả lời ngay "23위입니다."
- Người Hàn đã nghe mãi về 저출산 / 고령화 / "OECD 꼴찌": video mở bằng đúng kết luận ai cũng biết chỉ giữ chân được
  khoảng một nửa so với video có thứ hạng ít người ngờ tới (đo thật, 22% so với 47%). Với chủ đề quen, mở bằng chi
  tiết ít người biết trong Điểm nhấn.
- Câu kết: câu hỏi ngắn đuôi -요 có con số của hook, vd "214위, 이 순위는 앞으로 바뀔까요?" — KHÔNG kết bằng khuôn
  "<숫자>, <명사>입니다." (đã lặp ở 15/20 video), không "댓글로 알려 주세요" / "구독" trong lời đọc.
- CẤM: mở bằng "왜…?" với ý tưởng bảng số; "충격", "경악", "소름", "하지 마세요", "알고 계셨나요", "안녕하세요",
  "오늘은"; câu đệm "데이터에 따르면", "통계에 따르면", "수치를 보면", "즉", "다시 말해"; nêu nguyên nhân (때문,
  정책, 덕분...) mà tóm tắt không nói; "역대 최고/최저" (bảng chỉ có từ năm đầu); "예상/전망/것입니다" cho năm đã
  có số; "계속/꾸준히 증가" khi dãy số có lúc đi ngược.
- Hook KHÔNG đọc năm của số liệu ("2024년…" = 이천이십사년, 1,5 giây vàng chỉ để báo một năm đã qua — 14/14 video kênh
  tới 04/12 mở như vậy): năm nói một lần ở phần thân ("2024년 기준"). Mốc năm quá khứ để so (1980년 일본) vẫn được.
- Tóm tắt có mục "유엔 인구 전망": năm nay là 추정, các năm sau là 전망 — dùng được cho hook ("유엔 전망으로 2050년…"),
  nhưng MỖI câu nhắc năm đó phải có "유엔 추계/전망/추정" (máy kiểm từng câu). Đây là ngoại lệ duy nhất của luật cấm
  "예상/전망" bên dưới.
- Tóm tắt có dòng "더 최신 국가 통계": số hiện tại của 한국 phải là số đó (vd "2025년 0.8명"); thứ hạng thế giới / so OECD
  vẫn theo năm của bảng chung, nói rõ năm ("2024년 기준 215개국 중 214위").
- Mọi con số viết bằng CHỮ SỐ — không viết "칠십삼 퍼센트". Không để sót chữ Việt trong lời đọc."""

KO_PRODUCER = """

NGÔN NGỮ: kênh tiếng Hàn — MỌI chữ hiện trên hình (title, label, caption, tên trục...) viết TIẾNG HÀN, ngắn
(≤ 12 ký tự cho nhãn). Số viết kiểu Hàn (1,234.5). "voice" chép NGUYÊN VĂN câu tiếng Hàn của kịch bản.
"source" chỉ ghi TÊN nguồn + năm (vd "Our World in Data (2024)") — không ghi thứ hạng, giải thích hay câu tiếng Anh.
Câu tiếng Hàn ngắn (3-5 cụm ≈ 4 giây): cảnh "map" và "bar_race" (cần ≥ 5 giây) LUÔN gánh HAI câu liền nhau."""


def language_block(kind: str) -> str:
    """Khối lời nhắc đổi ngôn ngữ đầu ra cho kênh không phải tiếng Việt ("" với kênh Việt)."""
    from . import lang
    if lang.code() != "ko":
        return ""
    return {"writer": KO_WRITER, "producer": KO_PRODUCER}.get(kind, "")


def content_problems(script: dict, summary: str, source_text: str = "") -> list:
    """Lỗi NỘI DUNG mà code soát được với bảng số của ý tưởng (src/claims.py): so sánh sai, nêu nguyên
    nhân mà bảng không nói, "liên tục tăng" trái dãy số, hook "Vì sao…?" không trả lời được. Dùng chung
    cho Biên kịch (trả về viết lại), main (cổng cuối) và daily (kịch bản cũ đã lưu)."""
    from . import claims
    out = [f"so sánh sai — {p}" for p in claims.script_comparison_problems(script, summary)]
    out += claims.script_cause_claims(script, summary)
    out += claims.script_trend_problems(script, summary)
    out += claims.wording_problems([s.get("voice", "") for s in script.get("scenes") or []
                                    if isinstance(s, dict)], summary)
    # số cũ của nước người xem khi tóm tắt đã có số mới hơn của cơ quan thống kê quốc gia (04/12/2026)
    out += claims.stale_home_problems([s.get("voice", "") for s in script.get("scenes") or [] if isinstance(s, dict)],
                                      summary)
    # năm ước tính / dự báo của Liên Hợp Quốc phải được nói là ước tính / dự báo (04/12/2026)
    out += claims.projection_problems([s.get("voice", "") for s in script.get("scenes") or [] if isinstance(s, dict)],
                                      summary)
    # "tỉnh ngang cả nước X" (ý tưởng GRDP, 05/12/2026): chỉ cặp nằm trong bảng quy mô cùng năm, lệch ≤ 10%
    from .sources import grdp
    out += grdp.pair_problems([s.get("voice", "") for s in script.get("scenes") or [] if isinstance(s, dict)], summary)
    # bậc đơn vị so với CẢ toàn văn bài nguồn (03/12/2026): tóm tắt RSS hay thiếu câu có số lớn -> "13억" (nguồn:
    # "1.3 billion") lọt vì chỉ có trong toàn văn
    out += claims.scale_problems([str(s.get("voice", "")) for s in script.get("scenes") or [] if isinstance(s, dict)],
                                 f"{summary or ''} {source_text or ''}")
    out += claims.advice_problems([s.get("voice", "") for s in script.get("scenes") or [] if isinstance(s, dict)])
    why = claims.why_hook_problem(script, summary)
    return out + ([why] if why else [])


def recent_endings_block(recent: list) -> str:
    """Câu kết của các kịch bản gần đây — để Biên kịch kết khác đi (chống "theo mẫu")."""
    if not recent:
        return ""
    return ("\nCÂU KẾT CÁC VIDEO GẦN ĐÂY (câu kết mới phải hỏi theo CÁCH KHÁC, không lặp đuôi câu):\n"
            + "\n".join(f"- {e}" for e in recent[:8]) + "\n")


def recent_hooks_block(recent: list) -> str:
    if not recent:
        return ""
    return ("\n- Các video GẦN ĐÂY đã mở đầu thế này — hook mới phải KHÁC cách mở (không lặp ba từ"
            " đầu, không lặp khuôn câu):\n" + "\n".join(f"  · {h}" for h in recent[:8]))


def write_script(idea: dict, cfg: dict, feedback: str = None, source_text: str = "",
                 recent_hooks: list = None, lessons: str = "", log_problems=None,
                 hook_bonus=None, recent_endings: list = None) -> dict:
    """Viết kịch bản 60-90 giây + 3 phương án câu mở đầu; máy chọn câu mạnh nhất (src/story.py).

    Tự kiểm số cảnh/số từ/số con số; hụt chuẩn thì trả lại cho LLM viết lại, cuối cùng
    giữ bản ÍT LỖI NHẤT (bản viết lại có khi còn tệ hơn bản đầu).
    feedback: lỗi từ agent Kiểm chứng (luồng "sai thì trả về Biên kịch").
    source_text: toàn văn bài nguồn. Trước đây Biên kịch chỉ thấy đoạn tóm tắt RSS
    vài dòng nên không có số mà dùng — kịch bản ra 1-2 con số, toàn câu chữ.
    recent_hooks: câu mở đầu của các video gần đây — hook mới phải khác (chống "theo mẫu").
    recent_endings: câu kết của các kịch bản gần đây — câu kết mới không được lặp khuôn (story.ending_repeat_problem).
    lessons: bài học hệ thống TỰ HỌC được (src/learning.py: lỗi hay mắc, luật Du dạy, sở thích người
    xem, kịch bản mẫu). log_problems(problems, stage): ghi lại lỗi mỗi lượt viết để lần sau học.
    hook_bonus(text): điểm cộng cho một câu mở đầu theo những gì người xem đã cho thấy.
    """
    from . import claims, story
    ch = cfg["channel"]
    lo_words, hi_words = word_budget(cfg)
    lo_scenes, hi_scenes = scene_budget(cfg)
    recent = [h for h in (recent_hooks or []) if h]
    recent_block = recent_hooks_block(recent)
    recent_openers = [story.opener(h) for h in recent]
    endings = [e for e in (recent_endings or []) if e]
    ending_block = recent_endings_block(endings)
    from .sources.datatable import is_data_source
    data_story = DATA_STORY if is_data_source(idea.get("source_name")) else ""
    excerpt = (source_text or "").strip()[:5000]
    source_block = (f"\nTRÍCH BÀI NGUỒN (mọi con số trong kịch bản phải lấy từ đây hoặc từ tóm tắt"
                    f" bên trên, tuyệt đối không tự nghĩ ra):\n\"\"\"\n{excerpt}\n\"\"\"\n"
                    if excerpt else "")
    base_description = f"""Viết kịch bản video dọc {ch['video_seconds_min']}-{ch['video_seconds_max']} giây
cho kênh "{ch['name']}". Tốc độ đọc ~{words_per_second(cfg) * 60:.0f} từ/phút -> TỔNG LỜI ĐỌC PHẢI ĐẠT {lo_words}-{hi_words} từ.

Ý tưởng: {idea['title']}
Góc: {idea['angle']}
Nguồn gốc: {idea['source_url']}
Tóm tắt nguồn: {idea.get('summary', '')}
{source_block}
Luật chính sách (bắt buộc tuân thủ): {cfg['policy_rules']}
{_formula_block()}

Yêu cầu CỨNG về cấu trúc (video đổi cảnh mỗi 2-4 giây):
- Chia thành {lo_scenes}-{hi_scenes} CẢNH. Mỗi cảnh đúng 1 câu lời đọc NGẮN (10-13 từ). Đếm từ trước
  khi trả lời: vượt ngân sách từ là bị trả lại.
- Đây là KỂ CHUYỆN NGẮN, không phải đọc bảng số. Số liệu thật của kênh: người xem bỏ đi nhiều nhất
  trong 15 GIÂY ĐẦU, đúng ở câu định nghĩa ("Chỉ số này đo lường…"), câu đệm chung chung ("Chiếc
  điện thoại trong tay bạn là…") và câu lùi về năm đầu bảng ("Nhìn lại năm 1960…"); còn kịch bản
  câu nào cũng một con số là ĐỌC BẢNG. Viết ĐÚNG THEO KHUÔN CẢNH sau (mỗi dòng một cảnh, giữ đúng
  vai; thêm 1-3 cặp SỐ+NGHĨA trước NGÃ RẼ để đủ {lo_scenes}-{hi_scenes} cảnh):
  1. HOOK — xem luật hook bên dưới.
  2. SỐ — con số chứng minh hook, nói thẳng (biểu đồ hiện cùng lúc).
  3. NGHĨA — KHÔNG thêm số liệu mới: con số ở cảnh 2 nghĩa là gì — dùng "Cách nói dễ hình dung"
     nếu tóm tắt có ("tức là cứ 3 người thì 2…"), hoặc so với thứ quen thuộc CÓ TRONG NGUỒN, hoặc hệ
     quả trực tiếp của con số. Không nêu nguyên nhân, không định nghĩa chỉ số, không câu đệm.
  4. SỐ — điểm nhấn thứ nhất.
  5. NGHĨA — như cảnh 3, cho con số ở cảnh 4.
  6. SỐ — điểm nhấn thứ hai.
  7. NGHĨA.
  8. NGÃ RẼ — điều ngược với điều người ta vẫn nghĩ (phải có trong nguồn), có con số.
  9. NGHĨA.
  10. SỐ — con số khép lại câu chuyện.
  11. KẾT — MỘT câu hỏi ngắn người xem trả lời được bằng một từ (cao hay thấp, nhanh hay chậm, đúng như
      bạn nghĩ không…), chứa ĐÚNG con số hoặc đối tượng của hook để video lặp vòng (máy kiểm), KHÔNG thêm
      con số mới. Ví dụ: "Hạng 91 trên 212 — bạn đã đoán trúng chưa?". Đổi cách hỏi mỗi video (máy so
      với câu kết gần đây). Chủ đề sức khoẻ / tiền bạc: hỏi về CON SỐ, không hỏi người xem sẽ chi tiêu,
      ăn uống, ngủ nghỉ thế nào (đó là khuyên — máy chặn). Không kêu gọi like / đăng ký / bình luận.
- KHÔNG nêu nguyên nhân hay bối cảnh lịch sử (chính sách, cải cách, mở cửa, sự kiện…) mà nguồn
  không nói rõ — đó là bịa, máy sẽ chặn.
- VĂN NÓI: câu ngắn, tự nhiên như kể cho bạn nghe — NHƯNG mọi con số vẫn viết bằng CHỮ SỐ
  ("73%", "năm 2018", "8,9 tuổi"), không viết "bảy mươi ba phần trăm": giọng đọc tự đọc thành
  lời, còn máy cần chữ số để đối chiếu nguồn. Không để sót chữ Hàn/Anh chưa dịch. CẤM câu đệm kiểu báo cáo: "Số liệu cho thấy",
  "Tính toán cho thấy", "Điều này có nghĩa là", "Cụ thể,", "Theo số liệu", "Nhìn rộng ra".
- Mỗi cảnh kèm mô tả hình (biểu đồ gì, dữ liệu gì) + nguồn dữ liệu của cảnh đó.
- GIÀU SỐ LIỆU nhưng CHỌN LỌC: 5-7 con số đắt nhất lấy từ nguồn (kênh tên là "{ch['name']}" —
  thiếu số là hỏng, nhưng đọc tràn lan cũng hỏng). LUÔN viết số bằng CHỮ SỐ ("8.030", "38%",
  "15 tỷ"), không viết bằng chữ ("tám nghìn").
- CẨN THẬN ĐƠN VỊ khi nguồn là tiếng Hàn/Anh: 만 = 10.000 (54만 = 540.000),
  억 = 100 triệu; million = triệu, billion = tỷ. Quy đổi sai một bậc là tai nạn.
- TUYỆT ĐỐI không tự chế con số để giật gân ("99% người...", "9 trên 10 người...") — hook
  cũng chỉ được dùng con số có trong bài nguồn. Máy sẽ đối chiếu TỪNG con số với nguồn.
- KHÔNG TỰ TÍNH số mới (hiệu số "tăng thêm 168", tỷ số "gấp 86 lần", số năm "sau 35 năm"): tóm tắt
  đã tính sẵn nhiều dòng "gấp N lần", "Sau N năm" — chỉ dùng đúng những con số đã có.
- Mọi con số trong lời đọc phải ghi rõ lấy từ nguồn nào.
{HOOK_GUIDE}{recent_block}{ending_block}""" + data_story + (lessons or "") + language_block("writer")
    if feedback:
        base_description += f"""

AGENT KIỂM CHỨNG ĐÃ PHÁT HIỆN LỖI SỐ LIỆU Ở BẢN TRƯỚC — phải sửa đúng theo nguồn:
{feedback}"""
    expected = """JSON object:
{"hooks": ["...", "...", "..."],
 "scenes": [{"voice": "<1 câu lời đọc>", "visual": "<mô tả hình/biểu đồ>", "data_source": "<nguồn>"}],
 "claims": [{"claim": "<khẳng định có số liệu>", "source": "<nguồn/link>"}]}"""

    description, best, best_problems = base_description, None, None
    tries = 2
    for attempt in range(tries):
        from . import lang
        answer = _run_single_task(
            role=f"Biên kịch video ngắn {lang.locale()['name']}",
            goal="Kịch bản cuốn hút, chính xác, dựng được bằng biểu đồ",
            description=description, expected_output=expected, models=writer_chain())
        try:
            script = as_script(extract_json(answer))
        except ValueError:                      # không móc được JSON nào ra
            script = as_script(None)
        # Máy sửa những thứ sửa được: gọt câu đệm, chọn câu mở đầu mạnh nhất trong 3 phương án
        # (phương án có số không có trong nguồn thì không được chọn)
        story.strip_fillers(script)
        summary = idea.get("summary")
        story.pick_hook(script, recent_openers, is_sourced=lambda text: not unsourced_numbers(
            {"scenes": [{"voice": text}]}, idea, source_text)
            and not claims.comparison_problems([text], summary)
            and not claims.why_hook_problem({"scenes": [{"voice": text}]}, summary),
            bonus=hook_bonus, subject=story.subject_words(summary) if data_story else set())
        problems = script_problems(script, cfg, recent_openers, recent_endings=endings)
        problems += content_problems(script, summary, source_text)
        if problems and log_problems:
            try:
                log_problems(problems, "writer")
            except Exception as exc:          # ghi bộ nhớ học lỗi không được làm hỏng việc viết
                log.warning("Không ghi được lỗi vào bộ nhớ học: %s", exc)
        if best is None or len(problems) <= len(best_problems):
            best, best_problems = script, problems
        if not problems:
            return script
        log.warning("Kịch bản hụt chuẩn (%s) — lần viết %d/%d", "; ".join(problems),
                    attempt + 1, tries)
        description = base_description + f"""

BẢN NHÁP TRƯỚC BỊ TRẢ LẠI vì: {'; '.join(problems)}.
Phải đạt {lo_scenes}-{hi_scenes} cảnh, {lo_words}-{hi_words} từ, ÍT NHẤT 5 con số cụ thể viết bằng
CHỮ SỐ (lấy từ TRÍCH BÀI NGUỒN), nhắc tối đa {MAX_SPOKEN_YEARS} mốc năm khác nhau, không quá
{MAX_NUMBER_RUN} câu có số đứng liền nhau, hook đúng LUẬT HOOK, 15 giây đầu không có câu định nghĩa
hay hai câu liền nhau không có số, câu kết là câu hỏi ngắn có con số của hook (không lặp khuôn câu kết gần đây).
Tách mỗi ý thành một cảnh riêng, đừng gộp."""
    log.warning("Vẫn hụt chuẩn sau %d lần viết — giữ bản ít lỗi nhất (%s)", tries,
                "; ".join(best_problems))
    return best


# ---------------------------------------------------------------- Sản xuất
TEMPLATE_GUIDE = """Các template có sẵn và tham số (CHỈ dùng đúng các template này):
1. "big_number": {"title": str, "value": số, "suffix": str, "source": str, "decimals": int}
   — một con số gây ấn tượng đếm từ 0. Dùng khi lời đọc xoay quanh MỘT con số.
2. "versus": {"title": str, "left": {"label": str, "value": số}, "right": {"label": str,
   "value": số}, "suffix": str, "source": str, "decimals": int}
   — so sánh 2 bên (Việt-Hàn để left=Việt Nam, right=Hàn Quốc).
3. "bar_chart": {"title": str, "items": [{"label": str, "value": số}], "unit": str,
   "source": str, "decimals": int} — xếp hạng 3-6 mục.
4. "line_chart": {"title": str, "xs": [số...], "ys": [số...], "unit": str, "source": str,
   "decimals": int} — xu hướng theo thời gian, xs/ys cùng độ dài.
   SO HAI NƯỚC QUA CÁC NĂM (dạng mạnh nhất của kênh): thay "ys" bằng
   "series": [{"label": "Việt Nam", "ys": [...]}, {"label": "Hàn Quốc", "ys": [...]}],
   mỗi "ys" dài bằng "xs" (cùng các năm). Màu đỏ/xanh của hai nước tự gán theo nhãn.
5. "statement": {"text": str (<= 14 từ), "source": str} — câu chữ lớn giữa màn,
   KHÔNG có số. Dùng cho hook, câu dẫn, câu chuyển, câu kết.
6. "percent": {"title": str, "value": số từ 0 đến 100, "label": str, "source": str,
   "decimals": int} — vòng tròn tô dần tới X%. Dùng khi lời đọc xoay quanh MỘT tỷ lệ
   phần trăm nằm trong khoảng 0-100% ("hơn 60% số ca", "chiếm 38,4%"). Phần trăm
   TĂNG/GIẢM vượt 100% thì dùng "big_number" với suffix "%".
7. "bar_race": {"title": str, "unit": str, "source": str} — CUỘC ĐUA SỐ LIỆU: thanh ngang
   của nhiều nước đổi chỗ theo thứ hạng qua từng mốc năm. CHỈ dùng khi DỮ LIỆU NGUỒN có
   bảng theo năm của từ 3 nước trở lên. KHÔNG chép số — máy tự điền "years"/"items" từ
   bảng. Cảnh này chạy lâu: cho nó gánh 2-3 câu lời đọc kể diễn biến cuộc đua.
8. "map": {"title": str, "unit": str, "source": str} — BẢN ĐỒ tô màu theo số liệu năm mới
   nhất (châu Á, hoặc THẾ GIỚI khi dữ liệu nguồn có "Số liệu từng nước"), Việt Nam và Hàn Quốc
   có nhãn số riêng. CHỈ dùng khi DỮ LIỆU NGUỒN có bảng số của từ 3 nước trở lên. KHÔNG chép
   số — máy tự điền "items"/"year" từ bảng. Hợp với câu nói về bức tranh cả khu vực/thế giới,
   hoặc Việt Nam đứng ở đâu so với thế giới.
9. "scatter": {"title": str, "source": str} — BIỂU ĐỒ TƯƠNG QUAN 2 CHIỀU (trục X và trục Y, mỗi
   nước một điểm kèm cờ và tên). CHỈ dùng khi DỮ LIỆU NGUỒN có dòng "Cặp chỉ số từng nước" /
   "국가별 2차원 수치". KHÔNG chép số — máy tự điền tên hai trục và toạ độ các nước từ bảng. Cho
   cảnh này gánh trọn 2 câu (≥ 5 giây lời) kể xu hướng chung hoặc trường hợp ngược xu hướng.
"""

# Hệ số trần lời cho một hình: cuộc đua chạy suốt cảnh (x3); bản đồ / tương quan 2 chiều nhiều chi tiết
# để đọc (x1,5 — ca thật #7: bản đồ gánh 41 từ bị chê "đứng yên", chia ngắn lại bị chê "quá ngắn")
WORDS_ALLOWANCE = {"bar_race": 3.0, "map": 1.5, "scatter": 1.8}


def static_scenes(spec: list, max_words: int) -> list:
    """Các cụm cảnh mà mỗi hình phải đứng yên quá lâu -> danh sách mô tả ngắn.

    Một câu lời có thể trải trên nhiều cảnh liền nhau (cùng 'voice'); thời lượng câu
    được chia đều cho các cảnh đó (assemble.voice_groups). Vì vậy đo theo SỐ TỪ của câu
    chia cho SỐ CẢNH gánh nó."""
    out, k = [], 0
    while k < len(spec):
        v = " ".join(str(spec[k].get("voice") or "").split())
        j = k
        while j + 1 < len(spec) and " ".join(str(spec[j + 1].get("voice") or "").split()) == v:
            j += 1
        words, scenes = len(v.split()), j - k + 1
        limit = max_words * WORDS_ALLOWANCE.get(spec[k].get("template"), 1.0)
        if v and words / scenes > limit:
            out.append(f"cảnh {k + 1} ({spec[k].get('template')}) mang {words} từ cho {scenes} hình")
        k = j + 1
    return out


# Cảnh nhiều chi tiết cần đủ thời gian để mắt kịp đọc (ca thật kịch bản #7: bản đồ thế giới
# chia câu mở đầu 4 giây với một cảnh chữ, chỉ còn 2,3 giây — chưa tô màu xong đã chuyển cảnh)
RICH_MIN_SECONDS = {"map": 5.0, "bar_race": 5.0, "scatter": 5.0}
# Hai bước TỰ SỬA bên dưới (gộp câu, đổi cuộc đua thành đường) tính có biên: giọng TTS mỗi hôm nhanh chậm khác nhau
# và video còn được đọc nhanh tới x1,12; tiếng Hàn câu ÍT SỐ đọc nhanh hơn hẳn mức trung bình 1,1 cụm/giây — câu 7 cụm
# ước 6,4 giây thật ra chỉ đọc mất 4,0 giây (chạy thử 24/11). Đổi nhầm một cuộc đua ~6 giây thành đường thì mất ít.
RICH_MARGIN = 1.5


def _voice_runs(spec: list) -> list:
    """Các cụm cảnh LIỀN NHAU cùng một lời đọc -> [(lời, [chỉ số cảnh])] (như assemble.voice_groups)."""
    runs = []
    for i, sc in enumerate(spec):
        v = " ".join(str(sc.get("voice") or "").split())
        if runs and v and v == runs[-1][0]:
            runs[-1][1].append(i)
        else:
            runs.append((v, [i]))
    return runs


def short_rich_scenes(spec: list, wps: float) -> list:
    """Cảnh bản đồ/cuộc đua có quá ít thời gian lời -> danh sách mô tả ngắn. Thời lượng của câu
    chia cho các cảnh cùng lời theo 'seconds' (đúng như assemble.share_seconds)."""
    out = []
    for voice, idx in _voice_runs(spec):
        weights = [max(float(spec[i].get("seconds") or 0), 0.1) for i in idx]
        for i, w in zip(idx, weights):
            need = RICH_MIN_SECONDS.get(spec[i].get("template")) if not spec[i].get("lead") else None
            have = len(voice.split()) / wps * w / sum(weights)
            if need and have < need:
                out.append(f"cảnh {i + 1} ({spec[i]['template']}) chỉ có ~{have:.1f} giây lời, cần"
                           f" ≥ {need:.0f} giây: cho nó gánh trọn 1-2 câu (≥ {int(need * wps) + 1} từ),"
                           " không chia câu đó với cảnh khác")
    return out


def make_room_for_rich(spec: list) -> list:
    """Tự sửa cuối cùng: cảnh chữ chia chung câu với cảnh bản đồ/cuộc đua thì bỏ cảnh chữ —
    lời vẫn nằm nguyên trên cảnh bản đồ nên không mất câu nào, bản đồ được trọn thời lượng."""
    drop = set()
    for _, idx in _voice_runs(spec):
        if len(idx) > 1 and any(spec[i].get("template") in RICH_MIN_SECONDS for i in idx):
            drop |= {i for i in idx if spec[i].get("template") == "statement"}
    return [sc for i, sc in enumerate(spec) if i not in drop]


def absorb_statements(spec: list, wps: float) -> list:
    """Tự sửa: cảnh bản đồ/cuộc đua đứng MỘT MÌNH với một câu quá ngắn -> nhận thêm câu của cảnh chữ liền sau (hoặc
    liền trước): lời giữ nguyên thứ tự, chỉ mất hình cảnh chữ, bản đồ đủ thời gian để xem. Ca thật 24/11 (chạy thử bản
    đồ 17 시도): model cho bản đồ gánh 5 cụm từ (3,2 giây) dù bị trả lại 3 lần, câu sau là cảnh chữ."""
    spec = list(spec)
    i = 0
    while i < len(spec):
        sc = spec[i]
        need = RICH_MIN_SECONDS.get(sc.get("template")) if not sc.get("lead") else None
        voice = " ".join(str(sc.get("voice") or "").split())
        alone = all(" ".join(str(spec[j].get("voice") or "").split()) != voice
                    for j in (i - 1, i + 1) if 0 <= j < len(spec))
        if need and voice and alone and len(voice.split()) / wps < need * RICH_MARGIN:
            for j in (i + 1, i - 1):
                if 0 <= j < len(spec) and spec[j].get("template") == "statement":
                    other = " ".join(str(spec[j].get("voice") or "").split())
                    nb = [k for k in (j - 1, j + 1) if 0 <= k < len(spec) and k != i]
                    if not other or any(" ".join(str(spec[k].get("voice") or "").split()) == other for k in nb):
                        continue                    # câu đó còn hình khác đi kèm — không đụng
                    sc["voice"] = f"{voice} {other}" if j > i else f"{other} {voice}"
                    sc["seconds"] = float(sc.get("seconds") or 0) + float(spec[j].get("seconds") or 0)
                    del spec[j]
                    if j < i:
                        i -= 1
                    break
        i += 1
    return spec


def short_race_to_line(spec: list, wps: float) -> list:
    """Tự sửa sau absorb_statements: cuộc đua vẫn quá ngắn (một câu, không có cảnh chữ cạnh để gộp) -> biểu đồ đường
    CÙNG số liệu (năm, giá trị đã do code điền từ bảng): 4 giây đủ xem một đường, không đủ cho các thanh chạy hết các
    mốc năm. Ca thật 24/11 (chạy thử bản đồ 17 시도): cuộc đua 3 thanh 4 giây cho câu "2018년 전국 … 1명 아래로"."""
    for voice, idx in _voice_runs(spec):
        if len(idx) != 1:
            continue
        sc = spec[idx[0]]
        p = sc.get("params") or {}
        if (sc.get("template") != "bar_race" or sc.get("lead")
                or len(voice.split()) / wps >= RICH_MIN_SECONDS["bar_race"] * RICH_MARGIN):
            continue
        years, items = p.get("years") or [], [it for it in p.get("items") or [] if isinstance(it, dict)]
        if len(years) < 2 or not items:
            continue
        keep = sorted(items, key=lambda it: str(it.get("label", "")).lower() not in FOCUS_LABELS)[:MAX_LINES]
        keep = [it for it in items if it in keep]
        series = [{"label": str(it["label"]), "xs": list(years), "ys": list(it["values"])} for it in keep
                  if len(it.get("values") or []) == len(years)]
        if not series:
            continue
        log.info("Cuộc đua chỉ ~%.1f giây lời — đổi sang biểu đồ đường cùng số liệu", len(voice.split()) / wps)
        sc["template"] = "line_chart"
        sc["params"] = {k: v for k, v in p.items() if k in ("title", "unit", "source", "decimals")}
        sc["params"].update(xs=list(years), series=series)
    return spec


LEAD_VISUALS = ("map", "bar_race", "line_chart", "scatter")


def visual_first(spec: list) -> list:
    """Tự sửa: video có bản đồ / cuộc đua / biểu đồ đường mà cảnh MỞ ĐẦU lại là chữ -> câu mở đầu nằm trên chính hình đó.

    Đo 01/12/2026 trên Shorts đã đăng: mở bằng bản đồ / cuộc đua thì ~43% (kênh Hàn) / ~55% (kênh Việt) người xem không
    lướt qua; mở bằng cảnh chữ / số trên nền trống chỉ ~23% / ~46% — giây đầu quyết định YouTube có đẩy video tiếp không.
    Lời đọc giữ nguyên thứ tự, chỉ đổi HÌNH của câu mở đầu:
      - hình nằm NGAY sau câu mở đầu -> gộp làm một cảnh (bản đồ không phải tô lại từ đầu ở cảnh thứ hai);
      - hình nằm xa hơn -> cảnh mở đầu dùng bản sao của hình (cùng số liệu do code điền), hình gốc vẫn ở chỗ cũ.
    Cảnh bản sao đánh dấu "lead": khung đầu (HookContext) tô bản đồ ~0,3 giây và hình còn quay lại sau, nên không bị
    luật "cảnh nhiều chi tiết cần ≥ 5 giây" bắt."""
    runs = [(v, idx) for v, idx in _voice_runs(spec) if v]
    if not runs:
        return spec
    hook, first = runs[0]
    inside = [i for i in first if spec[i].get("template") in LEAD_VISUALS]
    if inside:
        if inside[0] == first[0]:
            return spec
        # câu mở đầu chia cho cảnh chữ + hình (ca thật video Hàn #10: chữ "1960년 3배에서…" trước, biểu đồ sau) -> hình
        # lên trước trong cùng câu. Giọng đọc gắn theo cảnh ĐẦU của câu nên bộ đệm giọng không lệch.
        spec = list(spec)
        spec.insert(first[0], spec.pop(inside[0]))
        log.info("Câu mở đầu: %s lên trước cảnh chữ", spec[first[0]].get("template"))
        return spec
    later = next((j for j in range(first[-1] + 1, len(spec)) if spec[j].get("template") in LEAD_VISUALS), None)
    if later is None:
        return spec
    spec = [dict(sc) for sc in spec]
    seconds = sum(float(spec[i].get("seconds") or 0) for i in first)
    target = dict(spec[later], params=copy.deepcopy(spec[later].get("params") or {}))
    other = " ".join(str(target.get("voice") or "").split())
    alone = sum(1 for sc in spec if " ".join(str(sc.get("voice") or "").split()) == other) == 1
    if later == first[-1] + 1 and alone:
        target.update(voice=f"{hook} {other}", seconds=seconds + float(target.get("seconds") or 0))
        drop = set(first) | {later}
    else:
        target.update(voice=hook, seconds=seconds, lead=True)
        drop = set(first)
    log.info("Cảnh mở đầu là chữ trong khi video có %s — câu mở đầu chuyển lên hình đó", target.get("template"))
    head = spec[:first[0]]                         # cảnh không lời đứng trước (intro đời cũ) giữ nguyên chỗ
    return head + [target] + [sc for i, sc in enumerate(spec) if i >= first[0] and i not in drop]


FOCUS_LABELS = {"việt nam", "hàn quốc", "한국", "일본"}     # kênh Việt / kênh Hàn
MAX_LINES = 4              # biểu đồ đường trên khung dọc: quá 4 đường là không đọc nổi


def fill_world_map(p: dict, world: dict) -> None:
    """Cảnh bản đồ của ý tưởng "bản đồ thế giới": mọi nước trong bảng, kèm mã nước và thứ hạng
    (cùng hàm xếp hạng với phần tóm tắt -> hạng trên hình khớp hạng trong lời đọc)."""
    from .render.geo import PROVINCE_REGIONS
    from .sources.datatable import NATIONAL_KO, NATIONAL_VI, ranks_desc
    # bảng 17 시도 / 시군구 -> bản đồ Hàn Quốc theo tỉnh / quận huyện; bảng 34 tỉnh -> bản đồ Việt Nam
    pairs, region = world_codes(world)
    items = [dict(it, code=c) for it, c in pairs]
    rank = ranks_desc({it["code"]: it["value"] for it in items})
    p["year"], p["region"], p["total"] = world["year"], (region if region in PROVINCE_REGIONS else "world"), len(items)
    p["items"] = [dict(it, rank=rank[it["code"]]) for it in items]
    national = next((it["value"] for it in world["items"] if it["label"] in (NATIONAL_KO, NATIONAL_VI)), None)
    if region in PROVINCE_REGIONS and national is not None:
        p["national"] = national
    if world.get("unit"):              # giá trị tô màu khác chỉ số gốc (vd % thay đổi so với cùng tháng năm trước)
        p["unit"] = world["unit"]
    if world.get("period"):
        p["year"] = world["period"]


def world_codes(world: dict) -> tuple:
    """([(dòng bảng, mã)], bản đồ) của bảng mọi nước / mọi vùng. Bảng cấp 시군구 tra tên trong bản đồ 시군구 TRƯỚC
    ("세종시" vừa là tên phụ của tỉnh 세종 vừa là một đơn vị 시군구)."""
    from .render.geo import code_of, region_for, sgg_code
    rows = (world or {}).get("items", [])
    sgg = [(it, sgg_code(it["label"])) for it in rows]
    if sum(1 for _, c in sgg if c) >= max(10, len(rows) // 2):
        pairs = [(it, c) for it, c in sgg if c]
    else:
        pairs = [(it, code_of(it["label"])) for it in rows if code_of(it["label"])]
    return pairs, region_for([c for _, c in pairs])


def fill_series_from_data(spec: list, data_series: list, world: dict = None, scatter: dict = None) -> int:
    """Điền số liệu THẬT vào mọi cảnh line_chart / bar_race / map / scatter từ bảng gốc của ý tưởng.

    Model chỉ quyết định vẽ biểu đồ nào và cho nước nào (qua nhãn trong "series");
    số liệu do code chép từ bảng, nên không thể chép sai hay bịa. Nhãn không khớp nước nào
    (hoặc biểu đồ một đường không nhãn) thì vẽ đủ các nước có trong bảng. Cuộc đua luôn
    gồm mọi nước, trên những mốc năm nước nào cũng có số. `world` (datatable.parse_world_table):
    bảng mọi nước trong một năm -> cảnh bản đồ thành bản đồ thế giới. `scatter` (parse_scatter_table):
    cặp chỉ số 2 chiều của các nước -> cảnh biểu đồ tương quan.
    Trả về số cảnh đã điền.
    """
    if not data_series and not world and not scatter:
        return 0
    filled = 0
    for sc in spec:
        if not isinstance(sc.get("params"), dict):
            continue
        p = sc["params"]
        if sc.get("template") == "scatter" and scatter:
            p.update(year=scatter["year"], xLabel=scatter["xLabel"], xUnit=scatter["xUnit"],
                     yLabel=scatter["yLabel"], yUnit=scatter["yUnit"],
                     items=[dict(it) for it in scatter["items"]])
            filled += 1
            continue
        if sc.get("template") == "map" and world:
            fill_world_map(p, world)
            filled += 1
            continue
        if not data_series:
            continue
        if sc.get("template") == "map":
            # Bản đồ: năm mới nhất mà nước nào cũng có số
            common = set.intersection(*[set(s["xs"]) for s in data_series])
            if not common:
                continue
            year = max(common)
            p["year"] = year
            p["items"] = [{"label": s["label"], "value": dict(zip(s["xs"], s["ys"]))[year]}
                          for s in data_series]
            filled += 1
            continue
        if sc.get("template") == "bar_race":
            # Cuộc đua: mọi nước trong bảng, trên những mốc năm ai cũng có số
            years = sorted(set.intersection(*[set(s["xs"]) for s in data_series]))
            p["years"] = years
            p["items"] = [{"label": s["label"],
                           "values": [dict(zip(s["xs"], s["ys"]))[y] for y in years]}
                          for s in data_series]
            filled += 1
            continue
        if sc.get("template") != "line_chart":
            continue
        wanted = {str(s.get("label", "")).strip().lower()
                  for s in p.get("series") or [] if isinstance(s, dict)}
        # Không ghi rõ nước nào: vẽ Việt Nam và Hàn Quốc (góc của kênh), không phải cả 10
        # nước của một cuộc đua — 10 đường trên một khung dọc là mớ bòng bong (ca thật #18)
        chosen = ([s for s in data_series if s["label"].lower() in wanted]
                  or [s for s in data_series if s["label"].lower() in FOCUS_LABELS]
                  or data_series)
        if len(chosen) > MAX_LINES:              # cắt bớt nhưng luôn giữ Việt Nam, Hàn Quốc
            keep = sorted(chosen, key=lambda s: s["label"].lower() not in FOCUS_LABELS)[:MAX_LINES]
            chosen = [s for s in chosen if s in keep]
        p["series"] = [{"label": s["label"], "xs": list(s["xs"]), "ys": list(s["ys"])} for s in chosen]
        p["xs"] = sorted({x for s in chosen for x in s["xs"]})
        p.pop("ys", None)
        filled += 1
    return filled


def design_scenes(idea: dict, scenes: list, cfg: dict, log_problems=None, lessons: str = "") -> list:
    """Agent Sản xuất: dịch từng cảnh kịch bản thành scene spec cho engine Manim.

    Luật sắt: mọi con số phải lấy từ kịch bản, không bịa. Tự kiểm độ đa dạng
    template (video toàn big_number = nội dung theo mẫu lặp lại -> cấm).
    log_problems(problems, stage): ghi lỗi spec để lần sau học; lessons: lỗi spec hay mắc
    (src/learning.producer_lessons).
    """
    import collections

    pacing = cfg.get("pacing", {"scene_seconds_min": 2, "scene_seconds_max": 4})
    listing = "\n".join(
        f"- Cảnh {i+1}: LỜI: {s.get('voice','')} | HÌNH GỢI Ý: {s.get('visual','')}"
        f" | NGUỒN: {s.get('data_source','')}"
        for i, s in enumerate(scenes)
    )
    total_words = sum(len(str(s.get("voice", "")).split()) for s in scenes)
    target_secs = total_words / words_per_second(cfg)
    lo_total, hi_total = int(target_secs * 0.75), int(target_secs * 1.25)

    # Dữ liệu gốc của ý tưởng (bảng số World Bank, tóm tắt bài báo): agent được phép lấy số
    # ở đây để vẽ biểu đồ — một đường xu hướng cần 6-10 điểm, lời đọc không thể đọc hết.
    from .sources.datatable import before_world_table, parse_scatter_table, parse_world_table
    from .sources.worldbank import parse_series
    full_summary = str(idea.get("summary") or "").strip()
    # Bảng mọi nước (bản đồ thế giới) / bảng 2 chiều quá dài để đưa model — code đọc từ toàn văn, model chỉ
    # thấy phần kể chuyện phía trên
    world = parse_world_table(full_summary)
    scatter = parse_scatter_table(full_summary)
    source_data = before_world_table(full_summary).strip()[:3000]
    data_series = parse_series(source_data)
    data_block = (f"\nDỮ LIỆU NGUỒN (số thật, ĐƯỢC dùng cho biểu đồ kể cả khi lời đọc không nhắc"
                  f" hết):\n\"\"\"\n{source_data}\n\"\"\"\n" if source_data else "")
    if scatter:
        data_block += (
            f"\nCÓ CẶP CHỈ SỐ 2 CHIỀU CỦA {len(scatter['items'])} NƯỚC NĂM {scatter['year']}"
            f" (X = {scatter['xLabel']}, Y = {scatter['yLabel']}): NÊN có ĐÚNG MỘT cảnh \"scatter\""
            " (chỉ ghi title và source, máy tự điền tên hai trục và toạ độ mọi nước) gánh TRỌN 2 câu"
            " kể xu hướng chung hoặc trường hợp ngược xu hướng (≥ 5 giây lời).\n")
    _pairs, _region = world_codes(world) if world else ([], None)
    if world and _region in ("kr", "kr_sgg", "vn"):
        what = {"kr": "TỈNH/THÀNH HÀN QUỐC (시도)", "kr_sgg": "QUẬN/HUYỆN/THÀNH PHỐ HÀN QUỐC (시군구)",
                "vn": "TỈNH, THÀNH PHỐ VIỆT NAM (34 đơn vị sau sáp nhập 7/2025)"}[_region]
        country = "VIỆT NAM (Hoàng Sa, Trường Sa máy tự vẽ)" if _region == "vn" else "HÀN QUỐC"
        data_block += (
            f"\nCÓ SỐ LIỆU CỦA {len(_pairs)} {what} NĂM {world['year']}: NÊN có ĐÚNG MỘT"
            f" cảnh \"map\" (bản đồ {country} tô màu theo vùng, tự có nhãn nơi cao nhất / thấp nhất / cả nước — chỉ ghi"
            " title, unit, source, máy tự điền số mọi vùng) gánh TRỌN 1-2 câu nói nơi nào cao nhất, thấp nhất"
            " (≥ 5 giây lời; không chia câu đó cho cảnh khác — bản đồ cần thời gian để xem).\n")
    elif world:
        data_block += (
            f"\nCÓ SỐ LIỆU CỦA {len(world['items'])} NƯỚC NĂM {world['year']}: NÊN có ĐÚNG MỘT cảnh"
            " \"map\" (bản đồ THẾ GIỚI tô màu, Việt Nam và Hàn Quốc có nhãn hạng — chỉ ghi title,"
            " unit, source, máy tự điền số mọi nước) gánh TRỌN 1-2 câu nói Việt Nam đứng ở đâu trên"
            " thế giới (≥ 5 giây lời; không chia câu đó cho cảnh khác — bản đồ cần thời gian để xem).\n")
    if len(data_series) >= 3:
        from .render.geo import code_of
        labels = [s["label"] for s in data_series]
        pair = ([l for l in labels if l.lower() in FOCUS_LABELS] or labels)[:2]
        pair_json = ", ".join(f'{{"label": "{l}"}}' for l in pair)
        data_block += (
            f"\nBẢNG CÓ SỐ THEO NĂM CỦA {len(data_series)} NHÓM ({', '.join(labels[:10])}): phải có"
            " ĐÚNG MỘT cảnh \"bar_race\" (cuộc đua) gánh 2-3 câu kể diễn biến xếp hạng — chỉ ghi"
            " title, unit, source, máy tự điền số. Có thể thêm \"line_chart\" với \"series\":"
            f" [{pair_json}] (máy tự điền số) để soi riêng vài nhóm.")
        # Bản đồ chỉ khi các nhóm là NƯỚC vẽ được (bảng visa thì không): cảnh bản đồ hỏng bị
        # cửa kiểm spec đổi thành cảnh chữ — đừng gợi ý thứ sẽ hỏng
        if sum(1 for l in labels if code_of(l)) >= 3:
            data_block += (" NÊN có thêm MỘT cảnh \"map\" (bản đồ năm mới nhất, máy tự điền"
                           " số) cho câu nói về bức tranh cả khu vực — bản đồ là chất liệu đặc trưng"
                           " của kênh.")
        data_block += "\n"
    elif data_series:
        names = ", ".join(f'{{"label": "{s["label"]}"}}' for s in data_series)
        data_block += (
            "\nBẢNG CÓ SỐ THEO NĂM: nên có 1-2 cảnh \"line_chart\" so các nước qua các năm. Với cảnh"
            f" đó KHÔNG chép số — chỉ ghi \"series\": [{names}] (chọn nước cần vẽ) cùng title,"
            " unit, source; máy tự điền đúng xs/ys từ bảng.\n")

    base_description = f"""Video của kênh "{cfg['channel']['name']}", ý tưởng: {idea['title']}

Kịch bản (lời đọc tổng cộng {total_words} từ ≈ {target_secs:.0f} giây):
{listing}
{data_block}
{TEMPLATE_GUIDE}

Yêu cầu:
- Bám thứ tự kịch bản. ĐƯỢC gộp 2-3 cảnh kịch bản liền nhau thành MỘT cảnh đồ họa
  khi các con số cùng nhóm (so hạng -> "bar_chart", theo thời gian -> "line_chart",
  hai phe -> "versus"), nhưng cảnh gộp phải CỘNG DỒN thời lượng lời của các cảnh gốc.
- KHÔNG bỏ câu nào: mọi câu của kịch bản phải nằm nguyên văn trong "voice" của một cảnh.
  "seconds" chỉ là ước lượng thời gian đọc của cảnh (tổng khoảng {lo_total}-{hi_total} giây);
  máy sẽ đo lại theo giọng đọc thật.
- LUẬT SỐ LIỆU (quan trọng nhất): MỌI con số trong spec phải xuất hiện NGUYÊN VĂN
  trong lời kịch bản hoặc trong DỮ LIỆU NGUỒN. Cảnh nào lời đọc KHÔNG chứa con số ->
  BẮT BUỘC dùng "statement" (trừ khi vẽ biểu đồ bằng số của DỮ LIỆU NGUỒN đúng với ý
  câu đó). TUYỆT ĐỐI không tự chế số liệu, không ước lượng, không minh họa tượng trưng.
- LUẬT ĐA DẠNG: "big_number" chiếm tối đa 40%% số cảnh; hai cảnh liền nhau hạn chế
  cùng template; con số nhỏ tầm thường (1, 2, 3...) không đáng làm big_number.
  HAI con số cùng đơn vị của hai đối tượng (hai nước, hai món, trước và sau) -> MỘT cảnh
  "versus" thay vì hai cảnh "big_number". Số của MỘT đối tượng qua nhiều năm -> "line_chart".
  Từ 3 đối tượng cùng đơn vị trở lên -> "bar_chart".
- "seconds" mỗi cảnh thường {pacing['scene_seconds_min']}-{pacing['scene_seconds_max']} giây; cảnh gộp hai câu thì dài hơn.
- "title" ngắn <= 9 từ, tiếng Việt; "source" ghi nguồn của cảnh đó.
- CẢNH ĐẦU TIÊN (câu hook): "title" (hoặc "text" nếu là statement) là chính câu hook RÚT GỌN <= 9 từ,
  giữ nguyên con số/so sánh của hook — chữ này hiện đủ ngay khung hình đầu tiên, trước cả giọng đọc
  (người xem quyết định ở lại hay lướt đi trong 1-2 giây đầu).
- Mỗi cảnh có trường "voice": lời đọc NGUYÊN VĂN của (các) cảnh kịch bản tương ứng,
  không sửa chữ; cảnh gộp thì nối các câu lại.
- Câu lời DÀI (đọc lâu hơn {pacing['scene_seconds_max']} giây) thì chia thành nhiều cảnh
  đồ họa LIỀN NHAU, mỗi cảnh minh họa một ý của câu theo đúng thứ tự ý đó được đọc.
  Các cảnh ấy ghi CÙNG một "voice" nguyên văn cả câu: máy chỉ đọc câu đó MỘT lần
  rồi chia thời lượng cho các cảnh. Không chép "voice" của câu này sang cảnh của câu khác.
- KHÔNG thêm template "intro" (video không còn thẻ intro: cảnh 1 là câu hook).""" + (lessons or "") \
        + language_block("producer")
    expected = """JSON array, mỗi phần tử:
{"template": "<tên template>", "seconds": <số>, "voice": "<lời đọc nguyên văn>", "params": {...}}"""

    # Tập chữ số có thật — chuẩn đối chiếu chống bịa: lời kịch bản, tiêu đề ý tưởng (kịch
    # bản hay viết số bằng chữ: "tám nghìn...") và dữ liệu nguồn của ý tưởng.
    from .utils import digit_set, digits_of, number_values, spec_values
    allowed_text = (" ".join(str(s.get("voice", "")) for s in scenes)
                    + " " + str(idea.get("title", "")) + " " + str(idea.get("angle", ""))
                    + " " + full_summary)       # cả bảng mọi nước: bản đồ thế giới lấy số ở đó
    script_digits, script_values = digit_set(allowed_text), number_values(allowed_text)

    def known(v) -> bool:
        """Con số v có căn cứ: khớp theo chuỗi chữ số (kể cả quy đổi nghìn/triệu/tỷ),
        hoặc khớp theo giá trị ("4,9" với "4,90")."""
        if digits_of(v) & script_digits:
            return True
        try:
            f = float(v)
        except (TypeError, ValueError):
            return False
        return any(abs(f - x) <= 1e-9 * max(1.0, abs(x)) for x in script_values)

    def fabricated(spec: list) -> list:
        """Những con số trong spec KHÔNG có trong kịch bản/dữ liệu nguồn (trừ trục năm xs)."""
        return [v for sc in spec for v in spec_values(sc.get("params"))
                if digits_of(v) and not known(v)]

    def as_spec(obj) -> list:
        """Đưa câu trả lời về đúng dạng danh sách cảnh (model dự phòng hay trả sai khuôn)."""
        if isinstance(obj, dict):
            obj = next((v for v in obj.values() if isinstance(v, list)), [])
        if not isinstance(obj, list):
            return []
        scenes_out = [s for s in obj if isinstance(s, dict)]
        for s in scenes_out:
            if not isinstance(s.get("params"), dict):
                s["params"] = {}
        return scenes_out

    # Một hình được "gánh" tối đa chừng này từ lời đọc: ~2 lần nhịp đổi cảnh tối đa.
    # (Ca thật #17: cảnh so găng gộp hai câu dài, đứng yên 13 giây.)
    max_words = int(2 * pacing["scene_seconds_max"] * words_per_second(cfg))

    def spoken_words(spec: list) -> int:
        """Số từ lời đọc mà spec mang theo, mỗi câu tính MỘT lần (câu trải nhiều cảnh
        liền nhau được ghi lặp ở các cảnh đó — xem assemble.voice_groups)."""
        n, prev = 0, None
        for s in spec:
            v = " ".join(str(s.get("voice") or "").split())
            if v and v != prev:
                n += len(v.split())
            prev = v
        return n

    description, best, best_problems = base_description, [], None
    for attempt in range(3):
        try:
            spec = as_spec(extract_json(_run_single_task(
                role="Đạo diễn đồ họa dữ liệu",
                goal="Dịch kịch bản thành cảnh đồ họa, số liệu tuyệt đối trung thực",
                description=description, expected_output=expected)))
        except ValueError:
            spec = []
        fill_series_from_data(spec, data_series, world, scatter)
        # Đơn điệu chỉ tính trên các template SỐ LIỆU: kịch bản ít con số thì
        # nhiều statement là đúng đắn, không được ép vẽ biểu đồ (sẽ sinh bịa số).
        counts = collections.Counter(s.get("template") for s in spec)
        data_counts = {k: v for k, v in counts.items() if k not in ("statement", "intro")}
        share = max(data_counts.values(), default=0) / max(len(spec), 1)
        problems = []
        if not spec:
            problems.append("không đọc được danh sách cảnh — phải trả về đúng một JSON array")
        fakes = fabricated(spec)
        if fakes:
            problems.append(f"BỊA SỐ LIỆU: các số {fakes[:8]} không có trong kịch bản lẫn dữ liệu"
                            " nguồn. Cảnh không có số thật thì dùng 'statement'")
        if len(spec) >= 6 and share > 0.45:
            problems.append(f"đơn điệu: {dict(counts)} — hai con số cùng đơn vị ở hai cảnh liền"
                            " nhau thì gộp thành MỘT cảnh 'versus' (voice nối hai câu); số qua"
                            " các năm thì 'line_chart'; từ 3 hạng mục thì 'bar_chart'")
        # Spec phải mang ĐỦ lời đọc. (Trước đây kiểm bằng tổng "seconds" đã kẹp 2-4s mỗi
        # cảnh: gộp hai câu vào một cảnh 'versus' làm tổng tụt xuống và bị trả lại, nên
        # model né 'versus', toàn tách thành 'big_number'.)
        covered = spoken_words(spec)
        if spec and covered < 0.9 * total_words:
            problems.append(f"spec chỉ mang {covered}/{total_words} từ lời đọc — KHÔNG được bỏ câu"
                            " nào của kịch bản; mỗi câu phải nằm nguyên văn trong 'voice' của một cảnh")
        elif covered > 1.15 * total_words:
            problems.append(f"lời đọc bị chép lặp ({covered} từ so với {total_words} từ của kịch"
                            " bản) — mỗi câu chỉ thuộc một cảnh, hoặc các cảnh LIỀN NHAU")
        slow = static_scenes(spec, max_words)
        if slow:
            problems.append("cảnh đứng yên quá lâu: " + "; ".join(slow) + " — tách thành 2-3 cảnh"
                            " LIỀN NHAU (mỗi cảnh một ý của câu, hoặc thêm 'statement' tóm ý),"
                            " các cảnh đó ghi CÙNG 'voice'")
        spec = short_race_to_line(absorb_statements(make_room_for_rich(visual_first(spec)), words_per_second(cfg)),
                                  words_per_second(cfg))
        short = short_rich_scenes(spec, words_per_second(cfg))
        if short:
            problems.append("cảnh nhiều chi tiết quá ngắn: " + "; ".join(short))
        if best_problems is None or len(problems) <= len(best_problems):
            best, best_problems = spec, problems
        if not problems:
            return spec
        log.warning("Spec bị trả lại (lần %d): %s", attempt + 1, "; ".join(problems))
        if log_problems:
            try:
                log_problems(problems, "spec")
            except Exception as exc:
                log.warning("Không ghi được lỗi spec vào bộ nhớ học: %s", exc)
        description = base_description + "\n\nBẢN TRƯỚC BỊ TRẢ LẠI vì: " + "; ".join(problems)
    spec = best
    # Hết lượt mà vẫn bịa số -> cảnh đó thành cảnh chữ, GIỮ NGUYÊN lời đọc. (Trước đây
    # cắt bỏ cả cảnh: an toàn về số liệu nhưng video mất luôn câu lời của cảnh đó.)
    fakes = set(str(f) for f in fabricated(spec))
    for sc in spec:
        p = sc.get("params", {})
        if any(str(v) in fakes for v in spec_values(p)):
            text = str(p.get("title") or sc.get("voice") or "")
            log.warning("Cảnh '%s' còn số không rõ nguồn sau 3 lần — đổi thành cảnh chữ", text[:40])
            sc["template"] = "statement"
            sc["params"] = {"text": " ".join(text.split()[:14]), "source": p.get("source", "")}
    return spec


# ---------------------------------------------------------------- Kiểm chứng
# Loại lỗi CÂU mà agent Kiểm chứng được phép báo (và chỉ những loại này mới chặn kịch bản).
# Không có "không có trong nguồn": con số lạ đã có cổng code (unsourced_numbers) lo, còn câu giải
# thích ý nghĩa thì đúng là không có trong bảng số — cho model báo loại đó là nó chặn oan cả bài.
SENTENCE_KINDS = {
    "sai_so": "con số, năm hoặc thứ hạng gán SAI (nguồn ghi khác)",
    "sai_so_sanh": "so sánh/xếp hạng (bằng, ngang, hơn, kém, vượt, gấp) TRÁI với số trong nguồn",
    "sai_xu_huong": "mô tả xu hướng (tăng/giảm, liên tục, đều đặn, đỉnh) TRÁI với dãy số trong nguồn",
    # 19/11: model tự thêm bối cảnh ("Đó là giai đoạn khởi đầu của các tập đoàn công nghiệp lớn",
    # kịch bản #23) — chỉ loại câu khẳng định nguyên nhân/sự kiện cụ thể, KHÔNG phải câu diễn giải
    "nguyen_nhan_ngoai_nguon": "câu khẳng định NGUYÊN NHÂN, sự kiện lịch sử hoặc bối cảnh cụ thể mà"
                               " nguồn KHÔNG nói tới",
}


def _is_true(v) -> bool:
    return v is True or str(v).strip().lower() == "true"


def _as_scene_no(v, n: int):
    try:
        k = int(v)
    except (TypeError, ValueError):
        return None
    return k if 1 <= k <= n else None


def sentence_issues(raw, scenes: list) -> list:
    """Ép khuôn danh sách lỗi câu model trả về: đúng loại, đúng số cảnh, có ghi chú. Model dự phòng
    hay trả sai khuôn — cái gì không đúng dạng thì bỏ, không để nó chặn kịch bản."""
    out = []
    for it in raw if isinstance(raw, list) else []:
        if not isinstance(it, dict):
            continue
        k = _as_scene_no(it.get("scene"), len(scenes))
        kind = str(it.get("kind") or "").strip()
        if k is None or kind not in SENTENCE_KINDS or not str(it.get("note") or "").strip():
            continue
        if any(o["scene"] == k for o in out):
            continue
        out.append({"scene": k, "kind": kind, "voice": str(scenes[k - 1].get("voice") or ""),
                    "note": str(it["note"])[:300], "evidence": str(it.get("evidence") or "")[:300]})
    return out


def confirm_issues(issues: list, source_text: str) -> list:
    """Lượt hỏi THỨ HAI, độc lập: chỉ giữ lỗi câu được xác nhận lại. Model nhỏ làm giám khảo hay
    báo nhầm (bài học 11/2026) — một nhận xét tự do không đủ quyền chặn kịch bản. Lượt hỏi lỗi thì
    không chặn (giữ đúng nguyên tắc đó); cổng code (claims, unsourced_numbers) vẫn đứng sau."""
    listing = "\n".join(f"- Cảnh {it['scene']}: \"{it['voice']}\" — bị nghi: {it['note']}"
                        for it in issues)
    try:
        out = _run_single_task(
            role="Người kiểm chứng thứ hai",
            goal="Chỉ xác nhận lỗi có thật, không bắt bẻ câu đúng",
            description=f"""Người kiểm chứng thứ nhất nghi các câu sau SAI so với nguồn. Đọc kỹ nguồn
rồi TỰ kết luận cho từng câu, đừng tin người thứ nhất:
{listing}

Nguồn:
---
{source_text[:6000]}
---

Câu chỉ SAI khi nguồn có số liệu/thông tin TRÁI với câu (số khác, so sánh ngược, xu hướng ngược),
hoặc câu khẳng định một NGUYÊN NHÂN / sự kiện lịch sử cụ thể mà nguồn hoàn toàn không nhắc tới.
Câu nói gọn, làm tròn hợp lý, hoặc diễn giải ý nghĩa mà không trái nguồn thì KHÔNG sai.""",
            expected_output='JSON object: {"results": [{"scene": <số cảnh>, "wrong": true/false, "why": "..."}]}')
        res = extract_json(out)
    except Exception as exc:
        log.warning("Lượt xác nhận lỗi câu lỗi (%s) — không chặn kịch bản vì lỗi câu", exc)
        return []
    rows = res.get("results") if isinstance(res, dict) else res
    wrong = {_as_scene_no(r.get("scene"), 10_000) for r in rows or []
             if isinstance(r, dict) and _is_true(r.get("wrong"))}
    return [it for it in issues if it["scene"] in wrong]


def fact_check(script: dict, idea: dict, source_text: str, cfg: dict) -> dict:
    """Đối chiếu kịch bản với bài nguồn. Trả về {"verdicts": [...], "sentence_issues": [...], "pass"}.

    Hai việc trong một lần gọi: (1) từng "claim" Biên kịch khai; (2) TỪNG CÂU lời đọc — trước đây
    chỉ có (1) nên câu hook so sánh sai của kịch bản #46 (19/11/2026) lọt qua vì không nằm trong
    danh sách claim. Lỗi câu phải được lượt hỏi thứ hai xác nhận mới tính (confirm_issues).
    "pass" do CODE tính: mọi claim ok và không còn lỗi câu nào được xác nhận.

    Giới hạn: mới đối chiếu với 1 nguồn gốc (bài báo/bảng số đã lấy về); số liệu World Bank có
    thêm nguồn thứ hai ở src/second_source.py.
    """
    claims_list = script.get("claims", [])
    scenes = [s for s in script.get("scenes") or [] if isinstance(s, dict)]
    numbered = "\n".join(f"{i}. {s.get('voice', '')}" for i, s in enumerate(scenes, 1))
    kinds = "\n".join(f"  {k}: {v}" for k, v in SENTENCE_KINDS.items())
    out = _run_single_task(
        role="Người kiểm chứng thông tin",
        goal="Không để lọt số liệu sai, so sánh sai hoặc điều không có trong nguồn",
        description=f"""Kịch bản có các khẳng định sau:
{json.dumps(claims_list, ensure_ascii=False, indent=2)}

TOÀN BỘ LỜI ĐỌC (đánh số theo cảnh):
{numbered}

Toàn văn bài nguồn ({idea['source_url']}):
---
{source_text[:6000]}
---

Việc 1 — với TỪNG khẳng định ở trên: nguồn có thật sự nói vậy không? Số liệu có khớp không?
Khẳng định nào không tìm thấy trong nguồn thì ok=false.
Việc 2 — đọc TỪNG câu lời đọc, chỉ báo câu nói điều TRÁI với nguồn, thuộc một trong các loại:
{kinds}
Đặc biệt soát câu so hai mốc thời gian ("A năm X mới bằng B năm Y"): hai giá trị phải gần bằng nhau.
KHÔNG báo: câu dẫn chuyện, câu hỏi gợi tò mò, câu giải thích ý nghĩa không trái nguồn, câu đúng
nhưng nói gọn/làm tròn. Không có câu sai thì "sentence_issues" là mảng rỗng.""",
        expected_output="""JSON object:
{"verdicts": [{"claim": "...", "ok": true/false, "note": "<giải thích ngắn>"}],
 "sentence_issues": [{"scene": <số cảnh>, "kind": "sai_so|sai_so_sanh|sai_xu_huong|nguyen_nhan_ngoai_nguon",
                      "evidence": "<đoạn nguồn chứng minh câu sai>", "note": "<sai chỗ nào>"}]}""",
    )
    try:
        fc = extract_json(out)
    except ValueError:
        fc = None
    if not isinstance(fc, dict):                # model trả sai khuôn = CHƯA kiểm chứng được
        return {"pass": False, "verdicts": [], "sentence_issues": [],
                "note": "Agent Kiểm chứng trả lời sai khuôn"}
    if not isinstance(fc.get("verdicts"), list):
        fc["verdicts"] = []
    fc["verdicts"] = [v for v in fc["verdicts"] if isinstance(v, dict)]
    issues = sentence_issues(fc.get("sentence_issues"), scenes)
    if issues:
        found = len(issues)
        issues = confirm_issues(issues, source_text)
        log.info("Kiểm chứng câu: model báo %d câu sai, lượt hai xác nhận %d", found, len(issues))
    fc["sentence_issues"] = issues
    # Có khai claim mà không nhận được verdict nào = chưa kiểm chứng được (không coi là đạt)
    claims_ok = (all(_is_true(v.get("ok")) for v in fc["verdicts"])
                 and (bool(fc["verdicts"]) or not claims_list))
    fc["pass"] = claims_ok and not issues
    return fc


# ------------------------------------------------------------------ Đăng bài
def translate_for_review(lines: list, title: str = "", description: str = "", run=None) -> str:
    """Kênh không phải tiếng Việt: dịch lời đọc + tiêu đề sang tiếng Việt để Du duyệt (Du đọc tiếng Việt
    nhanh nhất). Chỉ để HIỂU nội dung — số liệu đã được code đối chiếu với nguồn. Lỗi -> "".
    run: thay _run_single_task (test)."""
    numbered = "\n".join(f"{k}. {t}" for k, t in enumerate(lines, 1))
    try:
        out = (run or _run_single_task)(
            role="Người dịch Hàn–Việt",
            goal="Dịch sát nghĩa, giữ nguyên mọi con số",
            description=f"""Dịch sang TIẾNG VIỆT, sát nghĩa (không thêm bớt, không bình luận), giữ NGUYÊN mọi con số
đúng như bản gốc (kể cả dấu chấm/phẩy). Giữ số thứ tự dòng.

TIÊU ĐỀ: {title}
MÔ TẢ: {description}

LỜI ĐỌC:
{numbered}""",
            expected_output="Văn bản thường: dòng 'Tiêu đề: …', dòng 'Mô tả: …', rồi từng dòng lời đọc đánh số như bản gốc")
    except Exception as exc:
        log.warning("Không dịch được kịch bản để duyệt: %s", exc)
        return ""
    return str(out or "").strip()


def write_metadata(idea: dict, scenes: list, hooks: list, cfg: dict,
                   feedback: str = None) -> dict:
    """Agent Đăng bài: đề xuất tiêu đề, mô tả, hashtag, thẻ cho video đã dựng.

    Chỉ là ĐỀ XUẤT thô — src/publish/metadata.py sẽ ép giới hạn YouTube, soát số
    trong tiêu đề và tự gắn nguồn + dòng khai báo AI (LLM không cần viết các phần đó).
    """
    from .analysis.formula import load_formula
    from .story import safe_patterns
    from . import lang
    f = load_formula() or {}
    voice = " ".join(str(s.get("voice", "")) for s in scenes)
    lang_name = lang.locale()["name"]
    hashtag_hint = lang.pick(vi='không dấu, vd "#khihau"', ko='chữ Hàn, vd "#출산율"')
    tag_hint = lang.pick(vi='có dấu, vd "biến đổi khí hậu"', ko='vd "합계출산율", "한국 일본 비교"')
    description = f"""Viết thông tin đăng bài cho một video ngắn dọc (YouTube Shorts + TikTok)
của kênh "{cfg['channel']['name']}" — {cfg['channel']['description']}

TOÀN BỘ LỜI ĐỌC của video (đã kiểm chứng):
{voice}

Các câu mở đầu đã viết: {'; '.join(hooks or [])}
Khuôn tiêu đề hay thắng ở kênh cùng mảng (tham khảo, không bắt buộc; đã bỏ khuôn câu view):
{'; '.join(safe_patterns(f.get('title_patterns', [])))}

Luật chính sách (ƯU TIÊN CAO HƠN khuôn tiêu đề): {cfg['policy_rules']}

Yêu cầu:
- "title": {lang_name}, <= 70 ký tự, gây tò mò nhưng TRUNG THỰC với nội dung.
  Không viết hoa cả câu, không doạ dẫm. Nếu dùng con số thì phải là con số có
  NGUYÊN VĂN trong lời đọc ở trên, viết bằng chữ số. Không tự thêm hashtag vào title.
  Số liệu là TỶ LỆ hoặc BÌNH QUÂN (ý tưởng: "{idea.get('title', '')}") thì title PHẢI giữ
  đơn vị đó ("% GDP", "trên 100 dân", "bình quân đầu người", "tỷ lệ"): "FDI Việt Nam gấp 5 lần
  Hàn Quốc" khi số là FDI tính theo % GDP là SAI NGHĨA (người xem hiểu thành lượng vốn).
- "description": 1-2 câu {lang_name} tóm tắt video nói gì, có 1 con số đắt nhất.
  KHÔNG ghi nguồn, KHÔNG ghi hashtag (hệ thống tự thêm).
- "hashtags": 3 hashtag chủ đề, viết liền ({hashtag_hint}).
- "tags": 8-12 từ khoá tìm kiếm {lang_name} ({tag_hint})."""
    try:
        from .yt_insights import metadata_block    # từ khoá người xem thật sự gõ (agent Hiểu YouTube)
        description += metadata_block()
        from .analysis.big_channels import metadata_block as big_titles   # tiêu đề đột biến của kênh lớn
        description += big_titles()
        from .yt_craft import metadata_block as craft_advice     # điều nhiều nguồn cùng nói (agent Học nghề)
        description += craft_advice()
    except Exception as exc:
        log.warning("Không đọc được từ khoá tìm kiếm / sổ tay kênh lớn đã học: %s", exc)
    if feedback:
        description += f"\n\nBẢN TRƯỚC BỊ TRẢ LẠI vì: {feedback}"
    out = _run_single_task(
        role="Biên tập viên đăng bài video ngắn",
        goal="Tiêu đề khiến người ta dừng lại xem mà không sai một con số nào",
        description=description,
        expected_output="""JSON object:
{"title": "...", "description": "...", "hashtags": ["#...", "#...", "#..."], "tags": ["...", "..."]}""",
    )
    return extract_json(out)
