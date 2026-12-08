#!/usr/bin/env python3
"""Von Hand gepostete Beiträge aus dem Control Center (01.12.2026, Kingmans Wunsch):
   ❄️ Frost-/Nebel-Hinweis und ⚡ Sondermeldungen – wahlweise als Bildbeitrag oder als Story.

Aufruf (Ablauf hand-post.yml, angestoßen von einem Knopf im WC):
   hand_post.py frost  [post|story]  [Text]
   hand_post.py sonder [post|story]  [Text]  <sonder-typ>

Frost: wird hier frisch geprüft – mit DERSELBEN Regel wie im Control Center (alle 4 Modelle + die an die Station angepasste
Vorhersage müssen für morgen früh 0–9 Uhr Frost ≤ 0 °C zeigen). Ist der Frost nicht sicher, wird NICHT gepostet.
Schreibt fb/hand.json (was gepostet werden soll) und die Bilder fb/frost.jpg, fb/frost-story.jpg bzw. fb/sonder-story.jpg.
fb_senden.py hand postet danach."""
import json, os, sys, math, time, urllib.request, datetime as dt
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont, ImageFilter

TZ = ZoneInfo('Europe/Berlin')
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
FB = os.path.join(ROOT, 'fb')
FONTS = os.path.join(ROOT, '.github', 'fonts')
MODS = ('icon_d2', 'meteofrance_arome_france_hd', 'ecmwf_ifs025', 'icon_eu')
TAGE = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']
MONATE = ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember']


def font(n, w='Medium'):
    for p in (os.path.join(FONTS, 'Poppins-%s.ttf' % w), '/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf' % ('-Bold' if w == 'Bold' else '')):
        try: return ImageFont.truetype(p, n)
        except Exception: pass
    return ImageFont.load_default()


def laden(url):
    for v in range(4):
        try:
            with urllib.request.urlopen(url, timeout=40) as r: return json.load(r)
        except Exception as e:
            print('Abruf:', e); time.sleep(15 * (v + 1))
    raise SystemExit('Daten nicht abrufbar.')


def story_aus_bild(src, ziel):
    """Quadratisches/hohes Bild auf 1080×1920 (Story): unscharfer Hintergrund aus dem Bild, Bild mittig."""
    b = Image.open(src).convert('RGB')
    bg = b.resize((max(1080, int(1920 * b.width / b.height)), 1920))
    x0 = (bg.width - 1080) // 2; bg = bg.crop((x0, 0, x0 + 1080, 1920)).filter(ImageFilter.GaussianBlur(40))
    bg = Image.blend(bg, Image.new('RGB', bg.size, (10, 20, 40)), 0.45)
    w = 1000; h = int(b.height * w / b.width)
    if h > 1500: h = 1500; w = int(b.width * h / b.height)
    bg.paste(b.resize((w, h)), ((1080 - w) // 2, (1920 - h) // 2))
    bg.save(ziel, quality=92)


def schneeflocke(d, cx, cy, r, farbe, breite):
    for k in range(6):
        a = k * math.pi / 3; x, y = cx + r * math.cos(a), cy + r * math.sin(a)
        d.line([(cx, cy), (x, y)], fill=farbe, width=breite)
        for t in (0.55, 0.8):
            px, py = cx + r * t * math.cos(a), cy + r * t * math.sin(a); z = r * 0.22
            for s in (-1, 1):
                d.line([(px, py), (px + z * math.cos(a + s * 0.8), py + z * math.sin(a + s * 0.8))], fill=farbe, width=max(2, breite - 3))


def frost():
    jetzt = dt.datetime.now(TZ); ziel = jetzt.date() + dt.timedelta(days=1); zt = ziel.isoformat()
    u = ('https://api.open-meteo.com/v1/forecast?latitude=49.750&longitude=9.017&elevation=185&timezone=Europe%2FBerlin&forecast_days=3'
         '&models=' + ','.join(MODS) + '&hourly=temperature_2m,dew_point_2m,visibility,weather_code,precipitation,wind_speed_10m')
    h = laden(u)['hourly']; mins = []; sicht = 99999; nebel = glatt = False
    for m in MODS:
        T = h.get('temperature_2m_' + m)
        if not T: continue
        V, W, P = h.get('visibility_' + m), h.get('weather_code_' + m), h.get('precipitation_' + m)
        mn = None
        for i, t in enumerate(h['time']):
            if t[:10] != zt or int(t[11:13]) > 9 or T[i] is None: continue
            mn = T[i] if mn is None else min(mn, T[i])
            if V and V[i] is not None: sicht = min(sicht, V[i])
            if (W and W[i] in (45, 48)) or (V and V[i] is not None and V[i] < 1000): nebel = True
            if P and (P[i] or 0) > 0 and T[i] <= 1: glatt = True
        if mn is not None: mins.append(mn)
    if len(mins) < 2: raise SystemExit('Zu wenige Modelle.')
    tmin = max(mins)
    try:
        d = laden('https://wetter-badkoenig.de/fb/daten.json?v=%d' % time.time())
        tg = [x for x in d.get('tage', []) if x.get('datum') == zt]
        if tg: tmin = max(tmin, tg[0].get('frost_min', tg[0].get('tmin', tmin)))
    except SystemExit: tg = []
    NK = (tg[0].get('nacht') if tg else None) or {}   # 02.12.2026: Kratz-Einstufung (fb_post.nacht_kratzen)
    frostig = tmin <= 0 and len(mins) >= 3
    kst = NK.get('kratzen') or ('ueberall' if frostig else 'keins')
    nebel = nebel and frostig; glatt = glatt and frostig
    if kst == 'keins' and not glatt:
        return None, ('Für %s früh laut Kratz-Einstufung kein Kratzen nötig (z. B. dichte Wolken, trocken) – nicht gepostet.' % TAGE[ziel.weekday()]) if frostig else \
                     'Kein sicherer Frost für %s früh (wärmster Modellwert %.1f °C) – nicht gepostet.' % (TAGE[ziel.weekday()], tmin)
    korte = ', '.join((NK.get('kratzen_orte') or [])[:4]) if kst == 'stellenweise' else ''
    tr = round(tmin); tt = ('' if tr <= 0 else '+') + '%d °C' % tr
    tag = TAGE[ziel.weekday()]
    z = ['❄️ Kleiner Hinweis für morgen früh (%s)' % tag, '',
         ('🌡️ Die Temperaturen gehen in der Nacht auf etwa %s zurück – alle Wettermodelle sind sich einig: Es gibt Frost.' % tt) if frostig else
         ('🌡️ In der klaren Nacht kühlt es auf etwa %s ab – die Autoscheiben werden dabei noch kälter als die Luft.' % tt),
         ('🧊 Stellenweise%s solltet ihr ein paar Minuten zum Scheibenkratzen einplanen.' % ((', vor allem in ' + korte + ',') if korte else '')) if kst == 'stellenweise' else
         ('🧊 Plant am besten ein paar Minuten zum Scheibenkratzen ein, bevor ihr losfahrt.' if kst == 'ueberall' else '🧊 Die Scheiben bleiben wohl frei, aber auf den Straßen kann es glatt werden.'),
         '⚠️ Dazu ist etwas Niederschlag möglich – auf Brücken, in Waldstücken und auf Nebenstraßen kann es glatt werden.' if glatt else '🛣️ Auf Brücken, in Senken und im Wald kann es stellenweise glatt sein.']
    if nebel: z.append('🌫️ Auch Nebel ist möglich' + (', teils mit Sichtweiten unter 500 m' if sicht < 500 else '') + ' – Licht an und Abstand halten.')
    z += ['', '🚗 Wer früh zur Arbeit oder zur Schule fährt: etwas mehr Zeit einplanen und vorsichtig fahren!', '',
          'Das ist keine amtliche Warnung, nur eine Empfehlung von eurer privaten Wetterstation. 😊', 'Kommt gut an! 👋', '',
          '🌐 wetter-badkoenig.de', '#Odenwald #Odenwaldkreis #BadKönig #Wetter #Frost']
    datum_lang = '%s, %d. %s %d' % (tag, ziel.day, MONATE[ziel.month - 1], ziel.year)
    for groesse, datei in (((1080, 1080), 'frost.jpg'), ((1080, 1920), 'frost-story.jpg')):
        W, H = groesse; im = Image.new('RGB', (W, H)); d = ImageDraw.Draw(im)
        for y in range(H):   # Verlauf wie im Control Center: dunkelblau -> hellblau -> fast weiß
            a = y / H
            c = [int(13 + (79 - 13) * a / .6), int(71 + (195 - 71) * a / .6), int(161 + (247 - 161) * a / .6)] if a < .6 else \
                [int(79 + (225 - 79) * (a - .6) / .4), int(195 + (245 - 195) * (a - .6) / .4), int(247 + (254 - 247) * (a - .6) / .4)]
            d.line([(0, y), (W, y)], fill=tuple(c))
        import random; rnd = random.Random(7)
        for k in range(90 if H == 1080 else 150):
            x, y = rnd.randint(0, W), rnd.randint(0, int(H * .75)); r = 2 + k % 4; d.ellipse([x - r, y - r, x + r, y + r], fill=(235, 245, 255))
        oy = 0 if H == 1080 else 300
        def mitte(y, t, f, c=(255, 255, 255)): d.text(((W - d.textlength(t, font=f)) / 2, y + oy), t, font=f, fill=c)
        mitte(55, 'Private Wetterstation Bad König', font(44, 'Bold'))
        schneeflocke(d, W / 2, 225 + oy, 85, (255, 255, 255), 12)
        mitte(345, 'Morgen früh:', font(80, 'Bold')); mitte(440, {'stellenweise': 'Stellenweise kratzen!', 'keins': 'Vorsicht, Glätte!'}.get(kst, 'Kratzen einplanen!'), font(80, 'Bold'))
        mitte(560, 'Tiefstwert um ' + tt, font(54, 'Bold'))
        mitte(645, '  ·  '.join(['Frost / Glätte möglich'] + (['Nebel möglich'] if nebel else [])), font(42))
        d.rounded_rectangle([70, 735 + oy, W - 70, 935 + oy], 30, fill=(245, 250, 255))
        mitte(765, 'Fahrt vorsichtig & plant Zeit ein', font(46, 'Bold'), (1, 87, 155))
        mitte(830, datum_lang, font(32), (55, 88, 122)); mitte(875, 'Empfehlung – keine amtliche Warnung', font(28), (55, 88, 122))
        mitte(990 if H == 1080 else 1420, 'wetter-badkoenig.de', font(40, 'Bold'), (1, 87, 155))
        im.save(os.path.join(FB, datei), quality=92)
    return dict(key='frost', titel='❄️ Frost-Hinweis', bild='frost.jpg', story='frost-story.jpg', text='\n'.join(z)), None


def sonder(typ):
    j = json.load(open(os.path.join(FB, 'sonder.json'), encoding='utf-8'))
    m = [x for x in j.get('meldungen', []) if x.get('typ') == typ]
    if not m: return None, 'Sondermeldung „%s“ gibt es gerade nicht mehr – nicht gepostet.' % typ
    m = m[0]
    story_aus_bild(os.path.join(FB, m['bild']), os.path.join(FB, 'sonder-story.jpg'))
    return dict(key='sonder-' + typ, titel=(m.get('emoji', '⚡') + ' ' + m.get('titel', typ)).strip(), bild=m['bild'], story='sonder-story.jpg', text=m['text']), None


def main():
    typ = sys.argv[1] if len(sys.argv) > 1 else ''
    art = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] in ('post', 'story') else 'post'
    text = sys.argv[3].strip() if len(sys.argv) > 3 else ''
    if typ == 'frost': e, grund = frost()
    elif typ == 'sonder': e, grund = sonder(sys.argv[4] if len(sys.argv) > 4 else '')
    elif typ == 'unwetter':   # 08.12.2026: Unwetter-Warnbild (fb/special-post.jpg) nachträglich als Bildbeitrag, Text aus fb/uw3.json
        try: u = json.load(open(os.path.join(FB, 'uw3.json'), encoding='utf-8'))
        except Exception: u = {}
        ok = os.path.exists(os.path.join(FB, 'special-post.jpg')) and u.get('text')
        e, grund = (dict(key='uw3hand', bild='special-post.jpg', text=u.get('text'), titel='Unwetter-Warnbild'), '') if ok else (None, 'Kein Unwetter-Warnbild vorhanden.')
    else: raise SystemExit('Unbekannte Art: %s' % typ)
    jetzt = dt.datetime.now(TZ)
    if not e:
        print(grund)
        key = 'frost' if typ == 'frost' else 'sonder-' + (sys.argv[4] if len(sys.argv) > 4 else '')   # für die Rückmeldung im WC (01.12.2026)
        json.dump(dict(datum=jetzt.date().isoformat(), erstellt=jetzt.isoformat(timespec='minutes'), abgelehnt=grund, key=key, art=art),
                  open(os.path.join(FB, 'hand.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        return
    if text: e['text'] = text   # Kingmans angepasster Text aus dem Control Center
    e.update(datum=jetzt.date().isoformat(), erstellt=jetzt.isoformat(timespec='minutes'), art=art)
    json.dump(e, open(os.path.join(FB, 'hand.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('Bereit:', e['titel'], art)


if __name__ == '__main__':
    main()
