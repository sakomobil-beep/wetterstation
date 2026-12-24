"""Stundenvorhersage je Odenwald-Ort für die Zeitreise in „Jetzt im Odenwald“ (02.12.2026, Kingman: „das kannst du so einbauen, ist cool“).

Für die 9 Orte der Karte (aus data/odenwald-live.json: orte + extra) die nächsten 26 Stunden aus der Modellmischung
(gleiche Modelle und Grundgewichte wie fb_post.gewicht für heute/morgen): Temperatur, Feuchte, Böen, Niederschlag,
Regenrisiko (Anteil der Modelle mit >= 0,1 mm) und ein Wetter-Schlüssel (regen/schauer/schnee/klar/wolkig/bedeckt).
Ergebnis -> data/odenwald-stunden.json. Läuft stündlich im Ablauf „DWD-Warnung (schnell)“ (nicht in den Postzeit-Schutzfenstern);
ist die Datei jünger als 50 Minuten, passiert nichts. Bei einem Fehler bleibt die alte Datei stehen.
"""
import datetime as dt, json, math, os, sys, urllib.request
from zoneinfo import ZoneInfo
import om_weg   # 24.12.2026: Open-Meteo zuerst über Cloudflare
LIVE_ABGLEICH_AN = False   # 18.12.2026, 21:42 Kingman: Live-Abgleich aus (Website-Stundenwerte wieder reine Modellmischung)

TZ = ZoneInfo('Europe/Berlin')
BASIS = os.path.join(os.path.dirname(__file__), '..', '..')
ZIEL = os.path.join(BASIS, 'data', 'odenwald-stunden.json')
GEW = {'icon_d2': 0.55, 'meteofrance_arome_france_hd': 0.05, 'ecmwf_ifs025': 0.10, 'icon_eu': 0.30}   # 19.12.2026 Kingman: mehr ICON-D2/ICON-EU (Rückrechnung 5.–19.12.: Nacht 1,05 -> 0,94 Grad, Tag 0,71 -> 0,67); vorher 40/30/15/15
VARS = 'temperature_2m,relative_humidity_2m,precipitation,cloud_cover,snowfall,wind_gusts_10m'


def main():
    jetzt = dt.datetime.now(TZ)
    try:
        alt = json.load(open(ZIEL, encoding='utf-8'))
        if '--immer' not in sys.argv and (jetzt - dt.datetime.fromisoformat(alt['erstellt'])).total_seconds() < 50 * 60:
            print('Stundenvorhersage ist noch frisch.'); return
    except Exception: pass
    L = json.load(open(os.path.join(BASIS, 'data', 'odenwald-live.json'), encoding='utf-8'))
    orte = [o for o in L['orte'] + (L.get('extra') or []) if 'Fränkisch-Crumbach' not in o['name']]
    u = ('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&elevation=%s&hourly=%s&models=%s&forecast_days=3&timezone=Europe%%2FBerlin'
         % (','.join(str(o['lat']) for o in orte), ','.join(str(o['lon']) for o in orte), ','.join(str(o['el']) for o in orte), VARS, ','.join(GEW)))
    try: J = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'wetter-badkoenig.de'}), timeout=60).read())
    except Exception as e:   # 20.12.2026: Open-Meteo-Ausfall → DWD-Daten (om_ersatz.py)
        import om_ersatz; print('Open-Meteo nicht erreichbar (%s) – DWD-Ausfallschutz.' % e); J = om_ersatz.laden(u); om_ersatz.push_einmal()
    if not isinstance(J, list): J = [J]
    st = jetzt.replace(minute=0, second=0, microsecond=0)
    zeiten = [(st + dt.timedelta(hours=i)).strftime('%Y-%m-%dT%H:00') for i in range(27)]
    out = {'erstellt': jetzt.isoformat(timespec='minutes'), 'zeiten': zeiten, 'orte': {}}
    for o, j in zip(orte, J):
        H = j['hourly']; pos = {t: k for k, t in enumerate(H['time'])}
        R = dict(t=[], rh=[], g=[], r=[], rp=[], wx=[])
        for z in zeiten:
            k = pos.get(z); sw = 0.0; a = dict(t=0.0, rh=0.0, g=0.0, r=0.0, cc=0.0); gw = nass = schnee = 0.0
            for m, w in GEW.items():
                g = lambda key: (H.get(key + '_' + m) or [None] * len(H['time']))[k] if k is not None else None
                if g('temperature_2m') is None: continue
                sw += w; a['t'] += w * g('temperature_2m'); a['rh'] += w * (g('relative_humidity_2m') or 0)
                p = g('precipitation') or 0; a['r'] += w * p; a['cc'] += w * (g('cloud_cover') if g('cloud_cover') is not None else 100)
                if g('wind_gusts_10m') is not None: gw += w; a['g'] += w * g('wind_gusts_10m')
                nass += w if p >= 0.1 else 0; schnee += w if (g('snowfall') or 0) > 0 else 0
            if not sw:
                for key in R: R[key].append(None)
                continue
            rp = round(100 * nass / sw); cc = a['cc'] / sw
            R['t'].append(round(a['t'] / sw, 1)); R['rh'].append(round(a['rh'] / sw)); R['g'].append(round(a['g'] / gw) if gw else None)
            R['r'].append(round(a['r'] / sw, 1) if rp >= 30 else 0.0); R['rp'].append(rp)
            R['wx'].append(('schnee' if schnee / sw >= 0.5 else 'regen') if rp >= 50 else 'schauer' if rp >= 30 else 'klar' if cc < 30 else 'wolkig' if cc < 70 else 'bedeckt')
        # 16.12.2026 Live-Abgleich (Kingman): weicht die Messung jetzt um mindestens 1 Grad von der Mischung ab, wird die Abweichung
        # in die nächsten Stunden mitgenommen (kälter, z. B. Kaltluftsee im Tal: hält bis 9 Uhr morgens, dann Abbau; wärmer: klingt nach ~4 h ab).
        try:
            if LIVE_ABGLEICH_AN and o.get('t') is not None and R['t'][0] is not None and (jetzt - dt.datetime.fromisoformat(o.get('zeit') or L['stand'])).total_seconds() <= 45 * 60:
                A = max(-6.0, min(4.0, float(o['t']) - R['t'][0]))
                if abs(A) >= 1.0:
                    def f(i):
                        if A > 0: return math.exp(-i / 4.0)
                        zt = st + dt.timedelta(hours=i); neun = (st + dt.timedelta(hours=1 if st.hour < 9 else 25)).replace(hour=9)
                        return math.exp(-max(0.0, (zt - neun).total_seconds() / 3600) / 3.0)   # Kaltluftsee hält bis 9 Uhr
                    R['t'] = [None if v is None else round(v + A * f(i), 1) for i, v in enumerate(R['t'])]
                    R['anker'] = round(A, 1)
                    print('Live-Abgleich %s: %+.1f Grad' % (o['name'], A))
        except Exception as e: print('Live-Abgleich %s übersprungen: %s' % (o['name'], e))
        out['orte'][o['name']] = R
    if sum(1 for R in out['orte'].values() if R['t'][0] is not None) < 5: raise SystemExit('Zu wenige Orte mit Werten – alte Datei bleibt.')
    json.dump(out, open(ZIEL, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('Stundenvorhersage für %d Orte geschrieben.' % len(out['orte']))


if __name__ == '__main__':
    main()
