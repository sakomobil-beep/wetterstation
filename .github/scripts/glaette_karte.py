#!/usr/bin/env python3
"""Glätte-Karte für die kommende Nacht (30.11.2026, Kingmans Wunsch – Idee 4 von nordhessenwetter.de).

Jede der 12 Gemeinden des Odenwaldkreises bekommt eine Farbe – mit GENAU der Glätte-Regel der gemeinsamen Einstufung
(fb_post.lage_winter): vier Modelle (ICON-D2, AROME, ECMWF, ICON-EU, gewichtet wie die Vorhersage), Zeitraum 18 bis 10 Uhr,
je Ort×Modell die schwerste Art (Glatteis > Schnee > überfrierende Nässe > Reif), Stufe ab 30 % Anteil (Glatteis ab 20 %).
  Grün = keine Glätte · Gelb = Reif möglich · Rot = überfrierende Nässe, Schnee oder Glatteis

Schreibt:  data/glaette-karte.json  (Website, Reiter „Glätte-Karte“)
           data/hitliste.json       (Hitliste des Tages, Website)
           fb/glaette.jpg + fb/glaette.json  (Abendpost ab 21 Uhr über den stündlichen DWD-Lauf – nur wenn mindestens eine Gemeinde gelb oder rot ist)"""
import json, os, sys, time, math, urllib.request, datetime as dt
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hitliste
import om_weg   # 24.12.2026: Open-Meteo zuerst über Cloudflare

TZ = ZoneInfo('Europe/Berlin')
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
FONTS = os.path.join(ROOT, '.github', 'fonts')
# Hauptort je Gemeinde (Breitengrad, Längengrad) – Talorte wie in fb_post.TAELER/HOEHEN
ORTE = {'Bad König': (49.743, 9.006), 'Breuberg': (49.818, 9.040), 'Höchst i.Odw.': (49.799, 8.994), 'Michelstadt': (49.678, 9.004),
        'Erbach': (49.657, 8.994), 'Mossautal': (49.667, 8.937), 'Oberzent': (49.567, 8.976), 'Brombachtal': (49.733, 8.945),
        'Reichelsheim (Odenwald)': (49.713, 8.838), 'Fränkisch-Crumbach': (49.745, 8.857), 'Brensbach': (49.773, 8.884), 'Lützelbach': (49.789, 9.074)}
NAME = {'Höchst i.Odw.': 'Höchst', 'Reichelsheim (Odenwald)': 'Reichelsheim'}
MODELLE = ('icon_d2', 'meteofrance_arome_france_hd', 'ecmwf_ifs025', 'icon_eu')
GEWICHT = {'icon_d2': 0.55, 'meteofrance_arome_france_hd': 0.05, 'ecmwf_ifs025': 0.10, 'icon_eu': 0.30}   # = fb_post.gewicht(m, 0)   # 19.12.2026 Kingman: mehr ICON-D2/ICON-EU (Rückrechnung 5.–19.12.: Nacht 1,05 -> 0,94 Grad, Tag 0,71 -> 0,67); vorher 40/30/15/15
REIHE = ('keine', 'reif', 'naesse', 'schnee', 'glatteis')
FARBE = {'gruen': (76, 175, 80), 'gelb': (250, 196, 40), 'rot': (229, 57, 53)}
TAGE = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']
MONATE = ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember']


def farbe(stufe): return 'gruen' if stufe == 'keine' else 'gelb' if stufe == 'reif' else 'rot'


def abrufen():
    la = ','.join(str(v[0]) for v in ORTE.values()); lo = ','.join(str(v[1]) for v in ORTE.values())
    url = ('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&models=%s&timezone=Europe%%2FBerlin&forecast_days=3'
           '&hourly=temperature_2m,weather_code,relative_humidity_2m,wind_speed_10m,precipitation,snowfall,dew_point_2m,cloud_cover') % (la, lo, ','.join(MODELLE))
    for v in range(3):   # 20.12.2026: 3 statt 5 Versuche – danach DWD
        try:
            with urllib.request.urlopen(url, timeout=60) as r: return json.load(r)
        except Exception as e:
            print('Open-Meteo:', e); time.sleep(10 * (v + 1))
    try:   # 20.12.2026: Open-Meteo-Ausfall → DWD-Daten je Ort (om_ersatz.py), gleiche Form wie die Open-Meteo-Liste
        import om_ersatz
        aus = om_ersatz.laden(url)
        print('Glätte-Karte mit DWD-Daten (Ausfallschutz).'); return aus
    except Exception as e:
        print('DWD-Ausfallschutz nicht möglich:', e)
    raise SystemExit('Open-Meteo nicht erreichbar – Glätte-Karte bleibt unverändert.')


def einstufen(H, vt, tag):
    """Wie fb_post.lage_winter.auswerten – nur für einen Ort."""
    T = H['time']
    idx = [k for k, t in enumerate(T) if (t[:10] == vt and int(t[11:13]) >= 18) or (t[:10] == tag and int(t[11:13]) <= 10)]
    gl = {k: 0.0 for k in REIHE}; s = 0.0; tmins = []
    for m in MODELLE:
        tt = H.get('temperature_2m_' + m)
        if not tt or all(tt[k] is None for k in idx): continue
        g = lambda k_, key: (H.get(key + '_' + m) or [None] * len(T))[k_]
        art = 'keine'
        for k in idx:
            t_ = tt[k]
            if t_ is None: continue
            c, wi = g(k, 'weather_code'), g(k, 'wind_speed_10m')
            sn, td, cc = g(k, 'snowfall') or 0, g(k, 'dew_point_2m'), g(k, 'cloud_cover')
            nass_vorher = any((g(j, 'precipitation') or 0) >= 0.1 for j in range(max(0, k - 6), k + 1))
            if c in (56, 57, 66, 67): neu = 'glatteis'
            elif sn > 0 and t_ <= 1: neu = 'schnee'
            elif t_ <= 0.5 and nass_vorher: neu = 'naesse'
            elif t_ <= 0 and td is not None and td >= t_ - 1 and (wi or 0) <= 8 and (cc is None or cc <= 40): neu = 'reif'
            else: neu = 'keine'
            if REIHE.index(neu) > REIHE.index(art): art = neu
        gl[art] += GEWICHT[m]; s += GEWICHT[m]
        tmins.append((GEWICHT[m], min(tt[k] for k in idx if tt[k] is not None)))
    if not s: return None
    an = {k: round(100 * v / s) for k, v in gl.items()}
    stufe = 'keine'
    for k in reversed(REIHE[1:]):   # schwerste Art zuerst; Anteil zählt inkl. schwererer Arten
        if sum(an[x] for x in REIHE[REIHE.index(k):]) >= (20 if k == 'glatteis' else 30): stufe = k; break
    tmin = round(sum(w * t for w, t in tmins) / sum(w for w, _ in tmins), 1)
    return dict(stufe=stufe, farbe=farbe(stufe), anteil=sum(an[x] for x in REIHE[1:]), tmin=tmin, arten=an)


def fz(v): return '0' if abs(v) < 0.05 else ('%.1f' % v).replace('.', ',').replace('-', '−')


def font(n, w='Medium'):
    for p in (os.path.join(FONTS, 'Poppins-%s.ttf' % w), '/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf' % ('-Bold' if w == 'Bold' else '')):
        try: return ImageFont.truetype(p, n)
        except Exception: pass
    return ImageFont.load_default()


def bild(G, karte, titel_nacht, ziel, story=False):
    # story=True: 1080×1920 für Facebook-/Instagram-Story (01.12.2026), sonst 1080×1350 Bildbeitrag
    W, H = (1080, 1920) if story else (1080, 1350)
    T0 = 170 if story else 55   # Titel tiefer, damit die Story-Leiste oben nichts verdeckt
    im = Image.new('RGB', (W, H)); d = ImageDraw.Draw(im)
    for y in range(H):
        a = y / H; d.line([(0, y), (W, y)], fill=(int(16 + 10 * a), int(36 + 20 * a), int(72 + 30 * a)))
    def mitte(y, t, ft, c=(255, 255, 255)): d.text(((W - d.textlength(t, font=ft)) / 2, y), t, font=ft, fill=c)
    mitte(T0, 'GLÄTTE-KARTE FÜR HEUTE NACHT', font(52, 'Bold'))
    mitte(T0 + 70, 'Odenwaldkreis · ' + titel_nacht, font(32), (190, 210, 235))
    lo0, lo1, la0, la1 = 8.80, 9.18, 49.47, 49.86
    kx = math.cos(math.radians(49.67)); hk = 1080 if story else 860; sc = min(900 / ((lo1 - lo0) * kx), hk / (la1 - la0)); ox = (W - (lo1 - lo0) * kx * sc) / 2; oy = T0 + 170 if story else 215
    P = lambda lo, la: (ox + (lo - lo0) * kx * sc, oy + (la1 - la) * sc)
    for n, polys in G.items():
        if n not in karte: continue
        for poly in polys:
            pts = [P(*p) for p in poly]; d.polygon(pts, fill=FARBE[karte[n]['farbe']]); d.line(pts + [pts[0]], fill=(255, 255, 255), width=3)
    OFF = {'Fränkisch-Crumbach': (-22, 10), 'Brensbach': (10, -12), 'Brombachtal': (-8, 12), 'Bad König': (18, -6), 'Höchst i.Odw.': (10, 6),
           'Breuberg': (8, -10), 'Reichelsheim (Odenwald)': (-8, 18)}
    LBL = {'Höchst i.Odw.': 'Höchst', 'Reichelsheim (Odenwald)': 'Reichelsheim', 'Fränkisch-Crumbach': 'Fr.-\nCrumbach'}
    ft = font(21, 'Bold')
    for n, polys in G.items():
        if n not in karte: continue
        ring = max(polys, key=len)
        X, Y = P(sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))
        X += OFF.get(n, (0, 0))[0]; Y += OFF.get(n, (0, 0))[1]
        zeilen = LBL.get(n, n).split('\n') + [fz(karte[n]['tmin']) + '°']; yy = Y - 13 * len(zeilen)
        for z in zeilen:
            d.text((X - d.textlength(z, font=ft) / 2, yy), z, font=ft, fill=(25, 35, 60), stroke_width=3, stroke_fill=(255, 255, 255)); yy += 26
    y = 1500 if story else 1125
    for c, t in (('gruen', 'Grün: keine Glätte erwartet'), ('gelb', 'Gelb: Reif / Bodenfrost möglich'), ('rot', 'Rot: Glätte (überfrierende Nässe, Schnee, Glatteis)')):
        d.rounded_rectangle([90, y, 130, y + 40], 8, fill=FARBE[c]); d.text((150, y - 2), t, font=font(30), fill=(255, 255, 255)); y += 52
    mitte(1700 if story else 1290, 'Zahl = Tiefstwert der Nacht · wetter-badkoenig.de', font(26), (190, 210, 235))
    im.save(ziel, quality=92)


def liste(namen):
    namen = [NAME.get(n, n) for n in namen]
    return namen[0] if len(namen) == 1 else ', '.join(namen[:-1]) + ' und ' + namen[-1]


def post_text(karte, nacht_wort):
    rot = [n for n in ORTE if karte.get(n, {}).get('farbe') == 'rot']
    gelb = [n for n in ORTE if karte.get(n, {}).get('farbe') == 'gelb']
    gruen = [n for n in ORTE if karte.get(n, {}).get('farbe') == 'gruen']
    art = {'naesse': 'überfrierende Nässe', 'schnee': 'Schneeglätte', 'glatteis': 'Glatteis'}
    z = ['🧊 Glätte-Check für heute Nacht (%s)' % nacht_wort, '']
    if rot:
        arten = sorted({karte[n]['stufe'] for n in rot}, key=REIHE.index, reverse=True)
        z.append('🔴 Glättegefahr (%s): %s' % (', '.join(art[a] for a in arten), liste(rot)))
    if gelb: z.append('🟡 Reif möglich – Scheiben und Brücken können glatt sein: %s' % liste(gelb))
    if gruen: z.append('🟢 Voraussichtlich keine Glätte: %s' % liste(gruen))
    k = min(karte, key=lambda n: karte[n]['tmin'])
    z += ['', '❄️ Am kältesten wird es voraussichtlich in %s mit %s °C.' % (NAME.get(k, k), fz(karte[k]['tmin']))]
    z.append('🚗 Morgens etwas mehr Zeit einplanen und vorsichtig fahren!' if rot else '🚗 Morgens lieber ein paar Minuten mehr einplanen.')
    z += ['', 'Die Karte zeigt jede Gemeinde im Odenwaldkreis – berechnet für jede Gemeinde aus vier Wettermodellen.',
          'Live-Werte & Vorhersage 👉 https://wetter-badkoenig.de', '#BadKönig #Odenwald #Wetter #Glätte #Odenwaldkreis']
    return '\n'.join(z)


def main():
    jetzt = dt.datetime.now(TZ)
    # ab 10 Uhr (Ende der vergangenen Nacht) immer die kommende Nacht (1.12.2026)
    vt_d = jetzt.date() if jetzt.hour >= 10 else jetzt.date() - dt.timedelta(days=1)
    tag_d = vt_d + dt.timedelta(days=1)
    A = abrufen()
    karte = {}
    for (n, _), X in zip(ORTE.items(), A if isinstance(A, list) else [A]):
        e = einstufen(X['hourly'], vt_d.isoformat(), tag_d.isoformat())
        if e: karte[n] = e; print('%-24s %-8s %3d %%  Tmin %5.1f' % (n, e['stufe'], e['anteil'], e['tmin']))
    if len(karte) < 10: raise SystemExit('Zu wenige Gemeinden berechnet (%d) – nichts geändert.' % len(karte))
    titel_nacht = 'Nacht auf %s, %d. %s' % (TAGE[tag_d.weekday()], tag_d.day, MONATE[tag_d.month - 1])
    out = dict(stand=jetzt.isoformat(timespec='minutes'), nacht=dict(von=vt_d.isoformat() + 'T18:00', bis=tag_d.isoformat() + 'T10:00', titel=titel_nacht),
               regel='Gemeinsame Einstufung: 4 Modelle, 18–10 Uhr, Stufe ab 30 % (Glatteis ab 20 %)',
               gemeinden={n: dict(karte[n], name=NAME.get(n, n)) for n in karte})
    json.dump(out, open(os.path.join(ROOT, 'data', 'glaette-karte.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    try:
        h = hitliste.tag(jetzt)
        if h: json.dump(h, open(os.path.join(ROOT, 'data', 'hitliste.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    except Exception as e: print('Hitliste nicht möglich:', e)
    # Abendpost: Bild + Text immer neu, gepostet wird nur bei Gelb/Rot (fb_senden.py glaette, ab 20:30 Uhr)
    G = json.load(open(os.path.join(ROOT, 'data', 'odenwald-gemeinden.json'), encoding='utf-8'))['gemeinden']
    posten = any(k['farbe'] != 'gruen' for k in karte.values())
    bild(G, karte, titel_nacht, os.path.join(ROOT, 'fb', 'glaette.jpg'))
    bild(G, karte, titel_nacht, os.path.join(ROOT, 'fb', 'glaette-story.jpg'), story=True)
    json.dump(dict(datum=jetzt.date().isoformat(), erstellt=jetzt.isoformat(timespec='minutes'), posten=posten,
                   text=post_text(karte, 'Nacht auf ' + TAGE[tag_d.weekday()])),
              open(os.path.join(ROOT, 'fb', 'glaette.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('Abendpost:', 'ja (Gelb/Rot vorhanden)' if posten else 'nein (alles grün)')


if __name__ == '__main__':
    main()
