"""Generate the CineVault icon: packaging/cinevault.ico, web/icon.svg, and packaging/icon-preview.png.

Design: coral squircle (#FF5B37) with bold stacked CINE (#0C0D12) / VAULT (#F7F5F0),
matching the user's new brand icon across .exe, installer, taskbar, favicon, and app header.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
CORAL = "#FF5B37"
INK = "#0C0D12"
CREAM = "#F7F5F0"
S = 1024
RADIUS = 190


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    for candidate in (
        r"C:\Windows\Fonts\ariblk.ttf",      # Arial Black
        r"C:\Windows\Fonts\seguibl.ttf",     # Segoe UI Black
        r"C:\Windows\Fonts\segoeuib.ttf",    # Segoe UI Bold
        r"C:\Windows\Fonts\impact.ttf",
    ):
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def render(size: int = S) -> Image.Image:
    ss = 2
    W = size * ss
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = int(RADIUS * (W / S))
    d.rounded_rectangle((0, 0, W - 1, W - 1), radius=r, fill=CORAL)

    # Size fonts so "VAULT" spans ~78% of the icon width for crisp readability
    font_vault = _load_font(int(W * 0.202))
    font_cine = _load_font(int(W * 0.202))

    cb = d.textbbox((0, 0), "CINE", font=font_cine)
    vb = d.textbbox((0, 0), "VAULT", font=font_vault)
    cw, ch = cb[2] - cb[0], cb[3] - cb[1]
    vw, vh = vb[2] - vb[0], vb[3] - vb[1]

    gap = int(W * 0.048)
    total_h = ch + gap + vh
    top_y = (W - total_h) // 2

    cine_x = (W - cw) // 2 - cb[0]
    cine_y = top_y - cb[1]
    vault_x = (W - vw) // 2 - vb[0]
    vault_y = top_y + ch + gap - vb[1]

    d.text((cine_x, cine_y), "CINE", font=font_cine, fill=INK)
    d.text((vault_x, vault_y), "VAULT", font=font_vault, fill=CREAM)

    return img.resize((size, size), Image.LANCZOS)


icon = render()
icon.save(
    HERE / "cinevault.ico",
    sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
)
icon.resize((256, 256), Image.LANCZOS).save(HERE / "icon-preview.png")

svg = (
    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
    f'<rect width="100" height="100" rx="19" fill="{CORAL}"/>'
    f'<text x="50" y="45" text-anchor="middle" font-family="Arial Black, Segoe UI Black, sans-serif" '
    f'font-weight="900" font-size="21" letter-spacing="-0.4" fill="{INK}">CINE</text>'
    f'<text x="50" y="69" text-anchor="middle" font-family="Arial Black, Segoe UI Black, sans-serif" '
    f'font-weight="900" font-size="21" letter-spacing="-0.4" fill="{CREAM}">VAULT</text>'
    f'</svg>\n'
)
(HERE.parent / "web" / "icon.svg").write_text(svg, encoding="utf-8")
icon.save(
    HERE.parent / "web" / "favicon.ico",
    sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
)
print("Generated CINE VAULT icon assets")
