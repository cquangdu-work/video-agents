"""Hàm dùng chung cho các nguồn ý tưởng dạng BẢNG SỐ LIỆU (World Bank, KOSIS, Our World in Data).

Ý tưởng từ bảng số có tóm tắt viết theo một khuôn cố định, để:
- Biên kịch chép số đúng dạng Việt ("36.227", "98,9") -> cổng chống bịa số khớp được;
- code đọc ngược lại được chuỗi số theo năm (parse_series) -> biểu đồ lấy số thẳng từ bảng.
Khuôn quan trọng nhất: mỗi đối tượng một dòng "<Tên> theo năm: 2022: 1.234; 2023: 1.456."
"""
import re

from .. import lang

WB_SOURCE = "World Bank Open Data"
KOSIS_SOURCE = "KOSIS — Thống kê Hàn Quốc"
OWID_SOURCE = "Our World in Data"
GSO_SOURCE = "Cục Thống kê Việt Nam"          # số theo tỉnh (src/sources/gso.py, 01/12/2026) — bản đồ 34 tỉnh, thành phố
DATA_SOURCES = {WB_SOURCE, KOSIS_SOURCE, OWID_SOURCE, GSO_SOURCE}


def is_data_source(name) -> bool:
    """Ý tưởng này đến từ kho dữ liệu (tóm tắt CHÍNH LÀ bảng số) chứ không phải bài báo."""
    return name in DATA_SOURCES


def topic_family(source_name) -> str:
    """Mảng chủ đề của một ý tưởng, để giữ cân bằng (main chọn ý tưởng đem viết, daily chọn
    kịch bản đem dựng). Ca thật 13-18/11: 6/6 Shorts là "Việt Nam và Hàn Quốc qua một chỉ số
    kinh tế" -> Du chê đơn điệu, và YouTube không cho kiếm tiền nội dung lặp khuôn.
      viet-han: World Bank (hai nước, cuộc đua châu Á, bản đồ có Việt–Hàn), KOSIS
      the-gioi: Our World in Data (khí hậu, năng lượng, thực phẩm, công nghệ, đời sống...)
      viet-nam: Cục Thống kê (bản đồ 34 tỉnh, thành phố — so các tỉnh với nhau, không so với Hàn Quốc)
      bai-bao:  bài báo khoa học, câu hỏi thật"""
    if source_name in (WB_SOURCE, KOSIS_SOURCE):
        return "viet-han"
    if source_name == GSO_SOURCE:
        return "viet-nam"
    if source_name == OWID_SOURCE:
        return "the-gioi"
    return "bai-bao"


# NƯỚC CỦA NGƯỜI XEM (26/11/2026): kênh Việt neo Việt Nam, kênh Hàn neo Hàn Quốc. Đo thật tới 26/11: video không
# nhắc nước của người xem xem kém hẳn — kênh Hàn: cà phê (top 10 không có Hàn) 610, điện châu Á 61 lượt so với
# ~1.200 của mọi video có Hàn Quốc; kênh Việt: Voyager 35, sao khổng lồ 372 so với 724-1.335 của bản đồ/biểu đồ có
# Việt Nam. Chỉ HẠ ưu tiên (main.balance_families, daily.pick_candidates), không cấm — vẫn còn chỗ cho chủ đề khác.
ANCHOR_NAMES = {"vi": ("việt nam", "người việt"), "ko": ("한국",)}
ANCHOR_CHARS = 600            # tiêu đề + đầu tóm tắt (bảng mọi nước ở cuối tóm tắt bản đồ thì nước nào cũng có tên)


def anchored(idea: dict) -> bool:
    """Ý tưởng có nói tới nước của người xem (tiêu đề hoặc đầu tóm tắt). Số thống kê Hàn Quốc (KOSIS) ở kênh Hàn và
    số vừa công bố luôn tính là có (tóm tắt ghi 전국/시도, không nhất thiết có chữ "한국")."""
    if is_fresh(idea) or (lang.code() == "ko" and idea.get("source_name") == KOSIS_SOURCE):
        return True
    text = (str(idea.get("title") or "") + " " + str(idea.get("summary") or "")[:ANCHOR_CHARS]).lower()
    return any(name in text for name in ANCHOR_NAMES.get(lang.code(), ()))


# THỨ HẠNG THẾ GIỚI của nước người xem trong tóm tắt (03/12/2026) — cho đặc điểm tự học "vi_tri" (learning) và câu hỏi
# bình luận đầu tiên có con số (publish/first_comment). Đọc đúng các câu nguồn bảng số tự viết (worldbank.py /
# owid.py): hạng tính từ CAO xuống thấp, giống tiêu đề "Việt Nam thứ 91/212".
HOME = {"vi": "Việt Nam", "ko": "한국"}
_HOME_RANK = {
    "vi": (r"^{h}: [^\n]*?— cao thứ (?P<r>\d+) trên (?P<n>\d+)",
           r"^{h}: [^\n]*?— thấp thứ \d+ trên (?P<n>\d+)[^\n]*?\(tức cao thứ (?P<r>\d+)\)",
           r"Hạng thế giới thật năm \d+: {h} thứ (?P<r>\d+) trong (?P<n>\d+)"),
    "ko": (r"^{h}: [^\n]*?— (?P<n>\d+)개 국가·지역 중 높은 순으로 (?P<r>\d+)위",
           r"^{h}: [^\n]*?— (?P<n>\d+)개 국가·지역 중 낮은 순으로 \d+위 \(높은 순으로 (?P<r>\d+)위\)",
           r"실제 세계 순위: {h}(?:은|는) 수치가 있는 (?P<n>\d+)개 국가·지역 중 (?P<r>\d+)위"),
}


def home_rank(summary) -> tuple:
    """(hạng, số nước) của nước người xem trên bảng XẾP HẠNG THẾ GIỚI trong tóm tắt, hoặc None (bảng hai nước,
    bản đồ tỉnh, cuộc đua không có dòng hạng thế giới, bài báo)."""
    code = lang.code()
    text = str(summary or "")
    for pat in _HOME_RANK.get(code, ()):
        m = re.search(pat.format(h=re.escape(HOME[code])), text, re.M)
        if m:
            r, n = int(m.group("r")), int(m.group("n"))
            if 1 <= r <= n:
                return r, n
    return None


def indicator_name(summary) -> str:
    """Tên chỉ số ở dòng đầu tóm tắt bảng số ("Chỉ số: <tên> (<đơn vị>)." / "지표: <tên>(<단위>).") hoặc ""."""
    m = re.search(r"^(?:Chỉ số|지표):\s*(.+?)\s*\([^()\n]*\)\s*[.。]", str(summary or ""), re.M)
    return m.group(1).strip() if m else ""


# ĐỘ NGHỊCH LÝ ĐỊNH LƯỢNG (04/12/2026) — tính thuần bằng code từ bảng số, không gọi LLM (thử nghiệm surprise.py ngày
# 03/12 dùng LLM đóng vai người xem đã thất bại vì model biết số thật). Căn cứ đo thật: video có thứ hạng lệch hẳn quy
# mô kinh tế, vượt nước mốc hoặc dị biệt địa phương giữ chân ~47%, trong khi chủ đề báo Hàn nhắc hằng ngày ở cấp quốc
# gia (합계출산율, 고령화, 재생에너지 꼴찌) chỉ đạt ~22%.
_KR_SATURATED = re.compile(r"(합계출산율|출생아\s*수|고령인구\s*비율|65세\s*이상\s*인구|재생에너지\s*발전\s*비율)")
_OVERTAKE_BEAT = re.compile(r"(Năm \d{4}: [^\n]+ vượt |— vượt |\d{4}년: [^\n]+ 앞지름|— 앞지른 상대:)")
_CATCHUP_BEAT = re.compile(r"(tương đương [^\n]+ năm \d{4}|년 [^\n]+ 수치\([^)]+\)와 같은 수준)")
_REVERSAL_BEAT = re.compile(r"(?:^|\n)• (?:Đỉnh của |Đáy của |\S+ 최고치:|\S+ 최저치:)")
_ANOMALY_BEAT = re.compile(
    r"(dẫn đầu cả nước không phải|ngoài hai đô thị lớn|수도권\([^)]+\)이 아닌|"
    r"hai nơi giáp ranh chênh mạnh nhất|맞닿은 지역 최대 격차|ngược xu hướng|흐름에서 벗어난)"
)
_RANK_SWING = re.compile(
    r"từ hạng (\d+) (?:lên|xuống) hạng (\d+)|(\d+)위 → (\d+)위|"
    r"năm \d{4} hạng (\d+) [^\n]*-> năm \d{4} hạng (\d+)"
)


def story_tension(idea: dict) -> float:
    """Điểm độ nghịch lý / kịch tính định lượng của ý tưởng bảng số (từ -2,5 đến +3,5 điểm Biên tập).
    Ý tưởng giả / bài báo không có khuôn bảng số trả 0.0."""
    title = str((idea or {}).get("title") or "")
    summary = str((idea or {}).get("summary") or "")
    if not (title or summary):
        return 0.0
    code = lang.code()
    head = before_world_table(summary)
    if (code == "ko" and not is_fresh(idea)
            and SGG_TABLE_KO not in summary and SCATTER_TABLE_KO not in summary
            and _KR_SATURATED.search(f"{title} {head[:220]}")):
        return -2.5
    score = 0.0
    rk = home_rank(summary)
    if rk and rk[1] >= 60:
        pct = rk[0] / rk[1]
        if code == "vi":
            # GDP đầu người Việt Nam quanh nhóm 58% từ trên xuống (~hạng 115-125/205); lệch xa là ngược trực giác
            div = abs(pct - 0.58)
            score += 2.0 if div >= 0.28 else (1.0 if div >= 0.18 else 0.0)
        else:
            # Hàn Quốc: top ~13% thế giới (산림 23/209, 중위연령 19/209) hoặc lưng chừng ngược cảm nhận (근로시간 73/129),
            # tránh cộng điểm cho nhóm chót bảng quen tai (> 80%)
            if pct <= 0.13:
                score += 1.5
            elif 0.32 <= pct <= 0.72:
                score += 1.2
    if _OVERTAKE_BEAT.search(head):
        score += 1.5
    if _CATCHUP_BEAT.search(head):
        score += 1.0
    if _REVERSAL_BEAT.search(head):
        score += 0.8
    if _ANOMALY_BEAT.search(head):
        score += 1.2
    for m in _RANK_SWING.finditer(head):
        nums = [int(g) for g in m.groups() if g is not None]
        if len(nums) == 2 and abs(nums[0] - nums[1]) >= 4:
            score += 1.0
            break
    return round(min(score, 3.5), 2)


# CHỈ SỐ ĐÃ DÙNG (01/12/2026). Ca thật 27-30/11, cả hai kênh: `priority` của chủ đề tuần (src/themes.py) ghim CÙNG một bộ
# chỉ số mỗi ngày (tỷ suất sinh, tuổi thọ, tuổi trung vị) — ý tưởng của chúng đã có trong kho nên bị bỏ trùng URL -> cả
# tuần KHÔNG có ý tưởng số liệu mới, dây chuyền chỉ còn bài báo (hình toàn chữ, xem kém nhất kênh: 0-84 lượt). Xoay vòng
# giờ lấy chỉ số CHƯA dùng trước; chỉ số dùng lâu rồi mà chưa từng thành video thì được làm lại (db.insert_raw_ideas).
REVIVE_DAYS = 30
_WB_URL = re.compile(r"data\.worldbank\.org/indicator/([^?#]+)\?([^#]*)")
_PAIRED_URL = re.compile(r"ourworldindata\.org/grapher/([^?#]+)#pair=([^&#]+)")
_OWID_URL = re.compile(r"ourworldindata\.org/grapher/([^?#]+)")
_KOSIS_URL = re.compile(r"kosis\.kr/.*[?&]tblId=([^&#]+)")
_GSO_URL = re.compile(r"pxweb\.nso\.gov\.vn/.*#chiso=(.+)-(?:19|20)\d{2}$")
_GRDP_URL = re.compile(r"#grdp=([^#]+)$")          # "một tỉnh ngang cả một nước" (src/sources/grdp.py, 05/12/2026)


def url_key(url: str):
    """(nhóm, khoá) của một ý tưởng bảng số theo địa chỉ nguồn: ("wb", mã) hai nước | ("wb_race", mã) | ("wb_world", mã)
    | ("owid", slug) | ("paired", "slugX+slugY") | ("kosis", mã bảng) | ("gso", khoá) | ("grdp", "mã tỉnh-năm").
    Không phải bảng số -> None."""
    url = str(url or "")
    m = _GRDP_URL.search(url)            # trước KOSIS: địa chỉ bảng KOSIS + "#grdp=" là nhóm riêng (khoá theo tỉnh)
    if m:
        return "grdp", m.group(1)
    m = _WB_URL.search(url)
    if m:
        query = dict(p.split("=", 1) for p in m.group(2).split("&") if "=" in p)
        if query.get("view") == "map":
            return "wb_world", m.group(1)
        return ("wb" if query.get("locations", "").count("-") == 1 else "wb_race"), m.group(1)
    m = _PAIRED_URL.search(url)
    if m:
        return "paired", f"{m.group(1)}+{m.group(2)}"
    m = _OWID_URL.search(url)
    if m:
        return "owid", m.group(1)
    m = _KOSIS_URL.search(url)
    if m:
        return "kosis", m.group(1)
    m = _GSO_URL.search(url)
    if m:
        return "gso", m.group(1)
    return None


def used_keys(con, now=None) -> dict:
    """{nhóm: {khoá: lần dùng gần nhất}}: chỉ số đã ra ý tưởng trong REVIVE_DAYS ngày, hoặc đã từng thành video."""
    from datetime import datetime, timedelta, timezone
    since = ((now or datetime.now(timezone.utc)) - timedelta(days=REVIVE_DAYS)).isoformat(timespec="seconds")
    rows = con.execute(
        "SELECT i.source_url, i.created_at, EXISTS(SELECT 1 FROM scripts s JOIN videos v ON v.script_id = s.id"
        " WHERE s.idea_id = i.id) AS made FROM ideas i WHERE i.source_name IN (%s)"
        % ",".join("?" * len(DATA_SOURCES)), tuple(DATA_SOURCES)).fetchall()
    out = {}
    for url, at, made in rows:
        key = url_key(url)
        if key and (made or str(at or "") >= since):
            group = out.setdefault(key[0], {})
            group[key[1]] = max(group.get(key[1], ""), str(at or ""))
    return out


def with_used(cfg: dict, con) -> dict:
    """Bản sao cấu hình, mỗi nguồn bảng số mang `used` của nhóm mình (worldbank.todays_indicators đọc)."""
    used = used_keys(con)
    src = dict(cfg.get("sources") or {})
    if isinstance(src.get("worldbank"), dict):
        wb = dict(src["worldbank"], used=used.get("wb", {}))
        for sub, group in (("races", "wb_race"), ("world", "wb_world")):
            if isinstance(wb.get(sub), dict):
                wb[sub] = {**wb[sub], "used": used.get(group, {})}
        src["worldbank"] = wb
    for name in ("owid", "kosis", "gso", "paired", "grdp"):
        if isinstance(src.get(name), dict):
            src[name] = {**src[name], "used": used.get(name, {})}
    return {**cfg, "sources": src}


def vn_number(x: float) -> str:
    """Viết số theo kiểu của KÊNH (src/lang.py), làm tròn vừa đủ để ĐỌC được: kênh Việt 36226.97 -> '36.227',
    83.74 -> '83,7', 0.721 -> '0,72' (kênh Hàn: '36,227', '83.7', '0.72'). Biên kịch chép nguyên dạng này
    vào lời đọc nên cổng chống bịa số khớp được từng chữ số. Tên giữ "vn_" vì có từ trước khi có kênh Hàn."""
    return lang.readable(x)


def spoken_scale(x: float) -> str:
    """Số rất lớn kèm cách nói gọn: 100987686 -> ' (khoảng 101 triệu)' | ' (약 1.01억)'. Nhỏ thì rỗng."""
    return lang.spoken_scale(x)


def parse_vn_number(s: str) -> float:
    """Ngược lại vn_number: '36.227' -> 36227, '98,9' -> 98.9, '0,75' -> 0.75 (kênh Hàn: '36,227' -> 36227)."""
    return lang.parse(s)


SERIES_MARK = r"(?:theo năm|연도별):"        # dòng chuỗi theo năm: kênh Việt "theo năm:", kênh Hàn "연도별:"


def series_line(name: str, pairs) -> str:
    """'<Tên> theo năm: 2020: 1,5; 2024: 2,1.' (kênh Hàn: '<이름> 연도별: 2020: 1.5; 2024: 2.1.')."""
    body = "; ".join(f"{y}: {vn_number(v)}" for y, v in pairs)
    return lang.pick(vi=f"{name} theo năm: {body}.", ko=f"{name} 연도별: {body}.")


def parse_series(summary: str) -> list:
    """Đọc lại các dòng "<Tên> theo năm: 1990: 98,9; 1995: 159; ..." trong tóm tắt
    -> [{"label": "Việt Nam", "xs": [1990, 1995, ...], "ys": [98.9, 159, ...]}, ...].

    Để biểu đồ lấy số THẲNG từ bảng gốc: model nhỏ chép chuỗi 8-10 con số hay chép
    sai/bịa (ca thật 12/11: tự chế 11.500 và 11.800 kWh cho Hàn Quốc ba lần liền).
    """
    out = []
    for line in str(summary or "").splitlines():
        m = re.match(rf"\s*(.+?) {SERIES_MARK}\s*(.+?)\.?\s*$", line)
        if not m:
            continue
        xs, ys = [], []
        for pair in m.group(2).split(";"):
            pm = re.match(r"\s*((?:19|20)\d{2}):\s*([\d.,]+)\s*$", pair)
            if pm:
                xs.append(int(pm.group(1)))
                ys.append(parse_vn_number(pm.group(2)))
        if len(xs) >= 2:
            out.append({"label": m.group(1).strip(), "xs": xs, "ys": ys})
    return out


def race_years(series: dict, step: int = 5) -> list:
    """Các mốc năm cho cuộc đua: những năm MỌI đối tượng đều có số, lấy cách nhau `step`
    năm, luôn kèm năm đầu và năm cuối."""
    common = set.intersection(*[{y for y, _ in s} for s in series.values()]) if series else set()
    if not common:
        return []
    first, last = min(common), max(common)
    return sorted(y for y in common if y in (first, last) or y % step == 0)


def ranking(values: dict) -> list:
    """{tên: giá trị} -> danh sách tên xếp từ cao xuống thấp."""
    return [name for name, _ in sorted(values.items(), key=lambda kv: -kv[1])]


def ranks_desc(values: dict) -> dict:
    """{khoá: giá trị} -> {khoá: thứ hạng từ cao xuống thấp}; bằng nhau thì cùng hạng
    (1 + số nơi có giá trị LỚN HƠN). Tóm tắt và bản đồ cùng dùng hàm này nên hạng đọc
    trong lời và hạng hiện trên hình luôn khớp."""
    vals = sorted(values.values(), reverse=True)
    import bisect
    neg = [-v for v in vals]                     # tăng dần, để đếm số giá trị lớn hơn bằng bisect
    return {k: bisect.bisect_left(neg, -v) + 1 for k, v in values.items()}


# Dòng bảng đủ mọi nước của ý tưởng "bản đồ thế giới" — máy đọc lại để tô bản đồ (quá dài
# để model chép, và model không được dùng số ở đây cho lời đọc).
WORLD_TABLE = "Số liệu từng nước năm"
WORLD_TABLE_KO = "국가별 수치"
REGION_TABLE_KO = "시도별 수치"           # bản đồ 17 tỉnh/thành Hàn Quốc (kosis.build_province_map, 24/11/2026)
REGION_TABLE_VI = "Số liệu từng tỉnh năm"   # bản đồ 34 tỉnh, thành phố Việt Nam (gso.build_province_map, 01/12/2026)
NATIONAL_VI = "Cả nước"
SGG_TABLE_KO = "시군구별 수치"            # bản đồ ~229 quận/huyện (level: sgg)
NATIONAL_KO = "전국"                     # dòng "cả nước" trong bảng 시도 — không phải một vùng trên bản đồ
SCATTER_TABLE = "Cặp chỉ số từng nước năm"   # biểu đồ tương quan 2 chiều (src/sources/paired.py)
SCATTER_TABLE_KO = "국가별 2차원 수치"
FRESH_MARK = "신규 공표"                  # ý tưởng từ số VỪA công bố (kosis.build_monthly_map) -> ưu tiên dựng


def is_fresh(idea: dict) -> bool:
    """Ý tưởng / kịch bản từ số liệu vừa công bố (dòng FRESH_MARK trong tóm tắt)."""
    return f"{FRESH_MARK}:" in str((idea or {}).get("summary") or "")
_WORLD_MARK = rf"(?:{WORLD_TABLE}|{WORLD_TABLE_KO}|{REGION_TABLE_KO}|{SGG_TABLE_KO}|{REGION_TABLE_VI}|{SCATTER_TABLE}|{SCATTER_TABLE_KO})"


def world_table_line(year: int, named: dict) -> str:
    """{tên nước: giá trị} -> 'Số liệu từng nước năm 2024 (...): Afghanistan 66,0; ...'"""
    body = "; ".join(f"{n} {vn_number(v)}" for n, v in sorted(named.items()))
    return lang.pick(
        vi=f"{WORLD_TABLE} {year} (máy dùng để tô bản đồ; lời đọc chỉ dùng các số đã nêu ở trên): {body}.",
        ko=f"{WORLD_TABLE_KO} {year} (지도 색칠용 — 내레이션에는 위에 나온 수치만 사용): {body}.")


def region_table_line(year: int, named: dict, national: float = None, marker: str = REGION_TABLE_KO,
                      unit: str = None, period: str = None) -> str:
    """{시도: giá trị} (+ toàn quốc) -> '시도별 수치 2024 (...): 강원 0.92; ...; 전국 0.75.' — cùng khuôn với bảng mọi nước
    nên parse_world_table đọc lại được, mọi cổng đối chiếu số dùng chung. unit / period: đơn vị và mốc thời gian của
    giá trị TÔ MÀU khi khác chỉ số gốc (bản đồ "% thay đổi so với cùng tháng năm trước", "2026년 8월") — code điền vào
    chú thích thang màu, không để model tự ghi."""
    body = "; ".join(f"{n} {vn_number(v)}" for n, v in sorted(named.items()))
    if national is not None:
        body += f"; {NATIONAL_VI if marker == REGION_TABLE_VI else NATIONAL_KO} {vn_number(national)}"
    if marker == REGION_TABLE_VI:
        return f"{marker} {year} (máy dùng để tô bản đồ; lời đọc chỉ dùng các số đã nêu ở trên): {body}."
    tags = "".join(f"; {k}={v}" for k, v in (("단위", unit), ("기간", period)) if v)
    return f"{marker} {year} (지도 색칠용 — 내레이션에는 위에 나온 수치만 사용{tags}): {body}."


def before_world_table(summary: str) -> str:
    """Phần tóm tắt TRƯỚC dòng bảng mọi nước (model không được dùng số trong dòng đó)."""
    return re.split(_WORLD_MARK, str(summary or ""), maxsplit=1)[0]


# Bảng MỘT giá trị mỗi nước/vùng (không gồm bảng 2 chiều SCATTER: "Việt Nam 2.800 / 74" từng bị đọc thành nhãn
# "Việt Nam 2.800 /" giá trị 74 — 03/12/2026, làm nhiễu claims.data_table và second_source)
_VALUE_MARK = rf"(?:{WORLD_TABLE}|{WORLD_TABLE_KO}|{REGION_TABLE_KO}|{SGG_TABLE_KO}|{REGION_TABLE_VI})"


def parse_world_table(summary: str):
    """Ngược lại world_table_line -> {"year": 2024, "items": [{"label", "value"}]} hoặc None."""
    m = re.search(rf"^{_VALUE_MARK} ((?:19|20)\d{{2}})([^:]*):\s*(.+?)\.?\s*$", str(summary or ""), re.M)
    if not m:
        return None
    tags = dict(re.findall(r"(단위|기간)=([^;)]+)", m.group(2)))
    items = []
    num = (r"-?[\d,]*\d(?:\.\d+)?" if lang.code() == "ko" else r"-?[\d.]*\d(?:,\d+)?")
    for part in m.group(3).split(";"):
        pm = re.match(rf"\s*(.+?)\s+({num})\s*$", part)
        if pm:
            items.append({"label": pm.group(1), "value": parse_vn_number(pm.group(2))})
    if not items:
        return None
    out = {"year": int(m.group(1)), "items": items}
    if tags.get("단위"):
        out["unit"] = tags["단위"].strip()
    if tags.get("기간"):
        out["period"] = tags["기간"].strip()
    return out


def scatter_table_line(year: int, x_name: str, x_unit: str, y_name: str, y_unit: str, points: list) -> str:
    """[(tên nước, x, y), ...] -> dòng máy đọc lại để vẽ biểu đồ 2 chiều `scatter` (nằm sau _WORLD_MARK để Biên kịch
    chỉ dùng những con số đã được nêu rõ ở phần kể chuyện phía trên)."""
    body = "; ".join(f"{n} {vn_number(x)} / {vn_number(y)}" for n, x, y in points)
    return lang.pick(
        vi=f"{SCATTER_TABLE} {year} (máy dùng để vẽ biểu đồ 2 chiều; X={x_name}|{x_unit}; Y={y_name}|{y_unit};"
           f" lời đọc chỉ dùng các số đã nêu ở trên): {body}.",
        ko=f"{SCATTER_TABLE_KO} {year} (산점도용 — X={x_name}|{x_unit}; Y={y_name}|{y_unit};"
           f" 내레이션에는 위에 나온 수치만 사용): {body}.")


def parse_scatter_table(summary: str):
    """Ngược lại scatter_table_line -> {"year", "xLabel", "xUnit", "yLabel", "yUnit", "items": [{"label", "x", "y"}]}."""
    # Tên chỉ số có thể chứa ngoặc ("Chỉ số phát triển con người (HDI)", "인간개발지수(HDI)") -> phần mô tả kết thúc ở
    # "):" ĐẦU TIÊN, không phải ")" đầu tiên (bản đầu dùng [^)]* nên mọi cặp có HDI không đọc được, không có biểu đồ).
    m = re.search(rf"^(?:{SCATTER_TABLE}|{SCATTER_TABLE_KO}) ((?:19|20)\d{{2}})\s*\((.*?)\):\s*(.+?)\.?\s*$",
                  str(summary or ""), re.M)
    if not m:
        return None
    meta = m.group(2)
    xm = re.search(r"X=([^|;]+)\|([^;]*)", meta)
    ym = re.search(r"Y=([^|;]+)\|([^;]*)", meta)
    if not (xm and ym):
        return None
    num = (r"-?[\d,]*\d(?:\.\d+)?" if lang.code() == "ko" else r"-?[\d.]*\d(?:,\d+)?")
    items = []
    for part in m.group(3).split(";"):
        pm = re.match(rf"\s*(.+?)\s+({num})\s*/\s*({num})\s*$", part)
        if pm:
            items.append({"label": pm.group(1).strip(),
                          "x": parse_vn_number(pm.group(2)),
                          "y": parse_vn_number(pm.group(3))})
    if len(items) < 3:
        return None
    return {"year": int(m.group(1)), "xLabel": xm.group(1).strip(), "xUnit": xm.group(2).strip(),
            "yLabel": ym.group(1).strip(), "yUnit": ym.group(2).strip(), "items": items}


def lower_first(name: str) -> str:
    """Viết thường chữ đầu để ghép vào câu, trừ khi từ đầu là chữ viết tắt ("GDP ...")."""
    if lang.code() == "ko":                           # chữ Hàn không có hoa/thường
        return name
    first_word = name.split()[0] if name.split() else ""
    if len(first_word) > 1 and first_word.isupper():
        return name
    return name[:1].lower() + name[1:]


# ------------------------------------------------- điểm nhấn + cách nói dễ hình dung (19/11/2026)
# Vì sao: số liệu giữ chân người xem của kênh (video #6, #7) cho thấy người xem bỏ đi đúng ở các câu
# không có thông tin mới — model chỉ có vài con số nên tự chế câu giải thích ("Đó là giai đoạn khởi
# đầu của các tập đoàn công nghiệp lớn", không có trong nguồn) hoặc kể từ năm đầu bảng ("Nhìn lại năm
# 1960, cả hai nước đều có 0 thuê bao"). Code tính sẵn những điều ĐÁNG KỂ có thật trong bảng.
BEATS_HEADER = "Điểm nhấn (máy tính sẵn từ bảng số — dựng câu chuyện từ đây):"
RELATE_HEADER = "Cách nói dễ hình dung (máy tính sẵn):"
BEATS_HEADER_KO = "핵심 포인트(표에서 기계가 미리 계산 — 여기서 이야기를 구성):"
RELATE_HEADER_KO = "쉽게 와닿는 표현(기계가 미리 계산):"
PERIODS = {"ngày": 365, "tuần": 52, "tháng": 12}
PERIODS_KO = {"ngày": "하루", "tuần": "일주일", "tháng": "한 달"}
# `per` trong cấu hình là MÃ (chữ Việt); kênh Hàn đọc ra (danh từ, đơn vị đếm)
PER_KO = {"người": ("", "명"), "phụ nữ": ("여성 ", "명"), "người lao động": ("근로자 ", "명"),
          "người trưởng thành": ("성인 ", "명"), "xe mới bán": ("신차 ", "대"), "số điện": ("전력 ", "")}


def beats_header() -> str:
    return lang.pick(vi=BEATS_HEADER, ko=BEATS_HEADER_KO)


def relate_header() -> str:
    return lang.pick(vi=RELATE_HEADER, ko=RELATE_HEADER_KO)


def shown_value(v: float) -> float:
    """Giá trị đúng như được ĐỌC lên (đã làm tròn bằng vn_number)."""
    return parse_vn_number(vn_number(v))


def fraction_phrase(p: float, per: str) -> str:
    """Tỷ lệ % -> cách nói bằng phân số: 68,6 -> "cứ 3 phụ nữ thì 2", 38,8 -> "cứ 5 người thì 2",
    56,8 -> "cứ 10 người thì gần 6", 2,1 -> "cứ 100 người thì 2". Ngoài khoảng (0, 100) -> ""."""
    import math
    if not 0 < p < 100:
        return ""
    noun, counter = PER_KO.get(per, ("", "명"))

    def say(n, k, qual=""):                          # kênh Hàn: "여성 3명 중 2명", "10명 중 거의 6명"
        ko_qual = {"gần ": "거의 ", "hơn ": "", "": ""}[qual]
        more = " 이상" if qual == "hơn " else ""
        ko = (f"{noun}{n}{counter} 중 {ko_qual}{k}{counter}{more}" if counter
              else f"{noun}{n}분의 {ko_qual}{k}{more}")
        return lang.pick(vi=f"cứ {n} {per} thì {qual}{k}", ko=ko)
    if 10 <= p < 90:
        for n in (2, 3, 4, 5):                       # phân số nhỏ, lệch không quá 2 điểm phần trăm
            k = round(p / 100 * n)
            if 1 <= k < n and math.gcd(k, n) == 1 and abs(100 * k / n - p) <= 2.0:
                return say(n, k)
        n, k = 10, round(p / 10)
    else:                                            # tỷ lệ rất nhỏ / rất lớn: trên 100
        n, k = 100, round(p)
    if k < 1:
        return lang.pick(vi=f"chưa tới 1 trong 100 {per}", ko=f"{noun}100{counter or '분의'} 중 1{counter} 미만")
    step = 100 / n
    qual = "gần " if k * step > p + step / 10 else ("hơn " if k * step < p - step / 10 else "")
    return say(n, k, qual)


def relatable_line(pairs: list, unit: str, ind: dict) -> str:
    """Một dòng "cách nói dễ hình dung" cho các cặp (tên, giá trị). Theo cấu hình của chỉ số:
    `per` (tỷ lệ % -> phân số "cứ 5 người thì 2"), `period` (số mỗi năm -> mỗi ngày/tuần/tháng:
    5.066 USD/năm -> khoảng 422 USD mỗi tháng), hoặc đơn vị vật lý bình quân năm (tấn CO2 -> kg/ngày,
    lít cồn nguyên chất -> lon bia 330ml 5% độ cồn mỗi tuần). Không cấu hình -> ""."""
    per, period = (ind or {}).get("per"), (ind or {}).get("period")
    ind_name = str((ind or {}).get("name") or "").lower()
    per_capita_ton = (unit in ("tấn", "톤")
                      and any(w in ind_name for w in ("mỗi người", "đầu người", "1인당")))
    pure_alcohol = unit in ("lít cồn nguyên chất", "순수 알코올 리터")
    bits = []
    for name, v in pairs:
        if v is None:
            continue
        if per and unit.startswith("%"):
            f = fraction_phrase(v, per)
            if f:
                bits.append(f"{name} {vn_number(v)}% ≈ {f}")
        elif period in PERIODS and v > 0:
            per_period = vn_number(v / PERIODS[period])
            bits.append(lang.pick(
                vi=f"{name} {vn_number(v)} {unit} mỗi năm ≈ khoảng {per_period} {unit} mỗi {period}",
                ko=f"{name} 연간 {lang.with_unit(vn_number(v), unit)} ≈ {PERIODS_KO[period]}에 약"
                   f" {lang.with_unit(per_period, unit)}"))
        elif per_capita_ton and v > 0:
            kg_day = vn_number(v * 1000.0 / 365.0)
            bits.append(lang.pick(
                vi=f"{name} {vn_number(v)} tấn mỗi năm ≈ khoảng {kg_day} kg mỗi ngày",
                ko=f"{name} 연간 {vn_number(v)}톤 ≈ 하루 약 {kg_day}kg"))
        elif pure_alcohol and v > 0:
            # 1 lon bia 330ml (5% cồn) chứa 0,0165 lít cồn nguyên chất; 1 năm = 52,14 tuần
            cans_week = vn_number(v / (0.0165 * 52.1429))
            bits.append(lang.pick(
                vi=f"{name} {vn_number(v)} lít cồn nguyên chất/năm ≈ khoảng {cans_week} lon bia 330ml (5% cồn) mỗi tuần",
                ko=f"{name} 연간 {vn_number(v)}L ≈ 일주일에 맥주(330ml·5도) 약 {cans_week}캔"))
    return f"{relate_header()} " + "; ".join(bits) + "." if bits else ""


def province_anomaly_beats(table: dict, nm: dict, rank: dict, unit: str, region: str, hubs: tuple) -> list:
    """Điểm dị biệt địa phương tính sẵn cho bản đồ tỉnh ("vn" 34 tỉnh | "kr" 17 시도):
    1. Ngoại lệ ngoài đô thị lớn (`hubs`: Hà Nội/TP.HCM | 서울/경기/인천 = 수도권) lọt nhóm 3 nơi dẫn đầu;
    2. Hai tỉnh giáp ranh trên bản đồ nhưng trái ngược mạnh nhất (tỷ số >= 1,6 lần hoặc >= 5 điểm %).

    Câu "dẫn đầu không phải đô thị lớn mà là X" ngầm nói người xem chờ đô thị lớn đứng đầu -> chỉ viết khi có một đô thị
    lớn thật sự ở nhóm đầu (hạng <= max(3, n/4)). Không thì là so sánh rỗng (sinh suất: 서울 đứng CHÓT, ai cũng biết)."""
    from ..render.geo import neighbors
    out = []
    pct = unit.startswith("%")
    order = sorted(table, key=lambda c: -table[c])
    hub_names = [nm[h] for h in hubs if h in nm]
    best_hub = min((rank[h] for h in hubs if h in rank), default=None)
    near_top = best_hub is not None and best_hub <= max(3, len(table) // 4)
    non_hub = next((c for c in order[:3] if c not in hubs), None) if near_top else None
    if non_hub:
        val_s = _fmt(table[non_hub], unit)
        if rank[non_hub] == 1:
            out.append(lang.pick(
                vi=f"dẫn đầu cả nước không phải {' hay '.join(hub_names)} mà là {nm[non_hub]} ({val_s})",
                ko=f"수도권({'·'.join(hub_names)})이 아닌 {_k(nm[non_hub], '이/가')} 1위({val_s})"))
        else:
            beaten = [nm[h] for h in hubs if h in rank and rank[h] > rank[non_hub]]
            if beaten:
                out.append(lang.pick(
                    vi=f"ngoài hai đô thị lớn, {nm[non_hub]} đứng hạng {rank[non_hub]} ({val_s}),"
                       f" cao hơn {' và '.join(beaten)}",
                    ko=f"{_k(nm[non_hub], '은/는')} {rank[non_hub]}위({val_s})로 {', '.join(beaten)}보다 높음"))
    adj = neighbors(region)
    best_pair = None
    for a in sorted(adj):                 # duyệt theo thứ tự cố định: ngang điểm thì lần chạy nào cũng chọn cùng một cặp
        if a not in table:
            continue
        for b in sorted(adj[a]):
            if b not in table or table[a] <= table[b]:
                continue
            if pct:
                diff = round(shown_value(table[a]) - shown_value(table[b]), 6)
                if diff >= 5.0 and (best_pair is None or diff > best_pair[0]):
                    best_pair = (diff, a, b)
            elif table[b] > 0:
                ratio = table[a] / table[b]
                if 1.6 <= ratio <= MAX_RATIO and (best_pair is None or ratio > best_pair[0]):
                    best_pair = (ratio, a, b)
    if best_pair:
        metric, hi, lo = best_pair
        hi_s, lo_s = _fmt(table[hi], unit), _fmt(table[lo], unit)
        if pct:
            out.append(lang.pick(
                vi=f"hai nơi giáp ranh chênh mạnh nhất: {nm[hi]} ({hi_s}) hơn {nm[lo]} ({lo_s})"
                   f" {vn_number(metric)} điểm phần trăm",
                ko=f"맞닿은 지역 최대 격차: {nm[hi]}({hi_s}), 인접한 {nm[lo]}({lo_s})보다 {vn_number(metric)}%p 높음"))
        else:
            out.append(lang.pick(
                vi=f"hai nơi giáp ranh chênh mạnh nhất: {nm[hi]} ({hi_s}) gấp {vn_number(metric)} lần"
                   f" {nm[lo]} ({lo_s})",
                ko=f"맞닿은 지역 최대 격차: {nm[hi]}({hi_s}), 인접한 {nm[lo]}({lo_s})의 {vn_number(metric)}배"))
    return out


def _milestones(lo: float, hi: float, pct: bool) -> list:
    if pct:
        return [m for m in (25, 50, 75, 90) if lo < m < hi]
    out, k = [], -3
    while 10 ** k <= max(abs(hi), 1e-9) * 10 and k < 16:
        out += [m * 10 ** k for m in (1, 2, 5) if lo < m * 10 ** k < hi]
        k += 1
    return sorted(set(out))


def _fmt(v: float, unit: str) -> str:
    return (f"{vn_number(v)}%" if unit.startswith("%") else lang.with_unit(vn_number(v), unit))


def _k(word: str, pair: str) -> str:
    """Trợ từ tiếng Hàn (src/lang.josa) — chỉ dùng trong bản ko của lang.pick."""
    return lang.josa(word, pair)


def story_beats(named: dict, focus: list, unit: str, step: int = 5) -> list:
    """Những điều ĐÁNG KỂ có thật trong bảng, tính bằng code -> các dòng điểm nhấn.

    named: {tên: [(năm, giá trị)] tăng dần theo năm} (chuỗi theo NĂM đầy đủ); focus: tên cần kể kỹ,
    tên đầu là "ta" (Việt Nam). Gồm: năm hai nước vượt nhau, khoảng cách đầu–cuối, đỉnh/đáy nằm
    GIỮA chuỗi, giai đoạn `step` năm thay đổi nhanh nhất, và mốc tròn lớn nhất vừa vượt qua."""
    pct = unit.startswith("%")
    names = [n for n in focus if len(named.get(n) or []) >= 2]
    if not names:
        return []
    out = []
    a = names[0]
    da = dict(named[a])
    if len(names) > 1:
        b = names[1]
        db = dict(named[b])
        common = sorted(set(da) & set(db))
        crosses = []
        for y0, y1 in zip(common, common[1:]):
            s0, s1 = da[y0] - db[y0], da[y1] - db[y1]
            if s0 and s1 and (s0 > 0) != (s1 > 0):
                lead, other = (a, b) if s1 > 0 else (b, a)
                vals = f"{lead} {_fmt(dict(named[lead])[y1], unit)}, {other} {_fmt(dict(named[other])[y1], unit)}"
                crosses.append(lang.pick(vi=f"Năm {y1}: {lead} vượt {other} ({vals})",
                                         ko=f"{y1}년: {_k(lead, '이/가')} {_k(other, '을/를')} 앞지름 ({vals})"))
        out += crosses[:1] + crosses[-1:] if len(crosses) > 1 else crosses
        if len(common) >= 2:
            y0, y1 = common[0], common[-1]
            if pct:
                g0 = round(shown_value(da[y0]) - shown_value(db[y0]), 6)
                g1 = round(shown_value(da[y1]) - shown_value(db[y1]), 6)
                if abs(abs(g1) - abs(g0)) >= 3:
                    side = lambda g: lang.pick(
                        vi=f"{a} {'hơn' if g > 0 else 'kém'} {b} {vn_number(abs(g))} điểm phần trăm",
                        ko=f"{_k(a, '이/가')} {b}보다 {vn_number(abs(g))}%p {'높음' if g > 0 else '낮음'}")
                    out.append(lang.pick(vi=f"Khoảng cách: năm {y0} {side(g0)}; năm {y1} {side(g1)}",
                                         ko=f"격차: {y0}년 {side(g0)}; {y1}년 {side(g1)}"))
            elif min(da[y0], db[y0], da[y1], db[y1]) > 0:
                r = lambda y: (max(da[y], db[y]) / min(da[y], db[y]), a if da[y] >= db[y] else b,
                               b if da[y] >= db[y] else a)
                (r0, h0, l0), (r1, h1, l1) = r(y0), r(y1)
                if r0 >= 1.2 or r1 >= 1.2:
                    if h0 != h1 or abs(r1 - r0) / max(r0, r1) >= 0.2:
                        out.append(lang.pick(
                            vi=f"Khoảng cách: năm {y0} {h0} gấp {vn_number(r0)} lần {l0};"
                               f" năm {y1} {h1} gấp {vn_number(r1)} lần {l1}",
                            ko=f"격차: {y0}년 {_k(h0, '은/는')} {l0}의 {vn_number(r0)}배;"
                               f" {y1}년 {_k(h1, '은/는')} {l1}의 {vn_number(r1)}배"))
    for n in names[:2]:
        s = named[n]
        ys = [v for _, v in s]
        top = max(range(len(s)), key=lambda i: ys[i])
        low = min(range(len(s)), key=lambda i: ys[i])
        if 0 < top < len(s) - 1 and ys[top] > 0 and ys[-1] < 0.95 * ys[top]:
            out.append(lang.pick(
                vi=f"Đỉnh của {n}: năm {s[top][0]} ({_fmt(ys[top], unit)}); năm {s[-1][0]} còn {_fmt(ys[-1], unit)}",
                ko=f"{n} 최고치: {s[top][0]}년({_fmt(ys[top], unit)}); {s[-1][0]}년에는 {_fmt(ys[-1], unit)}"))
        if 0 < low < len(s) - 1 and ys[low] >= 0 and ys[-1] > 1.05 * ys[low] and ys[0] > 1.05 * ys[low]:
            # "tăng lên", không "hồi lên": với bụi mịn, tử vong... tăng là XẤU — câu chữ phải trung tính
            out.append(lang.pick(
                vi=f"Đáy của {n}: năm {s[low][0]} ({_fmt(ys[low], unit)}), rồi tăng lên"
                   f" {_fmt(ys[-1], unit)} năm {s[-1][0]}",
                ko=f"{n} 최저치: {s[low][0]}년({_fmt(ys[low], unit)}), 이후 {s[-1][0]}년"
                   f" {_fmt(ys[-1], unit)}까지 증가"))
    s = named[a]
    first, last = s[0][1], s[-1][1]
    up = last > first
    # Giai đoạn `step` năm đổi nhanh nhất THEO CHIỀU CHÍNH của chuỗi: tỷ lệ % đo bằng điểm phần trăm,
    # số khác đo bằng TỶ SỐ (GDP tăng theo cấp số nhân: đo mức tăng tuyệt đối thì giai đoạn cuối luôn
    # "nhanh nhất" — vô vị, và Kiểm chứng 19/11 bắt đúng: model đọc thành "tăng trưởng nhanh nhất")
    windows = [(y, v, da[y + step]) for y, v in s if y + step in da]
    if not pct:
        windows = [w for w in windows if w[1] > 0 and w[2] > 0]
    speed = (lambda w: w[2] - w[1]) if pct else (lambda w: w[2] / w[1])
    windows = [w for w in windows if (speed(w) > (0 if pct else 1)) == up and speed(w) != (0 if pct else 1)]
    if windows and len(s) >= 3 and s[-1][0] - s[0][0] >= 2 * step:
        y, v, w = (max if up else min)(windows, key=speed)
        many = not pct and up and w / v >= 1.5
        out.append(lang.pick(
            vi=f"Giai đoạn {a} {'tăng' if up else 'giảm'} nhanh nhất: {y}–{y + step}, từ {_fmt(v, unit)}"
               f" {'lên' if up else 'xuống'} {_fmt(w, unit)}" + (f" (gấp {vn_number(w / v)} lần)" if many else ""),
            ko=f"{a} 가장 빠른 {'증가' if up else '감소'} 구간: {y}–{y + step}년, {_fmt(v, unit)} → {_fmt(w, unit)}"
               + (f" ({vn_number(w / v)}배)" if many else "")))
    crossed = []
    for m in _milestones(min(first, last), max(first, last), pct):
        for (y0, v0), (y1, v1) in zip(s, s[1:]):
            if (up and v0 < m <= v1) or (not up and v0 > m >= v1):
                crossed.append((m, y1))
                break
    if crossed:
        m, y = crossed[-1] if up else crossed[0]
        out.append(lang.pick(vi=f"{a} {'vượt' if up else 'xuống dưới'} mốc {_fmt(m, unit)} vào năm {y}",
                             ko=f"{y}년 {a} {_fmt(m, unit)} {'돌파' if up else '아래로 하락'}"))
    # Cả chặng, kèm số năm và tỷ số TÍNH SẴN: model mạnh hơn hay tự tính (515 - 347 = 168, "gấp 12 lần"
    # khi thật là 12,6) — đúng hay sai thì cổng chống bịa số cũng không kiểm được (19/11/2026)
    y0, y1 = s[0][0], s[-1][0]
    if y1 > y0 and first != last:
        bit = lang.pick(vi=f"Sau {y1 - y0} năm ({y0}–{y1}): {a} từ {_fmt(first, unit)} {'lên' if up else 'xuống'}"
                           f" {_fmt(last, unit)}",
                        ko=f"{y1 - y0}년 동안({y0}–{y1}): {a} {_fmt(first, unit)} → {_fmt(last, unit)}")
        if pct:
            d = vn_number(abs(round(shown_value(last) - shown_value(first), 6)))
            bit += lang.pick(vi=f", {'tăng' if up else 'giảm'} {d} điểm phần trăm",
                             ko=f", {d}%p {'증가' if up else '감소'}")
        elif first > 0 and last > 0:
            r = last / first
            bit += (lang.pick(vi=f", gấp {vn_number(r)} lần", ko=f", {vn_number(r)}배") if r >= 1.5
                    else lang.pick(vi=f", còn {vn_number(100 * r)}% mức năm {y0}",
                                   ko=f", {y0}년의 {vn_number(100 * r)}% 수준") if r <= 0.67 else "")
        out.append(bit)
    return out


MAX_RATIO = 1000.0


def ratio_phrase(hi_name: str, hi: float, lo_name: str, lo: float, min_ratio: float = 1.5) -> str:
    """"A gấp N lần B" tính sẵn (hai giá trị dương, tỷ số đủ lớn để đáng nói) — hoặc ""."""
    # Trần 1.000 lần: bên nhỏ gần bằng 0 cho tỷ số vô nghĩa (ca thật 20/11, kênh Hàn: "한국은 그린란드의 120,101배"
    # — rừng Greenland ~0%); người xem không hiểu được, và model sẽ đọc nguyên con số đó lên
    if hi > 0 and lo > 0 and min_ratio <= hi / lo <= MAX_RATIO:
        return lang.pick(vi=f"{hi_name} gấp {vn_number(hi / lo)} lần {lo_name}",
                         ko=f"{_k(hi_name, '은/는')} {lo_name}의 {vn_number(hi / lo)}배")
    return ""


def trim_leading(*series, share: float = 0.001) -> tuple:
    """Bỏ các năm đầu mà MỌI chuỗi còn gần bằng 0 (dưới 0,1% giá trị lớn nhất): thuê bao di động
    1960-1985 toàn số 0, câu chuyện phải bắt đầu từ năm có số thật. Ca thật #30 (video #7): câu
    "Nhìn lại năm 1960, cả Việt Nam và Hàn Quốc đều ghi nhận 0 thuê bao" là chỗ người xem bỏ đi.
    Ngưỡng thấp có chủ ý: GDP đầu người Hàn Quốc 1960 (159 USD, 0,4% mức 2025) là chuyện đáng kể."""
    peak = max((abs(v) for s in series for _, v in s), default=0)
    start = min((y for s in series for y, v in s if abs(v) >= share * peak), default=None) if peak else None
    if start is None:
        return series
    return tuple([p for p in s if p[0] >= start] for s in series)


def beats_lines(beats: list) -> list:
    return [beats_header()] + [f"• {b}." for b in beats] if beats else []


def race_lines(series: dict, years: list, focus: list, unit: str = None) -> list:
    """Phần thân tóm tắt của một "cuộc đua": xếp hạng năm đầu/năm cuối, dòng "ai vượt ai"
    cho các đối tượng trọng tâm, điểm nhấn (giai đoạn leo hạng mạnh nhất; có `unit` thì thêm điểm
    nhấn về số liệu — story_beats), rồi bảng theo năm.
    series: {tên: [(năm, giá trị), ...]}; years: mốc năm (mọi tên đều có số); focus: tên cần kể kỹ."""
    at = {n: dict(s) for n, s in series.items()}
    y0, y1 = years[0], years[-1]
    first = ranking({n: at[n][y0] for n in series})
    last = ranking({n: at[n][y1] for n in series})

    def rank_line(y, order):
        return lang.pick(vi=f"Xếp hạng năm {y}: ", ko=f"{y}년 순위: ") + "; ".join(
            f"{k + 1}. {n} {vn_number(at[n][y])}" for k, n in enumerate(order)) + "."
    lines = [rank_line(y0, first), rank_line(y1, last)]
    for n in focus:
        if n not in series:
            continue
        r0, r1 = first.index(n) + 1, last.index(n) + 1
        passed = [m for m in first[:r0 - 1] if last.index(m) > r1 - 1]       # trước ở trên, sau ở dưới
        lost = [m for m in first[r0:] if last.index(m) < r1 - 1]             # trước ở dưới, sau ở trên
        line = lang.pick(vi=f"{n}: hạng {r0} năm {y0}, hạng {r1} năm {y1}", ko=f"{n}: {y0}년 {r0}위, {y1}년 {r1}위")
        if passed:
            line += lang.pick(vi=" — vượt ", ko=" — 앞지른 상대: ") + ", ".join(passed)
        if lost:
            line += ("; " if passed else " — ") + lang.pick(vi="bị vượt bởi ", ko="추월당한 상대: ") + ", ".join(lost)
        lines.append(line + ".")
    beats = story_beats(series, [n for n in focus if n in series], unit) if unit is not None else []
    for n in focus:                       # giai đoạn leo (hoặc tụt) hạng mạnh nhất giữa hai mốc liền nhau
        if n not in series or len(years) < 3:
            continue
        ranks = [ranking({m: at[m][y] for m in series}).index(n) + 1 for y in years]
        k = max(range(len(years) - 1), key=lambda i: abs(ranks[i] - ranks[i + 1]))
        if ranks[k] != ranks[k + 1]:
            verb = "leo" if ranks[k + 1] < ranks[k] else "tụt"
            beats.append(lang.pick(
                vi=f"Giai đoạn {n} {verb} hạng mạnh nhất: {years[k]}–{years[k + 1]}, từ hạng"
                   f" {ranks[k]} {'lên' if verb == 'leo' else 'xuống'} hạng {ranks[k + 1]}",
                ko=f"{n} 순위가 가장 크게 {'상승' if verb == 'leo' else '하락'}한 구간: {years[k]}–{years[k + 1]}년,"
                   f" {ranks[k]}위 → {ranks[k + 1]}위"))
    for n in focus:                       # bên dẫn đầu gấp bao nhiêu lần — tính sẵn cho năm đầu, năm cuối
        if n not in series:
            continue
        lead = lang.pick(vi="(dẫn đầu)", ko="(1위)")
        bits = [lang.pick(vi=f"năm {y}: {r}", ko=f"{y}년: {r}") for y, order in ((y0, first), (y1, last))
                for r in [ratio_phrase(f"{order[0]} {lead}", at[order[0]][y], n, at[n][y])] if r and order[0] != n]
        if bits:
            beats.append("; ".join(bits))
    lines += beats_lines(beats)
    for n in sorted(series, key=lambda n: -at[n][y1]):
        lines.append(series_line(n, [(y, at[n][y]) for y in years]))
    return lines
