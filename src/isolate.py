"""Chạy việc NẶNG (Chromium, dựng video) do bot duyệt kích hoạt trong tiến trình riêng, NGOÀI giới hạn RAM của bot.

Vì sao (03/12/2026): bot duyệt chạy với MemoryMax=400M (deploy/video-agents-review.service). Việc nặng chạy trong
thread của bot — hoặc trong tiến trình con thường, vốn vẫn nằm chung nhóm cgroup của dịch vụ — vượt 400 MB là Linux giết
CẢ bot. `systemd-run --user --scope` đặt tiến trình vào một scope riêng có trần RAM riêng. Máy không có systemd (laptop
Windows, CI) thì chạy thẳng.
"""
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent.parent


def command(module_args: list, memory_max: str = "2G", systemd: bool = None) -> list:
    """Lệnh chạy `python -m <module_args>`; có systemd thì bọc trong một scope riêng với trần RAM `memory_max`."""
    py = [sys.executable, "-m", *module_args]
    if systemd is None:
        systemd = os.name == "posix" and bool(shutil.which("systemd-run"))
    if not systemd:
        return py
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect", "-p", f"MemoryMax={memory_max}", "--", *py]


def _scope_failed(r: subprocess.CompletedProcess) -> bool:
    """systemd-run không tạo được scope (không có phiên systemd người dùng / bus) — khác với việc bên trong báo lỗi."""
    err = (r.stderr or "").lower()
    return r.returncode != 0 and "traceback" not in err and ("transient" in err or "bus" in err)


def run(module_args: list, memory_max: str = "2G", timeout: int = 3600) -> subprocess.CompletedProcess:
    """Chạy và chờ xong. -> CompletedProcess (stdout/stderr dạng chữ)."""
    cmd = command(module_args, memory_max)
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    if cmd[0] == "systemd-run" and _scope_failed(r):
        log.warning("Không tạo được scope systemd (%s) — chạy thẳng", (r.stderr or "").strip()[:160])
        r = subprocess.run(command(module_args, systemd=False), cwd=ROOT, capture_output=True, text=True,
                           timeout=timeout)
    return r
