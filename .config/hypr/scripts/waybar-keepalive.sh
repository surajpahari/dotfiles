#!/usr/bin/env bash
# Keep waybar running: if it crashes or is killed, start it again.
# To restart waybar on purpose:  pkill -x waybar   (this loop brings it back)
# Only one copy of this loop runs at a time.
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/waybar-keepalive.lock"
flock -n 9 || exit 0
mkdir -p ~/.cache/hypr-logs
while true; do
    waybar >> ~/.cache/hypr-logs/waybar.log 2>&1
    echo "[keepalive] waybar exited ($?), restarting at $(date '+%F %T')" >> ~/.cache/hypr-logs/waybar.log
    sleep 1
done
