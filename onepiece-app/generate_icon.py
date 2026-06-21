"""
OtakuAI icon v4 — Neon Torii Gate on Vivid Gradient
- Vivid purple→pink diagonal gradient background (pops in drawer)
- Bold torii gate in white with cyan glow + pink outer glow
- Gold sparkle star above gate
- Manga speed lines behind gate
- Rounded square corners
"""

from PIL import Image, ImageDraw, ImageFilter
import numpy as np
import math, os, sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

SIZE = 1024
cx   = SIZE // 2

BG1   = (85,  0, 170)   # deep violet (top-left)
BG2   = (200, 0,  90)   # hot pink    (bottom-right)
WHITE = (255, 255, 255)
CYAN  = (100, 230, 255)
PINK  = (255,  60, 180)
GOLD  = (255, 220,  50)


def comp(base, layer):
    return Image.alpha_composite(base, layer)


def make_icon() -> Image.Image:

    # ── 1. Vivid diagonal gradient background ───────────────────────────────
    y_g, x_g = np.mgrid[0:SIZE, 0:SIZE]
    t = np.clip((x_g + y_g) / (SIZE * 2.0), 0, 1).astype(np.float32)

    arr = np.zeros((SIZE, SIZE, 4), dtype=np.uint8)
    arr[:, :, 0] = np.clip(BG1[0]*(1-t) + BG2[0]*t, 0, 255).astype(np.uint8)
    arr[:, :, 1] = np.clip(BG1[1]*(1-t) + BG2[1]*t, 0, 255).astype(np.uint8)
    arr[:, :, 2] = np.clip(BG1[2]*(1-t) + BG2[2]*t, 0, 255).astype(np.uint8)
    arr[:, :, 3] = 255
    base = Image.fromarray(arr, 'RGBA')

    # ── 2. Vignette ──────────────────────────────────────────────────────────
    dist = np.sqrt((x_g - cx)**2 + (y_g - cx)**2).astype(np.float32) / (SIZE * 0.72)
    vig  = np.clip((dist - 0.35), 0, 1) ** 2 * 80
    vig_arr        = np.zeros((SIZE, SIZE, 4), dtype=np.uint8)
    vig_arr[:,:,3] = vig.astype(np.uint8)
    base = comp(base, Image.fromarray(vig_arr, 'RGBA'))

    # ── 3. Manga speed lines (radial, subtle) ───────────────────────────────
    lines = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
    ld    = ImageDraw.Draw(lines)
    gate_cy = cx + 50  # gate center (slightly below icon center)
    for angle_deg in range(0, 360, 6):
        rad   = math.radians(angle_deg)
        r_n   = 80
        r_f   = SIZE // 2 - 10
        ld.line([
            (cx + int(r_n * math.cos(rad)), gate_cy + int(r_n * math.sin(rad))),
            (cx + int(r_f * math.cos(rad)), gate_cy + int(r_f * math.sin(rad))),
        ], fill=(0, 0, 0, 22), width=2)
    lines = lines.filter(ImageFilter.GaussianBlur(1))
    base  = comp(base, lines)

    # ── 4. Torii gate geometry (scaled to 72% — "zoomed out") ────────────────
    # Gate centered at (512, 550), scaled down so background breathes around it
    PW  = 59     # pillar width
    OVH = 39     # overhang tip height

    g_l = 252;   g_r = 772

    lp_x1 = 333;  lp_x2 = lp_x1 + PW
    rp_x2 = 691;  rp_x1 = rp_x2 - PW

    b1_y1 = 318;  b1_y2 = b1_y1 + 53
    b2_y1 = b1_y2 + 52;  b2_y2 = b2_y1 + 44

    p_y1 = b2_y2;  p_y2 = 782

    gate_rects = [
        (g_l,      b1_y1, g_r,      b1_y2),         # top beam
        (lp_x1-16, b2_y1, rp_x2+16, b2_y2),         # second beam
        (lp_x1, p_y1, lp_x2, p_y2),                 # left pillar
        (rp_x1, p_y1, rp_x2, p_y2),                 # right pillar
    ]

    def glow_rects(rects, color, blur, alpha, expand=0):
        layer = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        for (x1, y1, x2, y2) in rects:
            d.rectangle([x1-expand, y1-expand, x2+expand, y2+expand],
                        fill=(*color, alpha))
        return layer.filter(ImageFilter.GaussianBlur(blur))

    # Pink outer glow
    base = comp(base, glow_rects(gate_rects, PINK,  60, 40, 15))
    base = comp(base, glow_rects(gate_rects, PINK,  30, 70, 8))
    # Cyan inner glow
    base = comp(base, glow_rects(gate_rects, CYAN,  18, 110, 4))
    base = comp(base, glow_rects(gate_rects, CYAN,   8, 160, 2))

    # White gate fill
    fill = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
    fd   = ImageDraw.Draw(fill)
    for rect in gate_rects:
        fd.rectangle(rect, fill=(*WHITE, 255))
    base = comp(base, fill)

    # Cyan tint on inner core (subtle)
    core = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
    cd   = ImageDraw.Draw(core)
    sh   = 16
    for (x1, y1, x2, y2) in gate_rects:
        if (x2 - x1) > sh*2 and (y2 - y1) > sh*2:
            cd.rectangle([x1+sh, y1+sh, x2-sh, y2-sh], fill=(200, 245, 255, 120))
    base = comp(base, core)

    # ── 5. Upturned tips (traditional torii shape) ────────────────────────────
    tips = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
    td   = ImageDraw.Draw(tips)
    td.polygon([
        (g_l - 10, b1_y1),
        (g_l + 70, b1_y1),
        (g_l - 18, b1_y1 - OVH),
    ], fill=(*WHITE, 255))
    td.polygon([
        (g_r + 10, b1_y1),
        (g_r - 70, b1_y1),
        (g_r + 18, b1_y1 - OVH),
    ], fill=(*WHITE, 255))
    tips_glow = tips.filter(ImageFilter.GaussianBlur(10))
    base = comp(base, tips_glow)
    base = comp(base, tips)

    # ── 6. Gold star above gate ───────────────────────────────────────────────
    sx, sy = cx, 130

    for r in [72, 44, 22, 10]:
        sg = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
        a  = int(220 * (10/r)**0.55)
        ImageDraw.Draw(sg).ellipse([sx-r, sy-r, sx+r, sy+r],
                                   fill=(*GOLD, min(a, 220)))
        sg = sg.filter(ImageFilter.GaussianBlur(r // 2))
        base = comp(base, sg)

    rays = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
    rd   = ImageDraw.Draw(rays)
    for i, a_deg in enumerate(range(0, 360, 45)):
        rad    = math.radians(a_deg)
        length = 52 if i % 2 == 0 else 30
        x2 = sx + int(length * math.cos(rad))
        y2 = sy + int(length * math.sin(rad))
        rd.line([(sx, sy), (x2, y2)], fill=(*GOLD, 240), width=7)
    base = comp(base, rays.filter(ImageFilter.GaussianBlur(1)))

    dot = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(dot).ellipse([sx-13, sy-13, sx+13, sy+13], fill=(*WHITE, 255))
    base = comp(base, dot)

    # ── 7. Bottom ground glow ─────────────────────────────────────────────────
    bg = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(bg).ellipse([cx-240, 850, cx+240, 1000], fill=(*WHITE, 12))
    base = comp(base, bg.filter(ImageFilter.GaussianBlur(40)))

    # ── 8. Rounded-square mask ────────────────────────────────────────────────
    mask = Image.new('L', (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, SIZE-1, SIZE-1], radius=210, fill=255)
    result = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
    result.paste(base, mask=mask)
    return result


def save_android(icon: Image.Image):
    sizes = {
        'mipmap-mdpi':    48,
        'mipmap-hdpi':    72,
        'mipmap-xhdpi':   96,
        'mipmap-xxhdpi':  144,
        'mipmap-xxxhdpi': 192,
    }
    res_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           'android', 'app', 'src', 'main', 'res')
    for folder, px in sizes.items():
        resized = icon.resize((px, px), Image.LANCZOS)
        flat    = Image.new('RGBA', (px, px), (*BG1, 255))
        flat    = Image.alpha_composite(flat, resized)
        rgb     = flat.convert('RGB')
        dest    = os.path.join(res_dir, folder)
        os.makedirs(dest, exist_ok=True)
        rgb.save(os.path.join(dest, 'ic_launcher.png'))
        rgb.save(os.path.join(dest, 'ic_launcher_round.png'))
        resized.save(os.path.join(dest, 'ic_launcher_foreground.png'))
        print(f"  [OK] {folder:22s} {px}x{px}")


def save_favicon(icon: Image.Image):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'src', 'assets', 'icon', 'favicon.png')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    flat = Image.new('RGBA', (512, 512), (*BG1, 255))
    flat = Image.alpha_composite(flat, icon.resize((512, 512), Image.LANCZOS))
    flat.convert('RGB').save(path)
    print("  [OK] favicon.png (512x512)")


if __name__ == '__main__':
    print("Generating OtakuAI icon v4 (Torii Gate + Vivid Gradient) ...")
    icon = make_icon()

    master = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'resources', 'icon.png')
    os.makedirs(os.path.dirname(master), exist_ok=True)
    icon.save(master)
    print(f"  [OK] master -> resources/icon.png (1024x1024)")

    save_android(icon)
    save_favicon(icon)
    print("\nDone!")
