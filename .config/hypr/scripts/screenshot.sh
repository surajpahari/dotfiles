#!/usr/bin/env bash
# macOS-style screenshots.
#   screenshot.sh full|area|window          save to ~/Pictures/Screenshots
#   screenshot.sh full|area|window clip     copy to clipboard only (like Ctrl on macOS)
set -uo pipefail

mode="${1:-full}"
target="${2:-file}"
dir="$HOME/Pictures/Screenshots"
file="$dir/Screenshot $(date '+%Y-%m-%d at %H.%M.%S').png"

case "$mode" in
    full)   geom="" ;;
    area)   geom="$(slurp -d -b '#07131c88' -c '#e0641eff' -s '#e0641e22' -w 2)" || exit 0 ;;   # Esc = cancel
    window) geom="$(hyprctl activewindow -j | jq -r 'if .at then "\(.at[0]),\(.at[1]) \(.size[0])x\(.size[1])" else "" end')"
            [[ -n "$geom" ]] || { notify-send "Screenshot" "No active window"; exit 1; } ;;
    *)      echo "usage: $0 full|area|window [clip]" >&2; exit 2 ;;
esac

shoot() { if [[ -n "$geom" ]]; then grim -g "$geom" "$@"; else grim "$@"; fi; }

if [[ "$target" == clip ]]; then
    tmp="$(mktemp --suffix=.png)"
    shoot "$tmp" && wl-copy --type image/png < "$tmp" \
        && notify-send -i "$tmp" "Screenshot copied" "Paste it with Ctrl+V"
    (sleep 10; rm -f "$tmp") &
else
    mkdir -p "$dir"
    shoot "$file" && notify-send -i "$file" "Screenshot saved" "$(basename "$file")"
fi
