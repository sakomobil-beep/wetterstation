#!/usr/bin/env python3
"""10.12.2026 (Kingman): Hochwasser-Info Mümling.
Erreicht ein Pegel (Michelstadt oder Hainstadt) eine neue Meldestufe (1, 2 oder 3), werden gebaut:
  fb/pegel-story.jpg (Story), fb/pegel-post.jpg (Bildpost), fb/pegel.json (Text, Stufe, Erstellzeit)
und eine Meldung für die App „Odenwald-Wetter mit Max“ (Thema warn) vorgemerkt. Gepostet wird in dwd-warnung.yml
(fb_senden.py pegelstory). Jede Stufe nur einmal je Hochwasser; neu scharf erst, wenn alle Pegel wieder 10 cm unter Meldestufe 1 sind.
Max erwähnt den Pegel nicht (Kingman, 10.12.2026). Daten: HLNUG, Lizenz CC BY 4.0 – Quelle steht im Bild und im Text."""
import json, os, sys, datetime as dt
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont

TZ = ZoneInfo('Europe/Berlin')
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
FB = os.path.join(ROOT, 'fb')
MERK = os.path.join(FB, 'pegel_alarm.json')
FLIESS_BK = 2.0   # Stunden von Michelstadt bis Bad König (wie pegel.py)
BEDEUTUNG = {1: ('Ausuferungen möglich,', 'vor allem auf Wiesen in Ufernähe.'),
             2: ('Wiesen und Felder werden überflutet,', 'einzelne Straßen können betroffen sein.'),
             3: ('Überflutung bebauter Gebiete möglich,', 'Straßen werden gesperrt.')}
FARBE = {1: (240, 140, 0), 2: (224, 49, 49), 3: (150, 40, 160)}


def F(s, b=False): return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf' % ('-Bold' if b else ''), s)


def stufe(p):
    w = p.get('w') or 0
    return 3 if p.get('ms3') and w >= p['ms3'] else 2 if p.get('ms2') and w >= p['ms2'] else 1 if p.get('ms1') and w >= p['ms1'] else 0


def kurz(name): return name.split(' (')[0]


def trend_text(t):
    if t is None: return ''
    return '↗ steigt · +%d cm in 6 Stunden' % t if t >= 4 else '↘ fällt · %d cm in 6 Stunden' % t if t <= -4 else '→ etwa gleichbleibend'


def bauen(W, H, pfad, p, st, andere, bk):
    im = Image.new('RGB', (W, H), (14, 30, 48)); d = ImageDraw.Draw(im); s = H / 1920
    d.rectangle([0, 0, W, int(300 * s)], fill=FARBE[st])
    d.text((W // 2, int(105 * s)), 'HOCHWASSER-INFO', font=F(int(80 * s), True), fill='white', anchor='mm')
    d.text((W // 2, int(205 * s)), 'Mümling · Meldestufe %d von 3' % st, font=F(int(50 * s), True), fill=(30, 20, 0) if st == 1 else 'white', anchor='mm')
    y = int(390 * s)
    d.text((W // 2, y), 'Pegel ' + kurz(p['name']), font=F(int(54 * s), True), fill='white', anchor='mm'); y += int(130 * s)
    d.text((W // 2, y), '%d cm' % p['w'], font=F(int(150 * s), True), fill=(90, 170, 255), anchor='mm'); y += int(120 * s)
    d.text((W // 2, y), trend_text(p.get('trend6')), font=F(int(44 * s)), fill=(230, 235, 240), anchor='mm'); y += int(80 * s)
    x0, x1 = 110, W - 110; yy = y + int(30 * s); hh = int(34 * s)
    ms1, ms2, ms3 = p['ms1'], p.get('ms2') or p['ms1'] * 1.5, p.get('ms3') or p['ms1'] * 1.8
    top = max(ms3 * 1.18, p['w'] * 1.05)
    sk = lambda v: x0 + (x1 - x0) * min(v, top) / top
    for a, b, c in [(0, ms1, (47, 158, 68)), (ms1, ms2, FARBE[1]), (ms2, ms3, FARBE[2]), (ms3, top, FARBE[3])]: d.rectangle([sk(a), yy, sk(b), yy + hh], fill=c)
    mx = sk(p['w']); d.polygon([(mx, yy - 6), (mx - 18, yy - 40 * s), (mx + 18, yy - 40 * s)], fill='white')
    for v, t in [(ms1, '1'), (ms2, '2'), (ms3, '3')]: d.text((sk(v), yy + hh + int(30 * s)), 'Stufe ' + t, font=F(int(30 * s)), fill=(200, 210, 220), anchor='mm')
    y = yy + hh + int(110 * s)
    zeilen = [('Was heißt das?', True), (BEDEUTUNG[st][0], False), (BEDEUTUNG[st][1], False)]
    if andere: zeilen.append(('%s: %d cm (Stufe 1 ab %d cm)' % (kurz(andere['name']), andere['w'], andere['ms1']) if stufe(andere) == 0 else
                              '%s: %d cm · Meldestufe %d' % (kurz(andere['name']), andere['w'], stufe(andere)), False))
    if bk: zeilen.append(('Erreicht Bad König etwa gegen %s Uhr.' % bk, False))
    box = [80, y, W - 80, y + int((70 + 62 * len(zeilen)) * s)]; d.rounded_rectangle(box, radius=24, fill=(255, 255, 255))
    yy = y + int(55 * s)
    for t, b in zeilen: d.text((W // 2, yy), t, font=F(int((44 if b else 36) * s), b), fill=(18, 37, 46), anchor='mm'); yy += int(62 * s)
    y = box[3] + int(70 * s)
    for t in ['Ufer und Uferwege meiden', 'Keller und Fahrzeuge in Ufernähe im Blick']:
        d.text((120, y), '• ' + t, font=F(int(38 * s)), fill='white'); y += int(60 * s)
    d.text((W // 2, H - int(150 * s)), 'Daten: HLNUG · hochwasser-hessen.de', font=F(int(38 * s), True), fill=(255, 200, 60), anchor='mm')
    d.text((W // 2, H - int(100 * s)), 'Lizenz CC BY 4.0 · Darstellung: wetter-badkoenig.de', font=F(int(30 * s)), fill=(200, 205, 215), anchor='mm')
    d.text((W // 2, H - int(50 * s)), 'wetter-badkoenig.de · Mümling-Pegel live', font=F(int(32 * s)), fill=(200, 205, 215), anchor='mm')
    im.save(pfad, quality=92)


def main(test=False):
    jetzt = dt.datetime.now(TZ)
    try: D = json.load(open(os.path.join(ROOT, 'data', 'pegel.json'), encoding='utf-8'))
    except Exception: print('Keine Pegeldaten.'); return
    if not test and (jetzt - dt.datetime.fromisoformat(D['abruf'])).total_seconds() > 3600: print('Pegeldaten zu alt – kein Alarm.'); return
    P = [p for p in D.get('pegel', []) if p.get('ms1') and p.get('w') is not None]
    if not P: return
    try: M = json.load(open(MERK, encoding='utf-8'))
    except Exception: M = {}
    if test:   # Probe: Michelstadt auf Meldestufe 1 setzen, nichts merken, nichts melden
        P = [dict(p) for p in P]; P[0]['w'] = P[0]['ms1'] + 6; P[0]['trend6'] = 38; M = {}
    st = max(stufe(p) for p in P)
    if st == 0:
        if M.get('stufe') and all(p['w'] < p['ms1'] - 10 for p in P):
            print('Pegel wieder deutlich unter Meldestufe 1 – Alarm wieder scharf.'); M = dict(stufe=0, ende=jetzt.isoformat(timespec='minutes'))
            json.dump(M, open(MERK, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        else: print('Pegel unter Meldestufe 1.')
        return
    if st <= (M.get('stufe') or 0): print('Meldestufe %d schon gemeldet.' % st); return
    p = sorted([x for x in P if stufe(x) == st], key=lambda x: x['no'] != '24740606')[0]   # bei Gleichstand Michelstadt
    andere = next((x for x in P if x is not p), None)
    bk = None
    if p['no'] == '24740606' and (p.get('trend6') or 0) > 0:
        bk = (dt.datetime.fromisoformat(p['zeit']) + dt.timedelta(hours=FLIESS_BK)).strftime('%H:%M')
    pre = 'pegel-test' if test else 'pegel'
    bauen(1080, 1920, os.path.join(FB, pre + '-story.jpg'), p, st, andere, bk)
    bauen(1080, 1350, os.path.join(FB, pre + '-post.jpg'), p, st, andere, bk)
    tr = p.get('trend6')
    satz = 'Pegel %s hat Meldestufe %d erreicht (%d cm%s).' % (kurz(p['name']), st, p['w'], ', steigt' if (tr or 0) >= 4 else ', fällt' if (tr or 0) <= -4 else '')
    zeilen = ['🌊 Hochwasser-Info Mümling: ' + satz, 'Meldestufe %d: %s %s' % (st, BEDEUTUNG[st][0], BEDEUTUNG[st][1])]
    if andere: zeilen.append('Pegel %s: %d cm%s.' % (kurz(andere['name']), andere['w'], ' (Meldestufe 1 ab %d cm)' % andere['ms1'] if stufe(andere) == 0 else ', Meldestufe %d' % stufe(andere)))
    if bk: zeilen.append('Der Anstieg erreicht Bad König voraussichtlich gegen %s Uhr.' % bk)
    zeilen += ['Bitte Ufer und Uferwege meiden.', '',
               'Daten: Hessisches Landesamt für Naturschutz, Umwelt und Geologie (HLNUG), Lizenz CC BY 4.0 (creativecommons.org/licenses/by/4.0), Darstellung verändert. Amtliche Hochwasserinfos: hochwasser-hessen.de',
               'Live-Pegel 👉 https://wetter-badkoenig.de/#pegel', '#Odenwald #Mümling #BadKönig #Hochwasser #Pegel']
    j = dict(erstellt=jetzt.isoformat(timespec='minutes'), stufe=st, pegel=kurz(p['name']), w=p['w'], titel='Mümling: Meldestufe %d in %s' % (st, kurz(p['name'])), text='\n'.join(zeilen))
    json.dump(j, open(os.path.join(FB, pre + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('Hochwasser-Info gebaut:', j['titel'])
    if test: return
    try:
        sys.path.insert(0, os.path.dirname(__file__)); import app_push
        app_push.melde('pegel-%s-%d' % (jetzt.strftime('%Y%m%d%H'), st), ['warn'], '🌊 Mümling: Meldestufe %d' % st, satz + ' ' + BEDEUTUNG[st][0] + ' ' + BEDEUTUNG[st][1] + ' Daten: HLNUG.', './#pegel')
    except Exception as e: print('App-Push nicht vorgemerkt:', e)
    M.update(stufe=st, erstellt=j['erstellt'], pegel=j['pegel'])
    json.dump(M, open(MERK, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main(test='--test' in sys.argv)
