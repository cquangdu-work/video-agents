# Khảo sát nguồn GRDP cho dạng video "một tỉnh/vùng ngang cả một nước" (05/12/2026)

Khảo sát trước khi làm (Du yêu cầu), Du duyệt cùng ngày -> đã làm: `src/sources/grdp.py`, `tools/build_vn_grdp.py`,
`assets/data/vn_grdp.json`, cấu hình `sources.grdp` hai kênh, test `tests/test_grdp.py`. Mọi số dưới đây đã gọi thử API /
đọc tận file gốc.

## 1. Nguồn chính thức

### Hàn Quốc — 17 시도 (KOSIS, có API, khoá `KOSIS_API_KEY` đã có)
| Bảng | orgId / tblId | Nội dung | Năm |
|---|---|---|---|
| 시도별 경제활동별 지역내총생산 | 101 / `DT_1C91` | 항목 `명목` (danh nghĩa) · `실질` · `실질기여도`; 경제활동별 `지역내총생산(시장가격)`; đơn vị **백만원** | 1985–2024 |
| 시도별 1인당 지역내총생산… | 101 / `DT_1C96` | `1인당 지역내총생산` (천원) | 1985–2024 |

- Đo thử 2024 (잠정): 전국 2.560,8 nghìn tỷ won · 서울 575,0 · 경기 651,4.
- **2025년 지역소득(잠정)**: index.go.kr ghi ngày nhập dự kiến **29/12/2026** → nên chờ để dùng năm 2025.
- `전국` của bảng GRDP (2.560,8) ≠ GDP quốc gia (World Bank / 한국은행 2.556,9, lệch 0,15%) → trong một video chỉ dùng số của CÙNG bảng.
- 시군구 GRDP do từng tỉnh tự biên soạn (khác phương pháp, khác năm) → không so chéo giữa các tỉnh.

### Việt Nam — 34 tỉnh (Cục Thống kê; PX-Web KHÔNG có nhóm Tài khoản quốc gia → không có API)
- **Niên giám thống kê quốc gia 2025** (PDF 1.557 trang, `nso.gov.vn/wp-content/uploads/2026/07/NG-TOAN-QUOC-2025-1.pdf`):
  - Phụ lục 34 tỉnh, **Biểu 43 (tr. 1229–1230): GRDP bình quân đầu người theo 34 tỉnh, 2020–2025** (triệu đồng; 2024 sơ bộ,
    2025 ước tính) — Cục Thống kê đã tính lại cả chuỗi theo địa giới mới.
  - Phụ lục Biểu 6 (tr. 1160–1161): dân số trung bình 34 tỉnh, 2020–2025 (nghìn người).
  - Biểu 42: chỉ số phát triển GRDP (giá so sánh 2010) 34 tỉnh. Biểu 84/86: bản 63 tỉnh cũ.
  - **Không có bảng quy mô GRDP theo giá hiện hành theo tỉnh** → quy mô = bình quân đầu người × dân số trung bình (cùng
    năm, cùng phụ lục). Kiểm: TP.HCM 2025 = 215,3 triệu × 13.803,8 nghìn người ≈ 2.972 nghìn tỷ đồng (khớp số đang lưu
    hành 2.972.537 tỷ).
  - Trang "lưu ý" (tr. 12): không so trực tiếp số 2020–2024 (63 tỉnh) với 2025 (34 tỉnh), trừ 11 tỉnh không sáp nhập.
- Thông cáo GRDP 34 tỉnh năm 2025 (05/01/2026): chỉ có **tốc độ tăng** + tỷ trọng đóng góp, không có quy mô.
- Chỉ thị 06/CT-BTC (28/11/2026) về minh bạch số liệu GRDP → số tỉnh có thể được điều chỉnh; ghi rõ "ước tính".
- Cách lấy: đọc PDF bằng pdfplumber (có sẵn trong venv) một lần mỗi năm → file dữ liệu có test chốt vài số đã biết.

## 2. Chuẩn hoá

- **GDP danh nghĩa, USD** cho mọi phép "tỉnh ≈ nước": nước đem so lấy `NY.GDP.MKTP.CD` (World Bank) → tỉnh phải quy
  đổi CÙNG cách. **Không dùng PPP**: hệ số PPP là của cả nước, áp cho từng tỉnh là bỏ qua chênh lệch giá giữa vùng
  (Seoul / 전남, TP.HCM / Điện Biên). Chỉ cân nhắc PPP cho bình quân đầu người, có ghi chú, và không ở bản đầu.
- **Tỷ giá = hệ số World Bank tự dùng**: `NY.GDP.MKTP.CN / NY.GDP.MKTP.CD` của nước đó, cùng năm. 2024: 24.164,9 VND/USD
  và 1.363,4 KRW/USD (trùng `PA.NUS.FCRF`). Việt Nam 2025 **không có** `PA.NUS.FCRF` nhưng có GDP 2025 cả VND lẫn USD →
  24.961,4 VND/USD. Không dùng tỷ giá cuối năm hay tỷ giá ngày đăng video.
- **Năm tham chiếu chung Y** = năm mới nhất có ĐỦ: số tỉnh, hệ số quy đổi, GDP USD của các nước đem so. Không bao giờ
  ghép năm khác nhau. Hiện tại: Việt Nam Y = 2025 (ước tính), Hàn Y = 2024 (2025 sau 29/12/2026). World Bank 2025:
  230 nước có GDP USD, 195 có tỷ giá.
- Ghép cặp: tìm nước có GDP gần nhất, trong ±10%, CHỈ trong danh sách nước quen thuộc (kênh Việt: ASEAN + Đông Á + các
  nước lớn; kênh Hàn: OECD + châu Á) — nước gần nhất không lọc thường là nước người xem không biết (TP.HCM 2025 ≈
  119 tỷ USD ≈ Angola / Guatemala). Câu "≈" do code viết vào tóm tắt (dòng "tương đương"), model không tự tính
  (luật hook "A bằng B" của `claims.py`).

Đo thử: 서울 2024 ≈ 421,8 tỷ USD ≈ Malaysia (422,2) / Đan Mạch (424,5); **경기 2024 ≈ 477,8 tỷ USD ≈ Việt Nam (476,3)**.

## 3. Ghép lên bản đồ 34 tỉnh

- Dùng thẳng chuỗi 34 tỉnh của Cục Thống kê (Biểu 43 + Biểu 6), KHÔNG cộng 63 tỉnh cũ cho GRDP: phép cộng quy mô thì
  đúng, nhưng bình quân đầu người chỉ được tính bằng tổng ÷ tổng (`src/sources/gso.py`), và Cục đã tính sẵn bản chuẩn.
- Ghép theo mã tỉnh mới của `assets/geo/vn_provinces.json` (tên trong PDF có "TP. Hồ Chí Minh", "Huế"…) → bảng ánh xạ
  tên có test đủ 34/34; thiếu tỉnh nào thì không dựng bản đồ.
- Bản đồ tô theo thứ hạng như hiện tại; chú thích ghi năm + "ước tính"/"sơ bộ" + đơn vị (triệu đồng/người hoặc tỷ USD).
- Hoàng Sa cùng màu Đà Nẵng, Trường Sa cùng màu Khánh Hòa (luật sẵn có `geo.VN_PROVINCE_ISLANDS`).
- So theo thời gian chỉ trong cùng chuỗi 34 tỉnh (2020–2025); không đặt số 63 tỉnh cạnh số 34 tỉnh.
