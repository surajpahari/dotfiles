#!/usr/bin/env bash
# Search YouTube and play the audio only (no video window).   Super+Y
#   1. type what you want  2. pick a result  3. it plays in the background
# Control it with the media keys, the waybar "now playing" module, or:
#   playerctl play-pause | next | previous | stop
# Needs: mpv yt-dlp mpv-mpris playerctl   (sudo apt install mpv yt-dlp mpv-mpris playerctl)
set -uo pipefail

# prefer the up-to-date pipx yt-dlp (~/.local/bin) over Ubuntu's older one
export PATH="$HOME/.local/bin:$PATH"

for b in mpv yt-dlp; do
    command -v "$b" >/dev/null || { notify-send "YouTube" "Missing $b: sudo apt install mpv yt-dlp mpv-mpris playerctl"; exit 1; }
done

query="$(wofi --dmenu --prompt 'search youtube' --lines 1 --height 70 --width 560 </dev/null)" || exit 0
[[ -n "${query// }" ]] || exit 0

notify-send -t 3000 "YouTube" "Searching: $query"
results="$(yt-dlp --flat-playlist --no-warnings \
    --print '%(id)s	%(title)s  ·  %(channel,uploader|unknown)s' "ytsearch12:$query" 2>/dev/null)"
[[ -n "$results" ]] || { notify-send "YouTube" "No results for: $query"; exit 1; }

pick="$(cut -f2- <<<"$results" | wofi --dmenu -i --prompt "$query")" || exit 0
id="$(awk -F'\t' -v p="$pick" '$2 == p { print $1; exit }' <<<"$results")"
[[ -n "$id" ]] || exit 0

# one song at a time: stop whatever this script started before
pkill -f -- '--title=ytplay' || true

title="${pick%%  ·  *}"
log="${XDG_RUNTIME_DIR:-/tmp}/ytplay.log"
notify-send -t 4000 "▶ Loading" "$title"
setsid -f mpv --title=ytplay --no-video --force-media-title="$title" \
    "https://www.youtube.com/watch?v=$id" >"$log" 2>&1 </dev/null

# mpv exits within a few seconds if YouTube refuses the stream: say so instead of staying silent
sleep 12
if ! pgrep -f -- '--title=ytplay' >/dev/null; then
    reason="$(grep -m1 -o -E 'HTTP error [0-9]+[^.]*|Errors when loading file|No video or audio streams selected' "$log")"
    notify-send -u critical "YouTube: couldn't play" "${reason:-playback failed}. yt-dlp likely needs updating (see $log)"
fi
