"""Schritt 2 (08.12.2026, Kingman): Welche Rechnung ist genauer – Website (Browser) oder Server (Max)?
Für jeden abgeschlossenen Tag seit Start (09.12.2026) wird verglichen, was am Vorabend (ca. 19 Uhr) vorhergesagt wurde:
  Server  Bad König: fb/treffer.json [Tag]['abend']        – Website Bad König: data/vergleich-website.json [Tag]['bk']
  Server  Odenwald:  fb/treffer-odenwald.json [Tag]         – Website Odenwald:  data/vergleich-website.json [Tag]['kreis']
  gemessen Bad König: fb/treffer.json [Tag]['ist'] (Station) – gemessen Odenwald: data/odenwald-ist.json [Tag] (Stationen)
Abweichung je Wert (Höchst-/Tiefstwert in Grad, Regen ja/nein ab 0,3 l/m², Regenmenge, Böen) -> data/vergleich.json.
Nach 14 ausgewerteten Tagen einmal eine Push-Nachricht mit dem Ergebnis.
08.12.2026 (Kingman, „BITTE JA“): dritte Rechnung DWD MOSMIX – um 19:40 Uhr wird die MOSMIX-Vorhersage für morgen gemerkt
(data/vergleich-mosmix.json; Bad König/Tal = Michelstadt K2507, Höhen = Mittel aus Vielbrunn 10648 und Beerfelden K2667)."""
import datetime as dt, json, os, urllib.request
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Berlin')
B = os.path.join(os.path.dirname(__file__), '..', '..')
START = '2026-12-09'
MOS_TAL, MOS_HOCH = ['K2507'], ['10648', 'K2667']


def mos_tag(sid, tag):
    """MOSMIX_L einer Station für einen Kalendertag: tmax, tmin (°C), regen (l/m²), boe (km/h)."""
    import zipfile, io, re
    url = 'https://opendata.dwd.de/weather/local_forecasts/mos/MOSMIX_L/single_stations/%s/kml/MOSMIX_L_LATEST_%s.kmz' % (sid, sid)
    raw = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'wetter-badkoenig.de vergleich'}), timeout=40).read()
    z = zipfile.ZipFile(io.BytesIO(raw)); kml = z.read(z.namelist()[0]).decode('utf-8', 'replace')
    zeiten = re.findall(r'<dwd:TimeStep>([^<]+)</dwd:TimeStep>', kml)
    def el(name):
        m = re.search(r'elementName="%s">\s*<dwd:value>([^<]*)</dwd:value>' % name, kml)
        v = m.group(1).split() if m else []
        return [None if x == '-' else float(x) for x in v] + [None] * (len(zeiten) - len(v))
    T, R, F = el('TTT'), el('RR1c'), el('FX1')
    t_, r_, f_ = [], [], []
    for i, z_ in enumerate(zeiten):
        lok = dt.datetime.strptime(z_[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc).astimezone(TZ) - dt.timedelta(minutes=30)   # Mitte der Stunde
        if lok.date().isoformat() != tag: continue
        if T[i] is not None: t_.append(T[i] - 273.15)
        if R[i] is not None: r_.append(R[i])
        if F[i] is not None: f_.append(F[i] * 3.6)
    if len(t_) < 20: return None
    return dict(tmax=round(max(t_), 1), tmin=round(min(t_), 1), regen=round(sum(r_), 1) if r_ else None, boe=round(max(f_)) if f_ else None)


def mos_merken():
    """Merkt um 19:40 Uhr die MOSMIX-Vorhersage für morgen (wie Website und Max am Vorabend)."""
    morgen = (dt.datetime.now(TZ).date() + dt.timedelta(days=1)).isoformat()
    M = lade('data/vergleich-mosmix.json', {})
    try:
        t = mos_tag(MOS_TAL[0], morgen); hs = [x for x in (mos_tag(s_, morgen) for s_ in MOS_HOCH) if x]
        if t:
            mit = lambda k: round(sum(x[k] for x in hs if x.get(k) is not None) / max(1, len([x for x in hs if x.get(k) is not None])), 1) if hs else None
            M[morgen] = {'bk': t, 'kreis': {'tal_max': t['tmax'], 'tal_min': t['tmin'], 'hoch_max': mit('tmax'), 'hoch_min': mit('tmin'),
                                            'regen': t['regen'], 'boe': max([t.get('boe') or 0] + [x.get('boe') or 0 for x in hs]) or None}}
            json.dump(M, open(os.path.join(B, 'data/vergleich-mosmix.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            print('MOSMIX für', morgen, 'gemerkt:', M[morgen])
    except Exception as ex: print('MOSMIX nicht abrufbar:', ex)
    return M


def lade(p, leer):
    try: return json.load(open(os.path.join(B, p), encoding='utf-8'))
    except Exception: return leer


def fehler(v, i, paare):
    out = {}
    for kv, ki in paare:
        a, b = (v or {}).get(kv), (i or {}).get(ki)
        if a is None or b is None: continue
        out[kv] = round(abs(a - b), 1)
    rv, ri = (v or {}).get('regen'), (i or {}).get('regen')
    if rv is not None and ri is not None: out['regen_jn'] = 0 if (rv >= 0.3) == (ri >= 0.3) else 1
    return out


def main():
    heute = dt.datetime.now(TZ).date().isoformat()
    W, S, SO, IB, IO = lade('data/vergleich-website.json', {}), lade('fb/treffer.json', {}), lade('fb/treffer-odenwald.json', {}), None, lade('data/odenwald-ist.json', {})
    E = lade('data/vergleich.json', {'tage': {}})
    MO = mos_merken()
    BK = [('tmax', 'tmax'), ('tmin', 'tmin'), ('regen', 'regen'), ('boe', 'boe')]
    KR = [('tal_max', 'tal_max'), ('tal_min', 'tal_min'), ('hoch_max', 'hoch_max'), ('hoch_min', 'hoch_min'), ('regen', 'regen'), ('boe', 'boe')]
    for tag in sorted(W):
        if tag < START or tag >= heute: continue
        w = W[tag]; ist_bk = (S.get(tag) or {}).get('ist'); ist_o = IO.get(tag)
        e = E['tage'].get(tag, {})
        if ist_bk:
            e['bk'] = {'website': fehler(w.get('bk'), ist_bk, BK), 'server': fehler((S.get(tag) or {}).get('abend'), ist_bk, BK)}
            if (MO.get(tag) or {}).get('bk'): e['bk']['mosmix'] = fehler(MO[tag]['bk'], ist_bk, BK)
        if ist_o and ist_o.get('fertig', True):
            e['kreis'] = {'website': fehler(w.get('kreis'), ist_o, KR), 'server': fehler(SO.get(tag), ist_o, KR)}
            if (MO.get(tag) or {}).get('kreis'): e['kreis']['mosmix'] = fehler(MO[tag]['kreis'], ist_o, KR)
        if e: E['tage'][tag] = e
    # Mittelwerte
    Z = {}
    for tag, e in E['tage'].items():
        for teil in ('bk', 'kreis'):
            for wer in ('website', 'server', 'mosmix'):
                for k, v in ((e.get(teil) or {}).get(wer) or {}).items():
                    z = Z.setdefault(teil, {}).setdefault(k, {}).setdefault(wer, [0, 0]); z[0] += v; z[1] += 1
    E['mittel'] = {t: {k: {w: round(s / n, 2) for w, (s, n) in x.items() if n} for k, x in d.items()} for t, d in Z.items()}
    E['tage_n'] = len([t for t, e in E['tage'].items() if e.get('bk') or e.get('kreis')])
    E['stand'] = dt.datetime.now(TZ).isoformat(timespec='minutes')
    if E['tage_n'] >= 14 and not E.get('gemeldet'):
        zeilen = []
        for t, d in E['mittel'].items():
            for k, x in d.items():
                if 'website' in x and 'server' in x:
                    best = min((v, n) for n, v in (('Website', x['website']), ('Server', x['server']), ('MOSMIX', x.get('mosmix', 99))))
                    zeilen.append('%s %s: Website %s · Server %s%s%s' % ('Bad König' if t == 'bk' else 'Odenwald', k, x['website'], x['server'],
                                  (' · MOSMIX %s' % x['mosmix']) if 'mosmix' in x else '', ' ✔ ' + best[1]))
        txt = 'Nach %d Tagen – mittlere Abweichung (kleiner = genauer):\n' % E['tage_n'] + '\n'.join(zeilen)
        print(txt)
        topic = os.environ.get('NTFY_TOPIC')
        if topic:
            try:
                urllib.request.urlopen(urllib.request.Request('https://ntfy.sh/' + topic, data=txt.encode('utf-8'), headers={'Title': 'Vergleich Website vs. Max: Ergebnis', 'Tags': 'bar_chart'}), timeout=15)
                E['gemeldet'] = E['stand']
            except Exception as ex: print('Push nicht möglich:', ex)
    json.dump(E, open(os.path.join(B, 'data/vergleich.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('Vergleich: %d Tage ausgewertet' % E['tage_n'], json.dumps(E['mittel'], ensure_ascii=False))


if __name__ == '__main__':
    main()
