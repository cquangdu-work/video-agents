# render-web — engine dựng hình bằng Remotion (mặc định từ 16/11/2026)

Python vẫn quyết định mọi thứ quan trọng (số liệu từ bảng gốc, mốc thời gian từ giọng đọc +
Whisper, chữ phụ đề từ kịch bản). Python ghi một file JSON "props" (khuôn ở `src/types.ts`),
Remotion chỉ vẽ theo. Cầu nối phía Python: `src/render/web.py` (`build_story` dịch spec của
`src/produce.py` sang props — KHÔNG đổi gì phía Biên kịch/Sản xuất).

`src/assemble.py` dùng engine này khi `config/channel.yaml` có `render.engine: web`; lỗi gì cũng
tự lùi về Manim. Chạy thử không đè video và `props.json` phát hành:
`python -m src.assemble <id> --out data/tmp/x.mp4`.

## Các mẫu chung
| template / kind | cảnh Remotion |
|---|---|
| `statement` | chữ hiện từng từ, số/viết tắt tô vàng, icon theo từ khoá (`ICON_KEYWORDS` / `ICON_KEYWORDS_KO`), 3 bố cục xoay vòng; giữ biểu đồ chính ở nửa dưới khi đã vẽ |
| `orbit` | câu bài báo có ≥ 3 khái niệm cụ thể tự nâng thành sơ đồ vệ tinh, mỗi biểu tượng bật ra đúng mốc từ Whisper |
| `big_number` | số bật lên + cờ; mốc năm viết liền ("2020"); tỷ lệ dân số % -> lưới 100 hình người; "x / 100 dân" -> người + đồ vật |
| `versus` | hai cờ, hai số thật, cột so độ cao (hoặc gắn vào điểm số liệu của `ChartWorld`) |
| `bar_chart` | có cờ; xen kẽ thanh ngang / cột đứng trong cùng video (chống "nội dung theo mẫu") |
| `percent` | vòng tròn phát sáng |
| `line_chart` | **biểu đồ chính** (`ChartWorld`): sống xuyên các cảnh, ngoặc đo khoảng cách năm cuối (`gap_of`), thu xuống nửa dưới khi cảnh khác nói đúng một điểm số liệu |
| `map` | bản đồ châu Á, thế giới, 17 tỉnh/thành Hàn (`kr`), 228 quận/huyện Hàn (`kr_sgg`) và cảnh định vị nước cho bài báo (`locator`): hình học do `src/render/web_map.py` tính (Hoàng Sa + Trường Sa + ô Biển Đông ở kênh Việt; 독도 + 동해 + ô bán đảo Hàn/Seoul ở kênh Hàn), camera zoom điểm nhấn giây đầu (`focusOrigin`) rồi thu mượt về toàn cảnh trước 60% cảnh |
| `bar_race` | cuộc đua có cờ, thanh trượt đổi chỗ, nhãn "↑ vượt …" ở chặng nước tâm điểm vượt lên; số trên thanh luôn là số thật của năm đang hiện |
| `line_solo` / `clip` | biểu đồ riêng chỉ sống trong cảnh đó; số liệu hỏng mới dựng Manim lồng vào (`clip`) |

Ngoài ra:
- **3 bảng sắc độ nền tối theo chủ đề** (`config/brand.yaml` `palettes`: `default` / `nature` / `demography`) giúp các video khác chủ đề không bị trùng một màu nền cố định.
- **Thẻ phát hiện (`FindingCard`)** ở cuối video kèm lời mời theo dõi; âm thanh cắt khoảng lặng cuối (`trim_tail`) để phát lặp liền mạch.

## Cài
```bash
cd render-web && npm ci          # máy mới. Laptop: Node 24. VM: Node 24 RIÊNG ở ~/.local/node24 (khai
                                 # REMOTION_NODE_DIR trong .env; Node 20 hệ thống để nguyên cho dịch vụ khác)
npx remotion browser ensure      # tải Chrome Headless Shell (VM ARM64 có bản riêng)
```

## Cấu trúc
- `src/Story.tsx` — ghép nền, các cảnh theo thời gian, phụ đề, thẻ phát hiện, logo góc, âm thanh hiệu ứng.
- `src/Wide.tsx`, `src/WideIntro.tsx`, `src/Thumb.tsx`, `src/BrandArt.tsx` — video dài 16:9, hình thu nhỏ, bộ ảnh bìa kênh.
- `src/scenes/` — `Generic.tsx`, `MapRace.tsx`, `Orbit.tsx`, `Isotype.tsx`, `HeroLine.tsx`, `Network.tsx`, `Intro.tsx`.
- `src/components/` — `Background`, `Captions`, `ChartWorld`, `FindingCard`, `Icons`.

## Luật bất biến
- Nhãn trên hình chỉ hiện **số thật trong bảng** (`lastKnown`), không chạy số đếm giả ở khung giữa chừng.
- Bản đồ kênh Việt luôn có Hoàng Sa, Trường Sa; bản đồ kênh Hàn luôn có 독도, 동해 (có unit test chốt chặn).

## Giấy phép chất liệu
- Remotion: miễn phí cho cá nhân / công ty ≤ 3 người (https://www.remotion.dev/docs/license).
- Font Be Vietnam Pro & Noto Sans KR: SIL OFL (`@remotion/google-fonts`).
- Icon: lucide-react (ISC). Cờ: flag-icons (MIT, `public/flags/LICENSE-flag-icons.txt`).
- Âm thanh hiệu ứng (`public/sfx`) và hạt nhiễu (`public/grain.png`): tự tổng hợp bằng code.
