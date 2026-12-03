# Thế giới qua con số — đội agent sản xuất video ngắn

> **English summary.** An autonomous multi-agent studio that researches, writes, fact-checks,
> voices, animates (Remotion/React) and publishes a data-driven short video every day, plus a
> weekly 16:9 long-form compilation — on a free-tier ARM VM with $0/month model cost and a human
> approval step via Telegram. LLM outputs are always verified by code (number gate, unit gate,
> constrained vision QC). **Start here: [docs/PORTFOLIO.md](docs/PORTFOLIO.md)** for the
> architecture, engineering decisions and measured results. The rest of this README and the code
> comments are in Vietnamese (the channel's language).

Dây chuyền tự động chạy mỗi sáng trên VM: tìm ý tưởng → chấm điểm → viết kịch bản → kiểm chứng → dựng spec cảnh → giọng đọc + hình + phụ đề → kiểm định → gửi video vào Telegram cho Du duyệt → Du bấm ✅ thì ra gói đăng. (Lộ trình và các quyết định thiết kế nằm trong [CLAUDE.md](CLAUDE.md).)

## Chạy

```bash
python -m venv venv            # Python 3.13
venv\Scripts\activate          # Windows (trên VM: source venv/bin/activate)
pip install -r requirements.lock   # đúng bộ phiên bản đã thử trên laptop + VM (requirements.txt chỉ ghi ý định)
copy .env.example .env         # rồi điền API key
python -m src.main --dry-run   # thử lấy ý tưởng, KHÔNG cần key nào
python -m src.main --no-telegram  # chạy đủ 4 agent, in kịch bản ra màn hình (cần GEMINI_API_KEY)
python -m src.main             # bản đầy đủ (cần thêm bot Telegram)
```

## Cấu trúc — mỗi file làm gì

| File | Vai trò |
|---|---|
| `config/channel.yaml` | Toàn bộ "não" cấu hình: chủ đề, nguồn, luật góc, trọng số chấm điểm. Sửa kênh = sửa file này, không đụng code. |
| `src/main.py` | Nhạc trưởng: gọi lần lượt các bước, có cờ `--dry-run`. |
| `src/sources/` | Lấy ý tưởng thô: RSS (OWID, ScienceDaily, Hankyoreh, Donga...), arXiv API, Reddit (code còn, nhưng TẮT từ 19/11/2026: Reddit chặn cả RSS) — đều **không cần API key**. Nguồn chết thì bỏ qua, không sập pipeline. |
| `src/sources/worldbank.py` | Kho dữ liệu mở World Bank, không cần key. Ba dạng ý tưởng: "Việt Nam – Hàn Quốc qua một con số" (25 chỉ số, kèm góc "Việt Nam hôm nay bằng Hàn Quốc năm nào"), "cuộc đua" 10 nền kinh tế châu Á (7 chỉ số, kèm xếp hạng và "ai vượt ai" tính sẵn), và **"bản đồ thế giới"** (12 chỉ số: Việt Nam đứng thứ mấy trong ~210 nước và vùng lãnh thổ, nơi cao nhất/thấp nhất, thứ hạng trong Đông Nam Á). Tóm tắt chính là bảng số liệu thật. |
| `src/sources/kosis.py` | KOSIS — thống kê quốc gia Hàn Quốc (cần `KOSIS_API_KEY`). Hai dạng ý tưởng: cuộc đua các cộng đồng người nước ngoài ở Hàn theo quốc tịch, và người Việt ở Hàn theo loại visa. Tự đọc cấu trúc bảng (không mã hoá cứng mã phân loại); ghi chú sẵn những chỗ dễ kể sai (KOSIS tách "Trung Quốc" và "Trung Quốc gốc Hàn"). |
| `src/sources/datatable.py` | Hàm dùng chung cho nguồn dạng bảng: viết số kiểu Việt, xếp hạng "ai vượt ai", khuôn dòng "<Tên> theo năm: ..." mà biểu đồ đọc ngược lại được. |
| `src/sources/youtube_check.py` | Lớp chống trùng 2: tìm bằng từ khóa tiếng Việt do Săn ý tưởng viết, chỉ đếm video view cao **cùng đề tài** (tiêu đề chứa phần lớn từ khóa đặc trưng). Cần `YOUTUBE_API_KEY`, chưa có thì tự bỏ qua. |
| `src/db.py` | Kho SQLite (`data/pipeline.db`). Vòng đời ý tưởng: `raw → candidate → selected → scripted → rejected`. Chống lặp bằng URL + độ giống tiêu đề. |
| `src/crew.py` | 4 agent CrewAI: Săn ý tưởng (ép phải có "góc"), Biên tập (chấm 5 tiêu chí × trọng số), Biên kịch (3 hook + kịch bản theo cảnh), Kiểm chứng (đối chiếu claim với bài nguồn). |
| `src/story.py` | **Luật kể chuyện** (code, không nhờ LLM): cấm câu mở đầu theo khuôn/câu view ("Đừng…", "Sai lầm…", "Bạn có biết…", từ giật gân), chấm điểm và **chọn câu mở đầu mạnh nhất** trong 3 phương án (phương án bịa số không được chọn), cấm mở giống video gần đây, gọt câu đệm kiểu báo cáo, bắt số viết bằng chữ và chữ Hàn sót, đo chuỗi câu có số đứng liền. |
| `src/claims.py` | **Cổng soát nội dung với bảng số** (code, không nhờ LLM): câu "A năm X (hoặc hôm nay) mới bằng B năm Y", "năm Y, A cao hơn B", "A gấp N lần B" phải khớp bảng số; câu nêu nguyên nhân mà bảng không nói; "X liên tục tăng" khi dãy số có năm giảm; hook "Vì sao…?" (video từ bảng số không trả lời được). Sinh ra từ ca thật #46/#37 (19/11/2026): hook so mốc năm sai mà agent Kiểm chứng LLM vẫn cho qua. Gộp ở `crew.content_problems`, chạy ở bước chọn hook, Biên kịch, Kiểm chứng và daily. |
| `src/second_source.py` | **Nguồn thứ hai** cho ý tưởng số liệu World Bank: đối chiếu các điểm chính (Việt Nam, Hàn Quốc, nơi cao nhất/thấp nhất) với Our World in Data — chỉ những chuỗi có gốc khác World Bank (Liên Hợp Quốc, UN IGME, FAO). Kết quả hiện ở dòng "Nguồn 2" trong tin nhắn duyệt; không chặn video. Bài báo chưa có nguồn thứ hai tự động: tìm kiếm web qua Gemini cần project trả phí. |
| `src/page_text.py` | Tải toàn văn bài nguồn: Biên kịch lấy số liệu từ đó, Kiểm chứng đối chiếu lại. |
| `src/produce.py` | **Agent Sản xuất**: kịch bản → spec cảnh (`data/specs/script_<id>.yaml`). Cửa kiểm spec: bỏ cảnh hỏng, không làm tròn mất số lẻ, xoay vòng kiểu cảnh chữ. |
| `src/render/` | Engine Manim: `templates.py` là kho mẫu hình (số lớn, so găng, thanh ngang, **cuộc đua số liệu** — thanh ngang đổi chỗ qua các năm, **bản đồ châu Á** tô màu theo số liệu, đường xu hướng một hoặc nhiều đường — Việt Nam đỏ, Hàn Quốc xanh, vòng phần trăm, cảnh chữ 3 kiểu), `geo.py` đọc bản đồ và chiếu toạ độ, `base.py` là bộ nhận diện chung, `engine.py` dựng và nối cảnh. Biểu đồ đường, cuộc đua và bản đồ lấy số **thẳng từ bảng gốc** của ý tưởng, model chỉ chọn vẽ gì. |
| `assets/geo/asia.json`, `tools/build_asia_map.py` | Ranh giới các nước Đông Á – Đông Nam Á – Nam Á cắt từ Natural Earth 1:50m (phạm vi công cộng). Hoàng Sa, Trường Sa do `geo.VN_ISLANDS` vẽ thêm (Natural Earth không có ở tỷ lệ này). |
| `assets/geo/world.json`, `tools/build_world_map.py` | Bản đồ thế giới (235 nước/vùng, chiếu Equal Earth), ranh giới **theo góc nhìn Việt Nam** (cột `ADM0_A3_VN` của Natural Earth), mã ISO trùng mã World Bank, tên tiếng Việt quen dùng ("Mỹ", "Anh", "Hồng Kông (Trung Quốc)"). Bản đồ thế giới có ô phóng to Việt Nam + Biển Đông để ghi rõ tên Hoàng Sa, Trường Sa. Cảnh `map` tự chọn: mọi nước ở châu Á → bản đồ châu Á, có nước ngoài châu Á → thế giới. |
| `src/assemble.py` | **Lắp ráp bản phát hành**: giọng + hình + phụ đề + chuẩn âm lượng → `output/final_<id>.mp4`. |
| `src/audio/tts.py` | Giọng đọc Gemini TTS, tự đổi model dự phòng khi hết quota. Đổi nhà cung cấp giọng = chỉ thay file này. |
| `src/audio/batch.py` | Đọc **cả bài bằng một lần gọi TTS** rồi tự cắt theo câu (Whisper dóng chữ + đo khoảng lặng). |
| `src/audio/subtitles.py` | Whisper lấy mốc từng từ → phụ đề `.ass` theo cụm 3 từ, không vắt ngang hai câu. |
| `src/audio/music.py` | **Nhạc nền tự chọn**: đọc `assets/music/`, đoán tâm trạng lời đọc (calm/bright/serious), chọn bài ít dùng nhất 7 ngày, trộn bằng ffmpeg — có giọng thì nhạc tự nhỏ (sidechaincompress). Kho trống thì video không nhạc như cũ. |
| `src/qc.py` | **Agent Kiểm định**: độ dài, khung đen, âm lượng, giấy phép, lời đọc có khớp kịch bản không, model nhìn ảnh soát hình. |
| `src/assets_db.py` | Kho chất liệu: mỗi mẫu hình có giấy phép + nhật ký dùng, cảnh báo khi lạm dụng một mẫu. |
| `src/telegram_bot.py` | Gửi kịch bản đã kiểm chứng vào Telegram (gọi thẳng Bot API cho nhẹ). |
| `src/daily.py` | **Chuỗi hằng ngày**: một lệnh chạy cả dây chuyền, bước nào hỏng thì thử kịch bản kế và báo Telegram. |
| `src/analysis/weekly.py` | **Agent Phân tích**: mỗi tuần đo số liệu video, tìm cảnh người xem rời đi, nhích trọng số, rút bài học. |
| `src/analysis/learned.py` | Đọc/ghi `data/learned.yaml` — thứ kênh tự học được; Biên tập và Biên kịch đọc file này. |
| `src/community.py` | **Agent Cộng đồng** (mỗi sáng, bước cuối của daily): đọc bình luận mới (API key), phân loại, báo Du khi người xem nói sai số liệu, nháp trả lời bằng số liệu của video (Du tự đăng), đề xuất chủ đề → link video đã có hoặc xếp hàng ưu tiên. |
| `src/growth.py` | **Agent Tăng trưởng** (Chủ nhật): người đăng ký, Shorts / video dài, tiến độ YPP; video nào kéo người đăng ký (vào điểm sở thích người xem); video đột biến → ưu tiên mảng + dạng 10 ngày và làm tiếp chỉ số đó. |
| `src/yt_insights.py` | **Agent Hiểu YouTube** (Chủ nhật, chỉ đọc Analytics): nguồn lượt xem (luồng Shorts / tìm kiếm / đề xuất...), từ khoá người xem gõ (lọc đúng chủ đề → agent Đăng bài), mỗi video được đẩy bao lâu, kênh YouTube đặt cạnh (→ phân tích đối thủ), người xem ở đâu. |
| `src/yt_news.py` | **Agent Tin YouTube** (Chủ nhật): đọc tin chính thức của YouTube (blog, Creator Insider, YouTube Creators), lọc điều ảnh hưởng tới kênh, báo Du ngay tin ảnh hưởng lớn — không tự đổi luật nào. |
| `src/analysis/big_channels.py` | **Agent Học kênh lớn** (Chủ nhật): tìm kênh lớn ĐÚNG NGÁCH, Gemini xem video đột biến của họ (câu mở đầu, nhịp đổi hình, cách kết), code tổng hợp sổ tay cấu trúc cho Biên kịch / Đăng bài; tiêu đề giống tiêu đề kênh lớn bị trả lại. `/kenhlon`, `/kenhlon them @tên`. |
| `src/yt_craft.py` | **Agent Học nghề YouTube** (Chủ nhật): ba lớp nguồn — CHÍNH THỨC (trang Trợ giúp YouTube + How YouTube Works: đọc toàn văn, trang đổi thì tóm tắt phần đổi, đổi về kiếm tiền / chính sách báo Du ngay; Gemini xem video Creator Insider / YouTube Creators), THỰC CHIẾN (Gemini xem video kênh dạy làm YouTube + video kinh nghiệm cùng thị trường Việt / Hàn, đọc bài viết ngành, link Du gửi). Model trích bài học theo khuôn, code tìm lại câu nguyên văn trong bài, đếm theo NGUỒN ĐỘC LẬP, cân theo loại bằng chứng → bảng đồng thuận đặt cạnh số đo kênh mình; chỉ điều đồng thuận thành lời dặn Biên kịch / Sản xuất / Đăng bài (chữ viết sẵn trong `CLAIMS`), điều chiến lược chỉ báo Du. `/hocnghe`, `/hocnghe them <link>`. |
| `src/analysis/rising.py` | **Agent Kênh đang lên** (Chủ nhật, lớp DỮ LIỆU của agent Học nghề): bảng xu hướng YouTube theo nước + Shorts nhiều lượt xem theo từ khoá ngách, chụp số người đăng ký mỗi tuần (bảng `channel_snapshots`) → kênh tăng nhanh nhất; video đột biến khác video thường ở đâu (độ dài, tiêu đề — code đo); Gemini xem vài Shorts chạy tốt nhất. |
| `src/topics.py` | Hàng đợi chủ đề được yêu cầu (người xem, Du `/chude`, video đột biến): nguồn World Bank / OWID lấy trước xoay vòng; chưa có nguồn → danh sách mong muốn. |
| `src/style.py` | **Học cách dựng**: mỗi video thử một tổ hợp "núm vặn" trong khung an toàn (tốc độ đọc, nhạc nền, nhịp đổi cảnh, cỡ phụ đề), Chủ nhật so % thời lượng được xem (Thompson sampling), khung tự dời về mức thắng rõ; học loại cảnh nào giữ chân / đuổi người xem cho agent Sản xuất; Du chỉnh bằng /nhac, /giong, /nhip, /chu. |
| `src/learning.py` | **Bộ nhớ tự học** (bảng `learning_events` + `data/learned.yaml`): lỗi các cổng code bắt được (phân loại, Biên kịch và Sản xuất đọc "lỗi hay mắc 14 ngày" của chính mình), luật Du dạy qua Telegram, sở thích người xem (kiểu mở đầu / mảng / dạng video giữ chân tốt), kịch bản Du đã duyệt làm mẫu nhịp kể. Xem mục "Tự học" bên dưới. |
| `deploy/` | Script cài VM + file systemd (lịch mỗi sáng, báo cáo Chủ nhật, bot chờ duyệt). |
| `src/review.py`, `src/bot_commands.py` | **Bước Du duyệt + xuất bản đa nền tảng** (YouTube, Facebook, Instagram, TikTok, Naver Clip; lồng giọng thật qua voice note Telegram) và xử lý các lệnh `/...` trên Telegram. |
| `src/tk_insights.py`, `src/ig_insights.py` | **Agent TikTok & Instagram** (kênh Hàn, Chủ nhật): đo lượt xem Reels/TikTok, tiến độ Creator Rewards, học sở thích người xem từng nền tảng. |
| `src/publish/naver.py`, `src/publish/music_rights.py` | **Gói đăng Naver Clip** (tự ngưng khi đủ chỉ tiêu tháng) và **phân quyền nhạc nền theo nền tảng** (nhạc thư viện YouTube chỉ phát trên YouTube; bài tự tạo Google Lyria phát mọi nền tảng). |
| `src/audio/lyria.py`, `src/gemini_paid.py` | **Kho nhạc nền tự tạo Google Lyria** và lớp điều phối khoá trả phí có trần ngày/tháng (tín dụng trả trước \$10/tháng của Google AI Pro, không tự trừ thẻ). |
| `src/craft_claims.py` | Danh mục giả thuyết 5 nền tảng (`CLAIMS`) của agent Học nghề YouTube & mạng xã hội. |
| `docs/HISTORY.md` | Nhật ký vận hành & số đo thực tế chi tiết từng ngày (tách từ `CLAUDE.md`). |
| `src/publish/metadata.py` | Tiêu đề / mô tả / hashtag: LLM đề xuất, code ép giới hạn YouTube, soát số và đơn vị tỷ lệ trong tiêu đề, tự gắn nguồn + khai báo AI. |
| `src/publish/youtube.py`, `src/publish/yt_quota.py` | Cấp quyền OAuth + upload YouTube (resumable) và bộ đếm hạn mức YouTube Data API dùng chung hai kênh. |
| `tests/`, `tools/check_public_safety.py` | Hơn 750 unit test offline (`python -m unittest discover -s tests -t .`) + công cụ quét chống lộ khoá/token cho repo công khai. |
| `src/utils.py` | Chuẩn hóa tiêu đề (giữ chữ Hàn & chữ "đ"), đo độ giống (Jaccard), móc JSON từ câu trả lời LLM. |

## Hiện trạng & các hạng mục mở rộng tiếp theo (cập nhật 01/12/2026)
- **Hai kênh đang chạy tự động trên VM:** kênh tiếng Việt (*"Thế giới qua con số"*, 1 Short/ngày + Facebook Reels + bài ảnh 4:5) và kênh tiếng Hàn (*"숫자세계"*, 2 Shorts/ngày + Facebook Reels + Instagram Reels + hộp thư TikTok + bài ảnh 4:5 + gói Naver Clip).
- **Kiểm chứng nguồn thứ hai (`src/second_source.py`):** tự động đối chiếu số liệu World Bank (cả Việt và Hàn) với chuỗi độc lập trên Our World in Data, và tìm nguồn độc lập qua Google Search grounding cho video bài báo.
- **Bản đồ dựng bằng code:** đã có châu Á, thế giới (góc nhìn Việt Nam có Hoàng Sa/Trường Sa; góc nhìn Hàn Quốc có 독도/동해), 17 tỉnh/thành Hàn Quốc (`시도`), 228 quận/huyện Hàn Quốc (`시군구`, kèm số liệu KOSIS mới công bố trong 24h; ranh giới geoBoundaries CC BY 3.0 — mô tả video tự ghi công) và 34 tỉnh, thành phố Việt Nam sau sáp nhập 2025 (Hoàng Sa, Trường Sa cùng màu tỉnh sở hữu) kèm nguồn Cục Thống kê (GSO, `src/sources/gso.py`).
- **Giọng đọc & nhạc nền:** Gemini 3.8 TTS qua Interactions API kèm chỉ đạo giọng (cả bài trong 1 lượt gọi + hỗ trợ Du trả lời bằng voice note trên Telegram để lồng giọng thật 1 chạm); kho nhạc kết hợp YouTube Audio Library và nhạc không lời tự tạo bằng Google Lyria (`src/audio/lyria.py`).
- **Video dài 16:9 hằng tuần (`src/longform.py`):** đã hoàn thiện cả phần mở đầu và hình thu nhỏ tự dựng, hiện tạm dừng (`longform.paused: true`) chờ kênh vượt 300 người đăng ký hoặc có Short đạt 10.000 lượt xem để tiết kiệm hạn mức API.

## Giai đoạn 4 — duyệt và đăng

```bash
python -m src.assemble 6        # dựng bản phát hành output/final_6.mp4
python -m src.review send 6     # kiểm định -> viết tiêu đề/mô tả -> gửi Telegram kèm nút
python -m src.review listen     # chạy nền, chờ Du bấm ✅ Duyệt đăng / ❌ Loại
```

Vòng đời video (bảng `videos`): `pending_review → approved → published` hoặc `→ rejected`.
Không có đường nào tới bước đăng mà không qua nút ✅. Bấm trùng hai lần cũng chỉ đăng một lần.
Trả lời (reply) tin nhắn video để ghi chú/lý do loại (Biên kịch đọc 5 nhận xét gần nhất); gửi link
YouTube để lưu lại cho agent Phân tích. Dạy luật lâu dài: **/hoc** `<luật>`, xem: **/luat**, bỏ: **/quen** `<số>`.

### Tự học (`src/learning.py`, từ 19/11/2026)

Bốn vòng học. Mọi thứ học được nằm ở **dữ liệu** (bảng `learning_events`, `data/learned.yaml`) — không
tự sửa code, và **không bao giờ nới cổng kiểm chứng nào**: học chỉ đổi lời dặn trong prompt và thứ tự ưu tiên.

| Vòng | Học từ | Dùng vào đâu |
|---|---|---|
| Lỗi của chính mình | Mỗi lỗi cổng code bắt (đọc bảng, hook "Vì sao", điểm phần trăm, biểu đồ bịa số…) được phân loại | Biên kịch / Sản xuất đọc 5 lỗi hay mắc nhất 14 ngày qua của **chính mình**, kèm ví dụ thật |
| Du | ✅/❌, nhận xét khi reply video, luật dạy bằng `/hoc` | Biên kịch đọc mọi luật + 5 nhận xét gần nhất |
| Người xem | Agent Phân tích (Chủ nhật): kiểu mở đầu / mảng / dạng video nào giữ chân tốt — co về trung bình khi ít video, thưởng cái ít được thử (kiểu UCB) | daily xếp ứng viên; máy chọn hook phân thắng thua giữa các phương án ngang điểm luật |
| Video tốt | Kịch bản Du đã duyệt mà vẫn qua mọi cổng hiện tại | Biên kịch xem làm mẫu nhịp kể (cấm chép câu chữ) |

```bash
python -m src.learning              # xem hệ thống đang "nhớ" gì
python -m src.learning --backfill   # một lần khi bật: nạp lỗi đã lưu trong hồ sơ kiểm chứng 14 ngày qua
```

Bộ nhớ hỏng (file lỗi, bảng thiếu) thì agent chạy như chưa học gì — không chặn dây chuyền. Báo cáo tuần
có mục "🧠 Tự học" (tỷ lệ kịch bản đạt cổng tuần này so với tuần trước, lỗi hay gặp, luật Du đã dạy).

### Học cách dựng (`src/style.py`, từ 19/11/2026)

Mỗi video mới được gán một tổ hợp "núm vặn", mỗi núm 3 mức quanh tâm khung (bảng `video_styles` ghi mức
được gán và giá trị thật đã dùng). Không đụng bộ nhận diện kênh (màu, font, logo) hay cổng Kiểm định nào.

| Núm | Khung ban đầu | Giới hạn cứng | Áp dụng ở |
|---|---|---|---|
| Tốc độ đọc | ×1,00 / ×1,05 / ×1,10 | ×1,00–×1,12, video không ngắn hơn 45 giây | `assemble` (atempo) |
| Nhạc nền | −3 / 0 / +3 dB | −9…+6 dB | `assemble` (trộn nhạc) |
| Nhịp đổi cảnh | tối đa 2 / 2,5 / 3 giây mỗi hình (từ 20/11) | 2–5 giây | `produce` (agent Sản xuất, tách câu dài) |
| Cỡ phụ đề | 80 / 88 / 96 px | 72–96 px | Remotion (`Captions.tsx`) |
| Độ dài video (từ 20/11) | tối đa 30 / 40 / 50 giây | 30–60 giây | `main` (Biên kịch viết theo độ dài được gán), `assemble` |

- **Chủ nhật** agent Phân tích so % thời lượng được xem giữa các mức; video nào dùng khác mức được gán
  (giọng hôm đó chậm phải đọc nhanh hơn, kho nhạc trống, Remotion lùi về Manim) không tính cho núm đó.
- **Lần gán sau** dùng Thompson sampling: mức tốt được chọn nhiều hơn, mức ít dữ liệu vẫn được thử.
- **Tự phát triển:** mức bên cạnh thắng rõ (≥ 4 video, hơn ≥ 0,3 độ lệch chuẩn) thì khung dời một nấc về phía đó.
- **Loại cảnh:** loại cảnh nào làm người xem rời đi nhanh / giữ chân tốt, cảnh mở đầu dạng nào giữ người xem
  qua vài giây đầu → lời dặn agent Sản xuất. Lỗi Kiểm định cũng vào bộ nhớ (chữ tràn, hình lệch lời → lời
  dặn; khung đen, âm lượng, Remotion lỗi → báo cáo tuần là "lỗi phía code").
- **Du chỉnh qua Telegram:** `/giong nhanh|cham`, `/nhac to|nho`, `/nhip nhanh|cham`, `/chu to|nho` dời khung
  một nấc (gõ có dấu cũng được) — việc tự dời khung không bao giờ đi ngược phía Du đã chê. `/kieu` xem đang
  thử gì, `/kieu tat|bat` tạm dừng / thử tiếp. Tắt hẳn: `style.experiments: false` trong `config/channel.yaml`.

```bash
python -m src.style              # khung đang thử, mức nào đang dẫn, điều người xem cho thấy theo loại cảnh
```

### Agent Cộng đồng và agent Tăng trưởng (từ 19/11/2026)

Hai agent nhìn **cả kênh** thay vì từng video. Không tự đăng gì: câu trả lời bình luận chỉ được đăng khi Du
bấm **✅ Đăng trả lời** ở tin Telegram của bình luận đó (Du đồng ý 19/11/2026; cần quyền `youtube.force-ssl`
— cấp một lần bằng `/capquyen`, tích hết các quyền). Muốn đăng câu khác: trả lời tin đó bằng câu của Du,
bot hỏi lại rồi mới đăng.

- **Cộng đồng** (`python -m src.community`, daily gọi mỗi sáng nếu `community.enabled`; `--dry-run` để
  xem thử): bình luận mới → phân loại (câu hỏi / đề xuất chủ đề / báo sai số liệu / góp ý / khen / khác) →
  tin tóm tắt + mỗi bình luận cần xử lý một tin có nút ✅ / ❌ (báo sai số liệu gửi trước). Câu hỏi kèm nháp
  trả lời chỉ dùng số trong bảng của video (code soát từng con số). Đề xuất chủ đề → link video đã có,
  hoặc xếp hàng ưu tiên, hoặc danh sách mong muốn nếu kênh chưa có nguồn số liệu. Đọc bằng `YOUTUBE_API_KEY`.
- **Tăng trưởng** (`python -m src.growth` xem lần đo gần nhất; chạy trong lượt Phân tích Chủ nhật):
  người đăng ký, lượt xem / giờ xem tách Shorts và video dài, tiến độ YPP (`growth.ypp`), mục tiêu mỗi tuần.
  Học video nào kéo người đăng ký (gộp vào điểm sở thích người xem). Video đột biến (lượt xem mỗi ngày
  ≥ 2,5× trung vị, ≥ 300 lượt) → ưu tiên mảng + dạng của nó 10 ngày, xếp hàng làm tiếp chỉ số đó.
- **Telegram:** `/chude <từ khoá>` (Du yêu cầu làm sớm một chủ đề — khớp với chỉ số kênh đang có),
  `/kenh` (tình trạng kênh lần đo gần nhất), `/youtube` (YouTube phân phối kênh thế nào + tin YouTube gần nhất),
  `/kenhlon` (sổ tay học từ kênh lớn), `/kenhlon them @tên` (thêm kênh muốn học), `/hocnghe` (agent Học nghề YouTube
  đã học gì + kênh đang lên), `/hocnghe them <link>` (gửi video YouTube / bài viết muốn đội agent học — đọc ngay).
- **Hiểu YouTube / Tin YouTube** (từ 20/11/2026, trong lượt Phân tích Chủ nhật): xem bảng cấu trúc ở trên.
  Chạy riêng: `python -m src.yt_insights` (lần đo gần nhất), `python -m src.yt_news --dry-run`.
- **Học nghề YouTube / Kênh đang lên** (từ 29/11/2026, trong lượt Phân tích Chủ nhật): `python -m src.yt_craft --show`
  (bảng đồng thuận), `python -m src.yt_craft --dry-run`, `python -m src.analysis.rising --show`. Thêm nguồn: mục
  `yt_craft` / `rising` trong file cấu hình kênh; thêm điều cần kiểm: `CLAIMS` trong `src/yt_craft.py`.

Hai chế độ đăng, đổi ở `config/channel.yaml` → `publish.youtube.mode`:

- **`api` (Du chốt 12/11/2026):** sau khi Du bấm ✅, bot tự upload, hẹn công khai lúc 19:00 giờ Việt Nam
  (`publish_time_local`), khai báo nội dung AI (`containsSyntheticMedia`). Chưa cấp quyền YouTube thì bot
  tự lùi về gửi gói để Du tự đăng lần đó, kèm lời nhắc.
- **`manual`:** sau khi duyệt, bot gửi file gốc + tiêu đề/mô tả chạm-để-copy; Du tự đăng bằng app.

### Đăng tự động qua API — làm một lần

1. https://console.cloud.google.com → tạo project (vd "the-gioi-qua-con-so") → *APIs & Services → Library*:
   bật **YouTube Data API v3** và **YouTube Analytics API**.
2. *OAuth consent screen* (Google Auth Platform): loại **External**, điền tên app + email; thêm chính
   tài khoản Google của Du vào *Test users*. Sau đó ở *Audience* bấm **Publish app → In production**
   (để Testing thì token chết sau 7 ngày; app chưa xác minh vẫn dùng được cho chính mình, chỉ hiện
   cảnh báo "Google chưa xác minh" lúc cấp quyền → bấm *Advanced → Go to ...*).
3. *Clients → Create client* → loại **Desktop app** → lấy *Client ID* và *Client secret*.
4. Điền `YT_CLIENT_ID`, `YT_CLIENT_SECRET` vào `.env` trên **laptop và VM** (không commit).
5. Trên laptop: `python -m src.publish.youtube auth` → trình duyệt mở ra → đăng nhập → **chọn đúng kênh
   Brand Account "Thế giới qua con số"** → cho phép. Kiểm tra: `python -m src.publish.youtube whoami`.
6. Chép token lên VM: `scp .secrets/youtube_token.json <vm>:video-agents/.secrets/`
   (thư mục `.secrets/` không vào git).
**Gia hạn quyền (12/11: app đang ở Testing vì Production đòi trang chủ + chính sách quyền riêng
tư):** token sống 7 ngày. Bot nhắc trước 1 ngày; Du gửi **/capquyen** cho bot → mở link trên điện
thoại → cho phép → chép địa chỉ `http://127.0.0.1:8765/?...` (trang báo không kết nối được — đúng
vậy) gửi lại bot → bot trên VM tự lưu token mới. Không cần laptop.

**Video hẹn giờ:** quá giờ hẹn 30 phút, bot hỏi YouTube chế độ hiển thị thật; vẫn riêng tư (bị khoá
vì chưa audit) thì báo Du vào Studio bấm Công khai.

7. **Audit của YouTube API:** theo tài liệu của Google, video upload từ project API **chưa qua audit**
   bị khoá ở chế độ **riêng tư**. Trước khi audit xong: bot vẫn upload (đỡ việc tải file + gõ chữ), báo
   rõ chế độ hiển thị thực tế, Du chỉ cần vào YouTube Studio bấm Công khai. Nộp đơn audit tại
   https://support.google.com/youtube/contact/yt_api_form (mất vài tuần, cần mô tả app + chính sách
   riêng tư). Audit xong thì video tự công khai theo giờ hẹn.

### Đẩy lên TikTok (bản nháp vào hộp thư)

Sau khi Du bấm ✅, ngoài YouTube bot còn đẩy video vào **hộp thư TikTok** (`src/publish/tiktok.py`,
Content Posting API, quyền `video.upload`) và gửi chú thích chạm-để-copy. Du mở TikTok → Hộp thư →
hoàn tất, bật "Nội dung do AI tạo", đăng. Không dùng Direct Post: app chưa audit thì bài đăng thẳng
bị khoá riêng tư, và đăng thẳng đòi giao diện xác nhận riêng.

Kết nối: gửi **/tiktok** cho bot → mở link → cho phép → TikTok chuyển về
`site/tiktok-callback.html` (trang tĩnh trên GitHub Pages, chỉ hiện mã) → bấm Sao chép → dán vào
bot. Token truy cập 2 giờ, refresh token 180 ngày, tự làm mới (token xoay vòng: luôn lưu token mới).

Cấu hình app TikTok: Platform **Web**, Website/Terms/Privacy = 3 trang của site (URL prefix đã xác
minh bằng file chữ ký); **Login Kit** redirect URI = `https://cquangdu-work.github.io/thegioiquaconso/tiktok-callback.html`;
**Content Posting API** chỉ quyền `video.upload` (tắt Direct Post); bỏ mọi sản phẩm/quyền khác.
**Chạy bằng Sandbox, KHÔNG nộp duyệt** (chốt 17/11/2026): tài khoản kênh là Target user của
Sandbox, bot đẩy bản nháp vào hộp thư và bài Du tự đăng từ đó hiện công khai bình thường (đã
kiểm). Quy định duyệt app của TikTok không nhận app dùng riêng/cá nhân, nên đừng nộp; bản
Production chỉ cần cho Direct Post. Đoạn mô tả app (đúng sự thật, giữ để tham khảo):

> Thế giới qua con số uploader is a private tool used only by the owner of the Thế giới qua con số channel (a Vietnamese data-explainer channel) to send the channel's own videos to its own TikTok account. Login Kit (user.info.basic): the owner opens the authorization link sent by the channel's private Telegram bot, logs in with the channel's TikTok account and grants access. TikTok redirects to https://cquangdu-work.github.io/thegioiquaconso/tiktok-callback.html, which only displays the code for the owner to paste back to the bot; our server exchanges it for tokens. user.info.basic only shows which account is connected. Content Posting API (video.upload): after the owner approves a finished video in Telegram, the server uploads it (FILE_UPLOAD) to the owner's TikTok inbox as a draft. The owner opens TikTok, adds the caption, turns on the AI-generated content label and publishes manually. No Direct Post, no other users.

### Đăng lên Facebook Reels (từ 20/11/2026)

Sau khi Du bấm ✅, bot còn đăng video lên **Trang Facebook của kênh** dạng Reel (`src/publish/facebook.py`,
Reels Publishing API: khởi tạo → tải file lên `rupload.facebook.com` → đăng), hẹn **cùng giờ với
YouTube** (19:00 giờ Việt Nam), bật nhãn AI của Meta (`is_ai_generated`, vì giọng đọc là AI), chú thích
= tiêu đề + mô tả YouTube bỏ `#Shorts`. Mỗi video một lần; lỗi thì có nút 🔁 Thử lại Facebook; video
dài hơn 90 giây (giới hạn Reels qua API) và video dài 16:9 hằng tuần không đăng. Cấu hình:
`publish.facebook` trong `config/channel.yaml` (`video_state`: SCHEDULED / PUBLISHED / DRAFT).

Vì sao Facebook: là mạng xã hội lớn nhất Việt Nam; chương trình Kiếm tiền từ nội dung của Facebook
tính cả Reels, có Hàn Quốc (nơi Du cư trú) trong danh sách nước, theo lời mời, cần ~15 Reels/tháng
trên ≥ 10 ngày — dây chuyền hằng ngày đủ.

Kết nối (một lần, Du làm):
1. Tạo **Trang Facebook** cho kênh (từ tài khoản Facebook cá nhân).
2. developers.facebook.com → tạo app, để chế độ **Development** (app chỉ đăng lên Trang của chính
   người tạo app nên không cần Meta duyệt). Chép App ID / App Secret vào `.env` trên VM:
   `FACEBOOK_APP_ID`, `FACEBOOK_APP_SECRET`, rồi khởi động lại `video-agents-review.service`.
3. Graph API Explorer → chọn app → Get User Access Token với `pages_show_list`,
   `pages_read_engagement`, `pages_manage_posts` → chọn Trang của kênh.
4. Gửi bot `/facebook <token>`: bot đổi sang token dài hạn, lấy **page token không hết hạn**, lưu ở
   `.secrets/facebook_token.json` (chỉ trên VM) và xoá tin chứa token. `/facebook` (không kèm token)
   xem Trang đang kết nối + hướng dẫn. Kiểm tra: `python -m src.publish.facebook whoami`.
   Tích thêm `read_insights`, `pages_read_user_content`, `pages_manage_engagement` để agent Facebook đọc
   số liệu / bình luận và đăng trả lời (chỉ khi Du bấm ✅); thiếu thì phần đó tự nghỉ.

#### Agent Facebook (`src/fb_insights.py`, Chủ nhật, từ 20/11/2026)

Trong lượt Phân tích Chủ nhật, chỉ đọc:
- **Đo** từng Reel (lượt phát, người tiếp cận, thời gian xem TB, người theo dõi mới nhờ Reel, cảm xúc,
  bình luận + chia sẻ, % còn xem ở 1/4 video) vào bảng `fb_stats`, và cả Trang (người theo dõi + chênh
  lệch theo tuần, 28 ngày: lượt xem, theo dõi mới / bỏ theo dõi).
- **Nhịp đăng cho Kiếm tiền từ nội dung**: số Reels / số ngày đăng trong 30 ngày so với 15 / 10.
- **Tự học**: sở thích người xem Facebook (kiểu mở đầu / mảng / dạng video, cùng thuật toán với YouTube,
  daily cộng nửa trọng số); Reel đột biến -> ưu tiên mảng + dạng đó; **giờ đăng**: mỗi Reel hẹn vào một
  khung trong `publish.facebook.slots` (12:00 / 19:00 / 21:00 giờ VN), khung có nhiều lượt phát/ngày được
  chọn nhiều hơn (Thompson sampling) — để một giờ là tắt thử nghiệm.
- **So với YouTube**: cùng video, Facebook được bao nhiêu lần lượt xem YouTube.
- Bình luận trên Reels đi qua **agent Cộng đồng** (cùng thẻ ✅ Đăng / ❌ Bỏ), tin chính thức của Meta qua
  **agent Tin YouTube**. Xem nhanh: `/facebook` trên Telegram hoặc `python -m src.fb_insights`.

## Chạy hằng ngày

```bash
python -m src.daily --dry-run     # xem sẽ chọn kịch bản nào, chạy bước nào (không chạy gì)
python -m src.daily --skip-ideas  # dùng kịch bản đã có trong DB
python -m src.daily               # cả dây chuyền: ý tưởng -> kịch bản -> video -> gửi duyệt
```

Cách chọn kịch bản: đã qua Kiểm chứng, chưa gửi duyệt, không quá `daily.max_script_age_days` ngày;
ưu tiên cái đã dựng xong video, rồi tới điểm Biên tập cao. Mỗi ngày `daily.videos_per_day` video;
chạy lại trong ngày không làm dư. Kịch bản dựng hỏng 2 lần thì bị bỏ qua. Log: `logs/daily_<ngày>.log`.

Mỗi ngày (tính theo giờ Hàn) đúng một lượt `daily` được phép chạy tại một thời điểm (`data/daily.lock`).

### Cổng chất lượng trước khi tốn công dựng

- **Kịch bản phải đủ dài và đủ số:** `daily.min_script_words` (125 từ ≈ 37 giây) và
  `daily.min_script_numbers` (4 con số). Ngay khâu viết, kịch bản hụt chuẩn bị giữ ở `draft`
  và dây chuyền viết ý tưởng kế tiếp (`daily.extra_script_tries`).
- **Độ dài kịch bản tính từ tốc độ đọc đo thật:** `pacing.words_per_second` = 3,4 →
  45–60 giây (Du chốt 19/11/2026) cần 153–204 từ. Đổi giọng (`TTS_VOICE`) thì đo lại con số này.
  Giọng hôm đó chậm thì `assemble.fit_tempo` đọc nhanh lên tối đa 1,12 lần cho vừa 60 giây.
- **15 giây đầu và câu kết (từ số liệu giữ chân người xem):** `story.opening_problems` chặn câu
  định nghĩa và hai câu liền nhau không có số ở cảnh 2–5; `story.ending_problem` đòi câu kết quay
  lại con số của câu mở đầu. Bảng số có sẵn "Điểm nhấn" và "Cách nói dễ hình dung" do code tính
  (`datatable.story_beats`, `relatable_line`) để model có chuyện thật mà kể thay vì tự chế câu
  giải thích; câu nêu nguyên nhân mà bảng số không nói bị chặn (`claims.cause_claims`).
- **Mọi con số trong lời đọc phải có trong bài nguồn:** agent Kiểm chứng (LLM) chỉ soát các
  "claims" Biên kịch tự khai, nên `crew.unsourced_numbers()` đối chiếu bằng code từng con số
  với toàn văn bài nguồn. Thiếu căn cứ thì trả về viết lại một lần; vẫn còn thì kịch bản ở
  lại `draft`. (Đã bắt được câu mở đầu tự chế "Sai lầm 99% người ăn chay mắc phải...".)
- **Ý tưởng không đọc được bài nguồn bị loại trước khi chấm điểm** (ví dụ bài Reddit bị chặn).
- **Ý tưởng từ bảng số liệu phải được kể thành chuyện:** Biên kịch nhận thêm luật riêng
  (`crew.DATA_STORY`), và kịch bản nhắc quá 5 mốc năm bị trả lại — biểu đồ đã vẽ cả chuỗi năm,
  lời đọc không đọc lại bảng.
- **Đạo diễn đồ họa được dùng số của dữ liệu nguồn** để vẽ biểu đồ (lời đọc không cần đọc hết
  từng điểm), vẫn qua cổng chống bịa số; hai con số cùng đơn vị của hai đối tượng thì thành một
  cảnh so găng.
- **Lời đọc được gỡ hashtag, emoji, đuôi "| tên kênh"** trước khi tới giọng đọc.

### Giọng đọc và quota

- **Đọc gộp:** `src/audio/batch.py` gửi cả bài trong **một** lần gọi TTS, Whisper cho mốc từng từ,
  code dóng với kịch bản để tìm chỗ ngắt câu rồi cắt vào giữa khoảng lặng thật. Hai câu model
  đọc liền một hơi thì giữ chung một đoạn giọng (hai cảnh hình chia nhau thời lượng). Chỗ nào
  không chắc thì chỉ câu đó được đọc lẻ. Tắt: `TTS_BATCH_WORDS=0`.
- **Một câu trải nhiều cảnh hình:** spec ghi cùng một `voice` ở các cảnh liền nhau, `assemble`
  đọc một lần rồi chia thời lượng (`voice_groups`, `audio_runs`).
- **Giọng đã đọc được giữ lại** trong `data/render/audio_<id>/` kèm dấu vân tay lời đọc
  (`voice.sha1`): chạy lại không tốn quota; spec đổi thì giọng cũ tự bị xoá.
- **Hết quota không tính là kịch bản hỏng:** `tts.py` đọc lý do trong lỗi 429 (quota phút: chờ
  đúng số giây API báo; quota ngày: nhảy sang `TTS_MODEL_FALLBACKS`). Hết sạch thì `assemble`
  thoát mã 75, `daily` báo "tạm dừng" qua Telegram, lượt chạy bù 17:40 làm tiếp. Quota ngày của
  Gemini hồi lúc nửa đêm giờ Thái Bình Dương (16–17h giờ Hàn).

### Kiểm định (`python -m src.qc <id>`)

Sáu phép kiểm, đạt hết mới gửi Telegram: độ dài 45–95 giây, không khung đen, âm lượng quanh
-16 LUFS, chất liệu đủ giấy phép, **lời đọc khớp kịch bản** (số từ Whisper nghe được so với số từ
kịch bản — bắt video đọc lặp/đọc cụt), và **model nhìn ảnh** soát 6 khung rải đều. Model nhìn ảnh
chỉ được báo 3 loại lỗi (sai số, ngược nghĩa, tràn khung), lỗi sai số được code đối chiếu lại,
nghi lỗi thì hỏi lại lần hai; nó sập thì không chặn video nhưng ghi rõ số cảnh chưa soát.

## Triển khai lên VM Oracle

Chuyển code bằng git qua SSH (không cần GitHub):

```bash
# trên VM (một lần)
git init --bare ~/video-agents.git
# trên laptop
git remote add vm ssh://<user>@<ip-vm>/~/video-agents.git
git push vm master
scp .env <user>@<ip-vm>:~/           # file bí mật không nằm trong git -> chép riêng
scp data/pipeline.db <user>@<ip-vm>:~/
# trên VM
git clone ~/video-agents.git ~/video-agents && cd ~/video-agents
mv ~/.env . && mv ~/pipeline.db data/
bash deploy/setup_vm.sh              # kiểm RAM, cài gói, venv Python 3.13 (uv) + Node 24 riêng cho Remotion, cài systemd; hỏi trước mỗi lệnh sudo
```

Script không tự bật lịch chạy; nó in ra 3 lệnh để thử tay rồi mới bật. Cập nhật code về sau:
`git push vm master` trên laptop, `git pull` trên VM, rồi `systemctl --user restart video-agents-review`.

Bốn unit: `video-agents-daily` (06:00 giờ Hàn, cả dây chuyền), `video-agents-daily-retry`
(17:40, chỉ làm khi sáng chưa gửi được video — thường do hết quota giọng đọc),
`video-agents-weekly` (Chủ nhật 21:00, agent Phân tích), `video-agents-review` (bot chờ nút
bấm, chạy suốt). Xem lịch: `systemctl --user list-timers`.

DB chính thức nằm trên VM (`~/video-agents/data/pipeline.db`); DB trên laptop chỉ để thử.

### Kênh thứ hai: tiếng Hàn (từ 20/11/2026)

Cùng bộ code, mỗi kênh một file cấu hình (`config/channel.yaml` = kênh Việt, `config/channel_ko.yaml` = kênh
Hàn "숫자세계"), chọn bằng biến `CHANNEL_CONFIG` trong `.env` (không đặt = kênh Việt). `src/lang.py`
quyết định ngôn ngữ: kiểu viết số (1.234,5 / 1,234.5), số lớn (triệu / 만·억), trợ từ tiếng Hàn, tên nước
(`assets/geo/names_ko.json`), cổng kiểm tra câu chữ (`src/claims_ko.py`), phông chữ và chữ trên hình (Remotion
đọc `props.lang`). Tin duyệt của kênh Hàn kèm bản dịch tiếng Việt.

```bash
# trên VM, trong thư mục kênh Việt
bash deploy/setup_ko.sh     # tạo ~/video-agents-ko (clone, .env riêng, dùng chung venv/node_modules/nhạc), cài unit -ko
# điền TELEGRAM_BOT_TOKEN của bot MỚI vào ~/video-agents-ko/.env, rồi:
systemctl --user enable --now video-agents-ko-review.service      # gửi /capquyen cho bot mới, chọn kênh Hàn
systemctl --user enable --now video-agents-ko-daily.timer video-agents-ko-daily-retry.timer video-agents-ko-weekly.timer
# sau mỗi lần đẩy code:
git -C ~/video-agents-ko pull --ff-only && systemctl --user restart video-agents-ko-review
```

Chạy thử một lệnh như kênh Hàn trên laptop: `CHANNEL_CONFIG=config/channel_ko.yaml python -m src.main ...`.

## Agent Phân tích (hằng tuần)

```bash
python -m src.analysis.weekly --dry-run     # in báo cáo từ số liệu đã lưu, không gọi mạng
python -m src.analysis.weekly               # đo + phân tích + báo cáo Telegram
```

- **Nguồn số liệu:** đã cấp quyền OAuth (`python -m src.publish.youtube auth`) thì lấy được % xem trung bình
  và đường giữ chân; chưa cấp thì chỉ có lượt xem/thích/bình luận công khai (qua `YOUTUBE_API_KEY`).
  Video phải có link trong DB: đăng tay thì gửi link vào Telegram cho bot.
- **Điểm rời đi:** chỗ rớt mạnh nhất sau 3 giây đầu được quy ra đúng cảnh (template + lời đọc) trong spec.
- **Trọng số Biên tập:** chỉ chỉnh khi có từ 10 video đủ 3 ngày tuổi, tương quan hạng từ 0.5 trở lên,
  mỗi tuần nhích 0.1, kẹp trong 0.5–2.5. Ít video thì báo cáo ghi rõ "chưa chỉnh".
- **Bài học:** từ 3 video trở lên, LLM rút tối đa 5 bài học; Biên kịch đọc chúng ở lần viết sau.
- Mọi thứ học được nằm trong `data/learned.yaml` (không nằm trong git). Xoá file = quay về cấu hình gốc.
