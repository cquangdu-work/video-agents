"""Cục Thống kê Việt Nam (Bộ Tài chính; trước 3/2025 là Tổng cục Thống kê) — số liệu THEO TỈNH -> ý tưởng "bản đồ Việt Nam
34 tỉnh, thành phố" cho kênh tiếng Việt (01/12/2026, lộ trình "bản đồ Việt Nam theo tỉnh + nguồn GSO").

Nguồn: cổng PX-Web https://pxweb.nso.gov.vn (API JSON công khai, không cần khoá; trả JSON có BOM UTF-8).
Các bảng vẫn chia theo 63 TỈNH CŨ (cả năm 2025), còn bản đồ hành chính hiện hành là 34 tỉnh, thành phố (Nghị quyết
202/2025/QH15, từ 1/7/2025). Sáp nhập là gộp NGUYÊN tỉnh -> code CỘNG số của các tỉnh cũ thành tỉnh mới
(assets/geo/vn_provinces.json, mục `members`). Chỉ làm được với số CỘNG ĐƯỢC (dân số, diện tích, số cuộc kết hôn, số doanh
nghiệp...) và TỶ SỐ của hai tổng như vậy (mật độ = dân số / diện tích, doanh nghiệp trên 1.000 dân...). Tỷ lệ % hay tuổi
thọ của tỉnh cũ KHÔNG cộng được — không đưa vào cấu hình (cộng hay lấy trung bình là ra số sai).

Cấu hình (channel.yaml, sources.gso.tables), mỗi chỉ số:
    key   khoá xoay vòng (datatable.url_key "gso")    name / unit   tên, đơn vị như lời đọc
    num   {db, tbl, item?, pick?}: bảng tử số — item: tên chỉ tiêu (khớp phần đầu); pick: {tên chiều: tên mục};
          chiều phụ không nêu = mục "Tổng số"
    den   (tuỳ chọn) bảng mẫu số, cùng khuôn; có den thì giá trị = tổng tử x mult / tổng mẫu
    scale hệ số nhân khi KHÔNG có den (vd 0,001: nghìn người -> triệu người)
"""
import json
import logging
import re
import time
from datetime import date
from urllib.parse import quote

import requests

from .. import lang
from .datatable import GSO_SOURCE, vn_number

log = logging.getLogger(__name__)

SOURCE_NAME = GSO_SOURCE
API = "https://pxweb.nso.gov.vn/api/v1/vi/"
PAGE = "https://pxweb.nso.gov.vn/pxweb/vi/{db}/{db}/{tbl}/#chiso={key}-{year}"    # #...: khoá xoay vòng + năm
TIMEOUTS = (40, 90)
RETRY_PAUSE = 10
NATIONAL = "CẢ NƯỚC"
TOTAL = "Tổng số"
MIN_PROVINCES = 32               # năm nào có số của ít nhất chừng này tỉnh mới (34) mới làm bản đồ
FOCUS = ("VNP:Hà Nội", "VNP:TP. Hồ Chí Minh")      # hai thành phố lớn: luôn nêu thứ hạng
_YEAR = re.compile(r"(19|20)\d{2}")


def _request(url: str, payload: dict = None):
    """GET (bảng / danh mục) hoặc POST (lấy số); thử lại khi mạng chập chờn. JSON của cổng có BOM -> utf-8-sig."""
    for k, wait in enumerate(TIMEOUTS):
        try:
            r = (requests.post(url, json=payload, timeout=wait) if payload is not None
                 else requests.get(url, timeout=wait))
            r.raise_for_status()
            return json.loads(r.content.decode("utf-8-sig"))
        except (requests.Timeout, requests.ConnectionError):
            if k == len(TIMEOUTS) - 1:
                raise
            time.sleep(RETRY_PAUSE)


def _url(db: str, tbl: str) -> str:
    return API + quote(db) + "/" + quote(tbl)


def parse_year(text: str):
    """'2024' -> (2024, False); 'Sơ bộ 2025' -> (2025, True); không có năm -> (None, False)."""
    m = _YEAR.search(str(text))
    return (int(m.group(0)), "sơ bộ" in str(text).lower()) if m else (None, False)


def _norm(text: str) -> str:
    from ..render.geo import province_key
    return province_key(text)


def plan_query(meta: dict, part: dict) -> tuple:
    """Metadata PX-Web + phần cấu hình -> (query, mã chiều vùng, mã chiều năm, {mã năm: (năm, sơ bộ)}). Chiều vùng = chiều
    có mục "CẢ NƯỚC" (tên chiều mỗi bảng một khác: "Địa phương", "Tỉnh, thành phố", "Tỉnh/thành phố"...)."""
    region = next(v for v in meta["variables"] if NATIONAL in v["valueTexts"])
    year = next(v for v in meta["variables"] if v is not region and (v.get("time") or "năm" in v["text"].lower()))
    query = [{"code": region["code"], "selection": {"filter": "item", "values": region["values"]}},
             {"code": year["code"], "selection": {"filter": "item", "values": year["values"]}}]
    pick = dict(part.get("pick") or {})
    for v in meta["variables"]:
        if v is region or v is year:
            continue
        want = pick.get(v["text"]) or pick.get(v["code"])
        texts = v["valueTexts"]
        if want is None and part.get("item"):
            want = next((t for t in texts if _norm(t).startswith(_norm(part["item"]))), None)
        if want is None:
            want = TOTAL if TOTAL in texts else texts[0]
        if want not in texts:
            raise ValueError(f"bảng {part.get('tbl')}: chiều '{v['text']}' không có mục '{want}'")
        query.append({"code": v["code"], "selection": {"filter": "item", "values": [v["values"][texts.index(want)]]}})
    years = {c: parse_year(t) for c, t in zip(year["values"], year["valueTexts"])}
    return query, region, year, years


def fetch_part(part: dict, fetch=_request) -> tuple:
    """Một bảng (tử hoặc mẫu số) -> ({năm: {tên địa phương: giá trị}}, {năm sơ bộ}). Ô trống / ".." bị bỏ."""
    url = _url(part["db"], part["tbl"])
    meta = fetch(url)
    query, region, year, years = plan_query(meta, part)
    data = fetch(url, {"query": query, "response": {"format": "json"}})
    names = dict(zip(region["values"], region["valueTexts"]))
    order = [q["code"] for q in query]                           # khoá của mỗi dòng theo đúng thứ tự chiều trong query
    ri, yi = order.index(region["code"]), order.index(year["code"])
    out, prelim = {}, set()
    for row in data.get("data") or []:
        raw = (row.get("values") or [None])[0]
        try:
            v = float(str(raw).replace(",", ""))
        except (TypeError, ValueError):
            continue
        y, pre = years.get(row["key"][yi], (None, False))
        if y is None:
            continue
        out.setdefault(y, {})[names.get(row["key"][ri], row["key"][ri])] = v
        if pre:
            prelim.add(y)
    return out, prelim


def member_index() -> dict:
    """khoá tên (bỏ dấu) của tỉnh cũ / tên tỉnh mới -> (mã tỉnh mới, khoá tỉnh cũ). Tỉnh mới giữ nguyên ranh giới (Hà
    Nội, Huế...) nhận cả tên mới lẫn tên cũ ("Thừa Thiên Huế")."""
    from ..render.geo import load_map
    idx = {}
    for code, p in load_map("vn")["countries"].items():
        for m in p.get("members", []):
            idx[_norm(m)] = (code, _norm(m))
        if len(p.get("members", [])) == 1:
            for n in [p.get("full"), p.get("name"), *p.get("aliases", [])]:
                if n:
                    idx.setdefault(_norm(n), (code, _norm(p["members"][0])))
    return idx


def to_provinces(by_name: dict, index: dict = None) -> tuple:
    """{tên địa phương của bảng: giá trị} -> ({mã tỉnh mới: tổng}, cả nước). Tỉnh mới chỉ có số khi ĐỦ mọi tỉnh cũ của nó
    (thiếu một tỉnh cũ mà vẫn cộng là ra số thấp sai). Dòng vùng kinh tế ("Đồng bằng sông Hồng"...) và tên đơn vị
    đã giải thể ("Hà Tây") không khớp tỉnh nào -> bỏ."""
    from ..render.geo import load_map
    index = index or member_index()
    units = load_map("vn")["countries"]
    got, national = {}, None
    for name, v in by_name.items():
        if str(name).strip().upper() == NATIONAL:
            national = v
            continue
        hit = index.get(_norm(name))
        if hit:
            got.setdefault(hit[0], {})[hit[1]] = v
    out = {}
    for code, parts in got.items():
        if {_norm(m) for m in units[code]["members"]} <= set(parts):
            out[code] = sum(parts.values())
    return out, national


def indicator_years(t: dict, fetch=_request) -> tuple:
    """Chỉ số của cấu hình -> ({năm: ({mã tỉnh mới: giá trị}, cả nước)}, {năm sơ bộ})."""
    num, pre_n = fetch_part(t["num"], fetch)
    den, pre_d = fetch_part(t["den"], fetch) if t.get("den") else ({}, set())
    index = member_index()
    mult, scale = float(t.get("mult", 1)), float(t.get("scale", 1))
    out = {}
    for y, by_name in num.items():
        provs, nat = to_provinces(by_name, index)
        if t.get("den"):
            if y not in den:
                continue
            dprovs, dnat = to_provinces(den[y], index)
            provs = {c: v * mult / dprovs[c] for c, v in provs.items() if dprovs.get(c)}
            nat = nat * mult / dnat if nat is not None and dnat else None
        else:
            provs = {c: v * scale for c, v in provs.items()}
            nat = nat * scale if nat is not None else None
        out[y] = (provs, nat)
    return out, (pre_n | pre_d)


def build_province_map(t: dict, today: date = None, fetch=_request):
    """Một chỉ số theo 34 tỉnh, thành phố -> ý tưởng "bản đồ Việt Nam" (chỉ kênh Việt)."""
    import statistics
    from ..render.geo import display_name
    from .datatable import (REGION_TABLE_VI, beats_lines, lower_first, province_anomaly_beats, ranks_desc,
                            ratio_phrase, region_table_line, relatable_line, series_line)
    if lang.code() != "vi":
        return None
    by_year, prelim = indicator_years(t, fetch)
    years = sorted(y for y, (p, _) in by_year.items() if len(p) >= MIN_PROVINCES)
    if not years:
        return None
    year = years[-1]
    table, nat = by_year[year]
    unit, name = t.get("unit", ""), t["name"]
    val = lambda v: lang.with_unit(vn_number(v), unit)
    nm = {c: display_name(c) for c in table}
    n = len(table)
    rank = ranks_desc(table)
    order = sorted(table, key=lambda c: -table[c])
    top, bottom = order[0], order[-1]
    pre = " (số sơ bộ)" if year in prelim else ""
    how = (f", rồi chia {t.get('num_desc', 'tử số')} cho {t.get('den_desc', 'mẫu số')} của tỉnh mới"
           if t.get("den") else "")
    tables = " và ".join(dict.fromkeys(p["tbl"].removesuffix(".px") for p in (t["num"], t.get("den")) if p))
    lines = [f"Chỉ số: {name} ({unit}). Nguồn: Cục Thống kê (Bộ Tài chính), cổng số liệu PX-Web, bảng {tables}."
             f" Năm {year}{pre}: có số của {n}/34 tỉnh, thành phố.",
             "Cách tính: Cục Thống kê công bố theo 63 tỉnh, thành phố cũ; máy cộng số của các tỉnh cũ thành 34 tỉnh,"
             f" thành phố mới (sáp nhập từ 1/7/2025){how}. Lời đọc nói rõ là tính theo 34 tỉnh, thành phố sau sáp nhập."]
    if nat is not None:
        lines.append(f"Năm {year} cả nước: {val(nat)}.")
    lines.append(f"Xếp hạng năm {year} (cao xuống thấp): "
                 + "; ".join(f"{rank[c]}. {nm[c]} — {val(table[c])}" for c in order) + ".")
    lines.append(f"Cao nhất: {nm[top]} {val(table[top])}; thấp nhất: {nm[bottom]} {val(table[bottom])}.")
    for c in FOCUS:
        if c in table and c not in (top, bottom):
            lines.append(f"{nm[c]}: hạng {rank[c]}/{n} ({val(table[c])}).")
    if nat is not None and t.get("den"):          # tỷ số: so với mức cả nước (tổng thì cả nước luôn lớn hơn mọi tỉnh)
        above = [nm[c] for c in order if table[c] > nat]
        lines.append(f"Số tỉnh, thành phố cao hơn mức cả nước: {len(above)}"
                     + (f" ({', '.join(above)})." if 0 < len(above) <= 8 else "."))
    beats = [ratio_phrase(nm[top], table[top], nm[bottom], table[bottom], 1.2),
             f"trung vị của 34 tỉnh, thành phố: {val(statistics.median(table.values()))}"]
    for hub in FOCUS:
        if hub in table and hub != top:
            r_hub = ratio_phrase(nm[top], table[top], nm[hub], table[hub], 1.5)
            if r_hub:
                beats.append(r_hub)
    beats += province_anomaly_beats(table, nm, rank, unit, "vn", FOCUS)
    # thứ hạng đổi nhiều nhất so với ≥ 5 năm trước (cùng cách cộng theo 34 tỉnh mới)
    first = next((y for y in years if y <= year - 5), None)
    if first:
        old = {c: v for c, v in by_year[first][0].items() if c in table}
        r0 = ranks_desc(old)
        moves = sorted((r0[c] - rank[c], c) for c in old)
        for (d, c), word in ((moves[-1], "tăng"), (moves[0], "giảm")):
            if abs(d) >= 3:
                beats.append(f"thứ hạng {word} mạnh nhất: {nm[c]} — năm {first} hạng {r0[c]} ({val(old[c])}) -> năm"
                             f" {year} hạng {rank[c]} ({val(table[c])})")
    relate = relatable_line([(nm[top], table[top]), (nm[bottom], table[bottom])], unit, t)
    if relate:
        lines.append(relate)
    lines += beats_lines([b for b in beats if b])
    chart = [("Cả nước", [(y, by_year[y][1]) for y in years if by_year[y][1] is not None]) if t.get("den") else None,
             *[(nm[c], [(y, by_year[y][0][c]) for y in years if c in by_year[y][0]]) for c in (top, *FOCUS)
               if c in table]]
    seen = set()
    for item in chart:                    # chuỗi theo năm -> biểu đồ đường (cả nước nếu là tỷ số, nơi cao nhất, Hà Nội, TP.HCM)
        if not item or item[0] in seen:
            continue
        seen.add(item[0])
        s = item[1]
        picks = [p for i, p in enumerate(s) if p[0] % 5 == 0 or i in (0, len(s) - 1)]
        if len(picks) >= 2:
            lines.append(series_line(item[0], picks))
    lines.append(region_table_line(year, {nm[c]: v for c, v in table.items()}, nat, marker=REGION_TABLE_VI))
    db, tbl = t["num"]["db"], t["num"]["tbl"]
    return {
        "title": f"Bản đồ Việt Nam: {lower_first(name)} năm {year} theo 34 tỉnh, thành phố — cao nhất {nm[top]},"
                 f" thấp nhất {nm[bottom]}",
        "summary": "\n".join(lines),
        "url": PAGE.format(db=quote(db), tbl=quote(tbl), key=t["key"], year=year),
        "source": SOURCE_NAME,
        "lang": lang.code(),
    }


def fetch_gso(cfg: dict, today: date = None) -> list:
    """Mỗi ngày `per_day` chỉ số (xoay vòng, chỉ số CHƯA dùng trước — datatable.used_keys nhóm "gso")."""
    tables = (cfg or {}).get("tables") or []
    per_day = int((cfg or {}).get("per_day", 1))
    if not tables or per_day <= 0 or lang.code() != "vi":
        return []
    from ..render.geo import has_map
    if not has_map("vn"):
        return []
    from .worldbank import todays_indicators
    items = []
    for t in todays_indicators(tables, per_day, today, cfg.get("priority"), cfg.get("used"), key=lambda t: t["key"]):
        try:
            item = build_province_map(t, today)
        except Exception as exc:            # cổng số liệu chập chờn không được làm sập cả bước ý tưởng
            log.warning("Bỏ qua chỉ số Cục Thống kê %s: %s", t.get("key"), exc)
            continue
        if item:
            items.append(item)
            log.info("Cục Thống kê %s: %s", t["key"], item["title"])
        else:
            log.info("Cục Thống kê %s: chưa năm nào đủ %d tỉnh có số — bỏ", t["key"], MIN_PROVINCES)
    return items
