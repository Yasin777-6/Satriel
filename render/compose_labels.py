"""Add the product name and part labels to a render from render_glasses.py.

    python3 compose_labels.py <raw.png> <out.jpg>

Reads <raw>.labels.json written next to the render. Needs Pillow.
"""

import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

FONTS = "/usr/share/fonts/truetype/noto/"
INK = (24, 26, 30)
GREY = (110, 114, 120)
ORANGE = (230, 107, 20)

raw, out = sys.argv[1], sys.argv[2]
meta = json.load(open(os.path.splitext(raw)[0] + ".labels.json"))
img = Image.open(raw).convert("RGB")
W, H = img.size
k = W / 1920
d = ImageDraw.Draw(img)


def font(weight, size):
    return ImageFont.truetype(FONTS + f"NotoSans-{weight}.ttf", round(size * k))


def spaced(xy, s, f, fill, spacing):
    """Letter-spaced text (Pillow has no tracking)."""
    x, y = xy
    for ch in s:
        d.text((x, y), ch, font=f, fill=fill)
        x += d.textlength(ch, font=f) + spacing * k
    return x


name = meta["product"]
footer = "Concept render, not a photo of the prototype."

if meta["view"] == "hero":
    x, y = 90 * k, H - 330 * k
    spaced((x + 4 * k, y), "ORDANA", font("Bold", 30), ORANGE, 12)
    d.text((x, y + 30 * k), name, font=font("Black", 150), fill=INK)
    d.text((x + 6 * k, y + 228 * k), "Glasses that help you guard your gaze.", font=font("Medium", 34), fill=GREY)
    d.text((W - 40 * k, H - 36 * k), footer, font=font("Regular", 20), fill=GREY, anchor="rs")
else:
    title = {"exploded": "Inside the glasses", "parts": "Parts for the first prototype"}[meta["view"]]
    x = 56 * k
    end = spaced((x, 40 * k), "ORDANA ", font("Bold", 24), ORANGE, 8)
    d.text((end, 40 * k), name, font=font("Black", 24), fill=INK)
    d.text((x - 2 * k, 70 * k), title, font=font("Bold", 46), fill=INK)
    note = footer if meta["view"] == "exploded" else (
        "Prices are estimates from the $600 budget, check before buying. " + footer)
    d.text((W - 40 * k, H - 30 * k), note, font=font("Regular", 20), fill=GREY, anchor="rs")

t_font, p_font = font("SemiBold", 25), font("Regular", 21)

if meta["view"] == "parts":
    for lab in meta["labels"]:
        x0, y0, x1, y1 = lab["box"]
        cx, ty = (x0 + x1) / 2, y1 + 14 * k
        d.text((cx, ty), lab["title"], font=t_font, fill=INK, anchor="ma")
        if lab["price"]:
            d.text((cx, ty + 32 * k), lab["price"], font=p_font, fill=GREY, anchor="ma")

elif meta["view"] == "exploded":
    # Leader lines to the left or right margin, spread out so the text never overlaps.
    for lab in (l for l in meta["labels"] if l["side"] == "above"):
        x0, y0, x1, y1 = lab["box"]
        d.text(((x0 + x1) / 2, y0 - 16 * k), lab["title"], font=t_font, fill=INK, anchor="ms")
    for side in ("left", "right"):
        labs = sorted((l for l in meta["labels"] if l["side"] == side), key=lambda l: (l["box"][1] + l["box"][3]))
        last = -1e9
        for lab in labs:
            x0, y0, x1, y1 = lab["box"]
            ay = (y0 + y1) / 2
            ax = x0 + 0.12 * (x1 - x0) if side == "left" else x1 - 0.12 * (x1 - x0)
            ty = max(ay, last + 64 * k)
            last = ty
            tw = d.textlength(lab["title"], font=t_font)
            if side == "left":
                tx, lx = 70 * k, 70 * k + tw + 14 * k
                d.text((tx, ty), lab["title"], font=t_font, fill=INK, anchor="lm")
            else:
                tx, lx = W - 70 * k, W - 70 * k - tw - 14 * k
                d.text((tx, ty), lab["title"], font=t_font, fill=INK, anchor="rm")
            d.line([(lx, ty), (ax, ay)], fill=GREY, width=max(1, round(2 * k)))
            r = 6 * k
            d.ellipse([ax - r, ay - r, ax + r, ay + r], fill=ORANGE)

img.save(out, quality=92)
print("wrote", out)
