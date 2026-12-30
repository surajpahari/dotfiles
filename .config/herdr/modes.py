#!/usr/bin/env python3
"""herdr with vim modes that stay on.  Usage: modes.py [herdr arguments]

herdr leaves its own normal ("NAVIGATE") mode after almost every action. This runs herdr
inside a pty, passes everything through, and in normal mode puts herdr back after each action.

  INSERT   everything goes to herdr untouched, except Alt+Tab / Alt+Esc -> NORMAL
  NORMAL   LazyVim style keys (KEYMAP below, list: Space ?), until  i / a / Esc / Alt+Tab
           any other "prefix+KEY" of config.toml works as just KEY
           ":" opens the command line (ex.sh), then you are back in NORMAL
Skip it with:  command herdr
"""
import fcntl, os, pty, re, select, signal, sys, termios, time, tty

HERDR = os.path.expanduser("~/.local/bin/herdr")
PIDFILE = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "herdr-modes.pid")  # for ex.sh
ESC = b"\x1b[27u"
PREFIX = b"\x1b[98;5u"      # Ctrl+B: must be one of keys.prefix in config.toml
NAVIGATE = b"\x1b[27;3u"    # Alt+Esc: must be in keys.workspace_picker
MOVES = {"h", "j", "k", "l", "up", "down", "left", "right"}   # herdr stays in NAVIGATE for these
DIALOGS = set("tcTWPGg?,rD")   # open a dialog / picker / resize mode: keys go there until it closes
ESC_ONLY = set("?,")           # ... where Enter doesn't close it
LEAVES = set("eQ")             # opens an editor / detaches: carry on in insert

# Normal mode keys -> what they do:  "x" = prefix+x in config.toml, "move x" = go to pane,
# "copy x" = copy mode, then x,  "ctrl+left" / "f1" = prefix + that key.
KEYMAP = {
    "C-h": "move h", "C-j": "move j", "C-k": "move k", "C-l": "move l",
    "C-left": "ctrl+left", "C-right": "ctrl+right", "C-up": "ctrl+up", "C-down": "ctrl+down",
    "x": "", "H": "p", "L": "n", "[ b": "p", "] b": "n", "g T": "p", "g t": "n",
    "C-/": "s", "C-_": "s", "C-7": "s",
    "v": "copy v", "V": "copy V", "/": "copy /", "?": "copy ?", "g g": "copy g", "G": "copy G",
    "C-u": "copy C-u", "C-d": "copy C-d", "C-b": "copy C-b", "C-f": "copy C-f",
    "space -": "s", "space |": "v", "space }": "v",
    "space space": "g", "space ,": "g", "space f f": "g", "space e": "b",
    "space b d": "X", "space b b": "f5", "space `": "f5",
    "space tab tab": "t", "space tab d": "X", "space tab [": "p", "space tab ]": "n",
    "space u Z": "z", "space f t": "s", "space q q": "Q",
    "space g g": "f3", "space a c": "f2", "space ?": "f1", "space s k": "f1",
}
for _w in ("C-w ", "space w "):
    KEYMAP.update({_w + k: v for k, v in {
        "v": "v", "s": "s", "q": "q", "c": "q", "d": "q", "m": "z", "w": "tab", "C-w": "tab", "p": "f5",
        "h": "move h", "j": "move j", "k": "move k", "l": "move l",
        "C-h": "move h", "C-j": "move j", "C-k": "move k", "C-l": "move l",
        "left": "move h", "down": "move j", "up": "move k", "right": "move l",
        "H": "H", "J": "J", "K": "K", "L": "L",
    }.items()})
STARTS = {" ".join(k.split()[:n]) for k in KEYMAP for n in range(1, len(k.split()))}
# LazyVim groups with nothing to do here: swallow both letters, so Space x q can't close a pane
STARTS |= {"space " + g for g in "cdhnprx"}
RAW = {"ctrl+left": b"\x1b[1;5D", "ctrl+right": b"\x1b[1;5C", "ctrl+up": b"\x1b[1;5A", "ctrl+down": b"\x1b[1;5B",
       "tab": b"\t", "f1": b"\x1bOP", "f2": b"\x1bOQ", "f3": b"\x1bOR", "f5": b"\x1b[15~"}

SPECIAL = {9: "tab", 13: "enter", 27: "esc", 57414: "enter"}
ARROWS = {"A": "up", "B": "down", "C": "right", "D": "left"}

CSI = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]")
STRING = re.compile(rb"\x1b[\]P_^X].*?(?:\x1b\\|\x07)", re.S)
MOUSE = re.compile(rb"\x1b\[<(\d+);\d+;\d+([Mm])")


def split(buf, flush):
    """Complete tokens at the start of buf, and what is left."""
    out = []
    while buf:
        n = 0
        if buf[0] == 0x1B:
            if buf.startswith(b"\x1b[200~"):
                end = buf.find(b"\x1b[201~")
                n = end + 6 if end >= 0 else 0
                if not n:
                    return out, buf          # never cut a paste short
            elif buf[1:2] == b"[":
                m = CSI.match(buf)
                n = m.end() if m else 0
            elif buf[1:2] and buf[1:2] in b"]P_^X":
                m = STRING.match(buf)
                n = m.end() if m else 0
            elif buf[1:2] == b"O":
                n = 3 if len(buf) > 2 else 0
            elif len(buf) > 1 and buf[1] != 0x1B:
                n = 2
            elif len(buf) > 2:
                n = 1
        else:
            c = buf[0]
            n = 1 if c < 0xC0 else 2 if c < 0xE0 else 3 if c < 0xF0 else 4
            if len(buf) < n:
                n = 0
        if not n:
            if not flush:
                break
            n = len(buf)
        out.append(buf[:n])
        buf = buf[n:]
    return out, buf


def key(tok):
    """(name, modifiers, released) of a key token, or None if it isn't a key."""
    if tok in (b"\x1b\t", b"\x1b\x1b"):
        return ("tab" if tok[1] == 9 else "esc"), 2, False
    if tok == b"\x1b":
        return "esc", 0, False
    if len(tok) == 3 and tok[:2] == b"\x1bO" and chr(tok[2]) in ARROWS:
        return ARROWS[chr(tok[2])], 0, False
    if CSI.fullmatch(tok):
        body, final = tok[2:-1].decode("latin1"), chr(tok[-1])
        if final == "Z":
            return "tab", 1, False
        if body == "27" or (final == "~" and body.startswith("27;")):   # modifyOtherKeys
            nums = body.split(";")
            if len(nums) == 3:
                return SPECIAL.get(int(nums[2]), chr(int(nums[2]))), (int(nums[1]) - 1) & 63, False
        if final not in "ABCDu" or (body and not body[0].isdigit()):
            return None
        parts = [p.split(":") for p in body.split(";")]
        num = lambda i, j, d: int(parts[i][j]) if len(parts) > i and len(parts[i]) > j and parts[i][j] else d
        mods = (num(1, 0, 1) - 1) & 63       # drop caps lock / num lock
        released = num(1, 1, 1) == 3
        if final != "u":
            return ARROWS[final], mods, released
        code = num(0, 0, 0)
        if code in SPECIAL:
            return SPECIAL[code], mods, released
        if 57344 <= code <= 63743:           # a lone Shift, Ctrl, ... or keypad key
            return "", mods, released
        text = num(2, 0, 0) or (num(0, 1, 0) if mods & 1 else 0)
        ch = chr(text or code)
        if mods & 1 and not text:
            ch = ch.upper()
        return ch, mods, released
    if tok[0] == 0x1B:
        return ("", 2, False)
    if len(tok) == 1 and tok[0] < 32:
        return SPECIAL.get(tok[0]) or chr(tok[0] + 96 if tok[0] < 27 else tok[0] + 64), 0 if tok[0] in SPECIAL else 4, False
    return tok.decode("utf8", "replace"), 0, False


class Modes:
    def __init__(self):
        self.mode = "insert"
        self.dialog = ""         # which key opened the dialog
        self.seq = ""            # keys typed so far of a sequence such as "space b"
        self.dirty = False       # copy mode: Esc clears a selection first
        self.search = False      # copy mode: typing a search

    def normal(self):
        self.mode, self.seq = "normal", ""
        return NAVIGATE

    def feed(self, tok):
        """What to send to herdr for this token."""
        k = key(tok)
        if k is None:
            return self.other(tok)
        name, mods, released = k
        if name in ("tab", "esc") and mods == 2:      # Alt+Tab / Alt+Esc
            if released:
                return b""
            if self.mode == "insert":
                return self.normal()
            if self.mode == "normal":
                self.mode = "insert"
                return ESC
            if self.mode == "popup":
                self.mode = "insert"
            return b""
        if self.mode in ("insert", "popup") or (released and self.mode != "normal"):
            return tok
        return getattr(self, "in_" + self.mode)(tok, name, mods, released)

    def other(self, tok):                             # mouse, focus, paste, terminal replies
        if self.mode != "normal":
            return tok
        if tok.startswith(b"\x1b[200~"):
            return b""
        m = MOUSE.fullmatch(tok)
        if m and int(m[1]) & ~28 <= 2:                # a click: herdr handles it outside NAVIGATE
            if m[2] == b"m":
                return tok + NAVIGATE if self.clicked() else tok
            if int(m[1]) & 3:                         # right / middle: may open a menu
                self.mode = "insert"
                return ESC + tok
            self.dirty = True
            return ESC + tok
        return tok

    def clicked(self):
        was, self.dirty = self.dirty, False
        return was

    def in_normal(self, tok, name, mods, released):
        if released or not name:
            return b""
        ctrl = mods & 4 and not mods & 58
        full = ("C-" + name if ctrl else "space" if name == " " else name)
        if self.seq or ctrl or not mods & 62:
            if self.seq and name == "esc":            # cancel a half typed sequence
                self.seq = ""
                return b""
            if mods & 58:
                self.seq = ""
                return b""
            seq = (self.seq + " " + full).strip()
            self.seq = seq if seq in STARTS else ""
            if self.seq:
                return b""
            if seq in KEYMAP:
                return self.run(KEYMAP[seq])
            if " " in seq:                            # no such sequence: do nothing
                return b""
        if name in ("i", "a", "esc") and not mods & 62:
            self.mode = "insert"
            return ESC
        if name in "{}[]" and mods & 2:               # Alt+Shift+{ / }: previous / next tab
            return ESC + tok + NAVIGATE
        if mods & 62:                                 # Ctrl/Alt/Super keys, the prefix included:
            return b""                                # not needed here, so Ctrl+W v etc. work too
        if name in MOVES:
            return tok
        if name == "enter":                           # open the workspace picked with the arrows
            return tok + NAVIGATE
        return self.run(name)

    def run(self, name):
        if not name:
            return b""
        kind, _, arg = name.partition(" ")
        if kind == "move" and arg:
            return arg.encode()
        if kind == "copy" and arg:
            self.mode, self.dirty, self.search = "copy", False, False
            raw = bytes([ord(arg[2]) - 96]) if arg.startswith("C-") else arg.encode()
            enter = ESC + PREFIX + b"V"
            return enter + self.in_copy(raw, arg[-1], 4 if arg.startswith("C-") else 0, False)
        act = ESC + PREFIX + RAW.get(name, name.encode())
        if name == ":":
            self.popup()
        elif name in DIALOGS:
            self.mode, self.dialog = "dialog", name
        elif name in ("f1", "f3"):                    # popups that run less / lazygit
            self.popup()
        elif name in LEAVES:
            self.mode = "insert"
        else:
            return act + NAVIGATE
        return act

    def popup(self):
        """A popup is about to open: keys go to it until its script signals us."""
        self.mode = "popup"
        try:
            with open(PIDFILE, "w") as f:
                f.write(str(os.getpid()))
        except OSError:
            pass

    def in_dialog(self, tok, name, mods, released):
        if name == "esc" and self.dialog == "D":      # herdr itself returns to NAVIGATE here
            self.mode = "normal"
            return tok
        closes = name == "esc" or (name == "enter" and self.dialog not in ESC_ONLY)
        return tok + self.normal() if closes else tok

    def in_copy(self, tok, name, mods, released):
        if self.search:
            self.search = name not in ("enter", "esc")
            return tok
        if mods & 62:
            return tok
        if name in ("/", "?"):
            self.search = self.dirty = True
        elif name in ("v", "V", " "):
            self.dirty = True
        elif name == "esc" and self.dirty:
            self.dirty = False
        elif name in ("q", "y", "enter", "esc"):
            self.dirty = False
            return tok + self.normal()
        return tok


def main():
    args = [HERDR, *sys.argv[1:]]
    if not (os.isatty(0) and os.isatty(1)):
        os.execv(HERDR, args)
    size = fcntl.ioctl(0, termios.TIOCGWINSZ, b"\0" * 8)
    pid, fd = pty.fork()
    if pid == 0:
        fcntl.ioctl(0, termios.TIOCSWINSZ, size)
        os.execv(HERDR, args)

    rsig, wsig = os.pipe()
    os.set_blocking(wsig, False)
    signal.set_wakeup_fd(wsig, warn_on_full_buffer=False)
    signal.signal(signal.SIGWINCH, lambda *_: None)
    signal.signal(signal.SIGUSR1, lambda *_: None)     # ex.sh: the command line has closed
    os.set_blocking(fd, False)
    saved = termios.tcgetattr(0)
    modes, buf, pending, resume = Modes(), b"", b"", 0.0
    try:
        tty.setraw(0)
        while True:
            now = time.monotonic()
            if resume and now >= resume:
                resume = 0.0
                pending += modes.normal()
            wait = 0.03 if buf else None
            if resume:
                wait = max(0.0, resume - now)
            r, w, _ = select.select([fd, rsig] + ([] if resume else [0]), [fd] if pending else [], [], wait)
            if rsig in r:
                sigs = os.read(rsig, 64)
                if signal.SIGWINCH in sigs:
                    fcntl.ioctl(fd, termios.TIOCSWINSZ, fcntl.ioctl(0, termios.TIOCGWINSZ, b"\0" * 8))
                if signal.SIGUSR1 in sigs and modes.mode == "popup":
                    resume = time.monotonic() + 0.25   # let the popup disappear; typing waits
            if fd in r:
                try:
                    data = os.read(fd, 65536)
                except BlockingIOError:
                    data = None
                except OSError:
                    break
                if data == b"":
                    break
                while data:
                    data = data[os.write(1, data):]
            if 0 in r:
                data = os.read(0, 65536)
                if not data:
                    break
                toks, buf = split(buf + data, False)
                pending += b"".join(map(modes.feed, toks))
            elif buf and not r and not resume:
                toks, buf = split(buf, True)
                pending += b"".join(map(modes.feed, toks))
            if pending:
                try:
                    pending = pending[os.write(fd, pending):]
                except BlockingIOError:
                    pass
                except OSError:
                    break
    finally:
        termios.tcsetattr(0, termios.TCSAFLUSH, saved)
        os.close(fd)
    sys.exit(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) & 255)


if __name__ == "__main__":
    main()
