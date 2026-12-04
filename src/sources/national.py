"""SỐ MỚI NHẤT CỦA NƯỚC NGƯỜI XEM từ cơ quan thống kê quốc gia (04/12/2026).

Vì sao có file này: World Bank / OWID chậm hơn cơ quan thống kê quốc gia khoảng một năm. Ca thật kênh Hàn (video #6, #10,
đăng 11/2026): lời đọc "2024년 한국 출산율 0.75명" (World Bank) trong khi KOSIS đã công bố số 2025 là 0,799 — người Hàn đã
đọc báo số 0,8 nên thấy video cũ, thậm chí cho là sai. Du (04/12): "các thông số đều là của các năm trước, người xem có thể
sẽ không quan tâm".

Cách làm (không đổi bảng so sánh, chỉ THÊM một dòng vào tóm tắt):
- Mỗi kênh khai trong cấu hình (`sources.national`) các cặp "mã chỉ số World Bank / slug OWID -> bảng của cơ quan thống kê
  quốc gia" (KOSIS cho kênh Hàn, Cục Thống kê cho kênh Việt).
- Sau khi các nguồn bảng số dựng ý tưởng (sources.fetch_all), với ý tưởng có chuỗi năm của nước người xem: lấy chuỗi số
  quốc gia; nếu nguồn quốc gia có năm MỚI HƠN năm cuối của bảng chung thì chèn dòng `MARK` ngay sau dòng "Chỉ số:".
- KIỂM ĐỊNH NGHĨA TRƯỚC: hai nguồn phải gần trùng nhau (lệch ≤ TOLERANCE) ở một năm cả hai cùng có. Lệch nhiều nghĩa là
  hai cơ quan đo khác cách (thất nghiệp "trong độ tuổi lao động" của Việt Nam khác "từ 15 tuổi" của ILO) -> bỏ, không ghép.
- Thứ hạng / so với nước khác GIỮ năm của bảng chung (mọi nước cùng một năm, không trộn năm). Dòng mới nói rõ điều đó.
- Cổng code `claims.stale_home_problems` chặn kịch bản đọc số cũ của nước người xem mà bỏ số mới hơn.
"""
import logging
import re

from .. import lang
from .datatable import HOME, parse_series, url_key, vn_number

log = logging.getLogger(__name__)

# Cụm mở đầu của dòng chèn vào tóm tắt — cổng claims.stale_home_problems đọc lại dòng này (parse_update)
MARK = {"vi": "Số mới hơn của cơ quan thống kê quốc gia", "ko": "더 최신 국가 통계"}
SOURCE_LABEL = {"kosis": {"vi": "KOSIS — Thống kê Hàn Quốc", "ko": "통계청 KOSIS"},
                "gso": {"vi": "Cục Thống kê Việt Nam", "ko": "베트남 통계청"}}
TOLERANCE = 0.03          # cùng một năm, hai nguồn lệch quá 3% = đo khác định nghĩa -> không ghép
CHECK_YEARS = 5           # tìm năm chung để kiểm định nghĩa trong chừng này năm gần nhất của bảng chung
_CACHE = {}               # một lượt chạy: mỗi bảng quốc gia tải một lần (bản đồ + cuộc đua cùng mã chỉ số)


# ------------------------------------------------------------------ lấy chuỗi số quốc gia
def _kosis_series(spec: dict) -> tuple:
    """Bảng KOSIS -> ({năm: giá trị} của cả nước, năm sơ bộ). spec: {org, tbl, item (tên chỉ tiêu, khớp phần đầu),
    pick: {mã chiều: tên mục}} — chiều không nêu lấy mục tổng (계/전국: kosis.total_of)."""
    from . import kosis
    dims = kosis.table_meta(str(spec["org"]), spec["tbl"])
    item = next((i for i, n in dims["ITEM"] if n.replace(" ", "").startswith(str(spec["item"]).replace(" ", ""))),
                None) if spec.get("item") else dims["ITEM"][0][0]
    if item is None:
        raise ValueError(f"bảng {spec['tbl']} không có chỉ tiêu {spec['item']!r}")
    pick = {}
    for dim, want in (spec.get("pick") or {}).items():
        code = next((c for c, n in dims.get(dim, []) if n == str(want)), None)
        if code is None:
            raise ValueError(f"bảng {spec['tbl']}: chiều {dim} không có mục {want!r}")
        pick[dim] = code
    from datetime import date
    end = date.today().year
    rows = kosis.fetch_table(str(spec["org"]), spec["tbl"], dims, pick, end - 12, end, item=item)
    out = {}
    for r in rows:
        try:
            out[int(str(r["PRD_DE"])[:4])] = float(r["DT"])
        except (KeyError, TypeError, ValueError):
            continue
    return out, set()


def _gso_series(spec: dict) -> tuple:
    """Bảng PX-Web của Cục Thống kê -> ({năm: giá trị dòng "CẢ NƯỚC"}, năm sơ bộ). spec như một phần `num` của
    sources.gso (db, tbl, item?, pick?)."""
    from . import gso
    by_year, prelim = gso.fetch_part(spec)
    return {y: v[gso.NATIONAL] for y, v in by_year.items() if gso.NATIONAL in v}, prelim


FETCHERS = {"kosis": _kosis_series, "gso": _gso_series}


def national_series(spec: dict) -> tuple:
    """({năm: giá trị đã nhân `scale`}, {năm sơ bộ}) của một chỉ số quốc gia, có bộ đệm trong lượt chạy."""
    key = repr(sorted((k, str(v)) for k, v in spec.items() if k != "keys"))
    if key not in _CACHE:
        series, prelim = FETCHERS[spec["kind"]](spec)
        scale = float(spec.get("scale", 1) or 1)
        _CACHE[key] = ({y: v * scale for y, v in series.items()}, set(prelim))
    return _CACHE[key]


# ------------------------------------------------------------------ ghép vào ý tưởng
def home_latest(summary: str):
    """(năm, giá trị) cuối cùng trong chuỗi "theo năm" của nước người xem, hoặc None."""
    home = HOME.get(lang.code())
    for s in parse_series(summary):
        if s["label"] == home and s["xs"]:
            return s["xs"][-1], s["ys"][-1]
    return None


def same_definition(national: dict, summary: str, last_year: int):
    """Năm chung gần nhất mà hai nguồn gần trùng nhau (lệch ≤ TOLERANCE) -> năm đó; lệch nhiều / không có năm chung -> None.
    So trên chuỗi "theo năm" của nước người xem trong tóm tắt (chuỗi lấy mốc 5 năm + năm đầu + năm cuối)."""
    home = HOME.get(lang.code())
    ours = next((dict(zip(s["xs"], s["ys"])) for s in parse_series(summary) if s["label"] == home), {})
    for y in sorted((y for y in ours if y in national and y > last_year - CHECK_YEARS), reverse=True):
        a, b = ours[y], national[y]
        if a == b or (a and abs(a - b) / abs(a) <= TOLERANCE):
            return y
        return None              # năm chung gần nhất đã lệch: khác định nghĩa, không tìm năm khác cho "khớp"
    return None


def _unit_of(summary: str) -> str:
    m = re.search(r"^(?:Chỉ số|지표):\s*.+?\s*\(([^()\n]*)\)\s*[.。]", str(summary or ""), re.M)
    return m.group(1).strip() if m else ""


def update_line(year: int, value: float, old_year: int, old_value: float, unit: str, source: str,
                prelim: bool) -> str:
    """Dòng chèn vào tóm tắt. Giữ đúng khuôn — parse_update đọc lại."""
    home = HOME[lang.code()]
    val = lambda v: lang.with_unit(vn_number(v), unit)
    return lang.pick(
        vi=f"{MARK['vi']}: {home} năm {year} là {val(value)} (nguồn: {source}{', số sơ bộ' if prelim else ''})."
           f" Số của {home} trong bảng chung ở trên mới tới năm {old_year} ({val(old_value)}): thứ hạng và so sánh với"
           f" nước khác vẫn theo năm của bảng chung (nói rõ năm); khi nói số HIỆN TẠI của {home} phải dùng số năm {year}.",
        ko=f"{MARK['ko']}: {home} {year}년 {val(value)}(출처: {source}{', 잠정치' if prelim else ''})."
           f" 위 비교표의 {home} 수치는 {old_year}년({val(old_value)})까지임: 순위와 다른 나라와의 비교는 비교표 연도 기준"
           f"(연도 명시); {home}의 '현재' 수치를 말할 때는 반드시 {year}년 수치를 사용.")


_UPDATE = {
    "vi": re.compile(rf"^{re.escape(MARK['vi'])}: (?P<home>.+?) năm (?P<y>\d{{4}}) là (?P<v>[\d.,]+)[^\n]*?\(nguồn: "
                     rf"(?P<src>[^,)]+)[^\n]*?mới tới năm (?P<yo>\d{{4}}) \((?P<vo>[\d.,]+)", re.M),
    "ko": re.compile(rf"^{re.escape(MARK['ko'])}: (?P<home>\S+) (?P<y>\d{{4}})년 (?P<v>[\d.,]+)[^\n]*?\(출처: "
                     rf"(?P<src>[^,)]+)[^\n]*?수치는 (?P<yo>\d{{4}})년\((?P<vo>[\d.,]+)", re.M),
}


def parse_update(summary: str):
    """Đọc lại dòng update_line -> {"home", "year", "value", "old_year", "old_value", "source"} hoặc None."""
    m = _UPDATE[lang.code() if lang.code() in _UPDATE else "vi"].search(str(summary or ""))
    if not m:
        return None
    try:
        return {"home": m.group("home"), "year": int(m.group("y")), "value": lang.parse(m.group("v")),
                "old_year": int(m.group("yo")), "old_value": lang.parse(m.group("vo")), "source": m.group("src").strip()}
    except ValueError:
        return None


def annotate(item: dict, spec: dict) -> bool:
    """Chèn dòng số mới hơn vào tóm tắt của một ý tưởng nếu nguồn quốc gia có năm mới hơn VÀ cùng định nghĩa.
    Trả về True nếu đã chèn."""
    summary = str(item.get("summary") or "")
    if parse_update(summary):
        return False
    latest = home_latest(summary)
    if not latest:
        return False
    old_year, old_value = latest
    national, prelim = national_series(spec)
    newer = [y for y in national if y > old_year]
    if not newer:
        return False
    if same_definition(national, summary, old_year) is None:
        log.info("Số quốc gia %s (%s) lệch định nghĩa với bảng chung — không ghép", spec.get("tbl"), item.get("title"))
        return False
    year = max(newer)
    value = national[year]
    if vn_number(value) == vn_number(old_value):
        return False                  # đọc lên như nhau: không có gì mới để nói
    source = SOURCE_LABEL.get(spec["kind"], {}).get(lang.code(), spec["kind"])
    line = update_line(year, value, old_year, old_value, _unit_of(summary) or spec.get("unit", ""), source,
                       year in prelim)
    lines = summary.split("\n")
    item["summary"] = "\n".join(lines[:1] + [line] + lines[1:])
    log.info("Số mới nhất của nước người xem: %s -> năm %d (%s)", item.get("title"), year, vn_number(value))
    return True


def refresh(items: list, cfg: dict) -> int:
    """Gắn số mới nhất của nước người xem cho các ý tưởng bảng số (cấu hình `sources.national.indicators`, mỗi dòng
    `keys`: mã World Bank / slug OWID). Nguồn quốc gia lỗi / thiếu khoá thì bỏ qua, không sập. -> số ý tưởng đã gắn."""
    specs = {}
    for spec in (cfg or {}).get("indicators") or []:
        if spec.get("kind") in FETCHERS:
            for key in spec.get("keys") or []:
                specs[str(key)] = spec
    if not specs:
        return 0
    done = 0
    for item in items:
        key = url_key(item.get("url"))
        spec = specs.get(key[1]) if key and key[0] in ("wb", "wb_world", "wb_race", "owid") else None
        if not spec:
            continue
        try:
            done += annotate(item, spec)
        except Exception as exc:          # mạng / khoá / bảng đổi khuôn: giữ ý tưởng như cũ
            log.warning("Không lấy được số quốc gia cho %s: %s", key[1], exc)
    return done
