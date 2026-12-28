"""Gemeinden des Odenwaldkreises und amtliche DWD-Warnungen für den ganzen Kreis (über Bright Sky).
Wird von fb_post.py (Beiträge/Max) und sonder.py (Sondermeldungen) genutzt; die Website fragt dieselben Orte ab."""
import json, urllib.request

GEMEINDEN = [   # (Name, Breite, Länge) – Ortsmitte bzw. Hauptort
    ('Bad König', 49.741, 9.008), ('Breuberg', 49.823, 9.046), ('Brensbach', 49.773, 8.884),
    ('Brombachtal', 49.733, 8.945), ('Erbach', 49.657, 8.994), ('Fränkisch-Crumbach', 49.746, 8.858),
    ('Höchst', 49.799, 8.995), ('Lützelbach', 49.786, 9.075), ('Michelstadt', 49.678, 9.004),
    ('Mossautal', 49.660, 8.930), ('Oberzent', 49.567, 8.976), ('Reichelsheim', 49.713, 8.838)]


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'wetter-badkoenig.de'}), timeout=30) as r:
        return json.loads(r.read().decode())


def warnungen(get=None):
    """Alle aktuellen DWD-Warnungen im Kreis, doppelte zusammengefasst. Jede Warnung bekommt 'orte' (Gemeinden)
    und 'gebiet' (Text: „ganzer Kreis“ oder die Gemeinden). Wirft nur, wenn keine einzige Abfrage klappt."""
    get = get or _get
    alle, ok = {}, 0
    for name, la, lo in GEMEINDEN:
        try:
            j = get('https://api.brightsky.dev/alerts?lat=%s&lon=%s&tz=Europe/Berlin' % (la, lo)); ok += 1
        except Exception as e:
            print('Warnungen %s nicht abrufbar: %s' % (name, e)); continue
        for a in j.get('alerts') or []:
            k = (a.get('event_de'), a.get('headline_de'), a.get('severity'), a.get('onset'), a.get('expires'))
            if k not in alle: alle[k] = dict(a, orte=[])
            if name not in alle[k]['orte']: alle[k]['orte'].append(name)
    if not ok:   # 14.12.2026: Bright Sky ausgefallen → direkt beim DWD
        try:
            for a in dwd_direkt():
                k = (a.get('event_de'), a.get('headline_de'), a.get('severity'), a.get('onset'), a.get('expires'))
                alle[k] = dict(a, orte=[g[0] for g in GEMEINDEN])
            ok = 1; print('Warnungen direkt vom DWD (Bright Sky nicht erreichbar).')
        except Exception as e:
            print('DWD direkt nicht abrufbar:', e)
    if not ok: raise RuntimeError('keine Warnabfrage erfolgreich')
    for a in alle.values():
        a['gebiet'] = 'ganzer Odenwaldkreis' if len(a['orte']) >= len(GEMEINDEN) - 1 else ', '.join(a['orte'])
    return list(alle.values())


# 14.12.2026: Ersatzquelle, wenn Bright Sky ausfällt – Warnungen direkt vom DWD (warnapp-JSON, Kreis-Warnzelle Odenwaldkreis)
DWD_JSON = 'https://www.dwd.de/DWD/warnungen/warnapp/json/warnings.json'
KREIS_ZELLE = '106437000'
_STUFE = {2: 'minor', 3: 'moderate', 4: 'severe', 5: 'extreme', 10: 'moderate', 11: 'severe'}   # 1 = Vorabinformation → weggelassen


def dwd_direkt():
    """Aktuelle DWD-Warnungen für den Odenwaldkreis im Bright-Sky-Format (event_de, headline_de, description_de,
    instruction_de, severity, onset, expires)."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    tz = ZoneInfo('Europe/Berlin')
    with urllib.request.urlopen(urllib.request.Request(DWD_JSON, headers={'User-Agent': 'wetter-badkoenig.de'}), timeout=30) as r:
        t = r.read().decode('utf-8')
    j = json.loads(t[t.index('(') + 1:t.rindex(')')])
    aus = []
    for w in (j.get('warnings') or {}).get(KREIS_ZELLE, []):
        sev = _STUFE.get(w.get('level'))
        if not sev: continue
        iso = lambda ms: dt.datetime.fromtimestamp(ms / 1000, tz).isoformat() if ms else None
        aus.append(dict(event_de=w.get('event'), headline_de=w.get('headline'), description_de=w.get('description'),
                        instruction_de=w.get('instruction') or '', severity=sev, onset=iso(w.get('start')), expires=iso(w.get('end')),
                        quelle='dwd-direkt'))
    return aus
