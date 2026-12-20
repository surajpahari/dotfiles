# Terminal extras: starship prompt, eza, bat, fzf.  Sourced from ~/.bashrc.
# Each block only turns on if the tool is installed:
#   sudo apt install starship eza bat fzf
# Colors: all of these use the terminal's 16 colors, which wallust sets from the wallpaper.

# ── eza: ls with icons, git status, folders first ──────────────────────
if command -v eza >/dev/null 2>&1; then
    alias ls='eza --icons=auto --group-directories-first'
    alias ll='eza -l --icons=auto --git --group-directories-first --time-style=relative'
    alias la='eza -la --icons=auto --git --group-directories-first --time-style=relative'
    alias lt='eza --tree --level=2 --icons=auto --group-directories-first'
    alias l='eza -1 --icons=auto --group-directories-first'
fi

# ── bat: cat with syntax highlighting (Ubuntu may install it as "batcat") ─
_bat="$(command -v bat 2>/dev/null || command -v batcat 2>/dev/null)"
if [ -n "$_bat" ]; then
    export BAT_THEME="ansi"            # follow the terminal's wallust colors
    alias bat="$_bat"
    alias cat="$_bat --paging=never --style=plain"
    export MANPAGER="sh -c 'col -bx | $_bat -l man -p'"   # colored man pages
    export MANROFFOPT="-c"
fi

# ── fd: fast find (Ubuntu names it "fdfind") ───────────────────────────
_fd="$(command -v fd 2>/dev/null || command -v fdfind 2>/dev/null)"
[ -n "$_fd" ] && alias fd="$_fd"

# ── fzf: Ctrl+R history, Ctrl+T files, Alt+C jump to folder ────────────
if command -v fzf >/dev/null 2>&1; then
    if [ -n "$_fd" ]; then   # list files with fd: fast, shows dotfiles, skips .git
        export FZF_DEFAULT_COMMAND="$_fd --type f --hidden --exclude .git"
        export FZF_CTRL_T_COMMAND="$FZF_DEFAULT_COMMAND"
        export FZF_ALT_C_COMMAND="$_fd --type d --hidden --exclude .git"
    fi
    export FZF_DEFAULT_OPTS="--height 45% --layout reverse --border rounded --info inline-right \
--prompt '❯ ' --pointer '▌' --marker '✚' \
--color 'fg:7,bg:-1,hl:1,fg+:15,bg+:0,hl+:3,border:1,prompt:1,pointer:1,marker:6,info:8,spinner:6,header:4,label:3'"
    if [ -n "$_bat" ]; then
        export FZF_CTRL_T_OPTS="--preview '$_bat --color=always --style=numbers --line-range=:200 {}'"
    fi
    if command -v eza >/dev/null 2>&1; then
        export FZF_ALT_C_OPTS="--preview 'eza --tree --level=2 --icons=always --color=always {}'"
    fi
    eval "$(fzf --bash)"
fi
unset _bat _fd

# ── starship prompt ────────────────────────────────────────────────────
if command -v starship >/dev/null 2>&1; then
    eval "$(starship init bash)"
fi
