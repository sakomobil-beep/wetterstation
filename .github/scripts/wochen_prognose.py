#!/usr/bin/env python3
"""Wetter-Prognose der Woche als Bild (13.12.2026, Kingman: „kommt immer sonntags um 20:30 Uhr als Bildpost bei allen 3 Plattformen“).

Baut fb/wochenprognose.jpg (1080×1350) + fb/wochenprognose.json (Text, Datum) für Montag bis Sonntag der kommenden Woche.
Gepostet wird von fb_senden.py wochenprognose (Facebook, Instagram; Threads seit 14.12.2026 aus), sonntags ab 20:30 Uhr, 1× pro Woche.

Sicherheit (Kingman: „ab dem 2., 3. Tag ist es ja nur noch geraten“) – drei Stufen, im Bild als Punkte:
  ●●● Mo/Di und ●●○ Mi/Do: Werte und Regen-Einstufung aus derselben Grundlage wie Max und die Beiträge (fb_post.load():
      Stationskorrektur + gemeinsame Niederschlags-Einstufung der Odenwald-Orte × Modelle) – damit nichts widersprüchlich ist.
  ●○○ Fr–So = TENDENZ: Temperatur als Spanne aus drei Modellen (UKMO, ECMWF-KI, ICON global – seit 19.12.2026), Wetter nur grob
      („wechselhaft & nass“ …), „stürmisch möglich“ wenn mind. ein Modell Böen ≥ 55 km/h rechnet.
Frost nur, wenn der Tiefstwert der gemeinsamen Grundlage ≤ 0 °C ist; Schnee nur nach der gemeinsamen Einstufung.
Gerendert mit Chrome (headless) aus HTML – Hintergrund vorschau.jpg (Gemälde Schlossplatz), Max = max-kopf.png.
Aufruf: python .github/scripts/wochen_prognose.py [--probe]"""
import json, os, sys, html, statistics as S, datetime as dt, subprocess, tempfile, shutil

sys.path.insert(0, os.path.dirname(__file__))
import fb_post as fp

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
FB = os.path.join(ROOT, 'fb')
TZ = fp.TZ
WT = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']
MON = ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember']
NASS = ('schauer', 'regen', 'gewitter')


def modelle(start, ende):
    """Tageswerte von drei Modellen (für die Spannen der Tendenz-Tage)."""
    out = {}
    for m in ('ukmo_seamless', 'ecmwf_aifs025_single', 'icon_global'):   # 19.12.2026: wie Max ab Tag 5 (vorher ICON, ECMWF, GFS)
        try:
            d = fp.get('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&models=%s&start_date=%s&end_date=%s'
                       '&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,wind_gusts_10m_max&timezone=Europe%%2FBerlin'
                       % (fp.LAT, fp.LON, m, start, ende))['daily']
            out[m] = d
        except Exception as e: print('Modell %s nicht abrufbar:' % m, e)
    return out


def tageszeile(d, i, M):
    """Ein Tag als dict für Bild und Text."""
    stufe = 3 if i < 2 else 2 if i < 4 else 1
    N = d.get('nied') or {}
    st = N.get('stufe') or ('regen' if (d.get('regen') or 0) >= 1 else 'trocken')
    schnee = bool(N.get('schnee_tal')) or 71 <= d['code'] <= 77 or d['code'] in (85, 86)
    tag = d['datum'].isoformat()
    werte = {m: {k: (v['%s' % k][v['time'].index(tag)] if tag in v['time'] else None) for k in ('temperature_2m_max', 'temperature_2m_min', 'precipitation_sum', 'wind_gusts_10m_max')} for m, v in M.items()}
    boe_m = [w['wind_gusts_10m_max'] for w in werte.values() if w['wind_gusts_10m_max'] is not None]
    r = dict(tag=WT[d['datum'].weekday()], datum='%d.%d.' % (d['datum'].day, d['datum'].month), stufe=stufe, extra=[])
    if stufe >= 2:
        sonne = round(d.get('sonne') or 0); mm = N.get('mm') if N.get('mm') is not None else (d.get('regen') or 0)
        if schnee: r['ic'], r['w'] = '🌨️', fp.wort_d(d)
        elif st == 'gewitter': r['ic'], r['w'] = '⛈️', 'Gewitter möglich'
        elif st in ('regen', 'schauer'): r['ic'], r['w'] = ('🌧️', 'Regen') if st == 'regen' else ('🌦️', 'Schauer')
        elif st == 'vereinzelt': r['ic'], r['w'] = '🌦️', 'meist trocken'
        elif d['code'] in (45, 48): r['ic'], r['w'] = '🌫️', 'neblig-trüb'
        elif sonne >= 5: r['ic'], r['w'] = '⛅', 'Sonne &amp; Wolken'
        elif sonne >= 1: r['ic'], r['w'] = '🌥️', 'meist bewölkt, trocken'
        else: r['ic'], r['w'] = '☁️', 'bedeckt, trocken'
        if st in NASS and mm >= 1: r['extra'].append(('💧 ' if stufe == 3 else '💧 ca. ') + '%d l/m²' % round(mm))
        if sonne >= 1: r['extra'].append('☀️ %d Std.' % round(sonne))
        if (d.get('boe') or 0) >= 40: r['extra'].append('💨 Böen bis %d' % round(d['boe']))
        if d['tmin'] <= 0: r['extra'].append('❄️ Frost')
        r['hi'], r['lo'] = round(d['tmax']), round(d['tmin'])
        r['nass'] = st in NASS
    else:
        mx = [w['temperature_2m_max'] for w in werte.values() if w['temperature_2m_max'] is not None] or [d['tmax']]
        nass_m = sum(1 for w in werte.values() if (w['precipitation_sum'] or 0) >= 1)
        nass = st in NASS or nass_m >= 2
        if schnee: r['ic'], r['w'] = '🌨️', 'winterlich, Schnee möglich'
        elif nass: r['ic'], r['w'] = '🌧️', 'wechselhaft &amp; nass'
        elif st == 'vereinzelt' or nass_m == 1: r['ic'], r['w'] = '🌦️', 'wechselhaft, Regen möglich'
        else: r['ic'], r['w'] = '🌥️', 'eher trocken'
        if sum(1 for b in boe_m if b >= 55): r['extra'].append('💨 stürmisch möglich')
        if d['tmin'] <= 0 or min([w['temperature_2m_min'] for w in werte.values() if w['temperature_2m_min'] is not None] or [9]) <= 0: r['extra'].append('❄️ Frost möglich')
        a, b = round(min(mx + [d['tmax']])), round(max(mx + [d['tmax']]))
        r['spanne'] = '%d°' % a if a == b else '%d–%d°' % (a, b)
        r['nass'] = nass
        r['sturm'] = any(b >= 55 for b in boe_m)
    return r


def max_satz(R, days):
    """Max fasst die Woche zusammen – nur aus den Tageszeilen, nichts dazuerfunden."""
    tmax = S.mean(d['tmax'] for d in days[:4])
    teile = []
    mon = days[0]['datum'].month
    if tmax >= 8 and mon in (11, 12, 1, 2): teile.append('Mild für Dezember!' if mon == 12 else 'Mild für die Jahreszeit!')
    elif tmax <= 2: teile.append('Winterlich kalt!')
    def lage(rs):
        n = sum(1 for r in rs if r.get('nass'))
        return 'nass' if n == len(rs) else 'trocken' if n == 0 else 'wechselhaft'
    a, m = lage(R[:2]), lage(R[2:4])
    wort = {'nass': 'nass', 'trocken': 'meist trocken', 'wechselhaft': 'wechselhaft'}
    teile.append('Zum Wochenstart %s, zur Wochenmitte %s.' % (wort[a], wort[m]) if a != m else 'Bis Donnerstag %s.' % wort[a])
    e = lage(R[4:]); sturm = any(r.get('sturm') for r in R[4:])
    teile.append('Am Wochenende wird es wohl %s%s.' % ({'nass': 'nass', 'trocken': 'eher trocken', 'wechselhaft': 'wechselhaft'}[e], ' und windig' if sturm else ''))
    if any('Frost' in ' '.join(r['extra']) for r in R[:4]): teile.append('Nachts teils Frost!')
    return ' '.join(teile)


def html_bild(R, satz, von, bis, stand):
    rows = ''
    for i, r in enumerate(R):
        if i == 4: rows += '<div class="tlab">🔭 TENDENZ – kann sich noch ändern</div>'
        dots = '●' * r['stufe'] + '○' * (3 - r['stufe'])
        tp = ('<span class="hi">%d°</span><span class="lo">%d°</span>' % (r['hi'], r['lo'])) if r['stufe'] >= 2 else '<span class="hi sp">%s</span>' % r['spanne']
        rows += ('<div class="r s%d"><div class="tag"><b>%s</b><small>%s <span class="dots">%s</span></small></div><div class="ic">%s</div>'
                 '<div class="w"><b>%s</b><small>%s</small></div><div class="tp">%s</div></div>') % (r['stufe'], r['tag'], r['datum'], dots, r['ic'], r['w'], ' · '.join(r['extra']), tp)
    zeitraum = ('%d.–%d. %s' % (von.day, bis.day, MON[bis.month - 1]) if von.month == bis.month else '%d. %s – %d. %s' % (von.day, MON[von.month - 1], bis.day, MON[bis.month - 1])).upper()
    return '''<!doctype html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box}body{margin:0;width:1080px;height:1350px;font-family:'DejaVu Sans',sans-serif;background:linear-gradient(180deg,#0f2233,#16324a);color:#fff;overflow:hidden;position:relative}
.kopf{height:250px;background:url(bg.jpg) center 40%%/cover;position:relative}
.kopf:after{content:"";position:absolute;inset:0;background:linear-gradient(180deg,rgba(15,34,51,.25),#0f2233)}
.tit{position:absolute;left:50px;bottom:22px;z-index:2}.tit small{display:block;font-size:26px;color:#ffd43b;font-weight:700;letter-spacing:.06em}.tit b{font-size:54px;letter-spacing:-1px}
.max{position:absolute;right:46px;top:262px;width:150px;z-index:3}
.bub{margin:22px 220px 16px 50px;background:#fff;color:#12252e;font-size:26px;font-weight:700;padding:16px 22px;border-radius:22px;line-height:1.3;position:relative;min-height:122px}
.bub:after{content:"";position:absolute;right:-18px;top:26px;border:12px solid transparent;border-left:22px solid #fff}
.liste{padding:0 50px}
.r{display:grid;grid-template-columns:230px 80px 1fr 160px;align-items:center;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.12);border-radius:20px;padding:12px 22px;margin-bottom:11px;height:98px}
.r .tag b{display:block;font-size:31px}.r .tag small{font-size:22px;color:#b8cad8}
.r .ic{font-size:54px;text-align:center}
.r .w b{display:block;font-size:27px}.r .w small{font-size:22px;color:#b8cad8}
.r .tp{text-align:right;font-size:44px;font-weight:700}.r .tp .lo{font-size:30px;color:#8fb3d1;margin-left:14px;font-weight:400}
.r .hi{color:#ffa94d}.sp{font-size:38px}
.r.s1{opacity:.75;border-style:dashed}.dots{color:#ffd43b;letter-spacing:2px;margin-left:6px}
.tlab{margin:6px 0 10px;font-size:21px;color:#b8cad8;letter-spacing:.05em}
.fuss{position:absolute;left:0;right:0;bottom:0;height:96px;background:#ffd43b;color:#12252e;display:flex;align-items:center;justify-content:space-between;padding:0 50px}
.fuss b{font-size:36px;white-space:nowrap}.fuss span{font-size:17px;text-align:right;line-height:1.35}
</style></head><body>
<div class="kopf"><div class="tit"><small>📅 ODENWALD · %s</small><b>Wetter-Prognose der Woche</b></div></div>
<img class="max" src="max.png">
<div class="bub">%s</div>
<div class="liste">%s</div>
<div class="fuss"><b>wetter-badkoenig.de</b><span>Sicherheit: ●●● gut · ●●○ mittel · ●○○ grob<br>Stand %s · Modelle: DWD · ECMWF · GFS</span></div>
</body></html>''' % (zeitraum, html.escape(satz), rows, stand)


def rendern(html_text, ziel):
    tmp = tempfile.mkdtemp()
    try:
        shutil.copy(os.path.join(ROOT, 'vorschau.jpg'), os.path.join(tmp, 'bg.jpg'))
        shutil.copy(os.path.join(ROOT, 'max-kopf.png'), os.path.join(tmp, 'max.png'))
        open(os.path.join(tmp, 'w.html'), 'w', encoding='utf-8').write(html_text)
        chrome = shutil.which('google-chrome') or shutil.which('chromium-browser') or shutil.which('chromium')
        png = os.path.join(tmp, 'w.png')
        subprocess.run([chrome, '--headless=new', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1',
                        '--window-size=1080,1350', '--screenshot=' + png, 'file://' + os.path.join(tmp, 'w.html')], check=True, timeout=120,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        from PIL import Image
        Image.open(png).convert('RGB').crop((0, 0, 1080, 1350)).save(ziel, quality=92)
    finally: shutil.rmtree(tmp, ignore_errors=True)


def text_post(R, satz, von, bis):
    z = ['📅 Wetter-Prognose der Woche für den Odenwald (%d.%d.–%d.%d.)' % (von.day, von.month, bis.day, bis.month), '', '🧑‍💼 Max: „%s“' % satz, '']
    for i, r in enumerate(R):
        if i == 4: z += ['', '🔭 Tendenz (kann sich noch ändern):']
        w = html.unescape(r['w'])
        if r['stufe'] >= 2: z.append('%s %s: %s, %d° / %d°%s' % (r['ic'], r['tag'], w, r['hi'], r['lo'], (' · ' + ' · '.join(r['extra'])) if r['extra'] else ''))
        else: z.append('%s %s: %s, %s%s' % (r['ic'], r['tag'], w, r['spanne'], (' · ' + ' · '.join(r['extra'])) if r['extra'] else ''))
    z += ['', 'Sicherheit: Montag/Dienstag gut, Mittwoch/Donnerstag mittel, ab Freitag nur eine grobe Tendenz.',
          'Jeden Tag neu: Morgen- und Abendvideo mit Max 👉 https://wetter-badkoenig.de', '',
          '#Odenwald #BadKönig #Odenwaldkreis #Wetter #Wetterprognose #Wochenwetter']
    return '\n'.join(z)


def main(probe=False):
    fp.LOAD_TAGE = 8
    days, warn = fp.load()
    jetzt = dt.datetime.now(TZ)
    # Montag bis Sonntag der kommenden Woche (sonntags gebaut: ab morgen)
    mo = jetzt.date() + dt.timedelta(days=(7 - jetzt.weekday()) % 7 or 7)
    woche = [d for d in days if mo <= d['datum'] <= mo + dt.timedelta(days=6)]
    if len(woche) < 7: print('Nur %d Tage der Woche vorhanden – mit Modelltagen auffüllen nicht möglich.' % len(woche))
    if len(woche) < 5: raise SystemExit('Zu wenige Tage für die Wochenprognose.')
    M = modelle(woche[0]['datum'].isoformat(), woche[-1]['datum'].isoformat())
    R = [tageszeile(d, i, M) for i, d in enumerate(woche)]
    satz = max_satz(R, woche)
    stand = '%s %d.%d., %s Uhr' % (['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'][jetzt.weekday()], jetzt.day, jetzt.month, jetzt.strftime('%H:%M'))
    rendern(html_bild(R, satz, woche[0]['datum'], woche[-1]['datum'], stand), os.path.join(FB, 'wochenprognose.jpg'))
    j = dict(erstellt=jetzt.isoformat(timespec='minutes'), datum=jetzt.date().isoformat(), probe=probe,
             woche=[woche[0]['datum'].isoformat(), woche[-1]['datum'].isoformat()], satz=satz, tage=R,
             text=text_post(R, satz, woche[0]['datum'], woche[-1]['datum']))
    json.dump(j, open(os.path.join(FB, 'wochenprognose.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('Wochenprognose gebaut:', satz)


if __name__ == '__main__':
    main(probe='--probe' in sys.argv)
