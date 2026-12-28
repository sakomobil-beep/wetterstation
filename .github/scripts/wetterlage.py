#!/usr/bin/env python3
"""Wetterlage für Max (22.11.2026, Kingman: Ideen 1 + 2 + vorsichtige Namen).
1) Luftdruck über Europa (Open-Meteo, ein Abruf, ca. 90 Punkte) -> wo liegen Hoch und Tief?
2) Wetterlage-Text des DWD für Deutschland (opendata.dwd.de, VHDL54_DWOG) -> Strömung und Luftmasse, in Max' eigenen Worten.
3) Namen von Hoch/Tief nur, wenn der DWD-Text sie selbst nennt UND sie in der Namensliste der FU Berlin stehen.
Alles mit Zeitlimit; bei jedem Fehler kommt einfach kein Wetterlage-Satz."""
import json, re, urllib.request
import om_weg   # 24.12.2026: Open-Meteo zuerst über Cloudflare

def _hole(url, t=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'wetter-badkoenig.de'}), timeout=t) as r: return r.read()


def gebiet(la, lo):
    """Grobe Region mit Präposition („über der Nordsee“)."""
    if la >= 62 and lo < 5: return 'über dem Nordmeer'
    if la >= 57 and 5 <= lo < 30: return 'über Skandinavien'
    if la >= 55 and lo >= 30: return 'über Russland'
    if 50 <= la < 62 and lo < -12: return 'über dem Atlantik'
    if 50 <= la < 60 and -12 <= lo < -1: return 'über den Britischen Inseln'
    if 52 <= la < 58 and -1 <= lo < 9: return 'über der Nordsee'
    if 53 <= la < 58 and 9 <= lo < 30: return 'über der Ostsee'
    if 47 <= la < 53 and 5 <= lo < 16: return 'über Deutschland'
    if 45 <= la < 50 and -5 <= lo < 5: return 'über Frankreich'
    if 43 <= la < 50 and lo < -5: return 'über der Biskaya' if lo > -12 else 'über dem Atlantik'
    if 45 <= la < 55 and 16 <= lo < 30: return 'über Osteuropa'
    if 45 <= la < 55 and lo >= 30: return 'über der Ukraine und Russland'
    if 45 <= la < 47 and 5 <= lo < 16: return 'über den Alpen'
    if la < 45 and lo < -15: return 'bei den Azoren'
    if la < 45 and lo < 0: return 'über Spanien und Portugal'
    if la < 45 and lo < 20: return 'über dem Mittelmeer'
    if la < 45: return 'über dem Balkan'
    return 'über Europa'


def druck_zentren():
    """Tiefstes und höchstes Druckzentrum über Europa (aktuell, Meereshöhe)."""
    la, lo = [], []
    for y in range(36, 69, 6):   # 6 x 8 = 48 Punkte (Open-Meteo zählt jeden Punkt als Abruf)
        for x in range(-30, 41, 10): la.append(y); lo.append(x)
    d = json.loads(_hole('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&current=pressure_msl' % (','.join(map(str, la)), ','.join(map(str, lo)))))
    P = sorted((x['current']['pressure_msl'], x['latitude'], x['longitude']) for x in d if x.get('current', {}).get('pressure_msl'))
    return P[0], P[-1]


def dwd_text():
    t = _hole('https://opendata.dwd.de/weather/text_forecasts/html/VHDL54_DWOG_LATEST_html').decode('latin1')
    t = re.sub(r'<[^>]+>', ' ', t); t = re.sub(r'\s+', ' ', t).strip()
    t = re.sub(r'^.*?Letzte Aktualisierung: [\d.]+, [\d.]+ Uhr\s*', '', t)
    return re.split(r'\s[A-ZÄÖÜ/ ]{5,}:', t)[0].strip()   # nur der Wetterlage-Absatz vor „FROST/GLÄTTE:“ usw.


def fu_namen():
    n = set()
    for k in ('hoch', 'tief'):
        t = _hole('https://page.met.fu-berlin.de/wetterpate/static/%s_aktuell.html' % k).decode('utf-8', 'ignore')
        n |= {(k, x) for x in re.findall(r'<td>\s*([A-ZÄÖÜ][a-zäöüß]+)\s*</td>', t)}
    return n


RICHTUNG = [('nordwestlich', 'aus Nordwest'), ('südwestlich', 'aus Südwest'), ('nordöstlich', 'aus Nordost'), ('südöstlich', 'aus Südost'),
            ('nördlich', 'aus Norden'), ('südlich', 'aus Süden'), ('westlich', 'aus Westen'), ('östlich', 'aus Osten')]
LUFT = [('Polarluft', 'kalte Polarluft'), ('Arktikluft', 'sehr kalte Luft aus der Arktis'), ('Kaltluft', 'kalte Luft'), ('Meeresluft', 'feuchte Meeresluft'),
        ('Mittelmeer', 'milde Luft vom Mittelmeer'), ('subtropisch', 'sehr milde Luft aus dem Süden'), ('Warmluft', 'mildere Luft'), ('Festlandsluft', 'trockene Festlandsluft')]


def druck_trend():
    """28.11.2026: Luftdruck-Änderung in Bad König über die nächsten 36 Stunden (hPa) oder None."""
    try:
        d = json.loads(_hole('https://api.open-meteo.com/v1/forecast?latitude=49.74&longitude=9.01&hourly=pressure_msl&forecast_days=3&timezone=Europe%2FBerlin'))
        p = [x for x in d['hourly']['pressure_msl'] if x is not None]; return round(p[min(len(p) - 1, 36 + 12)] - p[12], 1) if len(p) > 13 else None
    except Exception as e: print('Wetterlage: Drucktrend nicht abrufbar:', e); return None


def zusatz(txt, hoch_dom, tief_dom, tag, rnd):
    """28.11.2026: Was folgt daraus, Fronten, wie geht es weiter (nur aus Daten, keine Nebel/Frost-Aussagen – die kommen aus der Einstufung)."""
    import random
    rnd = rnd or random; S = []
    st = (tag or {}).get('_stufe'); son = (tag or {}).get('sonne', 0) or 0
    if hoch_dom and st == 'trocken':
        S.append(rnd.choice(['Das bedeutet ruhiges, trockenes Wetter' + (' mit viel Sonne.' if son >= 5 else '.'),
                             'Unter dem Hoch bleibt es bei uns trocken' + (' und oft sonnig.' if son >= 5 else '.')]))
    elif tief_dom and st in ('regen', 'schauer', 'schnee', 'gewitter'):
        S.append(rnd.choice(['Das Tief schiebt uns dichte Wolken und Niederschlag heran.', 'Deshalb wird es bei uns wolkig und zeitweise nass.']))
    m = re.search(r'(Kaltfront|Warmfront|Okklusion)[^.]{0,120}?(heute|morgen)?[^.]{0,40}?(Vormittag|Mittag|Nachmittag|Abend|Nacht|tagsüber)', txt)
    if m:
        art = m.group(1); zeit = {'Vormittag': 'am Vormittag', 'Mittag': 'um die Mittagszeit', 'Nachmittag': 'am Nachmittag', 'Abend': 'am Abend', 'Nacht': 'in der Nacht', 'tagsüber': 'im Laufe des Tages'}[m.group(3)]
        S.append({'Kaltfront': 'Eine Kaltfront zieht %s durch – danach wird es frischer.' % zeit,
                  'Warmfront': 'Eine Warmfront erreicht uns %s – danach wird es milder.' % zeit,
                  'Okklusion': 'Ein Wolkenband zieht %s über uns hinweg.' % zeit}[art])
    if not m:
        a = re.search(r'(?:Im Laufe des |Am |In der Nacht zum )(Montags?|Dienstags?|Mittwochs?|Donnerstags?|Freitags?|Samstags?|Sonntags?)[^.]{0,60}?von (Westen|Südwesten|Nordwesten|Norden|Süden|Osten) (?:ein|eine) (Tiefausläufer|Kaltfront|Warmfront)', txt)
        if a:
            import datetime as _dt
            tg = a.group(1).rstrip('s'); heute = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag'][_dt.date.today().weekday()]
            wann = 'Im Laufe des Tages' if tg == heute else 'Am %s' % tg
            S.append(wann + ' erreicht uns dann von %s %s – damit stellt sich das Wetter um.' % (a.group(2), {'Tiefausläufer': 'ein Tiefausläufer', 'Kaltfront': 'eine Kaltfront', 'Warmfront': 'eine Warmfront'}[a.group(3)]))
    tr = druck_trend()
    if tr is not None and tr >= 5: S.append(rnd.choice(['Der Luftdruck steigt bis übermorgen deutlich – das Wetter beruhigt sich.', 'Und es geht aufwärts: Der Luftdruck steigt, es wird ruhiger.']))
    elif tr is not None and tr <= -5: S.append(rnd.choice(['Der Luftdruck fällt bis übermorgen deutlich – ein Wetterwechsel kündigt sich an.', 'Der Luftdruck sinkt spürbar, das Wetter wird unbeständiger.']))
    return ' '.join(S[:2])


def wetterlage_satz(rnd=None, tag=None):
    """Ein bis zwei Sätze zur Wetterlage oder '' (nie ein Fehler)."""
    teile = []
    try: tief, hoch = druck_zentren()
    except Exception as e: print('Wetterlage: Druckkarte nicht abrufbar:', e); tief = hoch = None
    try: txt = dwd_text()
    except Exception as e: print('Wetterlage: DWD-Text nicht abrufbar:', e); txt = ''
    print('Wetterlage DWD:', txt[:300])
    # Namen nur, wenn der DWD-Text sie nennt und die FU-Liste sie kennt
    name = {}
    try:
        gen = set(re.findall(r'\b(Hoch|Tief)\s+([A-ZÄÖÜ][a-zäöüß]{2,})', txt))
        if gen:
            fu = fu_namen()
            for art, n in gen:
                if (art.lower(), n) in fu: name[art] = n
    except Exception as e: print('Wetterlage: Namen nicht prüfbar:', e)
    h_ok = hoch and hoch[0] >= 1025; t_ok = tief and tief[0] <= 1005
    H = ('Hoch %s' % name['Hoch']) if 'Hoch' in name else 'einem Hoch'
    T = ('Tief %s' % name['Tief']) if 'Tief' in name else 'einem Tief'
    H1 = H if 'Hoch' in name else 'ein Hoch'; T1 = T if 'Tief' in name else 'ein Tief'
    if h_ok and t_ok and gebiet(*hoch[1:]) != gebiet(*tief[1:]):
        teile.append('Zwischen %s %s und %s %s' % (H, gebiet(*hoch[1:]), T, gebiet(*tief[1:])))
    elif h_ok: teile.append('%s %s bestimmt das Wetter' % (H1[0].upper() + H1[1:], gebiet(*hoch[1:])))
    elif t_ok: teile.append('%s %s bestimmt das Wetter' % (T1[0].upper() + T1[1:], gebiet(*tief[1:])))
    r = next((b for a, b in RICHTUNG if re.search(a + r'\w* Strömung', txt)), None)
    l = next((b for a, b in LUFT if a in txt), None)
    if teile and teile[0].startswith('Zwischen'):
        s = teile[0] + (' kommt mit einer Strömung %s %s zu uns.' % (r, l) if r and l else ' strömt %s zu uns.' % l if l else ' liegt Deutschland.' if not r else ' weht der Wind %s zu uns.' % r)
    elif teile:
        s = teile[0] + ('. Mit einer Strömung %s kommt %s zu uns.' % (r, l) if r and l else '.')
    elif r and l: s = 'Mit einer Strömung %s kommt %s zu uns.' % (r, l)
    else:   # 28.11.2026: Rückfall nur aus dem DWD-Text
        m = re.search(r'(Hoch|Tief)s?\s+mit (?:seinem |dem )?Schwerpunkt über (?:dem |der |den )?(nahen |südlichen |nördlichen |westlichen |östlichen )?([A-ZÄÖÜ][\w-]+)', txt)
        if not m: return ''
        s = '%s über %s bestimmt das Wetter.' % ('Ein kräftiges Hoch' if m.group(1) == 'Hoch' else 'Ein Tief', m.group(3))
        v = re.search(r'von (Norden|Nordosten|Osten|Südosten|Süden|Südwesten|Westen|Nordwesten) (kalte|kältere|milde|mildere|feuchte|trockene|warme)', txt)
        if v: s += ' Es schickt uns %s Luft aus %s.' % (v.group(2), v.group(1).replace('Osten', 'Osten'))
    if re.search(r'Hochdruckeinfluss|Hochdruckgebiet', txt) and 'Hoch' not in s: s += ' Bei uns sorgt Hochdruck für ruhiges Wetter.'
    elif re.search(r'Tiefausläufer|Tiefdruck|Front', txt) and 'Tief' not in s and not re.search(r'streif', txt): s += ' Dazu ziehen Tiefausläufer durch.'
    hd = bool(h_ok and (not t_ok or 'Hochdruck' in txt)) or (not h_ok and not t_ok and 'kräftiges Hoch' in s)
    z = zusatz(txt, hd, bool(t_ok and not h_ok), tag, rnd)   # 28.11.2026
    if z and ('Tiefausläufer' in z or 'front' in z) and s.endswith(' Dazu ziehen Tiefausläufer durch.'): s = s[:-len(' Dazu ziehen Tiefausläufer durch.')]
    return 'Zur Wetterlage: ' + s + (' ' + z if z else '')


if __name__ == '__main__': print(wetterlage_satz())
