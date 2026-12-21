#!/usr/bin/env bash
# Set a wallpaper and re-theme everything from it (waybar, kitty, wofi, borders, prompt).
#   wallpaper.sh                 re-theme from the current wallpaper
#   wallpaper.sh next | prev     step through ~/Pictures/wallpapers (alphabetical, wraps around)
#   wallpaper.sh random          random one
#   wallpaper.sh <image>         a specific image
# Colors come from wallust if installed, otherwise ~/.config/wallust/palette.py.
set -euo pipefail

WALLDIR="$HOME/Pictures/wallpapers"
CONF="$HOME/.config/hypr/hyprpaper.conf"

current() { sed -n 's/^[[:space:]]*path[[:space:]]*=[[:space:]]*//p' "$CONF" | head -1; }
list()    { find "$WALLDIR" -maxdepth 1 -type f \( -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.png' -o -iname '*.webp' \) | sort; }

step() {   # $1 = +1 or -1
    mapfile -t all < <(list)
    (( ${#all[@]} )) || { notify-send "Wallpaper" "No images in $WALLDIR"; exit 1; }
    local cur i idx=-1
    cur="$(current)"
    for i in "${!all[@]}"; do [[ "${all[$i]}" == "$cur" ]] && idx=$i; done
    echo "${all[$(( (idx + $1 + ${#all[@]}) % ${#all[@]} ))]}"
}

case "${1:-}" in
    "")     img="$(current)" ;;
    next)   img="$(step 1)" ;;
    prev)   img="$(step -1)" ;;
    random) img="$(list | grep -vxF "$(current)" | shuf -n1)"; [[ -n "$img" ]] || img="$(current)" ;;
    *)      img="$(realpath "$1")" ;;
esac
[[ -f "$img" ]] || { notify-send "Wallpaper" "Not found: $img"; exit 1; }

# 1. wallpaper: point hyprpaper at it and restart hyprpaper
if [[ "$img" != "$(current)" ]]; then
    sed -i "s|^\([[:space:]]*path[[:space:]]*=[[:space:]]*\).*|\1$img|" "$CONF"
    pkill -x hyprpaper || true
    hyprctl dispatch exec hyprpaper >/dev/null
fi

# 2. colors: write the waybar / kitty / hypr / wofi / starship color files
if command -v wallust >/dev/null 2>&1 || [[ -x "$HOME/.local/bin/wallust" ]]; then
    "$(command -v wallust || echo "$HOME/.local/bin/wallust")" run -q "$img"
else
    python3 "$HOME/.config/wallust/palette.py" "$img" >/dev/null
fi

# 3. reload everything that uses them (starship reads its file on every prompt)
pkill -x waybar || true             # waybar: restarted by waybar-keepalive.sh (live reload can crash it)
pkill -SIGUSR1 -x kitty  || true     # kitty: colors in every open window
pkill -SIGUSR1 -x cava || true   # visualizer re-reads its colors
hyprctl reload >/dev/null            # window borders
makoctl reload 2>/dev/null || true   # notifications

name="$(basename "${img%.*}")"
notify-send -i "$img" "Wallpaper" "${name//-/ }"
