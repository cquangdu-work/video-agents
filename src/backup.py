"""SAO LƯU bộ nhớ của dây chuyền (soát 21/11/2026: chưa có bản sao lưu nào — DB chỉ nằm trên VM).

Thứ được sao lưu: DB SQLite (ý tưởng, kịch bản, video, bình luận, nhật ký tự học, phong cách dựng...) + data/learned.yaml
(mọi điều các agent đã học). Cả hai rất nhỏ (DB kênh Việt 1,7 MB ngày 21/11) nhưng là thứ không dựng lại được.
- MỖI NGÀY (đầu lượt daily): bản chụp tại chỗ data/backups/pipeline-<ngày>.db bằng sqlite3 backup API — an toàn cả
  khi bot duyệt đang đọc/ghi DB — giữ KEEP bản gần nhất. Chống DB hỏng / lỡ tay xoá.
- MỖI CHỦ NHẬT (lượt Phân tích): nén DB + learned.yaml gửi vào Telegram của Du — bản nằm NGOÀI VM, VM mất vẫn còn.
KHÔNG sao lưu .secrets (token): gửi token qua Telegram là rủi ro; mất thì cấp lại bằng /capquyen, /facebook, /tiktok.

Khôi phục: tắt bot + timer (cuối deploy/setup_vm.sh), chép file .db đè lên data/pipeline.db (và learned.yaml nếu cần),
bật lại.
"""
import logging
import os
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from . import db, lang

log = logging.getLogger(__name__)
KEEP = 14


def backup_dir() -> Path:
    return Path(db.DB_PATH).parent / "backups"


def snapshot(now: datetime = None, keep: int = KEEP) -> Path:
    """Chụp DB ra data/backups/pipeline-YYYYMMDD.db (cùng ngày thì ghi đè), xoá bản cũ quá `keep` bản."""
    now = now or datetime.now(timezone.utc)
    out_dir = backup_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"pipeline-{now:%Y%m%d}.db"
    # Ghi ra file tạm rồi đổi tên (03/12/2026): sập giữa chừng không để lại bản sao lưu dở dang đè lên bản tốt cùng
    # ngày. Chép từng 100 trang, nghỉ ngắn giữa các đợt: bot duyệt / daily vẫn ghi được DB trong lúc sao lưu.
    tmp = out.with_name(out.name + ".tmp")
    tmp.unlink(missing_ok=True)
    src = sqlite3.connect(str(db.DB_PATH), timeout=30)
    dst = sqlite3.connect(str(tmp))
    try:
        src.backup(dst, pages=100, sleep=0.05)
    finally:
        dst.close()
        src.close()
    os.replace(tmp, out)
    for old in sorted(out_dir.glob("pipeline-*.db"))[:-keep]:
        old.unlink(missing_ok=True)
    log.info("Sao lưu DB -> %s", out)
    return out


def bundle(now: datetime = None) -> Path:
    """Gói zip: bản chụp DB mới nhất + learned.yaml."""
    from .analysis import learned
    now = now or datetime.now(timezone.utc)
    snap = snapshot(now)
    out = backup_dir() / f"backup-{lang.code()}-{now:%Y%m%d}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(snap, "pipeline.db")
        path = Path(learned.LEARNED_PATH)
        if path.exists():
            z.write(path, "learned.yaml")
    for old in sorted(backup_dir().glob(f"backup-{lang.code()}-*.zip"))[:-4]:
        old.unlink(missing_ok=True)
    return out


def send_weekly(now: datetime = None) -> bool:
    """Gửi gói sao lưu vào Telegram của Du (bot chỉ gửi file <= 50 MB)."""
    from . import telegram_bot as tg
    out = bundle(now)
    size = out.stat().st_size
    if size > 45 * 1024 * 1024:
        log.warning("Gói sao lưu %.1f MB quá lớn cho Telegram — chỉ giữ trên VM", size / 1e6)
        return False
    sent = tg.send_document(out, caption=lang.pick(
        vi=f"💾 Sao lưu tuần ({size / 1e6:.1f} MB): DB + những gì các agent đã học. Giữ tin này; khôi phục: xem"
           " src/backup.py.",
        ko=f"💾 Sao lưu tuần kênh Hàn ({size / 1e6:.1f} MB): DB + những gì các agent đã học. Giữ tin này; khôi phục:"
           " xem src/backup.py."))
    return bool(sent)        # Telegram từ chối / mất mạng -> False (báo cáo tuần không ghi "đã gửi sao lưu" sai)


def cleanup_old_renders(con=None, keep_days: int = 21, now: datetime = None, root: Path = None) -> int:
    """Dọn file trung gian nặng không còn dùng tới của các video ĐÃ ĐĂNG quá `keep_days` ngày:
    web_<sid>.mp4, nomusic_<sid>.mp4, naver_<sid>.mp4 và các bản cắt tạm full/fit/loop trong audio_<sid>/.
    GIỮ NGUYÊN bản phát hành output/final_<sid>.mp4, giọng gốc v_*.wav, .props.json, spec .yaml và DB."""
    from datetime import timedelta
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=keep_days)).isoformat()
    base = Path(root) if root else Path(db.DB_PATH).resolve().parent.parent
    own = con is None
    con = con or db.connect()
    removed = 0
    try:
        rows = con.execute(
            "SELECT DISTINCT script_id FROM videos WHERE status = 'published' AND script_id IS NOT NULL"
            " AND published_at IS NOT NULL AND published_at < ?", (cutoff,)).fetchall()
        for (sid,) in rows:
            cands = [
                base / "data" / "render" / f"web_{sid}.mp4",
                base / "output" / f"nomusic_{sid}.mp4",
                base / "output" / f"naver_{sid}.mp4",
                base / "data" / "render" / f"audio_{sid}" / "full.wav",
            ]
            audio_dir = base / "data" / "render" / f"audio_{sid}"
            if audio_dir.is_dir():
                cands += list(audio_dir.glob("fit_*.wav")) + list(audio_dir.glob("loop_*.wav"))
            for p in cands:
                if p.is_file():
                    p.unlink(missing_ok=True)
                    removed += 1
    finally:
        if own:
            con.close()
    if removed:
        log.info("Đã dọn %d file dựng trung gian cũ hơn %d ngày", removed, keep_days)
    return removed
