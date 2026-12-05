"""Đọc GRDP bình quân đầu người + dân số trung bình của 34 tỉnh, thành phố từ PHỤ LỤC Niên giám thống kê quốc gia
-> assets/data/vn_grdp.json (nguồn của src/sources/grdp.py — dạng video "một tỉnh ngang cả một nước", 05/12/2026).

Vì sao đọc PDF: cổng PX-Web của Cục Thống kê không có nhóm Tài khoản quốc gia (không API cho GRDP). Niên giám 2025 có
phụ lục 34 tỉnh, thành phố theo địa giới MỚI với chuỗi 2020-2025 do chính Cục tính lại (không phải máy cộng 63 tỉnh cũ):
  Biểu 43 "Tổng sản phẩm trên địa bàn bình quân đầu người phân theo địa phương" (triệu đồng),
  Biểu 6  "Dân số trung bình phân theo địa phương" (nghìn người).
Niên giám KHÔNG có bảng quy mô GRDP theo tỉnh -> quy mô = bình quân đầu người x dân số (src/sources/grdp.py).

Mỗi năm một lần, khi có niên giám mới:
    1. tải PDF niên giám vào một thư mục TẠM (file từ ngoài — chỉ đọc chữ, không chạy gì trong đó);
    2. python -I tools/build_vn_grdp.py <đường dẫn PDF> <url của PDF> <năm niên giám> [trang bắt đầu tìm]
       (cần pdfplumber; đọc chữ ~1.500 trang mất ~10 phút — biết trang phụ lục thì đưa vào cho nhanh, vd 1140)
    3. chạy tests/test_grdp.py (chốt vài số đã đối chiếu tay) rồi commit file JSON.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "assets" / "data" / "vn_grdp.json"

APPENDIX = "PHỤ LỤC: SỐ LIỆU MỘT SỐ CHỈ TIÊU KINH TẾ - XÃ HỘI CHỦ YẾU CỦA 34 TỈNH"
TABLES = {"per_capita": "Tổng sản phẩm trên địa bàn bình quân đầu người",     # Biểu 43, triệu đồng
          "population": "Dân số trung bình phân theo địa phương"}             # Biểu 6, nghìn người
NATIONAL = "CẢ NƯỚC"
ROW = re.compile(r"^(?P<name>[^\d]+?)\s+(?P<nums>(?:-?\d[\d.]*(?:,\d+)?\s+){3,}-?\d[\d.]*(?:,\d+)?)$")


def _norm(text: str) -> str:
    """Chữ trong PDF có thể ở dạng tổ hợp (NFD) và tiêu đề bị ngắt dòng -> NFC + gộp khoảng trắng để so chuỗi."""
    return " ".join(unicodedata.normalize("NFC", text or "").split())


def _number(tok: str) -> float:
    return float(tok.replace(".", "").replace(",", "."))


def parse_page(text: str, years_hint: list = None):
    """Một trang bảng -> (năm [..], {tên: [giá trị theo năm]}, có "Sơ bộ", có "Ước tính")."""
    lines = [_norm(l) for l in unicodedata.normalize("NFC", text).split("\n") if l.strip()]
    head = " ".join(lines[:9])
    years = [int(y) for y in re.findall(r"(?<!\d)(20\d{2})(?!\d)", head)]
    years = sorted(dict.fromkeys(y for y in years if 2000 <= y <= 2100)) or (years_hint or [])
    rows = {}
    for line in lines:
        m = ROW.match(line)
        if not m:
            continue
        nums = [_number(t) for t in m.group("nums").split()]
        if years and len(nums) == len(years):
            rows[m.group("name").strip(" .-")] = nums
    return years, rows, "Sơ bộ" in head, "Ước tính" in head


def province_code(name: str):
    """Tên trong niên giám ("TP. Hồ Chí Minh", "Huế", "CẢ NƯỚC - WHOLE COUNTRY") -> mã tỉnh mới / NATIONAL / None (vùng)."""
    from src.render.geo import code_of
    if name.upper().startswith(NATIONAL):
        return NATIONAL
    code = code_of(name)
    return code if str(code or "").startswith("VNP:") else None


def extract(pdf_path: str, first_page: int = 1) -> dict:
    import pdfplumber
    out = {k: {} for k in TABLES}
    status = {}
    with pdfplumber.open(pdf_path) as pdf:
        start = next(i for i in range(max(first_page - 1, 0), len(pdf.pages))
                     if APPENDIX in _norm(pdf.pages[i].extract_text())[:500])
        years_of = {}
        for page in pdf.pages[start:]:
            text = page.extract_text() or ""
            top = _norm(text)[:300]
            for key, title in TABLES.items():
                if title not in top or "Biểu" in top[:20]:          # trang mục lục ("Biểu Trang") thì bỏ
                    continue
                years, rows, prel, est = parse_page(text, years_of.get(key))
                if not rows:
                    continue
                years_of[key] = years
                if key == "per_capita" and years:
                    if est:
                        status[str(years[-1])] = "ước tính"
                    if prel and len(years) >= 2:
                        status[str(years[-2] if est else years[-1])] = "sơ bộ"
                for name, nums in rows.items():
                    code = province_code(name)
                    if code:
                        out[key].setdefault(code, {}).update({str(y): v for y, v in zip(years, nums)})
    return {"per_capita": out["per_capita"], "population": out["population"], "status": status}


def main(argv: list) -> None:
    if len(argv) < 3:
        sys.exit(__doc__)
    pdf_path, url, edition = argv[0], argv[1], int(argv[2])
    data = extract(pdf_path, int(argv[3]) if len(argv) > 3 else 1)
    provinces = sorted(c for c in data["per_capita"] if c != NATIONAL)
    missing = sorted(set(provinces) ^ set(c for c in data["population"] if c != NATIONAL))
    if len(provinces) != 34 or missing:
        sys.exit(f"Đọc được {len(provinces)}/34 tỉnh, lệch giữa hai bảng: {missing} — kiểm lại trang PDF")
    doc = {
        "source": f"Cục Thống kê (Bộ Tài chính) — Niên giám thống kê quốc gia {edition}, phụ lục 34 tỉnh, thành phố:"
                  " Biểu 43 (GRDP bình quân đầu người, triệu đồng), Biểu 6 (dân số trung bình, nghìn người)",
        "url": url, "edition": edition, "status": data["status"],
        "national": {"per_capita": data["per_capita"].get(NATIONAL, {}),
                     "population": data["population"].get(NATIONAL, {})},
        "per_capita": {c: data["per_capita"][c] for c in provinces},
        "population": {c: data["population"][c] for c in provinces},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    print(f"{OUT}: 34 tỉnh, năm {sorted(next(iter(doc['per_capita'].values())))}, trạng thái {doc['status']}")


if __name__ == "__main__":
    main(sys.argv[1:])
