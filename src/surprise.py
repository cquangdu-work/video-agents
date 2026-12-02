"""ĐỘ BẤT NGỜ của thứ hạng nước người xem (03/12/2026, đề xuất sau bản phân tích YouTube Studio, Du duyệt).

Vì sao: đo thật kênh Hàn tới 03/12 (engagedViews/views, YouTube Analytics): video kể điều người Hàn ĐÃ BIẾT (출산율 214위,
재생에너지 OECD 꼴찌, 고령화, 출생아 월간) giữ trung bình ~22% lượt xem qua giây đầu; video có thứ hạng NGƯỢC cảm nhận
(산림 23위 "예상보다 훨씬 푸른", 중위연령 19위, 기대수명 싱가포르 추월, GDP 아시아 4위) giữ ~47%. Vị trí con số trong
video như nhau (đều mở bằng thứ hạng) — khác nhau ở chỗ người xem có bất ngờ không. Mới 9 video nên đây là GIẢ
THUYẾT: chỉ cộng/trừ điểm nhẹ và để bộ tự học (learning.features "bat_ngo") tự kiểm qua từng tuần.

Cách làm (một lượt model rẻ cho CẢ LÔ ý tưởng mỗi lần chạy Biên tập):
  - code đọc thứ hạng thật của nước người xem trong tóm tắt bảng số (datatable.home_rank);
  - model đóng vai người xem bình thường: đoán nước mình đứng khoảng thứ mấy (KHÔNG tra cứu) + đây có phải điều báo
    chí / TV nhắc mãi với đúng kết luận đó không ("quen");
  - CODE tính độ vênh = |đoán − thật| / số nước và xếp mức: cao / vua / thap ("quen" -> thap).
Model nhỏ hay phán nhầm (CLAUDE.md) nên nó chỉ cho một con số đoán, code tính phần còn lại; không bao giờ chặn ý tưởng,
và con số đoán KHÔNG đi vào lời đọc (gợi ý cho Biên kịch chỉ nói hướng "cao hơn / thấp hơn người xem nghĩ").
"""
import logging

from . import lang
from .sources.datatable import HOME, home_rank, indicator_name

log = logging.getLogger(__name__)

HIGH, LOW = 0.25, 0.10       # độ vênh (phần của số nước): ≥ 25% là bất ngờ, < 10% là đúng như người ta nghĩ
POINTS = {"cao": 3.0, "vua": 0.0, "thap": -2.0}   # điểm Biên tập (thang ~15-27; số vừa công bố +10, chủ đề tuần +4)


def level(gap: float, quen: bool) -> str:
    if quen or gap < LOW:
        return "thap"
    return "cao" if gap >= HIGH else "vua"


def _parse(answer) -> dict:
    """{id: (đoán, quen)} từ câu trả lời model — chịu được mảng, object bọc mảng, object id -> giá trị."""
    from .utils import extract_json
    try:
        data = extract_json(answer) if isinstance(answer, str) else answer
    except ValueError:
        return {}
    if isinstance(data, dict):
        inner = next((v for v in data.values() if isinstance(v, list)), None)
        data = inner if inner is not None else [dict(v, id=k) if isinstance(v, dict) else {"id": k, "guess": v}
                                                for k, v in data.items()]
    out = {}
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            out[str(item.get("id")).strip()] = (int(round(float(item.get("guess")))), bool(item.get("quen")))
        except (TypeError, ValueError):
            continue
    return out


def estimate(ideas: list, run=None) -> dict:
    """{id ý tưởng: {"rank", "total", "guess", "quen", "gap", "level"}} cho các ý tưởng có hạng thế giới của nước
    người xem. Lỗi model / không ý tưởng nào có hạng -> {} (dây chuyền chạy như chưa có tính năng này)."""
    items = []
    for idea in ideas:
        rk = home_rank(idea.get("summary"))
        name = indicator_name(idea.get("summary"))
        if rk and name:
            items.append((idea, rk, name))
    if not items:
        return {}
    home = HOME[lang.code()]
    viewer = lang.pick(vi="người Việt", ko="người Hàn")
    listing = "\n".join(f"- [{idea['id']}] {name} — xếp hạng trong {n} nước (hạng 1 = cao nhất)"
                        for idea, (_, n), name in items)
    if run is None:
        from .crew import _run_single_task
        run = lambda description, expected: _run_single_task(
            role=f"Một {viewer} bình thường xem YouTube", goal="Đoán theo cảm nhận, không tra cứu",
            description=description, expected_output=expected)
    description = f"""Bạn là một {viewer} bình thường đang lướt video ngắn — KHÔNG phải chuyên gia, KHÔNG tra cứu.
Với mỗi chỉ số dưới đây, đoán theo CẢM NHẬN PHỔ BIẾN của {viewer} (kể cả khi cảm nhận đó sai): {home} đứng khoảng
thứ mấy? Đồng thời cho biết đây có phải điều báo chí / TV ở {home} nhắc đi nhắc lại với đúng kết luận về thứ hạng
đó không ("quen": true/false).

{listing}"""
    expected = '[{"id": <id>, "guess": <hạng đoán, số nguyên>, "quen": true|false}]'
    try:
        guesses = _parse(run(description, expected))
    except Exception as exc:                 # quá tải, hết hạn mức... -> như chưa có tính năng
        log.warning("Độ bất ngờ: không gọi được model (%s) — bỏ qua", exc)
        return {}
    out = {}
    for idea, (rank, total), _ in items:
        got = guesses.get(str(idea["id"]))
        if not got:
            continue
        guess, quen = got
        guess = max(1, min(total, guess))
        gap = abs(guess - rank) / total
        out[idea["id"]] = {"rank": rank, "total": total, "guess": guess, "quen": quen,
                           "gap": round(gap, 3), "level": level(gap, quen)}
    log.info("Độ bất ngờ: %s", ", ".join(f"#{k} {v['level']} (thật {v['rank']}/{v['total']}, đoán {v['guess']}"
                                          f"{', quen' if v['quen'] else ''})" for k, v in out.items()) or "không có")
    return out


def of_scores(scores) -> dict:
    """Mục "surprise" Biên tập đã lưu trong ideas.scores ({} nếu không có)."""
    s = scores.get("surprise") if isinstance(scores, dict) else None
    return s if isinstance(s, dict) and s.get("level") in POINTS else {}


def points(entry) -> float:
    return POINTS.get((entry or {}).get("level"), 0.0)


def hint(entry) -> str:
    """Một dòng thêm vào "Góc" cho Biên kịch. Chỉ nói HƯỚNG vênh — con số đoán không có trong nguồn, đọc ra là bịa."""
    entry = entry or {}
    home = HOME[lang.code()]
    if entry.get("level") == "cao":
        higher = entry["guess"] > entry["rank"]       # người xem tưởng hạng kém hơn thật -> thật ra cao hơn họ nghĩ
        way = "CAO hơn" if higher else "THẤP hơn"
        ex = (lang.pick(vi="“cao hơn bạn nghĩ”", ko="“예상보다 높은”") if higher
              else lang.pick(vi="“thấp hơn bạn nghĩ”", ko="“예상보다 낮은”"))
        return (f" ĐỘ VÊNH VỚI CẢM NHẬN: hạng thật của {home} ({entry['rank']}/{entry['total']}) {way} nhiều so với điều"
                f" người xem thường nghĩ — dựng hook trên độ vênh này (kiểu {ex}); KHÔNG nêu con số người xem đoán.")
    if entry.get("level") == "thap":
        return (f" ĐIỀU NGƯỜI XEM ĐÃ BIẾT: thứ hạng này đúng như {home} vẫn nghe trên báo — đừng mở bằng kết luận quen"
                " thuộc đó; tìm góc mới trong Điểm nhấn (so với nước láng giềng, tốc độ thay đổi, khoảng cách, nơi dẫn"
                " đầu).")
    return ""
