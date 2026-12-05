"""Ý tưởng "MỘT TỈNH NGANG CẢ MỘT NƯỚC" (05/12/2026, Du duyệt phương án trong docs/GRDP_SOURCES.md).

Quy mô kinh tế (GRDP danh nghĩa) của từng tỉnh quy ra USD theo ĐÚNG hệ số World Bank dùng cho GDP của nước đó (GDP nội
tệ / GDP USD, cùng năm), đặt cạnh GDP USD danh nghĩa của các nước QUEN THUỘC với người xem (`comparators` trong cấu hình).
Nước gần nhất trong ±`tolerance` (10%) thành cặp "tương đương". Code tính sẵn mọi con số và mọi cặp; model chỉ kể, và cổng
`pair_problems` chặn câu "tỉnh ≈ nước" không có trong bảng.

- Kênh Việt: 34 tỉnh, thành phố — assets/data/vn_grdp.json (tools/build_vn_grdp.py: Niên giám thống kê, GRDP bình quân
  đầu người x dân số trung bình; chuỗi 34 tỉnh theo địa giới mới do Cục Thống kê tính lại 2020-2025).
- Kênh Hàn: 17 시도 — KOSIS DT_1C91 (명목, 지역내총생산(시장가격), 백만원). `min_year` giữ nguồn im lặng tới khi có năm
  đủ mới (Du 05/12/2026: chờ 2025년 지역소득(잠정), dự kiến 29/12/2026).
Năm tham chiếu chung = năm mới nhất có ĐỦ số mọi tỉnh + hệ số quy đổi của nước nhà + GDP USD của >= MIN_COMPARATORS nước
đem so. Không bao giờ ghép năm khác nhau. Không dùng PPP: hệ số PPP là của cả nước, áp cho từng tỉnh là bỏ qua chênh lệch
giá giữa các vùng.

Mỗi ngày `per_day` ý tưởng, mỗi ý tưởng xoay quanh MỘT tỉnh có cặp (tỉnh lớn trước, tối đa `top` tỉnh mỗi năm số liệu);
khoá xoay vòng (datatable.url_key) là nhóm "grdp" + mã tỉnh-năm.
"""
import json
import logging
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from .. import lang

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
VN_FILE = ROOT / "assets" / "data" / "vn_grdp.json"
KR_ORG, KR_TBL = "101", "DT_1C91"
KR_ITEM, KR_ACTIVITY = "명목", "지역내총생산(시장가격)"
KR_URL = "https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1C91"
WB_USD, WB_LCU = "NY.GDP.MKTP.CD", "NY.GDP.MKTP.CN"
HOME = {"vi": "VNM", "ko": "KOR"}
TOLERANCE = 0.10            # "ngang nhau" = lệch không quá 10% (Du duyệt 05/12/2026)
MIN_COMPARATORS = 10        # năm nào World Bank có GDP USD của ít nhất chừng này nước đem so mới dùng
TOP = 6                     # mỗi năm số liệu chỉ làm cho chừng này tỉnh lớn nhất có cặp (tránh chuỗi video cùng một bản đồ)
OTHER_PAIRS = 3
GRDP_TABLE = "Quy mô kinh tế từng tỉnh và từng nước năm"
GRDP_TABLE_KO = "시도·국가별 경제 규모"
_KEY = re.compile(r"#grdp=([^#]+)$")


# ------------------------------------------------------------------ số liệu
def vn_data() -> dict:
    """{"hist": {mã tỉnh: {năm: GRDP đồng}}, "national": {năm: đồng}, "status": {năm: "sơ bộ"|...}, "url", "source"}."""
    d = json.loads(VN_FILE.read_text(encoding="utf-8"))

    def totals(pc: dict, pop: dict) -> dict:     # triệu đồng/người x nghìn người
        return {int(y): v * 1e6 * pop[y] * 1e3 for y, v in pc.items() if y in pop}
    return {"hist": {c: totals(pc, d["population"].get(c, {})) for c, pc in d["per_capita"].items()},
            "national": totals(d["national"]["per_capita"], d["national"]["population"]),
            "status": {int(y): s for y, s in (d.get("status") or {}).items()},
            "url": d["url"], "source": d["source"]}


def kr_data(today: date = None) -> dict:
    """Cùng khuôn với vn_data, từ KOSIS (cần KOSIS_API_KEY). Năm mới nhất của 지역소득 luôn là số 잠정."""
    from . import kosis
    if not kosis.api_key():
        return None
    end = (today or date.today()).year
    dims = kosis.table_meta(KR_ORG, KR_TBL)
    item = next(i for i, n in dims["ITEM"] if n == KR_ITEM)
    region, act_dim = kosis.find_dim(dims, "서울특별시"), kosis.find_dim(dims, KR_ACTIVITY)
    act = next(i for i, n in dims[act_dim] if n == KR_ACTIVITY)
    rows = kosis.fetch_table(KR_ORG, KR_TBL, dims, {region: "ALL", act_dim: act}, end - 7, end, item)
    series, national = kosis._province_series(kosis.by_dimension(rows, dims, region))
    hist = {c: {y: v * 1e6 for y, v in s} for c, s in series.items()}       # 백만원 -> 원
    years = sorted({y for h in hist.values() for y in h})
    return {"hist": hist, "national": {y: v * 1e6 for y, v in (national or [])},
            "status": {years[-1]: "잠정"} if years else {}, "url": KR_URL,
            "source": "KOSIS (국가데이터처) 지역소득 — 시도별 지역내총생산(명목), DT_1C91"}


def wb_series(code: str, isos: list, start: int) -> dict:
    """{iso: {năm: giá trị}} từ World Bank."""
    from .worldbank import fetch_series
    return {c: dict(s) for c, s in fetch_series(code, isos, start).items() if s}


# ------------------------------------------------------------------ tính toán thuần (có test)
def conversion(home_lcu: dict, home_usd: dict) -> dict:
    """{năm: nội tệ / 1 USD} = GDP nội tệ / GDP USD của World Bank — đúng hệ số World Bank dùng khi đổi GDP ra USD (2024:
    24.164,9 đồng và 1.363,4 won, trùng tỷ giá chính thức PA.NUS.FCRF; Việt Nam 2025 thiếu PA.NUS.FCRF nhưng vẫn tính
    được từ hai GDP)."""
    return {y: home_lcu[y] / home_usd[y] for y in home_lcu if y in home_usd and home_usd[y]}


def pick_year(hist: dict, rate: dict, usd: dict, comparators: list, min_year: int = 0):
    """Năm mới nhất có số của MỌI tỉnh + hệ số quy đổi + GDP USD của >= MIN_COMPARATORS nước đem so."""
    years = set.intersection(*(set(h) for h in hist.values())) if hist else set()
    ok = [y for y in years if y >= min_year and y in rate
          and sum(1 for c in comparators if y in usd.get(c, {})) >= min(MIN_COMPARATORS, len(comparators))]
    return max(ok) if ok else None


def nearest(value: float, pool: dict, tolerance: float = TOLERANCE):
    """(mã nước, GDP USD) gần `value` nhất trong ±tolerance, hoặc None."""
    best = min(pool.items(), key=lambda kv: abs(kv[1] - value), default=None)
    if best and abs(best[1] - value) <= tolerance * max(best[1], value):
        return best
    return None


def neighbors(value: float, pool: dict, skip: str = None) -> tuple:
    """(nước LỚN hơn gần nhất, nước NHỎ hơn gần nhất) trong pool — mỗi bên (mã, GDP) hoặc None."""
    above = [(c, v) for c, v in pool.items() if v > value and c != skip]
    below = [(c, v) for c, v in pool.items() if v < value and c != skip]
    return (min(above, key=lambda kv: kv[1], default=None), max(below, key=lambda kv: kv[1], default=None))


def candidates(hist: dict, year: int, rate: float, pool: dict, tolerance: float = TOLERANCE, top: int = TOP) -> list:
    """[(mã tỉnh, GRDP USD, (mã nước, GDP USD))] — tỉnh lớn trước, chỉ tỉnh có nước ngang hàng, tối đa `top` tỉnh đầu
    bảng quy mô (không phải `top` cặp: tỉnh nhỏ ghép với nước nhỏ ít người biết thì không đáng một video)."""
    sized = sorted(((c, h[year] / rate) for c, h in hist.items() if year in h), key=lambda cv: -cv[1])[:top]
    out = []
    for code, usd in sized:
        match = nearest(usd, pool, tolerance)
        if match:
            out.append((code, usd, match))
    return out


def key_of(code: str, year: int) -> str:
    return f"{quote(code, safe='')}-{year}"


# ------------------------------------------------------------------ tóm tắt
def _scale() -> tuple:
    """(hệ số chia USD, đơn vị) theo kênh: tỷ USD | 억 달러."""
    return (1e9, "tỷ USD") if lang.code() != "ko" else (1e8, "억 달러")


def build_idea(data: dict, year: int, rate: dict, usd: dict, home: str, pick: tuple, others: list,
               tolerance: float = TOLERANCE) -> dict:
    """Một ý tưởng cho tỉnh `pick` = (mã, GRDP USD, (nước, GDP USD))."""
    from ..render.geo import display_name
    from .datatable import (GSO_SOURCE, KOSIS_SOURCE, REGION_TABLE_KO, REGION_TABLE_VI, beats_lines, ranks_desc,
                            ratio_phrase, region_table_line, series_line, vn_number)
    ko = lang.code() == "ko"
    div, unit = _scale()
    hist, r = data["hist"], rate[year]
    prov_usd = {c: h[year] / r for c, h in hist.items() if year in h}
    rank = ranks_desc(prov_usd)
    n = len(prov_usd)
    nm = {c: display_name(c) for c in prov_usd}
    code, p_usd, (iso, c_usd) = pick
    P, C, home_name = nm[code], display_name(iso), display_name(home)
    v = lambda x: vn_number(x / div)
    status = data["status"].get(year, "")
    st = f" ({status})" if status else ""
    nat_lcu = data["national"].get(year) or sum(h[year] for h in hist.values() if year in h)
    share = 100 * hist[code][year] / nat_lcu
    diff = 100 * abs(p_usd - c_usd) / max(p_usd, c_usd)
    home_usd = usd.get(home, {}).get(year)
    pool = {c: s[year] for c, s in usd.items() if c != home and year in s}
    above, below = neighbors(p_usd, pool, skip=iso)
    order = sorted(prov_usd, key=lambda c: -prov_usd[c])
    lcu_txt = (lang.pick(vi=f"{vn_number(hist[code][year] / 1e12)} nghìn tỷ đồng",
                         ko=f"{vn_number(hist[code][year] / 1e12)}조원"))
    rate_txt = vn_number(r)
    if not ko:
        lines = [
            f"Chỉ số: quy mô kinh tế — tổng sản phẩm trên địa bàn (GRDP) của 34 tỉnh, thành phố Việt Nam đặt cạnh GDP"
            f" của các nước, giá hiện hành, {unit}. Năm {year}{st}.",
            f"Nguồn: {data['source']}; GDP các nước: World Bank ({WB_USD}).",
            f"Cách tính: GRDP = GRDP bình quân đầu người x dân số trung bình (Cục Thống kê không công bố riêng quy mô theo"
            f" tỉnh); quy ra USD theo tỷ giá bình quân năm {year} mà World Bank dùng cho GDP Việt Nam ({rate_txt} đồng/USD)"
            " — cùng cách đổi GDP các nước nên so được với nhau. Giá hiện hành (danh nghĩa), không phải sức mua tương"
            " đương. Lời đọc nói rõ năm và \"ước tính\" khi số là ước tính.",
        ]
        if home_usd:
            lines.append(f"Năm {year} cả nước (Việt Nam): GDP {v(home_usd)} {unit}.")
        lines += [
            f"{P} năm {year}: {v(p_usd)} {unit} ({lcu_txt}) — hạng {rank[code]}/{n} về quy mô, bằng {vn_number(share)}%"
            " cả nước.",
            f"{P} năm {year} ({v(p_usd)} {unit}) tương đương {C} năm {year} ({v(c_usd)} {unit}): ngang cả nền kinh tế"
            f" {C} — chênh {vn_number(diff)}%.",
        ]
        for oc, ou, (oi, ov) in others:
            lines.append(f"{nm[oc]} năm {year} ({v(ou)} {unit}) tương đương {display_name(oi)} năm {year} ({v(ov)}"
                         f" {unit}).")
        lines.append(f"Quy mô năm {year} ({unit}), 5 tỉnh, thành phố lớn nhất: "
                     + "; ".join(f"{rank[c]}. {nm[c]} {v(prov_usd[c])}" for c in order[:5])
                     + f"; nhỏ nhất: {nm[order[-1]]} {v(prov_usd[order[-1]])} (hạng {n}).")
        beats = [f"{P} lớn hơn cả nền kinh tế {display_name(below[0])} ({v(below[1])} {unit})" if below else "",
                 f"{P} còn nhỏ hơn {display_name(above[0])} ({v(above[1])} {unit})" if above else "",
                 ratio_phrase(nm[order[0]], prov_usd[order[0]], nm[order[-1]], prov_usd[order[-1]], 2.0)]
    else:
        lines = [
            f"지표: 경제 규모 — 17개 시도 지역내총생산(GRDP, 명목)과 각국 GDP 비교, {unit}. 기준 연도 {year}{st}.",
            f"출처: {data['source']}; 각국 GDP: 세계은행({WB_USD}).",
            f"계산: {year}년 세계은행이 한국 GDP 환산에 쓴 연평균 환율({rate_txt}원/달러)로 달러 환산 — 각국 GDP와 같은 방식이라"
            " 비교 가능. 명목 기준(구매력평가 아님). 내레이션에서 연도와 \"잠정\"을 밝힐 것.",
        ]
        if home_usd:
            lines.append(f"{year}년 전국(한국) GDP: {v(home_usd)}{unit}.")
        lines += [
            f"{P} {year}년: {v(p_usd)}{unit}({lcu_txt}) — 경제 규모 17개 시도 중 {rank[code]}위, 전국의"
            f" {vn_number(share)}%.",
            f"{year}년 같은 수준: {P} {v(p_usd)}{unit} ≈ {C} {v(c_usd)}{unit} (차이 {vn_number(diff)}%).",
        ]
        for oc, ou, (oi, ov) in others:
            lines.append(f"{year}년 같은 수준: {nm[oc]} {v(ou)}{unit} ≈ {display_name(oi)} {v(ov)}{unit}.")
        lines.append(f"{year}년 경제 규모({unit}) 상위 5개 시도: "
                     + "; ".join(f"{rank[c]}위 {nm[c]} {v(prov_usd[c])}" for c in order[:5])
                     + f"; 최하위: {nm[order[-1]]} {v(prov_usd[order[-1]])}.")
        beats = [f"{P}보다 바로 작은 나라: {display_name(below[0])} {v(below[1])}{unit}" if below else "",
                 f"{P}보다 바로 큰 나라: {display_name(above[0])} {v(above[1])}{unit}" if above else "",
                 ratio_phrase(nm[order[0]], prov_usd[order[0]], nm[order[-1]], prov_usd[order[-1]], 2.0)]
    lines += beats_lines([b for b in beats if b])
    # chuỗi theo năm (USD, tỷ giá của TỪNG năm) của tỉnh + nước ngang hàng -> biểu đồ đường; cổng so sánh đọc lại
    years = [y for y in sorted(hist[code]) if y in rate and y in usd.get(iso, {}) and y <= year]
    if len(years) >= 2:
        lines.append(series_line(P, [(y, hist[code][y] / rate[y] / div) for y in years]))
        lines.append(series_line(C, [(y, usd[iso][y] / div) for y in years]))
    lines.append(region_table_line(year, {nm[c]: u / div for c, u in prov_usd.items()},
                                   home_usd / div if home_usd else None,
                                   marker=REGION_TABLE_KO if ko else REGION_TABLE_VI, unit=unit if ko else None))
    # bảng cho cổng pair_problems: mọi tỉnh + mọi nước đem so (cùng năm, cùng đơn vị)
    named = {**{nm[c]: u for c, u in prov_usd.items()}, **{display_name(c): u for c, u in pool.items()}}
    if home_usd:
        named[home_name] = home_usd
    body = "; ".join(f"{k} {v(u)}" for k, u in sorted(named.items(), key=lambda kv: -kv[1]))
    tol = vn_number(100 * tolerance)
    lines.append(lang.pick(
        vi=f"{GRDP_TABLE} {year} ({unit}; ngang = lệch ≤ {tol}%; máy dùng để kiểm câu so sánh): {body}.",
        ko=f"{GRDP_TABLE_KO} {year} ({unit}; 같은 수준 = 차이 ≤ {tol}%; 비교 문장 검사용): {body}."))
    title = lang.pick(
        vi=f"Kinh tế {P} năm {year} ngang cả nước {C} — bản đồ quy mô kinh tế 34 tỉnh, thành phố Việt Nam",
        ko=f"{P} 경제 규모, {C} 전체와 맞먹는다 — {year}년 17개 시도 GRDP 지도")
    return {"title": title, "summary": "\n".join(lines),
            "url": f"{data['url']}#grdp={key_of(code, year)}",
            "source": KOSIS_SOURCE if ko else GSO_SOURCE, "lang": lang.code()}


# ------------------------------------------------------------------ nguồn ý tưởng
def fetch_grdp(cfg: dict, today: date = None) -> list:
    """Mỗi ngày `per_day` ý tưởng (tỉnh chưa dùng trước, tỉnh lớn trước). Lỗi mạng / thiếu số -> [] (không sập)."""
    from datetime import timedelta
    from .datatable import REVIVE_DAYS
    cfg = cfg or {}
    per_day = int(cfg.get("per_day", 0) or 0)
    code_lang = lang.code()
    home = HOME.get(code_lang)
    comparators = [c for c in cfg.get("comparators") or [] if c != home]
    if per_day <= 0 or not home or not comparators:
        return []
    today = today or date.today()
    try:
        data = vn_data() if code_lang == "vi" else kr_data(today)
        if not data or not data["hist"]:
            return []
        start = min(y for h in data["hist"].values() for y in h)
        usd = wb_series(WB_USD, [home] + comparators, start)
        lcu = wb_series(WB_LCU, [home], start)
    except Exception as exc:
        log.warning("Nguồn GRDP lỗi: %s", exc)
        return []
    rate = conversion(lcu.get(home, {}), usd.get(home, {}))
    tolerance = float(cfg.get("tolerance", TOLERANCE))
    year = pick_year(data["hist"], rate, usd, comparators, int(cfg.get("min_year", 0) or 0))
    if year is None:
        log.info("GRDP: chưa có năm đủ số (min_year %s)", cfg.get("min_year"))
        return []
    pool = {c: s[year] for c, s in usd.items() if c != home and year in s}
    cands = candidates(data["hist"], year, rate[year], pool, tolerance, int(cfg.get("top", TOP)))
    used = cfg.get("used") or {}
    cutoff = (today - timedelta(days=REVIVE_DAYS)).isoformat()
    fresh = [c for c in cands if key_of(c[0], year) not in used]
    stale = sorted((c for c in cands if str(used.get(key_of(c[0], year), ""))[:10] < cutoff
                    and key_of(c[0], year) in used), key=lambda c: str(used[key_of(c[0], year)]))
    items = []
    for pick in (fresh + stale)[:per_day]:
        others = [c for c in cands if c[0] != pick[0]][:OTHER_PAIRS]
        item = build_idea(data, year, rate, usd, home, pick, others, tolerance)
        items.append(item)
        log.info("GRDP: %s", item["title"])
    return items


# ------------------------------------------------------------------ cổng: câu "tỉnh ≈ nước"
EQUIV_VI = re.compile(r"\b(?:bằng|ngang(?:\s+ngửa)?|tương\s+đương|xấp\s+xỉ|cỡ|sánh\s+ngang|như\s+cả)\b", re.I)
NEGATED_VI = re.compile(r"\b(?:chưa|không|chẳng)\s+(?:hề\s+|thể\s+)?(?:bằng|ngang|tới|đạt)\b", re.I)
MORE_VI = re.compile(r"\b(?:lớn\s+hơn|nhiều\s+hơn|cao\s+hơn|vượt(?:\s+qua)?|hơn\s+cả)\b", re.I)
LESS_VI = re.compile(r"\b(?:nhỏ\s+hơn|ít\s+hơn|thấp\s+hơn|kém|thua)\b", re.I)
EQUIV_KO = re.compile(r"(맞먹|비슷|같은\s*수준|버금|수준)")
MORE_KO = re.compile(r"보다\s*(?:크|커|컸|큰|많|높)|넘어|넘는|넘었|추월|제치|앞서")    # "커요" là 크다 đã chia
LESS_KO = re.compile(r"보다\s*(?:작|적|낮|작은)|못\s*미치")
FRACTION = re.compile(r"%|phần\s+trăm|\blần\b|\bphần\b|/|배|분의|퍼센트")


def parse_table(summary: str):
    """Dòng GRDP_TABLE -> {"year", "tolerance", "values": {mã: giá trị}} hoặc None."""
    from ..render.geo import code_of
    m = re.search(rf"^(?:{GRDP_TABLE}|{GRDP_TABLE_KO}) ((?:19|20)\d{{2}}) \(([^)]*)\):\s*(.+?)\.?\s*$",
                  str(summary or ""), re.M)
    if not m:
        return None
    tm = re.search(r"≤\s*([\d.,]+)\s*%", m.group(2))
    num = r"-?[\d,]*\d(?:\.\d+)?" if lang.code() == "ko" else r"-?[\d.]*\d(?:,\d+)?"
    values = {}
    for part in m.group(3).split(";"):
        pm = re.match(rf"\s*(.+?)\s+({num})\s*$", part)
        code = code_of(pm.group(1)) if pm else None
        if code:
            values[code] = lang.parse(pm.group(2))
    return {"year": int(m.group(1)), "values": values,
            "tolerance": lang.parse(tm.group(1)) / 100 if tm else TOLERANCE}


@lru_cache(maxsize=1)
def _kr_patterns() -> list:
    from ..render.geo import _KO_JOSA, has_map, load_map
    if not has_map("kr"):
        return []
    names = {}
    for code, u in load_map("kr")["countries"].items():
        for n in [u.get("name"), u.get("full"), *u.get("aliases", [])]:
            if n:
                names.setdefault(n, code)
    return [(re.compile(rf"(?<![가-힣]){re.escape(n)}(?={_KO_JOSA}?(?![가-힣]))"), c)
            for n, c in sorted(names.items(), key=lambda kv: -len(kv[0]))]


def _mentions(text: str) -> tuple:
    """([(vị trí, mã tỉnh)], [(vị trí, mã nước)]) theo thứ tự trong câu."""
    from ..render import geo
    provs, taken = [], []
    if lang.code() == "ko":
        for rx, code in _kr_patterns():
            for m in rx.finditer(text):
                if not any(a < m.end() and m.start() < b for a, b in taken):
                    taken.append(m.span())
                    provs.append((m.start(), m.end(), code))
        countries = []
        for rx, code in geo._mention_patterns("ko"):
            for m in rx.finditer(text):
                if not any(a < m.end() and m.start() < b for a, b in taken):
                    taken.append(m.span())
                    countries.append((m.start(), m.end(), code))
        return sorted(provs), sorted(countries)
    for rx, code in geo._province_patterns():
        for m in rx.finditer(text):
            if not any(a < m.end() and m.start() < b for a, b in taken):
                taken.append(m.span())
                provs.append((m.start(), m.end(), code))
    countries = []
    for rx, code in geo._mention_patterns("vi"):
        for m in rx.finditer(text):
            if not any(a < m.end() and m.start() < b for a, b in taken):
                taken.append(m.span())
                countries.append((m.start(), m.end(), code))
    return sorted(provs), sorted(countries)


def _is_province(code: str) -> bool:
    """Mã tỉnh Việt ("VNP:…") hoặc 시도 ("KR-11") — không phải mã nước ISO3."""
    return str(code).startswith(("VNP:", "KR-"))


def _short(text: str, n: int = 70) -> str:
    return text if len(text) <= n else text[:n - 1] + "…"


def pair_problems(texts, summary: str) -> list:
    """Câu nói một tỉnh NGANG / LỚN HƠN / NHỎ HƠN một nước phải khớp bảng quy mô cùng năm của ý tưởng GRDP (ngang = lệch
    không quá tolerance). Không phải ý tưởng GRDP -> []. Câu nêu tỷ lệ ("bằng 23% cả nước", "1/4") không soát. Lời báo lỗi
    có chữ "so sánh" -> learning xếp vào loại so_sanh."""
    from ..render.geo import display_name
    from .datatable import vn_number
    table = parse_table(summary)
    if not table:
        return []
    from ..claims import SEPARATOR
    vals, tol, home = table["values"], table["tolerance"], HOME.get(lang.code())
    ko = lang.code() == "ko"
    out = []
    for text in texts:
        text = " ".join(str(text or "").split())
        prov_hits, countries = _mentions(text)
        provs = list(dict.fromkeys(c for _, _, c in prov_hits))
        foreign = [m for m in countries if m[2] != home]
        if not provs and len({c for _, _, c in foreign}) == 1 and len(foreign) == len(countries):
            # câu dùng đại từ thay tên tỉnh (bản nháp thật 05/12: "Quy mô này ngang ngửa cả nền kinh tế Sri Lanka"):
            # ít nhất MỘT tỉnh trong bảng phải thật sự ngang nước đó. Câu có nhắc nước nhà ("Việt Nam ngang Philippines")
            # là câu về cả nước -> không soát ở đây.
            c = foreign[0][2]
            if (EQUIV_KO if ko else EQUIV_VI).search(text) and not FRACTION.search(text) and c in vals \
                    and not (not ko and NEGATED_VI.search(text)) \
                    and not ((MORE_KO if ko else MORE_VI).search(text) or (LESS_KO if ko else LESS_VI).search(text)) \
                    and not any(abs(vals[k] - vals[c]) <= (tol + 0.005) * max(vals[k], vals[c])
                                for k in vals if k != c and _is_province(k)):
                out.append(f"so sánh quy mô sai: câu “{_short(text)}” nói ngang {display_name(c)} nhưng năm"
                           f" {table['year']} không tỉnh nào trong bảng ngang nước đó — chỉ dùng cặp “tương đương” đã"
                           " tính sẵn trong tóm tắt")
            continue
        if len(provs) != 1 or len({c for _, _, c in foreign}) != 1:
            continue
        p, (cs, ce, c) = provs[0], foreign[0]
        ps, pe = prov_hits[0][0], prov_hits[0][1]
        if FRACTION.search(text):
            continue
        # Việt: từ so sánh nằm GIỮA hai tên, không bị ngắt bởi dấu phẩy / "còn" / "trong khi" (như claims.py) — "tính
        # bằng USD" trước tên không phải câu "ngang". Hàn: vị ngữ ở cuối câu -> xét phần sau tên đứng trước.
        scope = text[min(pe, ce):] if ko else text[min(pe, ce):max(ps, cs)]
        if not ko and SEPARATOR.search(scope):
            continue
        equiv = (EQUIV_KO if ko else EQUIV_VI).search(scope) and not (not ko and NEGATED_VI.search(text))
        more, less = (MORE_KO, LESS_KO) if ko else (MORE_VI, LESS_VI)
        more, less = more.search(scope), less.search(scope)
        if not (equiv or more or less):
            continue
        if c not in vals or p not in vals:
            out.append(f"so sánh quy mô không có căn cứ: câu “{_short(text)}” so {display_name(p)} với"
                       f" {display_name(c)} nhưng bảng quy mô năm {table['year']} không có số của nước đó — chỉ so với các"
                       " nước có trong bảng")
            continue
        pv, cv = vals[p], vals[c]
        if more or less:
            if ko and "보다" in text:
                # "경기도는 베트남보다 크다": tên đứng ngay trước "보다" là bên được đem ra làm mốc
                ref_is_country = text[ce:ce + 2] == "보다"
                bigger_is_province = ref_is_country if more else not ref_is_country
            else:                               # "A lớn hơn / vượt B", "A넘어/추월 B": bên đứng trước là chủ ngữ
                prov_first = ps < cs
                bigger_is_province = prov_first if more else not prov_first
            if (pv > cv) != bigger_is_province:
                out.append(f"so sánh quy mô ngược chiều: câu “{_short(text)}” — năm {table['year']} {display_name(p)}"
                           f" {vn_number(pv)}, {display_name(c)} {vn_number(cv)}")
            continue
        if abs(pv - cv) > (tol + 0.005) * max(pv, cv):
            out.append(f"so sánh quy mô sai: câu “{_short(text)}” nói {display_name(p)} ngang {display_name(c)} nhưng năm"
                       f" {table['year']} hai số lệch {vn_number(100 * abs(pv - cv) / max(pv, cv))}% — chỉ dùng cặp"
                       " “tương đương” đã tính sẵn trong tóm tắt")
    return out
