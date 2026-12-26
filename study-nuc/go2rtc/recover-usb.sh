#!/bin/sh
# Run from the NUC user crontab. Do not start services stopped for maintenance.
set -eu
cd "$HOME/stacks/go2rtc"
exec 9>.recover.lock
flock -n 9 || exit 0
recover() {
    service=$1
    device=/dev/v4l/by-id/$2-video-index0
    [ -c "$device" ] || return 0
    id=$(docker compose ps -q "$service")
    [ -n "$id" ] || return 0
    expected=$(stat -Lc '%t:%T' "$device")
    actual=$(docker exec "$id" stat -c '%t:%T' /dev/video0) || return 0
    if [ "$actual" != "$expected" ]; then
        logger -t study-camera "Rebinding $service after USB device change"
        docker compose up -d --no-deps --force-recreate "$service"
    fi
}
recover go2rtc usb-UnionImage_Co._Ltd_CCX2F3298_1234567890
recover c920 usb-046d_HD_Pro_Webcam_C920
recover c920b usb-046d_HD_Pro_Webcam_C920_F697F9AF
