"""Hàm dùng chung: chuẩn hóa tiêu đề, đo độ giống nhau, tách JSON từ câu trả lời LLM."""
import json
import re
import unicodedata

_STOPWORDS = {
    "the", "a", "an", "of", "in", "on", "for", "to", "and", "or", "is", "are",
    "la", "va", "cua", "mot", "nhung", "duoc", "khong", "trong", "den", "voi",
}


def norm_title(title: str) -> str:
    """Bỏ dấu, viết thường, bỏ ký tự lạ — để so sánh trùng lặp."""
    # "đ" không tách dấu được bằng NFD -> trước 20/11 bị xoá hẳn ("biến đổi" thành hashtag "#bienoi...")
    s = unicodedata.normalize("NFD", title.lower().replace("đ", "d"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    # NFD tách chữ Hàn thành từng nét (jamo) — ghép lại rồi GIỮ chữ Hàn (kênh Hàn, 20/11/2026: trước đó
    # hashtag "#출산율" ra rỗng và tiêu đề tiếng Hàn không bao giờ bị coi là trùng)
    s = unicodedata.normalize("NFC", s)
    s = re.sub(r"[^a-z0-9가-힣\s]", " ", s)
    return " ".join(s.split())


_STOPWORDS_KO = {"대한", "위한", "있는", "없는", "하는", "되는", "그리고", "통해", "얼마나", "어떻게", "무엇"}
# trợ từ dính đuôi danh từ Hàn ("한국의", "일본과", "인구가") — dài trước, ngắn sau
_JOSA = ("으로", "에서", "에게", "보다", "까지", "부터", "의", "은", "는", "을", "를", "이", "가", "에", "와", "과", "로")
_HANGUL = re.compile(r"[가-힣]")


def _ko_stem(w: str) -> str:
    for j in _JOSA:
        if w.endswith(j) and len(w) - len(j) >= 2:
            return w[:-len(j)]
    return w


def title_tokens(title: str) -> set:
    """Từ khoá của tiêu đề. Chữ Hàn: GIỮ từ 2 âm tiết (한국, 일본, 인구, 수명...) và bỏ trợ từ dính đuôi — trước
    03/12/2026 luật "dài hơn 2 ký tự" xoá gần hết danh từ Hàn: hai tiêu đề giống hệt nhau có độ giống 0, chống trùng ý
    tưởng / chống chép tiêu đề kênh lớn / khớp video TikTok đều vô hiệu ở kênh Hàn."""
    out = set()
    for w in norm_title(title).split():
        if _HANGUL.search(w):
            w = _ko_stem(w)
            if len(w) >= 2 and w not in _STOPWORDS_KO:
                out.add(w)
        elif w not in _STOPWORDS and len(w) > 2:
            out.add(w)
    return out


def similarity(a: str, b: str) -> float:
    """Jaccard trên tập từ khóa: 0 = khác hẳn, 1 = trùng khít."""
    ta, tb = title_tokens(a), title_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def digit_set(text: str) -> set:
    """Tập 'chuỗi chữ số' trong văn bản: '8.030 hệ thống, 29,3 tuổi' -> {'8030','293'}.
    Dùng để bắt LLM bịa số: số trong spec phải có mặt trong kịch bản."""
    return {re.sub(r"[.,\s]", "", m) for m in re.findall(r"\d[\d.,]*", text)}


def digits_of(value) -> set:
    """Các dạng chữ số hợp lệ của một giá trị, kể cả khi kịch bản viết '5 triệu'
    còn spec viết 5000000 (thử chia 1 nghìn/triệu/tỷ)."""
    out = set()
    try:
        v = float(value)
    except (TypeError, ValueError):
        return out
    from . import lang                    # kênh Hàn nói số theo bội 10.000 (만, 억, 조)
    for scaled in (v, *(v / d for d in lang.scale_divisors())):
        s = f"{scaled:.10g}"
        if "e" not in s:
            out.add(re.sub(r"[.,\s-]", "", s))
    return out


def number_values(text: str) -> set:
    """Mọi giá trị số có thể đọc ra từ văn bản, thử CẢ hai cách viết: kiểu Việt
    ("2.462" = 2462, "4,90" = 4,9) và kiểu Anh ("2,462" = 2462, "4.90" = 4,9).
    So theo GIÁ TRỊ thì "4,9" khớp "4,90"; so chuỗi chữ số ("49" với "490") thì không."""
    out = set()
    for tok in re.findall(r"\d[\d.,]*\d|\d", str(text)):
        # Dấu NHÓM NGHÌN chỉ hợp lệ khi theo sau là ĐÚNG 3 chữ số (03/12/2026): trước đây "1.3" cũng được đọc kiểu Việt
        # thành 13 và "1,3" đọc kiểu Anh thành 13 -> "130억" khớp "1.3 billion", "13 tỷ" khớp "1,3 tỷ" (sai 10 lần
        # mà cổng bậc đơn vị cho qua).
        if _groups_ok(tok, "."):
            try:
                out.add(float(tok.replace(".", "").replace(",", ".")))      # kiểu Việt: 2.462 / 4,9
            except ValueError:
                pass
        if _groups_ok(tok, ","):
            try:
                out.add(float(tok.replace(",", "")))                        # kiểu Anh / Hàn: 2,462 / 4.9
            except ValueError:
                pass
    return out


def _groups_ok(tok: str, sep: str) -> bool:
    """`sep` dùng làm dấu nhóm nghìn trong `tok` có hợp lệ không: mọi nhóm sau dấu đều đúng 3 chữ số (phần thập phân —
    sau dấu còn lại — không tính). Không có `sep` thì luôn hợp lệ."""
    if sep not in tok:
        return True
    dec = "," if sep == "." else "."
    if tok.count(dec) > 1:
        return False
    whole, _, frac = tok.partition(dec)
    if sep in frac:                       # "1,234.5" đọc kiểu Việt: dấu nghìn nằm SAU dấu thập phân -> không hợp lệ
        return False
    return all(len(g) == 3 for g in whole.split(sep)[1:])


def spec_values(params: dict) -> list:
    """Mọi con số SỐ LIỆU mà một cảnh hiển thị (không tính trục năm xs, số thứ tự n).
    Dùng chung cho cổng chống bịa số (crew) và Kiểm định (qc) — thêm template mới có
    trường số mới thì chỉ sửa ở đây."""
    if not isinstance(params, dict):
        return []
    vals = [params.get("value")]
    vals += [i.get("value") for i in params.get("items") or [] if isinstance(i, dict)]
    for i in params.get("items") or []:                      # bar_race (chuỗi năm) | scatter (x, y)
        if isinstance(i, dict):
            vals += list(i.get("values") or [])
            if "x" in i and "y" in i:
                vals += [i.get("x"), i.get("y")]
    vals += [params[side].get("value") for side in ("left", "right")
             if isinstance(params.get(side), dict)]
    vals += list(params.get("ys") or [])
    for s in params.get("series") or []:
        if isinstance(s, dict):
            vals += list(s.get("ys") or [])
    return [v for v in vals if v is not None]


def extract_json(text: str):
    """LLM hay trả JSON kèm chữ thừa/markdown — hàm này móc khối JSON đầu tiên ra."""
    text = re.sub(r"```(?:json)?", "", text).strip("` \n")
    # Lấy khối JSON xuất hiện TRƯỚC trong văn bản (không ưu tiên [ hơn {,
    # kẻo object chứa mảng con sẽ bị móc nhầm mảng con ra)
    starts = [(text.find(o), o, c) for o, c in [("[", "]"), ("{", "}")] if text.find(o) != -1]
    for start, opener, closer in sorted(starts):
        depth = 0
        for i in range(start, len(text)):
            if text[i] == opener:
                depth += 1
            elif text[i] == closer:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : i + 1])
                    except json.JSONDecodeError:
                        break
    raise ValueError(f"Không tìm thấy JSON hợp lệ trong: {text[:200]}...")
