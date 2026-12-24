from PIL import Image, ImageDraw, ImageFont
import numpy as np
W, H = 640, 360
g = np.linspace(0, 1, H)[:, None, None]
a = (np.array([40, 130, 235]) * (1 - g) + np.array([215, 240, 255]) * g).repeat(W, 1).astype(np.uint8)
im = Image.fromarray(a); d = ImageDraw.Draw(im)
rng = np.random.default_rng(5)
for base, col, amp in ((215, (120, 170, 190), 30), (245, (70, 160, 80), 35), (285, (60, 135, 50), 25)):
    for x in range(0, W, 20):
        top = base + int(rng.integers(-amp, amp) // 10 * 10)
        d.rectangle([x, top, x + 19, H], fill=col); d.rectangle([x, top, x + 19, top + 6], fill=tuple(min(255, c + 35) for c in col))
for x in range(400, 560, 40):
    for y in range(300, 360, 30):
        d.rectangle([x, y, x + 39, y + 29], fill=(120, 84, 52), outline=(90, 62, 40), width=2)
    d.rectangle([x, 292, x + 39, 304], fill=(100, 190, 60))
def box(x0, y0, x1, y1, col):
    d.rectangle([x0, y0, x1, y1], fill=col)
    d.rectangle([x1 - 8, y0, x1, y1], fill=tuple(min(255, c + 70) for c in col))
box(452, 118, 508, 172, (230, 150, 30)); box(445, 172, 515, 240, (30, 150, 160))
box(428, 172, 444, 238, (25, 125, 135)); box(516, 172, 532, 238, (25, 125, 135))
box(452, 241, 479, 291, (30, 40, 60)); box(481, 241, 508, 291, (30, 40, 60))
d.text((W // 2 - 20, 55), "MY ISLAND", font=ImageFont.load_default(size=64), fill=(255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(20, 30, 60))
im.save(__file__.replace("make_picture.py", "picture.png"))
