"""Những gì kênh TỰ HỌC được từ số liệu thật — file data/learned.yaml.

Agent Phân tích ghi file này mỗi tuần; các agent khác đọc:
  - Biên tập: trọng số chấm điểm (đè lên scoring_weights trong config/channel.yaml)
  - Biên kịch: các "bài học" rút từ video của chính kênh

Để riêng một file (không sửa thẳng channel.yaml / formula.yaml) vì: giữ nguyên được chú
thích trong file cấu hình, và trên VM không tạo thay đổi vào file git đang theo dõi
(nếu không, lần `git pull` sau sẽ xung đột). Xoá file này = quay về cấu hình gốc.
"""
from contextlib import contextmanager
from pathlib import Path

import yaml

from ..filelock import atomic_write_text, locked

LEARNED_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "learned.yaml"


def load_learned() -> dict:
    if LEARNED_PATH.exists():
        return yaml.safe_load(LEARNED_PATH.read_text(encoding="utf-8")) or {}
    return {}


def _write(data: dict) -> Path:
    # ghi nguyên tử (03/12/2026): sập giữa lúc ghi không để lại file YAML cụt — file hỏng thì mọi agent tự học báo lỗi
    atomic_write_text(LEARNED_PATH, yaml.safe_dump(data, allow_unicode=True, sort_keys=False))
    return LEARNED_PATH


def save_learned(data: dict) -> Path:
    with locked(LEARNED_PATH):
        return _write(data)


@contextmanager
def editing():
    """`with editing() as data: data[...] = ...` — đọc-sửa-ghi TRỌN trong khoá: bot duyệt (/hoc, /nhac, /hocnghe) và
    weekly / daily cùng ghi file này, mỗi bên một khoá riêng của dict; đọc-ghi rời nhau thì bên ghi sau xoá mất phần
    bên kia vừa ghi. File hỏng thì báo lỗi (không ghi đè mất những thứ đã học)."""
    with locked(LEARNED_PATH):
        data = load_learned()
        yield data
        _write(data)


def set_learned(key: str, value) -> None:
    """Ghi MỘT khoá của learned.yaml (đọc-sửa-ghi trong khoá)."""
    with editing() as data:
        data[key] = value


def apply_learned(cfg: dict) -> dict:
    """Đè trọng số đã học lên cấu hình (chỉ các khoá có sẵn — không cho thêm khoá lạ)."""
    learned = load_learned().get("scoring_weights") or {}
    for k, v in learned.items():
        if k in cfg.get("scoring_weights", {}) and isinstance(v, (int, float)):
            cfg["scoring_weights"][k] = v
    return cfg
