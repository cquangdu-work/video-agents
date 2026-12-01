"""Bản đồ Việt Nam theo 34 tỉnh/thành (sau sáp nhập 7/2025) cho kênh tiếng Việt — từ Natural Earth 1:10m admin 1
(phạm vi công cộng), gộp 63 tỉnh cũ theo Nghị quyết 202/2025/QH15.

    # tải bản gốc (một lần, ~40 MB) — cùng file với tools/build_kr_provinces.py:
    curl -L -o admin1_10m.geojson https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_1_states_provinces.geojson
    # shapely chỉ cần lúc DỰNG file này (gộp đa giác), không phải thư viện của dây chuyền:
    python -m venv geo-venv && geo-venv/Scripts/pip install shapely
    geo-venv/Scripts/python tools/build_vn_provinces.py admin1_10m.geojson assets/geo/vn_provinces.json

Việc script làm:
1. Ghép 63 tỉnh cũ theo MÃ ISO 3166-2 (không theo tên: Natural Earth ghi nhầm tên VN-39 "Đông Nam Bộ" = Đồng Nai, VN-53
   "Đông Bắc" = Bắc Kạn, VN-66 "Đồng Bằng Sông Hồng" = Hưng Yên — hình và mã thì đúng, đã soát vị trí).
2. Gộp hình các tỉnh cũ thành 34 tỉnh mới (sáp nhập nguyên tỉnh, không chia tách -> ranh giới mới đúng bằng ranh giới cũ).
   `members`: tên 63 tỉnh cũ — src/sources/gso.py cộng số của bảng Cục Thống kê (vẫn theo 63 tỉnh) thành 34 tỉnh.
3. Nền (không tô số): Trung Quốc, Lào, Campuchia, Thái Lan, Myanmar trong CONTEXT_BBOX -> `context`.
4. Bỏ đảo nhỏ hơn MIN_EXTENT độ, giảm điểm (Ramer–Douglas–Peucker), làm tròn 3 chữ số thập phân.
Hoàng Sa (thuộc Đà Nẵng), Trường Sa (thuộc Khánh Hòa) không có trong Natural Earth -> src/render/geo.py tự vẽ, cùng màu
tỉnh sở hữu, có tên (luật Đo đạc và Bản đồ của Việt Nam).
"""
import json
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_asia_map import polygons, simplify  # noqa: E402

BBOX = (101.9, 6.8, 116.8, 23.5)          # kinh độ trái, vĩ độ dưới, phải, trên — đủ Lai Châu, Cà Mau, Hoàng Sa, Trường Sa
TOLERANCE = 0.008
MIN_EXTENT = 0.06
MIN_EXTENT_CONTEXT = 0.3
CONTEXT = ("CHN", "LAO", "KHM", "THA", "MMR")
# Nền cắt theo khung RỘNG hơn khung bản đồ: chạy ra tới mép ảnh thay vì thành một khối chữ nhật quanh Việt Nam (dựng thử
# 01/12: cắt theo BBOX thì Lào/Campuchia/Trung Quốc thành hình hộp có cạnh thẳng ở mép trái và mép trên)
CONTEXT_BBOX = (94.0, 4.0, 124.0, 28.0)
SNAP = 0.0005                             # nở rồi co lại chừng này độ khi gộp: lấp khe mảnh giữa hai tỉnh cũ

# Tỉnh mới -> [(mã ISO tỉnh cũ, tên tỉnh cũ)], tỉnh đầu là nơi đặt trung tâm hành chính. 11 tỉnh giữ nguyên + 23 tỉnh gộp.
MERGE = {
    "Hà Nội": [("VN-HN", "Hà Nội")],
    "Huế": [("VN-26", "Thừa Thiên Huế")],
    "Lai Châu": [("VN-01", "Lai Châu")],
    "Điện Biên": [("VN-71", "Điện Biên")],
    "Sơn La": [("VN-05", "Sơn La")],
    "Lạng Sơn": [("VN-09", "Lạng Sơn")],
    "Quảng Ninh": [("VN-13", "Quảng Ninh")],
    "Thanh Hóa": [("VN-21", "Thanh Hóa")],
    "Nghệ An": [("VN-22", "Nghệ An")],
    "Hà Tĩnh": [("VN-23", "Hà Tĩnh")],
    "Cao Bằng": [("VN-04", "Cao Bằng")],
    "Tuyên Quang": [("VN-07", "Tuyên Quang"), ("VN-03", "Hà Giang")],
    "Lào Cai": [("VN-02", "Lào Cai"), ("VN-06", "Yên Bái")],
    "Thái Nguyên": [("VN-69", "Thái Nguyên"), ("VN-53", "Bắc Kạn")],
    "Phú Thọ": [("VN-68", "Phú Thọ"), ("VN-70", "Vĩnh Phúc"), ("VN-14", "Hòa Bình")],
    "Bắc Ninh": [("VN-56", "Bắc Ninh"), ("VN-54", "Bắc Giang")],
    "Hưng Yên": [("VN-66", "Hưng Yên"), ("VN-20", "Thái Bình")],
    "Hải Phòng": [("VN-HP", "Hải Phòng"), ("VN-61", "Hải Dương")],
    "Ninh Bình": [("VN-18", "Ninh Bình"), ("VN-63", "Hà Nam"), ("VN-67", "Nam Định")],
    "Quảng Trị": [("VN-25", "Quảng Trị"), ("VN-24", "Quảng Bình")],
    "Đà Nẵng": [("VN-DN", "Đà Nẵng"), ("VN-27", "Quảng Nam")],
    "Quảng Ngãi": [("VN-29", "Quảng Ngãi"), ("VN-28", "Kon Tum")],
    "Gia Lai": [("VN-30", "Gia Lai"), ("VN-31", "Bình Định")],
    "Khánh Hòa": [("VN-34", "Khánh Hòa"), ("VN-36", "Ninh Thuận")],
    "Lâm Đồng": [("VN-35", "Lâm Đồng"), ("VN-72", "Đắk Nông"), ("VN-40", "Bình Thuận")],
    "Đắk Lắk": [("VN-33", "Đắk Lắk"), ("VN-32", "Phú Yên")],
    "TP. Hồ Chí Minh": [("VN-SG", "TP. Hồ Chí Minh"), ("VN-57", "Bình Dương"), ("VN-43", "Bà Rịa - Vũng Tàu")],
    "Đồng Nai": [("VN-39", "Đồng Nai"), ("VN-58", "Bình Phước")],
    "Tây Ninh": [("VN-37", "Tây Ninh"), ("VN-41", "Long An")],
    "Cần Thơ": [("VN-CT", "Cần Thơ"), ("VN-52", "Sóc Trăng"), ("VN-73", "Hậu Giang")],
    "Vĩnh Long": [("VN-49", "Vĩnh Long"), ("VN-50", "Bến Tre"), ("VN-51", "Trà Vinh")],
    "Đồng Tháp": [("VN-45", "Đồng Tháp"), ("VN-46", "Tiền Giang")],
    "Cà Mau": [("VN-59", "Cà Mau"), ("VN-55", "Bạc Liêu")],
    "An Giang": [("VN-44", "An Giang"), ("VN-47", "Kiên Giang")],
}
# Tên ngắn trên hình + cách gọi khác của TỈNH MỚI (tên tỉnh cũ KHÔNG là cách gọi: "Bình Dương" không phải TP.HCM)
SHORT = {"TP. Hồ Chí Minh": "TP.HCM"}
ALIASES = {
    "TP. Hồ Chí Minh": ["Thành phố Hồ Chí Minh", "TP Hồ Chí Minh", "TP.Hồ Chí Minh", "Hồ Chí Minh", "TPHCM", "TP.HCM"],
    "Huế": ["Thành phố Huế", "TP. Huế"],
    "Hà Nội": ["Thành phố Hà Nội", "TP. Hà Nội"],
    "Hải Phòng": ["Thành phố Hải Phòng", "TP. Hải Phòng"],
    "Đà Nẵng": ["Thành phố Đà Nẵng", "TP. Đà Nẵng"],
    "Cần Thơ": ["Thành phố Cần Thơ", "TP. Cần Thơ"],
    "Thanh Hóa": ["Thanh Hoá"], "Khánh Hòa": ["Khánh Hoà"],
}
# Vị trí đúng của 3 tỉnh Natural Earth ghi nhầm tên (kinh độ, vĩ độ khoảng giữa tỉnh) — soát trước khi gộp
CHECK = {"VN-39": (107.1, 11.1), "VN-53": (105.8, 22.2), "VN-66": (106.05, 20.8)}
# Đảo Natural Earth gán nhầm tỉnh: (từ, sang, khung kinh/vĩ độ, tên). Côn Đảo thuộc Bà Rịa - Vũng Tàu (nay là đặc khu của
# TP.HCM), Natural Earth ghi vào Sóc Trăng. Đã soát mọi đảo cách đất chính > 0,25° (Phú Quốc, Cô Tô, Phú Quý: đúng tỉnh).
REASSIGN = [("VN-52", "VN-43", (106.3, 8.4, 106.9, 8.95), "Côn Đảo")]


def _extent(ring) -> float:
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return max(max(xs) - min(xs), max(ys) - min(ys))


def _shape(geometry):
    from shapely.geometry import shape
    g = shape(geometry)
    return g if g.is_valid else g.buffer(0)


def _rings(geom, min_extent: float) -> list:
    """Hình shapely (đã cắt theo khung) -> các vòng ngoài đã giảm điểm."""
    out = []
    parts = getattr(geom, "geoms", [geom])
    for part in parts:
        if part.geom_type != "Polygon" or part.is_empty:
            continue
        ring = [list(p[:2]) for p in part.exterior.coords]
        if len(ring) < 4 or _extent(ring) < min_extent:
            continue
        small = simplify(ring, TOLERANCE)
        small = [[round(x, 3), round(y, 3)] for x, y in small]
        small = [p for i, p in enumerate(small) if i == 0 or p != small[i - 1]]
        if len(small) >= 4:
            out.append(small)
    return out


def key(name: str) -> str:
    """Khoá so tên tỉnh: bỏ dấu, chữ thường, bỏ "TP." / "Thành phố" và mọi dấu cách, gạch nối."""
    s = unicodedata.normalize("NFD", str(name)).replace("đ", "d").replace("Đ", "D")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn").lower()
    for w in ("thanh pho", "tp.", "tp "):
        s = s.replace(w, "")
    return "".join(ch for ch in s if ch.isalnum())


def main(src: str, dst: str):
    from shapely.geometry import box
    from shapely.ops import unary_union
    data = json.load(open(src, encoding="utf-8"))
    frame, wide = box(*BBOX), box(*CONTEXT_BBOX)
    old, context = {}, {}
    for feat in data["features"]:
        p = feat["properties"]
        if p.get("adm0_a3") == "VNM":
            old[p["iso_3166_2"]] = _shape(feat["geometry"])
        elif p.get("adm0_a3") in CONTEXT:
            g = _shape(feat["geometry"])
            if g.intersects(wide):
                context.setdefault(p["adm0_a3"], []).append(g.intersection(wide))
    want = {iso for members in MERGE.values() for iso, _ in members}
    if set(old) != want or len(want) != 63:
        raise SystemExit(f"mã tỉnh cũ không khớp: thiếu {sorted(want - set(old))}, thừa {sorted(set(old) - want)}")
    for iso, (lon, lat) in CHECK.items():
        c = old[iso].centroid
        if abs(c.x - lon) > 0.6 or abs(c.y - lat) > 0.6:
            raise SystemExit(f"{iso} nằm ở ({c.x:.2f}, {c.y:.2f}), không phải tỉnh mong đợi quanh ({lon}, {lat})")
    for frm, to, area, name in REASSIGN:
        piece = old[frm].intersection(box(*area))
        if piece.is_empty:
            raise SystemExit(f"không thấy {name} trong {frm} — kiểm lại bản Natural Earth")
        old[frm] = old[frm].difference(box(*area))
        old[to] = old[to].union(piece)
        print(f"{name}: chuyển từ {frm} sang {to}")
    provinces = {}
    for name, members in MERGE.items():
        merged = unary_union([old[iso].buffer(SNAP) for iso, _ in members]).buffer(-SNAP)
        rings = _rings(merged.intersection(frame), MIN_EXTENT)
        if not rings:
            raise SystemExit(f"{name} không còn hình nào sau khi lọc")
        provinces[f"VNP:{name}"] = {"name": SHORT.get(name, name), "full": name, "aliases": ALIASES.get(name, []),
                                    "members": [m for _, m in members], "iso_old": [iso for iso, _ in members],
                                    "rings": rings}
    ctx = []
    for code in CONTEXT:
        if code in context:
            ctx += _rings(unary_union([g.buffer(SNAP) for g in context[code]]).buffer(-SNAP), MIN_EXTENT_CONTEXT)
    out = {"source": "Made with Natural Earth — 1:10m admin 1 states/provinces (public domain); 34 tỉnh/thành theo"
                     " Nghị quyết 202/2025/QH15 (gộp nguyên tỉnh cũ)",
           "bbox": list(BBOX), "countries": provinces, "context": ctx}
    Path(dst).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    points = sum(len(r) for c in provinces.values() for r in c["rings"]) + sum(len(r) for r in ctx)
    print(f"{len(provinces)} tỉnh/thành, {len(ctx)} vòng nền, {points} điểm -> {dst}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main(sys.argv[1], sys.argv[2])
