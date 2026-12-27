"""Draws app.ico: a sound wave that ends in a green trigger line."""
import sys
from PIL import Image, ImageDraw

S = 1024
im = Image.new("RGBA", (S, S))
d = ImageDraw.Draw(im)
d.rounded_rectangle((40, 40, S - 40, S - 40), 210, fill="#1e2128")
for i, h in enumerate((150, 330, 560, 400, 220)):
    x = 190 + i * 118
    d.rounded_rectangle((x, S / 2 - h / 2, x + 66, S / 2 + h / 2), 33, fill="#5cb8ff")
d.rounded_rectangle((790, 200, 846, S - 200), 28, fill="#6fcf7c")
im.save(sys.argv[1], sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
