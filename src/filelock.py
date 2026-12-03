"""Khoá file + ghi file kiểu nguyên tử, dùng chung cho các file mà NHIỀU tiến trình cùng đọc/ghi (03/12/2026).

Trên VM có hai kênh, mỗi kênh vài tiến trình (bot duyệt chạy suốt, daily, weekly) cùng chạm vào: token TikTok (refresh
token XOAY VÒNG — hai tiến trình cùng làm mới là một bên gửi token cũ), learned.yaml (lệnh Telegram /hoc ghi trong lúc
weekly đang phân tích rồi bị weekly ghi đè), bộ đếm hạn mức, kho nhạc dùng chung. Hai thứ:
  - `locked(path)`: khoá loại trừ (flock) trên file `<path>.lock` riêng — không khoá chính file dữ liệu, vì ghi
    nguyên tử thay file bằng file khác (khoá trên file cũ không còn tác dụng);
  - `atomic_write_text(path, text)`: ghi ra file tạm cùng thư mục, fsync, rồi os.replace — người đọc chỉ thấy bản cũ
    hoặc bản mới đầy đủ, sập giữa chừng không để lại file cụt.
Máy không có fcntl (Windows) thì `locked` không khoá (chỉ dùng để phát triển).
"""
import os
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def locked(path, shared: bool = False):
    path = Path(path)
    lock = path.with_name(path.name + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "a+") as fh:
        try:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        except ImportError:
            pass
        try:
            yield
        finally:
            try:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_UN)
            except ImportError:
                pass


def atomic_write_text(path, text: str, mode: int = None) -> None:
    """Ghi `text` vào `path` kiểu nguyên tử. mode (vd 0o600): quyền đặt cho file TRƯỚC khi nó thay chỗ file cũ."""
    atomic_write_bytes(path, text.encode("utf-8"), mode)


def atomic_write_bytes(path, data: bytes, mode: int = None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if mode is not None:
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
