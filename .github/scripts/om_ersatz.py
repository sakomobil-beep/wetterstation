#!/usr/bin/env python3
"""20.12.2026 (Kingman): Ausfallschutz für Open-Meteo.

Antwortet Open-Meteo nicht (z. B. „Daily API request limit exceeded“ – das Kontingent teilen sich alle
GitHub-Läufe auf denselben Adressen) und ist die gespeicherte Reserve älter als 30 Minuten, holt sich Max
die Vorhersage vom Deutschen Wetterdienst (MOSMIX/Beobachtungen über Bright Sky, kostenlos, ohne Schlüssel)
und baut daraus eine Antwort im Open-Meteo-Format. So laufen alle Berechnungen unverändert weiter.

Einschränkung: DWD liefert ein Modell – bei Anfragen mit mehreren Modellen bekommen alle Modelle dieselben Werte.
"""
import json, math, datetime as dt, urllib.request, urllib.parse

TZ_NAME = 'Europe/Berlin'
GENUTZT = []   # Adressen, für die in diesem Lauf DWD eingesprungen ist


def _code(x):
    """WMO-Wettercode (wie Open-Meteo) aus Bright-Sky-Zustand, Niederschlag und Bewölkung."""
    c, p, cc = x.get('condition') or 'dry', x.get('precipitation') or 0.0, x.get('cloud_cover')
    ic = x.get('icon') or ''
    if c == 'thunderstorm': return 95
    if c == 'hail': return 96
    if c == 'snow': return 71 if p < 1 else (73 if p < 3 else 75)
    if c == 'sleet': return 66 if p < 1 else 67
    if c == 'rain' or p >= 0.1:
        if p < 0.3: return 51
        if p < 2.5: return 61
        return 63 if p < 6 else 65
    if c == 'fog' or ic == 'fog': return 45
    if cc is None: cc = {'clear-day': 5, 'clear-night': 5, 'partly-cloudy-day': 50, 'partly-cloudy-night': 50}.get(ic, 90)
    return 0 if cc < 20 else 1 if cc < 50 else 2 if cc < 85 else 3


def _rf(t, td):
    if t is None or td is None: return None
    a, b = 17.62, 243.12
    return round(max(1, min(100, 100 * math.exp(a * td / (b + td) - a * t / (b + t)))))


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'wetter-badkoenig.de ausfallschutz'}), timeout=40) as r:
        return json.loads(r.read().decode())


def laden(url):
    """Open-Meteo-Adresse → gleich aufgebaute Antwort aus DWD-Daten (Bright Sky). Wirft bei Fehlern."""
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    if ',' in q['latitude'][0]:   # mehrere Orte → Liste wie bei Open-Meteo
        las, los = q['latitude'][0].split(','), q['longitude'][0].split(',')
        els = q['elevation'][0].split(',') if 'elevation' in q else [None] * len(las)
        aus = []
        for a_, o_, e_ in zip(las, los, els):
            q1 = dict((k, v[0]) for k, v in q.items()); q1['latitude'], q1['longitude'] = a_, o_
            if e_ is None: q1.pop('elevation', None)
            else: q1['elevation'] = e_
            aus.append(laden('https://api.open-meteo.com/v1/forecast?' + urllib.parse.urlencode(q1, safe=',')))
        return aus
    la, lo = float(q['latitude'][0]), float(q['longitude'][0])
    el = float(q['elevation'][0]) if 'elevation' in q else None
    modelle = [m for m in (q.get('models', [''])[0]).split(',') if m]
    hv = [v for v in (q.get('hourly', [''])[0]).split(',') if v]
    dv = [v for v in (q.get('daily', [''])[0]).split(',') if v]
    vor = int(q.get('past_days', ['0'])[0]); nach = int(q.get('forecast_days', ['7'])[0])
    heute = dt.datetime.now(dt.timezone(dt.timedelta(hours=1))).date()
    try:
        from zoneinfo import ZoneInfo; heute = dt.datetime.now(ZoneInfo(TZ_NAME)).date()
    except Exception: pass
    von, bis = heute - dt.timedelta(days=vor), heute + dt.timedelta(days=nach)
    B = _get('https://api.brightsky.dev/weather?lat=%s&lon=%s&date=%s&last_date=%s&tz=%s'
             % (la, lo, von.isoformat(), bis.isoformat(), urllib.parse.quote(TZ_NAME)))
    hoehe = {s['id']: s.get('height') for s in B.get('sources') or []}
    roh = {}
    for x in B.get('weather') or []:
        roh[x['timestamp'][:16]] = x
    # durchgehende Stundenachse wie bei Open-Meteo, Lücken mit dem letzten Wert füllen
    zeiten, h = [], {v: [] for v in hv}
    t0 = dt.datetime.combine(von, dt.time(0)); letzt = None
    for i in range((bis - von).days * 24):
        ts = (t0 + dt.timedelta(hours=i)).strftime('%Y-%m-%dT%H:%M'); zeiten.append(ts)
        x = roh.get(ts) or letzt or {}
        if roh.get(ts): letzt = roh[ts]
        korr = 0.0
        if el is not None and hoehe.get(x.get('source_id')) is not None:
            korr = -0.0065 * (el - hoehe[x['source_id']])   # Höhenkorrektur auf den gefragten Ort
        t = None if x.get('temperature') is None else round(x['temperature'] + korr, 1)
        td = None if x.get('dew_point') is None else round(x['dew_point'] + korr, 1)
        p = x.get('precipitation') or 0.0
        pp = x.get('precipitation_probability')
        if pp is None: pp = 100 if p >= 0.1 else 0
        schnee = round(p * 0.7, 2) if x.get('condition') in ('snow', 'sleet') else 0.0
        werte = {'temperature_2m': t, 'weather_code': _code(x), 'precipitation_probability': pp,
                 'cloud_cover': x.get('cloud_cover') if x.get('cloud_cover') is not None else (90 if _code(x) >= 3 else 30),
                 'wind_speed_10m': x.get('wind_speed') or 0.0, 'wind_gusts_10m': x.get('wind_gust_speed') or (x.get('wind_speed') or 0.0),
                 'precipitation': p, 'relative_humidity_2m': x.get('relative_humidity') or _rf(t, td), 'dew_point_2m': td,
                 'shortwave_radiation': round((x.get('solar') or 0.0) * 1000), 'snowfall': schnee, 'rain': 0.0 if schnee else p,
                 'showers': 0.0, 'visibility': x.get('visibility'), 'pressure_msl': x.get('pressure_msl'),
                 'sunshine_duration': (x.get('sunshine') or 0) * 60}
        for v in hv: h[v].append(werte.get(v))
    # Tageswerte aus den Stunden
    tage = sorted({z[:10] for z in zeiten})
    hall = {}
    for ts in zeiten:
        x = roh.get(ts)
        if x: hall.setdefault(ts[:10], []).append(x)
    d = {v: [] for v in dv}
    ti = {z: k for k, z in enumerate(zeiten)}
    for tag in tage:
        idx = [ti[z] for z in zeiten if z.startswith(tag)]
        T = [h['temperature_2m'][k] for k in idx] if 'temperature_2m' in h else None
        if T is None:   # Temperatur trotzdem bestimmen
            T = [roh[z]['temperature'] for z in zeiten if z.startswith(tag) and roh.get(z) and roh[z].get('temperature') is not None]
        T = [t for t in T if t is not None]
        xs = hall.get(tag, [])
        P = [x.get('precipitation') or 0.0 for x in xs]
        codes = [_code(x) for x in xs if 7 <= int(x['timestamp'][11:13]) <= 20] or [_code(x) for x in xs]
        wert = {'temperature_2m_max': max(T) if T else None, 'temperature_2m_min': min(T) if T else None,
                'precipitation_sum': round(sum(P), 1),
                'precipitation_probability_max': max([x.get('precipitation_probability') or (100 if (x.get('precipitation') or 0) >= 0.1 else 0) for x in xs] or [0]),
                'wind_gusts_10m_max': max([x.get('wind_gust_speed') or x.get('wind_speed') or 0 for x in xs] or [0]),
                'sunshine_duration': sum((x.get('sunshine') or 0) * 60 for x in xs),
                'snowfall_sum': round(sum((x.get('precipitation') or 0) * 0.7 for x in xs if x.get('condition') in ('snow', 'sleet')), 1),
                'weather_code': max(codes, key=lambda c: (c >= 51, c)) if codes else 3,
                'rain_sum': round(sum(P), 1)}
        for v in dv: d[v].append(wert.get(v))
    aus = {'latitude': la, 'longitude': lo, 'timezone': TZ_NAME, 'quelle': 'DWD (Bright Sky) – Ausfallschutz'}

    def mit_modellen(werte, zeit):
        o = {'time': zeit}
        for v, w in werte.items():
            if len(modelle) > 1:
                for m in modelle: o['%s_%s' % (v, m)] = list(w)
            else: o[v] = w
        return o
    if hv: aus['hourly'] = mit_modellen(h, zeiten)
    if dv: aus['daily'] = mit_modellen(d, tage)
    GENUTZT.append(url)
    return aus


def push_einmal(text_zusatz=''):
    """Einmal je Lauf Bescheid geben, dass DWD eingesprungen ist."""
    import os
    if len(GENUTZT) != 1: return
    top = os.environ.get('NTFY_TOPIC')
    if not top: return
    try:
        urllib.request.urlopen(urllib.request.Request('https://ntfy.sh/' + top,
            data=('Open-Meteo antwortet nicht – Max rechnet mit DWD-Daten (Ausfallschutz). ' + text_zusatz).encode(),
            headers={'Title': 'Wetterdaten vom DWD', 'Tags': 'satellite'}), timeout=20)
    except Exception: pass


if __name__ == '__main__':
    import sys
    u = sys.argv[1] if len(sys.argv) > 1 else ('https://api.open-meteo.com/v1/forecast?latitude=49.743&longitude=9.006&elevation=185&models=icon_d2,icon_eu'
        '&daily=temperature_2m_max,temperature_2m_min,weather_code,precipitation_sum,sunshine_duration&hourly=temperature_2m,precipitation,weather_code&forecast_days=3&timezone=Europe%2FBerlin')
    a = laden(u)
    print(json.dumps({k: (v if k not in ('hourly',) else {kk: vv[:30] for kk, vv in v.items()}) for k, v in a.items()}, ensure_ascii=False)[:2500])
