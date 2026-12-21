#!/usr/bin/env python3
"""YouTube music: search, queue and playlists.
  Super+Y        workspace Y: the player panel (now playing, progress, queue, keys)
  Super+Shift+Y  the quick menu below, from anywhere

Menu (wofi):
  Search          type, pick a song, then: play now / play next / add to queue /
                  add to a playlist
  Playlists       play, shuffle, browse songs (play from one / remove one), delete
  Add playing song to a playlist
  Queue           what's coming up; pick one to jump to it
  Stop

How it plays: yt-dlp downloads the audio to ~/.cache/ytmusic (YouTube refuses mpv's
own requests with 403), then one mpv in the background plays the files, so seeking,
next/previous, media keys and waybar's "now playing" all work.
Playlists are plain text files in ~/Music/playlists/<name>.tsv  (id <TAB> title).
Needs: mpv mpv-mpris wofi (apt), yt-dlp from pipx.
"""
import json
import os
import random
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
os.environ["PATH"] = f"{HOME}/.local/bin:{os.environ.get('PATH', '')}"   # pipx yt-dlp first
RUN = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
SOCK = str(RUN / "ytmusic.sock")
LOG = RUN / "ytmusic.log"
LOADER_PID = RUN / "ytmusic-loader.pid"
CACHE = HOME / ".cache/ytmusic"
TITLES = CACHE / "titles.json"
PLAYLISTS = HOME / "Music/playlists"
CACHE_LIMIT = 3 * 1024**3        # delete old cached songs (not in a playlist) above 3 GB

I_SEARCH, I_LIST, I_ADD, I_QUEUE = "\uf002", "\uf03a", "\uf067", "\uf0ca"
I_STOP, I_PLAY, I_NEXT = "\uf04d", "\uf04b", "\uf051"
I_SHUF, I_DEL, I_STAR, I_NOW = "\uf074", "\uf1f8", "\uf005", "\uf028"


# ── small helpers ────────────────────────────────────────────────────────────
def log(msg):
    with open(LOG, "a") as f:
        f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")


def notify(title, body="", urgent=False):
    cmd = ["notify-send", "-a", "YouTube", "-t", "4000"]
    if urgent:
        cmd += ["-u", "critical"]
    subprocess.run(cmd + [title, body])


def wofi(prompt, options=None):
    """Show a menu (options) or a text box (no options). Returns the choice or None."""
    cmd = ["wofi", "--dmenu", "-i", "--prompt", prompt, "--cache-file", "/dev/null", "--width", "620"]
    if options is None:
        cmd += ["--lines", "1", "--height", "70"]
    else:
        cmd += ["--lines", str(min(len(options), 12) + 1)]
    r = subprocess.run(cmd, input="\n".join(options or []), capture_output=True, text=True)
    choice = r.stdout.strip()
    return choice if r.returncode == 0 and choice else None


def pick(prompt, items, label):
    """Menu over items; returns the chosen item (or None)."""
    labels = [label(x) for x in items]
    choice = wofi(prompt, labels)
    return items[labels.index(choice)] if choice in labels else None


def load_titles():
    try:
        return json.loads(TITLES.read_text())
    except (OSError, ValueError):
        return {}


def remember_title(vid, title):
    t = load_titles()
    if t.get(vid) != title:
        t[vid] = title
        TITLES.write_text(json.dumps(t, ensure_ascii=False, indent=0))


# ── mpv (one instance, controlled through its IPC socket) ──────────────────────
def mpv(*command):
    """Send a command to the running mpv. Returns its reply dict, or None if mpv isn't running."""
    try:
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(3)
        s.connect(SOCK)
    except OSError:
        return None
    with s:
        s.sendall((json.dumps({"command": list(command)}) + "\n").encode())
        buf = b""
        try:
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    return None
                buf += chunk
                *lines, buf = buf.split(b"\n")
                for line in lines:
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    if "error" in msg:          # the reply (other lines are events)
                        return msg
        except OSError:
            return None


def prop(name):
    r = mpv("get_property", name)
    return r.get("data") if r and r.get("error") == "success" else None


def running():
    return prop("pid") is not None


def ensure_mpv():
    if running():
        return True
    subprocess.run(["pkill", "-f", "--", "--title=ytplay"])     # old pipe-based player, if any
    try:
        os.unlink(SOCK)
    except FileNotFoundError:
        pass
    with open(LOG, "a") as out:
        subprocess.Popen(
            ["mpv", "--idle=yes", "--no-video", "--no-terminal", "--title=ytplay",
             f"--input-ipc-server={SOCK}"],
            stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
    for _ in range(50):
        if running():
            return True
        time.sleep(0.1)
    notify("YouTube", "mpv didn't start (see the log)", urgent=True)
    return False


def load(path, title, mode):
    """mode: replace | append-play | insert-next"""
    raw = title.encode()
    opts = f"force-media-title=%{len(raw)}%{title}"             # %n% = length-escaped value
    mpv("loadfile", str(path), mode, -1, opts)
    if mode == "replace":
        mpv("set_property", "pause", False)


def current_song():
    path = prop("path")
    if not path:
        return None
    vid = Path(path).stem
    return vid, load_titles().get(vid) or prop("media-title") or vid


# ── YouTube (yt-dlp) ─────────────────────────────────────────────────────────
def search(query):
    r = subprocess.run(
        ["yt-dlp", "--flat-playlist", "--no-warnings", "--match-filter", "!is_live",
         "--print", "%(id)s\t%(title)s\t%(channel,uploader|)s\t%(duration_string|)s",
         f"ytsearch15:{query}"], capture_output=True, text=True)
    songs = []
    for line in r.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 4 and parts[0]:
            songs.append(dict(id=parts[0], title=parts[1], channel=parts[2], dur=parts[3]))
    return songs


def cached(vid):
    return next((p for p in CACHE.glob(f"{vid}.*")
                 if p.suffix not in (".part", ".json", ".ytdl") and p.name != "titles.json"), None)


def fetch(vid, title):
    """Download the audio (once) and return its path."""
    remember_title(vid, title)
    p = cached(vid)
    if p:
        p.touch()
        return p
    r = subprocess.run(
        ["yt-dlp", "-q", "--no-warnings", "--no-playlist", "-f", "bestaudio/best",
         "-o", str(CACHE / "%(id)s.%(ext)s"), "--print", "after_move:filepath", "--no-simulate",
         f"https://www.youtube.com/watch?v={vid}"], capture_output=True, text=True)
    out = r.stdout.strip().splitlines()
    if r.returncode != 0 or not out or not Path(out[-1]).exists():
        err = (r.stderr.strip().splitlines() or ["download failed"])[-1]
        log(f"fetch {vid} failed: {r.stderr.strip()}")
        notify(f"Couldn't get: {title}", err[:160], urgent=True)
        return None
    trim_cache()
    return Path(out[-1])


def trim_cache():
    files = [p for p in CACHE.iterdir() if p.is_file() and p.name != "titles.json"]
    total = sum(p.stat().st_size for p in files)
    if total <= CACHE_LIMIT:
        return
    keep = {s[0] for name in playlist_names() for s in read_playlist(name)}
    for p in sorted(files, key=lambda p: p.stat().st_mtime):
        if total <= CACHE_LIMIT:
            break
        if p.stem not in keep:
            total -= p.stat().st_size
            p.unlink()


# ── playlists: ~/Music/playlists/<name>.tsv ──────────────────────────────────
def playlist_names():
    return sorted(p.stem for p in PLAYLISTS.glob("*.tsv"))


def read_playlist(name):
    try:
        lines = (PLAYLISTS / f"{name}.tsv").read_text().splitlines()
    except OSError:
        return []
    return [tuple(l.split("\t", 1)) for l in lines if "\t" in l]


def write_playlist(name, songs):
    (PLAYLISTS / f"{name}.tsv").write_text("".join(f"{v}\t{t}\n" for v, t in songs))


def add_to_playlist(vid, title):
    new = f"{I_ADD}  New playlist…"
    names = playlist_names()
    choice = wofi(f"add “{title[:40]}” to", [new] + [f"{I_LIST}  {n}" for n in names])
    if not choice:
        return
    if choice == new:
        name = wofi("new playlist name")
        if not name:
            return
        name = re.sub(r"[/\\\t\n]", "-", name).strip()
    else:
        name = choice.split("  ", 1)[1]
    songs = read_playlist(name)
    if any(v == vid for v, _ in songs):
        notify("Already there", f"{title}\nis in “{name}”")
        return
    write_playlist(name, songs + [(vid, title)])
    notify(f"Added to “{name}”", title)
    # keep the song cached for later offline-ish playback
    subprocess.Popen([sys.executable, __file__, "--prefetch", vid, title], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ── playing ──────────────────────────────────────────────────────────────────
def stop_loader():
    """Stop a previous playlist loader that may still be appending songs."""
    try:
        os.kill(int(LOADER_PID.read_text()), signal.SIGTERM)
    except (OSError, ValueError):
        pass


def play_song(vid, title, mode):
    if not ensure_mpv():
        return
    if mode == "replace":
        stop_loader()
    notify({"replace": f"{I_PLAY}  Loading", "insert-next": f"{I_NEXT}  Playing next",
            "append-play": f"{I_QUEUE}  Queued"}[mode], title)
    path = fetch(vid, title)
    if path:
        load(path, title, mode)


def play_list(songs, label):
    """Play songs in order: start the first right away, append the rest as they download."""
    if not songs or not ensure_mpv():
        return
    stop_loader()
    if os.fork():                       # parent returns to the menu; child keeps loading
        return
    os.setsid()
    LOADER_PID.write_text(str(os.getpid()))
    notify(f"{I_PLAY}  {label}", f"{len(songs)} songs, starting with:\n{songs[0][1]}")
    first = True
    for vid, title in songs:
        path = fetch(vid, title)
        if not path:
            continue
        load(path, title, "replace" if first else "append-play")
        first = False
    try:
        if LOADER_PID.read_text() == str(os.getpid()):
            LOADER_PID.unlink()
    except OSError:
        pass
    os._exit(0)


# ── menus ────────────────────────────────────────────────────────────────────
def menu_search():
    query = wofi("search youtube")
    if not query:
        return
    notify("YouTube", f"Searching: {query}")
    songs = search(query)
    if not songs:
        notify("YouTube", f"No results for: {query}")
        return
    s = pick(query, songs, lambda s: f"{s['title']}  ·  {s['channel']}  ·  {s['dur']}")
    if not s:
        return
    has_player = running() and prop("path")
    actions = [f"{I_PLAY}  Play now"]
    if has_player:
        actions += [f"{I_NEXT}  Play next", f"{I_QUEUE}  Add to queue"]
    actions += [f"{I_STAR}  Add to playlist…"]
    a = wofi(s["title"][:50], actions)
    if not a:
        return
    if "Play now" in a:
        play_song(s["id"], s["title"], "replace")
    elif "Play next" in a:
        play_song(s["id"], s["title"], "insert-next")
    elif "Add to queue" in a:
        play_song(s["id"], s["title"], "append-play")
    else:
        add_to_playlist(s["id"], s["title"])


def menu_playlists():
    names = playlist_names()
    if not names:
        notify("No playlists yet", "Search a song and pick “Add to playlist…”")
        return
    name = pick("playlists", names, lambda n: f"{I_LIST}  {n}   ({len(read_playlist(n))} songs)")
    if not name:
        return
    songs = read_playlist(name)
    a = wofi(name, [f"{I_PLAY}  Play", f"{I_SHUF}  Shuffle", f"{I_LIST}  Songs…", f"{I_DEL}  Delete playlist"])
    if not a:
        return
    if a.endswith("Play"):
        play_list(songs, name)
    elif "Shuffle" in a:
        play_list(random.sample(songs, len(songs)), f"{name} (shuffled)")
    elif "Songs" in a:
        idx = pick(name, list(range(len(songs))), lambda i: f"{i + 1:>2}. {songs[i][1]}")
        if idx is None:
            return
        b = wofi(songs[idx][1][:50], [f"{I_PLAY}  Play from here", f"{I_DEL}  Remove from “{name}”"])
        if b and "Play from here" in b:
            play_list(songs[idx:], name)
        elif b and "Remove" in b:
            write_playlist(name, songs[:idx] + songs[idx + 1:])
            notify(f"Removed from “{name}”", songs[idx][1])
    elif "Delete" in a:
        if wofi(f"delete “{name}”?", [f"{I_DEL}  Yes, delete {name}", "Cancel"]) == f"{I_DEL}  Yes, delete {name}":
            (PLAYLISTS / f"{name}.tsv").unlink()
            notify("Playlist deleted", name)


def menu_queue():
    pl = prop("playlist") or []
    titles = load_titles()
    if not pl:
        notify("Queue is empty")
        return
    def label(i):
        e = pl[i]
        t = titles.get(Path(e["filename"]).stem, Path(e["filename"]).stem)
        return f"{I_NOW if e.get('current') else '   '}  {i + 1:>2}. {t}"
    i = pick("queue", list(range(len(pl))), label)
    if i is not None:
        mpv("playlist-play-index", i)
        mpv("set_property", "pause", False)


def fmt(t):
    if t is None:
        return "--:--"
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def spawn(*args):
    """Run one of this script's menus in the background (so the panel keeps updating)."""
    subprocess.Popen([sys.executable, __file__, *args], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


PANEL_KEYS = ("s search   p playlists   a add to playlist   space pause   n/b next/prev   "
              "←/→ seek   +/- volume   ↑/↓ + enter play   d remove   r shuffle   x stop   q hide")


def panel(scr):
    """The player screen that lives in workspace Y (Super+Y)."""
    import curses
    curses.curs_set(0)
    curses.use_default_colors()
    curses.init_pair(1, 4, -1)      # accent (wallpaper color4)
    curses.init_pair(2, 8, -1)      # dim
    curses.init_pair(3, 1, -1)      # second accent
    curses.init_pair(4, 15, -1)     # bright white
    ACC, DIM, ACC2, WHITE = (curses.color_pair(i) for i in (1, 2, 3, 4))
    BOLD = curses.A_BOLD
    scr.timeout(500)
    sel, top = None, 0

    while True:
        h, w = scr.getmaxyx()
        scr.erase()

        def put(y, x, text, attr=0):
            if 0 <= y < h and x < w - 1:
                try:
                    scr.addnstr(y, x, text, w - 1 - x, attr)
                except curses.error:
                    pass

        up = running()
        pl = (prop("playlist") or []) if up else []
        cur = prop("playlist-pos") if up else None
        title = prop("media-title") if up and cur is not None and cur >= 0 else None
        paused = prop("pause") if up else None
        pos, dur = (prop("time-pos"), prop("duration")) if title else (None, None)
        vol = prop("volume") if up else None
        titles = load_titles()
        if title:                                   # prefer the real song name over a file name
            path = prop("path")
            title = titles.get(Path(path).stem, title) if path else title

        put(1, 3, "♪  Y O U T U B E", ACC | BOLD)
        state = "■ stopped" if not title else ("⏸ paused" if paused else "▶ playing")
        put(1, max(3, w - len(state) - 4), state, (DIM if not title or paused else ACC2) | BOLD)

        if title:
            put(3, 3, title, WHITE | BOLD)
            bw = max(10, w - 22)
            frac = min(1.0, (pos or 0) / dur) if dur else 0
            filled = int(bw * frac)
            put(5, 3, fmt(pos), DIM)
            put(5, 10, "━" * filled, ACC | BOLD)
            put(5, 10 + filled, "●", ACC2 | BOLD)
            put(5, 11 + filled, "─" * max(0, bw - filled - 1), DIM)
            put(5, 11 + bw + 1, fmt(dur), DIM)
            if vol is not None:
                n = int(round(vol / 10))
                put(7, 3, "vol ", DIM)
                put(7, 7, "▮" * min(n, 10), ACC)
                put(7, 7 + min(n, 10), "▯" * max(0, 10 - n), DIM)
                put(7, 18, f"{int(vol)}%", DIM)
        else:
            put(3, 3, "Nothing playing", WHITE | BOLD)
            put(4, 3, "press  s  to search YouTube   or   p  for your playlists", DIM)

        # queue
        put(9, 3, f"QUEUE  ({len(pl)})" if pl else "QUEUE  (empty)", ACC | BOLD)
        list_top, list_h = 10, max(1, h - 13)
        if pl:
            if sel is None or sel >= len(pl):
                sel = cur if cur is not None and cur >= 0 else 0
            top = min(max(top, sel - list_h + 1), sel)
            top = max(0, min(top, max(0, len(pl) - list_h)))
            for row, i in enumerate(range(top, min(len(pl), top + list_h))):
                stem = Path(pl[i]["filename"]).stem
                name = titles.get(stem, stem)
                now = i == cur
                line = f" {'♪' if now else ' '} {i + 1:>2}. {name}"
                attr = (ACC2 | BOLD) if now else WHITE
                if i == sel:
                    attr |= curses.A_REVERSE
                put(list_top + row, 3, line.ljust(w - 7), attr)

        # key help, wrapped to the window width
        words, lines, line = PANEL_KEYS.split("   "), [], ""
        for item in words:
            if len(line) + len(item) + 3 > w - 6 and line:
                lines.append(line)
                line = ""
            line += (item + "   ")
        lines.append(line)
        for k, l in enumerate(lines[-2:]):
            put(h - 2 - len(lines[-2:]) + 1 + k, 3, l, DIM)

        scr.refresh()
        key = scr.getch()
        if key == -1:
            continue
        ch = chr(key) if 0 <= key < 256 else ""
        if ch in ("q", "\x1b"):
            subprocess.run(["hyprctl", "dispatch", "togglespecialworkspace", "Y"], capture_output=True)
        elif ch == "s":
            spawn("--search")
        elif ch in ("p", "l"):
            spawn("--playlists")
        elif ch == "a" and title:
            spawn("--add-current")
        elif ch == " ":
            mpv("cycle", "pause")
        elif ch == "n":
            mpv("playlist-next")
        elif ch == "b":
            mpv("playlist-prev")
        elif key == curses.KEY_RIGHT:
            mpv("seek", 10)
        elif key == curses.KEY_LEFT:
            mpv("seek", -10)
        elif ch in ("+", "="):
            mpv("add", "volume", 5)
        elif ch == "-":
            mpv("add", "volume", -5)
        elif key == curses.KEY_UP and pl:
            sel = max(0, sel - 1)
        elif key == curses.KEY_DOWN and pl:
            sel = min(len(pl) - 1, sel + 1)
        elif key in (10, 13, curses.KEY_ENTER) and pl:
            mpv("playlist-play-index", sel)
            mpv("set_property", "pause", False)
        elif (ch == "d" or key == curses.KEY_DC) and pl:
            mpv("playlist-remove", sel)
        elif ch == "r" and pl:
            mpv("playlist-shuffle")
        elif ch == "x":
            stop_loader()
            mpv("stop")


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    PLAYLISTS.mkdir(parents=True, exist_ok=True)
    args = sys.argv[1:]
    if args[:1] == ["--prefetch"] and len(args) == 3:
        fetch(args[1], args[2])
        return
    if args[:1] == ["--panel"]:
        import curses
        while True:                      # keep the panel alive even if it ever crashes
            try:
                curses.wrapper(panel)
            except KeyboardInterrupt:
                return
            except Exception as e:       # noqa: BLE001 - log it and redraw
                log(f"panel error: {e!r}")
                time.sleep(1)
    if subprocess.run(["pkill", "-x", "wofi"]).returncode == 0:   # menu open: close it (toggle)
        return
    if args[:1] == ["--search"]:
        menu_search()
        return
    if args[:1] == ["--playlists"]:
        menu_playlists()
        return
    if args[:1] == ["--add-current"]:
        now = current_song() if running() else None
        if now:
            add_to_playlist(*now)
        return

    now = current_song() if running() else None
    items = [f"{I_SEARCH}  Search YouTube", f"{I_LIST}  Playlists"]
    if now:
        items += [f"{I_STAR}  Add playing song to a playlist", f"{I_QUEUE}  Queue", f"{I_STOP}  Stop"]
    prompt = f"♪ {now[1][:45]}" if now else "music"
    c = wofi(prompt, items)
    if not c:
        return
    if "Search" in c:
        menu_search()
    elif "Playlists" in c:
        menu_playlists()
    elif "Add playing" in c:
        add_to_playlist(*now)
    elif "Queue" in c:
        menu_queue()
    elif "Stop" in c:
        stop_loader()
        mpv("stop")


if __name__ == "__main__":
    main()
