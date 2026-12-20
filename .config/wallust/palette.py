#!/usr/bin/env python3
"""Mini wallust: build a dark 16-color palette from a wallpaper and render the
templates listed in ~/.config/wallust/wallust.toml (same {{color1}} / {{x | strip}}
syntax). Used by hypr/scripts/wallpaper.sh when the real wallust isn't installed.

    palette.py <image>
"""
import colorsys
import os
import re
import sys
import tomllib

from PIL import Image

HOME = os.path.expanduser("~")
CONF_DIR = os.path.join(HOME, ".config", "wallust")


def hexc(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(c * 255))) for c in rgb)


def hls(rgb):
    return colorsys.rgb_to_hls(*rgb)


def from_hls(h, l, s):
    return colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))


def dominant_colors(path, n=16):
    im = Image.open(path).convert("RGB")
    im.thumbnail((256, 256))
    q = im.quantize(colors=n, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    out = []
    for count, idx in sorted(q.getcolors(), reverse=True):
        rgb = tuple(v / 255 for v in pal[idx * 3: idx * 3 + 3])
        out.append((count, rgb))
    return out


def hue_dist(a, b):
    d = abs(a - b) % 1.0
    return min(d, 1 - d)


def build_palette(path):
    cols = dominant_colors(path)
    total = sum(c for c, _ in cols)

    # background: the darkest of the common colors, pushed very dark
    common = [rgb for c, rgb in cols if c / total > 0.02] or [rgb for _, rgb in cols]
    h, l, s = hls(min(common, key=lambda rgb: hls(rgb)[1]))
    bg = from_hls(h, 0.07, min(s, 0.45))

    # foreground: the lightest color, made a soft near-white with a hint of its hue
    h2, _, s2 = hls(max((rgb for _, rgb in cols), key=lambda rgb: hls(rgb)[1]))
    fg = from_hls(h2, 0.87, min(s2, 0.25))

    # accents: real colors from the image (greys have meaningless hues, so skip them),
    # vivid ones first, weighted by how much of the image they cover
    tinted = [(c, rgb) for c, rgb in cols if hls(rgb)[2] >= 0.12 and 0.08 < hls(rgb)[1] < 0.92]
    scored = sorted(tinted, key=lambda cr: hls(cr[1])[2] * (cr[0] / total) ** 0.35, reverse=True)
    accents = []
    for _, rgb in scored:
        if all(hue_dist(hls(rgb)[0], hls(a)[0]) > 0.05 for a in accents):
            accents.append(rgb)
        if len(accents) == 6:
            break
    if not accents:                               # black & white image: cool steel blue
        accents = [from_hls(0.58, 0.5, 0.35)]
    # not enough distinct hues: fill with close neighbours of the ones we have
    # (analogous shades), never invent unrelated colors
    shifts = [0.035, -0.035, 0.07, -0.07, 0.105]
    i = 0
    while len(accents) < 6:
        h, l, s = hls(accents[i % len(accents)])
        accents.append(from_hls(h + shifts[i % len(shifts)], l, s))
        i += 1

    def tune(rgb, lo, hi, min_sat):               # readable on the dark background, not pastel
        h, l, s = hls(rgb)
        return from_hls(h, min(max(l, lo), hi), max(s, min_sat))

    base = [tune(a, 0.50, 0.62, 0.55) for a in accents]
    bright = [tune(a, 0.66, 0.74, 0.65) for a in accents]
    bh, bl, bs = hls(bg)

    p = {
        "background": bg,
        "foreground": fg,
        "cursor": base[0],
        "color0": from_hls(bh, 0.12, bs),
        "color7": from_hls(hls(fg)[0], 0.75, hls(fg)[2]),
        "color8": from_hls(bh, 0.32, min(bs, 0.25)),
        "color15": from_hls(hls(fg)[0], 0.94, hls(fg)[2]),
    }
    for i in range(6):
        p[f"color{i + 1}"] = base[i]
        p[f"color{i + 9}"] = bright[i]
    return {k: hexc(v) for k, v in p.items()}


def render(palette, wallpaper):
    with open(os.path.join(CONF_DIR, "wallust.toml"), "rb") as f:
        templates = tomllib.load(f).get("templates", {})
    values = dict(palette, wallpaper=wallpaper)

    def sub(m):
        key, filt = m.group(1), m.group(2)
        v = values.get(key, m.group(0))
        return v.lstrip("#") if filt == "strip" else v

    for name, t in templates.items():
        src = os.path.join(CONF_DIR, "templates", t["template"])
        dst = os.path.expanduser(t["target"])
        with open(src) as f:
            text = re.sub(r"\{\{\s*(\w+)\s*(?:\|\s*(\w+)\s*)?\}\}", sub, f.read())
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "w") as f:
            f.write(text)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    img = os.path.abspath(sys.argv[1])
    pal = build_palette(img)
    render(pal, img)
    print(" ".join(f"{k}={v}" for k, v in pal.items() if k in ("background", "foreground", "color1", "color2", "color3")))
