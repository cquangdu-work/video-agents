"""Bình luận đầu tiên của kênh dưới mỗi video (Du đồng ý 26/11/2026).

Vì sao: tới 26/11 gần như mọi video của cả hai kênh có 0 bình luận, trong khi bình luận là một trong các tín hiệu
"người xem tương tác" của YouTube, và lời gợi ý chủ đề trong bình luận đi thẳng vào hàng chờ chủ đề (agent Cộng
đồng, src/topics.py). Kênh tự mở lời bằng MỘT câu hỏi để người xem có chỗ trả lời.

Luật:
  - Câu do CODE ghép từ mẫu cố định (không gọi model): không có số liệu mới nào cần kiểm chứng, không câu view.
  - Chỉ đăng khi bot đã thấy video CÔNG KHAI (review.check_scheduled) — đúng lúc YouTube bắt đầu phân phối.
  - Mỗi video đúng một lần (state `yt_comment_<id>`), tốn 50 đơn vị hạn mức (yt_quota "insert").
  - YouTube API không ghim được bình luận: Du muốn ghim thì làm tay trong ứng dụng.
  - Tắt: `publish.youtube.first_comment: false` trong file cấu hình kênh.
"""
import logging
import re

from .. import db, lang
from ..sources.datatable import (REGION_TABLE_KO, REGION_TABLE_VI, SCATTER_TABLE, SCATTER_TABLE_KO, SGG_TABLE_KO,
                                 WORLD_TABLE, WORLD_TABLE_KO)

log = logging.getLogger(__name__)

# Mẫu xoay vòng theo số video. {source}: tên nguồn số liệu của ý tưởng (World Bank Open Data, Our World in Data...).
TEMPLATES = {
    "vi": [
        "Con số này có giống bạn đoán không? Muốn xem Việt Nam đứng thứ mấy ở chỉ số nào nữa, bình luận để kênh làm"
        " video tiếp nhé 👇",
        "Con số nào trong video làm bạn bất ngờ nhất? 👇 (Số liệu: {source})",
        "Bạn muốn so Việt Nam với nước nào tiếp theo? Gợi ý trong bình luận, kênh sẽ làm thành video. Số liệu:"
        " {source}",
    ],
    "ko": [
        "이 숫자, 예상하셨나요? 한국의 순위가 궁금한 통계가 있다면 댓글로 남겨 주세요. 영상으로 만들어 볼게요 👇",
        "영상에서 가장 의외였던 숫자는 무엇인가요? 👇 (출처: {source})",
        "한국과 비교해 보고 싶은 나라가 있나요? 댓글로 알려 주시면 다음 영상으로 만들어요. 출처: {source}",
    ],
}
LONG_TEMPLATES = {          # video dài hằng tuần (không có một nguồn duy nhất)
    "vi": "Tuần sau bạn muốn kênh làm chủ đề nào? Gợi ý trong bình luận 👇",
    "ko": "다음 주에는 어떤 주제를 다뤄 볼까요? 댓글로 알려 주세요 👇",
}


_TOP_VI = re.compile(r"^Cao nhất:\s*([^;\n]+?)\s+-?\d", re.M)
_TOP_KO = re.compile(r"^가장 높은 곳:\s*([^;\n]+?)\s+-?\d", re.M)
_TITLE_TOP_VI = re.compile(r"—\s*cao nhất\s+([^,;\n]+)")
_TITLE_TOP_KO = re.compile(r"—\s*1위\s+([^,;\n]+)")


def _contextual_text(code: str, source: str, title: str, summary: str) -> str:
    """Câu hỏi mở lời gắn đúng loại dữ liệu của video (không gọi LLM, chỉ lấy nhãn tên đã kiểm trong tóm tắt)."""
    t, s = str(title or "").strip(), str(summary or "").strip()
    if not (t or s):
        return ""
    src_str = str(source or "").strip()
    src = (f" (Số liệu: {src_str})" if code == "vi" else f" (출처: {src_str})") if src_str else ""
    if code == "vi" and REGION_TABLE_VI in s:
        m = _TOP_VI.search(s) or _TITLE_TOP_VI.search(t)
        top = m.group(1).strip() if m else ""
        extra = f" Vị trí dẫn đầu của {top} có giống bạn đoán không?" if top else ""
        return f"Tỉnh, thành phố nơi bạn sống đang đứng thứ mấy trên bản đồ này?{extra} 👇{src}"
    if code == "ko" and (REGION_TABLE_KO in s or SGG_TABLE_KO in s):
        where = "우리 동네" if SGG_TABLE_KO in s else "여러분 지역"
        m = _TOP_KO.search(s) or _TITLE_TOP_KO.search(t)
        top = m.group(1).strip() if m else ""
        extra = f" 1위 {top}, 체감과 비슷한지 댓글로 알려 주세요" if top else " 댓글로 알려 주세요"
        return f"{lang.josa(where, '은/는')} 이 지도에서 몇 위인가요?{extra} 👇{src}"
    # nước của người xem: câu hỏi "thứ hạng của Việt Nam / 한국" chỉ hỏi khi bảng số có nước đó
    home = "Việt Nam" if code == "vi" else "한국"
    if (SCATTER_TABLE in s or SCATTER_TABLE_KO in s) and home in s:
        return (
            f"Vị trí của Việt Nam trên biểu đồ hai chiều này có làm bạn bất ngờ không?"
            f" Bạn muốn kênh ghép tiếp hai chỉ số nào? 👇{src}" if code == "vi"
            else f"이 산점도에서 한국의 위치, 예상과 비슷하셨나요? 다음에 함께 비교해 보고 싶은 두 지표를 댓글로 남겨 주세요 👇{src}"
        )
    if (WORLD_TABLE in s or WORLD_TABLE_KO in s) and home in s:
        return (
            f"Thứ hạng của Việt Nam trên bản đồ thế giới này có giống bạn hình dung không?"
            f" Bạn muốn xem tiếp bản đồ về chỉ số nào? 👇{src}" if code == "vi"
            else f"세계 지도에서 본 한국의 순위, 예상과 비슷하셨나요? 다음으로 보고 싶은 세계 통계를 댓글로 남겨 주세요 👇{src}"
        )
    if "cuộc đua" in t.lower() or "순위 경쟁" in t or "순위 경쟁" in s:
        return (
            f"Trong cuộc đua xếp hạng này, bước ngoặt của nước nào làm bạn bất ngờ nhất?"
            f" Gợi ý thêm chỉ số để kênh dựng tiếp nhé 👇{src}" if code == "vi"
            else f"이번 순위 경쟁에서 가장 의외였던 나라는 어디인가요? 다음으로 비교해 보고 싶은 지표를 댓글로 남겨 주세요 👇{src}"
        )
    if "Khoảng cách:" in s or "격차:" in s:
        return (
            f"Khoảng cách này theo bạn 10 năm tới sẽ thu hẹp nhanh hay chậm?"
            f" Chia sẻ góc nhìn của bạn trong bình luận nhé 👇{src}" if code == "vi"
            else f"이 격차는 앞으로 10년 뒤 어떻게 달라질까요? 여러분의 생각을 댓글로 들려주세요 👇{src}"
        )
    return ""


def text_for(video: dict, source: str = "", title: str = "", summary: str = "") -> str:
    """Câu bình luận cho một video. Có tóm tắt bảng số -> câu hỏi bám đúng loại bản đồ/cuộc đua; không thì xoay vòng mẫu."""
    code = lang.code()
    if not video.get("script_id"):
        return LONG_TEMPLATES[code]
    ctx = _contextual_text(code, source, title, summary)
    if ctx:
        return ctx
    options = TEMPLATES[code]
    pick = options[int(video.get("id") or 0) % len(options)]
    if "{source}" in pick and not str(source or "").strip():
        pick = options[0]
    return pick.format(source=str(source or "").strip())


def _idea_of(con, video: dict) -> tuple:
    if not video.get("script_id"):
        return "", "", ""
    row = con.execute("SELECT i.source_name, i.title, i.summary FROM scripts s JOIN ideas i ON i.id = s.idea_id"
                      " WHERE s.id = ?", (video["script_id"],)).fetchone()
    return tuple(x or "" for x in row) if row else ("", "", "")


def _source_of(con, video: dict) -> str:
    return _idea_of(con, video)[0]


def post(con, video: dict, cfg: dict, poster=None) -> str:
    """Đăng bình luận đầu tiên cho video đã công khai. Trả về id bình luận, hoặc "" nếu không đăng (đã đăng rồi,
    tắt trong cấu hình, token thiếu quyền, lỗi — lỗi chỉ ghi log, không làm hỏng việc đăng video)."""
    from . import youtube, yt_quota
    if not cfg.get("publish", {}).get("youtube", {}).get("first_comment", False):
        return ""
    key = f"yt_comment_{video['id']}"
    if db.get_state(con, key) or not video.get("youtube_id"):
        return ""
    if poster is None:
        if not youtube.has_scope(youtube.FORCE_SSL):
            log.info("Bỏ qua bình luận đầu tiên video #%s: token chưa có quyền bình luận", video["id"])
            return ""
        poster = lambda vid, text: youtube.post_comment(vid, text, youtube.access_token())
    src_name, title, summary = _idea_of(con, video)
    text = text_for(video, src_name, title=title, summary=summary)
    try:
        yt_quota.spend("insert")
        cid = poster(video["youtube_id"], text)
    except Exception as exc:
        log.warning("Chưa đăng được bình luận đầu tiên video #%s: %s", video["id"], exc)
        return ""
    db.set_state(con, key, cid or "posted")
    log.info("Đã đăng bình luận đầu tiên video #%s: %s", video["id"], text)
    return cid or "posted"


def own_comment_ids(con) -> set:
    """Id các bình luận đầu tiên kênh đã đăng — agent Cộng đồng bỏ qua (không tự phân loại câu của chính mình)."""
    return {v for (v,) in con.execute("SELECT value FROM state WHERE key LIKE 'yt_comment_%'") if v}
