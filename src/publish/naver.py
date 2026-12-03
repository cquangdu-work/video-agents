"""Gói đăng NAVER CLIP (kênh Hàn — Du tham gia chương trình Clip Creator, 01/12/2026).

Naver KHÔNG có API đăng clip: chỉ đăng được bằng app Clip Creator / app Naver (thông báo chính thức "클립 크리에이터
프로그램 유의사항" — đọc nguyên văn 01/12/2026). Vì vậy sau khi Du bấm ✅ ở video, bot gửi Du một GÓI để tự đăng
từ điện thoại (~1-2 phút):
  - 동영상 클립: file video BẢN CHO NAVER (chỉ giọng + hiệu ứng, KHÔNG nhạc nền — nhạc YouTube Audio Library có thể
    chỉ được phép dùng trên YouTube; nhạc trong trình biên tập Clip thì Naver đã xử lý bản quyền: muốn có nhạc thì
    chọn trong app) + chữ mô tả để chép;
  - 게시물 클립: ảnh 4:5 + chữ của bài viết ảnh đã duyệt cùng video (bài Facebook / Instagram tiếng Hàn).
Du đăng xong bấm "✅ Đã đăng" -> bot đếm tiến độ nhiệm vụ tháng (cơ bản: 10 video HOẶC 15 bài; làm đủ CẢ HAI được bốc
thăm thêm), cuối tháng còn thiếu thì nhắc.

Luật của chương trình cần giữ (nguyên văn thông báo):
  - "자막 생성, 색 보정 등 보조적인 수단으로 AI를 일부 활용할 수 있으나 이 경우 이와 같은 사정을 알 수 있도록 클립
    콘텐츠 내 관련 안내를 추가해 주세요. 단, 클립의 전체 혹은 대부분을 AI를 활용하여 생성한 경우, 참여로 인정되지
    않으며..." -> mọi chữ trong gói kèm dòng AI_NOTE, và nhắc Du bật "AI 활용" khi đăng;
  - "동일한 내용을 단순 반복한 클립 콘텐츠는 참여로 인정되지 않아..." / "타 플랫폼의 워터마크가 삽입된 콘텐츠는 활동
    개수에 포함되지 않을 수 있으니" -> video của kênh chỉ có logo của chính kênh;
  - "동영상 클립의 경우 영상으로 구성된 것에 한하여" -> chỉ Shorts (video dài 16:9 không gửi);
  - clip phải giữ công khai tới ngày công bố kết quả.
"""
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import db
from .. import telegram_bot as tg

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
AI_NOTE = ("※ AI 활용 안내: 출처(본문 표기)의 수치를 직접 대조해 차트·화면을 만들었고, 대본 작성과 내레이션 음성에"
           " AI를 활용했습니다.")
AI_NOTE_HUMAN = ("※ AI 활용 안내: 출처(본문 표기)의 수치를 직접 대조해 차트·화면을 제작하고 직접 내레이션을 녹음했으며,"
                 " 대본 초안 정리에만 AI를 보조로 활용했습니다.")
MUSIC_LINE = ("배경음악:", "Nhạc nền:")        # mô tả YouTube ghi công nhạc — bản Naver không có nhạc nền
AI_LINE = re.compile(r"AI 음성|giọng (đọc )?AI|AI voice", re.I)   # dòng nhãn AI sẵn có của mô tả: thay bằng AI_NOTE
CLIP_TEXT_MAX = 1000
HASHTAGS_MAX = 5


def cfg_of(cfg: dict) -> dict:
    """`publish.naver` khi đã bật, không thì {}."""
    n = ((cfg or {}).get("publish") or {}).get("naver") or {}
    return n if n.get("enabled") else {}


def enabled(cfg: dict) -> bool:
    return bool(cfg_of(cfg))


def video_path(script_id) -> Path:
    """File video cho Naver: bản không nhạc nền (dựng cùng lúc với bản phát hành — assemble.py, music_rights.py);
    video dựng trước 01/12/2026 mang tên cũ naver_<id>.mp4."""
    from .music_rights import no_music_path
    path = no_music_path(script_id)
    return path if path.exists() else OUTPUT / f"naver_{script_id}.mp4"


def _tz(cfg: dict) -> timezone:
    return timezone(timedelta(hours=float((cfg.get("daily") or {}).get("utc_offset_hours", 9))))


def has_human_voice(script_id) -> bool:
    """Video đã được Du tự thu giọng thật qua Telegram (assemble.dub_with_voice) -> ghi chú AI chỉ nêu phần nháp kịch bản."""
    import json
    if not script_id:
        return False
    try:
        meta = json.loads((ROOT / "data" / "render" / f"audio_{script_id}" / "meta.json").read_text(encoding="utf-8"))
        return bool(meta.get("human_voice"))
    except (OSError, ValueError):
        return False


def ai_note_for(video: dict) -> str:
    return AI_NOTE_HUMAN if has_human_voice((video or {}).get("script_id")) else AI_NOTE


def clip_text(video: dict) -> str:
    """Chữ mô tả 동영상 클립: tiêu đề + mô tả YouTube (bỏ link YouTube, #Shorts, dòng ghi công nhạc) + tối đa 5
    hashtag + dòng AI_NOTE. Đường link (nguồn World Bank…) bỏ, giữ TÊN nguồn: app Clip hiện link thành chuỗi chữ dài
    không bấm được (ảnh Du gửi 01/12/2026: "…view=map&year=2025") — link bài viết / tin có ô "콘텐츠 링크" riêng."""
    from .facebook import caption
    tags, lines = [], []
    for line in caption(video).splitlines():
        if "://" in line:
            line = re.sub(r"\s*[—–-]?\s*https?://\S+", "", line).rstrip(" —–-:")
            if not line.strip():
                continue
        s = line.strip()
        if s.startswith(MUSIC_LINE) or AI_LINE.search(s):
            continue
        if s.startswith("#"):
            tags += [w for w in s.split() if w.startswith("#")]
            continue
        lines.append(line)
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    tags = list(dict.fromkeys(tags))[:HASHTAGS_MAX]
    note = ai_note_for(video)
    tail = ("\n\n" + " ".join(tags) if tags else "") + "\n\n" + note
    return body[:CLIP_TEXT_MAX - len(tail)].rstrip() + tail


def post_parts(video: dict, source_name: str = None):
    """(chữ, ảnh) của 게시물 클립 = bài viết ảnh đã duyệt cùng video (Instagram, không có thì Facebook), hoặc None.
    Dòng 출처 đặt lại theo nguồn thật (fb_post.with_source); hashtag giữ ở cuối, trước dòng AI_NOTE."""
    from ..fb_post import strip_hashtags, with_source
    text = (video.get("ig_post") or video.get("fb_post") or "").strip()
    image = video.get("ig_post_image") or video.get("fb_post_image")
    if not text or not image or not Path(image).exists():
        return None
    tags = re.findall(r"(?m)^\s*(#\S+(?:\s+#\S+)*)\s*$", text)
    body = with_source(strip_hashtags(text), source_name)
    return body + ("\n\n" + tags[-1].strip() if tags else "") + "\n\n" + ai_note_for(video), Path(image)


def _source_of(con, video: dict):
    row = con.execute("SELECT i.source_name FROM scripts s JOIN ideas i ON i.id = s.idea_id WHERE s.id = ?",
                      (video.get("script_id"),)).fetchone()
    return row[0] if row else None


def category_for(con, video: dict, ncfg: dict) -> str:
    """카테고리 gợi ý cho một video: luật đầu tiên khớp tiêu đề + tên nguồn (`category_rules`), không thì `category`.
    Danh sách 카테고리 của app (Du gửi ảnh 01/12/2026) có 경제 / 과학 / 테크 / 인문, 교양 / 이슈 / 건강, 의학…"""
    row = con.execute("SELECT i.title, i.source_name FROM scripts s JOIN ideas i ON i.id = s.idea_id WHERE s.id = ?",
                      (video.get("script_id"),)).fetchone() if video.get("script_id") else None
    hay = " ".join(str(x or "") for x in (video.get("title"), *(row or ())))
    for rule in ncfg.get("category_rules") or []:
        try:
            if re.search(str(rule.get("match") or ""), hay, re.I):
                return str(rule.get("category") or "").strip()
        except re.error as exc:
            log.warning("Luật 카테고리 lỗi (%s): %s", rule, exc)
    return str(ncfg.get("category") or "").strip()


def _today(cfg: dict, now: datetime = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(_tz(cfg)).date().isoformat()


def packages_today(con, cfg: dict, now: datetime = None) -> int:
    day = _today(cfg, now)
    return con.execute(f"SELECT COUNT(*) FROM state WHERE {_like('pkg')} AND value = ?", (day,)).fetchone()[0]


def _like(kind: str) -> str:
    """Điều kiện SQL "khoá bắt đầu bằng naver_<kind>_". Trong LIKE dấu "_" khớp MỌI ký tự (bản đầu: 'naver_pkg_%'
    khớp cả khoá 'naver_pkgpost_…') -> so bằng substr."""
    prefix = f"naver_{kind}_"
    return f"substr(key, 1, {len(prefix)}) = '{prefix}'"


def send_package(con, video: dict, cfg: dict, now: datetime = None, force: bool = False) -> bool:
    """Gửi Du gói đăng Naver Clip của một Shorts vừa duyệt (mỗi video một lần trừ khi `force`). Video: tối đa
    `videos_per_day` gói / ngày; bài ảnh: luôn gửi khi video có bài. Trả True nếu đã gửi gì đó."""
    ncfg = cfg_of(cfg)
    if not ncfg or not video.get("script_id"):
        return False
    key = f"naver_pkg_{video['id']}"
    if db.get_state(con, key) and not force:
        return False
    (clips_done, posts_done), (need_c, need_p) = progress(con, cfg, now), mission(cfg)
    want_video = force or (packages_today(con, cfg, now) < int(ncfg.get("videos_per_day", 1)) and clips_done < need_c)
    post = post_parts(video, _source_of(con, video)) if (force or posts_done < need_p) else None
    if post:                         # soát lại bằng cổng bậc đơn vị (thêm 01/12/2026 — bài #19 đã duyệt mà sai 10 lần)
        from ..claims import scale_problems
        row = con.execute("SELECT i.title, i.summary FROM scripts s JOIN ideas i ON i.id = s.idea_id WHERE s.id = ?",
                          (video["script_id"],)).fetchone()
        bad = scale_problems([post[0]], f"{row[0] or ''} {row[1] or ''}") if row else []
        if bad:
            tg.send_message(f"⚠️ Không gửi bài ảnh Naver của video #{video['id']}: " + "; ".join(bad))
            post = None
    if not want_video and not post:
        return False
    sent_video = sent_post = False
    cat = category_for(con, video, ncfg)
    # 카테고리 là ô BẮT BUỘC của màn hình đăng (ảnh Du gửi 01/12/2026); Naver không công bố danh sách -> Du chọn một lần,
    # ghi vào publish.naver.category để bot nhắc đúng tên
    cat_step = f"카테고리: {cat}" if cat else "chọn 카테고리 (bắt buộc)"
    if want_video:
        path = video_path(video["script_id"])
        note = "bản KHÔNG nhạc nền (muốn có nhạc: chọn nhạc trong trình biên tập Clip — Naver đã xử lý bản quyền)"
        if not path.is_file():
            path = ROOT / str(video.get("file") or "")
            note = ("bản phát hành CÓ nhạc nền YouTube Audio Library (chưa có bản riêng cho Naver) — nhạc này có thể"
                    " chỉ được phép trên YouTube")
        if path.is_file():               # is_file: video["file"] rỗng thì path là thư mục gốc — exists() vẫn đúng
            # chỉ tính là đã gửi khi Telegram NHẬN cả file lẫn chữ (03/12/2026: trước đây không xem kết quả gửi)
            sent_video = bool(tg.send_document(path, caption=(
                f"📦 Naver Clip — 동영상 클립 cho video #{video['id']}: {note}.\n"
                "App Clip Creator: 만들기 → 동영상 → chọn file này → dán chữ ở tin dưới →"
                f" {cat_step} → bật 'AI 활용' → 올리기. Đăng xong bấm ✅ ở tin dưới.")))
            sent_video = sent_video and bool(
                tg.send_message(clip_text(video), buttons=[[("✅ Đã đăng video Naver", f"nv:{video['id']}")]]))
        else:
            log.warning("Không có file video #%s để gửi gói Naver", video["id"])
    if post:
        text, image = post
        sent_post = bool(tg.send_document(image, caption=(
            f"📦 Naver Clip — 게시물 클립 (bài ảnh) cho video #{video['id']}: 만들기 →"
            f" 게시물 → chọn ảnh này → dán chữ ở tin dưới → {cat_step} → bật 'AI 활용' → 올리기.")))
        sent_post = sent_post and bool(
            tg.send_message(text, buttons=[[("✅ Đã đăng bài Naver", f"np:{video['id']}")]]))
        if sent_post:
            db.set_state(con, f"naver_sentpost_{video['id']}", _today(cfg, now))
    # "naver_pkg_<id>" = đã gửi gói VIDEO (03/12/2026): trước đây gửi chỉ bài ảnh cũng ghi khoá này -> ăn mất suất video
    # trong ngày (packages_today) và /naver nhắc nhầm "video chưa đăng"
    if sent_video:
        db.set_state(con, key, _today(cfg, now))
    return sent_video or sent_post


def _month(cfg: dict, now: datetime = None) -> str:
    return _today(cfg, now)[:7]


def progress(con, cfg: dict, now: datetime = None) -> tuple:
    """(số video, số bài) Du đã đăng lên Naver Clip trong tháng này (theo ngày bấm ✅, giờ của Du)."""
    month = _month(cfg, now)
    count = lambda kind: con.execute(f"SELECT COUNT(*) FROM state WHERE {_like(kind)} AND value LIKE ?",
                                     (f"{month}%",)).fetchone()[0]
    return count("clip"), count("post")


def mission(cfg: dict) -> tuple:
    m = cfg_of(cfg).get("mission") or {}
    return int(m.get("clips", 10)), int(m.get("posts", 15))


def progress_line(con, cfg: dict, now: datetime = None) -> str:
    (clips, posts), (need_c, need_p) = progress(con, cfg, now), mission(cfg)
    basic = clips >= need_c or posts >= need_p
    both = clips >= need_c and posts >= need_p
    state = ("✅ đủ cả hai (được bốc thăm thêm)" if both else
             "✅ đạt nhiệm vụ cơ bản" if basic else "chưa đạt nhiệm vụ cơ bản")
    return (f"Naver Clip tháng {_month(cfg, now)[5:]}: {clips}/{need_c} video · {posts}/{need_p} bài — {state}"
            f" (cơ bản: {need_c} video HOẶC {need_p} bài)")


def mark(con, kind: str, video_id: int, cfg: dict, now: datetime = None) -> str:
    """Du bấm "✅ Đã đăng" (kind: clip | post). Bấm lại không đếm hai lần. Trả câu báo tiến độ."""
    key = f"naver_{kind}_{video_id}"
    if not db.get_state(con, key):
        db.set_state(con, key, _today(cfg, now))
    return progress_line(con, cfg, now)


def pending(con, cfg: dict, now: datetime = None) -> tuple:
    """(video, bài) đã gửi gói trong tháng mà Du chưa bấm "đã đăng" — id video."""
    month = _month(cfg, now)
    ids = lambda kind: [int(r[0].rsplit("_", 1)[1]) for r in con.execute(
        f"SELECT key FROM state WHERE {_like(kind)} AND value LIKE ?", (f"{month}%",))]
    clip = [i for i in ids("pkg") if not db.get_state(con, f"naver_clip_{i}")]
    post = [i for i in ids("sentpost") if not db.get_state(con, f"naver_post_{i}")]
    return clip, post


def remind(con, cfg: dict, now: datetime = None) -> bool:
    """Cuối tháng (còn ≤ `remind_days` ngày, giờ của Du) mà chưa đạt nhiệm vụ cơ bản -> nhắc Du, mỗi ngày một lần,
    kèm các gói đã gửi mà chưa đăng."""
    ncfg = cfg_of(cfg)
    if not ncfg:
        return False
    local = (now or datetime.now(timezone.utc)).astimezone(_tz(cfg))
    nxt = (local.replace(day=28) + timedelta(days=4)).replace(day=1)
    left = (nxt.date() - local.date()).days               # tính cả hôm nay
    (clips, posts), (need_c, need_p) = progress(con, cfg, now), mission(cfg)
    if left > int(ncfg.get("remind_days", 5)) or clips >= need_c or posts >= need_p:
        return False
    key = f"naver_remind_{local.date().isoformat()}"
    if db.get_state(con, key):
        return False
    db.set_state(con, key, "1")
    clip, post = pending(con, cfg, now)
    tg.send_message(f"⏰ Còn {left} ngày hết tháng. {progress_line(con, cfg, now)}"
                    + (f"\nGói video đã gửi chưa đăng: {', '.join('#' + str(i) for i in clip)}" if clip else "")
                    + (f"\nGói bài ảnh đã gửi chưa đăng: {', '.join('#' + str(i) for i in post)}" if post else "")
                    + "\nGửi lại một gói: /naver <số video>")
    return True


def status_text(con, cfg: dict, now: datetime = None) -> str:
    if not enabled(cfg):
        return "Naver Clip chưa bật cho kênh này (publish.naver.enabled)."
    clip, post = pending(con, cfg, now)
    return ("📦 " + progress_line(con, cfg, now)
            + (f"\nGói video chưa đăng: {', '.join('#' + str(i) for i in clip)}" if clip else "")
            + (f"\nGói bài ảnh chưa đăng: {', '.join('#' + str(i) for i in post)}" if post else "")
            + "\nGửi lại gói của một video: /naver <số video>")
