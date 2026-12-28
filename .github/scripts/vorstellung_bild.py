#!/usr/bin/env python3
"""Bildpost „Max stellt sich vor“ (29.11.2026): alle Angebote auf einem Bild, 1080×1350 (4:5, Feed-Format), im Stil der Show-Vorstellung.
Ausgabe fb/vorstellung.png – kein Autopost."""
import os, sys, random
from PIL import Image, ImageDraw, ImageFilter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import wetter_video as V
import wissen_video as WV
from wetter_video import F, moderator, FB
import datetime as dt

BW, BH = 1080, 1350
C = dict(pink=(255, 60, 170), cyan=(40, 220, 255), gelb=(255, 210, 40), gruen=(60, 240, 140), lila=(170, 90, 255), rot=(255, 70, 60), orange=(255, 140, 30))
ZEILEN = [
    ('orange', 'MORGENVIDEO', 'täglich 7 Uhr', 'Temperatur, Regen, Wind – der ganze Tag'),
    ('lila', 'STORIES', 'morgens · mittags · abends', 'das Wichtigste auf einen Blick'),
    ('gruen', 'MITTAGSKARTE', '12 Uhr', 'der Nachmittag im Kreis'),
    ('cyan', 'WETTERWISSEN', 'Mo–Fr 15 Uhr', 'Wetter verstehen – mit echten Messwerten'),
    ('lila', 'ABENDVIDEO', 'täglich 19 Uhr', 'das Wetter für morgen'),
    ('gelb', 'GLÄTTE-KARTE', 'bei Frost · abends', '12 Gemeinden auf einen Blick'),
    ('rot', 'UNWETTER-WARNUNG', 'sofort · Tag und Nacht', 'DWD-Warnungen + Sondervideo'),
]

def main():
    g = np.linspace(0, 1, BH)[:, None, None]
    arr = (np.array((8, 4, 28))[None, None] * (1 - g) + np.array((44, 8, 64))[None, None] * g).repeat(BW, 1)
    im = Image.fromarray(arr.astype('uint8'), 'RGB').convert('RGBA')
    lc = Image.new('RGBA', (BW, BH), (0, 0, 0, 0)); d = ImageDraw.Draw(lc)
    for sx, ex, c in ((150, -200, C['pink']), (540, 700, C['cyan']), (930, 1300, C['gelb'])):
        d.polygon([(sx, 0), (ex - 220, BH), (ex + 220, BH)], fill=c + (30,))
    rnd = random.Random(7)
    for _ in range(60):
        x, y, r = rnd.randint(0, BW), rnd.randint(0, BH), rnd.choice((1, 2, 3))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rnd.randint(90, 220)))
    im.alpha_composite(lc.filter(ImageFilter.GaussianBlur(3)))
    d = ImageDraw.Draw(im)
    d.text((BW / 2, 70), 'WETTER FÜR DEN GANZEN ODENWALD', font=F(44), fill=C['gelb'], anchor='mm')
    d.text((BW / 2, 122), 'von Michelstadt bis Beerfelden · von Erbach bis Breuberg', font=F(30), fill='white', anchor='mm')
    # Max links oben
    if not V.pulli_zeit(dt.date.today()): WV.anziehen('hemd_hellblau')
    m = moderator(2, 0, 3, 0, studio=True); m = m.crop(m.getbbox()); sc = 430 / m.height
    m = m.resize((int(m.width * sc), 430)); im.alpha_composite(m, (40, 165))
    x0 = 40 + m.width + 20
    d.text((x0, 230), 'Hallo, ich bin', font=F(40), fill=C['cyan'])
    d.text((x0, 280), 'MAX!', font=F(110), fill='white')
    d.text((x0, 410), 'euer Wettersprecher', font=F(36), fill='white')
    d.text((x0, 455), 'aus Bad König', font=F(36), fill='white')
    d.rounded_rectangle([x0, 515, BW - 40, 575], radius=16, fill=C['pink'])
    d.text(((x0 + BW - 40) / 2, 545), 'bis zu 6 Beiträge am Tag', font=F(32), fill=(15, 8, 25), anchor='mm')
    # Angebote
    y = 600
    for farbe, titel, zeit, info in ZEILEN:
        c = C[farbe]
        d.rounded_rectangle([40, y, BW - 40, y + 78], radius=16, fill=(18, 10, 38, 235), outline=c, width=4)
        d.rectangle([40, y + 8, 52, y + 70], fill=c)
        d.text((72, y + 22), titel, font=F(34), fill=c, anchor='lm')
        d.text((BW - 64, y + 22), zeit, font=F(28), fill='white', anchor='rm')
        d.text((72, y + 58), info, font=F(25), fill=(215, 215, 235), anchor='lm')
        y += 84
    d.rounded_rectangle([40, y + 6, BW - 40, y + 92], radius=22, fill=C['gelb'])
    d.text((BW / 2, y + 34), 'JETZT FOLGEN!', font=F(46), fill=(20, 10, 30), anchor='mm')
    d.text((BW / 2, y + 72), 'Facebook · Instagram · Threads', font=F(28), fill=(20, 10, 30), anchor='mm')
    d.text((BW / 2, BH - 28), 'Live-Werte: wetter-badkoenig.de · eigene Wetterstation Bad König', font=F(26), fill=C['cyan'], anchor='mm')
    im.convert('RGB').save(os.path.join(FB, 'vorstellung.png'), optimize=True)
    print('Bild fertig')

if __name__ == '__main__':
    main()
