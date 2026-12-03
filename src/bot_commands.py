"""Xử lý các lệnh gõ tay của Du trên Telegram (/hoc, /luat, /quen, /kieu, /nhac, /giong, /nhip, /chu, /video,
/kenh, /kenhlon, /youtube, /chude, /hocnghe, /naver, /capquyen, /tiktok).

Tách khỏi `src/review.py` để luồng duyệt + xuất bản đa nền tảng gọn và dễ đọc. Mọi hàm giữ nguyên tên và được nạp lại
trong `src/review.py` để tương thích ngược với bộ test.
"""
import logging
import re
import unicodedata

from . import db
from . import telegram_bot as tg

log = logging.getLogger("review")


def _load_cfg() -> dict:
    # Gọi qua src.review.load_config để các test dùng mock.patch.object(review, "load_config", ...) vẫn bắt được
    from . import review
    return review.load_config()


RENEW_COMMANDS = {"/capquyen", "/cap_quyen", "capquyen", "cấp quyền", "gia hạn", "/giahan"}


AUTH_TTL_MINUTES = 30      # link cấp quyền (state OAuth) chỉ dùng được trong bấy nhiêu phút (03/12/2026)


def _now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _auth_expired(con, key: str) -> bool:
    """State OAuth quá AUTH_TTL_MINUTES phút. Yêu cầu tạo trước khi có mốc giờ (không có khoá) -> coi là còn hạn."""
    from datetime import datetime, timedelta, timezone
    at = db.get_state(con, key)
    if not at:
        return False
    try:
        return datetime.now(timezone.utc) - datetime.fromisoformat(at) > timedelta(minutes=AUTH_TTL_MINUTES)
    except ValueError:
        return False


def _start_renewal(con) -> None:
    """Gửi link cấp quyền YouTube để Du gia hạn ngay trên điện thoại."""
    from .publish import youtube
    try:
        a = youtube.start_phone_auth()
    except youtube.YouTubeAuthError as exc:
        tg.send_message(f"⚠️ Không tạo được link cấp quyền: {exc}")
        return
    db.set_state(con, "yt_auth_state", a["state"])
    db.set_state(con, "yt_auth_verifier", a["verifier"])
    db.set_state(con, "yt_auth_at", _now_iso())
    tg.send_message(
        "🔑 Gia hạn quyền đăng YouTube (≈1 phút):\n"
        "1. Mở link dưới, đăng nhập, chọn kênh “Thế giới qua con số”.\n"
        "2. Có cảnh báo “chưa xác minh” thì bấm Advanced → Go to video-agents; tích HẾT các quyền. Quyền"
        " “xem, sửa, xoá video/bình luận” (youtube.force-ssl, thêm 19/11) là để kênh đăng câu trả lời bình"
        " luận Du bấm ✅ — YouTube không có quyền hẹp hơn; code chỉ dùng nó cho việc đó.\n"
        "3. Trang cuối báo KHÔNG kết nối được tới 127.0.0.1:8765 — đúng như vậy. Chép NGUYÊN địa chỉ"
        " trên thanh địa chỉ rồi gửi vào đây (trong vài phút, mã hết hạn nhanh).\n\n" + a["url"])


def _finish_renewal(con, text: str) -> None:
    from .publish import youtube
    state, verifier = db.get_state(con, "yt_auth_state"), db.get_state(con, "yt_auth_verifier")
    if not state or not verifier:
        tg.send_message("Chưa có yêu cầu cấp quyền nào đang chờ — gửi /capquyen để bắt đầu.")
        return
    if _auth_expired(con, "yt_auth_at"):
        db.set_state(con, "yt_auth_state", "")
        db.set_state(con, "yt_auth_verifier", "")
        tg.send_message("Link cấp quyền này đã quá 30 phút — gửi /capquyen để lấy link mới.")
        return
    try:
        youtube.finish_phone_auth(text, state, verifier)
        who = youtube.whoami()
    except Exception as exc:
        tg.send_message(f"⚠️ Gia hạn chưa được: {exc}")
        return
    db.set_state(con, "yt_auth_state", "")
    db.set_state(con, "yt_auth_verifier", "")
    tg.send_message(f"✅ Đã gia hạn quyền đăng YouTube cho kênh “{who.get('title', '?')}”."
                    + ("" if who.get("title") else "\n⚠️ Không đọc được tên kênh — kiểm tra đã chọn đúng kênh chưa.")
                    + ("\n💬 Có quyền bình luận: bấm ✅ ở tin bình luận là kênh đăng câu trả lời."
                       if youtube.has_scope(youtube.FORCE_SSL) else
                       "\nℹ️ Chưa có quyền bình luận (ô đó chưa được tích) — kênh chưa đăng được câu trả lời."
                       " Muốn có: /capquyen lại và tích hết."))


def _start_tiktok(con, include_stats: bool = False) -> None:
    from .publish import tiktok
    try:
        a = tiktok.start_auth(include_stats=include_stats)
    except tiktok.TikTokAuthError as exc:
        tg.send_message(f"⚠️ Không tạo được link TikTok: {exc}")
        return
    db.set_state(con, "tt_auth_state", a["state"])
    db.set_state(con, "tt_auth_at", _now_iso())
    extra = " (gồm quyền đọc lượt xem video.list)" if include_stats else ""
    tg.send_message(
        f"🎵 Kết nối TikTok{extra} (≈1 phút):\n"
        "1. Mở link dưới, đăng nhập đúng tài khoản TikTok của kênh, bấm cho phép (giữ đủ các quyền).\n"
        "2. TikTok chuyển về trang của kênh — bấm “Sao chép” rồi dán vào đây.\n\n" + a["url"])


def _finish_tiktok(con, text: str) -> None:
    from .publish import tiktok
    state = db.get_state(con, "tt_auth_state")
    if not state:
        tg.send_message("Chưa có yêu cầu kết nối TikTok nào đang chờ — gửi /tiktok để bắt đầu.")
        return
    if _auth_expired(con, "tt_auth_at"):
        db.set_state(con, "tt_auth_state", "")
        tg.send_message("Link kết nối TikTok này đã quá 30 phút — gửi /tiktok để lấy link mới.")
        return
    try:
        tiktok.finish_auth(text, state)
        who = tiktok.whoami()
    except Exception as exc:
        tg.send_message(f"⚠️ Kết nối TikTok chưa được: {exc}")
        return
    db.set_state(con, "tt_auth_state", "")
    tg.send_message(f"✅ Đã kết nối TikTok: {who.get('display_name', '?')}. Từ giờ video được duyệt sẽ được"
                    " đẩy vào hộp thư TikTok của tài khoản này.")


# bắt buộc dấu "/": ghi chú thường trả lời video ("học cách mở đầu khác đi…") không bị bắt nhầm thành lệnh
TEACH = re.compile(r"^/(hoc|học|day|dạy)\b\s*(.*)$", re.I | re.S)
FORGET = re.compile(r"^/(quen|quên)\b\s*(\d*)\s*$", re.I)


def _handle_teaching(text: str) -> bool:
    """Du dạy hệ thống qua Telegram (src/learning.py): /hoc <luật>, /luat, /quen <số>. True nếu đã xử lý."""
    from . import learning
    if text.lower() in ("/luat", "/luật"):
        rs = learning.rules()
        tg.send_message("📚 Luật Du đã dạy (Biên kịch đọc trước mỗi lần viết):\n"
                        + ("\n".join(f"{k}. {r['text']}" for k, r in enumerate(rs, 1)) or "(chưa có)")
                        + "\n\nDạy thêm: /hoc <luật> · Bỏ: /quen <số>")
        return True
    m = FORGET.match(text)
    if m and not m.group(2):
        tg.send_message("Gửi kèm số thứ tự luật muốn bỏ, ví dụ: /quen 2 (xem số bằng /luat)")
        return True
    if m:
        try:
            gone = learning.remove_rule(int(m.group(2)))
        except Exception as exc:
            tg.send_message(f"⚠️ Chưa bỏ được luật ({exc}). Kiểm tra data/learned.yaml trên VM.")
            return True
        tg.send_message(f"🗑 Đã bỏ luật: {gone['text']}" if gone else "Không có luật số đó — gửi /luat để xem.")
        return True
    m = TEACH.match(text)
    if m:
        rule = m.group(2).strip()
        if not rule:
            tg.send_message("Gửi kèm nội dung luật, ví dụ: /hoc không dùng từ “chúng ta” trong lời đọc")
            return True
        try:
            learning.add_rule(rule)
        except Exception as exc:          # file learned.yaml hỏng: báo chứ không ghi đè mất cái đã học
            tg.send_message(f"⚠️ Chưa ghi được luật ({exc}). Kiểm tra data/learned.yaml trên VM.")
            return True
        log.info("Du dạy luật mới: %s", rule)
        tg.send_message(f"✅ Đã ghi nhớ: “{rule}”. Áp dụng từ lượt viết kịch bản kế tiếp. (/luat để xem hết)")
        return True
    return False


STYLE_COMMANDS = {("nhac", "to"): ("music", 1), ("nhac", "lon"): ("music", 1),
                  ("nhac", "nho"): ("music", -1), ("nhac", "be"): ("music", -1),
                  ("giong", "nhanh"): ("tempo", 1), ("giong", "cham"): ("tempo", -1),
                  ("nhip", "nhanh"): ("pace", -1), ("nhip", "cham"): ("pace", 1),
                  ("chu", "to"): ("captions", 1), ("chu", "lon"): ("captions", 1),
                  ("chu", "nho"): ("captions", -1), ("chu", "be"): ("captions", -1),
                  ("video", "ngan"): ("length", -1), ("video", "dai"): ("length", 1)}


def _fold(text: str) -> str:
    """Chữ thường, bỏ dấu tiếng Việt, gộp khoảng trắng: "/Nhạc  nhỏ" -> "/nhac nho"."""
    s = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return " ".join("".join(ch for ch in s if unicodedata.category(ch) != "Mn").split())


def _handle_style(con, text: str) -> bool:
    """/kieu (xem), /kieu tat|bat, /nhac to|nho, /giong nhanh|cham, /nhip nhanh|cham, /chu to|nho."""
    from . import style
    t = _fold(text)
    parts = t.split()
    if not parts or parts[0] not in ("/kieu", "/nhac", "/giong", "/nhip", "/chu", "/video"):
        return False
    try:
        if t == "/kieu":
            tg.send_message(style.status_text(cfg=_load_cfg()))
        elif t in ("/kieu tat", "/kieu bat"):
            style.set_paused(t.endswith("tat"))
            tg.send_message("⏸ Tạm dừng thử nghiệm: video kế tiếp dùng tâm khung của mỗi núm. /kieu bat để thử tiếp."
                            if t.endswith("tat") else "▶️ Thử nghiệm tiếp: mỗi video một tổ hợp mới.")
        elif len(parts) == 2 and (parts[0][1:], parts[1]) in STYLE_COMMANDS:
            knob, direction = STYLE_COMMANDS[(parts[0][1:], parts[1])]
            last = style.latest_applied(con, knob)
            before, after = style.shift(knob, direction)
            label = style.KNOBS[knob]["label"]
            show = lambda vals: " · ".join(style.fmt(knob, v) for v in vals)
            if before == after:
                tg.send_message(f"{label}: đã ở giới hạn an toàn ({show(after)}), không dời thêm được.")
            else:
                log.info("Du chỉnh cách dựng: %s %s -> %s", knob, before, after)
                tg.send_message(f"🎛 {label}: khung thử mới {show(after)} (trước: {show(before)}). Áp dụng từ"
                                " video dựng kế tiếp; hệ thống sẽ không tự dời ngược lại."
                                + (f"\nVideo gửi gần nhất dùng {style.fmt(knob, last)}." if last is not None else ""))
        else:
            tg.send_message("Lệnh chỉnh cách dựng: /giong nhanh|cham · /nhac to|nho · /nhip nhanh|cham ·"
                            " /chu to|nho · /video ngan|dai · /kieu (xem) · /kieu tat|bat")
    except Exception as exc:
        tg.send_message(f"⚠️ Chưa chỉnh được ({exc}). Kiểm tra data/learned.yaml trên VM.")
    return True


def _handle_growth(con, text: str) -> bool:
    """/kenh, /kenhlon, /youtube, /chude <từ khoá>."""
    from . import growth, topics
    t = _fold(text)
    if t == "/kenh":
        tg.send_message(growth.status_text(_load_cfg()))
        return True
    if t.startswith("/kenhlon"):
        from .analysis import big_channels
        parts = text.split(maxsplit=2)
        if len(parts) >= 3 and _fold(parts[1]) in ("them", "add"):
            try:
                info = big_channels.add_channel(parts[2])
            except Exception as exc:
                tg.send_message(f"⚠️ Chưa thêm được kênh: {exc}")
                return True
            tg.send_message(f"🏆 Đã thêm kênh “{info['title']}” ({info['subs']:,} người đăng ký) — agent Học kênh"
                            " lớn quét từ lượt Phân tích Chủ nhật tới.".replace(",", "."))
        else:
            tg.send_message(big_channels.status_text())
        return True
    if t == "/youtube":
        from . import yt_insights, yt_news
        news = yt_news.latest_lines(con)
        tg.send_message("\n".join([yt_insights.status_text()]
                                  + (["", "📰 Tin YouTube gần nhất liên quan tới kênh:"] + news if news else []))[:3900])
        return True
    words = text.split()
    if t.startswith("/chude"):
        query = " ".join(words[1:])
    elif t.startswith("/chu de"):
        query = " ".join(words[2:])
    else:
        return False
    if not query.strip():
        tg.send_message("Gửi kèm chủ đề, ví dụ: /chude thất nghiệp — kênh sẽ ưu tiên làm chủ đề đó.")
        return True
    cfg = _load_cfg()
    keys = topics.match(cfg, query)
    if not keys:
        topics.request(con, None, query, "du")
        tg.send_message(f"Kênh chưa có nguồn số liệu cho “{query}” — đã ghi vào danh sách mong muốn (báo cáo"
                        " tuần sẽ nhắc để thêm chỉ số mới).")
        return True
    names, lines = topics.catalog(cfg), []
    for key in keys:
        done = topics.covered(con, key)
        if done:
            lines.append(f"• {names[key]}: kênh đã có video — https://youtube.com/shorts/{done[0][1]}")
            continue
        status = topics.request(con, key, query, "du")
        lines.append(f"• {names[key]}: " + {"pending": "đã xếp hàng — lượt săn ý tưởng kế tiếp lấy trước",
                                            "duplicate": "đã có trong hàng đợi gần đây"}[status])
    tg.send_message("📌 Chủ đề “" + query + "”:\n" + "\n".join(lines))
    return True


def _handle_craft(con, text: str, background: bool = True) -> bool:
    """/hocnghe, /hocnghe deepresearch, /hocnghe them <link>."""
    from . import yt_craft
    t = _fold(text)
    if not (t.split()[0] == "/hocnghe" or t == "/hoc nghe" or t.startswith("/hoc nghe them ")):
        return False
    words = text.split()
    rest = " ".join(words[1:] if t.split()[0] == "/hocnghe" else words[2:])
    if _fold(rest).split()[:1] in (["deepresearch"], ["dr"]):
        tg.send_message(yt_craft.deep_research_prompts())
        return True
    if _fold(rest).split()[:1] in (["them"], ["add"]):
        try:
            n = yt_craft.queue_link(rest.split(maxsplit=1)[1] if len(rest.split()) > 1 else "")
        except Exception as exc:
            tg.send_message(f"⚠️ Chưa nhận được link: {exc}")
            return True
        tg.send_message(f"📚 Đã nhận ({n} link đang chờ). Đang xem / đọc — xong sẽ báo bài học rút được.")

        def work():
            c2 = db.connect()
            try:
                yt_craft.process_queue(c2)
            except Exception as exc:
                log.warning("Học nghề: đọc link Du gửi lỗi: %s", exc)
                tg.send_message(f"⚠️ Chưa đọc được link ({str(exc)[:200]}) — lượt Chủ nhật sẽ thử lại.")
            finally:
                c2.close()

        def isolated():
            # Đọc trang có thể mở Chromium: chạy NGOÀI giới hạn 400 MB của bot (src/isolate.py) — trước 03/12/2026 chạy
            # trong thread của bot, Chromium vượt trần là Linux giết cả bot duyệt
            from . import isolate
            try:
                r = isolate.run(["src.yt_craft", "--queue"], memory_max="2G", timeout=1800)
                ok, why = r.returncode == 0, (r.stderr or "").strip().splitlines()[-1:] or [""]
            except Exception as exc:
                ok, why = False, [str(exc)]
            if not ok:
                log.warning("Học nghề: đọc link Du gửi lỗi: %s", why[0])
                tg.send_message(f"⚠️ Chưa đọc được link ({why[0][:200]}) — lượt Chủ nhật sẽ thử lại.")
        if background:
            import threading
            threading.Thread(target=isolated, daemon=True).start()
        else:
            work()
        return True
    from .analysis import rising
    tg.send_long("\n".join([yt_craft.status_text(con)] + rising.status_lines()))
    return True


def _handle_naver(con, text: str) -> None:
    """/naver -> tiến độ nhiệm vụ tháng; /naver <số video> -> gửi lại gói đăng của video đó."""
    from .publish import naver
    cfg = _load_cfg()
    m = re.search(r"#?(\d+)", text)
    if not m:
        tg.send_message(naver.status_text(con, cfg))
        return
    video = db.get_video(con, int(m.group(1)))
    if not video or not video.get("script_id") or video["status"] not in ("approved", "publishing", "published"):
        tg.send_message(f"Không gửi được: video #{m.group(1)} không phải Shorts đã duyệt.")
        return
    if not naver.send_package(con, video, cfg, force=True):
        tg.send_message(f"Không có file / bài để gửi cho video #{video['id']} (hoặc Naver Clip chưa bật).")
