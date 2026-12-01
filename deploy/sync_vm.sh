#!/usr/bin/env bash
# Đồng bộ code mới cho CẢ HAI kênh trên VM (`~/video-agents` và `~/video-agents-ko`), kiểm an toàn rồi khởi động lại bot duyệt.
# Chạy trên VM sau khi `git push vm master`:
#     bash ~/video-agents/deploy/sync_vm.sh
set -euo pipefail

VI="${VI_DIR:-$HOME/video-agents}"
KO="${KO_DIR:-$HOME/video-agents-ko}"

echo "== 1/3 Cập nhật kênh Việt: $VI =="
git -C "$VI" pull --ff-only
git -C "$VI" log --oneline -1

if [[ -d "$KO/.git" ]]; then
    echo "== 2/3 Cập nhật kênh Hàn: $KO =="
    git -C "$KO" pull --ff-only
    git -C "$KO" log --oneline -1
else
    echo "== 2/3 Chưa cài $KO — bỏ qua =="
fi

echo "== 3/3 Kiểm tra nhanh & khởi động lại bot duyệt =="
"$VI/venv/bin/python" "$VI/tools/check_public_safety.py"

for svc in video-agents-review.service video-agents-ko-review.service; do
    if systemctl --user list-unit-files "$svc" >/dev/null 2>&1 && systemctl --user is-enabled "$svc" >/dev/null 2>&1; then
        systemctl --user restart "$svc"
        echo "  đã khởi động lại $svc ($(systemctl --user is-active "$svc"))"
    fi
done
