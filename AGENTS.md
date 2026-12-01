# Hướng dẫn cho agent lập trình (Jules, Antigravity, Gemini Code Assist, Codex…)

Đọc **[CLAUDE.md](CLAUDE.md)** trước khi làm bất cứ việc gì: toàn bộ quyết định thiết kế, luật chính sách, những điều
đã đo khi chạy thật và cách làm việc của dự án nằm ở đó (tiếng Việt). Tóm tắt tiếng Anh cho người đọc ngoài:
[docs/PORTFOLIO.md](docs/PORTFOLIO.md).

Luật không được phá:
- Không commit khoá / token, ID kênh, địa chỉ hay tên máy VM, thông tin cá nhân — repo này CÔNG KHAI.
- Không nới các cổng kiểm chứng số liệu (`src/crew.py`, `src/claims.py`, `src/claims_ko.py`, `src/story.py`).
- Chạy test trước khi commit: `python -m unittest discover -s tests -t .` (test ép cấu hình kênh Việt, không gọi mạng).
- Không đăng gì công khai, không bật dịch vụ trả phí khi chủ dự án chưa đồng ý.
