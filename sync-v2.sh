#!/usr/bin/env bash
# Copy the Hyprland "v2" setup from $HOME into this repo (same paths), ready to commit.
#   ./sync-v2.sh && git add -A -- $(./sync-v2.sh --list) && git commit
# Add a path to FILES to start tracking it. Folders are copied whole (minus __pycache__).
# .bashrc is NOT synced (the repo keeps the older, customized one). To enable the terminal setup
# add this line to ~/.bashrc:   [ -f ~/.config/bash/terminal.sh ] && . ~/.config/bash/terminal.sh
set -euo pipefail
cd "$(dirname "$0")"

FILES=(
    .config/bash/terminal.sh
    .config/starship.toml
    .config/hypr/hyprland.conf
    .config/hypr/hyprlock.conf
    .config/hypr/hyprpaper.conf
    .config/hypr/colors.conf
    .config/hypr/scripts/wallpaper.sh
    .config/hypr/scripts/screenshot.sh
    .config/hypr/scripts/ytmusic.py
    .config/hypr/scripts/waybar-keepalive.sh
    .config/hypr/scripts/windows.py
    .config/waybar/config.jsonc
    .config/waybar/style.css
    .config/waybar/colors.css
    .config/waybar/scripts/nepdate.py
    .config/kitty/kitty.conf
    .config/kitty/colors.conf
    .config/kitty/ytmusic.session
    .config/wofi/config
    .config/wofi/style.css
    .config/wallust/wallust.toml
    .config/wallust/palette.py
    .config/wallust/templates
    .config/yt-dlp/config
    .config/mpv/mpv.conf
    .config/mako/config
    .config/cava/config
    .config/herdr/config.toml
    .config/herdr/ex.sh
    .config/herdr/keys.txt
    .config/herdr/modes.py
    Pictures/wallpapers
)

if [[ "${1:-}" == --list ]]; then printf '%s\n' "${FILES[@]}"; exit 0; fi

for f in "${FILES[@]}"; do
    src="$HOME/$f"
    [[ -e "$src" ]] || { echo "skip (missing): $f"; continue; }
    mkdir -p "$(dirname "$f")"
    if [[ -d "$src" ]]; then
        rm -rf "$f"; cp -r "$src" "$f"; find "$f" -name __pycache__ -prune -exec rm -rf {} +
    else
        cp -p "$src" "$f"
    fi
    echo "synced $f"
done
