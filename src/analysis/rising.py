"""Agent KÊNH ĐANG LÊN (29/11/2026) — lớp DỮ LIỆU của agent Học nghề YouTube (src/yt_craft.py): trong thị trường
của kênh (Việt Nam / Hàn Quốc), kênh nào đang tăng người đăng ký nhanh, Shorts nào đang chạy tốt, và chúng KHÁC phần
còn lại ở điểm nào ĐO ĐƯỢC.

1. GOM ứng viên mỗi tuần:
   - bảng xu hướng YouTube của nước đó, danh mục Giáo dục / Khoa học (videos.list chart=mostPopular — 1 đơn vị);
   - Shorts nhiều lượt xem 30 ngày qua theo từ khoá ngách (`rising.queries`; 100 đơn vị/từ khoá, `rediscover_days`
     ngày một lần, hoãn khi hạn mức chung hôm nay đã dùng nhiều);
   - kênh YouTube đặt cạnh video của mình (agent Hiểu YouTube) và kênh lớn đang học (agent Học kênh lớn).
2. CHỤP số người đăng ký mỗi tuần (channels.list — 1 đơn vị / 50 kênh, bảng channel_snapshots) -> tăng bao nhiêu
   trong ~28 ngày. Tuần đầu chưa có lịch sử: chỉ xét kênh mới lập (≤ max_age_months), tạm tính số đăng ký / tháng từ
   khi lập kênh.
3. GIẢI THÍCH bằng số (code, không phải model): nhịp đăng, độ dài Shorts, video đột biến (≥ 3× trung vị của chính
   kênh) khác video thường ở độ dài / tiêu đề có số / câu hỏi / so sánh; Gemini XEM vài video chạy tốt nhất theo khuôn
   cố định của agent Học kênh lớn (câu mở đầu, giây đầu có gì, số lần đổi hình, cách kết).
4. DÙNG: báo cáo tuần, /hocnghe; số đo thị trường (độ dài Shorts chạy tốt, nhịp đổi hình, nhịp đăng của kênh đang
   lên) hiện cạnh các điều trong bảng đồng thuận của agent Học nghề. Học CẤU TRÚC, không chép chữ của ai.

    python -m src.analysis.rising            # một lượt (agent Phân tích gọi mỗi Chủ nhật)
    python -m src.analysis.rising --show     # lần đo gần nhất
"""
import argparse
import logging
import re
import statistics
import sys
from datetime import datetime, timedelta, timezone

from .. import lang
from . import big_channels as big
from . import learned as store

log = logging.getLogger("rising")

DEFAULTS = {"queries": [], "region": "", "categories": [28, 25], "rediscover_days": 14, "max_panel": 80,
            "max_age_months": 24, "min_subs": 1000, "max_subs": 500_000, "top": 5, "watch_per_week": 2,
            "panel_days": 90, "outlier_ratio": 3.0}
CATEGORY = {27: "Giáo dục", 28: "Khoa học & Công nghệ", 25: "Tin tức", 22: "Mọi người & Blog"}
SEARCH_CEILING = 6000          # như agent Học nghề: hạn mức chung hôm nay đã dùng quá mức này thì hoãn tìm kiếm
MIN_FACTS = 3                  # số đo thị trường cần ít nhất chừng này video / kênh
# Chạy thật 29/11: tìm "so sánh các nước" / "sự thật thú vị" ở Việt Nam ra toàn video giải trí lan truyền (điện thoại
# Samsung "#noads", mẹo vặt, kênh tiếng Bồ Đào Nha) -> chỉ giữ Shorts / kênh ĐÚNG THỊ TRƯỜNG (chữ Việt có dấu | chữ Hàn)
# và GẦN NGÁCH (số liệu, quốc gia, xếp hạng — như agent Học kênh lớn — cộng chuyện kiến thức / thế giới / lịch sử).
# chỉ chữ RIÊNG tiếng Việt: bỏ cố ý à á ã é ó ú... (có cả trong tiếng Bồ Đào Nha / Pháp / Tây Ban Nha — "Não funcionou")
VI_LETTERS = re.compile(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
TOPICAL = re.compile(big.NICHE.pattern + r"|sự thật|kiến thức|bạn có biết|thế giới|khoa học|lịch sử|địa lý|vì sao|"
                     r"tại sao|지식|상식|세계|과학|역사|지리|\bfacts?\b|\bworld\b|history|science|geograph", re.I)
MIN_MARKET, MIN_TOPICAL = 0.5, 0.3     # tỷ lệ Shorts của kênh phải đúng thị trường / gần ngách


def _cfg(cfg: dict) -> dict:
    return {**DEFAULTS, **((cfg or {}).get("rising") or {})}


def _data() -> dict:
    try:
        d = store.load_learned()
    except Exception as exc:
        log.warning("Kênh đang lên: không đọc được learned.yaml (%s)", exc)
        return {}
    r = d.get("rising") if isinstance(d, dict) else None
    return r if isinstance(r, dict) else {}


def _save(data: dict) -> None:
    d = store.load_learned()            # file hỏng thì báo lỗi, không ghi đè mất những thứ đã học
    d["rising"] = data
    store.save_learned(d)


def scrub(exc) -> str:
    """Lời báo lỗi của requests chứa địa chỉ gọi kèm ?key=<YOUTUBE_API_KEY> — che trước khi ghi log."""
    from ..yt_craft import scrub as _scrub
    return _scrub(exc)


def _vn(n) -> str:
    """Số trong báo cáo (tiếng Việt cho Du ở cả hai kênh): 1.234 · 1,2 triệu."""
    if isinstance(n, (int, float)) and n >= 1_000_000:
        return f"{n / 1_000_000:.1f}".replace(".", ",").replace(",0", "") + " triệu"
    return f"{n:,.0f}".replace(",", ".")


def _f(x) -> str:
    return f"{x:g}".replace(".", ",")


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


# ------------------------------------------------------------- 1. gom ứng viên
def _video(v: dict, via: str) -> dict:
    sn, st = v.get("snippet") or {}, v.get("statistics") or {}
    return {"id": v["id"], "title": sn.get("title", ""), "channel_id": sn.get("channelId", ""),
            "channel": sn.get("channelTitle", ""), "published": sn.get("publishedAt", ""),
            "seconds": big._seconds((v.get("contentDetails") or {}).get("duration")),
            "views": int(st.get("viewCount", 0) or 0), "via": via}


def trending(c: dict, get) -> list:
    """Bảng xu hướng của YouTube theo nước + danh mục (1 đơn vị mỗi danh mục). Danh mục nào nước đó không có bảng
    thì YouTube báo lỗi -> bỏ danh mục đó."""
    out = []
    for cat in c["categories"] if c["region"] else []:
        try:
            res = get("videos", chart="mostPopular", regionCode=c["region"], videoCategoryId=str(cat),
                      maxResults=50, part="snippet,statistics,contentDetails")
        except Exception as exc:
            log.info("Kênh đang lên: bảng xu hướng %s/%s lỗi: %s", c["region"], cat, scrub(exc))
            continue
        out += [_video(v, f"xu hướng {CATEGORY.get(cat, cat)}") for v in res.get("items") or []]
    return out


def search_hits(c: dict, now: datetime, get) -> list:
    """Shorts nhiều lượt xem 30 ngày qua theo từ khoá ngách, kèm số liệu (videos.list)."""
    from ..publish import yt_quota
    if not c["queries"]:
        return []
    if yt_quota.used(now) + 100 * len(c["queries"]) > SEARCH_CEILING:
        log.info("Kênh đang lên: hạn mức YouTube hôm nay đã dùng nhiều — hoãn tìm kiếm sang tuần sau")
        return []
    via = {}
    for q in c["queries"]:
        params = {"q": q["q"], "part": "snippet", "type": "video", "videoDuration": "short", "order": "viewCount",
                  "publishedAfter": _iso(now - timedelta(days=30)), "maxResults": 25,
                  "relevanceLanguage": q.get("lang", "vi")}
        if c["region"]:
            params["regionCode"] = c["region"]
        try:
            res = get("search", **params)             # big._get tự ghi 100 đơn vị vào bộ đếm hạn mức chung
        except Exception as exc:
            log.warning("Kênh đang lên: tìm '%s' lỗi: %s", q["q"], scrub(exc))
            continue
        for it in res.get("items") or []:
            vid = (it.get("id") or {}).get("videoId")
            if vid:
                via.setdefault(vid, f"tìm “{q['q']}”")
    return video_details(via, get)


def video_details(via: dict, get) -> list:
    """{id video: nguồn} -> số liệu mới nhất (1 đơn vị / 50 video). Kết quả tìm kiếm giữ `rediscover_days` ngày,
    tuần nào cũng đọc lại lượt xem cho đúng."""
    ids, out = list(via), []
    for i in range(0, len(ids), 50):
        try:
            res = get("videos", id=",".join(ids[i:i + 50]), part="snippet,statistics,contentDetails")
        except Exception as exc:
            log.warning("Kênh đang lên: đọc số liệu video lỗi: %s", scrub(exc))
            continue
        out += [_video(v, via.get(v["id"], "tìm kiếm")) for v in res.get("items") or []]
    return out


def in_market(title: str) -> bool:
    """Tiêu đề viết bằng ngôn ngữ người xem của kênh (kênh Việt: chữ Việt có dấu; kênh Hàn: chữ Hàn)."""
    return bool((big.HANGUL if lang.code() == "ko" else VI_LETTERS).search(str(title or "")))


def topical(title: str) -> bool:
    return bool(TOPICAL.search(str(title or "")))


def per_day(v: dict, now: datetime) -> float:
    try:
        pub = datetime.fromisoformat(v["published"].replace("Z", "+00:00"))
    except (KeyError, ValueError, AttributeError):
        return 0.0
    return v["views"] / max(1.0, (now - pub).total_seconds() / 86400)


def update_panel(data: dict, hits: list, extra: dict, c: dict, now: datetime) -> dict:
    """Danh sách kênh theo dõi: {id: {title, via, first_seen, last_seen}}. Kênh lâu không gặp lại thì bỏ."""
    today = now.strftime("%Y-%m-%d")
    panel = {k: v for k, v in (data.get("panel") or {}).items() if isinstance(v, dict)}
    for cid, (title, via) in list(extra.items()) + [(h["channel_id"], (h["channel"], h["via"])) for h in hits]:
        if not cid:
            continue
        p = panel.setdefault(cid, {"title": title, "via": via, "first_seen": today})
        p["last_seen"] = today
        p["title"] = title or p.get("title", "")
    cutoff = (now - timedelta(days=c["panel_days"])).strftime("%Y-%m-%d")
    keep = sorted(((k, v) for k, v in panel.items() if v.get("last_seen", today) >= cutoff),
                  key=lambda kv: kv[1].get("last_seen", ""), reverse=True)[: c["max_panel"]]
    return dict(keep)


# ------------------------------------------------------------- 2. chụp số đăng ký
def channel_stats(ids: list, get) -> list:
    out = []
    for i in range(0, len(ids), 50):
        res = get("channels", id=",".join(ids[i:i + 50]), part="statistics,contentDetails,snippet")
        for ch in res.get("items") or []:
            st = ch.get("statistics") or {}
            if st.get("hiddenSubscriberCount"):
                continue
            out.append({"id": ch["id"], "title": ch["snippet"]["title"], "subs": int(st.get("subscriberCount", 0)),
                        "views": int(st.get("viewCount", 0)), "videos": int(st.get("videoCount", 0)),
                        "created": ch["snippet"].get("publishedAt", ""), "country": ch["snippet"].get("country", ""),
                        "uploads": ch["contentDetails"]["relatedPlaylists"]["uploads"]})
    return out


def save_snapshots(con, infos: list, now: datetime) -> None:
    day = now.strftime("%Y-%m-%d")
    for ch in infos:
        con.execute("INSERT OR REPLACE INTO channel_snapshots (channel_id, day, title, subs, views, videos)"
                    " VALUES (?,?,?,?,?,?)", (ch["id"], day, ch["title"], ch["subs"], ch["views"], ch["videos"]))
    con.commit()


def growth(con, ch: dict, now: datetime):
    """(người đăng ký tăng quy về 28 ngày, số ngày giữa hai lần chụp) từ lần chụp cũ nhất trong 6-35 ngày trước;
    chưa có thì None. (YouTube làm tròn số đăng ký công khai về 3 chữ số đầu — kênh nhỏ đo chính xác hơn.)"""
    row = con.execute("SELECT day, subs FROM channel_snapshots WHERE channel_id = ? AND day >= ? AND day <= ?"
                      " ORDER BY day LIMIT 1",
                      (ch["id"], (now - timedelta(days=35)).strftime("%Y-%m-%d"),
                       (now - timedelta(days=6)).strftime("%Y-%m-%d"))).fetchone()
    if not row:
        return None
    days = (now.date() - datetime.strptime(row["day"], "%Y-%m-%d").date()).days
    return (round((ch["subs"] - row["subs"]) * 28 / max(days, 1)), days)


def months_old(ch: dict, now: datetime) -> float:
    try:
        made = datetime.fromisoformat(ch["created"].replace("Z", "+00:00"))
    except (KeyError, ValueError, AttributeError):
        return 999.0
    return max(0.0, (now - made).days / 30.4)


def rank(con, infos: list, c: dict, now: datetime) -> list:
    """Kênh tăng nhanh nhất: số đăng ký tăng trong 28 ngày (đo thật), hoặc — kênh mới lập chưa có lịch sử — số đăng
    ký trung bình mỗi tháng từ khi lập."""
    out = []
    for ch in infos:
        if not c["min_subs"] <= ch["subs"] <= c["max_subs"]:      # kênh khổng lồ: agent Học kênh lớn lo
            continue
        g = growth(con, ch, now)
        age = months_old(ch, now)
        if g is not None:
            rate, basis = g[0], "28 ngày"
        elif 1 <= age <= c["max_age_months"]:
            rate, basis = round(ch["subs"] / age), "từ khi lập"
        else:
            continue
        if rate > 0:
            out.append(dict(ch, rate=rate, basis=basis, age_months=round(age, 1)))
    return sorted(out, key=lambda ch: -ch["rate"])


# ------------------------------------------------------------- 3. giải thích bằng số
def contrast(scan: dict) -> dict:
    """Video đột biến khác video thường của CÙNG kênh ở đâu (độ dài, tiêu đề)."""
    items, outs = scan.get("items") or [], scan.get("outliers") or []
    ids = {o["id"] for o in outs}
    rest = [s for s in items if s["id"] not in ids]
    if not outs or len(rest) < 3:
        return {}

    def feat(group):
        fs = [big.title_features(s["title"]) for s in group]
        return {"seconds": statistics.median(s["seconds"] for s in group),
                **{k: round(100 * sum(f[k] for f in fs) / len(fs)) for k in ("number", "question", "compare")}}
    return {"out": feat(outs), "rest": feat(rest), "n_out": len(outs), "n": len(items)}


def why_bits(diff: dict) -> list:
    """Những khác biệt ĐỦ LỚN để đáng nói (độ dài lệch ≥ 20%, tiêu đề lệch ≥ 25 điểm %). Chỉ là điều quan sát được,
    không phải nguyên nhân."""
    if not diff:
        return []
    o, r = diff["out"], diff["rest"]
    bits = []
    if r["seconds"] and abs(o["seconds"] - r["seconds"]) >= 0.2 * r["seconds"]:
        bits.append(f"{'ngắn' if o['seconds'] < r['seconds'] else 'dài'} hơn video thường"
                    f" ({_f(o['seconds'])} so với {_f(r['seconds'])} giây)")
    for k, label in (("number", "có số"), ("question", "là câu hỏi"), ("compare", "có so sánh")):
        if abs(o[k] - r[k]) >= 25:
            bits.append(f"tiêu đề {label} {o[k]}% (video thường {r[k]}%)")
    return bits


def watch_note(w: dict) -> str:
    if not w:
        return ""
    bits = [f"mở bằng {big.HOOK_TYPES.get(w.get('hook_type'), 'khác')}"]
    if w.get("first_second"):
        bits.append(f"giây đầu: {w['first_second']}")
    if w.get("cuts") and w.get("seconds"):
        bits.append(f"đổi hình ~{_f(round(w['seconds'] / (w['cuts'] + 1), 1))} giây/lần")
    return "; ".join(bits)


# ------------------------------------------------------------- 4. số đo thị trường (cho bảng đồng thuận)
def market_facts(data: dict = None) -> dict:
    """{"hit_seconds", "hit_shot", "rising_per_week"} -> câu số đo, chỉ khi đủ MIN_FACTS video / kênh."""
    data = _data() if data is None else data
    out = {}
    hits = [h for h in data.get("hits") or [] if h.get("seconds")]
    if len(hits) >= MIN_FACTS:
        out["hit_seconds"] = (f"thị trường: Shorts đang chạy tốt dài trung vị"
                              f" {_f(statistics.median(h['seconds'] for h in hits))} giây ({len(hits)} video)")
    seen = [w for w in (data.get("watched") or {}).values() if w.get("cuts") and w.get("seconds")]
    if len(seen) >= MIN_FACTS:
        out["hit_shot"] = (f"thị trường: video chạy tốt đổi hình ~"
                           f"{_f(round(statistics.median(w['seconds'] / (w['cuts'] + 1) for w in seen), 1))}"
                           f" giây/lần ({len(seen)} video Gemini đã xem)")
    weeks = [t["per_week"] for t in data.get("top") or [] if t.get("per_week") is not None]
    if len(weeks) >= MIN_FACTS:
        out["rising_per_week"] = (f"thị trường: kênh đang lên đăng trung vị {_f(statistics.median(weeks))} Shorts/tuần"
                                  f" ({len(weeks)} kênh)")
    return out


# ------------------------------------------------------------- chạy mỗi tuần
def update(con, cfg: dict, now: datetime = None, get=None, post=None) -> list:
    """Agent Phân tích gọi mỗi Chủ nhật (trước agent Học nghề). Trả về các dòng báo cáo."""
    from .. import yt_insights
    from ..yt_craft import due
    c = _cfg(cfg)
    if c.get("enabled") is False or not (c["region"] or c["queries"]):
        return []
    get = get or big._get
    now = now or datetime.now(timezone.utc)
    data = _data()
    hits = trending(c, get)
    found = []
    if due(data.get("searched_at"), c["rediscover_days"], now):
        found = search_hits(c, now, get)
        if found:
            data["searched_at"] = now.isoformat(timespec="seconds")
            data["search_ids"] = {h["id"]: h["via"] for h in found}
    if not found and data.get("search_ids"):           # kết quả tìm lần trước: đọc lại lượt xem (1 đơn vị)
        found = video_details(dict(data["search_ids"]), get)
    hits += [h for h in found if h["id"] not in {x["id"] for x in hits}]
    shorts = [dict(h, per_day=round(per_day(h, now))) for h in hits
              if 0 < h["seconds"] <= 180 and in_market(h["title"]) and topical(h["title"].replace(h["channel"], " "))]
    extra = {cid: (name, "YouTube đặt cạnh video của mình") for cid, name in yt_insights.neighbor_channels().items()}
    extra.update({ch["id"]: (ch["title"], "kênh lớn cùng ngách") for ch in big._data().get("channels") or []
                  if isinstance(ch, dict) and ch.get("id")})
    data["panel"] = update_panel(data, shorts, extra, c, now)
    try:
        infos = channel_stats(list(data["panel"]), get)
    except Exception as exc:
        log.warning("Kênh đang lên: không đọc được số đăng ký: %s", scrub(exc))
        infos = []
    ranked = rank(con, infos, c, now)           # tính tăng trưởng TRƯỚC khi ghi lần chụp hôm nay
    save_snapshots(con, infos, now)
    top = []
    for ch in ranked[: 3 * c["top"]]:          # quét dư: kênh lạc thị trường / lạc ngách bị bỏ (2 đơn vị mỗi kênh)
        if len(top) >= c["top"]:
            break
        try:
            scan = big.scan_channel(ch, c["outlier_ratio"], get, now)
        except Exception as exc:
            log.info("Kênh đang lên: quét %s lỗi: %s", ch["title"], scrub(exc))
            continue
        items = scan.get("items") or []
        if not items or (sum(in_market(s["title"]) for s in items) < MIN_MARKET * len(items)
                         or sum(topical(s["title"].replace(ch["title"], " ")) for s in items) < MIN_TOPICAL * len(items)):
            log.info("Kênh đang lên: bỏ %s (lạc thị trường / lạc ngách)", ch["title"])
            continue
        entry = {k: ch[k] for k in ("id", "title", "subs", "rate", "basis", "age_months")}
        best = (scan.get("outliers") or [None])[0]
        entry.update(per_week=scan["per_week"], median_seconds=scan["median_seconds"],
                     median_views=scan["median_views"], niche=scan["niche"], why=why_bits(contrast(scan)))
        if best:
            entry["best"] = {k: best[k] for k in ("id", "title", "views", "ratio", "seconds")}
        top.append(entry)
    # Gemini xem: Shorts chạy tốt nhất trong thị trường + video đột biến của kênh tăng nhanh nhất (chưa xem)
    watched = dict(data.get("watched") or {})
    best_hits = sorted(shorts, key=lambda h: -h["per_day"])[:10]
    todo = [(h["id"], h["seconds"]) for h in best_hits[:3]] + [(t["best"]["id"], t["best"]["seconds"])
                                                               for t in top if t.get("best")]
    n = 0
    for vid, secs in todo:
        if n >= c["watch_per_week"] or vid in watched:
            continue
        w = big.watch(vid, secs, post)
        n += 1
        if w:
            watched[vid] = dict(w, seconds=secs, date=now.strftime("%Y-%m-%d"))
    data["watched"] = dict(list(watched.items())[-40:])
    for h in best_hits:
        h["watch"] = watch_note(watched.get(h["id"]))
    for t in top:
        if t.get("best"):
            t["best"]["watch"] = watch_note(watched.get(t["best"]["id"]))
    data["top"] = top
    data["hits"] = [{k: h.get(k) for k in ("id", "title", "channel", "views", "per_day", "seconds", "via", "watch")}
                    for h in best_hits]
    data["first_week"] = not any(t["basis"] == "28 ngày" for t in top)
    data["updated_at"] = now.isoformat(timespec="seconds")
    _save(data)
    return report_lines(data)


def report_lines(data: dict) -> list:
    top, hits = data.get("top") or [], data.get("hits") or []
    if not top and not hits:
        return []
    market = lang.pick(vi="Việt Nam", ko="Hàn Quốc")
    lines = ["", f"📈 Kênh đang lên ở thị trường {market} (theo dõi {len(data.get('panel') or {})} kênh, chụp số"
                 " đăng ký mỗi tuần):"]
    for k, t in enumerate(top, 1):
        gain = (f"+{_vn(t['rate'])} người đăng ký / 28 ngày" if t["basis"] == "28 ngày"
                else f"~{_vn(t['rate'])} người đăng ký mỗi tháng từ khi lập {_f(t['age_months'])} tháng trước")
        line = f"  {k}. {t['title']} ({_vn(t['subs'])}, {gain})"
        if t.get("per_week") is not None:
            line += f" — {_f(t['per_week'])} Shorts/tuần, dài ~{_f(t['median_seconds'])} giây"
        if t.get("best"):
            b = t["best"]
            line += f"; đột biến: “{b['title'][:70]}” (×{_f(b['ratio'])} trung vị kênh)"
            notes = (t.get("why") or []) + ([b["watch"]] if b.get("watch") else [])
            if notes:
                line += " — " + "; ".join(notes)
        lines.append(line)
    if data.get("first_week"):
        lines.append("  (tuần đầu: chỉ xếp kênh mới lập; từ tuần sau tính số người đăng ký tăng thật trong 28 ngày)")
    if hits:
        lines.append("🔥 Shorts đang chạy tốt (bảng xu hướng + từ khoá ngách, 30 ngày):")
        for h in hits[:3]:
            lines.append(f"  • “{h['title'][:70]}” — {h['channel']}, {_vn(h['views'])} lượt xem (~{_vn(h['per_day'])}"
                         f"/ngày), {h['seconds']} giây" + (f" — {h['watch']}" if h.get("watch") else ""))
    lines.append("  (khác biệt là điều QUAN SÁT được, chưa phải nguyên nhân; học cấu trúc, không chép)")
    return lines


def status_lines() -> list:
    return report_lines(_data())


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    from dotenv import load_dotenv
    load_dotenv()
    ap = argparse.ArgumentParser(description="Agent Kênh đang lên")
    ap.add_argument("--show", action="store_true", help="Chỉ in lần đo gần nhất")
    args = ap.parse_args()
    if args.show:
        print("\n".join(status_lines()) or "(chưa đo lần nào)")
        return
    from .. import db
    from ..main import load_config
    con = db.connect()
    try:
        print("\n".join(update(con, load_config())))
    finally:
        con.close()


if __name__ == "__main__":
    main()
