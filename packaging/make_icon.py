"""Generate the CineVault icon: packaging/cinevault.ico, web/icon.svg and packaging/icon-preview.png.

Design: coral squircle with a bold dark "V" (vault / cinema marquee), matching the brand mock-up.
"""
from pathlib import Path
from PIL import Image, ImageDraw

HERE = Path(__file__).parent
CORAL, INK = "#FF5B37", "#0C0D12"
S = 1024            # master canvas
SS = 4              # supersample for smooth edges

# V geometry on a 100x100 grid (shared by the PNG/ICO and the SVG)
RADIUS, STROKE = 29, 17
P1, P2, P3 = (28, 27), (50, 72), (72, 27)


def render(size: int = S) -> Image.Image:
    k = size * SS / 100
    img = Image.new("RGBA", (size * SS, size * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, size * SS - 1, size * SS - 1), radius=RADIUS * k, fill=CORAL)
    pts = [(x * k, y * k) for x, y in (P1, P2, P3)]
    w = STROKE * k
    d.line(pts, fill=INK, width=int(w), joint="curve")
    for x, y in pts:  # round caps + round join
        d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=INK)
    return img.resize((size, size), Image.LANCZOS)


icon = render()
icon.save(HERE / "cinevault.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
icon.resize((256, 256), Image.LANCZOS).save(HERE / "icon-preview.png")

svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" rx="{RADIUS}" fill="{CORAL}"/><path d="M{P1[0]} {P1[1]} L{P2[0]} {P2[1]} L{P3[0]} {P3[1]}" fill="none" stroke="{INK}" stroke-width="{STROKE}" stroke-linecap="round" stroke-linejoin="round"/></svg>
'''
(HERE.parent / "web" / "icon.svg").write_text(svg, encoding="utf-8")
print("icon written")
