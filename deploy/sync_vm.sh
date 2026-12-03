#!/usr/bin/env bash
# Đồng bộ code mới cho CẢ HAI kênh trên VM (`~/video-agents` và `~/video-agents-ko`), cài lại unit systemd có mẫu đổi,
# kiểm an toàn rồi khởi động lại bot duyệt. Chạy trên VM sau khi `git push vm master`:
#     bash ~/video-agents/deploy/sync_vm.sh
set -euo pipefail

VI="${VI_DIR:-$HOME/video-agents}"
KO="${KO_DIR:-$HOME/video-agents-ko}"

echo "== 1/4 Cập nhật kênh Việt: $VI =="
BEFORE=$(git -C "$VI" rev-parse HEAD)
git -C "$VI" pull --ff-only
git -C "$VI" log --oneline -1
CHANGED=$(git -C "$VI" diff --name-only "$BEFORE" HEAD)
# thư viện đổi: venv / node_modules dùng chung hai kênh (liên kết) -> nhắc cài lại MỘT lần ở kênh Việt
if grep -qx "requirements.lock" <<< "$CHANGED"; then
    echo "  ⚠️ requirements.lock đổi — cài lại: VIRTUAL_ENV=$VI/venv $VI/venv/bin/uv pip sync $VI/requirements.lock"
fi
if grep -qx "render-web/package-lock.json" <<< "$CHANGED"; then
    echo "  ⚠️ render-web/package-lock.json đổi — cài lại bằng Node 24 (REMOTION_NODE_DIR): cd $VI/render-web && npm ci"
fi

if [[ -d "$KO/.git" ]]; then
    echo "== 2/4 Cập nhật kênh Hàn: $KO =="
    git -C "$KO" pull --ff-only
    git -C "$KO" log --oneline -1
else
    echo "== 2/4 Chưa cài $KO — bỏ qua =="
fi

echo "== 3/4 Lịch chạy: cài lại unit systemd nào có mẫu (deploy/*.service|*.timer) đổi =="
UNIT_DIR="$HOME/.config/systemd/user"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
bash "$VI/deploy/render_units.sh" vi "$VI" "$TMP"
if [[ -d "$KO/.git" ]]; then
    bash "$VI/deploy/render_units.sh" ko "$KO" "$TMP" "$VI"
fi
reload=0
for f in "$TMP"/*; do
    dst="$UNIT_DIR/$(basename "$f")"
    # chỉ cập nhật unit ĐÃ cài (không tự cài thêm kênh / lịch mới)
    if [[ -f "$dst" ]] && ! cmp -s "$f" "$dst"; then
        cp "$f" "$dst"
        reload=1
        echo "  cập nhật $(basename "$f")"
    fi
done
if (( reload )); then
    systemctl --user daemon-reload
fi

echo "== 4/4 Kiểm tra nhanh & khởi động lại bot duyệt =="
"$VI/venv/bin/python" "$VI/tools/check_public_safety.py"
# Bot đang tải video lên dở thì làm XONG rồi mới dừng (src/review.py _Shutdown, TimeoutStopSec trong unit):
# lệnh restart có thể chờ vài phút.
for svc in video-agents-review.service video-agents-ko-review.service; do
    if systemctl --user list-unit-files "$svc" >/dev/null 2>&1 && systemctl --user is-enabled "$svc" >/dev/null 2>&1; then
        systemctl --user restart "$svc"
        echo "  đã khởi động lại $svc ($(systemctl --user is-active "$svc"))"
    fi
done
