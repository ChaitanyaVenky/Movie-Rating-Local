"""Generate packaging/cinevault.ico (Material purple rounded square with a film glyph)."""
from pathlib import Path
from PIL import Image, ImageDraw

out = Path(__file__).with_name("cinevault.ico")
S = 512
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((0, 0, S - 1, S - 1), radius=112, fill="#4F378B")
d.rounded_rectangle((96, 150, 416, 400), radius=28, fill="#EADDFF")  # film body
for i in range(4):  # clapper stripes
    x = 96 + i * 84
    d.polygon([(x, 112), (x + 56, 112), (x + 92, 170), (x + 36, 170)], fill="#EADDFF")
for y in range(176, 400, 56):  # sprocket holes
    d.rounded_rectangle((118, y + 10, 140, y + 34), radius=5, fill="#4F378B")
    d.rounded_rectangle((372, y + 10, 394, y + 34), radius=5, fill="#4F378B")
d.polygon([(214, 220), (214, 330), (306, 275)], fill="#4F378B")  # play triangle
img.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print(out)
