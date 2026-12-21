"""Sternenhimmel-Ampel (18.12.2026, Kingman): Planeten und nächste Himmelsereignisse für Bad König -> data/himmel.json.
Wolken und Mond rechnet die Startseite selbst (Wolken aus data/odenwald-stunden.json, Mond wie im Kasten „Sonne und Mond“)."""
import datetime as dt, json, os
from zoneinfo import ZoneInfo
import ephem

TZ = ZoneInfo('Europe/Berlin'); UTC = dt.timezone.utc
ZIEL = os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'himmel.json')
heute = dt.datetime.now(TZ).date()
RICHT = ['Norden', 'Nordosten', 'Osten', 'Südosten', 'Süden', 'Südwesten', 'Westen', 'Nordwesten']


def beob(t):
    o = ephem.Observer(); o.lat, o.lon, o.elevation = '49.743', '9.006', 185
    o.date = ephem.Date(t.astimezone(UTC).replace(tzinfo=None)); return o


def lokal(d): return ephem.Date(d).datetime().replace(tzinfo=UTC).astimezone(TZ)


planeten = []
for name, k in (('Venus', ephem.Venus), ('Mars', ephem.Mars), ('Jupiter', ephem.Jupiter), ('Saturn', ephem.Saturn)):
    best = None
    for h in (18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30):   # 18 Uhr bis 6 Uhr früh
        t = dt.datetime.combine(heute, dt.time(0), TZ) + dt.timedelta(hours=h)
        sonne = ephem.Sun(); o = beob(t); sonne.compute(o)
        if float(sonne.alt) > -0.21: continue   # nur bei Dunkelheit (Sonne unter −12°)
        p = k(); p.compute(o)
        alt = float(p.alt) * 57.2958
        if alt >= 12 and (best is None or (h < 24 and best[0] >= 24)): best = (h, alt, float(p.az) * 57.2958, p.mag)
    if best and best[3] <= 1.5:
        h, alt, az, mag = best
        planeten.append(dict(name=name, ab='%02d Uhr' % (h % 24), richtung=RICHT[int((az + 22.5) // 45) % 8], hell=round(mag, 1),
                             abends=h < 24))

# Sternschnuppen-Ströme (Maximum) und Mondphasen
STROEME = [((1, 3), 'Quadrantiden-Sternschnuppen', 'bis 80 pro Stunde, Nacht 3./4.'), ((4, 22), 'Lyriden-Sternschnuppen', 'Nacht 22./23.'),
           ((5, 6), 'Eta-Aquariiden', 'vor Sonnenaufgang'), ((8, 12), 'Perseiden-Sternschnuppen', 'bis 100 pro Stunde, Nacht 12./13.'),
           ((10, 21), 'Orioniden-Sternschnuppen', 'nach Mitternacht'), ((11, 17), 'Leoniden-Sternschnuppen', 'Nacht 17./18.'),
           ((12, 14), 'Geminiden-Sternschnuppen', 'bis 120 pro Stunde, Nacht 13./14.')]
ev = []
for (m, d), n, z in STROEME:
    for j in (heute.year, heute.year + 1):
        t = dt.date(j, m, d)
        if t >= heute: ev.append((t, '✨', n, z)); break
nm = lokal(ephem.next_new_moon(ephem.Date(heute))).date(); vm = lokal(ephem.next_full_moon(ephem.Date(heute))).date()
ev.append((nm, '🌑', 'Neumond', 'dunkelste Nächte, beste Sicht auf Sterne'))
ev.append((vm, '🌕', 'Vollmond', 'sehr hell, wenig Sterne'))
ev.sort()
aus = dict(stand=dt.datetime.now(TZ).isoformat(timespec='minutes'), datum=heute.isoformat(), planeten=planeten,
           ereignisse=[dict(datum=t.isoformat(), ic=i, name=n, info=z) for t, i, n, z in ev[:3]])
alt = None
try: alt = json.load(open(ZIEL, encoding='utf-8'))
except Exception: pass
if not alt or {k: v for k, v in alt.items() if k != 'stand'} != {k: v for k, v in aus.items() if k != 'stand'}:
    json.dump(aus, open(ZIEL, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
print('Himmel', json.dumps(aus, ensure_ascii=False))
