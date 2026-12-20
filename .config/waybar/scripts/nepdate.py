#!/usr/bin/env python3
"""Waybar: today's date in AD and Bikram Sambat (Nepali), e.g. "20 Dec | Poush 5".

Month lengths are copied from the nepali-datetime package (calendar_bs.csv).
Covers BS 2075-2090 (AD Apr 2018 - Apr 2034); extend TABLE to go further.
"""
import datetime as dt
import json

ANCHOR_AD = dt.date(2018, 4, 14)   # = BS 2075 Baisakh 1
ANCHOR_BS_YEAR = 2075
TABLE = {
    2075: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2076: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2077: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2078: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2079: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2080: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2081: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2082: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2083: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2084: [31, 31, 32, 31, 31, 30, 30, 30, 29, 30, 30, 30],
    2085: [31, 32, 31, 32, 30, 31, 30, 30, 29, 30, 30, 30],
    2086: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 30, 30],
    2087: [31, 31, 32, 31, 31, 31, 30, 29, 30, 30, 30, 30],
    2088: [30, 31, 32, 32, 30, 31, 30, 30, 29, 30, 30, 30],
    2089: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 30, 30],
    2090: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 30, 30],
}
MONTHS = ["Baisakh", "Jestha", "Asar", "Shrawan", "Bhadra", "Asoj",
          "Kartik", "Mangsir", "Poush", "Magh", "Falgun", "Chaitra"]


def to_bs(day: dt.date):
    left = (day - ANCHOR_AD).days
    for year in sorted(TABLE):
        for m, length in enumerate(TABLE[year]):
            if left < length:
                return year, m, left + 1
            left -= length
    return None


today = dt.date.today()
bs = to_bs(today)
ad = today.strftime("%-d %b")
if bs:
    y, m, d = bs
    text = f"{ad} | {MONTHS[m]} {d}"
    tip = f"{today:%A %d %B %Y}\nBS {y} {MONTHS[m]} {d}"
else:
    text, tip = ad, "BS date out of range: extend TABLE in nepdate.py"
import sys
if "--plain" in sys.argv:        # for hyprlock: "Sunday 20 December | Poush 5"
    print(f"{today:%A %d %B} | {MONTHS[m]} {d}" if bs else f"{today:%A %d %B}")
else:
    print(json.dumps({"text": text, "tooltip": tip}))
