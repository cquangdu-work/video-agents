#!/usr/bin/env bash
# Sinh file unit systemd của MỘT kênh từ các mẫu deploy/*.service|*.timer (dùng chung cho setup_vm.sh, setup_ko.sh và
# sync_vm.sh — sửa mẫu rồi đẩy code là sync_vm.sh tự cài lại, không phải nhớ chạy lại script cài đặt).
#     bash deploy/render_units.sh vi <thư mục kênh Việt> <thư mục ra>
#     bash deploy/render_units.sh ko <thư mục kênh Hàn> <thư mục ra> <thư mục kênh Việt (nơi lấy mẫu)>
set -euo pipefail
CH="$1"; REPO="$2"; OUT="$3"; SRC="${4:-$REPO}"
mkdir -p "$OUT"
UNITS=(video-agents-daily.service video-agents-daily.timer
       video-agents-daily-retry.service video-agents-daily-retry.timer
       video-agents-review.service
       video-agents-weekly.service video-agents-weekly.timer
       video-agents-longform.service video-agents-longform.timer)
for f in "${UNITS[@]}"; do
    if [[ "$CH" == "vi" ]]; then
        sed "s|@REPO@|$REPO|g" "$SRC/deploy/$f" > "$OUT/$f"
    else
        # kênh Hàn: tên -ko-, giờ LỆCH kênh Việt (06:00 / 17:40 / CN 21:00 / T7 09:30) để hai bản không dựng video
        # cùng lúc (RAM của VM); timer gọi đúng service cùng tên (-ko-) vì systemd ghép theo tên file
        case "$f" in
            video-agents-daily.timer)       extra="s#06:00:00#07:30:00#" ;;
            video-agents-daily-retry.timer) extra="s#17:40:00#18:40:00#" ;;
            video-agents-weekly.timer)      extra="s#21:00:00#22:30:00#" ;;
            video-agents-longform.timer)    extra="s#09:30:00#11:30:00#" ;;
            *)                              extra="" ;;
        esac
        sed -e "s#@REPO@#$REPO#g" -e "s#video-agents:#video-agents-ko:#" ${extra:+-e "$extra"} \
            "$SRC/deploy/$f" > "$OUT/${f/video-agents-/video-agents-ko-}"
    fi
done
