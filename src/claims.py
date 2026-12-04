"""Soát bằng CODE các câu SO SÁNH trong lời đọc, đối chiếu với bảng số của ý tưởng
(World Bank, Our World in Data, KOSIS — các dòng "<Tên> theo năm: ..." trong tóm tắt).

Vì sao có file này (ca thật 19/11/2026, kịch bản #46): câu mở đầu
    "Hàn Quốc năm 2025 mới đạt tỷ lệ phụ nữ đi làm mà Việt Nam đã có từ năm 1990."
là SAI (Hàn Quốc 2025: 56,8%; Việt Nam 1990: 74,7%) mà vẫn "Kiểm chứng ĐẠT":
- cổng chống bịa số (crew.unsourced_numbers) chỉ hỏi "con số có trong nguồn không" — 2025 và
  1990 đều có;
- agent Kiểm chứng (LLM) chỉ soát các "claims" do chính Biên kịch khai, câu hook không nằm trong đó.
Mà "X năm A mới bằng Y năm B" lại là kiểu hook mạnh nhất kênh khuyến khích (crew.HOOK_GUIDE) —
nên cần một cổng riêng, bằng code, không nhờ model nhỏ phán.

Ba dạng câu được soát, CHỈ khi câu nhắc đúng hai đối tượng có trong bảng (nước, "Thế giới"...)
và từ so sánh nằm GIỮA hai tên, không bị ngắt bởi dấu phẩy/"còn"/"trong khi" (tránh báo nhầm câu
ghép kiểu "Việt Nam gần bằng 75%, còn Hàn Quốc năm 2025 là 56,8%"):
- MỐC THỜI GIAN: "A năm Y1 (hoặc "hôm nay" = năm mới nhất) mới bằng/đạt/ngang B năm Y2" -> hai giá
  trị phải lệch nhau không quá 5%
  (cùng ngưỡng với worldbank.catch_up_year), hoặc tóm tắt có sẵn dòng "A năm Y1 (...) tương đương
  B năm Y2". Bảng không có năm đó để kiểm cũng tính là lỗi: model chỉ được dùng mốc đã tính sẵn.
- HƠN/KÉM trong MỘT năm: "năm Y, A cao hơn B" -> so giá trị năm Y (bảng không có năm đó thì bỏ qua).
- GẤP N LẦN: "A gấp N lần B" mà số liệu nói ngược lại (B mới là bên gấp N lần A).
Câu phủ định ("chưa bằng", "không bằng") và câu nói về mức TĂNG/GIẢM ("tăng nhiều hơn") không soát.
"""
import re

from . import lang
from .sources.datatable import parse_series, parse_vn_number, parse_world_table, vn_number

TOLERANCE = 0.05            # "ngang nhau" = lệch không quá 5% (như worldbank.catch_up_year)
RATIO_TOLERANCE = 0.03      # "gấp N lần": tỉ số thật lệch N quá 3% thì không phải N

YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
CATCH_UP = re.compile(r"\b(?:mới\s+(?:bằng|đạt|ngang|chạm|tới)|bằng|ngang|tương\s+đương|"
                      r"đã\s+(?:có|đạt)(?:\s+được)?\s+từ|chạm\s+(?:mức|mốc)|bắt\s+kịp|đuổi\s+kịp)\b",
                      re.I)
NEGATED = re.compile(r"\b(?:chưa|không|chẳng)\s+(?:hề\s+|thể\s+)?(?:bằng|đạt|tới|chạm|ngang|"
                     r"bắt\s+kịp|đuổi\s+kịp)\b", re.I)
MORE = re.compile(r"\b(?:cao\s+hơn|nhiều\s+hơn|lớn\s+hơn|vượt(?:\s+qua)?|bỏ\s+xa)\b", re.I)
LESS = re.compile(r"\b(?:thấp\s+hơn|ít\s+hơn|nhỏ\s+hơn|kém|thua)\b", re.I)
CHANGE = re.compile(r"\b(?:tăng|giảm|nhanh|chậm|tốc\s+độ)\b", re.I)
# "hôm nay" = năm mới nhất trong bảng. Ca thật #37 (19/11): "Việt Nam HÔM NAY mới bằng Hàn Quốc năm
# 1990 về đô thị hóa" (38,8% so với 74%) lọt bản đầu của cổng này vì câu không ghi năm cho Việt Nam.
NOW = re.compile(r"\b(?:hôm\s+nay|hiện\s+nay|ngày\s+nay|bây\s+giờ|hiện\s+tại|năm\s+nay|mới\s+nhất)\b",
                 re.I)
# dấu phẩy NGẮT CÂU, không phải dấu thập phân ("gấp 7,15 lần" không bị coi là hai vế)
SEPARATOR = re.compile(r"[,;:](?!\d)|\b(?:còn|trong\s+khi|nhưng|tuy\s+nhiên)\b", re.I)
TIMES = re.compile(r"gấp\s+(\d[\d.,]*)\s+lần", re.I)
SAME_LINE = re.compile(r"^\s*(.+?) năm ((?:19|20)\d{2}) \([^)]*\) tương đương (.+?) năm ((?:19|20)\d{2})",
                       re.M)


def data_table(summary: str) -> dict:
    """{nhãn: {năm: giá trị}} đọc từ tóm tắt: các dòng "theo năm" + bảng mọi nước (bản đồ thế giới)."""
    table = {s["label"]: dict(zip(s["xs"], s["ys"])) for s in parse_series(summary)}
    world = parse_world_table(summary)
    # bảng tô màu bằng giá trị DẪN XUẤT (% thay đổi so với cùng tháng năm trước — kosis.build_monthly_map) không phải
    # số gốc của vùng: so "서울은 부산보다 많다" trên đó là sai; số gốc từng tỉnh đã có ở dòng "시도별 수치(높은 순)"
    if world and not str(world.get("unit") or "").startswith("전년"):
        for it in world["items"]:
            table.setdefault(it["label"], {}).setdefault(world["year"], it["value"])
    return table


def _label_pattern(lab: str) -> str:
    """Tên riêng so KHỚP HOA THƯỜNG để "Ý" (nước Ý) không khớp chữ "ý" (ý nghĩa); riêng tên nhiều
    tiếng thì chữ cái đầu được viết thường ("mức của thế giới" khớp nhãn "Thế giới")."""
    head = f"(?i:{re.escape(lab[0])})" if len(lab.split()) > 1 else re.escape(lab[0])
    return r"(?<!\w)" + head + re.escape(lab[1:]) + r"(?!\w)"


def _mentions(text: str, labels) -> list:
    """[(đầu, cuối, nhãn)] các đối tượng được nhắc, theo thứ tự trong câu; hai nhãn chồng nhau thì
    nhãn dài thắng ("Việt Nam" không bị đọc thành "Nam Phi")."""
    taken, out = [], []
    for lab in sorted(labels, key=len, reverse=True):
        for m in re.finditer(_label_pattern(lab), text):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            out.append((m.start(), m.end(), lab))
    return sorted(out)


def _assign_years(text: str, mentions: list, table: dict = None) -> dict:
    """{nhãn: năm}: mỗi đối tượng nhận năm ĐẦU TIÊN đứng sau tên nó (trước tên kế tiếp). Đối tượng
    không có năm phía sau nhận năm còn thừa — "Năm 2024, Việt Nam mới bằng Hàn Quốc năm 1991" — hoặc,
    nếu câu nói "hôm nay/hiện nay…", năm mới nhất của nó trong bảng."""
    years = [(m.start(), int(m.group())) for m in YEAR.finditer(text)]
    got = {}
    for k, (_, end, lab) in enumerate(mentions):
        nxt = mentions[k + 1][0] if k + 1 < len(mentions) else len(text)
        if lab in got:
            continue
        y = next((y for pos, y in years if end <= pos < nxt), None)
        if y is not None:
            got[lab] = y
    labels = list(dict.fromkeys(lab for _, _, lab in mentions))
    left = [y for _, y in years if y not in got.values()]
    missing = [lab for lab in labels if lab not in got]
    if len(missing) == 1 and len(set(left)) == 1:
        got[missing[0]] = left[0]
    elif len(missing) == 1 and not left and NOW.search(text) and (table or {}).get(missing[0]):
        got[missing[0]] = max(table[missing[0]])
    return got


def _short(text: str, n: int = 70) -> str:
    return text if len(text) <= n else text[:n - 1] + "…"


def _check_catch_up(text, between, labels, years, table, known_pairs) -> str:
    if not CATCH_UP.search(between) or NEGATED.search(text):
        return ""
    a, b = labels
    ya, yb = years.get(a), years.get(b)
    if ya is None or yb is None or ya == yb:
        return ""
    va, vb = table.get(a, {}).get(ya), table.get(b, {}).get(yb)
    if va is not None and vb is not None:
        if abs(va - vb) <= TOLERANCE * max(abs(va), abs(vb)):
            return ""
        return (f"câu “{_short(text)}” so sánh mốc thời gian SAI: {a} năm {ya} là {vn_number(va)},"
                f" {b} năm {yb} là {vn_number(vb)} — hai mức không ngang nhau")
    if (a, ya, b, yb) in known_pairs:
        return ""
    return (f"câu “{_short(text)}” so {a} năm {ya} với {b} năm {yb} nhưng bảng số không có căn cứ —"
            " chỉ dùng mốc “tương đương” đã tính sẵn trong tóm tắt, hoặc so cùng một năm")


def _check_direction(text, between, labels, table) -> str:
    a, b = labels[0], labels[1]
    years = sorted({int(m.group()) for m in YEAR.finditer(text)})
    if not years and NOW.search(text):              # "hiện nay A cao hơn B" = năm chung mới nhất
        common = set(table.get(a, {})) & set(table.get(b, {}))
        years = [max(common)] if common else []
    more, less = MORE.search(between), LESS.search(between)
    if len(years) != 1 or bool(more) == bool(less) or CHANGE.search(between):
        return ""
    y = years[0]
    va, vb = table.get(a, {}).get(y), table.get(b, {}).get(y)
    if va is None or vb is None or va == vb:
        return ""
    if (more and va < vb) or (less and va > vb):
        return (f"câu “{_short(text)}” nói {a} {'cao' if more else 'thấp'} hơn {b} năm {y} nhưng bảng"
                f" ghi {a} {vn_number(va)}, {b} {vn_number(vb)} — ngược chiều")
    return ""


def _check_times(text, between_start, between_end, labels, table, summary) -> str:
    m = TIMES.search(text, between_start, between_end)
    if not m:
        return ""
    a, b, num = labels[0], labels[1], m.group(1).rstrip(".,")
    inverted = f"{b} gấp {num} lần {a}" in summary and f"{a} gấp {num} lần {b}" not in summary
    years = sorted({int(y.group()) for y in YEAR.finditer(text)})
    if not inverted and len(years) == 1:
        va, vb = table.get(a, {}).get(years[0]), table.get(b, {}).get(years[0])
        try:
            claimed = parse_vn_number(num)
        except ValueError:
            claimed = 0
        if va and vb and claimed:
            close = lambda r: abs(r - claimed) <= RATIO_TOLERANCE * claimed
            inverted = close(vb / va) and not close(va / vb)
    if inverted:
        return f"câu “{_short(text)}” đảo chiều: số liệu là {b} gấp {num} lần {a}, không phải ngược lại"
    return ""


def comparison_problems(texts, summary: str) -> list:
    """Các câu so sánh SAI hoặc không kiểm được trong `texts` (danh sách câu) -> danh sách lý do.
    Tóm tắt không có bảng số (ý tưởng bài báo) thì không có gì để soát -> []."""
    if lang.code() == "ko":                       # kênh Hàn: mẫu riêng (src/claims_ko.py)
        from . import claims_ko
        return claims_ko.comparison_problems(texts, summary)
    summary = str(summary or "")
    table = data_table(summary)
    if not table:
        return []
    known = set()
    for m in SAME_LINE.finditer(summary):
        a, ya, b, yb = m.group(1).strip(), int(m.group(2)), m.group(3).strip(), int(m.group(4))
        known |= {(a, ya, b, yb), (b, yb, a, ya)}
    out = []
    for text in texts:
        text = " ".join(str(text or "").split())
        mentions = _mentions(text, table)
        labels = list(dict.fromkeys(lab for _, _, lab in mentions))
        if len(labels) != 2:
            continue
        first_a = mentions[0]
        first_b = next(m for m in mentions if m[2] == labels[1])
        between = text[first_a[1]:first_b[0]]
        if SEPARATOR.search(between):
            continue
        problem = (_check_catch_up(text, between, labels, _assign_years(text, mentions, table), table,
                                   known)
                   or _check_direction(text, between, labels, table)
                   or _check_times(text, first_a[1], first_b[0], labels, table, summary))
        if problem:
            out.append(problem)
    return out


# Câu nêu NGUYÊN NHÂN / BỐI CẢNH. Bảng số (World Bank, OWID, KOSIS) chỉ có con số, không có nguyên
# nhân -> câu kiểu này trong kịch bản từ bảng số là model tự thêm. Ca thật kịch bản #23 (video #6):
# "Sự mở cửa đã thu hút mạnh mẽ các dự án quốc tế lớn" — không có trong nguồn, và là chỗ người xem
# bỏ đi. Chỉ bắt những cụm gán nguyên nhân RÕ RÀNG (chính sách, cải cách, mở cửa...) cho khỏi chặn oan.
CAUSE = re.compile(r"\b(?:nhờ\s+(?:vào|có|chính\s+sách)|chính\s+sách|cải\s+cách|đổi\s+mới|mở\s+cửa|"
                   r"là\s+kết\s+quả\s+của|xuất\s+phát\s+từ|bởi\s+vì|nguyên\s+nhân|"
                   r"do\s+(?:chính\s+phủ|nhà\s+nước|chính\s+sách|tác\s+động|ảnh\s+hưởng))\b", re.I)


def cause_claims(texts, summary: str) -> list:
    """Câu khẳng định nguyên nhân/bối cảnh trong kịch bản từ BẢNG SỐ mà tóm tắt không nói -> lý do.
    Câu hỏi ("Vì sao…?") không khẳng định gì nên bỏ qua; ý tưởng bài báo (không có bảng) không soát
    ở đây — bài báo có thể nói nguyên nhân, agent Kiểm chứng đối chiếu."""
    if lang.code() == "ko":                       # kênh Hàn: mẫu riêng (src/claims_ko.py)
        from . import claims_ko
        return claims_ko.cause_claims(texts, summary)
    summary = str(summary or "")
    if not data_table(summary):
        return []
    out = []
    for text in texts:
        text = " ".join(str(text or "").split())
        if not text or text.endswith("?"):
            continue
        m = CAUSE.search(text)
        if m and m.group(0).lower() not in summary.lower():
            out.append(f"câu “{_short(text)}” nêu nguyên nhân/bối cảnh (“{m.group(0)}”) mà bảng số"
                       " không nói — bỏ, thay bằng điểm nhấn hoặc cách nói dễ hình dung có trong tóm tắt")
    return out


def script_cause_claims(script: dict, summary: str) -> list:
    return cause_claims([s.get("voice", "") for s in script.get("scenes") or [] if isinstance(s, dict)],
                        summary)


# "Liên tục tăng" mà dãy số có năm giảm. Ca thật 19/11: "Hàn Quốc liên tục tăng từ 1990 đến 2025" —
# bảng ghi 2005: 50,7 -> 2010: 49,8; kịch bản #46 gốc cũng có "quỹ đạo tăng trưởng liên tục". Agent
# Kiểm chứng (LLM) cho qua cả hai.
_UPDOWN = r"tăng|giảm|đi\s+lên|đi\s+xuống|leo\s+lên|leo|tụt|đi\s+lùi"
TREND = re.compile(rf"\b(?:(?:liên\s+tục|đều\s+đặn|không\s+ngừng)\s+(?P<a>{_UPDOWN})"
                   rf"|(?P<b>{_UPDOWN})(?:\s+\w+){{0,2}}?\s+(?:liên\s+tục|đều\s+đặn|không\s+ngừng)"
                   rf"|chưa\s+(?:bao\s+giờ|từng)\s+(?P<c>{_UPDOWN}))\b", re.I)
_UP_WORDS = ("tăng", "đi lên", "leo lên", "leo")


def trend_problems(texts, summary: str) -> list:
    """Câu nói một đối tượng tăng/giảm LIÊN TỤC mà dãy số của nó trong bảng có lúc đi ngược chiều.
    Câu có hai mốc năm thì chỉ xét đoạn giữa hai mốc đó."""
    if lang.code() == "ko":                       # kênh Hàn: mẫu riêng (src/claims_ko.py)
        from . import claims_ko
        return claims_ko.trend_problems(texts, summary)
    table = data_table(str(summary or ""))
    if not table:
        return []
    out = []
    for text in texts:
        text = " ".join(str(text or "").split())
        m = TREND.search(text)
        if not m:
            continue
        word = " ".join((m.group("a") or m.group("b") or m.group("c")).lower().split())
        up = (word in _UP_WORDS) != bool(m.group("c"))       # "chưa bao giờ giảm" = luôn tăng
        before = [x for x in _mentions(text, table) if x[0] < m.start()]
        mentions = before or _mentions(text, table)
        if not mentions:
            continue
        label = mentions[-1][2] if before else mentions[0][2]
        years = sorted(int(y) for y in YEAR.findall(text))
        pts = sorted(table[label].items())
        if len(years) >= 2:
            pts = [p for p in pts if years[0] <= p[0] <= years[-1]]
        bad = next(((a, b) for a, b in zip(pts, pts[1:]) if (b[1] < a[1] if up else b[1] > a[1])), None)
        if bad:
            (y0, v0), (y1, v1) = bad
            out.append(f"câu “{_short(text)}” nói {label} {'tăng' if up else 'giảm'} liên tục nhưng bảng ghi"
                       f" {y0}: {vn_number(v0)} → {y1}: {vn_number(v1)}")
    return out


def script_trend_problems(script: dict, summary: str) -> list:
    return trend_problems([s.get("voice", "") for s in script.get("scenes") or [] if isinstance(s, dict)],
                          summary)


# ----------------------- 4 lỗi đo trên kịch bản viết bằng model mạnh hơn (19/11/2026, #54-#56)
FUTURE = re.compile(r"\b(?:dự\s+kiến|dự\s+báo|sẽ)\b", re.I)
HISTORIC = re.compile(r"\b(?:nhất|kỷ\s+lục)\s+(?:trong\s+)?(?:lịch\s+sử|mọi\s+thời\s+đại)\b", re.I)
OVERTAKE = re.compile(r"\b(?:vượt(?:\s+qua|\s+mặt)?|soán\s+ngôi|qua\s+mặt|bắt\s+kịp)\b", re.I)


def wording_problems(texts, summary: str) -> list:
    """Lỗi câu chữ trái với bảng số, bắt bằng code:
    - "hơn Hàn Quốc 11,8%" khi bảng ghi 11,8 ĐIỂM PHẦN TRĂM (hiệu hai tỷ lệ — người xem hiểu sai);
    - "năm 2025 dự kiến đạt", "sẽ vươn lên" — số liệu ĐÃ GHI NHẬN, không phải dự báo;
    - "nhanh nhất lịch sử" — bảng chỉ có từ năm đầu của nó;
    - "A soán ngôi B năm Y" trong khi bảng cho thấy A đã vượt B từ trước năm Y."""
    if lang.code() == "ko":                       # kênh Hàn: mẫu riêng (src/claims_ko.py)
        from . import claims_ko
        return claims_ko.wording_problems(texts, summary)
    summary = str(summary or "")
    table = data_table(summary)
    if not table:
        return []
    years_all = sorted({y for s in table.values() for y in s})
    first_year, last_year = years_all[0], years_all[-1]
    recorded_only = _recorded_only_rule(summary)
    points = set(re.findall(r"(\d[\d.,]*)\s+điểm phần trăm", summary))
    out = []
    for text in texts:
        text = " ".join(str(text or "").split())
        if not text:
            continue
        for x in points:
            if re.search(re.escape(x) + r"\s*%", text) and not re.search(re.escape(x) + r"\s*%", summary):
                out.append(f"câu “{_short(text)}” ghi {x}% nhưng đây là hiệu hai tỷ lệ — phải nói"
                           f" “{x} điểm phần trăm”")
        years = [int(y) for y in YEAR.findall(text)]
        if FUTURE.search(text) and not text.endswith("?") and years and recorded_only(years) <= last_year:
            out.append(f"câu “{_short(text)}” nói như dự báo (“{FUTURE.search(text).group(0)}”) — số liệu"
                       f" đến năm {last_year} là số ĐÃ GHI NHẬN")
        if HISTORIC.search(text):
            out.append(f"câu “{_short(text)}” nói “{HISTORIC.search(text).group(0)}” — bảng chỉ có từ năm"
                       f" {first_year}: nói “từ năm {first_year}” hoặc “trong {last_year - first_year} năm qua”")
        out += _overtake_timing(text, table)
    return out


def _recorded_only_rule(summary: str):
    """Cổng "nói như dự báo": bình thường câu có "sẽ / dự kiến" mà nhắc BẤT KỲ năm nào đã có số là sai (min). Tóm tắt có
    mục dự báo của Liên Hợp Quốc (owid.projection_lines, 04/12/2026) thì câu nối năm thực đo với năm dự báo ("từ 32,4 tuổi
    năm 2023 sẽ lên 40,2 tuổi năm 2050") là đúng: chỉ sai khi MỌI năm trong câu đều là năm đã ghi nhận (max)."""
    from .sources.owid import parse_projection
    return max if parse_projection(summary) else min


FORECAST_WORDS = re.compile(r"\b(?:dự\s+báo|ước\s+tính|dự\s+kiến|sẽ|liên\s+hợp\s+quốc|lhq)\b", re.I)
FORECAST_WORDS_KO = re.compile(r"(전망|추계|추정|예상|예측|것으로|될\s*것|유엔)")


def projection_problems(texts, summary: str) -> list:
    """SỐ DỰ BÁO NÓI NHƯ SỐ ĐÃ GHI NHẬN (04/12/2026): tóm tắt có mục "Dự báo của Liên Hợp Quốc" (owid.projection_lines)
    — câu nhắc một năm DỰ BÁO / ƯỚC TÍNH trong mục đó phải tự nói đó là ước tính / dự báo. "Năm 2050 Hàn Quốc 56,7 tuổi"
    nghe như số đã đo; "Liên Hợp Quốc dự báo năm 2050…" thì đúng."""
    from .sources.owid import parse_projection
    proj = parse_projection(summary)
    if not proj or not proj["years"]:
        return []
    words = FORECAST_WORDS_KO if lang.code() == "ko" else FORECAST_WORDS
    out = []
    for text in texts:
        text = " ".join(str(text or "").split())
        hit = sorted({int(y) for y in YEAR.findall(text)} & proj["years"])
        if hit and not words.search(text):
            out.append(f"số dự báo nói như số đã ghi nhận: câu “{_short(text)}” nhắc năm {hit[0]} (ước tính / dự báo của"
                       f" Liên Hợp Quốc, số thực đo chỉ đến năm {proj['observed']}) — phải nói rõ “dự báo” / “ước tính”")
    return out


_NUM_TOKEN = re.compile(r"\d[\d.,]*\d|\d")


def _spoken_numbers(text: str) -> list:
    """[(giá trị, số chữ số thập phân)] của các con số trong lời đọc, đọc theo kiểu số của KÊNH ("0,75" kênh Việt,
    "0.75" kênh Hàn) — cần số chữ số thập phân để biết người xem nghe số làm tròn tới đâu."""
    dec = lang.locale()["dec"]
    out = []
    for tok in _NUM_TOKEN.findall(str(text or "")):
        try:
            v = lang.parse(tok)
        except ValueError:
            continue
        out.append((v, len(tok.split(dec, 1)[1]) if dec in tok else 0))
    return out


def _says(numbers: list, value: float) -> bool:
    """Lời đọc có nói `value` (đúng hoặc làm tròn đúng) không. Số nguyên chỉ tính với giá trị từ 10 trở lên ("1" không
    phải cách đọc của 0,75)."""
    return any(abs(round(value, d) - x) < 1e-9 and (d > 0 or abs(value) >= 10) for x, d in numbers)


def stale_home_problems(texts, summary: str) -> list:
    """SỐ CŨ CỦA NƯỚC NGƯỜI XEM (04/12/2026): tóm tắt có dòng "Số mới hơn của cơ quan thống kê quốc gia"
    (src/sources/national.py) mà lời đọc vẫn nói số năm cũ của bảng chung và KHÔNG nói số mới. Ca thật kênh Hàn: "2024년 한국
    출산율 0.75명" khi KOSIS đã có 2025 = 0.799 — người xem đã đọc báo số mới thấy video cũ. Nói cả hai (số mới + số năm cũ
    để giải thích thứ hạng theo năm chung) thì được."""
    from .sources.national import parse_update
    upd = parse_update(summary)
    if not upd:
        return []
    numbers = _spoken_numbers(" ".join(str(t or "") for t in texts))
    if not _says(numbers, upd["old_value"]) or _says(numbers, upd["value"]):
        return []
    return [f"số cũ của nước người xem: lời đọc dùng {vn_number(upd['old_value'])} (năm {upd['old_year']}) trong khi đã"
            f" có số mới hơn {vn_number(upd['value'])} năm {upd['year']} ({upd['source']}) — nói số mới nhất; thứ hạng"
            f" và so sánh với nước khác giữ năm của bảng chung và nói rõ năm"]


def _overtake_timing(text: str, table: dict) -> list:
    """"A vượt/soán ngôi B năm Y" -> A phải ĐANG kém B ở mốc bảng liền trước Y (nếu không, A đã vượt từ trước)."""
    m = OVERTAKE.search(text)
    if not m:
        return []
    mentions = _mentions(text, table)
    before = [x for x in mentions if x[1] <= m.start()]
    after = [x for x in mentions if x[0] >= m.end()]
    if not before or not after or before[-1][2] == after[0][2]:
        return []
    if SEPARATOR.search(text[before[-1][1]:after[0][0]]):
        return []
    a, b = before[-1][2], after[0][2]
    after_years = [int(y.group()) for y in YEAR.finditer(text, m.end())]
    if not after_years:
        return []
    y = after_years[0]
    common = sorted(set(table.get(a, {})) & set(table.get(b, {})))
    if y not in common:
        return []
    prev = [p for p in common if p < y]
    if not prev or table[a][y] <= table[b][y]:
        return []
    p = prev[-1]
    if table[a][p] > table[b][p]:
        lost = [q for q in common if q < y and table[a][q] <= table[b][q]]
        since = f"giữa {lost[-1]} và {next(q for q in common if q > lost[-1])}" if lost else f"trước {common[0]}"
        return [f"câu “{_short(text)}” nói {a} vượt {b} năm {y} nhưng bảng cho thấy {a} đã vượt {b} {since}"
                f" (năm {p}: {vn_number(table[a][p])} so với {vn_number(table[b][p])})"]
    return []


# Hook "Vì sao…?" cho ý tưởng từ BẢNG SỐ: video không trả lời được (bảng số không nói nguyên nhân, và
# kịch bản bị cấm nêu nguyên nhân) -> hứa suông với người xem. Đo 19/11: 3/3 kịch bản đạt đều mở bằng
# "Vì sao…?" (model rất thích kiểu này).
WHY_HOOK = re.compile(r"^\W*(vì\s+sao|tại\s+sao|lý\s+do\s+(gì|nào))\b", re.I)


# ------------------------------------------------------------------ bậc đơn vị của số lớn (01/12/2026)
# Ca thật: bài viết kèm video #19 kênh Hàn ghi "13억 년 전" (1,3 tỷ năm) trong khi nguồn ghi "13 billion years ago"
# (= 130억) — sai 10 lần mà cổng chống bịa số vẫn cho qua: nó so CHUỖI CHỮ SỐ ("13" có trong nguồn), không so đơn vị
# đi kèm. Ở đây code quy cả hai bên ra giá trị thật rồi so.
# Thứ tự: từ GHÉP đứng trước từ đơn cùng chữ đầu ("천만" trước "천", "nghìn tỷ" trước "nghìn") — regex thử lần lượt.
# 03/12/2026 thêm 십만/백만/천만/십억/백억/천억/천 ("5천만 명" trước đó không được nhận) và cách viết "tỉ".
SCALE_WORDS = [("nghìn tỷ", 1e12), ("ngàn tỷ", 1e12), ("nghìn tỉ", 1e12), ("ngàn tỉ", 1e12),
               ("trillion", 1e12), ("billion", 1e9), ("million", 1e6),
               ("thousand", 1e3), ("tỷ", 1e9), ("tỉ", 1e9), ("triệu", 1e6), ("nghìn", 1e3), ("ngàn", 1e3),
               ("천억", 1e11), ("백억", 1e10), ("십억", 1e9), ("천만", 1e7), ("백만", 1e6), ("십만", 1e5),
               ("조", 1e12), ("억", 1e8), ("만", 1e4), ("천", 1e3), ("bn", 1e9), ("mn", 1e6)]
_SCALED = re.compile(r"(\d[\d.,]*\d|\d)(?:\s*-\s*|\s*)(" + "|".join(re.escape(w) for w, _ in SCALE_WORDS)
                     + r")(?![a-zà-ỹ])(?!\s+lệ\b)", re.I)        # "13-billion-year-old"; "2 tỷ lệ" không phải 2 tỷ


def _scaled_values(text: str, own_style: bool = False) -> list:
    """[(chữ gốc, {các giá trị có thể})] của mọi cặp "số + đơn vị lớn". Nguồn (tiếng Anh / Hàn / Việt lẫn lộn): thử
    cả hai cách viết số. Câu của KÊNH (`own_style`): chỉ cách viết của ngôn ngữ kênh — Hàn 1.3 / Việt 1,3 — không thì
    "1.3억" đọc thành "13억" và lọt."""
    from .utils import number_values
    scale = {w.lower(): v for w, v in SCALE_WORDS}

    def nums(tok: str) -> set:
        if not own_style:
            return number_values(tok)
        s = tok.replace(",", "") if lang.code() != "vi" else tok.replace(".", "").replace(",", ".")
        try:
            return {float(s)}
        except ValueError:
            return number_values(tok)
    return [(m.group(0), {n * scale[m.group(2).lower()] for n in nums(m.group(1))})
            for m in _SCALED.finditer(str(text or ""))]


_NUMBER = re.compile(r"\d[\d.,]*\d|\d")


def scaled_value_keys(text: str, first_only: bool = False) -> set:
    """Khoá so sánh (chuỗi "%.10g") của mọi giá trị số trong văn bản: giá trị trơn VÀ giá trị đã nhân từ bậc đi
    liền sau ("54만" -> 54 và 540000; "1.3 billion" -> 1.3 và 1300000000). first_only: chỉ con số ở ĐẦU `text` (cổng
    chống bịa số gọi cho từng số của lời đọc). Dùng cho crew.unsourced_numbers: quy đổi đơn vị hợp lệ thì GIÁ TRỊ
    bằng nhau, thay cho luật cũ "bỏ số 0 ở đuôi" quá lỏng."""
    from .utils import number_values
    scale = {w.lower(): v for w, v in SCALE_WORDS}
    text = str(text or "")
    keys = set()
    for m in _NUMBER.finditer(text):
        if first_only and m.start() != 0:
            break
        vals = number_values(m.group(0))
        s = _SCALED.match(text, m.start())
        if s and s.group(1) == m.group(0):
            vals = vals | {v * scale[s.group(2).lower()] for v in vals}
        keys |= {f"{v:.10g}" for v in vals}
        if first_only:
            break
    return keys


def compound_number_starts(text: str, keys: set) -> set:
    """Vị trí bắt đầu của các con số thuộc một SỐ GHÉP có giá trị khớp nguồn: "25 tỷ 900 triệu" (= 259억),
    "1억 2천만" (= 120 triệu). Cổng chống bịa số xét từng mảnh thì "900" không có trong nguồn dù cả số đúng."""
    from .utils import number_values
    scale = {w.lower(): v for w, v in SCALE_WORDS}
    found = list(_SCALED.finditer(str(text or "")))
    ok = set()
    for a, b in zip(found, found[1:]):
        big, small = scale[a.group(2).lower()], scale[b.group(2).lower()]
        if text[a.end():b.start()].strip() or small >= big:
            continue
        totals = {f"{x * big + y * small:.10g}" for x in number_values(a.group(1)) for y in number_values(b.group(1))}
        if totals & keys:
            ok |= {a.start(), b.start()}
    return ok


# "cứ 100 người thì 23 người", "1,000명당", "인구 10만 명당": mẫu số tròn của cách nói tỷ lệ (đổi từ %), không phải số liệu
PER_BASE = {"100", "1000", "10000", "100000"}
PER_BEFORE = re.compile(r"(?:cứ|mỗi|trên|per|every|out of|인구)\s*$", re.I)
PER_AFTER = re.compile(r"^\s*(?:명|người|가구|hộ|dân|people|adults?)?\s*(?:중|당)")


def is_per_base(text: str, start: int, end: int) -> bool:
    """Con số ở text[start:end] là mẫu số tròn (100 / 1.000 / 10.000 / 100.000) của cách nói "cứ N người"."""
    if re.sub(r"[.,]", "", text[start:end]) not in PER_BASE:
        return False
    return bool(PER_BEFORE.search(text[max(0, start - 12):start]) or PER_AFTER.match(text[end:end + 12]))


def scale_problems(texts, source: str) -> list:
    """Số lớn có đơn vị (만/억/조, nghìn/triệu/tỷ, thousand/million/billion) mà nguồn có ĐÚNG các chữ số đó nhưng ở
    bậc khác (gấp / bằng 1/10, 1/100… lần) -> lỗi quy đổi đơn vị. Số không liên quan tới số nào của nguồn: để cổng
    chống bịa số lo."""
    have = [v for _, vals in _scaled_values(source) for v in vals]
    if not have:
        return []
    out = []
    for raw, vals in _scaled_values(" ".join(texts) if isinstance(texts, (list, tuple)) else texts, own_style=True):
        if any(abs(v - h) <= 0.01 * h for v in vals for h in have if h):
            continue
        # đúng các chữ số (sai lệch ≤ 0,1%) nhưng gấp / bằng 1/10 … 1/10.000 lần
        off = next(((v, h) for v in vals for h in have if h and v and 1 <= abs(round(_log10(v / h))) <= 4
                    and abs(round(_log10(v / h)) - _log10(v / h)) < 0.0005), None)
        if off:
            k = round(_log10(off[0] / off[1]))
            out.append(f"“{raw}” lệch bậc đơn vị so với nguồn: nguồn là {_human(off[1])}, câu này thành"
                       f" {_human(off[0])} ({'lớn' if k > 0 else 'nhỏ'} hơn nguồn {_human(10 ** abs(k))} lần) —"
                       " quy đổi lại (억 = 100 triệu, billion = tỷ = 10억)")
    return list(dict.fromkeys(out))


def _log10(x: float) -> float:
    import math
    return math.log10(x)


def _human(v: float) -> str:
    return f"{v:,.0f}".replace(",", ".")


def why_hook_problem(script: dict, summary: str) -> str:
    if lang.code() == "ko":
        from . import claims_ko
        return claims_ko.why_hook_problem(script, summary)
    scenes = [s for s in script.get("scenes") or [] if isinstance(s, dict)]
    if scenes and data_table(str(summary or "")) and WHY_HOOK.search(str(scenes[0].get("voice") or "")):
        return ("câu mở đầu hỏi “Vì sao…?” mà video từ bảng số không trả lời được nguyên nhân — mở bằng"
                " đối lập con số, mốc thời gian hoặc thứ hạng bất ngờ")
    return ""


# LỜI KHUYÊN (01/12/2026, Du: "đảm bảo không bị vi phạm quy tắc"). Chính sách kiếm tiền của YouTube (answer/1311392):
# kênh có giọng AI đưa lời khuyên sức khoẻ / tài chính / pháp lý không được kiếm tiền; CLAUDE.md: kênh chỉ GIẢI THÍCH
# số liệu. Trước đây chỉ có một dòng nhắc trong prompt; ý tưởng bài báo sức khoẻ ngày càng nhiều (thuốc giảm cholesterol,
# người thức khuya nghỉ hưu sớm — 29-30/11) -> chặn bằng code câu BẢO người xem làm gì. Lời mời xem / đoán / tưởng
# tượng ("hãy cùng xem", "thử đoán", "상상해 보세요") không phải lời khuyên.
_ADVICE_VI = re.compile(
    r"\b(?:bạn|các bạn|mọi người|ai cũng)\s+(?:nên|không nên|chớ|đừng|cần phải|phải)\b"
    r"|\bhãy\s+(?!cùng\b|xem\b|nhìn\b|để ý\b|theo dõi\b|tưởng tượng\b|thử đoán\b|đoán\b|nhớ lại\b|chú ý\b)\w+"
    r"|\b(?:nên|đừng|chớ|tránh)\s+(?:ăn|uống|ngủ|thức khuya|tập|dùng|mua|bán|đầu tư|gửi tiết kiệm|vay|hút|tiêm|"
    r"đi khám|bỏ|cắt giảm|bổ sung)\b", re.I)
_ADVICE_KO = re.compile(
    r"(?<!보)(?:세요|십시오)(?=[.!?\s]|$)|(?:는|은) (?:게|것이) 좋(?:습니다|아요|겠)|(?:추천|권장)(?:합니다|해요|드립니다)"
    r"|(?:드시|피하시|줄이시|늘리시|투자하시|사시|챙기시)(?:고|는|길)")
# KHUYÊN TRÁ HÌNH BẰNG CÂU HỎI (03/12/2026). Câu kết dạng câu hỏi (luật Du dạy 29/11, khuôn cảnh KẾT từ 03/12) ra những câu
# như "Bạn có chi 315 USD để giảm 65% cholesterol mà không cần tiêm?" (#109), "Bạn chọn thức khuya hay muốn giảm 70% nguy
# cơ nghỉ hưu?" (#111): hỏi người xem sẽ CHI TIÊU / chọn lối sống ra sao = khuyên sức khoẻ, tài chính bằng câu hỏi.
# Chỉ xét câu hỏi; hỏi về trải nghiệm ("Bạn ăn bao nhiêu kg hải sản?") hay đoán số ("bạn có tin…") vẫn được.
_ADVICE_Q_VI = re.compile(
    r"\bbạn\s+(?:(?:có|sẽ|sẵn sàng|dám|muốn)\s+){0,2}(?:chi(?!\s+tiết)|trả|bỏ ra|đầu tư|vay|mua bảo hiểm)\b"
    r"|\bbạn\s+(?:sẽ\s+)?chọn\s+(?:thức khuya|ngủ|ăn|uống|tập|hút|tiêm|dùng|mua|đầu tư|gửi|vay)\b", re.I)
_ADVICE_Q_KO = re.compile(r"(?:쓰시|내시|사시|투자하시|드시|선택하시|바꾸시)겠(?:어요|습니까|나요)")


def advice_problems(texts) -> list:
    """Câu lời đọc bảo người xem làm gì -> lời báo lỗi (lỗi chặn, crew.content_problems)."""
    ko = lang.code() == "ko"
    rx, rx_q = (_ADVICE_KO, _ADVICE_Q_KO) if ko else (_ADVICE_VI, _ADVICE_Q_VI)
    out = []
    for text in texts:
        text = " ".join(str(text or "").split())
        m = rx.search(text) or (rx_q.search(text) if text.rstrip(" \"'”)").endswith("?") else None)
        if m:
            out.append(f"lời khuyên — câu “{_short(text)}” bảo người xem làm gì (“{m.group(0).strip()}”): kênh chỉ"
                       " giải thích số liệu, không khuyên (YouTube không cho kiếm tiền nội dung AI khuyên về sức khoẻ /"
                       " tài chính) — kể số liệu, để người xem tự rút ra")
    return out


def script_comparison_problems(script: dict, summary: str) -> list:
    """comparison_problems trên lời đọc của mọi cảnh trong một kịch bản."""
    return comparison_problems([s.get("voice", "") for s in script.get("scenes") or []
                                if isinstance(s, dict)], summary)
