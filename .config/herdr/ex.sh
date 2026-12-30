#!/usr/bin/env bash
# herdr ":" command line, vim style.  Opened by  Alt+Tab, then :  (or Super+H, then :)
# Type a command, Enter runs it; Esc/Ctrl+C or an empty line cancels.
# The line itself edits like vim (Esc for normal mode, history with k/j or arrows).
#
#   :vs [agent]      split right      (optionally start claude/codex/… in it)
#   :sp [agent]      split down
#   :q               close pane        :only  close the other panes in this tab
#   :z               zoom pane on/off
#   :tabnew [name]   new tab           :tabc  close tab
#   :tabn / :tabp    next / prev tab   :tab N  go to tab N   :tabr NAME  rename tab
#   :e PATH          new workspace in PATH (e.g. :e ~/projects/my-app)
#   :wsr NAME        rename workspace  :wsc  close workspace
#   :wt BRANCH [BASE]  new git worktree workspace on BRANCH (from BASE)
#   :claude :codex :gemini :opencode …   start that agent in this pane
#   :lazygit         lazygit here      :keys  list of normal mode keys
#   :h               this help
set -uo pipefail
# back to normal mode when this closes (modes.py is waiting for it)
trap 'kill -USR1 "$(cat "${XDG_RUNTIME_DIR:-/tmp}/herdr-modes.pid" 2>/dev/null)" 2>/dev/null' EXIT
export PATH="$HOME/.local/bin:$PATH"

AGENTS="pi claude codex gemini cursor devin agy cline omp mastracode opencode copilot kimi kiro droid amp grok hermes kilo qodercli qwen letta maki muse"
HIST="${XDG_STATE_HOME:-$HOME/.local/state}/herdr-ex-history"
mkdir -p "$(dirname "$HIST")"

h() { herdr "$@" 2>/dev/null; }
say() { printf '\n  %s\n' "$*"; sleep "${2:-1.2}"; }
fail() { printf '\n  \e[31m%s\e[0m\n' "$*"; read -rsn1 -t 3; exit 1; }

# the pane / tab / workspace you were in when you pressed ":"
panes=$(h pane list) || fail "herdr isn't reachable"
read -r PANE CWD TAB WS < <(jq -r '.result.panes[] | select(.focused) | "\(.pane_id) \(.foreground_cwd // .cwd) \(.tab_id) \(.workspace_id)"' <<<"$panes" | head -1)
[[ -n "${PANE:-}" ]] || fail "no focused pane"

is_agent() { [[ " $AGENTS " == *" $1 "* ]]; }

start_agent() {   # agent pane
    local out
    local name=$1
    h agent list | grep -qE "\"name\": *\"$1\"" && name="$1-$$"     # names must be unique
    out=$(herdr agent start "$name" --kind "$1" --pane "$2" 2>&1) || fail "couldn't start $1: $(jq -r '.error.message // empty' <<<"$out" 2>/dev/null || echo "$out" | tail -1)"
}

split() {   # direction [agent]
    local out new
    out=$(herdr pane split "$PANE" --direction "$1" --cwd "$CWD" 2>&1) || fail "split failed"
    new=$(jq -r '.result.pane.pane_id // .result.pane_id // empty' <<<"$out")
    h pane focus --pane "$PANE" --direction "$1" >/dev/null     # like vim: the new split gets focus
    if [[ -n "${2:-}" ]]; then
        is_agent "$2" || fail "unknown agent: $2"
        [[ -n "$new" ]] || fail "split done, but couldn't find the new pane to start $2"
        sleep 0.4
        start_agent "$2" "$new"
    fi
}

tab_step() {   # +1 / -1
    local tabs cur n target
    tabs=$(h tab list --workspace "$WS") || tabs=$(h tab list)
    cur=$(jq -r --arg t "$TAB" '.result.tabs[] | select(.tab_id==$t) | .number' <<<"$tabs")
    n=$(jq -r --arg w "$WS" '[.result.tabs[] | select(.workspace_id==$w)] | length' <<<"$tabs")
    (( n > 0 )) || return
    target=$(( (cur - 1 + $1 + n) % n + 1 ))
    tab_go "$target" "$tabs"
}

tab_go() {   # number [tabs-json]
    local tabs="${2:-$(h tab list)}" id
    id=$(jq -r --arg w "$WS" --argjson n "$1" '.result.tabs[] | select(.workspace_id==$w and .number==$n) | .tab_id' <<<"$tabs")
    [[ -n "$id" ]] || fail "no tab $1"
    h tab focus "$id" >/dev/null
}

help() {
    sed -n '2,/^set -uo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//' | less -~ -P 'j/k scroll, q close'
}

# ── read the command (vim keys inside the line) ────────────────────────────────
history -r "$HIST" 2>/dev/null
set -o vi
bind 'set show-mode-in-prompt on' 2>/dev/null
bind 'set vi-ins-mode-string ""' 2>/dev/null
bind 'set vi-cmd-mode-string ""' 2>/dev/null
if (( $# )); then line="$*"; else      # ex.sh vs claude  = run that, without asking
clear
printf '\n'
IFS= read -r -e -p "  :" line || exit 0
fi
line="${line#"${line%%[![:space:]]*}"}"; line="${line%"${line##*[![:space:]]}"}"
line="${line#:}"
[[ -n "$line" ]] || exit 0
(( $# )) || history -s "$line"; (( $# )) || history -w "$HIST" 2>/dev/null
read -r cmd args <<<"$line"
args="${args:-}"

case "$cmd" in
    vs|vsp|vsplit|vnew)   split right ${args:+"$args"} ;;
    sp|split|new)         split down  ${args:+"$args"} ;;
    q|quit|close|clo)     h pane close "$PANE" >/dev/null ;;
    only|on)
        jq -r --arg t "$TAB" --arg p "$PANE" '.result.panes[] | select(.tab_id==$t and .pane_id!=$p) | .pane_id' <<<"$panes" \
            | while read -r p; do h pane close "$p" >/dev/null; done ;;
    z|zoom)               h pane zoom "$PANE" --toggle >/dev/null ;;
    tabnew|tabe|tabedit)  h tab create --workspace "$WS" --cwd "$CWD" --focus ${args:+--label "$args"} >/dev/null ;;
    tabc|tabclose)        h tab close "$TAB" >/dev/null ;;
    tabn|tabnext)         tab_step 1 ;;
    tabp|tabprevious|tabN) tab_step -1 ;;
    tab|tabm)             [[ "$args" =~ ^[0-9]+$ ]] && tab_go "$args" || fail "usage: :tab N" ;;
    tabr|tabrename)       [[ -n "$args" ]] && h tab rename "$TAB" $args >/dev/null || fail "usage: :tabr NAME" ;;
    e|edit|cd|ws)
        dir="${args/#\~/$HOME}"; dir="${dir:-$CWD}"
        [[ -d "$dir" ]] || fail "no such folder: $args"
        h workspace create --cwd "$dir" --label "$(basename "$dir")" --focus >/dev/null ;;
    wsr|wsrename)         [[ -n "$args" ]] && h workspace rename "$WS" $args >/dev/null || fail "usage: :wsr NAME" ;;
    wsc|wsclose)          h workspace close "$WS" >/dev/null ;;
    wt|worktree)
        read -r branch base <<<"$args"
        [[ -n "${branch:-}" ]] || fail "usage: :wt BRANCH [BASE]"
        out=$(herdr worktree create --cwd "$CWD" --branch "$branch" ${base:+--base "$base"} --focus 2>&1) \
            || fail "worktree failed: $(jq -r '.error.message // empty' <<<"$out" 2>/dev/null)" ;;
    keys)                 less -~ -P 'j/k scroll, / search, q close' ~/.config/herdr/keys.txt ;;
    lazygit)              cd "$CWD" && lazygit ;;
    h|help|"?")           help ;;
    *)
        if is_agent "$cmd"; then start_agent "$cmd" "$PANE"
        elif [[ "$cmd" =~ ^[0-9]+$ ]]; then tab_go "$cmd"
        else fail "not a command: :$cmd   (:h for help)"; fi ;;
esac
exit 0
