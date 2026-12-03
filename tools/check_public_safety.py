"""Kiểm tra an toàn trước khi đưa code lên repo công khai (luật bất biến trong AGENTS.md).

Quét mọi file đang được git theo dõi (`git ls-files`) để chặn lỡ tay commit:
  - file bí mật (`.env`, `.secrets/...`, `*_token.json`);
  - khoá API Google / Gemini (`AIza...`, `AQ....`), OAuth client secret (`GOCSPX-...`);
  - token bot Telegram (`<số>:<34-36 ký tự>`), khoá riêng SSH / PEM (`-----BEGIN ... PRIVATE KEY-----`).

    python tools/check_public_safety.py
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_PATHS = re.compile(
    r"(^|/)\.env(\..+)?$|(^|/)\.secrets/|(^|/).*_token\.json$|(^|/)id_(rsa|ed25519)$"
    # 03/12/2026: DB (kho ý tưởng, trạng thái, mã kênh), khoá / chứng chỉ, những gì kênh tự học (số liệu kênh)
    r"|\.(db|sqlite3?|pem|key|p12)$|(^|/)data/learned\.yaml$",
    re.I,
)
ALLOWED_ENV_EXAMPLES = {".env.example"}

SECRET_PATTERNS = [
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Gemini AQ key", re.compile(r"\bAQ\.[0-9A-Za-z._-]{25,}\b")),
    ("Google OAuth secret", re.compile(r"\bGOCSPX-[0-9A-Za-z_-]{20,}\b")),
    ("Google OAuth access token", re.compile(r"\bya29\.[0-9A-Za-z_-]{30,}")),
    ("Google OAuth refresh token", re.compile(r"\b1//0[0-9A-Za-z_-]{30,}")),
    ("Meta (Facebook/Instagram) token", re.compile(r"\bEAA[A-Za-z0-9]{40,}")),
    ("TikTok token", re.compile(r"\b(?:act|rft)\.[A-Za-z0-9!*._-]{30,}")),
    ("Telegram bot token", re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{34,36}\b")),
    ("Private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("SSH tới máy cụ thể", re.compile(r"\b(?:ssh|scp)\s+(?:-\S+\s+)*\w+@(?:\d{1,3}\.){3}\d{1,3}\b")),
]
# .env.example chỉ được có tên biến + chỗ trống / chữ mẫu, không có giá trị thật của biến bí mật
ENV_SECRET_LINE = re.compile(r"^\s*([A-Z0-9_]*(?:KEY|SECRET|TOKEN|PASSWORD)[A-Z0-9_]*)\s*=\s*(\S+)")
ENV_PLACEHOLDER = re.compile(r"^(?:[\"']?[\"']?|.*(?:\.\.\.|<|your|xxx|dien|điền|vd|example).*)$", re.I)


def scan_env_example(rel_path: str, content: str) -> list:
    """Biến bí mật trong .env.example phải để trống (hoặc chữ mẫu)."""
    out = []
    for i, line in enumerate(content.splitlines(), 1):
        m = ENV_SECRET_LINE.match(line)
        if m and not ENV_PLACEHOLDER.match(m.group(2).split("#")[0].strip()):
            out.append(f"{rel_path}:{i}: {m.group(1)} trong file mẫu có giá trị — để trống")
    return out

BINARY_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp3", ".wav", ".mp4", ".ogg", ".zip", ".ico", ".woff", ".woff2"}


def scan_text(rel_path: str, content: str) -> list:
    """[(mô tả lỗi, dòng số)] trong nội dung của một file văn bản."""
    issues = []
    for i, line in enumerate(content.splitlines(), 1):
        for label, rx in SECRET_PATTERNS:
            if rx.search(line):
                issues.append((f"{rel_path}:{i}: phát hiện mẫu {label}", i))
    return issues


def tracked_files(root: Path = ROOT) -> list:
    out = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True)
    return [line.strip() for line in out.stdout.splitlines() if line.strip()]


def scan_repo(root: Path = ROOT, paths: list = None) -> list:
    """Danh sách cảnh báo lộ thông tin nhạy cảm trên các file git theo dõi. Rỗng = an toàn."""
    files = paths if paths is not None else tracked_files(root)
    problems = []
    for rel in files:
        norm = rel.replace("\\", "/")
        name = norm.rsplit("/", 1)[-1]
        if name not in ALLOWED_ENV_EXAMPLES and FORBIDDEN_PATHS.search(norm):
            problems.append(f"{norm}: file bí mật không được đưa vào git")
            continue
        p = Path(root) / rel
        if not p.is_file() or p.suffix.lower() in BINARY_EXTS:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for msg, _ in scan_text(norm, text):
            problems.append(msg)
        if name in ALLOWED_ENV_EXAMPLES:
            problems += scan_env_example(norm, text)
    return problems


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    bad = scan_repo()
    if bad:
        print("LỖI AN TOÀN REPO CÔNG KHAI:", file=sys.stderr)
        for item in bad:
            print("  -", item, file=sys.stderr)
        sys.exit(1)
    print("OK — không phát hiện khoá / token / file bí mật trong các file git theo dõi.")


if __name__ == "__main__":
    main()
