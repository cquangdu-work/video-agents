"""Ý tưởng "Câu chuyện 2 chiều" (ghép cặp 2 chỉ số từ Our World in Data, không cần khoá, CC BY 4.0).

Vì sao có nguồn này: khi chỉ có 1 chỉ số đơn lẻ, kịch bản dễ dừng ở mức đọc thứ hạng hoặc tốc độ tăng,
không trả lời được câu hỏi sâu hơn ("làm nhiều giờ hơn có giàu hơn không?", "ăn nhiều calo có béo phì
hơn không?") mà vẫn không được tự chế nguyên nhân ngoài nguồn (luật claims.py / crew.py).

Giải pháp đúng triết lý dự án: code tải sẵn HAI bảng OWID cùng năm cho các nước, tự tính:
  1. Tương quan hạng Spearman trên toàn bộ các nước có đủ số liệu (cùng chiều / ngược chiều / phân hoá);
  2. Vị trí chính xác của nước tâm điểm (Việt Nam, Hàn Quốc | 한국, 일본) trên CẢ hai trục;
  3. Nước "ngoại lệ / nghịch lý" nổi bật nhất (lệch mạnh nhất so với xu hướng chung);
  4. Dòng dữ liệu 2 chiều `scatter_table_line` ở cuối tóm tắt để engine Remotion vẽ biểu đồ `scatter`
     mà Biên kịch chỉ dùng những con số đã được nêu rõ ở phần kể chuyện phía trên.
"""
import logging
from datetime import date

from .. import lang
from .datatable import (OWID_SOURCE, beats_lines, lower_first, ranks_desc, ratio_phrase, scatter_table_line,
                        shown_value, vn_number)
from .owid import GRAPHER, by_year, load_table
from .worldbank import todays_indicators

log = logging.getLogger(__name__)

MIN_PAIR_COUNTRIES = 25
TREND_RHO = 0.42          # |tương quan hạng| từ mức này mới gọi là "xu hướng chung" (cùng / ngược chiều)
SCATTER_LIMIT = 12
DEFAULT_MAJOR = ("USA", "CHN", "JPN", "DEU", "GBR", "FRA", "IND", "BRA", "KOR", "VNM")


def pick_pair_year(x_years: dict, y_years: dict, anchor: str = None, min_countries: int = MIN_PAIR_COUNTRIES):
    """Năm gần nhất có ít nhất `min_countries` nước mang đủ cả 2 chỉ số (và có mặt nước `anchor`)."""
    candidates = sorted(set(x_years) & set(y_years), reverse=True)
    for y in candidates:
        common = set(x_years[y]) & set(y_years[y])
        if len(common) >= min_countries and (not anchor or anchor in common):
            return y
    return None


def _fmt_val(v: float, unit: str) -> str:
    return f"{vn_number(v)}%" if str(unit).startswith("%") else lang.with_unit(vn_number(v), unit)


def _gap_phrase(name_a: str, va: float, name_b: str, vb: float, unit: str) -> str:
    """So hai nước trên một trục: tỷ lệ % nói bằng điểm phần trăm; còn lại dùng ratio_phrase."""
    hi_n, hi_v, lo_n, lo_v = (name_a, va, name_b, vb) if va >= vb else (name_b, vb, name_a, va)
    if str(unit).startswith("%"):
        d = round(abs(shown_value(hi_v) - shown_value(lo_v)), 6)
        if d < 2.0:
            return ""
        return lang.pick(vi=f"{hi_n} hơn {lo_n} {vn_number(d)} điểm phần trăm",
                         ko=f"{lang.josa(hi_n, '은/는')} {lo_n}보다 {vn_number(d)}%p 높음")
    return ratio_phrase(hi_n, hi_v, lo_n, lo_v, 1.3)


def find_outlier(common: set, rx: dict, ry: dict, rho: float, exclude: set, preferred: set = None):
    """Nước lệch mạnh nhất khỏi xu hướng chung giữa hai chỉ số (ưu tiên nhóm nước lớn quen tên nếu độ lệch đủ rõ)."""
    n = len(common)
    score = (lambda c: abs((n + 1 - rx[c]) - ry[c])) if (rho or 0) <= -0.25 else (lambda c: abs(rx[c] - ry[c]))
    # điểm là hiệu thứ hạng (số nguyên, hay hoà) -> duyệt theo thứ tự cố định, không theo thứ tự của set (đổi mỗi lần chạy)
    pref = sorted(c for c in (preferred or set()) if c in common and c not in exclude)
    if pref:
        best_pref = max(pref, key=score)
        if score(best_pref) >= 0.32 * n:
            return best_pref
    rest = sorted(c for c in common if c not in exclude)
    if not rest:
        return None
    best = max(rest, key=score)
    return best if score(best) >= 0.35 * n else None


def select_scatter_countries(common: set, xs: dict, ys: dict, focus: list, major: list,
                             outlier: str = None, limit: int = SCATTER_LIMIT) -> list:
    """Chọn 10-12 nước đại diện để vẽ lên biểu đồ 2 chiều (khung dọc 9:16 thoáng, đọc rõ tên + cờ).

    Khung trục được tính từ chính các chấm được vẽ (web.scatter_props) -> phải có nước THẤP NHẤT lẫn CAO NHẤT của cả
    hai trục, không thì 12 chấm chỉ là cụm nước lớn (Mỹ, Đức, Nhật... cùng một góc) và hình không cho thấy xu hướng
    chung mà tóm tắt nói tới. Chỗ còn lại sau nhóm nước lớn: rải đều theo trục X."""
    common = sorted(common)                # thứ tự cố định: ngang giá trị (vd nhiều nước 0% điện tái tạo) vẫn ra một kết quả
    top_x, low_x = max(common, key=lambda c: xs[c]), min(common, key=lambda c: xs[c])
    top_y, low_y = max(common, key=lambda c: ys[c]), min(common, key=lambda c: ys[c])
    ordered = [*focus, *([outlier] if outlier else []), top_x, low_x, top_y, low_y, *major]
    out = []
    for c in ordered:
        if c in common and c not in out:
            out.append(c)
        if len(out) >= limit:
            return out
    rest = sorted((c for c in common if c not in out), key=lambda c: (xs[c], c))
    slots = limit - len(out)
    if rest and slots > 0:
        step = len(rest) / slots
        out += list(dict.fromkeys(rest[min(int((k + 0.5) * step), len(rest) - 1)] for k in range(slots)))
    return out[:limit]


def build_pair_item(pair: dict, x_table: dict, y_table: dict, names: dict, groups: dict,
                    focus: list, this_year: int):
    """Một cặp chỉ số OWID -> ý tưởng 2 chiều kèm dòng `scatter_table_line`."""
    from ..analysis.weekly import spearman
    xcfg, ycfg = pair["x"], pair["y"]
    xscale = float(xcfg.get("scale", 1) or 1)
    yscale = float(ycfg.get("scale", 1) or 1)
    x_years = by_year(x_table, set(names), xscale, this_year - 10, this_year)
    y_years = by_year(y_table, set(names), yscale, this_year - 10, this_year)
    anchor = focus[0] if focus else None
    year = pick_pair_year(x_years, y_years, anchor)
    if year is None:
        return None
    common = sorted(set(x_years[year]) & set(y_years[year]))
    xs = {c: x_years[year][c] for c in common}
    ys = {c: y_years[year][c] for c in common}
    n = len(common)
    rx, ry = ranks_desc(xs), ranks_desc(ys)
    rho = spearman([xs[c] for c in common], [ys[c] for c in common]) or 0.0
    x_name, x_unit = xcfg["name"], xcfg.get("unit", "")
    y_name, y_unit = ycfg["name"], ycfg.get("unit", "")
    origins = " · ".join(dict.fromkeys(o for o in (xcfg.get("origin"), ycfg.get("origin")) if o))
    orig_txt = (lang.pick(vi=f" (số liệu gốc: {origins})", ko=f" (원자료: {origins})") if origins else "")

    lines = [lang.pick(
        vi=f"Chỉ số: {x_name} ({x_unit}) và {y_name} ({y_unit}). Nguồn: Our World in Data,"
           f" biểu đồ “{xcfg['slug']}” và “{ycfg['slug']}”{orig_txt}. Năm {year}: có đủ hai chỉ số cho {n} nước.",
        ko=f"지표: {x_name}({x_unit}) 및 {y_name}({y_unit}). 출처: Our World in Data,"
           f" 차트 “{xcfg['slug']}”·“{ycfg['slug']}”{orig_txt}. {year}년: {n}개국 두 지표 모두 보유.")]

    rho_s = vn_number(abs(round(rho, 2)))
    sign_rho = f"+{rho_s}" if rho >= 0 else f"-{rho_s}"
    if rho >= TREND_RHO:
        lines.append(lang.pick(
            vi=f"Xu hướng chung trên {n} nước năm {year} (tương quan hạng {sign_rho}): nước có {lower_first(x_name)}"
               f" cao hơn thường cũng có {lower_first(y_name)} cao hơn.",
            ko=f"{year}년 {n}개국 전체 경향(순위 상관계수 {sign_rho}): {lang.josa(x_name, '이/가')} 높은 나라일수록"
               f" 대체로 {y_name}도 높음."))
    elif rho <= -TREND_RHO:
        lines.append(lang.pick(
            vi=f"Xu hướng chung trên {n} nước năm {year} (tương quan hạng {sign_rho}): hai chỉ số đi ngược chiều —"
               f" nước có {lower_first(x_name)} cao hơn thường có {lower_first(y_name)} thấp hơn.",
            ko=f"{year}년 {n}개국 전체 경향(순위 상관계수 {sign_rho}): 두 지표는 반대 방향 —"
               f" {lang.josa(x_name, '이/가')} 높은 나라일수록 대체로 {lang.josa(y_name, '은/는')} 낮음."))
    else:
        lines.append(lang.pick(
            vi=f"Trên {n} nước năm {year} (tương quan hạng {sign_rho}): hai chỉ số phân hoá mạnh — cùng mức"
               f" {lower_first(x_name)} nhưng {lower_first(y_name)} chênh nhau rất xa.",
            ko=f"{year}년 {n}개국 비교(순위 상관계수 {sign_rho}): {x_name} 수준이 비슷해도"
               f" {lang.josa(y_name, '은/는')} 나라마다 크게 갈림."))

    in_focus = [c for c in focus if c in xs]
    for c in in_focus:
        lines.append(lang.pick(
            vi=f"{names[c]} năm {year}: {lower_first(x_name)} {_fmt_val(xs[c], x_unit)} (hạng {rx[c]}/{n});"
               f" {lower_first(y_name)} {_fmt_val(ys[c], y_unit)} (hạng {ry[c]}/{n}).",
            ko=f"{year}년 {names[c]}: {x_name} {_fmt_val(xs[c], x_unit)}({n}개국 중 {rx[c]}위);"
               f" {y_name} {_fmt_val(ys[c], y_unit)}({n}개국 중 {ry[c]}위)."))

    top_x, top_y = max(common, key=lambda c: xs[c]), max(common, key=lambda c: ys[c])
    lines.append(lang.pick(
        vi=f"Dẫn đầu từng trục năm {year}: {lower_first(x_name)} cao nhất là {names[top_x]}"
           f" ({_fmt_val(xs[top_x], x_unit)}); {lower_first(y_name)} cao nhất là {names[top_y]}"
           f" ({_fmt_val(ys[top_y], y_unit)}).",
        ko=f"{year}년 축별 1위: {x_name} 최고 {names[top_x]}({_fmt_val(xs[top_x], x_unit)});"
           f" {y_name} 최고 {names[top_y]}({_fmt_val(ys[top_y], y_unit)})."))

    major = list((groups or {}).get("major") or DEFAULT_MAJOR)
    # "ngược xu hướng" chỉ có nghĩa khi CÓ xu hướng: hai chỉ số phân hoá (|rho| < TREND_RHO) thì không gán nước nào
    # là ngoại lệ (lệch hạng lúc đó chỉ là nhiễu — câu "nghịch lý" sẽ là diễn giải không có căn cứ)
    outlier = (find_outlier(set(common), rx, ry, rho, exclude=set(in_focus), preferred=set(major))
               if abs(rho) >= TREND_RHO else None)
    beats = []
    if len(in_focus) >= 2:
        a, b = in_focus[0], in_focus[1]
        gx = _gap_phrase(names[a], xs[a], names[b], xs[b], x_unit)
        gy = _gap_phrase(names[a], ys[a], names[b], ys[b], y_unit)
        if gx:
            beats.append(lang.pick(vi=f"về {lower_first(x_name)}: {gx}", ko=f"{x_name}: {gx}"))
        if gy:
            beats.append(lang.pick(vi=f"về {lower_first(y_name)}: {gy}", ko=f"{y_name}: {gy}"))
    if outlier:
        beats.append(lang.pick(
            vi=f"nước ngược xu hướng rõ nhất: {names[outlier]} — {lower_first(x_name)}"
               f" {_fmt_val(xs[outlier], x_unit)} (hạng {rx[outlier]}/{n}) nhưng {lower_first(y_name)}"
               f" {_fmt_val(ys[outlier], y_unit)} (hạng {ry[outlier]}/{n})",
            ko=f"전체 경향에서 가장 크게 벗어난 사례: {names[outlier]} — {x_name}"
               f" {_fmt_val(xs[outlier], x_unit)}({rx[outlier]}위)이지만 {y_name}"
               f" {_fmt_val(ys[outlier], y_unit)}({ry[outlier]}위)"))
    lines += beats_lines([b for b in beats if b])

    chosen = select_scatter_countries(set(common), xs, ys, in_focus, major, outlier=outlier)
    points = [(names[c], xs[c], ys[c]) for c in chosen]
    lines.append(scatter_table_line(year, x_name, x_unit, y_name, y_unit, points))

    lead_name = names[in_focus[0]] if in_focus else ""
    title = lang.pick(
        vi=f"{x_name} và {lower_first(y_name)} năm {year}: {lead_name} đứng ở đâu?",
        ko=f"{year}년 {x_name} vs {y_name}: {lead_name}의 위치는?")
    return {
        "title": title,
        "summary": "\n".join(lines),
        "url": GRAPHER.format(slug=xcfg["slug"]) + f"#pair={ycfg['slug']}&time={year}",
        "source": OWID_SOURCE,
        "lang": lang.code(),
    }


def fetch_paired(cfg: dict, today: date = None, fetch=None) -> list:
    """Mỗi ngày `per_day` cặp chỉ số xoay vòng (chỉ số chưa dùng đi trước — datatable.used_keys nhóm "paired")."""
    pairs = (cfg or {}).get("pairs") or []
    per_day = int((cfg or {}).get("per_day", 1))
    if not pairs or per_day <= 0:
        return []
    from ..render.geo import country_names, has_map
    if not has_map("world"):
        return []
    names = country_names()
    focus = cfg.get("focus") or (["KOR", "JPN"] if lang.code() == "ko" else ["VNM", "KOR"])
    groups = cfg.get("groups") or {}
    this_year = (today or date.today()).year
    items = []
    pair_key = lambda p: f"{p['x']['slug']}+{p['y']['slug']}"
    for p in todays_indicators(pairs, per_day, today, cfg.get("priority"), cfg.get("used"), key=pair_key):
        try:
            xt = load_table(p["x"]["slug"], fetch)
            yt = load_table(p["y"]["slug"], fetch)
            item = build_pair_item(p, xt, yt, names, groups, focus, this_year)
        except Exception as exc:
            log.warning("Bỏ qua cặp chỉ số %s: %s", pair_key(p), exc)
            continue
        if item:
            items.append(item)
            log.info("OWID cặp 2 chiều (%s): %s", pair_key(p), item["title"])
    return items
