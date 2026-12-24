"""References beside renders on one sheet, same height, with labels. python compare_sheet.py out.jpg [--height 700] label=picture.png[@x0,y0,x1,y1] ...
Crop values are fractions (0 to 1), so a head in a big concept sheet can sit next to a head render at the same size. Look at the sheet; it measures nothing."""
import argparse, os
from PIL import Image, ImageDraw, ImageFont
ap = argparse.ArgumentParser(); ap.add_argument("out"); ap.add_argument("items", nargs="+"); ap.add_argument("--height", type=int, default=700); ap.add_argument("--columns", type=int, default=0); a = ap.parse_args()
try: font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", max(16, a.height // 24))
except OSError: font = ImageFont.load_default()
ims = []
for it in a.items:
    lab, p = it.split("=", 1); box = None
    if "@" in p and not os.path.exists(p): p, b = p.rsplit("@", 1); box = [float(v) for v in b.split(",")]
    im = Image.open(p).convert("RGB")
    if box: im = im.crop((int(box[0] * im.width), int(box[1] * im.height), int(box[2] * im.width), int(box[3] * im.height)))
    im = im.resize((max(1, round(im.width * a.height / im.height)), a.height), Image.LANCZOS); d = ImageDraw.Draw(im); w = d.textlength(lab, font=font); d.rectangle((0, 0, w + 16, font.size + 12 if hasattr(font, "size") else 24), fill=(0, 0, 0)); d.text((8, 3), lab, font=font, fill="white"); ims.append(im)
n = a.columns or len(ims); rows = [ims[i:i + n] for i in range(0, len(ims), n)]; W = max(sum(i.width + 6 for i in r) for r in rows); o = Image.new("RGB", (W, len(rows) * (a.height + 6)), (30, 30, 30))
for y, r in enumerate(rows):
    x = 0
    for i in r: o.paste(i, (x, y * (a.height + 6))); x += i.width + 6
o.save(a.out, quality=92); print("SHEET", a.out, o.size)
