#!/usr/bin/env python3
"""Vorstellungsvideo – Version 2 „Show“ (29.11.2026, Kingmans Wunsch: reißerischer, informativer, eigenes neues Studio, Max euphorisch).
Neues Studio nur für diesen Clip: nächtliche Showbühne mit wandernden Scheinwerfern, großer LED-Wand oben, leuchtendem Bühnenboden,
Glitzer-Partikeln und Max am Neon-Pult. Jede Karte springt mit Zoom und Lichtblitz rein, dazu Fakten-Zeile und mitlaufende Untertitel.
Stimme: Conrad schneller und höher (aufgeregt). Ausgabe: fb/vorstellung2.mp4 + fb/vorstellung2.json – kein Autopost."""
import os, sys, json, math, random, tempfile, subprocess, datetime as dt
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wetter_video as V
import wissen_video as WV
from wetter_video import F, sprich, dauer, pegel, moderator, FPS, W, H, FB

V.PITCH = '+12Hz'          # aufgeregter als sonst (+6 Hz)
RATE = '+12%'
NEON = dict(pink=(255, 60, 170), cyan=(40, 220, 255), gelb=(255, 210, 40), gruen=(60, 240, 140), lila=(170, 90, 255), rot=(255, 70, 60), orange=(255, 140, 30))
LED = (30, 60, 660, 432)   # große LED-Wand (x0, y0, x1, y1)

# (Art, Text, Karte: (Farbe, Oben, Groß, Zeit/Info, Fakten-Zeile))
TEILE = [
    ('hook', 'Stopp! Nicht weiterwischen! Hier kommt das Wetter, das wirklich aus dem Odenwald kommt! Das Wetter für den ganzen Odenwald, von Michelstadt bis Beerfelden, von Erbach bis Breuberg!',
     ('pink', 'ACHTUNG, ODENWALD!', 'STOPP!', 'nicht weiterwischen', 'Wetter direkt aus Bad König')),
    ('wer', 'Hallo, ich bin Max, euer Wettersprecher aus Bad König! Und wir haben was, das andere nicht haben: unsere eigene Wetterstation! Die misst Temperatur, Wind, Regen und Luftdruck, rund um die Uhr!',
     ('cyan', 'HALLO, ICH BIN', 'MAX!', 'euer Wettersprecher', 'Wetter für den ganzen Odenwald')),
    ('zahl', 'Und jetzt haltet euch fest: Bis zu sechs Wetter-Beiträge an einem Tag! Sieben Tage die Woche!',
     ('gelb', 'HALTET EUCH FEST', 'BIS ZU 6', 'Beiträge pro Tag', '7 Tage die Woche')),
    ('morgen', 'Los geht es jeden Morgen um sieben, am Wochenende um acht: das Wettervideo mit Temperaturen, Regen und Wind für den ganzen Tag!',
     ('orange', 'JEDEN MORGEN', 'WETTERVIDEO', 'Mo–Fr 7 Uhr · Sa/So 8 Uhr', 'Temperatur · Regen · Wind · ganzer Tag')),
    ('stories', 'Dazu kurze Stories, morgens und abends, schnell durchgeklickt, alles drin!',
     ('lila', 'SCHNELL GECHECKT', 'STORIES', 'morgens · abends', 'das Wichtigste auf einen Blick')),
    ('mittag', 'Mittags um zwölf: die Wetterkarte für den Nachmittag!',
     ('gruen', 'PUNKT 12 UHR', 'MITTAGSKARTE', 'der Nachmittag im Kreis', 'eine Karte, alles klar')),
    ('wissen', 'Und um drei Uhr nachmittags wird es spannend: Wetterwissen! Warum hängt der Nebel im Tal? Ich erkläre es euch, mit echten Werten von unserer Station!',
     ('cyan', 'MO–FR 15 UHR', 'WETTERWISSEN', 'Wetter verstehen in 45 Sekunden', 'mit echten Messwerten aus Bad König')),
    ('abend', 'Abends um sieben dann das Abendvideo mit dem Wetter für morgen. Und sonntags um acht: die ganze Woche auf einen Blick!',
     ('lila', 'JEDEN ABEND', 'ABENDVIDEO', 'Mo–Sa 19 Uhr · So 20 Uhr Woche', 'morgen planen · 7 Tage voraus')),
    ('warn', 'Und wenn es kracht, Sturm, Glätte oder Gewitter, dann seid ihr die Ersten, die es wissen! Warnungen vom Deutschen Wetterdienst, sofort, Tag und Nacht!',
     ('rot', 'WENN ES KRACHT', 'WARNUNG!', 'sofort · Tag und Nacht', 'DWD-Warnungen · Unwetter-Sondervideo')),
    ('web', 'Und alle Live-Werte, aus ganz vielen Orten im Odenwald, gibt es jederzeit auf wetter badkoenig punkt de!',
     ('gruen', 'LIVE · RUND UM DIE UHR', 'WETTER-', 'BADKOENIG.DE', 'Live-Werte aus dem ganzen Odenwald')),
    ('folgen', 'Also, worauf wartet ihr? Jetzt folgen! Auf Facebook, Instagram und Threads! Dann habt ihr immer das aktuelle Wetter! Ich freu mich auf euch, euer Max!',
     ('pink', 'WORAUF WARTET IHR?', 'JETZT FOLGEN!', 'Facebook · Instagram · Threads', 'immer das aktuelle Wetter')),
]


KURZ = '--kurz' in sys.argv   # Version 3: 45-Sekunden-Fassung für Reels (29.11.2026)
if KURZ:
    RATE = '+15%'
    TEILE = [
        ('hook', 'Stopp! Nicht weiterwischen! Hier kommt Wetter, das wirklich aus dem Odenwald kommt! Das Wetter für den ganzen Odenwald, von Michelstadt bis Beerfelden, von Erbach bis Breuberg!',
         ('pink', 'ACHTUNG, ODENWALD!', 'STOPP!', 'nicht weiterwischen', 'Wetter direkt aus Bad König')),
        ('wer', 'Ich bin Max aus Bad König, mit unserer eigenen Wetterstation! Bis zu sechs Beiträge am Tag, sieben Tage die Woche!',
         ('cyan', 'HALLO, ICH BIN', 'MAX!', 'eigene Wetterstation', 'Wetter für den ganzen Odenwald')),
        ('morgen', 'Morgens um sieben das Wettervideo, mittags die Wetterkarte, dazu Stories!',
         ('orange', 'MORGENS & MITTAGS', 'WETTERVIDEO', '7 Uhr · Sa/So 8 Uhr · 12 Uhr Karte', 'plus Stories über den Tag')),
        ('wissen', 'Um drei erkläre ich euch in Wetterwissen, wie das Wetter funktioniert!',
         ('cyan', 'MO–FR 15 UHR', 'WETTERWISSEN', 'Wetter verstehen', 'mit echten Messwerten')),
        ('abend', 'Abends um sieben das Wetter für morgen, sonntags die ganze Woche!',
         ('lila', 'JEDEN ABEND', 'ABENDVIDEO', 'Mo–Sa 19 Uhr · So 20 Uhr Woche', 'morgen planen · 7 Tage voraus')),
        ('warn', 'Und wenn es kracht: Warnungen sofort, Tag und Nacht!',
         ('rot', 'WENN ES KRACHT', 'WARNUNG!', 'sofort · Tag und Nacht', 'DWD-Warnungen · Unwetter-Sondervideo')),
        ('folgen', 'Also: Jetzt folgen, auf Facebook, Instagram und Threads! Euer Max!',
         ('pink', 'WORAUF WARTET IHR?', 'JETZT FOLGEN!', 'Facebook · Instagram · Threads', 'wetter-badkoenig.de')),
    ]
NAME = 'vorstellung3' if KURZ else 'vorstellung2'


def verlauf(w, h, a, b):
    g = np.linspace(0, 1, h)[:, None, None]
    arr = (np.array(a)[None, None, :] * (1 - g) + np.array(b)[None, None, :] * g).repeat(w, 1)
    return Image.fromarray(arr.astype('uint8'), 'RGB')


def studio_basis():
    """Statischer Teil der Showbühne (neu, nur für dieses Video)."""
    im = verlauf(W, H, (8, 4, 28), (40, 8, 60)).convert('RGBA'); d = ImageDraw.Draw(im)
    # Rückwand: senkrechte LED-Streifen
    for x in range(0, W, 48):
        d.rectangle([x + 20, 0, x + 24, 900], fill=(60, 30, 110, 255))
    # Traverse oben mit Scheinwerfern
    d.rectangle([0, 0, W, 22], fill=(30, 30, 40));
    for x in range(40, W, 110): d.rectangle([x, 22, x + 30, 44], fill=(20, 20, 26)); d.ellipse([x + 4, 38, x + 26, 52], fill=(240, 240, 255))
    # Bühnenboden mit Fluchtlinien
    boden = 900
    d.rectangle([0, boden, W, H], fill=(14, 6, 30))
    for k in range(-8, 9):
        d.line([W / 2 + k * 30, boden, W / 2 + k * 160, H], fill=(120, 40, 200), width=2)
    for k in range(8):
        y = boden + (k ** 1.7) * 9; d.line([0, y, W, y], fill=(90, 30, 160), width=2)
    # LED-Wand Rahmen
    x0, y0, x1, y1 = LED
    d.rounded_rectangle([x0 - 10, y0 - 10, x1 + 10, y1 + 10], radius=22, fill=(10, 10, 16), outline=(200, 200, 230), width=3)
    return im


def pult():
    """Neon-Pult vor Max."""
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.polygon([(120, 905), (600, 905), (640, 1090), (80, 1090)], fill=(20, 14, 40, 255))
    d.line([(120, 905), (600, 905)], fill=NEON['cyan'], width=6)
    d.line([(80, 1090), (640, 1090)], fill=NEON['pink'], width=6)
    d.text((W / 2, 1000), 'MAX · ODENWALD-WETTER', font=F(34), fill=(255, 255, 255), anchor='mm')
    return im


def licht(t):
    """Wandernde Scheinwerferkegel und Glitzer."""
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    for k, (c, ph) in enumerate(((NEON['pink'], 0), (NEON['cyan'], 2.1), (NEON['gelb'], 4.2))):
        sx = 100 + k * 260; ang = math.sin(t * 0.9 + ph) * 0.6
        ex = sx + math.sin(ang) * 1300; ey = 45 + math.cos(ang) * 1300
        px, py = -math.cos(ang) * 120, math.sin(ang) * 120
        d.polygon([(sx, 45), (ex + px, ey + py), (ex - px, ey - py)], fill=c + (38,))
    rnd = random.Random(int(t * 4))
    for _ in range(26):
        x, y, r = rnd.randint(0, W), rnd.randint(0, 900), rnd.choice((1, 2, 3))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rnd.randint(90, 220)))
    return im.filter(ImageFilter.GaussianBlur(2))


def karte(k, tl, t):
    farbe, oben, gross, info, fakt = k; c = NEON[farbe]
    w, h = LED[2] - LED[0], LED[3] - LED[1]
    im = verlauf(w, h, tuple(int(v * 0.25) for v in c), (8, 6, 20)).convert('RGBA'); d = ImageDraw.Draw(im)
    # pulsierender Neonrahmen
    p = 0.6 + 0.4 * math.sin(t * 6)
    d.rounded_rectangle([8, 8, w - 8, h - 8], radius=18, outline=tuple(int(v * p) for v in c), width=6)
    d.text((w / 2, 52), oben, font=F(30), fill=c, anchor='mm')
    # großes Wort springt rein (Zoom von 160 % auf 100 %)
    s = 1 + 0.6 * max(0, 1 - tl / 0.35) ** 2
    gr = 76 if len(gross) <= 10 else 60 if len(gross) <= 13 else 52
    tx = Image.new('RGBA', (w, 140), (0, 0, 0, 0)); td = ImageDraw.Draw(tx)
    td.text((w / 2 + 4, 74), gross, font=F(gr), fill=(0, 0, 0, 160), anchor='mm')
    td.text((w / 2, 70), gross, font=F(gr), fill='white', anchor='mm')
    if s > 1.001: tx = tx.resize((int(w * s), int(140 * s))).crop((int(w * (s - 1) / 2), int(140 * (s - 1) / 2), int(w * (s - 1) / 2) + w, int(140 * (s - 1) / 2) + 140))
    im.alpha_composite(tx, (0, 100))
    d.text((w / 2, 262), info, font=F(32), fill=(255, 255, 255), anchor='mm')
    if tl > 0.8:   # Fakten-Zeile kommt kurz danach als Banner
        bw = d.textlength(fakt, font=F(26)) + 40
        d.rounded_rectangle([(w - bw) / 2, 300, (w + bw) / 2, 350], radius=14, fill=c)
        d.text((w / 2, 325), fakt, font=F(26), fill=(10, 10, 20), anchor='mm')
    return im


def untertitel(text, zt_rel, dauer_):
    w_ = text.split(); stk = [' '.join(w_[k:k + 4]) for k in range(0, len(w_), 4)]
    s = stk[min(len(stk) - 1, int(len(stk) * max(0, zt_rel) / max(0.1, dauer_)))]
    im = Image.new('RGBA', (W, 100), (0, 0, 0, 0)); d = ImageDraw.Draw(im); gr = 38
    while gr > 24 and d.textlength(s, font=F(gr)) > W - 70: gr -= 2
    f = F(gr); bw = d.textlength(s, font=f) + 44
    d.rounded_rectangle([(W - bw) / 2, 12, (W + bw) / 2, 88], radius=18, fill=(255, 210, 40, 240))
    d.text((W / 2, 50), s, font=f, fill=(20, 10, 30), anchor='mm')
    return im


def main():
    heute = dt.date.today()
    if not V.pulli_zeit(heute): WV.anziehen('hemd_hellblau')
    else: V.PULLI[0] = V.PULLI_NAMEN[heute.toordinal() % len(V.PULLI_NAMEN)]
    tmp = tempfile.mkdtemp(); echt = True; dat = []
    for n, (art, txt, k) in enumerate(TEILE):
        p = os.path.join(tmp, 'a%d.mp3' % n)
        echt = sprich(txt, p, RATE) and echt
        q = os.path.join(tmp, 'p%d.wav' % n)
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', p, '-af', 'apad=pad_dur=0.15', '-ar', '24000', '-ac', '1', q], check=True)
        dat.append(dict(art=art, text=txt, karte=k, wav=q, dauer=dauer(q)))
    liste = os.path.join(tmp, 'l.txt'); open(liste, 'w').write(''.join("file '%s'\n" % t['wav'] for t in dat))
    ton = os.path.join(tmp, 'ton.wav'); subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', liste, ton], check=True)
    gesamt = dauer(ton) + 1.0; N = int(gesamt * FPS)
    lv = pegel(ton, N) if echt else np.zeros(N)
    musik = os.path.join(V.ROOT, 'video', 'musik', 'rueckblick.mp3')   # Upbeat Corporate (Wochenausblick/Rückblick), falls vorhanden
    if not os.path.exists(musik): musik = WV.MUSIK
    if os.path.exists(musik):
        mix = os.path.join(tmp, 'mix.wav')
        fk = ('[0:a]aformat=sample_rates=44100:channel_layouts=stereo,apad,atrim=0:%.2f[v];[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.06,afade=t=out:st=%.2f:d=1.5,atrim=0:%.2f[m];[v][m]amix=inputs=2:duration=first:normalize=0' % (gesamt, max(0, gesamt - 1.5), gesamt))
        try: subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', ton, '-stream_loop', '-1', '-i', musik, '-filter_complex', fk, mix], check=True); ton = mix
        except Exception as e: print('Musik übersprungen:', e)
    t0 = 0
    for t in dat: t['start'] = t0; t0 += t['dauer']
    basis = studio_basis(); PULT = pult(); MODS = {}; ziel = os.path.join(FB, NAME + '.mp4')
    ff = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % (W, H), '-r', str(FPS), '-i', '-',
                           '-i', ton, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k',
                           '-shortest', '-movflags', '+faststart', ziel], stdin=subprocess.PIPE)
    for i in range(N):
        zt = i / FPS
        akt = max([t for t in dat if t['start'] <= zt] or dat[:1], key=lambda t: t['start']); tl = zt - akt['start']
        fr = basis.copy()
        fr.alpha_composite(licht(zt))
        fr.alpha_composite(karte(akt['karte'], tl, zt), (LED[0], LED[1]))
        lev = lv[i] if i < len(lv) else 0
        mund = 0 if lev < 0.15 else 1 if lev < 0.45 else 2 if lev < 0.8 else 3
        blink = 1 if (i % 97) < 3 else 0
        zeig = 3 if akt['art'] in ('hook', 'folgen', 'wer') and tl < 2.0 else 1 if tl < 1.0 else 0
        key = (mund, blink, zeig)
        if key not in MODS: MODS[key] = moderator(mund, blink, zeig, 0, studio=True)
        mm = MODS[key]; bob = int(5 * math.sin(zt * 4.5))   # wippt aufgeregt
        fr.alpha_composite(mm, ((W - mm.width) // 2, 905 - int(mm.height * 0.70) + bob))
        fr.alpha_composite(PULT)
        if tl < 0.12:   # Lichtblitz beim Kartenwechsel
            fr.alpha_composite(Image.new('RGBA', (W, H), (255, 255, 255, int(150 * (1 - tl / 0.12)))))
        fr.alpha_composite(untertitel(akt['text'], tl, akt['dauer']), (0, H - 160))
        ff.stdin.write(fr.convert('RGB').tobytes())
    ff.stdin.close(); ff.wait()
    beitrag = '\n'.join(['🚨 STOPP! Nicht weiterscrollen, Odenwald! 🚨', '',
                         'Hier ist Max – euer Wettersprecher aus Bad König – mit dem Wetter für den GANZEN Odenwald, von unserer EIGENEN Wetterstation! 🌦️', '',
                         '🔥 Bis zu 6 Wetter-Beiträge am Tag, 7 Tage die Woche:',
                         '🌅 Morgenvideo – Mo–Fr 7 Uhr, Sa/So 8 Uhr', '📱 Stories – morgens & abends', '🗺️ Mittagskarte – 12 Uhr',
                         '💡 Wetterwissen – Mo–Fr 15 Uhr', '🌙 Abendvideo – Mo–Sa 19 Uhr · 📅 Wochenausblick So 20 Uhr',
                         '⚠️ Unwetter-Warnungen – sofort, Tag und Nacht', '📊 Live-Werte aus dem ganzen Odenwald: https://wetter-badkoenig.de', '',
                         '👉 JETZT FOLGEN – auf Facebook, Instagram und Threads – und ihr habt immer das aktuelle Wetter!', '',
                         '#Odenwald #BadKönig #Wetter #Wetterstation #Unwetter #MaxErklärt'])
    json.dump(dict(erstellt=dt.datetime.now().astimezone().isoformat(timespec='minutes'), titel='Max stellt sich vor – ' + ('Version 3 (45 Sek.)' if KURZ else 'Version 2 (Show)'), dauer=round(gesamt, 1),
                   stimme=echt, autopost=False, skript=' '.join(t['text'] for t in dat), beitrag=beitrag),
              open(os.path.join(FB, NAME + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('Vorstellungsvideo 2 fertig (%.0f s)' % gesamt)


if __name__ == '__main__':
    main()
