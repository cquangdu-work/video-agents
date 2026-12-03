"""Gói video-agents. Mọi tiến trình `python -m src.…` đi qua đây: gắn bộ che khoá / token vào log và lỗi chưa bắt
(src/redact.py) trước khi bất kỳ module nào kịp ghi log."""
from .redact import install as _install_redaction

_install_redaction()
