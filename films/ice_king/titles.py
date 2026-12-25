"""Typography for the v10 edit. Times in seconds on the locked v9 mix."""

from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

PAPER = "#fff8e9"
ICE = "#b8e8ff"
GOLD = "#ffcf8d"

# Keep the key value stable from its first readable frame.
CUES = [
    (1.62, 5.61, "FEBRUARY  1806", "Boston Harbor"),
    (9.31, 11.30, "CARGO  /  POND ICE", "130 tons"),
    (17.60, 22.66, "FEBRUARY  1806", "Boston Gazette"),
    (24.56, 27.54, "AGE  22", "Frederic Tudor"),
    (44.20, 46.47, "MARCH  1806", "Martinique"),
    (58.65, 62.20, "FIRST VOYAGE  /  LOSS", "$4,500"),
    (67.57, 68.85, "1812", "Debtors’ prison"),
    (78.52, 80.69, "FREDERIC TUDOR  /  1815", "“Pursued by sheriffs to the very wharf.”"),
    (101.60, 103.89, "1825", "New England"),
    (114.98, 117.88, "CUTTING COST  /  PER TON", "30¢ to 10¢"),
    (124.43, 126.73, "FOR BARTENDERS", "A year of free ice"),
    (137.75, 139.10, "BOSTON  /  LOADED", "180 tons"),
    (139.11, 142.25, "FOUR MONTHS AT SEA", "16,000 miles"),
    (147.21, 148.84, "SEPTEMBER  1833", "Calcutta"),
    (155.96, 158.82, "CALCUTTA  /  STILL FROZEN", "100 tons"),
    (160.62, 164.12, "DEBT PAID OFF", "$250,000"),
    (166.36, 172.05, "WINTER  1846", "Concord, Massachusetts"),
    (180.40, 183.16, "WALDEN POND", "Henry David Thoreau"),
]


@lru_cache(maxsize=24)
def lettering(label, title):
    numeric = any(c.isdigit() for c in title)
    quote = title.startswith("“")
    font = ImageFont.truetype(
        "BOD_I.TTF" if quote else "BOD_B.TTF", 69 if quote else 122 if numeric else 86
    )
    small = ImageFont.truetype("bahnschrift.ttf", 34)
    wide = max(font.getlength(title), small.getlength(label) + 108)
    if title == "100 tons":
        wide = 880
    im = Image.new("RGBA", (int(wide) + 90, 246))
    d = ImageDraw.Draw(im)
    d.line((40, 58, 118, 58), GOLD, 4)
    d.text((140, 70), label, GOLD, font=small, anchor="ls")
    d.text((38, 192 if numeric else 170), title, ICE if numeric else PAPER, font=font, anchor="ls")
    if title == "100 tons":
        d.text(
            (485, 178),
            "of 180 tons loaded",
            PAPER,
            font=ImageFont.truetype("BOD_I.TTF", 53),
            anchor="ls",
        )
        # Eighteen equal divisions echo the stacked cargo, ten tons each.
        for k in range(18):
            x = 487 + k * 22
            d.rectangle((x, 103, x + 17, 126), fill=ICE if k < 10 else None, outline=PAPER, width=2)
    return im


def overlay(film, sc, frame):
    time = frame / 30
    for start, end, label, title in CUES:
        if start <= time < end:
            a = film.ease((time - start) / 0.26)
            x, y = 65, 624
            if title == "Frederic Tudor":
                y = 330
            if title == "A year of free ice":
                y = 115
            return lettering(label, title), x, y + round((1 - a) * 18), a, 0.62
    sh, *_ = film.shot_at(sc, time - sc["_start"], sc["_duration"])
    # Remove the complete old cue, including its lead-in and fade.
    if (
        any(it["kind"] == "number" for it in sh.get("items", []))
        or sh.get("shot")
        in (
            "bar_man",
            "chase",
            "walden_close",
            "type",
            "cell",
            "quay_wide",
            "pond_wide",
            "dock_wide",
            "calcutta_shut",
        )
        or (sh.get("shot") == "dock_tudor" and sh.get("labels"))
    ):
        return None, 0, 0, 0, 0
    at = film._packed_text(sc["_text"]).get(str(frame))
    if not at:
        return None, 0, 0, 0, 0
    with Image.open(Path(sc["_text"]) / at[0]) as f:
        im = f.convert("RGBA")
    return im, at[1], at[2], 1, 0.22 if sh.get("items") else 0.08


@lru_cache(maxsize=4)
def disclosure(note):
    font = ImageFont.truetype("bahnschrift.ttf", 29)
    im = Image.new("RGBA", (int(font.getlength(note)) + 36, 56), (8, 15, 23, 172))
    ImageDraw.Draw(im).text((18, 38), note, PAPER, font=font, anchor="ls")
    return im


def credit(raw, note):
    if not note:
        return raw
    im = Image.frombytes("RGBA", (1920, 960), raw)
    label = disclosure(note)
    im.alpha_composite(label, (1830 - label.width, 824))
    return im.tobytes()
