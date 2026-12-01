"""Agent HỌC NGHỀ YOUTUBE (29/11/2026) — mỗi Chủ nhật tìm và học kinh nghiệm làm YouTube từ ba lớp nguồn, rồi
CODE tổng hợp thành "bảng đồng thuận" trước khi bất cứ điều gì tới tay các agent khác.

1. CHÍNH THỨC — YouTube thực sự quy định và vận hành thế nào:
   - trang Trợ giúp YouTube + "How YouTube Works" (`yt_craft.official_pages`): đọc toàn văn, nhớ bản chữ; tuần sau
     trang ĐỔI thì so câu thêm / bớt, model tóm tắt đúng phần đổi; đổi về kiếm tiền / chính sách -> báo Du ngay;
   - kênh YouTube chính thức (Creator Insider, YouTube Creators — RSS, không tốn quota): Gemini XEM video mới về
     Shorts / đề xuất / Analytics (người của YouTube nói hệ thống chạy thế nào).
2. THỰC CHIẾN — người làm YouTube chia sẻ gì: kênh dạy làm YouTube (`practice_channels`, RSS), bài viết ngành
   (`practice_feeds`), video kinh nghiệm cùng thị trường Việt / Hàn (`practice_queries`, tìm 28 ngày/lần — 100 đơn
   vị quota mỗi từ khoá), link Du gửi (/hocnghe them <link>).
3. DỮ LIỆU — kênh nào đang lên, video nào đang chạy và vì sao: src/analysis/rising.py (số đo của nó hiện cạnh
   các điều trong bảng).

NỀN TẢNG KHÁC (01/12/2026, Du xin "tăng thêm nguồn học làm kênh ở các trang mạng xã hội khác"): kênh cũng đăng lên
Facebook (Reels + bài ảnh), Instagram (Reels + bài ảnh) và TikTok (kênh Hàn) -> `yt_craft.platforms` thêm nguồn cho
từng nền tảng, cùng ba lớp: trang chính thức (Meta Transparency Center — thẻ hệ thống AI xếp hạng Reels, Facebook /
Instagram for Creators, TikTok Support, tiêu chuẩn For You; nhiều trang chỉ hiện chữ sau khi chạy JavaScript ->
`render: js` đọc bằng Chromium không giao diện), bài viết ngành (Social Media Today, Buffer, Hootsuite...: nền tảng
đoán theo tiêu đề), video kinh nghiệm (tìm trên YouTube theo từ khoá của từng nền tảng). Mỗi bài học mang `platform`;
điều cần kiểm cũng ghi nền tảng (`CLAIMS[...]["platforms"]`): điều chung của video ngắn (giây đầu, vòng lặp...) được
nguồn của MỌI nền tảng góp phiếu — vì cùng một video đăng mọi nơi; điều riêng (Facebook hạ Trang đăng lại, TikTok chỉ
trả tiền video > 1 phút...) chỉ nguồn của nền tảng đó góp. Lời dặn riêng nền tảng: bài viết Facebook / Instagram
(`post_block`, src/fb_post.py) hoặc báo cáo cho Du (chiến lược — TikTok Du tự đăng).

Model chỉ TRÍCH theo khuôn cố định: mỗi bài học có chủ đề trong danh mục, câu NGUYÊN VĂN làm căn cứ (bài viết: code
tìm lại câu đó trong bài — không thấy thì bài học không được tính), loại bằng chứng (chính thức / số liệu / kinh
nghiệm / ý kiến), và nó ỦNG HỘ / NÓI NGƯỢC điều nào trong danh sách ĐIỀU CẦN KIỂM (`CLAIMS`). Code đếm theo NGUỒN ĐỘC
LẬP (một kênh nói 5 lần vẫn là 1 nguồn), cân theo loại bằng chứng và độ mới, đặt cạnh số đo của chính kênh mình. Chỉ
điều ĐỒNG THUẬN mà số kênh mình không nói ngược mới thành lời dặn — chữ của lời dặn viết sẵn trong CLAIMS (không phải
chữ model): Biên kịch / Sản xuất / Đăng bài đọc, mọi cổng kiểm chứng giữ nguyên. Điều về chiến lược (giờ đăng, nhịp
đăng, video dài...) chỉ vào báo cáo để Du quyết. Bài học không khớp điều nào: lưu kho, hiện trong báo cáo; nhiều nguồn
cùng nói -> gợi ý Du dạy bằng /hoc.

    python -m src.yt_craft --dry-run     # đọc + trích, in ra, không ghi DB, không gửi Telegram
    python -m src.yt_craft --show        # bảng đồng thuận + bài học mới nhất
"""
import argparse
import difflib
import hashlib
import json
import logging
import os
import re
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone

from . import db, lang
from . import telegram_bot as tg
from .analysis import learned as store

log = logging.getLogger("yt_craft")

PLATFORMS = {"youtube": "YouTube", "facebook": "Facebook", "instagram": "Instagram", "tiktok": "TikTok",
             "naver": "Naver Clip"}         # Naver Clip: kênh Hàn tham gia Clip Creator 01/12/2026
ALL = tuple(PLATFORMS)                  # điều chung của video ngắn: nguồn của mọi nền tảng cùng góp
OWNER = {"youtube": "YouTube", "facebook": "Meta (Facebook)", "instagram": "Meta (Instagram)", "tiktok": "TikTok",
         "naver": "Naver"}
# nguồn chung (bài viết ngành, kênh dạy làm mạng xã hội) nói về nền tảng nào: đoán theo tiêu đề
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
# kênh không chạy quảng cáo, không bán hàng, không dùng các mạng xã hội khác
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
# (tên dễ đọc, trọng số) — trang chính thức nặng nhất; "ý kiến" chung chung nhẹ nhất
EVIDENCE = {"chinh_thuc": ("chính thức", 3.0), "so_lieu": ("số liệu / thử nghiệm", 2.0),
            "kinh_nghiem": ("kinh nghiệm", 1.0), "y_kien": ("ý kiến", 0.5)}
VIDEO_TRUST = 0.8       # bài học từ video: không tìm lại được câu nguyên văn trong bản chữ -> cân nhẹ hơn
OLD_MONTHS = 24         # nguồn cũ hơn chừng này: YouTube có thể đã đổi -> cân một nửa
CONSENSUS = 3.0         # tổng trọng số ủng hộ tối thiểu để thành "đồng thuận"
MAX_LESSONS = 8
MAX_CHARS = 30000       # chữ của một bài / một trang đưa model (trang chính sách kiếm tiền dài ~24.000 ký tự)
SEARCH_CEILING = 6000   # hạn mức YouTube CHUNG hai kênh hôm nay đã dùng quá mức này thì hoãn tìm kiếm (100 đơn vị/lần)
STATUS = {"dong_thuan": "đồng thuận", "tranh_cai": "tranh cãi", "nguoc": "nhiều nguồn nói ngược",
          "chua_du": "chưa đủ nguồn"}

# ĐIỀU CẦN KIỂM — giả thuyết về cách làm YouTube mà kênh này dùng được. `stages`: ai đọc lời dặn khi điều đó đồng thuận
# (writer = Biên kịch, producer = Sản xuất, metadata = Đăng bài, strategy = chỉ báo Du). `own`: số đo của kênh mình đặt
# cạnh (own_evidence). `market`: số đo thị trường của agent Kênh đang lên (rising.market_facts). `platforms`: nguồn của
# nền tảng nào được góp phiếu (không ghi = chỉ YouTube; ALL = điều chung của video ngắn). Stage "post" = bài viết ảnh
# Facebook / Instagram (src/fb_post.py). Thêm / sửa một điều ở đây: lượt Chủ nhật sau tự gắn lại MỌI bài học đã có vào
# danh sách mới (claims_signature -> map_lessons), không phải đọc lại nguồn.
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
    # 01/12/2026: số người làm kênh tự kể trên Reddit (đọc qua công cụ đọc URL: "About 1 sub per 100 views", "10k
    # views/20 subs"…) — đặt cạnh số đo của chính kênh (own "subs_rate"), Du quyết có cần đổi hướng không
    "chuyen_doi_sub": {"topic": "nguoi_xem", "shorts": True, "stages": ("strategy",), "own": "subs_rate",
                       "platforms": ALL,
                       "text": "Kênh nhỏ / vừa thường có vài người đăng ký cho mỗi 1.000 lượt xem video ngắn (khoảng"
                               " 1-10); thấp hơn hẳn nghĩa là người xem chưa thấy lý do theo dõi kênh."},
    # 01/12/2026: đề xuất "series định kỳ kéo người đăng ký" — chưa có số đo nào của kênh -> để các nguồn độc lập kiểm
    # trước (kênh Hàn đã có series ở danh sách phát + dòng đầu mô tả; đồng thuận thì mới tính tới nhãn series trên hình)
    "series_dang_ky": {"topic": "nguoi_xem", "shorts": True, "stages": ("strategy",), "platforms": ALL,
                       "text": "Người xem video ngắn bấm theo dõi nhiều hơn khi nhận ra kênh có một loạt (series) nội"
                               " dung lặp lại đều đặn, thay vì các video rời rạc."},
    # ---- riêng Facebook / Instagram / TikTok (01/12/2026)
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
# Tiêu đề / mô tả đáng xem (code lọc trước, model lọc tiếp khi trích bài học)
# Chỉ xét TIÊU ĐỀ (chạy thật 29/11: xét cả mô tả thì "Đăng ký kênh" ở cuối mô tả cho lọt video toán học — tìm "thuật
# toán youtube shorts" ra "7 Cấp Độ Toán Học"; "thuật toán" một mình cũng là chuyện toán nên không dùng làm dấu hiệu).
RELEVANT = re.compile(r"youtube|shorts?\b|algorithm|recommend|retention|\bhooks?\b|thumbnail|\btitles?\b|subscri|"
                      r"\bviews?\b|monetiz|\bypp\b|analytics|\bniche|viral|channel|"
                      r"유튜브|쇼츠|알고리즘|조회수|구독자|수익|채널|떡상|"
                      r"lượt xem|người đăng ký|kiếm tiền|\bkênh\b", re.I)
SKIP = re.compile(r"\breup\b|re-?up|share key|bán content|\bveo ?\d|\bsora\b|\bgrok\b|google flow|faceless ai|"
                  r"tạo (video|phim) (ngắn )?(bằng )?ai|phim ngắn ai|ai video generator|livestream|live stream|"
                  r"먹방|쇼핑 ?쇼츠|camera|microphone|lighting|gear|giveaway|podcast clip", re.I)
NEWS_CHANNEL = re.compile(r"\bnews\b|tin tức|\bvtv|\bvtc\b|thời sự|báo |뉴스|\bmbc\b|\bkbs\b|\bsbs\b|\bytn\b|\bjtbc\b",
                          re.I)     # đài / báo: kể chuyện người làm YouTube, không phải người làm YouTube chia sẻ
SKIP_EXTRA = re.compile(r"facebook|tiktok|instagram", re.I)   # tìm video YOUTUBE: bỏ video dạy nền tảng khác
MISSING = re.compile(r"can.t be found|isn.t available|page not found|không tìm thấy trang", re.I)
URL_RE = re.compile(r"https?://\S+")
YT_ID = re.compile(r"(?:youtu\.be/|[?&]v=|/shorts/|/live/)([\w-]{11})")


def _cfg(cfg: dict) -> dict:
    return {"official_pages": [], "official_channels": [], "practice_channels": [], "practice_feeds": [],
            "practice_queries": [], "watch_per_week": 5, "read_per_week": 4, "search_days": 28,
            "max_age_months": 18, **((cfg or {}).get("yt_craft") or {})}


def platforms_cfg(cfg: dict) -> dict:
    """`yt_craft.platforms`: nguồn học của các nền tảng khác kênh cũng đăng. `enabled` = nền tảng kênh dùng (kênh Việt:
    facebook; kênh Hàn: facebook, instagram, tiktok); trang chính thức chia theo nền tảng; kênh / bài viết dùng chung
    (nền tảng đoán theo tiêu đề, hoặc ghi `platform:`); mỗi nền tảng `watch_per_week` video + `read_per_week` bài."""
    raw = ((cfg or {}).get("yt_craft") or {}).get("platforms") or {}
    out = {"enabled": [], "official_pages": {}, "official_channels": [], "practice_channels": [],
           "practice_feeds": [], "practice_queries": [], "watch_per_week": 2, "read_per_week": 2, "search_days": 28,
           "max_age_months": 12, **raw}
    out["enabled"] = [p for p in out.get("enabled") or [] if p in PLATFORMS and p != "youtube"]
    if raw.get("enabled") is False:
        out["enabled"] = []
    return out


def guess_platform(text: str, default: str = "youtube") -> str:
    """Link / bài Du gửi nói về nền tảng nào (nhắc YouTube thì là YouTube). Link: chỉ xét phần SAU tên miền — bài trên
    blog.naver.com không phải là bài về Naver Clip."""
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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _data() -> dict:
    try:
        d = store.load_learned()
    except Exception as exc:
        log.warning("Học nghề: không đọc được learned.yaml (%s)", exc)
        return {}
    c = d.get("craft") if isinstance(d, dict) else None
    return c if isinstance(c, dict) else {}


def _save(craft: dict) -> None:
    d = store.load_learned()            # file hỏng thì báo lỗi, không ghi đè mất những thứ đã học
    d["craft"] = craft
    store.save_learned(d)


def profile() -> str:
    """Kênh là gì — model chỉ giữ bài học kênh này áp dụng được."""
    return lang.pick(
        vi="kênh YouTube Shorts tiếng Việt giải thích SỐ LIỆU (so sánh các nước, Việt Nam đứng thứ mấy) bằng biểu đồ /"
           " bản đồ động dựng bằng code, giọng đọc AI, mỗi ngày 1 video 30-60 giây, kèm video dài tổng hợp hằng tuần;"
           " kênh còn rất nhỏ, chưa bật kiếm tiền; 98% lượt xem đến từ luồng Shorts. Cùng video đăng thành Reels trên"
           " Trang Facebook, kèm một bài ảnh + chữ mỗi ngày",
        ko="kênh YouTube Shorts tiếng HÀN giải thích SỐ LIỆU (Hàn Quốc so với Nhật Bản / OECD, bản đồ 17 tỉnh) bằng biểu"
           " đồ / bản đồ động dựng bằng code, giọng đọc AI, mỗi ngày 2 video 30-60 giây, kèm video dài hằng tuần; kênh"
           " còn rất nhỏ, chưa bật kiếm tiền; 97% lượt xem đến từ luồng Shorts. Cùng video đăng thành Reels trên"
           " Facebook + Instagram (kèm bài ảnh 4:5 mỗi ngày) và lên TikTok (chủ kênh tự đăng từ bản nháp)")


# ------------------------------------------------------------------ đọc nguồn
def _get(url: str) -> bytes:
    import requests
    r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0 (compatible; video-agents/1.0)",
                                               "Accept-Language": "en-US,en;q=0.8"})
    r.raise_for_status()
    return r.content


def _browser() -> str:
    import shutil
    for cand in (os.getenv("CHROME_BIN"), "/snap/bin/chromium", "chromium", "chromium-browser", "google-chrome"):
        path = cand and (shutil.which(cand) or (cand if os.path.isfile(cand) else None))
        if path:
            return path
    raise RuntimeError("máy không có Chromium để đọc trang chạy JavaScript")


def _render(url: str) -> bytes:
    """Trang chỉ hiện chữ sau khi chạy JavaScript (TikTok Support, Meta Transparency Center, Instagram / Facebook for
    Creators — tải thường chỉ được khung trống, đo 01/12/2026): Chromium không giao diện dựng trang rồi in ra HTML.
    Đo trên VM: 3-8 giây một trang, hai lần đọc liền nhau ra cùng một bản chữ (không báo nhầm "trang đổi").
    Chromium của Remotion (headless_shell) treo với các trang này -> dùng bản Chromium của hệ thống."""
    import subprocess
    out = subprocess.run([_browser(), "--headless", "--no-sandbox", "--disable-gpu", "--virtual-time-budget=10000",
                          "--dump-dom", url], capture_output=True, timeout=180).stdout
    if not out:
        raise RuntimeError("Chromium không trả về trang")
    return out


def _fetch(page: dict, get=None) -> bytes:
    if get:
        return get(page["url"])
    return (_render if page.get("render") == "js" else _get)(page["url"])


def page_text(html: bytes) -> tuple:
    """(tiêu đề, chữ phần bài) của một trang. Trang Trợ giúp YouTube nặng ~1,6 MB (phần lớn là script) — chỉ lấy
    khung bài viết, để mã băm không đổi khi chỉ menu / script đổi (đo 29/11: hai lần tải liền nhau cùng mã băm)."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    title = " ".join((soup.title.get_text(" ") if soup.title else "").split())
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    body = (soup.select_one("div.article-content-container") or soup.select_one("article")
            or soup.select_one("main") or soup.body or soup)
    return title, " ".join(body.get_text(" ").split())


def _feed(url: str, get=None) -> list:
    import feedparser
    return feedparser.parse((get or _get)(url)).entries


def _when(entry) -> str:
    t = entry.get("published_parsed") or entry.get("updated_parsed")
    return datetime(*t[:6], tzinfo=timezone.utc).isoformat(timespec="seconds") if t else ""


def channel_videos(ch: dict, layer: str, get=None) -> list:
    """Video mới của một kênh YouTube qua RSS (không tốn quota): ~15 video gần nhất kèm lượt xem."""
    out = []
    for e in _feed(f"https://www.youtube.com/feeds/videos.xml?channel_id={ch['id']}", get):
        vid = e.get("yt_videoid")
        if not vid:
            continue
        try:
            views = int((e.get("media_statistics") or {}).get("views") or 0)
        except (TypeError, ValueError):
            views = 0
        out.append({"id": f"yt:{vid}", "video_id": vid, "layer": layer, "kind": "video", "source": ch["name"],
                    "title": str(e.get("title") or "").strip(), "link": f"https://www.youtube.com/watch?v={vid}",
                    "published": _when(e), "views": views,
                    "summary": " ".join(str(e.get("summary") or "").split())[:300]})
    return out


def feed_articles(feed: dict, get=None) -> list:
    out = []
    for e in _feed(feed["url"], get):
        link = e.get("link")
        if link:
            out.append({"id": link, "layer": "thuc_chien", "kind": "article", "source": feed["name"],
                        "title": str(e.get("title") or "").strip(), "link": link, "published": _when(e),
                        "summary": " ".join(re.sub(r"<[^>]+>", " ", str(e.get("summary") or "")).split())[:300]})
    return out


def relevant(item: dict) -> bool:
    """Tiêu đề đáng xem. Nguồn của nền tảng khác: phải nói về cách làm (thuật toán, tiếp cận, người theo dõi, kiếm
    tiền...) và không về quảng cáo trả tiền / bán hàng / mạng xã hội kênh không dùng."""
    title = item.get("title", "")
    if (item.get("platform") or "youtube") == "youtube":
        return bool(RELEVANT.search(title)) and not SKIP.search(title)
    return bool(PLATFORM_CRAFT.search(title)) and not SKIP.search(title) and not PLATFORM_SKIP.search(title)


def fresh_enough(item: dict, months: int, now: datetime) -> bool:
    return not item.get("published") or item["published"] >= (now - timedelta(days=30 * months)).isoformat()


def search_practice(c: dict, now: datetime, get_json=None) -> list:
    """Video kinh nghiệm làm YouTube cùng thị trường (tiếng Việt / Hàn), nhiều lượt xem 12 tháng qua. 100 đơn vị
    quota mỗi từ khoá -> chỉ chạy `search_days` ngày một lần, và bỏ qua khi hạn mức chung hôm nay đã dùng nhiều."""
    from .publish import yt_quota
    queries = c.get("practice_queries") or []
    if not queries:
        return []
    if yt_quota.used(now) + 100 * len(queries) > SEARCH_CEILING:
        log.info("Học nghề: hạn mức YouTube hôm nay đã dùng nhiều — để tuần sau mới tìm video kinh nghiệm")
        return []
    import requests
    get_json = get_json or (lambda **p: requests.get("https://www.googleapis.com/youtube/v3/search",
                                                     params=p, timeout=30).json())
    after = (now - timedelta(days=365)).isoformat(timespec="seconds").replace("+00:00", "Z")
    out = []
    for q in queries:
        plat = q.get("platform") or "youtube"
        yt_quota.spend("search", now=now)
        # xếp theo ĐỘ LIÊN QUAN, không theo lượt xem (29/11: xếp theo lượt xem ra phóng sự "Làng Youtube triệu đô" của
        # VTC News và video kiếm tiền Facebook — nhiều lượt xem nhưng không dạy gì về cách làm)
        params = {"q": q["q"], "part": "snippet", "type": "video", "order": "relevance", "publishedAfter": after,
                  "maxResults": 15, "relevanceLanguage": q.get("lang", "vi"), "videoDuration": "medium",
                  "key": os.getenv("YOUTUBE_API_KEY")}
        if q.get("region"):
            params["regionCode"] = q["region"]
        try:
            res = get_json(**params)
        except Exception as exc:
            log.warning("Học nghề: tìm '%s' lỗi: %s", q["q"], scrub(exc))
            continue
        for rank, it in enumerate(res.get("items") or []):
            vid = (it.get("id") or {}).get("videoId")
            sn = it.get("snippet") or {}
            title = _unescape(sn.get("title", ""))
            if plat == "youtube" and SKIP_EXTRA.search(title) and not re.search(r"youtube|유튜브|shorts|쇼츠", title,
                                                                                 re.I):
                continue
            if vid and not NEWS_CHANNEL.search(_unescape(sn.get("channelTitle", ""))):
                out.append({"id": f"yt:{vid}", "video_id": vid, "layer": "thuc_chien", "kind": "video",
                            "source": _unescape(sn.get("channelTitle", "?")), "title": _unescape(sn.get("title", "")),
                            "link": f"https://www.youtube.com/watch?v={vid}", "published": sn.get("publishedAt", ""),
                            "views": 1000 - rank, "local": q.get("lang", "vi") != "en",   # thứ tự kết quả tìm kiếm
                            "platform": plat, "summary": _unescape(sn.get("description", ""))[:300]})
    return out



# ------------------------------------------------------------------ kinh nghiệm thực chiến trên WEB (01/12/2026)
# Du: "tận dụng hệ sinh thái Google AI Pro, lấy kinh nghiệm thực tiễn cho agents". Nơi người làm kênh kể số liệu THẬT
# của chính họ (Reddit, blog Naver, diễn đàn, bản tin) trước nay không với tới: Reddit chặn IP của VM (403 "Blocked",
# đo lại 01/12), API tìm kiếm Naver cần tài khoản Naver Cloud. Cách làm (thử thật 01/12):
#   1. TÌM: Gemini + công cụ Google Search (chỉ key TRẢ PHÍ — tín dụng AI Pro; model Gemini 3 được 5.000 lượt tìm/tháng
#      miễn phí, sau đó $14/1.000) -> các trang nguồn (groundingChunks, link chuyển hướng -> giải ra địa chỉ thật).
#      Thử 3 câu hỏi: 18 nguồn, 7 là thảo luận Reddit r/NewTubers / r/PartneredYoutube.
#   2. ĐỌC: tải thường được thì như mọi bài viết (code tìm lại câu nguyên văn); bị chặn (Reddit) -> công cụ ĐỌC URL của
#      Gemini (Google tải trang giùm, chạy cả bằng khoá MIỄN PHÍ): ra đúng số người làm kênh tự kể ("About 1 sub per 100
#      views", "10k views/20 subs") nhưng code không có bản chữ để soát -> tính như video (verified None, ×0,8).
# Trang bán công cụ / marketing hay chép nhau ("listicle") -> lớp "web", trọng số ×WEB_TRUST; cộng đồng / blog cá nhân
# -> lớp "cong_dong" (bình thường). Mỗi chủ đề Reddit / mỗi blog là MỘT nguồn (tác giả khác nhau), không gộp theo tên miền.
WEB_COMMUNITY = re.compile(r"(^|\.)(reddit\.com|quora\.com|blog\.naver\.com|cafe\.naver\.com|in\.naver\.com|tistory\.com|"
                           r"brunch\.co\.kr|velog\.io|medium\.com|substack\.com|maily\.so|threads\.(net|com)|clien\.net|"
                           r"ppomppu\.co\.kr|dcinside\.com|spiderum\.com|tinhte\.vn|voz\.vn|viblo\.asia|"
                           r"indiehackers\.com|news\.ycombinator\.com|beehiiv\.com)$", re.I)
WEB_SKIP = re.compile(r"smm|boost|followers|buy.?(views|subs|likes)|panel|sub4sub|viewbot|"
                      r"(^|\.)(google\.com|gstatic\.com|googleusercontent\.com|vertexaisearch\.cloud\.google\.com)$", re.I)
WEB_TRUST = 0.5
WEB_PROMPT = """{q}

Dựa trên kết quả tìm kiếm Google. Ưu tiên người làm kênh / tài khoản THẬT kể số liệu của chính họ (Reddit, diễn đàn, blog
cá nhân, bản tin, video chia sẻ kinh nghiệm) trong 12 tháng gần đây; bỏ qua trang bán dịch vụ tăng lượt xem / người theo
dõi. Tóm tắt rất ngắn từng nguồn."""


def clean_url(url: str) -> str:
    """Bỏ phần đuôi không đổi nội dung (utm_…, ?tl= bản dịch của Reddit, #…) để một trang chỉ là MỘT nguồn."""
    from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
    u = urlparse(str(url or "").strip())
    if not u.scheme.startswith("http"):
        return ""
    host = u.netloc.lower()
    query = "" if host.endswith("reddit.com") else urlencode(
        [(k, v) for k, v in parse_qsl(u.query) if not k.lower().startswith(("utm_", "tl", "fbclid", "gclid"))])
    return urlunparse((u.scheme, u.netloc, u.path, "", query, ""))


def source_of(url: str) -> str:
    """Tên NGUỒN để đếm "nguồn độc lập": mỗi chủ đề Reddit, mỗi blog cá nhân (Naver / Medium / Brunch…) là một người."""
    from urllib.parse import parse_qs, urlparse
    u = urlparse(url)
    host = re.sub(r"^(www|m|old)\.", "", u.netloc.lower())
    parts = [p for p in u.path.split("/") if p]
    if host.endswith("reddit.com") and len(parts) >= 4 and parts[0] == "r" and parts[2] == "comments":
        return f"Reddit r/{parts[1]} #{parts[3]}"
    if host == "blog.naver.com":
        blog = (parse_qs(u.query).get("blogId") or [parts[0] if parts else ""])[0]
        return f"blog.naver.com/{blog}" if blog else host
    if host in ("medium.com", "brunch.co.kr", "velog.io") and parts and parts[0].startswith("@"):
        return f"{host}/{parts[0]}"
    return host


def _resolve(uri: str) -> str:
    """Link chuyển hướng của Google Search (vertexaisearch…/grounding-api-redirect/…) -> địa chỉ thật."""
    import requests
    try:
        r = requests.get(uri, allow_redirects=False, timeout=20)
        return r.headers.get("Location") or uri
    except requests.RequestException:
        return uri


def _yt_author(url: str, get=None) -> str:
    """Tên kênh của một video YouTube qua oEmbed (không cần khoá, không tốn quota)."""
    try:
        return json.loads((get or _get)(f"https://www.youtube.com/oembed?format=json&url={url}")).get("author_name", "")
    except Exception:
        return ""


def web_item(url: str, q: dict, title: str = "", get=None):
    """Một trang tìm được -> mục nguồn (video YouTube: Gemini xem như video kinh nghiệm), hoặc None (trang bỏ qua)."""
    from urllib.parse import urlparse
    host = urlparse(url).netloc.lower()
    if not url or WEB_SKIP.search(host):
        return None
    if host.endswith("reddit.com") and "/comments/" not in url:
        return None      # trang danh sách (r/NewTubers/best/) trộn bài nhiều người — chỉ nhận từng chủ đề (chạy thật 01/12)
    plat = q.get("platform") or "youtube"
    m = YT_ID.search(url)
    if m and "youtu" in host:
        vid = m.group(1)
        return {"id": f"yt:{vid}", "video_id": vid, "layer": "thuc_chien", "kind": "video", "web": True,
                "source": _yt_author(f"https://www.youtube.com/watch?v={vid}", get) or f"YouTube {vid}",
                "title": title or vid, "link": f"https://www.youtube.com/watch?v={vid}", "published": "",
                "views": 2, "platform": plat, "local": q.get("lang", "en") != "en"}
    community = bool(WEB_COMMUNITY.search(re.sub(r"^(www|m|old)\.", "", host)))
    return {"id": url, "layer": "cong_dong" if community else "web", "kind": "article", "web": True,
            "source": source_of(url), "title": title or host, "link": url, "published": "",
            "views": 2 if community else 1, "platform": plat}


def web_discover(q: dict, post=None, resolve=None, get=None) -> list:
    """Một câu hỏi tìm kiếm (`web_queries`): Gemini + Google Search bằng KEY TRẢ PHÍ (src/gemini_paid.py: trần lượt /
    ngày / tháng, hết tiền thì thôi) -> các mục nguồn. Không có key / chạm trần -> []."""
    from . import gemini_paid
    if not gemini_paid.available():
        log.info("Học nghề: chưa có / hết lượt key Gemini trả phí — bỏ qua tìm trên web")
        return []
    body = {"contents": [{"parts": [{"text": WEB_PROMPT.format(q=q["q"])}]}], "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.2}}
    data, err = _gemini_call(body, post, timeout=120, key=gemini_paid.key())
    if data is None:
        if gemini_paid.is_depleted(err):
            gemini_paid.mark_depleted()
        return []
    gemini_paid.record("search")
    meta = ((data.get("candidates") or [{}])[0]).get("groundingMetadata") or {}
    out = []
    for ch in meta.get("groundingChunks") or []:
        web = ch.get("web") or {}
        real = clean_url((resolve or _resolve)(web.get("uri", "")))
        item = web_item(real, q, "", get) if real else None
        if item and item["id"] not in {o["id"] for o in out}:
            out.append(item)
    log.info("Học nghề: tìm trên web “%s…” -> %d nguồn", q["q"][:40], len(out))
    return out


def gather_web(con, c: dict, data: dict, now: datetime, post=None, resolve=None, get=None) -> tuple:
    """(mục cần đọc / xem tuần này, số nguồn mới tìm được). Tìm lại mỗi `web_search_days` ngày; nguồn chưa đọc để dành
    tuần sau. Cộng đồng / blog cá nhân trước, mỗi nguồn một mục trước."""
    queries = c.get("web_queries") or []
    found = []
    if queries and due(data.get("web_searched_at"), int(c.get("web_search_days", 7)), now):
        for q in queries:
            found += web_discover(q, post, resolve, get)
        if found:
            old = [x for x in data.get("web_queue") or [] if x["id"] not in {f["id"] for f in found}]
            data["web_queue"] = (found + old)[:60]
            data["web_searched_at"] = now.isoformat(timespec="seconds")
    pool = list({it["id"]: dict(it) for it in data.get("web_queue") or []}.values())
    seen = _seen(con, [it["id"] for it in pool])
    pool = [it for it in pool if it["id"] not in seen]
    arts = pick_items([it for it in pool if it["kind"] != "video"], int(c.get("web_read_per_week", 6)))
    vids = pick_items([it for it in pool if it["kind"] == "video"], int(c.get("web_watch_per_week", 2)))
    return arts + vids, len(found)


def extract_url_context(item: dict, post=None):
    """Đọc một trang VM không tải được (Reddit chặn IP) bằng công cụ đọc URL của Gemini — Google tải trang giùm. Không có
    bản chữ để soát câu nguyên văn -> verified None (tính như video). Google không đọc được trang -> None."""
    from .utils import extract_json
    text = (lesson_prompt(f"{item['source']}: {item.get('title') or item['link']}", False,
                          item.get("platform") or "youtube")
            + f"\n\nNGUỒN: trang {item['link']} — đọc bằng công cụ đọc URL; \"quote\" chép NGUYÊN VĂN câu trên trang,"
            ' còn "claim" BẮT BUỘC dịch sang TIẾNG VIỆT (không để chữ Hàn / tiếng Anh nguyên câu).')
    body = {"contents": [{"parts": [{"text": text}]}], "tools": [{"url_context": {}}],
            "generationConfig": {"temperature": 0.2}}

    def parse(data):
        cand = (data.get("candidates") or [{}])[0]
        meta = (cand.get("urlContextMetadata") or {}).get("urlMetadata") or []
        if not any(m.get("urlRetrievalStatus") == "URL_RETRIEVAL_STATUS_SUCCESS" for m in meta):
            return None
        return extract_json(_texts(data))
    raw = _gemini_call(body, post, timeout=180, parse=parse)[0]
    return None if raw is None else clean_lessons(raw, item)


# ------------------------------------------------------------------ báo cáo Deep Research (app Gemini, gói AI Pro)
# Deep Research trong app Gemini có sẵn trong gói AI Pro (không tốn tiền API). Du chạy, xuất sang Google Docs, bật chia
# sẻ "Bất kỳ ai có đường liên kết", gửi /hocnghe them <link>. Báo cáo là bản TỔNG HỢP của một AI — tự nó không tính là
# một nguồn (sẽ đếm trùng các nguồn nó trích); agent lấy các NGUỒN ĐƯỢC TRÍCH trong báo cáo rồi đọc từng nguồn gốc.
DOCS_ID = re.compile(r"docs\.google\.com/document/d/([\w-]{20,})")
GEMINI_SHARE = re.compile(r"(gemini\.google\.com/share/|g\.co/gemini/share/)[\w-]+")
MAX_REPORT_LINKS = 12


def is_report(link: str) -> bool:
    return bool(DOCS_ID.search(str(link or "")) or GEMINI_SHARE.search(str(link or "")))


def report_links(link: str, get=None, render=None) -> list:
    """Các nguồn được trích trong một báo cáo Deep Research (Google Docs đã chia sẻ, hoặc link chia sẻ của Gemini)."""
    from urllib.parse import urlparse
    m = DOCS_ID.search(link)
    if m:
        text = (get or _get)(f"https://docs.google.com/document/d/{m.group(1)}/export?format=txt").decode("utf-8",
                                                                                                         "replace")
        urls = URL_RE.findall(text)
    else:
        from bs4 import BeautifulSoup
        html = (render or _render)(link)
        soup = BeautifulSoup(html, "html.parser")
        urls = [a["href"] for a in soup.find_all("a", href=True)] + URL_RE.findall(soup.get_text(" "))
    out = []
    for u in urls:
        u = clean_url(u.rstrip(").,;]>\"'"))
        host = urlparse(u).netloc.lower()
        if not u or WEB_SKIP.search(host) or host.endswith(("docs.google.com", "gemini.google.com", "g.co")):
            continue
        if u not in out:
            out.append(u)
    return out[:MAX_REPORT_LINKS]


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


def _unescape(s: str) -> str:
    import html
    return html.unescape(str(s or "")).strip()


def link_item(link: str) -> dict:
    """Link Du gửi (/hocnghe them …): video YouTube hoặc bài viết."""
    m = YT_ID.search(link)
    if m:
        vid = m.group(1)
        return {"id": f"yt:{vid}", "video_id": vid, "layer": "thuc_chien", "kind": "video", "source": "Du gửi",
                "title": link, "link": f"https://www.youtube.com/watch?v={vid}", "published": "", "views": 0,
                "from_du": True, "platform": "youtube"}
    # bài viết: nền tảng đoán theo địa chỉ (đọc xong thì đoán lại theo tiêu đề — read_item)
    return {"id": link, "layer": "thuc_chien", "kind": "article", "source": "Du gửi", "title": link, "link": link,
            "published": "", "from_du": True, "platform": guess_platform(link)}


# ------------------------------------------------------------------ trích bài học
def _claims_listing(platform: str = None) -> str:
    """Danh sách điều cần kiểm đưa model gắn — chỉ những điều nguồn của `platform` được góp phiếu."""
    return "\n".join(f"{k}: {c['text']}" for k, c in CLAIMS.items()
                     if platform is None or platform in claim_platforms(c))


def lesson_prompt(what: str, official: bool = False, platform: str = "youtube") -> str:
    """Lời dặn TRÍCH bài học. Không đưa danh sách điều cần kiểm vào đây (chạy thật 29/11: model vừa trích vừa gắn mã thì
    gần như không gắn, còn chép nguyên câu của danh sách làm "bài học") — việc gắn là một lượt riêng (map_lessons)."""
    name = PLATFORMS.get(platform, "YouTube")
    short = "Shorts" if platform == "youtube" else "Reels / video ngắn"
    task = (f"Đây là nguồn CHÍNH THỨC của {OWNER.get(platform, name)}. Rút TỐI ĐA {MAX_LESSONS} điều nguồn nói về cách"
            f" {name} VẬN HÀNH hoặc QUY ĐỊNH mà kênh trên cần biết: phân phối / đề xuất video, cách đếm lượt xem,"
            f" {short}, chỉ số đo, điều kiện và chính sách kiếm tiền, chính sách nội dung, AI — kể cả thay đổi gần đây."
            " Bỏ qua: hướng dẫn bấm nút trong ứng dụng, tính năng livestream / mua sắm / trò chơi."
            if official else
            f"Nguồn nói về cách làm {name}. Rút TỐI ĐA {MAX_LESSONS} điều nguồn KHẲNG ĐỊNH hoặc KHUYÊN về cách làm video"
            f" và phát triển kênh{'' if platform == 'youtube' else f' / tài khoản trên {name}'} mà kênh trên ÁP DỤNG"
            " ĐƯỢC. Bỏ qua: máy quay, đèn, micro, phần mềm dựng, năng suất cá"
            " nhân, livestream, nhà tài trợ, bán khoá học / công cụ, đăng lại (reup) video người khác, mẹo lách luật"
            + ("." if platform == "youtube" else ", quảng cáo trả tiền, bán hàng, mạng xã hội khác."))
    return f"""Bạn học nghề làm {name} cho kênh sau: {profile()}.

Nguồn: {what}. {task}

Mỗi điều là một object:
- "topic": một mã trong {", ".join(TOPICS)}
- "claim": 1 câu TIẾNG VIỆT nói ĐÚNG điều nguồn nói — không thêm ý của bạn, không gán ví dụ / ngách của kênh trên vào
- "quote": câu NGUYÊN VĂN ngắn (5-25 từ) trong nguồn làm căn cứ, giữ ngôn ngữ gốc
- "evidence": "so_lieu" nếu nguồn đưa số liệu / kết quả thử nghiệm cụ thể; "kinh_nghiem" nếu người nói kể việc chính
  họ đã làm và kết quả; "y_kien" nếu chỉ là lời khuyên chung
- "shorts": false nếu điều này CHỈ nói về video dài; còn lại true

Trả JSON: {{"lessons": [...]}} — không có gì dùng được thì {{"lessons": []}}.
Nhắc lại: "claim" LUÔN viết bằng tiếng Việt kể cả khi nguồn là tiếng Anh / Hàn (01/12/2026: bài tiếng Anh dài làm
model viết "claim" bằng tiếng Anh); chỉ "quote" giữ ngôn ngữ gốc."""


MAP_BATCH = 40


def _codes(value, exclude=()) -> list:
    """Mã điều cần kiểm trong một trường model trả về. Chỉ nhận danh sách (hoặc một chuỗi mã), bỏ mã bịa / trùng.
    Lượt Chủ nhật 29/11/2026 (kênh Việt) sập vì model trả "supports": true — lặp trên giá trị đúng/sai là lỗi."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    return list(dict.fromkeys(x for x in value if isinstance(x, str) and x in CLAIMS and x not in exclude))


def map_prompt(listing: str, platform: str = "youtube") -> str:
    return f"""Kênh: {profile()}.
Dưới đây là các bài học về cách làm {PLATFORMS.get(platform, "YouTube")} (đánh số) và DANH SÁCH ĐIỀU CẦN KIỂM (có mã).
Với TỪNG bài học:
- "supports" / "contradicts": mã các điều trong danh sách mà bài học ỦNG HỘ RÕ RÀNG / NÓI NGƯỢC RÕ RÀNG. Bài học chỉ
  cùng chủ đề mà không khẳng định cùng ý (hoặc ý ngược lại) thì để trống. Đa số bài học không khớp điều nào — đừng cố gắn.
- "useful": true nếu bài học giúp KÊNH TRÊN làm video / phát triển kênh / hiểu luật YouTube tốt hơn; false nếu nói về
  chuyện khác (vé sự kiện, nền tảng khác, kênh vlog đời sống, tính năng không dùng tới...).

DANH SÁCH ĐIỀU CẦN KIỂM:
{_claims_listing(platform)}

BÀI HỌC:
{listing}

Trả JSON: {{"map": [{{"i": 1, "supports": ["<mã>"], "contradicts": [], "useful": true}}, ...]}}"""


def claims_signature() -> str:
    """Dấu vân tay của danh sách điều cần kiểm: đổi (thêm / sửa điều) -> mọi bài học cũ được gắn lại."""
    return hashlib.sha1(json.dumps({k: c["text"] for k, c in CLAIMS.items()}, sort_keys=True,
                                   ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def map_lessons(con, post=None) -> int:
    """Lượt riêng: gắn mỗi bài học CHƯA gắn vào các điều nó ủng hộ / nói ngược (model phân loại, code chỉ nhận mã có
    thật, một mã không vừa ủng hộ vừa nói ngược). Trả số bài học đã gắn; Gemini lỗi thì dừng, lần sau gắn tiếp."""
    rows = con.execute("SELECT id, claim, quote, COALESCE(platform, 'youtube') AS platform FROM craft_lessons"
                       " WHERE COALESCE(mapped, 0) = 0 ORDER BY id LIMIT 400").fetchall()
    # mỗi mẻ chỉ một nền tảng: model chỉ thấy các điều nguồn nền tảng đó được góp phiếu (code soát lại bên dưới)
    batches = []
    for plat in dict.fromkeys(r["platform"] for r in rows):
        same = [r for r in rows if r["platform"] == plat]
        batches += [(plat, same[i:i + MAP_BATCH]) for i in range(0, len(same), MAP_BATCH)]
    done = 0
    for plat, batch in batches:
        allowed = {k for k, c in CLAIMS.items() if plat in claim_platforms(c)}
        listing = "\n".join(f"{k + 1}. {r['claim']}" + (f" (nguyên văn: “{r['quote'][:160]}”)" if r["quote"] else "")
                            for k, r in enumerate(batch))
        raw = gemini([{"text": map_prompt(listing, plat)}], post=post)
        if raw is None:
            break
        entries = raw.get("map", next((v for v in raw.values() if isinstance(v, list)), [])) \
            if isinstance(raw, dict) else raw
        got = {}
        for d in entries if isinstance(entries, list) else []:
            try:
                k = int(d.get("i")) - 1
            except (AttributeError, TypeError, ValueError):
                continue
            if 0 <= k < len(batch):
                sup = [x for x in _codes(d.get("supports")) if x in allowed]
                ag = [x for x in _codes(d.get("contradicts"), sup) if x in allowed]
                got[k] = (sup, ag, 0 if d.get("useful") is False else 1)
        for k, r in enumerate(batch):
            sup, ag, useful = got.get(k, ([], [], 1))
            con.execute("UPDATE craft_lessons SET supports = ?, contradicts = ?, useful = ?, mapped = 1 WHERE id = ?",
                        (json.dumps(sup), json.dumps(ag), useful, r["id"]))
        con.commit()
        done += len(batch)
    return done


def _gemini_call(body: dict, post=None, timeout: int = 300, key: str = None, parse=None):
    """Một yêu cầu generateContent -> (kết quả, lỗi). `parse(json phản hồi)` đọc kết quả; đọc lỗi (sai khuôn) hay mạng lỗi
    thì thử lại một lần. Quá tải (503) hay gặp vào tối Chủ nhật giờ Hàn (29/11: 3-4 lần mỗi lượt) -> chờ 20 rồi 60
    giây; hết hạn mức (429) thì thôi ngay, chờ cũng vô ích."""
    import requests
    post = post or requests.post
    model = os.getenv("MODEL", "gemini/gemini-3.5-flash-lite").split("/")[-1]
    err = ""
    for attempt, wait in enumerate((20, 60, None)):
        try:
            r = post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                     params={"key": key or os.getenv("GEMINI_API_KEY")}, json=body, timeout=timeout)
            if getattr(r, "status_code", 200) in (500, 503) and wait:
                log.info("Học nghề: Gemini quá tải (%s) — chờ %s giây", r.status_code, wait)
                time.sleep(wait)
                continue
            r.raise_for_status()
            data = r.json()
            return (parse(data) if parse else data), ""
        except Exception as exc:
            err = scrub(exc)
            log.info("Học nghề: Gemini lỗi (%s)", err)
            if attempt == 0 and "429" not in str(exc) and "402" not in str(exc):   # sai khuôn / mạng: thử lại 1 lần
                continue
            return None, err
    return None, err


def _texts(data: dict) -> str:
    return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])


def gemini(parts: list, video: bool = False, post=None, timeout: int = 300, tools: list = None):
    """Một lượt gọi Gemini API, trả JSON đã đọc (hoặc None). Video: độ phân giải thấp, 1 khung / 10 giây, tối đa 25
    phút đầu — người dạy làm YouTube chủ yếu NÓI, tiếng là phần chính (đo 29/11: video 11 phút ~21.600 token, 11 giây).
    `tools` (vd đọc URL): không ép khuôn JSON (công cụ không đi cùng responseMimeType) -> móc JSON ra khỏi chữ."""
    from .utils import extract_json
    conf = {"temperature": 0.2}
    if not tools:
        conf["responseMimeType"] = "application/json"
    if video:
        conf["mediaResolution"] = "MEDIA_RESOLUTION_LOW"
    body = {"contents": [{"parts": parts}], "generationConfig": conf}
    if tools:
        body["tools"] = tools
    return _gemini_call(body, post, timeout,
                        parse=lambda d: extract_json(_texts(d)) if tools else json.loads(_texts(d)))[0]


def scrub(exc) -> str:
    """Lời báo lỗi HTTP chứa cả địa chỉ gọi, trong đó có khoá API (?key=…) — che đi trước khi ghi log (29/11/2026: log
    lượt chạy thử trên VM in ra phần đầu khoá Gemini)."""
    return re.sub(r"key=[^&\s)]+", "key=***", str(exc))[:200]


def _norm(s: str) -> list:
    s = str(s or "").lower().replace("’", "'").replace("‘", "'")
    return re.sub(r"[^\w']+", " ", s).split()


def quote_found(quote: str, text: str) -> bool:
    """Câu "nguyên văn" model đưa có thật trong bài không (≥ 80% số từ của câu nằm liền nhau trong bài). Câu quá ngắn
    (< 5 từ) tìm thấy ở đâu cũng được -> không tính là căn cứ."""
    q, t = _norm(quote), _norm(text)
    if len(q) < 5 or not t:
        return False
    if " ".join(q) in " ".join(t):
        return True
    m = difflib.SequenceMatcher(None, q, t, autojunk=False).find_longest_match(0, len(q), 0, len(t))
    return m.size >= 0.8 * len(q)


_HANGUL = re.compile(r"[\uac00-\ud7a3]")


def _mostly_hangul(s: str) -> bool:
    """Ca thật 01/12/2026: blog tiếng Hàn dài (maily.so, gpters.org) làm model viết cả câu 'claim' bằng tiếng Hàn."""
    letters = [ch for ch in str(s or "") if ch.isalpha()]
    return len(letters) >= 6 and len(_HANGUL.findall(str(s or ""))) / len(letters) >= 0.25


def clean_lessons(raw, item: dict, text: str = None) -> list:
    """Ép khuôn bài học model trả về. `text` = bản chữ của nguồn (bài viết, trang) để kiểm câu nguyên văn; video
    không có bản chữ -> verified None (được tính, cân nhẹ hơn)."""
    if isinstance(raw, dict):
        raw = raw.get("lessons", next((v for v in raw.values() if isinstance(v, list)), []))
    out = []
    for d in raw if isinstance(raw, list) else []:
        if not isinstance(d, dict) or d.get("topic") not in TOPICS:
            continue
        claim = " ".join(str(d.get("claim") or "").split())[:300]
        quote = " ".join(str(d.get("quote") or "").split())[:300]
        if len(claim) < 15 or _mostly_hangul(claim):
            continue
        evidence = ("chinh_thuc" if item["layer"] == "chinh_thuc" else
                    d.get("evidence") if d.get("evidence") in ("so_lieu", "kinh_nghiem", "y_kien") else "y_kien")
        sup = _codes(d.get("supports"))
        out.append({"topic": d["topic"], "claim": claim, "quote": quote, "evidence": evidence,
                    "shorts": d.get("shorts") is not False, "supports": sup,
                    "contradicts": _codes(d.get("contradicts"), sup),
                    "verified": None if text is None else quote_found(quote, text)})
    return out[:MAX_LESSONS]


def extract_text(item: dict, text: str, post=None):
    """Bài học từ một bài viết / trang. None = gọi model lỗi (để tuần sau đọc lại)."""
    official = item["layer"] == "chinh_thuc"
    tail = ('\n\nNHẮC CUỐI: trường "claim" BẮT BUỘC viết bằng TIẾNG VIỆT (dịch sang tiếng Việt nếu nguồn là tiếng'
            ' Hàn / tiếng Anh); chỉ trường "quote" giữ nguyên văn ngôn ngữ gốc.')
    raw = gemini([{"text": lesson_prompt(f"{item['source']}: {item['title']}", official,
                                         item.get("platform") or "youtube") + "\n\nNGUỒN:\n" + text[:MAX_CHARS] + tail}],
                 post=post)
    return None if raw is None else clean_lessons(raw, item, text)


def extract_video(item: dict, post=None):
    """Bài học từ một video YouTube công khai (Gemini xem video — tính năng chính thức của Gemini API)."""
    raw = gemini([{"file_data": {"file_uri": item["link"]}, "video_metadata": {"fps": 0.1, "end_offset": "1500s"}},
                  {"text": lesson_prompt(f"video YouTube của {item['source']}: {item['title']}",
                                         item["layer"] == "chinh_thuc", item.get("platform") or "youtube")}],
                 video=True, post=post)
    return None if raw is None else clean_lessons(raw, item)


# ------------------------------------------------------------------ trang chính thức: phát hiện thay đổi
def _sentences(text: str) -> list:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text or "") if len(s.split()) >= 4]


def diff_sentences(old: str, new: str) -> tuple:
    """(câu mới thêm, câu bị bỏ) giữa hai bản chữ của một trang. So câu đã bỏ dấu câu / khoảng trắng / chữ hoa: đổi
    "2027." thành "2027 ." không phải là trang đổi nội dung."""
    a, b = _sentences(old), _sentences(new)
    na, nb = {" ".join(_norm(s)) for s in a}, {" ".join(_norm(s)) for s in b}
    return ([s for s in b if " ".join(_norm(s)) not in na], [s for s in a if " ".join(_norm(s)) not in nb])


def due(last: str, days: int, now: datetime) -> bool:
    """Đã tới hạn làm lại chưa. Chừa 12 giờ: lượt Chủ nhật chạy lệch nhau vài phút, so đúng `days` ngày thì việc
    "28 ngày một lần" thành 35 ngày."""
    return str(last or "") <= (now - timedelta(days=days) + timedelta(hours=12)).isoformat()


def summarize_change(name: str, added: list, removed: list, post=None, platform: str = "youtube") -> dict:
    listing = ("CÂU MỚI THÊM:\n" + "\n".join(f"+ {s}" for s in added[:40])
               + "\n\nCÂU BỊ BỎ:\n" + "\n".join(f"- {s}" for s in removed[:40]))
    raw = gemini([{"text": f"""Trang chính thức "{name}" của {OWNER.get(platform, "YouTube")} vừa thay đổi. Kênh: {profile()}.
Chỉ dựa trên các câu dưới đây, cho biết:
- "summary": 1-3 câu TIẾNG VIỆT nói đúng điều đã đổi (không suy diễn)
- "impact": "cao" nếu đổi điều kiện / chính sách kiếm tiền, chính sách nội dung, AI, cách tính lượt xem hoặc phân phối
  video ngắn; "vua" nếu nên biết; "thap" nếu chỉ sửa chữ
- "action": việc kênh nên làm (ngắn), không có thì ""

{listing}

Trả JSON {{"summary": "...", "impact": "cao|vua|thap", "action": "..."}}"""}], post=post)
    if not isinstance(raw, dict) or not str(raw.get("summary") or "").strip():
        return {"summary": f"{len(added)} câu mới, {len(removed)} câu bị bỏ (chưa tóm tắt được)", "impact": "vua",
                "action": ""}
    return {"summary": str(raw["summary"]).strip()[:500],
            "impact": raw.get("impact") if raw.get("impact") in ("cao", "vua", "thap") else "vua",
            "action": str(raw.get("action") or "").strip()[:200]}


def _store_source(con, item: dict, status: str, content: str = None, changed: bool = False) -> None:
    now = _now()
    h = hashlib.sha1(content.encode("utf-8")).hexdigest() if content is not None else None
    con.execute("INSERT INTO craft_sources (id, layer, kind, source, title, link, published, content_hash, content,"
                " status, read_at, changed_at, platform) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE"
                " SET title=excluded.title, status=excluded.status, read_at=excluded.read_at,"
                " content_hash=COALESCE(excluded.content_hash, content_hash), content=COALESCE(excluded.content, content),"
                " changed_at=CASE WHEN ? THEN excluded.read_at ELSE changed_at END",
                (item["id"], item["layer"], item["kind"], item["source"], item.get("title", ""), item.get("link", ""),
                 item.get("published", ""), h, content, status, now, None, item.get("platform") or "youtube",
                 int(changed)))


def _store_lessons(con, item: dict, lessons: list, replace: bool = False) -> None:
    if replace:
        con.execute("DELETE FROM craft_lessons WHERE source_id = ?", (item["id"],))
    for les in lessons:
        con.execute("INSERT INTO craft_lessons (source_id, layer, source, kind, topic, claim, quote, evidence, shorts,"
                    " verified, supports, contradicts, published, at, platform)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (item["id"], item["layer"], item["source"], item["kind"], les["topic"], les["claim"], les["quote"],
                     les["evidence"], int(les["shorts"]), None if les["verified"] is None else int(les["verified"]),
                     json.dumps(les["supports"]), json.dumps(les["contradicts"]), item.get("published", ""), _now(),
                     item.get("platform") or "youtube"))


def check_page(con, page: dict, get=None, post=None, dry_run: bool = False) -> dict:
    """Một trang chính thức: lần đầu -> trích bài học; giống lần trước -> thôi; khác -> tóm tắt phần đổi + trích lại.
    Trả {"status": new|same|changed|failed|minor, ...}."""
    plat = page.get("platform") or "youtube"
    item = {"id": page["url"], "layer": "chinh_thuc", "kind": "page", "source": page.get("source", "YouTube Help"),
            "title": page["name"], "link": page["url"], "published": "", "platform": plat}
    try:
        title, text = page_text(_fetch(page, get))
    except Exception as exc:
        log.warning("Học nghề: không tải được %s: %s", page["url"], exc)
        return {"status": "failed", "name": page["name"], "why": str(exc)[:100], "platform": plat}
    if len(text) < 300 or MISSING.search(title) or MISSING.search(text[:200]):
        why = ("trang chỉ hiện chữ sau khi chạy JavaScript — thêm render: js" if len(text) < 300 and
               not page.get("render") and not MISSING.search(title) else "trang không còn / đổi địa chỉ")
        return {"status": "failed", "name": page["name"], "why": why, "platform": plat}
    row = con.execute("SELECT content_hash, content FROM craft_sources WHERE id = ?", (item["id"],)).fetchone()
    h = hashlib.sha1(text.encode("utf-8")).hexdigest()
    if row and row["content_hash"] == h:
        if not dry_run:
            _store_source(con, item, "read")
        return {"status": "same", "name": page["name"]}
    out = {"status": "new", "name": page["name"], "url": page["url"], "platform": plat}
    if row:
        added, removed = diff_sentences(row["content"] or "", text)
        if len(" ".join(added + removed)) < 40:          # đổi vặt (dấu câu, ngày cập nhật): nhớ bản mới, không báo
            if not dry_run:
                _store_source(con, item, "read", text)
            return {"status": "minor", "name": page["name"]}
        out.update(status="changed", added=added, removed=removed,
                   **summarize_change(page["name"], added, removed, post, plat))
        from .yt_news import HIGH_IMPACT
        out["urgent"] = out["impact"] == "cao" and bool(HIGH_IMPACT.search(" ".join(added + removed)))
    lessons = extract_text(item, text, post)
    out["lessons"] = lessons or []
    if dry_run:
        return out
    if lessons is None and not row:
        return {"status": "failed", "name": page["name"], "why": "model chưa trích được"}
    _store_source(con, item, "read", text, changed=bool(row))
    if lessons is not None:
        _store_lessons(con, item, lessons, replace=True)       # trang đổi: bài học cũ của trang có thể đã sai
    return out


# ------------------------------------------------------------------ chọn nguồn mỗi tuần
def _seen(con, ids: list) -> set:
    """Nguồn đã xong: đọc được, hoặc lỗi HAI tuần liền (video riêng tư / bị chặn — đừng chiếm suất mãi). Lỗi một lần
    ("retry") thì tuần sau thử lại."""
    if not ids:
        return set()
    marks = ",".join("?" * len(ids))
    return {r[0] for r in con.execute(f"SELECT id FROM craft_sources WHERE id IN ({marks})"
                                      " AND status IN ('read', 'failed')", ids)}


def _mark_failed(con, item: dict) -> None:
    row = con.execute("SELECT status FROM craft_sources WHERE id = ?", (item["id"],)).fetchone()
    _store_source(con, item, "failed" if row and row["status"] == "retry" else "retry")


def pick_items(items: list, n: int) -> list:
    """Tối đa n mục, nhiều lượt xem trước, mỗi nguồn MỘT mục trước rồi mới tới mục thứ hai — để bài học đến từ nhiều
    nguồn độc lập (đếm đồng thuận theo nguồn). Link Du gửi luôn đứng đầu."""
    ranked = sorted(items, key=lambda it: it.get("published") or "", reverse=True)   # ngang nhau: bài mới trước
    ranked = sorted(ranked, key=lambda it: (not it.get("from_du"), -(it.get("views") or 0)))
    out, used = [], set()
    for rnd in range(3):
        for it in ranked:
            if len(out) >= n:
                return out
            if it in out or (rnd == 0 and it["source"] in used and not it.get("from_du")):
                continue
            out.append(it)
            used.add(it["source"])
    return out


def gather(con, c: dict, data: dict, now: datetime, get=None, search=None) -> tuple:
    """(video cần xem, bài cần đọc) tuần này — chưa đọc, đúng đề tài, đủ mới."""
    videos, articles = [], []
    for ch in c["official_channels"]:
        try:
            videos += [v for v in channel_videos(ch, "chinh_thuc", get) if relevant(v) and fresh_enough(v, 6, now)]
        except Exception as exc:
            log.warning("Học nghề: RSS %s lỗi: %s", ch.get("name"), exc)
    for ch in c["practice_channels"]:
        try:
            videos += [v for v in channel_videos(ch, "thuc_chien", get)
                       if relevant(v) and fresh_enough(v, c["max_age_months"], now)]
        except Exception as exc:
            log.warning("Học nghề: RSS %s lỗi: %s", ch.get("name"), exc)
    for feed in c["practice_feeds"]:
        try:
            articles += [a for a in feed_articles(feed, get) if relevant(a) and fresh_enough(a, 6, now)]
        except Exception as exc:
            log.warning("Học nghề: feed %s lỗi: %s", feed.get("name"), exc)
    if due(data.get("searched_at"), c["search_days"], now):
        found = (search or search_practice)(c, now)
        if found or not c.get("practice_queries"):
            data["search_queue"] = [it for it in found if relevant(it)][:30]
            data["searched_at"] = now.isoformat(timespec="seconds")
    videos += [dict(it) for it in data.get("search_queue") or [] if relevant(it)]     # lọc lại: bộ lọc có thể đã đổi
    videos = [dict(v, platform="youtube") for v in videos]
    articles = [dict(a, platform="youtube") for a in articles]
    for link in data.get("queue") or []:
        (videos if YT_ID.search(link) else articles).append(link_item(link))
    seen = _seen(con, [it["id"] for it in videos + articles])
    videos = list({it["id"]: it for it in videos if it["id"] not in seen}.values())
    articles = list({it["id"]: it for it in articles if it["id"] not in seen}.values())
    return balance(videos, c["watch_per_week"]), pick_items(articles, c["read_per_week"])


def _assign(item: dict, platforms: list):
    """Nguồn chung của nền tảng khác -> nền tảng nó nói tới (None = không thuộc nền tảng nào kênh dùng). Nguồn có ghi
    sẵn nền tảng (kênh chính thức, từ khoá tìm kiếm của một nền tảng) vẫn phải nhắc tên nền tảng trong tiêu đề — trừ
    nguồn chính thức (29/11: tìm "thuật toán…" ra cả video về YouTube lẫn video toán học)."""
    title = item.get("title", "")
    fixed = item.get("platform")
    if fixed:
        ok = fixed in platforms and (item["layer"] == "chinh_thuc" or PLATFORM_WORDS[fixed].search(title))
        return fixed if ok else None
    return next((p for p in platforms if PLATFORM_WORDS[p].search(title)), None)


def gather_platforms(con, pc: dict, data: dict, now: datetime, get=None, search=None) -> dict:
    """{nền tảng: (video cần xem, bài cần đọc)} tuần này cho các nền tảng khác YouTube — mỗi nền tảng một suất riêng
    (`watch_per_week`, `read_per_week`), để bài về Facebook / Instagram / TikTok không chiếm chỗ của YouTube và ngược
    lại. Một nguồn chỉ thuộc MỘT nền tảng (cái đầu tiên khớp)."""
    plats = pc["enabled"]
    if not plats:
        return {}
    pool = []
    for ch in pc["official_channels"]:
        try:
            pool += [dict(v, platform=ch.get("platform")) for v in channel_videos(ch, "chinh_thuc", get)
                     if fresh_enough(v, 6, now)]
        except Exception as exc:
            log.warning("Học nghề: RSS %s lỗi: %s", ch.get("name"), exc)
    for ch in pc["practice_channels"]:
        try:
            pool += [dict(v, platform=ch.get("platform")) for v in channel_videos(ch, "thuc_chien", get)
                     if fresh_enough(v, pc["max_age_months"], now)]
        except Exception as exc:
            log.warning("Học nghề: RSS %s lỗi: %s", ch.get("name"), exc)
    for feed in pc["practice_feeds"]:
        try:
            pool += [dict(a, platform=feed.get("platform")) for a in feed_articles(feed, get) if fresh_enough(a, 6, now)]
        except Exception as exc:
            log.warning("Học nghề: feed %s lỗi: %s", feed.get("name"), exc)
    queries = [q for q in pc["practice_queries"] if q.get("platform") in plats]
    if queries and due(data.get("platform_searched_at"), pc["search_days"], now):
        found = (search or search_practice)({"practice_queries": queries}, now)
        if found:
            data["platform_search_queue"] = found[:60]
            data["platform_searched_at"] = now.isoformat(timespec="seconds")
    pool += [dict(it) for it in data.get("platform_search_queue") or []]
    keep = {}
    for it in pool:
        p = _assign(it, plats)
        if p and it["id"] not in keep and relevant(dict(it, platform=p)):
            keep[it["id"]] = dict(it, platform=p)
    seen = _seen(con, list(keep))
    out = {}
    for p in plats:
        mine = [it for it in keep.values() if it["platform"] == p and it["id"] not in seen]
        out[p] = (balance([it for it in mine if it["kind"] == "video"], pc["watch_per_week"]),
                  pick_items([it for it in mine if it["kind"] != "video"], pc["read_per_week"]))
    return out


def balance(videos: list, n: int) -> list:
    """Chia suất xem trong tuần: link Du gửi trước, rồi ≤ 2 video CHÍNH THỨC mới nhất, ≤ 2 video kinh nghiệm CÙNG THỊ
    TRƯỜNG (tìm kiếm tiếng Việt / Hàn — RSS kênh tiếng Anh có lượt xem lớn hơn hẳn, xếp chung thì không bao giờ tới
    lượt), phần còn lại cho kênh dạy làm YouTube; suất thừa của nhóm nào thì nhóm khác dùng."""
    du = [v for v in videos if v.get("from_du")]
    official = sorted((v for v in videos if v["layer"] == "chinh_thuc" and not v.get("from_du")),
                      key=lambda v: v.get("published", ""), reverse=True)
    local = [v for v in videos if v.get("local") and not v.get("from_du")]
    rest = [v for v in videos if v not in du and v not in official and v not in local]
    chosen = du[:n] + official[:2]
    chosen += pick_items(local, 2)
    chosen += pick_items(rest, n - len(chosen))
    if len(chosen) < n:                                   # nhóm khác còn video: lấp suất thừa
        chosen += pick_items([v for v in official + local if v not in chosen], n - len(chosen))
    return chosen[:n]


def read_item(con, item: dict, get=None, post=None, dry_run: bool = False):
    """Xem / đọc một nguồn, lưu bài học. Trả danh sách bài học, None nếu lỗi (tuần sau thử lại)."""
    if item["kind"] == "video":
        lessons = extract_video(item, post)
    else:
        try:
            title, text = page_text((get or _get)(item["link"]))
        except Exception as exc:
            log.info("Học nghề: không tải được %s: %s", item["link"], exc)
            title, text = "", ""
        if item.get("from_du"):
            item = dict(item, source=source_of(item["link"]),       # mỗi blog / chủ đề Reddit là một nguồn
                        title=(title or item.get("title") or "")[:200],
                        platform=guess_platform(title or item["link"], item.get("platform") or "youtube"))
        if len(text) < 300:
            # VM không tải được (Reddit chặn IP — 403 "Blocked") -> Google đọc giùm bằng công cụ đọc URL của Gemini
            lessons = extract_url_context(item, post)
            if lessons is None:
                if not dry_run:
                    _mark_failed(con, item)
                return None
        else:
            lessons = extract_text(item, text, post)
    if dry_run:
        return lessons
    if lessons is None:
        _mark_failed(con, item)
        return None
    _store_source(con, item, "read")
    _store_lessons(con, item, lessons)
    return lessons


# ------------------------------------------------------------------ bảng đồng thuận (CODE tổng hợp)
def lesson_weight(row, now: datetime = None) -> float:
    """Trọng số một bài học: loại bằng chứng × (video / trang Google đọc giùm: 0,8) × (bài web marketing tìm qua Google:
    0,5 — các trang này hay chép nhau) × (nguồn cũ > 24 tháng: 0,5). Câu nguyên văn không tìm thấy trong bài -> 0."""
    if row["verified"] == 0:
        return 0.0
    w = EVIDENCE.get(row["evidence"], EVIDENCE["y_kien"])[1]
    if row["verified"] is None:
        w *= VIDEO_TRUST
    if row["layer"] == "web":
        w *= WEB_TRUST
    pub = row["published"] or ""
    if pub and pub < ((now or datetime.now(timezone.utc)) - timedelta(days=30 * OLD_MONTHS)).isoformat():
        w *= 0.5
    return w


def status_of(sup: float, ag: float, n_for: int, off_for: bool, off_ag: bool) -> str:
    if sup >= CONSENSUS and (n_for >= 2 or off_for) and ag <= sup / 3 and not (off_ag and not off_for):
        return "dong_thuan"
    if ag >= CONSENSUS and ag >= 3 * sup:
        return "nguoc"
    if (sup >= 1.0 and ag >= 1.0) or (off_ag and sup >= 1.0):
        return "tranh_cai"
    return "chua_du"


def board(con, now: datetime = None, own: dict = None, market: dict = None) -> dict:
    """{mã điều: {status, support, against, for: [nguồn], against_src: [nguồn], official, own, own_verdict, market,
    use}} — mỗi NGUỒN (kênh / trang) chỉ góp một lần cho mỗi điều, lấy bài học nặng nhất của nó."""
    best = {}
    for r in con.execute("SELECT * FROM craft_lessons"):
        w = lesson_weight(r, now)
        if not w:
            continue
        plat = r["platform"] or "youtube"
        for side, col in (("for", "supports"), ("against", "contradicts")):
            try:
                keys = _codes(json.loads(r[col] or "[]"))
            except ValueError:
                keys = []
            for key in keys:
                c = CLAIMS.get(key)
                if not c or (c["shorts"] and not r["shorts"]) or plat not in claim_platforms(c):
                    continue
                k = (key, side, r["source"])
                if w > best.get(k, (0, ""))[0]:
                    best[k] = (w, r["layer"])
    out = {}
    for key in CLAIMS:
        f = {src: v for (k, side, src), v in best.items() if k == key and side == "for"}
        a = {src: v for (k, side, src), v in best.items() if k == key and side == "against"}
        sup, ag = round(sum(w for w, _ in f.values()), 1), round(sum(w for w, _ in a.values()), 1)
        off_f = any(layer == "chinh_thuc" for _, layer in f.values())
        off_a = any(layer == "chinh_thuc" for _, layer in a.values())
        o_text, o_verdict = (own or {}).get(key) or ("", None)
        st = status_of(sup, ag, len(f), off_f, off_a)
        out[key] = {"status": st, "support": sup, "against": ag,
                    "for": sorted(f, key=lambda s: -f[s][0]), "against_src": sorted(a, key=lambda s: -a[s][0]),
                    "official": off_f, "own": o_text, "own_verdict": o_verdict, "market": (market or {}).get(key, ""),
                    "use": st == "dong_thuan" and o_verdict != "nguoc"}
    return out


# ------------------------------------------------------------------ số đo của chính kênh mình
def _shorts_stats(con) -> list:
    """Lần đo mới nhất của từng Shorts đã đăng (bỏ video dài: script_id rỗng)."""
    return [dict(r) for r in con.execute(
        "SELECT v.id, st.views, st.engaged_views FROM videos v JOIN video_stats st ON st.id ="
        " (SELECT MAX(id) FROM video_stats WHERE video_id = v.id)"
        " WHERE v.status = 'published' AND v.script_id IS NOT NULL")]


def _vn(x) -> str:
    return f"{x:,.0f}".replace(",", ".") if isinstance(x, (int, float)) and abs(x) >= 100 else f"{x:g}".replace(".", ",")


def subs_rate(con):
    """(người đăng ký mới / 1.000 lượt xem, số video) trên các Shorts đã có số đo Analytics, hoặc None."""
    rows = con.execute(
        "SELECT st.views, st.subs_gained FROM videos v JOIN video_stats st ON st.id = (SELECT MAX(id) FROM video_stats"
        " WHERE video_id = v.id AND source = 'analytics') WHERE v.status = 'published' AND v.script_id IS NOT NULL"
    ).fetchall()
    rows = [(r[0], r[1]) for r in rows if r[0]]
    views = sum(v for v, _ in rows)
    if len(rows) < 3 or views < 1000:
        return None
    return round(1000 * sum(s or 0 for _, s in rows) / views, 2), len(rows)


def own_evidence(con) -> dict:
    """{mã điều: (câu số đo kênh mình, "ung_ho" | "nguoc" | None)} — chỉ những gì kênh ĐÃ đo được."""
    from . import style, yt_insights
    out = {}
    rows = _shorts_stats(con)
    eng = [100 * r["engaged_views"] / r["views"] for r in rows if r["views"] and r["engaged_views"] is not None]
    if len(eng) >= 3:
        out["giay_dau"] = (f"kênh mình: trung vị {statistics.median(eng):.0f}% lượt xem qua được vài giây đầu"
                           f" ({len(eng)} video)", None)
    views = sorted(r["views"] for r in rows if r["views"])
    if len(views) >= 5:
        med = statistics.median(views)
        near = sum(1 for v in views if 0.65 * med <= v <= 1.35 * med)
        out["thu_nhom_nho"] = (f"kênh mình: {near}/{len(views)} video dừng quanh trung vị {_vn(med)} lượt xem",
                               "ung_ho" if near >= 0.6 * len(views) else None)
    sd = style._data()
    for key, knob in (("ngan_hon", "length"), ("doi_hinh", "pace")):
        lead = style._leader(knob, sd)
        if lead:
            out[key] = (f"thử nghiệm của kênh mình: dẫn đầu {lead}", None)
    snap = yt_insights._data().get("latest") or {}
    traffic = {t["source"]: t["pct"] for t in snap.get("traffic") or [] if isinstance(t, dict)}
    if traffic:
        sh, se = traffic.get("SHORTS", 0), traffic.get("YT_SEARCH", 0)
        out["tieu_de_shorts"] = (f"kênh mình: {_vn(sh)}% lượt xem từ luồng Shorts, tìm kiếm {_vn(se)}%",
                                 "ung_ho" if sh >= 90 and se <= 3 else None)
        out["hashtag_it"] = (f"kênh mình: trang hashtag mang về {_vn(traffic.get('HASHTAGS', 0))}% lượt xem",
                             "ung_ho" if traffic.get("HASHTAGS", 0) < 1 else None)
    life = snap.get("lifecycle") or {}
    if life.get("first2_pct") is not None:
        out["gio_dang"] = (f"kênh mình: {_vn(life['first2_pct'])}% lượt xem rơi vào 2 ngày đầu"
                           + (f", đạt 90% sau ~{_vn(life['days_to_90'])} ngày" if life.get("days_to_90") else ""), None)
    long_views = [r["views"] for r in con.execute(
        "SELECT st.views FROM videos v JOIN video_stats st ON st.id = (SELECT MAX(id) FROM video_stats"
        " WHERE video_id = v.id) WHERE v.status = 'published' AND v.script_id IS NULL") if r["views"] is not None]
    if len(long_views) >= 2:
        med = statistics.median(long_views)
        out["shorts_sang_dai"] = (f"kênh mình: video dài trung vị {_vn(med)} lượt xem ({len(long_views)} video)",
                                  "ung_ho" if med < 100 else None)
    rate = subs_rate(con)
    if rate:
        out["chuyen_doi_sub"] = (f"kênh mình: {_vn(rate[0])} người đăng ký / 1.000 lượt xem ({rate[1]} Shorts)", None)
    secs = shorts_seconds(con)
    if secs:
        out["tt_mot_phut"] = (f"kênh mình: {sum(s > 60 for s in secs)}/{len(secs)} video dài hơn 1 phút (dài nhất"
                              f" {_vn(round(max(secs)))} giây)", None)
    try:
        from . import fb_insights
        n, days = (fb_insights._data().get("latest") or {}).get("cm") or (0, 0)
        if n:
            out["fb_deu_reels"] = (f"kênh mình: {n} Reels trên {days} ngày khác nhau trong 30 ngày qua", None)
    except Exception as exc:
        log.info("Học nghề: không đọc được số Facebook: %s", exc)
    return out


def shorts_seconds(con) -> list:
    """Độ dài thật (giây) của các Shorts đã đăng — đọc từ kết quả Kiểm định ("Độ dài": "25.6s")."""
    out = []
    for (qc,) in con.execute("SELECT qc FROM videos WHERE status = 'published' AND script_id IS NOT NULL"):
        try:
            checks = json.loads(qc or "[]")
        except ValueError:
            continue
        for ch in checks if isinstance(checks, list) else []:
            m = re.match(r"\s*([\d.]+)\s*s", str(ch.get("value") or "")) if isinstance(ch, dict) else None
            if m and str(ch.get("name", "")).startswith("Độ dài"):
                out.append(float(m.group(1)))
                break
    return out


# ------------------------------------------------------------------ lời dặn cho các agent
def _board_data(data: dict = None) -> dict:
    b = (_data() if data is None else data).get("board")
    return b if isinstance(b, dict) else {}


def advice_block(stage: str, who: str, data: dict = None, platform: str = None) -> str:
    """Lời dặn cho một khâu: chỉ điều ĐỒNG THUẬN, chữ viết sẵn trong CLAIMS. `platform`: khâu chỉ phục vụ một nền tảng
    (tiêu đề YouTube, bài viết Facebook...) -> chỉ điều của nền tảng đó; Biên kịch / Sản xuất làm MỘT video đăng mọi
    nơi -> mọi điều."""
    lines = []
    for key, b in _board_data(data).items():
        c = CLAIMS.get(key)
        if not c or not b.get("use") or stage not in c["stages"] or stage not in (c.get("advice") or {}):
            continue
        if platform and platform not in claim_platforms(c):
            continue
        srcs = ", ".join((b.get("for") or [])[:3])
        lines.append(f"- {c['advice'][stage]} ({len(b.get('for') or [])} nguồn cùng nói"
                     + (", có nguồn chính thức của YouTube" if b.get("official") else "") + f": {srcs})")
    if not lines:
        return ""
    craft = "YOUTUBE" if platform in (None, "youtube") else PLATFORMS[platform].upper()
    return (f"\nKINH NGHIỆM NGHỀ {craft} cho {who} (agent Học nghề: điều nhiều nguồn độc lập cùng nói):\n"
            + "\n".join(lines[:4]) + "\nĐây là lời dặn về CÁCH LÀM — luật kiểm chứng số liệu và chính sách vẫn giữ nguyên.\n")


def writer_block(data: dict = None) -> str:
    return advice_block("writer", "BIÊN KỊCH", data)


def producer_block(data: dict = None) -> str:
    return advice_block("producer", "SẢN XUẤT", data)


def metadata_block(data: dict = None) -> str:
    return advice_block("metadata", "ĐĂNG BÀI", data, "youtube")


def post_block(platform: str = "facebook", data: dict = None) -> str:
    """Lời dặn cho người viết bài ảnh + chữ trên Trang Facebook / Instagram (src/fb_post.py)."""
    return advice_block("post", f"BÀI VIẾT {PLATFORMS.get(platform, platform).upper()}", data, platform)


# ------------------------------------------------------------------ báo cáo
def new_lessons(con, since: str = "", n: int = 5, unmatched: bool = False, diverse: bool = False) -> list:
    """Bài học đáng kể nhất (nặng nhất, mới nhất), gộp các câu gần giống nhau (đếm số nguồn cùng nói)."""
    from .utils import similarity
    rows = con.execute("SELECT * FROM craft_lessons WHERE at >= ? AND COALESCE(useful, 1) = 1 ORDER BY id DESC"
                       " LIMIT 400", (since,)).fetchall()
    groups = []
    for r in sorted(rows, key=lambda r: -lesson_weight(r)):
        if not lesson_weight(r) or (unmatched and (json.loads(r["supports"] or "[]")
                                                  or json.loads(r["contradicts"] or "[]"))):
            continue
        plat = r["platform"] or "youtube"
        g = next((g for g in groups if g["topic"] == r["topic"] and g["platform"] == plat
                  and similarity(g["claim"], r["claim"]) >= 0.4), None)
        if g:
            g["sources"].add(r["source"])
        else:
            groups.append({"topic": r["topic"], "claim": r["claim"], "source": r["source"], "sources": {r["source"]},
                           "evidence": r["evidence"], "platform": plat})
    groups.sort(key=lambda g: -len(g["sources"]))
    if diverse:                  # mỗi nguồn một bài trước (trang chính thức nặng nhất, không thì chiếm hết chỗ)
        first, used = [], set()
        for g in groups:
            if g["source"] not in used:
                first.append(g)
                used.add(g["source"])
        groups = first + [g for g in groups if g not in first]
    return groups[:n]


def _tag(platform: str) -> str:
    return "" if (platform or "youtube") == "youtube" else f"[{PLATFORMS.get(platform, platform)}] "


def _claim_line(key: str, b: dict) -> str:
    c = CLAIMS[key]
    who = "YouTube" if claim_platforms(c) == ("youtube",) else "nguồn chính thức"
    bits = [f"{len(b['for'])} nguồn ủng hộ" + (f" (có {who})" if b.get("official") else "")]
    if b.get("against_src"):
        bits.append(f"{len(b['against_src'])} nói ngược")
    extra = "; ".join(x for x in (b.get("own"), b.get("market")) if x)
    return f"  • {c['text']} — " + ", ".join(bits) + (f" · {extra}" if extra else "")


def report_lines(con, data: dict, summary: dict = None, now: datetime = None) -> list:
    """Mục "📚 Học nghề YouTube" của báo cáo tuần."""
    now = now or datetime.now(timezone.utc)
    b = _board_data(data)
    total = con.execute("SELECT COUNT(*), COUNT(DISTINCT source) FROM craft_lessons").fetchone()
    s = summary or {}
    ran = (f"tuần này xem {s.get('watched', 0)} video, đọc {s.get('read', 0)} bài, soát {s.get('pages', 0)} trang"
            " chính thức; " if summary is not None else "")
    others = [p for p in (s.get("platforms") if summary is not None else data.get("platforms")) or []
              if p in PLATFORMS and p != "youtube"]
    per = dict(con.execute("SELECT COALESCE(platform, 'youtube'), COUNT(*) FROM craft_lessons GROUP BY 1").fetchall())
    split = (" — " + ", ".join(f"{PLATFORMS[p]} {per.get(p, 0)}" for p in ["youtube"] + others)) if others else ""
    head = "YouTube" + (" + " + ", ".join(PLATFORMS[p] for p in others) if others else "")
    lines = ["", f"📚 Học nghề {head} ({ran}kho {total[0]} bài học từ {total[1]} nguồn{split}):"]
    if s.get("web_found") or s.get("web_read"):
        comm = con.execute("SELECT COUNT(DISTINCT source) FROM craft_lessons WHERE layer = 'cong_dong'").fetchone()[0]
        lines.append(f"  🔎 Tìm trên web (Google qua Gemini): {s.get('web_found', 0)} nguồn mới, đọc {s.get('web_read', 0)}"
                     f"; kho có {comm} nguồn cộng đồng (Reddit, blog cá nhân…)")
    for ch in s.get("changes") or []:
        lines.append(f"  {'❗' if ch.get('urgent') else '•'} {_tag(ch.get('platform'))}Trang chính thức đổi —"
                     f" {ch['name']}: {ch['summary']}" + (f" → {ch['action']}" if ch.get("action") else "")
                     + f" {ch['url']}")
    for f in s.get("failed") or []:
        lines.append(f"  ⚠️ {_tag(f.get('platform'))}Chưa đọc được trang “{f['name']}” ({f['why']})"
                     + (" — sửa địa chỉ trong yt_craft.official_pages" if "địa chỉ" in f["why"] else
                        " — sửa cấu hình trang" if "render" in f["why"] else " — tuần sau thử lại"))
    used = [k for k, v in b.items() if k in CLAIMS and v.get("use") and set(CLAIMS[k]["stages"]) - {"strategy"}]
    if used:
        lines.append("  ✅ Đồng thuận, đã thành lời dặn agent:")
        lines += [_claim_line(k, b[k]) for k in used]
    strat = [k for k, v in b.items() if k in CLAIMS and v["status"] in ("dong_thuan", "tranh_cai", "nguoc")
             and (CLAIMS[k]["stages"] == ("strategy",) or not v.get("use"))]
    if strat:
        lines.append("  🧭 Chiến lược (Du quyết) / còn tranh cãi:")
        lines += [_claim_line(k, b[k]) + f" [{STATUS[b[k]['status']]}]" for k in strat]
    week = (now - timedelta(days=7)).isoformat(timespec="seconds")
    fresh = new_lessons(con, since=week, n=4 + 2 * len(others), diverse=True)
    if fresh:
        lines.append("  🆕 Mới học tuần này:")
        lines += [f"  • {_tag(g['platform'])}{g['claim']} — {', '.join(sorted(g['sources']))}"
                  f" ({EVIDENCE[g['evidence']][0]})" for g in fresh]
    many = [g for g in new_lessons(con, n=20, unmatched=True) if len(g["sources"]) >= 3][:2]
    for g in many:
        lines.append(f"  💡 {_tag(g['platform'])}{len(g['sources'])} nguồn cùng nói (chưa có trong danh sách kiểm):"
                     f" “{g['claim']}” — muốn đội agent làm theo: /hoc <luật>")
    return lines if len(lines) > 2 or summary is not None else []


def status_text(con) -> str:
    data = _data()
    lines = report_lines(con, data)
    if not lines:
        return ("📚 Agent Học nghề YouTube chưa học gì — chạy trong lượt Phân tích Chủ nhật. Gửi tài liệu muốn đội agent"
                " học: /hocnghe them <link video YouTube hoặc bài viết>")
    queue = data.get("queue") or []
    if queue:
        lines.append(f"  ⏳ Chờ đọc: {len(queue)} link Du gửi")
    lines.append("Gửi thêm: /hocnghe them <link video YouTube hoặc bài viết>")
    return "\n".join(lines[1:])          # bot gửi bằng tg.send_long (chia tin ở ranh giới dòng)


def queue_link(link: str) -> int:
    """Du gửi link (/hocnghe them …) -> hàng chờ (đọc ngay trong tiến trình nền của bot, sót thì Chủ nhật)."""
    m = URL_RE.search(str(link or ""))
    if not m:
        raise ValueError("gửi kèm link video YouTube hoặc bài viết (https://…)")
    data = _data()
    q = [x for x in data.get("queue") or [] if x != m.group(0)] + [m.group(0)]
    data["queue"] = q[-40:]
    _save(data)
    return len(data["queue"])


def expand_reports(data: dict, get=None, render=None) -> list:
    """Báo cáo Deep Research trong hàng chờ -> thay bằng các nguồn nó trích (báo cáo không tính là một nguồn). Trả các
    câu báo Du; báo cáo không đọc được (chưa bật chia sẻ) bị bỏ khỏi hàng chờ kèm lời nhắc."""
    queue, msgs, out = list(data.get("queue") or []), [], []
    if not any(is_report(x) for x in queue):
        return msgs
    for link in queue:
        if not is_report(link):
            out.append(link)
            continue
        try:
            links = report_links(link, get, render)
        except Exception as exc:
            log.info("Học nghề: không đọc được báo cáo %s: %s", link, exc)
            links = []
        if not links:
            msgs.append(f"⚠️ Chưa đọc được báo cáo {link} — mở Google Docs -> Chia sẻ -> 'Bất kỳ ai có đường liên kết'"
                        " (Người xem), rồi gửi lại.")
            continue
        msgs.append(f"🔬 Báo cáo Deep Research: lấy {len(links)} nguồn được trích — agent đọc từng NGUỒN GỐC (báo cáo"
                    " tự nó không tính là một nguồn, kẻo đếm trùng).")
        out += links
    data["queue"] = list(dict.fromkeys(out))[-40:]
    return msgs


def process_queue(con, send=None, post=None, get=None) -> list:
    """Đọc ngay các link Du gửi; gửi Du bài học rút được. Link đọc xong (hoặc hỏng hẳn) rời hàng chờ."""
    data = _data()
    done, msgs = [], expand_reports(data, get)
    if msgs:
        _save(data)
    for link in list(data.get("queue") or []):
        item = link_item(link)
        if _seen(con, [item["id"]]):
            done.append(link)
            continue
        lessons = read_item(con, item, get, post)
        con.commit()
        if lessons is None:
            msgs.append(f"⚠️ Chưa đọc được {link} — thử lại trong lượt Chủ nhật.")
            continue
        map_lessons(con, post)                         # gắn ngay vào các điều cần kiểm (Chủ nhật tính lại bảng)
        done.append(link)
        msgs.append(f"📚 Đã học từ {link}: {len(lessons)} điều áp dụng được cho kênh"
                    + ("".join(f"\n• {les['claim']}" for les in lessons[:6]) if lessons else
                       " (nguồn không có gì kênh dùng được)."))
    if done:
        data = _data()
        data["queue"] = [x for x in data.get("queue") or [] if x not in done]
        _save(data)
    for m in msgs:
        (send or tg.send_message)(m[:3900])
    return msgs


# ------------------------------------------------------------------ chạy mỗi tuần
def update(con, cfg: dict, now: datetime = None, get=None, post=None, search=None, send=None,
           dry_run: bool = False, resolve=None) -> list:
    """Agent Phân tích gọi mỗi Chủ nhật. Trả về các dòng báo cáo."""
    c = _cfg(cfg)
    pc = platforms_cfg(cfg)
    data = _data()
    sources = [c[k] for k in ("official_pages", "official_channels", "practice_channels", "practice_feeds",
                              "practice_queries")]
    if c.get("enabled") is False or not (any(sources) or data.get("queue") or pc["enabled"] or c.get("web_queries")):
        return []
    now = now or datetime.now(timezone.utc)
    summary = {"pages": 0, "watched": 0, "read": 0, "changes": [], "failed": [], "platforms": pc["enabled"],
               "web_found": 0, "web_read": 0}
    expand_reports(data, get)                        # báo cáo Deep Research Du gửi mà bot chưa kịp mở
    pages = [dict(page, platform="youtube") for page in c["official_pages"]]
    pages += [dict(page, platform=p) for p in pc["enabled"] for page in (pc["official_pages"] or {}).get(p) or []]
    for page in pages:
        res = check_page(con, page, get, post, dry_run)
        summary["pages"] += 1
        if res["status"] == "failed":
            summary["failed"].append(res)
        elif res["status"] == "changed":
            summary["changes"].append(res)
        if dry_run and res.get("lessons"):
            print(f"[trang] {page['name']}: " + " | ".join(les["claim"] for les in res["lessons"]))
        con.commit()
    videos, articles = gather(con, c, data, now, get, search)
    for p, (vids, arts) in gather_platforms(con, pc, data, now, get, search).items():
        videos, articles = videos + vids, articles + arts
    # kinh nghiệm thực chiến trên web: Google qua Gemini (key trả phí) tìm, đọc như bài viết / Google đọc giùm
    web, summary["web_found"] = gather_web(con, c, data, now, post, resolve, get)
    articles += [it for it in web if it["kind"] != "video"]
    videos += [it for it in web if it["kind"] == "video"]
    fails = 0
    # một bài có thể lọt cả phần YouTube lẫn phần nền tảng khác (cùng bản tin) -> chỉ đọc một lần
    once, picked = set(), []
    for it in videos + articles:          # giữ lần xuất hiện ĐẦU (phần YouTube đứng trước)
        if it["id"] not in once:
            once.add(it["id"])
            picked.append(it)
    for it in picked:
        if fails >= 3:                     # 3 nguồn liền lỗi: Gemini đang hỏng / hết hạn mức -> để tuần sau, không đánh dấu
            log.warning("Học nghề: 3 nguồn liền không đọc được — dừng, tuần sau đọc tiếp")
            break
        lessons = read_item(con, it, get, post, dry_run)
        con.commit()
        fails = fails + 1 if lessons is None else 0
        if lessons is None:
            continue
        summary["watched" if it["kind"] == "video" else "read"] += 1
        summary["web_read"] += 1 if it.get("web") else 0
        if it.get("from_du"):
            data["queue"] = [x for x in data.get("queue") or [] if link_item(x)["id"] != it["id"]]
        if dry_run:
            print(f"[{it['layer']}] {_tag(it.get('platform'))}{it['source']}: {it['title']}\n" + "\n".join(
                f"   - ({les['topic']}, {les['evidence']}, {'✓' if les['verified'] else '?' if les['verified'] is None else '✗'})"
                f" {les['claim']}" for les in lessons))
    if not dry_run:
        # gắn bài học vào các điều cần kiểm (lượt gọi model riêng); danh sách điều đổi -> gắn lại mọi bài học cũ
        if data.get("claims_signature") != claims_signature():
            con.execute("UPDATE craft_lessons SET mapped = 0")
            data["claims_signature"] = claims_signature()
        summary["mapped"] = map_lessons(con, post)
    from .analysis import rising
    try:
        market = rising.market_facts()
    except Exception as exc:
        log.warning("Học nghề: không đọc được số đo thị trường: %s", exc)
        market = {}
    try:
        own = own_evidence(con)
    except Exception as exc:
        log.warning("Học nghề: không đo được số kênh mình: %s", exc)
        own = {}
    data["board"] = board(con, now, own, {k: market[c_["market"]] for k, c_ in CLAIMS.items()
                                          if c_.get("market") and market.get(c_["market"])})
    data["changes"] = ([{k: ch.get(k) for k in ("name", "url", "summary", "impact", "action", "platform")}
                        | {"date": now.strftime("%Y-%m-%d")} for ch in summary["changes"]]
                       + (data.get("changes") or []))[:20]
    data["platforms"] = pc["enabled"]
    data["updated_at"] = now.isoformat(timespec="seconds")
    if dry_run:
        return report_lines(con, data, summary, now)
    _save(data)
    urgent = [ch for ch in summary["changes"] if ch.get("urgent")]
    if urgent:
        owners = " / ".join(dict.fromkeys(OWNER.get(ch.get("platform") or "youtube", "YouTube") for ch in urgent))
        (send or tg.send_message)(f"📚 Trang chính thức của {owners} vừa đổi điều có thể ảnh hưởng tới kênh (agent Học"
                                  " nghề):\n\n" + "\n\n".join(
                                      f"• {_tag(ch.get('platform'))}{ch['name']}: {ch['summary']}"
                                      + (f"\n  → Nên làm: {ch['action']}" if ch.get("action") else "")
                                      + f"\n  {ch['url']}" for ch in urgent)
                                  + "\n\nLuật của hệ thống KHÔNG tự đổi — Du quyết (dạy bằng /hoc nếu cần).")
    return report_lines(con, data, summary, now)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    from dotenv import load_dotenv
    load_dotenv()
    ap = argparse.ArgumentParser(description="Agent Học nghề YouTube")
    ap.add_argument("--dry-run", action="store_true", help="Đọc + trích, in ra; không ghi DB, không gửi Telegram")
    ap.add_argument("--show", action="store_true", help="In bảng đồng thuận + bài học mới nhất")
    args = ap.parse_args()
    from .main import load_config
    con = db.connect()
    try:
        if args.show:
            print(status_text(con))
            print(writer_block() + producer_block() + metadata_block())
            return
        print("\n".join(update(con, load_config(), dry_run=args.dry_run)))
    finally:
        con.close()


if __name__ == "__main__":
    main()
