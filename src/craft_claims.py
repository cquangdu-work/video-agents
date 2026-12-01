"""Danh mục giả thuyết (ĐIỀU CẦN KIỂM — `CLAIMS`), trọng số bằng chứng và nhận diện nền tảng của agent Học nghề.

Tách khỏi `src/yt_craft.py` để danh sách giả thuyết của 5 nền tảng (YouTube, Facebook, Instagram, TikTok, Naver Clip)
độc lập với bộ tải nguồn và tính toán bảng đồng thuận. `src/yt_craft.py` nạp lại toàn bộ để giữ tương thích ngược.
"""
import re
from . import lang

PLATFORMS = {"youtube": "YouTube", "facebook": "Facebook", "instagram": "Instagram", "tiktok": "TikTok",
             "naver": "Naver Clip"}
ALL = tuple(PLATFORMS)
OWNER = {"youtube": "YouTube", "facebook": "Meta (Facebook)", "instagram": "Meta (Instagram)", "tiktok": "TikTok",
         "naver": "Naver"}
PLATFORM_WORDS = {"facebook": re.compile(r"facebook|\bfb\b|페이스북|페북", re.I),
                  "instagram": re.compile(r"instagram|\binsta\b|\big\b|mosseri|\breels?\b|인스타|릴스", re.I),
                  "tiktok": re.compile(r"tik ?tok|틱톡|\bfyp\b|for you (page|feed)", re.I),
                  "naver": re.compile(r"naver|네이버", re.I)}
PLATFORM_CRAFT = re.compile(r"algorithm|\breach\b|recommend|ranking|distribut|creator|monetiz|original|\bviews?\b|"
                            r"engag|\bgrow|follower|\bhooks?\b|caption|hashtag|insight|analytic|eligib|reward|trial|"
                            r"retention|watch time|\btips?\b|strateg|\bai\b|label|for you|\bfyp\b|\bsearch|\bseo\b|"
                            r"best time|viral|"
                            r"알고리즘|조회수|팔로워|수익|노출|떡상|성장|인사이트|도달|저장|공유|"
                            r"thuật toán|lượt xem|tiếp cận|tương tác|kiếm tiền|người theo dõi|phát triển", re.I)
PLATFORM_SKIP = re.compile(r"\bads?\b|advertis|\bpaid\b|\bboost|shopp|affiliate|commerce|\bb2b\b|linkedin|pinterest|"
                           r"\bthreads\b|snapchat|\bsnap\b|whatsapp|messenger|bluesky|\bx\b|twitter|smart glasses|"
                           r"ray-ban|earnings|lawsuit|\bban\b|\bbans\b|influencer marketing|\bbusiness|"
                           r"partnership|sponsor|brand deal|\bconvert|\bgroups?\b|"
                           r"quảng cáo|bán hàng|광고|쇼핑|공구", re.I)

TOPICS = {"mo_dau": "câu / hình mở đầu, vài giây đầu",
          "giu_chan": "giữ chân: nhịp, độ dài, câu thừa, cách kết",
          "tieu_de": "tiêu đề, hình thu nhỏ, mô tả, hashtag",
          "chu_de": "chọn chủ đề, ý tưởng, ngách",
          "phan_phoi": "nền tảng đề xuất / phân phối video thế nào, số đo",
          "nhip_dang": "giờ đăng, tần suất, đều đặn",
          "nguoi_xem": "người đăng ký, bình luận, cộng đồng",
          "kiem_tien": "điều kiện và chính sách kiếm tiền",
          "chinh_sach": "chính sách nội dung, AI, bản quyền, spam",
          "video_dai": "video dài, chuyển người xem Shorts sang video dài"}
EVIDENCE = {"chinh_thuc": ("chính thức", 3.0), "so_lieu": ("số liệu / thử nghiệm", 2.0),
            "kinh_nghiem": ("kinh nghiệm", 1.0), "y_kien": ("ý kiến", 0.5)}
VIDEO_TRUST = 0.8
OLD_MONTHS = 24
CONSENSUS = 3.0
MAX_LESSONS = 8
MAX_CHARS = 30000
SEARCH_CEILING = 6000
STATUS = {"dong_thuan": "đồng thuận", "tranh_cai": "tranh cãi", "nguoc": "nhiều nguồn nói ngược",
          "chua_du": "chưa đủ nguồn"}

CLAIMS = {
    "giay_dau": {"topic": "mo_dau", "shorts": True, "stages": ("writer", "producer"), "own": "engaged", "platforms": ALL,
                 "text": "Với video ngắn (Shorts / Reels / TikTok), 1-2 giây đầu quyết định người xem ở lại hay lướt qua.",
                 "advice": {"writer": "Câu đầu tiên phải tự gây tò mò bằng chính con số / sự đối lập — không chào,"
                                      " không dẫn dắt, không định nghĩa.",
                            "producer": "Khung hình đầu tiên đã phải có hình số liệu rõ ràng — không mở bằng màn hình"
                                        " trống hay chữ dẫn."}},
    "vong_lap": {"topic": "giu_chan", "shorts": True, "stages": ("writer",), "platforms": ALL,
                 "text": "Câu kết nối liền về câu mở đầu (vòng lặp) làm người xem xem lại, tăng thời lượng xem của video"
                         " ngắn.",
                 "advice": {"writer": "Câu kết nối liền mạch về câu mở đầu để video phát lại tự nhiên."}},
    "khong_cau_thua": {"topic": "giu_chan", "shorts": False, "stages": ("writer",), "platforms": ALL,
                       "text": "Video giữ chân tốt khi không có câu thừa: cắt phần dẫn dắt, câu nào cũng thêm thông tin.",
                       "advice": {"writer": "Câu nào bỏ đi mà video không mất gì thì bỏ; mỗi câu thêm thông tin hoặc"
                                            " nói con số đó nghĩa là gì."}},
    "ngan_hon": {"topic": "giu_chan", "shorts": True, "stages": ("strategy",), "own": "length", "market": "hit_seconds",
                 "text": "Shorts ngắn hơn (khoảng dưới 30 giây) thường được xem hết nhiều hơn và được đẩy mạnh hơn."},
    "doi_hinh": {"topic": "giu_chan", "shorts": True, "stages": ("producer",), "own": "pace", "market": "hit_shot",
                 "platforms": ALL,
                 "text": "Hình thay đổi đều đặn (vài giây một lần) giữ mắt người xem trên video ngắn.",
                 "advice": {"producer": "Cứ 2-3 giây phải có thay đổi trên hình (số mới hiện, thanh mọc, cảnh mới) —"
                                        " không để một hình đứng yên lâu."}},
    "tat_tieng": {"topic": "giu_chan", "shorts": True, "stages": ("producer",), "platforms": ALL,
                  "text": "Nhiều người xem video ngắn khi tắt tiếng: chữ / số trên hình phải tự kể được câu chuyện.",
                  "advice": {"producer": "Con số chính của mỗi cảnh phải đọc được trên hình mà không cần nghe."}},
    "tieu_de_shorts": {"topic": "tieu_de", "shorts": True, "stages": ("metadata",), "own": "search",
                       "text": "Trên luồng Shorts người xem gần như không đọc tiêu đề trước khi xem; tiêu đề chủ yếu có"
                               " tác dụng với tìm kiếm và trang kênh.",
                       "advice": {"metadata": "Tiêu đề nói rõ video đo gì (chủ đề + nước) bằng từ người ta hay tìm;"
                                              " không cần giật tít."}},
    "hashtag_it": {"topic": "tieu_de", "shorts": False, "stages": ("metadata",), "own": "hashtags",
                   "text": "Hashtag và thẻ (tags) giúp rất ít cho việc video được đề xuất.",
                   "advice": {"metadata": "Chỉ vài hashtag đúng chủ đề, không nhồi hashtag hay thẻ."}},
    "thu_nhom_nho": {"topic": "phan_phoi", "shorts": True, "stages": ("strategy",), "own": "plateau",
                     "text": "YouTube thử mỗi Shorts với một nhóm người xem nhỏ trước; họ xem / không lướt qua thì mới"
                             " mở rộng — nhiều video dừng ở cùng một mức lượt xem."},
    "nguoi_xem_quyet": {"topic": "phan_phoi", "shorts": False, "stages": ("strategy",), "platforms": ALL,
                        "text": "Hệ thống đề xuất đi theo phản hồi của người xem (xem bao lâu, có lướt qua không, có hài"
                                " lòng không), không theo mẹo kỹ thuật."},
    "gio_dang": {"topic": "nhip_dang", "shorts": True, "stages": ("strategy",), "own": "lifecycle",
                 "text": "Với Shorts, giờ đăng ít quan trọng vì video được thử dần với người xem trong nhiều ngày."},
    "deu_dan": {"topic": "nhip_dang", "shorts": False, "stages": ("strategy",), "market": "rising_per_week",
                "platforms": ALL,
                "text": "Đăng đều đặn quan trọng hơn đăng thật nhiều; đăng dày mà chất lượng giảm thì mỗi video bị"
                        " đẩy ít đi."},
    "mot_ngach": {"topic": "chu_de", "shorts": False, "stages": ("strategy",), "platforms": ALL,
                  "text": "Kênh giữ một chủ đề và định dạng nhất quán thì nền tảng tìm đúng người xem nhanh hơn."},
    "dung_luc": {"topic": "chu_de", "shorts": False, "stages": ("strategy",), "platforms": ALL,
                 "text": "Chủ đề đúng lúc (tin mới, số vừa công bố, chuyện đang được bàn) dễ có lượt xem đột biến hơn."},
    "shorts_sang_dai": {"topic": "video_dai", "shorts": False, "stages": ("strategy",), "own": "longform",
                        "text": "Người xem Shorts ít chuyển sang video dài của cùng kênh; video dài cần ý tưởng, tiêu đề"
                                " và hình thu nhỏ riêng."},
    "khong_theo_mau": {"topic": "kiem_tien", "shorts": False, "stages": ("writer",),
                       "text": "Nội dung sản xuất hàng loạt, theo mẫu, ít khác biệt giữa các video không được kiếm tiền"
                               " (nội dung không nguyên bản / lặp lại).",
                       "advice": {"writer": "Mỗi video phải có phát hiện riêng và cách kể riêng — đừng dùng lại khung"
                                            " câu của video trước."}},
    "nhan_ai": {"topic": "chinh_sach", "shorts": False, "stages": ("strategy",), "platforms": ALL,
                "text": "Nội dung tạo / chỉnh bằng AI trông như thật phải được gắn nhãn nội dung đã chỉnh sửa hoặc"
                        " tổng hợp."},
    "binh_luan": {"topic": "nguoi_xem", "shorts": False, "stages": ("strategy",), "platforms": ALL,
                  "text": "Trả lời bình luận và tương tác sớm với người xem giúp kênh lớn nhanh hơn."},
    "chuyen_doi_sub": {"topic": "nguoi_xem", "shorts": True, "stages": ("strategy",), "own": "subs_rate",
                       "platforms": ALL,
                       "text": "Kênh nhỏ / vừa thường có vài người đăng ký cho mỗi 1.000 lượt xem video ngắn (khoảng"
                               " 1-10); thấp hơn hẳn nghĩa là người xem chưa thấy lý do theo dõi kênh."},
    "series_dang_ky": {"topic": "nguoi_xem", "shorts": True, "stages": ("strategy",), "platforms": ALL,
                       "text": "Người xem video ngắn bấm theo dõi nhiều hơn khi nhận ra kênh có một loạt (series) nội"
                               " dung lặp lại đều đặn, thay vì các video rời rạc."},
    "fb_nguyen_ban": {"topic": "chinh_sach", "shorts": False, "stages": ("strategy",), "platforms": ("facebook",),
                      "text": "Facebook hạ phân phối và có thể ngừng kiếm tiền với Trang chủ yếu đăng lại nội dung của"
                              " người khác; nội dung gốc hoặc có thêm giá trị riêng được ưu tiên."},
    "fb_deu_reels": {"topic": "nhip_dang", "shorts": True, "stages": ("strategy",), "own": "fb_cadence",
                     "platforms": ("facebook",),
                     "text": "Chương trình kiếm tiền / tăng trưởng của Facebook xét Reels đăng đều trên nhiều ngày khác"
                             " nhau trong tháng."},
    "cau_tuong_tac": {"topic": "nguoi_xem", "shorts": False, "stages": ("post",), "platforms": ("facebook", "instagram"),
                      "text": "Câu xin tương tác (\"like nếu…\", \"chia sẻ nếu…\", \"bình luận CÓ\") bị Facebook /"
                              " Instagram hạ phân phối.",
                      "advice": {"post": "Không xin like / chia sẻ / bình luận theo kiểu câu tương tác; kết bằng một"
                                         " câu hỏi thật về con số."}},
    "chu_thich_dau": {"topic": "tieu_de", "shorts": False, "stages": ("post",), "platforms": ("facebook", "instagram"),
                      "text": "Câu đầu của chú thích (phần hiện trước \"xem thêm\") quyết định người ta có đọc / xem"
                              " tiếp hay không.",
                      "advice": {"post": "Câu đầu tiên (khoảng 125 ký tự) phải tự đứng được: con số bất ngờ nhất và"
                                         " đang đo cái gì."}},
    "logo_nen_tang": {"topic": "phan_phoi", "shorts": True, "stages": ("strategy",),
                      "platforms": ("facebook", "instagram"),
                      "text": "Reels mang logo / watermark của nền tảng khác (như TikTok) bị giảm phân phối."},
    "ig_nguyen_ban": {"topic": "chinh_sach", "shorts": False, "stages": ("strategy",), "platforms": ("instagram",),
                      "text": "Instagram chỉ đề xuất tài khoản cho người chưa theo dõi khi phần lớn bài gần đây là nội"
                              " dung gốc; tài khoản chủ yếu đăng lại nội dung người khác mất đề xuất."},
    "ig_gui": {"topic": "phan_phoi", "shorts": True, "stages": ("strategy",), "platforms": ("instagram",),
               "text": "Với Reels trên Instagram, lượt gửi cho bạn bè (chia sẻ qua tin nhắn) là tín hiệu mạnh để tiếp"
                       " cận người chưa theo dõi."},
    "ig_trial": {"topic": "phan_phoi", "shorts": True, "stages": ("strategy",), "platforms": ("instagram",),
                 "text": "Trial Reels (Reel thử, chỉ hiện cho người chưa theo dõi) giúp thử cách làm mới mà không làm"
                         " phiền người đang theo dõi."},
    "tt_mot_phut": {"topic": "kiem_tien", "shorts": False, "stages": ("strategy",), "own": "tt_length",
                    "platforms": ("tiktok",),
                    "text": "Creator Rewards của TikTok chỉ trả tiền cho video dài hơn 1 phút."},
    "tt_fyf": {"topic": "chinh_sach", "shorts": True, "stages": ("strategy",), "platforms": ("tiktok",),
               "text": "TikTok chỉ đưa lên For You video đạt tiêu chuẩn FYF; nội dung không nguyên bản, chất lượng thấp"
                       " hoặc AI không gắn nhãn bị loại khỏi For You."},
    "tt_tim_kiem": {"topic": "tieu_de", "shorts": True, "stages": ("strategy",), "platforms": ("tiktok",),
                    "text": "Người dùng TikTok tìm kiếm nhiều; từ khoá trong chú thích, chữ trên hình và lời nói giúp"
                            " video được tìm thấy lâu dài."},
}


def claim_platforms(c: dict) -> tuple:
    return tuple(c.get("platforms") or ("youtube",))


RELEVANT = re.compile(r"youtube|shorts?\b|algorithm|recommend|retention|\bhooks?\b|thumbnail|\btitles?\b|subscri|"
                      r"\bviews?\b|monetiz|\bypp\b|analytics|\bniche|viral|channel|"
                      r"유튜브|쇼츠|알고리즘|조회수|구독자|수익|채널|떡상|"
                      r"lượt xem|người đăng ký|kiếm tiền|\bkênh\b", re.I)
SKIP = re.compile(r"\breup\b|re-?up|share key|bán content|\bveo ?\d|\bsora\b|\bgrok\b|google flow|faceless ai|"
                  r"tạo (video|phim) (ngắn )?(bằng )?ai|phim ngắn ai|ai video generator|livestream|live stream|"
                  r"먹방|쇼핑 ?쇼츠|camera|microphone|lighting|gear|giveaway|podcast clip", re.I)
NEWS_CHANNEL = re.compile(r"\bnews\b|tin tức|\bvtv|\bvtc\b|thời sự|báo |뉴스|\bmbc\b|\bkbs\b|\bsbs\b|\bytn\b|\bjtbc\b",
                          re.I)
SKIP_EXTRA = re.compile(r"facebook|tiktok|instagram", re.I)
MISSING = re.compile(r"can.t be found|isn.t available|page not found|không tìm thấy trang", re.I)
URL_RE = re.compile(r"https?://\S+")
YT_ID = re.compile(r"(?:youtu\.be/|[?&]v=|/shorts/|/live/)([\w-]{11})")


def _cfg(cfg: dict) -> dict:
    return {"official_pages": [], "official_channels": [], "practice_channels": [], "practice_feeds": [],
            "practice_queries": [], "watch_per_week": 5, "read_per_week": 4, "search_days": 28,
            "max_age_months": 18, **((cfg or {}).get("yt_craft") or {})}


def platforms_cfg(cfg: dict) -> dict:
    raw = ((cfg or {}).get("yt_craft") or {}).get("platforms") or {}
    out = {"enabled": [], "official_pages": {}, "official_channels": [], "practice_channels": [],
           "practice_feeds": [], "practice_queries": [], "watch_per_week": 2, "read_per_week": 2, "search_days": 28,
           "max_age_months": 12, **raw}
    out["enabled"] = [p for p in out.get("enabled") or [] if p in PLATFORMS and p != "youtube"]
    if raw.get("enabled") is False:
        out["enabled"] = []
    return out


def guess_platform(text: str, default: str = "youtube") -> str:
    text = str(text or "")
    if re.match(r"https?://", text):
        is_yt = re.match(r"https?://(www\.|m\.)?(youtube\.com|youtu\.be)/", text)
        text = ("youtube " if is_yt else "") + re.sub(r"^https?://[^/]+", "", text)
    if re.search(r"youtube|youtu\.be|\bshorts\b|유튜브|쇼츠", text, re.I):
        return "youtube"
    for p, rx in PLATFORM_WORDS.items():
        if rx.search(text):
            return p
    return default


def deep_research_prompts() -> str:
    """Câu hỏi mẫu để Du dán vào Deep Research của app Gemini (/hocnghe deepresearch)."""
    qs = lang.pick(
        vi=["Tổng hợp kinh nghiệm THỰC TẾ (có số liệu của chính người làm) về cách kênh YouTube Shorts giải thích số"
            " liệu / kiến thức tăng người đăng ký và tỷ lệ xem qua vài giây đầu trong 2025-2026. Ưu tiên Reddit, blog,"
            " bản tin của người làm kênh; ghi rõ link từng nguồn.",
            "Kinh nghiệm thực tế của người làm Facebook Reels và Trang Facebook ở Việt Nam năm 2025-2026: điều gì làm"
            " tăng lượt xem / người theo dõi, nội dung nguyên bản, kiếm tiền. Ghi link từng nguồn.",
            "Những kênh dạng 'so sánh các nước bằng số liệu / bản đồ' (data visualization Shorts) đã lớn nhanh thế nào:"
            " nhịp đăng, độ dài, câu mở đầu, chuyển người xem Shorts sang video dài. Ghi link từng nguồn."],
        ko=["2025-2026년 유튜브 쇼츠 정보·통계 채널 운영자가 직접 공유한 경험과 수치(구독자 전환, 초반 이탈, 조회수)를"
            " 정리해 주세요. 블로그, 커뮤니티, 뉴스레터 우선이며 출처 링크를 모두 적어 주세요.",
            "네이버 클립 크리에이터(2025-2026) 실제 활동 후기: 조회수, 미션 달성, 수익, 잘 되는 콘텐츠 유형. 출처 링크 포함.",
            "인스타그램 릴스 / 페이스북 릴스로 정보·데이터 콘텐츠를 키운 한국 계정의 실제 경험(도달, 팔로워 전환, 공유)."
            " 출처 링크 포함."])
    return ("🔬 Câu hỏi mẫu cho Deep Research (app Gemini — có trong gói AI Pro, không tốn tiền API):\n\n"
            + "\n\n".join(f"{i}. {q}" for i, q in enumerate(qs, 1))
            + "\n\nCách gửi cho đội agent: chạy Deep Research -> Export to Docs -> Chia sẻ: 'Bất kỳ ai có đường liên"
              " kết' -> gửi /hocnghe them <link Google Docs>. Agent lấy các nguồn được trích và đọc từng nguồn gốc.")
