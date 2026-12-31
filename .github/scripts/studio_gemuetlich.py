#!/usr/bin/env python3
"""Gemütliches Abendstudio (außerhalb der Weihnachtszeit) – Vorschlag 31.12.2026 (Kingman: Studio wirkt steril):
warme Stehlampe mit Lichtschein, Zimmerpflanze, Kingmans Schlossplatz-Gemälde als Bild an der Wand,
auf dem Tisch Laptop und Kerze im Glas statt Notizzettel.
Gezeichnet in Bildkoordinaten des fertigen Videos (720 x 1280), doppelt so groß und dann verkleinert.
  hintergrund(bg)   -> Lampe, Lichtschein, Pflanze und Bild auf die Studiowand (Bild 1000 x 1500 aus wetter_video.bg_studio)
  tisch(im, top)    -> Laptop und Kerze auf die Tisch-Ebene"""
import os, math, random
from PIL import Image, ImageDraw, ImageFilter

S = 2
W, H = 720, 1280
O = (25, 30, 40, 255)
HIER = os.path.dirname(os.path.abspath(__file__))
GEMAELDE = os.path.join(HIER, '..', '..', 'titelbild', 'schlossplatz.jpg')


def _glow(L, x, y, r, col, a=120, blur=0.55):
    g = Image.new('RGBA', L.size, (0, 0, 0, 0))
    ImageDraw.Draw(g).ellipse([x - r, y - r, x + r, y + r], fill=col + (a,))
    L.alpha_composite(g.filter(ImageFilter.GaussianBlur(r * blur)))


def _lampe(L, top=905):
    """Stehlampe rechts hinter dem Tisch, warmer Schein auf der Holzwand."""
    cx, sy0, sy1 = 676, 636, 700
    _glow(L, cx * S, 690 * S, 190 * S, (255, 186, 100), 125, 0.5)      # großer, weicher Lichtschein auf der Wand
    _glow(L, cx * S, 700 * S, 80 * S, (255, 215, 150), 120, 0.6)
    d = ImageDraw.Draw(L)
    d.rectangle([(cx - 4) * S, sy1 * S, (cx + 4) * S, top * S], fill=(60, 48, 38, 255))   # Ständer
    d.polygon([((cx - 30) * S, sy0 * S), ((cx + 30) * S, sy0 * S), ((cx + 44) * S, sy1 * S), ((cx - 44) * S, sy1 * S)],
              fill=(246, 226, 186, 255), outline=O)                                           # Lampenschirm
    d.line([((cx - 41) * S, (sy1 - 8) * S), ((cx + 41) * S, (sy1 - 8) * S)], fill=(230, 196, 140, 255), width=2 * S)
    _glow(L, cx * S, (sy1 + 6) * S, 34 * S, (255, 230, 170), 170, 0.5)                      # Licht unter dem Schirm


def _pflanze(L, top=905):
    """Große Zimmerpflanze links unter dem Fenster (Topf hinter dem Tisch)."""
    d = ImageDraw.Draw(L); rnd = random.Random(4)
    basis = (58 * S, (top + 10) * S)
    blaetter = [(-62, 700, -40), (-20, 680, -15), (20, 690, 10), (60, 712, 35), (-80, 760, -60), (90, 770, 55), (0, 740, 0), (-45, 800, -50), (55, 810, 45)]
    for dx, y, ang in blaetter:
        x = 58 + dx; bx, by = x * S, y * S
        d.line([basis, (bx, by)], fill=(46, 92, 52, 255), width=3 * S)                      # Stiel
    for dx, y, ang in blaetter:
        x = 58 + dx; L2 = Image.new('RGBA', (140 * S, 90 * S), (0, 0, 0, 0)); d2 = ImageDraw.Draw(L2)
        g = rnd.choice([(52, 132, 70), (44, 118, 62), (60, 146, 78)])
        d2.ellipse([4 * S, 6 * S, 136 * S, 84 * S], fill=g + (255,), outline=(24, 64, 34, 255), width=2 * S)
        d2.line([(10 * S, 45 * S), (132 * S, 45 * S)], fill=(30, 84, 44, 255), width=2 * S)  # Blattader
        for k in range(1, 5):
            d2.line([(30 * k * S, 45 * S), (30 * k * S + 12 * S, 20 * S)], fill=(30, 84, 44, 200), width=S)
            d2.line([(30 * k * S, 45 * S), (30 * k * S + 12 * S, 70 * S)], fill=(30, 84, 44, 200), width=S)
        L2 = L2.rotate(ang + (90 if dx == 0 else 0) * 0, expand=True, resample=Image.BICUBIC)
        L.alpha_composite(L2, (int(x * S - L2.width / 2), int(y * S - L2.height / 2)))


def _bild(L):
    """Kingmans Schlossplatz-Gemälde, gerahmt, an der Wand zwischen Max und Lampe."""
    x0, y0, x1, y1 = 448, 660, 592, 760
    d = ImageDraw.Draw(L)
    d.rectangle([(x0 - 2) * S, (y1 + 2) * S, (x1 + 6) * S, (y1 + 8) * S], fill=(60, 42, 28, 140))   # leichter Schatten
    d.rectangle([(x0 - 10) * S, (y0 - 10) * S, (x1 + 10) * S, (y1 + 10) * S], fill=(176, 132, 64, 255), outline=O, width=2 * S)
    d.rectangle([(x0 - 4) * S, (y0 - 4) * S, (x1 + 4) * S, (y1 + 4) * S], fill=(120, 86, 40, 255))
    try:
        g = Image.open(GEMAELDE).convert('RGB'); gw, gh = g.size; z = (x1 - x0) / (y1 - y0)
        if gw / gh > z: nw = int(gh * z); g = g.crop(((gw - nw) // 2, 0, (gw - nw) // 2 + nw, gh))
        else: nh = int(gw / z); g = g.crop((0, (gh - nh) // 2, gw, (gh - nh) // 2 + nh))
        L.paste(g.resize(((x1 - x0) * S, (y1 - y0) * S), Image.LANCZOS), (x0 * S, y0 * S))
    except Exception as e:
        print('Studio-Bild nicht geladen:', e); d.rectangle([x0 * S, y0 * S, x1 * S, y1 * S], fill=(90, 120, 150, 255))


def hintergrund(bg):
    L = Image.new('RGBA', (W * S, H * S), (0, 0, 0, 0))
    _lampe(L); _bild(L); _pflanze(L)
    bw, bh = bg.size; cw = int(min(bw, bh * W / H)); ch = int(cw * H / W)
    out = bg.convert('RGBA'); out.alpha_composite(L.resize((cw, ch), Image.LANCZOS), ((bw - cw) // 2, 0))
    return out.convert('RGB')


KX = 684   # Kerze im Glas (x im fertigen Bild)


def _flamme(L, x, yb, hs=1.0, ws=1.0, lean=0.0, ga=125, gr=26):
    """Flamme mit Schein; x, yb = Docht-Spitze in L-Koordinaten (schon mal S)."""
    _glow(L, x, yb - 6 * S, gr * S, (255, 200, 110), ga)
    d = ImageDraw.Draw(L); h = 15 * hs * S; w = 4.2 * ws * S
    d.polygon([(x + lean * S, yb - h), (x + w, yb - h * 0.38), (x, yb + S), (x - w, yb - h * 0.38)], fill=(255, 190, 60, 255))
    d.polygon([(x + lean * .6 * S, yb - h * 0.72), (x + w * 0.55, yb - h * 0.3), (x, yb), (x - w * 0.55, yb - h * 0.3)], fill=(255, 246, 200, 255))


def flackern(top, n=16):
    """31.12.2026 (Kingman): die Kerze flackert wie echtes Licht – n kleine Ebenen (Bild, (x, y)), im Video im Wechsel."""
    X0, Y0, BW, BH = KX - 90, top - 130, 180, 170
    out = []
    for v in range(n):
        r = random.Random(v * 17 + 5)
        L = Image.new('RGBA', (BW * S, BH * S), (0, 0, 0, 0))
        _flamme(L, (KX - X0) * S, (top - 31 - Y0) * S, hs=r.uniform(0.8, 1.22), ws=r.uniform(0.85, 1.15),
                lean=r.uniform(-2.0, 2.0), ga=int(r.uniform(90, 160)), gr=int(r.uniform(22, 30)))
        out.append((L.convert('RGBa').resize((BW, BH), Image.LANCZOS).convert('RGBA'), (X0, Y0)))   # vormultipliziert: kein dunkler Rand
    return out


def tisch(im, top, flamme=True):
    """Laptop (Rückseite, Max schaut darauf) und Kerze im Glas auf der Tisch-Ebene (720 x 1280)."""
    L = Image.new('RGBA', (W * S, H * S), (0, 0, 0, 0)); d = ImageDraw.Draw(L)
    lx0, lx1, lh = 556, 652, 66
    d.rounded_rectangle([lx0 * S, (top - lh) * S, lx1 * S, (top + 2) * S], radius=6 * S, fill=(176, 182, 192, 255), outline=O, width=3 * S)
    cx = (lx0 + lx1) // 2; d.ellipse([(cx - 9) * S, (top - lh / 2 - 9) * S, (cx + 9) * S, (top - lh / 2 + 9) * S], fill=(210, 215, 224, 255))
    d.rectangle([(lx0 - 8) * S, top * S, (lx1 + 8) * S, (top + 8) * S], fill=(150, 156, 166, 255), outline=O, width=2 * S)
    kx = KX
    d.rounded_rectangle([(kx - 15) * S, (top - 40) * S, (kx + 15) * S, (top + 4) * S], radius=4 * S, fill=(220, 236, 244, 120), outline=O, width=2 * S)
    d.rectangle([(kx - 10) * S, (top - 26) * S, (kx + 10) * S, (top + 1) * S], fill=(248, 240, 222, 255))
    d.line([(kx * S, (top - 26) * S), (kx * S, (top - 31) * S)], fill=O, width=S)
    if flamme: _flamme(L, kx * S, (top - 31) * S)   # ruhende Flamme nur, wenn nicht geflackert wird
    im.alpha_composite(L.resize((W, H), Image.LANCZOS))
    return im
