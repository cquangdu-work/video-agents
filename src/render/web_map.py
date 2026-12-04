"""Bản đồ và cuộc đua số liệu cho engine Remotion — phần ĐỊA LÝ và SỐ LIỆU tính ở đây.

Python làm hết những gì có luật: phép chiếu (src/render/geo.py), Hoàng Sa + Trường Sa
(geo.VN_ISLANDS, luôn vẽ, cùng màu Việt Nam, có tên), ô phóng to Biển Đông trên bản đồ thế giới
(geo.INSET_BBOX), tên nước theo cách gọi của Việt Nam, thứ hạng (cùng hàm với lời đọc).
Kết quả là đường vẽ SVG theo điểm ảnh khung 1080x1920 — Remotion (render-web/src/scenes/
MapRace.tsx) chỉ tô màu và cho chuyển động, không tự quyết định gì về bản đồ.
"""
from .. import lang
from .base import fmt_num
from .templates import country_color_key, label_decimals

# Khung Manim 9 x 16 đơn vị <-> 1080 x 1920 điểm ảnh
U = 120.0


def _px(pt) -> tuple:
    return round((pt[0] + 4.5) * U, 1), round((8.0 - pt[1]) * U, 1)


def _units(cx_px: float, cy_px: float) -> tuple:
    return (cx_px - 540) / U, (960 - cy_px) / U


def _path(rings, to_xy, close=True) -> str:
    out = []
    for ring in rings:
        if len(ring) < 3:
            continue
        pts = [_px(to_xy(lon, lat)) for lon, lat in ring]
        out.append("M" + " L".join(f"{x},{y}" for x, y in pts) + (" Z" if close else ""))
    return " ".join(out)


def _mix(a: str, b: str, k: float) -> str:
    """Pha màu hex a -> b theo tỷ lệ k (giống interpolate_color của Manim)."""
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * k):02X}" for x, y in zip(ca, cb))


def _label_width(text: str, size: float) -> float:
    """Ước lượng bề ngang chữ đậm (để không tràn mép). Chữ Hàn gần vuông (~0,95em) — tính chung 0,56em như chữ Latin
    (trước 03/12/2026) làm nhãn tiếng Hàn dài gần gấp đôi ước lượng và tràn mép khung."""
    return sum(0.95 if "가" <= ch <= "힣" else 0.56 for ch in str(text)) * size


SAFE_Y_MIN, SAFE_Y_MAX = 310.0, 1320.0          # vùng an toàn dọc: dưới SceneTitle (196), trên Captions (1395)
# Vùng an toàn ngang (05/12/2026): cột nút Thích / Bình luận / Chia sẻ của Shorts (Reels, TikTok tương tự) che dải
# ~175 px bên phải từ khoảng y 1000 trở xuống. Soát khung thật có mặt nạ giao diện: Hoàng Sa / Trường Sa (kênh Việt) và
# 독도 / 동해 (kênh Hàn) trong ô phóng to bản đồ thế giới, thang màu 17 시도 nằm đúng dưới nút -> thứ gì ở y >= 1000
# phải kết thúc trước SAFE_X_MAX.
SAFE_X_MAX = 900.0


def _safe_y(y: float) -> float:
    return round(min(max(float(y), SAFE_Y_MIN), SAFE_Y_MAX), 1)


# ------------------------------------------------------------------------- bản đồ
ASIA_BOX = dict(cx=540, cy=790, w=1000, h=780)          # bản đồ châu Á: y 400..1180
WORLD_BOX = dict(cx=540, cy=720, w=1040, h=540)         # bản đồ thế giới: y ~466..974
INSET = dict(cx=740, cy=1170, size=320)                 # ô phóng to Biển Đông (thế giới): x 580..900 (SAFE_X_MAX)
WORLD_PANEL_W = 500       # bảng số bản đồ thế giới (x 60..560) chừa chỗ cho ô phóng to; tên dài tự thu chữ (MapRace.tsx)


def map_props(p: dict, colors: dict) -> dict:
    from ..sources.datatable import ranks_desc
    from .geo import (LEAD_TO, clip_ring, code_of, country_box, display_name, focus_countries, inset_bbox,
                      islands, label_at, load_map, projector, sea_labels)
    ISLANDS, INSET_BBOX, LABEL_AT = islands(), inset_bbox(), label_at()     # theo góc nhìn của kênh
    FOCUS = focus_countries()                    # [(mã, khoá màu)]: Việt+Hàn (kênh Việt) | Hàn+Nhật (kênh Hàn)
    anchor, anchor_key = FOCUS[0]
    dec = int(p.get("decimals", 0) or 0)
    if p.get("region") in ("kr", "kr_sgg", "vn"):
        return province_props(p, colors, p["region"])
    region = "world" if p.get("region") == "world" else "asia"
    data, given = {}, {}
    for it in p.get("items") or []:
        code = it.get("code") or code_of(it.get("label"))
        if code:
            data[code] = (str(it.get("label")), float(it["value"]))
            if isinstance(it.get("rank"), int):
                given[code] = it["rank"]
    rank = {**ranks_desc({k: v[1] for k, v in data.items()}), **given}
    order = sorted(data, key=lambda k: data[k][1])           # thấp -> cao
    n = len(order)
    low, high = colors["surface"], colors["accent"]
    shade = {k: _mix(low, high, 0.15 + 0.85 * r / max(n - 1, 1)) for r, k in enumerate(order)}
    locator = bool(p.get("locator"))      # cảnh ĐỊNH VỊ (locator_props): nước được nhắc tên tô màu nhấn, không số
    if locator:
        shade = {k: high for k in data}
    vn_color = shade.get(anchor, colors["muted"])         # màu đảo tự vẽ = màu nước "ta"
    fmt = lambda v: fmt_num(v, label_decimals(v, dec))

    box = WORLD_BOX if region == "world" else ASIA_BOX
    cx, cy = _units(box["cx"], box["cy"])
    to_xy = projector(box["w"] / U, box["h"] / U, (cx, cy), region)
    countries = load_map(region)["countries"]
    small = 1.5 if region == "world" else 1.0

    fills, outline = [], []
    for code, c in countries.items():
        d = _path(c["rings"], to_xy)
        outline.append(d)
        if code not in data:
            continue
        xs = [q[0] for ring in c["rings"] for q in ring]
        ys = [q[1] for ring in c["rings"] for q in ring]
        f = {"code": code, "d": d, "color": shade[code], "k": order.index(code) / max(n - 1, 1)}
        if max(xs) - min(xs) < small and max(ys) - min(ys) < small:   # nhỏ quá không thấy: thêm chấm
            f["dot"] = list(_px(to_xy((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))) + [
                5 if region == "world" else 8]
        fills.append(f)
    fills.sort(key=lambda f: f["k"])

    # Hoàng Sa, Trường Sa (kênh Việt) / Dokdo (kênh Hàn): LUÔN vẽ (Natural Earth không có), cùng màu nước "ta"
    island_pts = [list(_px(to_xy(lon, lat))) for _, spots, _, _ in ISLANDS for lon, lat in spots]
    island_labels = []
    if region == "asia":
        # cỡ 19: bản đồ châu Á ~12,5 điểm ảnh/độ kinh -> "Hoàng Sa" dài ~85 điểm ảnh, dừng ở ~119,9°E
        # sát bờ Luzon; cỡ 23 thì chữ đè lên Philippines (đo 16/11/2026)
        for name, _, (lab_lon, lab_lat), align in ISLANDS:
            x, y = _px(to_xy(lab_lon, lab_lat))
            island_labels.append({"text": name, "x": x, "y": y, "anchor": "start" if align == "left" else "middle",
                                  "size": 19, "color": colors[anchor_key] if anchor in data else colors["muted"]})
        for name, (lon, lat) in sea_labels():                  # tên biển theo góc nhìn của kênh (동해)
            x, y = _px(to_xy(lon, lat))
            island_labels.append({"text": name, "x": x, "y": y, "anchor": "middle", "size": 19,
                                  "color": colors["muted"]})

    marks = []
    for code, key in FOCUS:
        if code in data and not locator:
            marks.append({"d": _path(countries[code]["rings"], to_xy), "color": colors[key]})

    out = {"region": region, "title": str(p.get("title", "")), "outline": " ".join(outline), "fills": fills,
           "islands": island_pts, "islandColor": vn_color, "islandLabels": island_labels, "marks": marks}
    focus_code = next((c for c in data if locator), None) or (anchor if anchor in countries else None)
    if focus_code and focus_code in countries:
        ring = max(countries[focus_code]["rings"], key=lambda r: _extent(r))
        fx, fy = _px(to_xy((min(q[0] for q in ring) + max(q[0] for q in ring)) / 2,
                           (min(q[1] for q in ring) + max(q[1] for q in ring)) / 2))
        out["focusOrigin"] = [round(min(max(fx, 180.0), 900.0), 1), round(min(max(fy, 480.0), 920.0), 1)]
    if locator:
        names = []
        for code in data:
            marks.append({"d": _path(countries[code]["rings"], to_xy), "color": high})
            # tâm của vùng LỚN NHẤT (Nga trải -180..180°, Mỹ có Alaska: tâm khung chung rơi ra nước khác)
            ring = max(countries[code]["rings"], key=lambda r: _extent(r))
            x, y = _px(to_xy((min(q[0] for q in ring) + max(q[0] for q in ring)) / 2,
                             (min(q[1] for q in ring) + max(q[1] for q in ring)) / 2))
            size = 40 if region == "asia" else 34
            text = display_name(code)
            half = _label_width(text, size) / 2
            x = min(max(x, 40 + half), 1040 - half)              # tên không tràn mép khung
            names.append({"text": text, "x": round(x, 1), "y": _safe_y(y - size * 0.9), "anchor": "middle",
                          "size": size, "color": colors["text"]})
        out["names"] = names
        out["locator"] = True
        if region == "asia":
            return out

    # thang màu thấp -> cao
    if order and not locator:
        caption = " · ".join(x for x in (str(p.get("year") or ""), str(p.get("unit") or "")) if x)
        out["legend"] = {"stops": [_mix(low, high, 0.15 + 0.85 * i / 9) for i in range(10)],
                         "lo": fmt(data[order[0]][1]), "hi": fmt(data[order[-1]][1]), "caption": caption,
                         "y": 1000 if region == "world" else 1205}

    if region == "asia":
        callouts = []
        for code, key in FOCUS:
            if code not in data:
                continue
            b = country_box(code)
            lead = LEAD_TO.get(code, ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
            tag = LABEL_AT.get(code, (b[2] + 3, (b[1] + b[3]) / 2))
            tx, ty = _px(to_xy(*tag))
            callouts.append({"label": data[code][0], "value": fmt(data[code][1]), "color": colors[key],
                             "x": min(tx, 1040 - 110), "y": _safe_y(ty), "to": list(_px(to_xy(*lead)))})
        out["callouts"] = callouts
        return out

    # ---- thế giới: ô phóng to Biển Đông (vẽ từ bản đồ châu Á, chi tiết hơn) + khung số
    lon0, lat0, lon1, lat1 = INSET_BBOX
    icx, icy = _units(INSET["cx"], INSET["cy"])
    to_in = projector(INSET["size"] / U, INSET["size"] / U, (icx, icy), "asia", bbox=INSET_BBOX)
    frame = [_px(to_in(lon0, lat1)), _px(to_in(lon1, lat0))]          # góc trên-trái, dưới-phải
    inset_shapes = []
    for code, c in load_map("asia")["countries"].items():
        rings = [r for r in (clip_ring(ring, INSET_BBOX) for ring in c["rings"]) if len(r) >= 3]
        if not rings:
            continue
        filled = code in data
        inset_shapes.append({
            "d": _path(rings, to_in), "fill": shade.get(code), "vn": code == anchor,
            "stroke": colors[anchor_key] if code == anchor else colors["background"] if filled else colors["muted"]})
    inset_islands = [list(_px(to_in(lon, lat))) for _, spots, _, _ in ISLANDS for lon, lat in spots]
    inset_labels = []
    for name, (lon, lat) in sea_labels():
        x, y = _px(to_in(lon, lat))
        inset_labels.append({"text": name, "x": x, "y": y, "anchor": "middle", "size": 20, "color": colors["muted"]})
    for name, _, (lab_lon, lab_lat), align in ISLANDS:
        x, y = _px(to_in(lab_lon, lab_lat))
        size = 20
        text_anchor = "start" if align == "left" else "middle"
        right = x + (_label_width(name, size) if text_anchor == "start" else _label_width(name, size) / 2)
        x -= max(0.0, right - (frame[1][0] - 8))                   # chữ không chạm mép ô
        inset_labels.append({"text": name, "x": round(x, 1), "y": y, "anchor": text_anchor, "size": size,
                             "color": colors[anchor_key]})
    mark = [_px(to_xy(lon0, lat1)), _px(to_xy(lon1, lat0))]
    if locator:                               # ô phóng to vẫn có (tên đảo), không bảng số
        out["inset"] = {"frame": frame, "shapes": inset_shapes, "islands": inset_islands, "labels": inset_labels,
                        "mark": mark, "background": colors["background"]}
        return out
    total = int(p.get("total") or n)
    rows = []
    for code, key in FOCUS:
        if code in data:
            rows.append((data[code][0], data[code][1], colors[key], rank[code]))
    if order and order[-1] not in [c for c, _ in FOCUS]:
        top = order[-1]
        rows.append((lang.pick(vi="Cao nhất: ", ko="1위: ") + display_name(top), data[top][1], colors["accent"],
                     rank[top]))
    panel, ranks_shown = [], []
    for label, value, color, r in rows:
        # nửa dưới bảng nói "thấp thứ 2/214" (khớp tóm tắt), không "cao thứ 213/214"
        from_bottom = 1 + sum(1 for _, v in data.values() if v < value)
        pos = (lang.pick(vi=f"cao thứ {r}/{total}", ko=f"{total}곳 중 {r}위") if r <= total / 2
               else lang.pick(vi=f"thấp thứ {from_bottom}/{total}", ko=f"하위 {from_bottom}위/{total}"))
        ranks_shown += [r, from_bottom, total]
        panel.append({"label": label, "value": fmt(value), "color": color, "pos": pos})
    out.update(inset={"frame": frame, "shapes": inset_shapes, "islands": inset_islands, "labels": inset_labels,
                      "mark": mark, "background": colors["background"]},
               panel=panel, panelWidth=WORLD_PANEL_W, ranksShown=ranks_shown)
    return out


def locator_props(codes: list, title: str, colors: dict) -> dict:
    """Cảnh ĐỊNH VỊ (01/12/2026): câu nhắc tên một-hai nước -> bản đồ châu Á / thế giới, các nước đó sáng màu nhấn kèm
    tên, KHÔNG số. Video bài báo (không có bảng số) trước đó toàn cảnh chữ trên nền trống — 6/6 video mới nhất 30/11,
    xem kém nhất kênh, và "slideshow chữ theo khuôn" là đúng kiểu YouTube không cho kiếm tiền. Dùng chung map_props nên
    Hoàng Sa, Trường Sa (kênh Việt) / Dokdo, 동해 (kênh Hàn) vẫn luôn được vẽ, cùng màu nước mình khi nước mình sáng."""
    from .geo import display_name, region_for
    region = region_for(codes)
    if region not in ("asia", "world"):
        raise ValueError(f"không định vị được {codes}")
    items = [{"code": c, "label": display_name(c), "value": 1.0} for c in codes]
    return map_props({"title": title, "region": region, "items": items, "locator": True}, colors)


def province_locator_props(codes: list, title: str, colors: dict) -> dict:
    """Cảnh ĐỊNH VỊ TỈNH (01/12/2026, kênh Việt): câu nhắc tên 1-2 tỉnh, thành phố -> bản đồ 34 tỉnh, tỉnh đó sáng màu nhấn
    kèm tên, không số. Video bản đồ tỉnh có nhiều câu "Lai Châu thấp nhất…" — trước đó là cảnh chữ trên nền trống. Dùng
    chung province_props nên Hoàng Sa, Trường Sa vẫn luôn được vẽ, cùng màu tỉnh sở hữu khi tỉnh đó sáng."""
    from .geo import display_name, region_for
    if region_for(codes) != "vn":
        raise ValueError(f"không định vị được {codes}")
    items = [{"code": c, "label": display_name(c), "value": 1.0} for c in codes]
    return province_props({"title": title, "region": "vn", "items": items, "locator": True}, colors, "vn")


# ------------------------------------------------------------------------- bản đồ 17 시도 (kênh Hàn, 24/11/2026)
KR_BOX = dict(cx=540, cy=690, w=960, h=640)             # y ~370..1010; bảng số bên dưới, phụ đề ở y 1395
KR_PANEL_TOP = 1040
# thang màu cạnh bảng số (hàng đầu của bảng dài tối đa ~500 px): 10 ô x 15 px + hai số ≈ 300 px -> x 560..~860
KR_LEGEND = dict(y=1062, left=560, width=340, stop=15)
# Bản đồ 34 tỉnh Việt Nam (01/12/2026): đất liền dài, chiếm nửa trái (x ~165..535); bảng số + thang màu ở vùng biển bên phải
# (trên Hoàng Sa / giữa hai quần đảo), Hoàng Sa ~y 750, Trường Sa ~y 1040..1165, Cà Mau ~y 1170; phụ đề ở y 1395.
VN_BOX = dict(cx=540, cy=815, w=900, h=900)              # y ~365..1265
VN_PANEL = dict(top=455, left=610, width=450)
VN_LEGEND = dict(y=850, left=600, width=440, stop=22)
VN_CONTEXT_FADE = (300, 400)     # nền láng giềng chạy ra mép ảnh; mờ dần phía trên để không đè tiêu đề


def _centroid(rings) -> tuple:
    """Tâm (trung bình các điểm) của vòng lớn nhất — chỗ đặt tên tỉnh."""
    ring = max(rings, key=len)
    return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)


KR_INSET = dict(x0=728, y0=740, x1=1025, y1=1010)      # ô phóng to Seoul (bản đồ 시군구): góc dưới phải, biển trống


def _extent(ring) -> float:
    return max(max(q[0] for q in ring) - min(q[0] for q in ring), max(q[1] for q in ring) - min(q[1] for q in ring))


def province_props(p: dict, colors: dict, region: str = "kr") -> dict:
    """Bản đồ trong một nước — "kr": 17 tỉnh/thành Hàn Quốc, "kr_sgg": ~229 시군구 (24/11/2026), "vn": 34 tỉnh/thành Việt Nam
    (01/12/2026). Tô theo THỨ HẠNG (như bản đồ nước), nền nước láng giềng mờ, đảo tự vẽ cùng màu vùng sở hữu + tên (Dokdo;
    Hoàng Sa - Đà Nẵng, Trường Sa - Khánh Hòa), tên biển ("동해" | "Biển Đông"); viền + tên cho nơi cao nhất và thấp nhất;
    bảng: hạng 1, thấp nhất, cả nước. Bản đồ 시군구 thêm: nền + ranh giới tỉnh (định hướng; vùng không có số — vd 영광군,
    thiếu trong geoBoundaries — hiện màu nền) và ô phóng to Seoul (25 구 quá nhỏ ở cỡ cả nước)."""
    from ..sources.datatable import ranks_desc
    from .geo import (SEOUL_BBOX, clip_ring, code_of, display_name, load_map, projector, province_base, province_islands,
                      province_seas, sgg_code)
    sgg, vn = region == "kr_sgg", region == "vn"
    BOX = VN_BOX if vn else KR_BOX
    dec = int(p.get("decimals", 0) or 0)
    base = load_map(province_base(region))
    units = load_map(region)["countries"]
    data, given = {}, {}
    for it in p.get("items") or []:
        code = it.get("code") or (sgg_code(it.get("label")) if sgg else code_of(it.get("label")))
        if code in units:
            data[code] = (str(it.get("label")), float(it["value"]))
            if isinstance(it.get("rank"), int):
                given[code] = it["rank"]
    rank = {**ranks_desc({k: v[1] for k, v in data.items()}), **given}
    order = sorted(data, key=lambda k: data[k][1])
    n = len(order)
    low, high = colors["surface"], colors["accent"]
    shade = {k: _mix(low, high, 0.15 + 0.85 * r / max(n - 1, 1)) for r, k in enumerate(order)}
    locator = bool(p.get("locator"))      # cảnh ĐỊNH VỊ TỈNH (province_locator_props): tỉnh được nhắc tên sáng, không số
    if locator:
        # các tỉnh khác tô màu "đất" đủ sáng để thấy cả nước — và Hoàng Sa, Trường Sa cùng màu đó (dựng thử 01/12: tô
        # bằng màu nền tối thì chấm hai quần đảo gần như vô hình)
        land = _mix(colors["surface"], colors["muted"], 0.35)
        shade = {k: (high if k in data else land) for k in units}
    fmt = lambda v: fmt_num(v, label_decimals(v, dec))

    cx, cy = _units(BOX["cx"], BOX["cy"])
    to_xy = projector(BOX["w"] / U, BOX["h"] / U, (cx, cy), province_base(region))
    fills = []
    for code, c in units.items():
        if code in data or locator:
            k = (1.0 if code in data else 0.0) if locator else order.index(code) / max(n - 1, 1)
            fills.append({"code": code, "d": _path(c["rings"], to_xy), "color": shade[code], "k": k})
    fills.sort(key=lambda f: f["k"])
    province_paths = " ".join(_path(c["rings"], to_xy) for c in base["countries"].values())

    island_pts, island_colors, labels = [], [], []
    for owner, name, spots, (lab_lon, lab_lat), anchor in province_islands(region):
        for lon, lat in spots:
            island_pts.append(list(_px(to_xy(lon, lat))))
            # cùng màu vùng sở hữu; vùng không có số: màu nền (cảnh định vị: màu đất liền)
            island_colors.append(shade.get(owner, colors["surface"] if locator else colors["muted"]))
        lx, ly = _px(to_xy(lab_lon, lab_lat))
        labels.append({"text": name, "x": lx, "y": ly, "anchor": anchor, "size": 24, "color": colors["text"]})
    for name, (lon, lat) in province_seas(region):
        x, y = _px(to_xy(lon, lat))
        labels.append({"text": name, "x": x, "y": y, "anchor": "middle", "size": 26, "color": colors["muted"]})

    inset, to_in = None, None
    if sgg:
        lon0, lat0, lon1, lat1 = SEOUL_BBOX
        w, h = KR_INSET["x1"] - KR_INSET["x0"], KR_INSET["y1"] - KR_INSET["y0"]
        icx, icy = _units((KR_INSET["x0"] + KR_INSET["x1"]) / 2, (KR_INSET["y0"] + KR_INSET["y1"]) / 2)
        to_in = projector(w / U, h / U, (icx, icy), "kr", bbox=SEOUL_BBOX)
        shapes = []
        for code, c in units.items():
            rings = [r for r in (clip_ring(ring, SEOUL_BBOX) for ring in c["rings"]) if len(r) >= 3]
            if rings:
                shapes.append({"d": _path(rings, to_in), "fill": shade.get(code), "vn": False,
                               "stroke": colors["background"]})
        seoul = [r for r in (clip_ring(ring, SEOUL_BBOX) for ring in base["countries"]["KR-11"]["rings"])
                 if len(r) >= 3]
        shapes.append({"d": _path(seoul, to_in), "fill": None, "vn": True, "stroke": colors["text"]})
        inset = {"frame": [(KR_INSET["x0"], KR_INSET["y0"]), (KR_INSET["x1"], KR_INSET["y1"])], "shapes": shapes,
                 "islands": [], "mark": [_px(to_xy(lon0, lat1)), _px(to_xy(lon1, lat0))],
                 "background": colors["background"], "lines": False,
                 "labels": [{"text": "서울", "x": KR_INSET["x0"] + 14, "y": KR_INSET["y0"] + 24, "anchor": "start",
                             "size": 24, "color": colors["text"]}]}

    marks, names, panel, ranks_shown = [], [], [], []
    picks = ([(order[-1], colors["text"], colors["accent"])] if order else []) + \
            ([(order[0], colors["korea"], colors["korea"])] if n >= 2 else [])
    if locator:
        picks = []
        for code in data:                    # viền sáng + tên tỉnh được nhắc, không bảng số / thang màu
            rings = units[code]["rings"]
            big = [r for r in rings if _extent(r) >= 0.3] or [max(rings, key=len)]
            marks.append({"d": _path(big, to_xy), "color": high})
            x, y = _px(to_xy(*_centroid(rings)))
            text = display_name(code)
            half = _label_width(text, 34) / 2
            names.append({"text": text, "x": round(min(max(x, 40 + half), 1040 - half), 1), "y": _safe_y(y - 30),
                          "anchor": "middle", "size": 34, "color": colors["text"]})
    for code, line, ink in picks:
        rings = units[code]["rings"]
        # viền chỉ quanh phần đất chính (전남 có hàng chục đảo: viền từng đảo thành một đám chấm trắng)
        big = [r for r in rings if _extent(r) >= (0.05 if sgg else 0.3)] or [max(rings, key=len)]
        marks.append({"d": _path(big, to_xy), "color": line})
        in_seoul = sgg and units[code].get("province") == "KR-11"
        x, y = _px((to_in if in_seoul else to_xy)(*_centroid(rings)))        # 구 của Seoul: tên ghi trong ô phóng to
        lbl_text = display_name(code)
        lbl_size = 28 if sgg else 34
        if not in_seoul:
            half = _label_width(lbl_text, lbl_size) / 2
            x = round(min(max(x, 40 + half), 1040 - half), 1)
        names.append({"text": lbl_text, "x": x, "y": _safe_y(y), "anchor": "middle",
                      "size": lbl_size, "color": line})
        r = rank[code]
        pos = lang.pick(vi=f"hạng {r}/{n}", ko=f"{n}곳 중 {r}위") + (lang.pick(vi=" (thấp nhất)", ko="(최하위)")
                                                                     if code == order[0] else "")
        ranks_shown += [r, n]
        panel.append({"label": data[code][0], "value": fmt(data[code][1]), "color": ink, "pos": pos})
    # Hai vùng cao nhất / thấp nhất nằm sát nhau (vd Đồng Tháp - An Giang): tách dọc nhẹ để hai nhãn tên không đè nhau
    if not locator and len(names) == 2 and not sgg:
        gap = names[0]["size"] * 1.18
        if abs(names[0]["y"] - names[1]["y"]) < gap and abs(names[0]["x"] - names[1]["x"]) < 200:
            mid_y = (names[0]["y"] + names[1]["y"]) / 2
            top_i, bot_i = (0, 1) if names[0]["y"] <= names[1]["y"] else (1, 0)
            names[top_i]["y"] = _safe_y(mid_y - gap / 2)
            names[bot_i]["y"] = _safe_y(mid_y + gap / 2)
    if isinstance(p.get("national"), (int, float)):
        panel.append({"label": lang.pick(vi="Cả nước", ko="전국"), "value": fmt(float(p["national"])),
                      "color": colors["text"], "pos": ""})

    top_y = _px(to_xy(base["bbox"][0], base["bbox"][3]))[1]
    out = {"region": region, "title": str(p.get("title", "")), "fills": fills,
           # 시군구: đường "outline" (nét mảnh dưới lớp tô) bỏ — ranh giới TỈNH vẽ đè lên ("borders") để định hướng
           "outline": "" if sgg else province_paths,
           "context": _path(base.get("context") or [], to_xy),
           # Triều Tiên bị khung cắt thẳng ở mép trên -> mờ dần lên trên (không thành một "nắp" phẳng); nước láng giềng
           # của Việt Nam nằm hai bên -> đậm đều
           "contextFade": (list(VN_CONTEXT_FADE) if vn else
                           [top_y, _px(to_xy(126.0, base["bbox"][3] - 0.5))[1]]),
           "islands": island_pts, "islandColor": island_colors[0] if island_colors else colors["muted"],
           "islandColors": island_colors, "islandLabels": labels,
           "marks": marks, "names": names, "panel": panel, "panelTop": VN_PANEL["top"] if vn else KR_PANEL_TOP,
           "ranksShown": ranks_shown}
    if vn:
        out.update(panelLeft=VN_PANEL["left"], panelWidth=VN_PANEL["width"])
    focus = next(iter(data), None) if locator else (order[-1] if order else None)
    if focus in units:
        fx, fy = _px(to_xy(*_centroid(units[focus]["rings"])))
        out["focusOrigin"] = [round(min(max(fx, 220.0), 860.0), 1), round(min(max(fy, 450.0), 880.0), 1)]
    if sgg:
        out.update(base=province_paths, borders=province_paths, inset=inset)
    if locator:
        out.update(locator=True, panel=[])            # cả nước màu "đất", chỉ tỉnh được nhắc sáng; không bảng số
        return out
    if order:
        caption = " · ".join(x for x in (str(p.get("year") or ""), str(p.get("unit") or "")) if x)
        out["legend"] = {"stops": [_mix(low, high, 0.15 + 0.85 * i / 9) for i in range(10)],
                         "lo": fmt(data[order[0]][1]), "hi": fmt(data[order[-1]][1]), "caption": caption,
                         **(VN_LEGEND if vn else KR_LEGEND)}
    return out


# ------------------------------------------------------------------------- cuộc đua
OVERTAKE_WEIGHT = 1.65       # chặng có nước "ta" vượt hạng được cấp thêm 65% thời gian để mắt người xem kịp theo dõi


def race_leg_ends(legs: int, ov: list) -> list:
    """Mốc kết thúc chuẩn hoá [0..1] của từng chặng trong cuộc đua. Chặng có vượt hạng chạy chậm lại (~1,65x),
    chặng yên ả lướt nhanh hơn, vẫn cán đích đúng 1.0 (khung 85% của Kiểm định giữ nguyên năm cuối)."""
    n = max(int(legs or 1), 1)
    hot = {int(e["leg"]) for e in (ov or []) if 0 <= int(e.get("leg", -1)) < n}
    weights = [OVERTAKE_WEIGHT if k in hot else 1.0 for k in range(n)]
    total = sum(weights)
    acc, out = 0.0, []
    for k, w in enumerate(weights):
        acc += w
        out.append(1.0 if k == n - 1 else round(acc / total, 4))
    return out


def race_props(p: dict, colors: dict, flag_of) -> dict:
    """Số trên thanh luôn là số THẬT của năm đang hiện (đổi ngay đầu chặng như bản Manim),
    chỉ độ dài và vị trí thanh là trượt mượt giữa hai mốc."""
    dec = int(p.get("decimals", 0) or 0)
    items = []
    for it in p.get("items") or []:
        key = it.get("color") or country_color_key(it.get("label"))
        vals = [float(v) for v in it["values"]]
        items.append({"label": str(it["label"]), "values": vals,
                      "shown": [fmt_num(v, label_decimals(v, dec)) for v in vals],
                      "fill": colors.get(key, colors["accent"]) if key else colors["muted"],
                      "ink": colors.get(key, colors["accent"]) if key else colors["text"],
                      "strong": bool(key), "flag": flag_of(it.get("label"))})
    years = [int(y) for y in p.get("years") or []]
    ov = overtakes(items)
    return {"title": str(p.get("title", "")), "years": years,
            "items": items, "unit": str(p.get("unit") or ""), "overtakes": ov,
            "legEnds": race_leg_ends(max(len(years) - 1, 1), ov),
            "ranksShown": list(range(1, len(items) + 1))}


def overtakes(items: list) -> list:
    """Chặng nào nước "ta" (Việt Nam | Hàn Quốc, không có thì thanh được nhấn đầu tiên) VƯỢT nước khác -> nhãn
    "↑ vượt …" đúng chặng đó (24/11/2026, Du: "chuyển động phải giúp hiểu số liệu"). Tính bằng thứ hạng thật giữa
    hai mốc năm liền nhau. -> [{"leg": k, "item": chỉ số thanh, "passed": [tên…]}]."""
    anchor_name = lang.pick(vi="việt nam", ko="한국")
    strong = [i for i, it in enumerate(items) if it["strong"]]
    a = next((i for i in strong if items[i]["label"].strip().lower() == anchor_name), strong[0] if strong else None)
    if a is None or not items:
        return []
    n = min(len(it["values"]) for it in items)

    def rank(j: int) -> dict:
        order = sorted(range(len(items)), key=lambda i: -items[i]["values"][j])
        return {i: r for r, i in enumerate(order)}
    out = []
    for k in range(n - 1):
        r0, r1 = rank(k), rank(k + 1)
        passed = [items[i]["label"] for i in range(len(items))
                  if i != a and r0[i] < r0[a] and r1[i] > r1[a]]
        if passed:
            out.append({"leg": k, "item": a, "passed": passed[:2]})
    return out
