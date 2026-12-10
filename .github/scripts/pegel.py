#!/usr/bin/env python3
"""10.12.2026 (Kingman): Mümling-Pegel Michelstadt und Hainstadt (HLNUG, Lizenz CC BY 4.0) → data/pegel.json.
Läuft im 10-Minuten-Ablauf (widget.yml), ruft aber höchstens alle 15 Minuten ab. Quelle: hlnug.de/static/pegel/wiskiweb3.
10.12.2026 (Kingman, Ausbau): HLNUG-Vorhersage (vhs.60), Wassertemperatur, Einordnung „normal für diesen Monat?“ und größte
Hochwasser seit 1985 (aus den Tageswerten, 1× am Tag), Regen pro Stunde im Odenwald (eigenes Archiv) und Fließzeit-Schätzung."""
import json, os, glob, statistics, urllib.request, datetime as dt
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Berlin')
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
DATEI = os.path.join(ROOT, 'data', 'pegel.json')
BASIS = 'https://www.hlnug.de/static/pegel/wiskiweb3/data/internet/stations/0/%s/%s/%s'
PEGEL = [dict(name='Michelstadt', no='24740606', lage='oberhalb von Bad König'),
         dict(name='Hainstadt (Breuberg)', no='24741303', lage='unterhalb von Höchst')]


def holen(no, par, datei):
    req = urllib.request.Request(BASIS % (no, par, datei), headers={'User-Agent': 'wetter-badkoenig.de pegel'})
    with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)


def zeit(s): return dt.datetime.fromisoformat(s.replace('.000', ''))


FLIESS_BK, FLIESS_HS = 2.0, 4.5   # Stunden von Michelstadt bis Bad König (9 Fluss-km) / Hainstadt (24 km), gemessen beim Anstieg am 10.12.2026


def statistik(no, monat, jahr):
    """Tageswerte seit 1985: übliche Spanne im Monat (Tagesmittel) und die 5 größten Hochwasser (Tageshöchstwert, je Ereignis einmal)."""
    y = {x['ts_name']: x['data'] for x in holen(no, 'W', 'year.json')}
    mo = sorted(v for t, v in y.get('TagMittel', []) if v is not None and t[5:7] == '%02d' % monat and int(t[:4]) < jahr)
    q = lambda f: mo[int(f * (len(mo) - 1))]
    top = []
    for t, v in sorted(((t[:10], v) for t, v in y.get('TagMax', []) if v is not None), key=lambda x: -x[1]):
        d = dt.date.fromisoformat(t)
        if all(abs((d - dt.date.fromisoformat(a)).days) > 10 for a, _ in top): top.append((t, v))
        if len(top) == 5: break
    seit = (y.get('TagMax') or [['?']])[0][0][:4]
    return dict(monat=monat, p10=q(.1), p25=q(.25), med=q(.5), p75=q(.75), p90=q(.9), seit=seit, top=[list(x) for x in top]) if mo else dict(top=[list(x) for x in top], seit=seit)


def regen_odenwald(jetzt):
    """Regen pro Stunde, Mittel aller Odenwald-Stationen, letzte 7 Tage – aus data/odenwald-archiv (r = Regen seit Mitternacht)."""
    roh = {}
    for f in sorted(glob.glob(os.path.join(ROOT, 'data', 'odenwald-archiv', '*.json')))[-2:]:
        try:
            for st, z in json.load(open(f, encoding='utf-8')).items(): roh.setdefault(st, {}).update(z)
        except Exception: pass
    ab = (jetzt - dt.timedelta(days=7)).strftime('%Y-%m-%dT%H')
    std = {}
    for st, z in roh.items():
        vor = None
        for t in sorted(z):
            v = z[t]
            if len(v) < 5 or v[4] is None: continue
            if vor and t[:10] == vor[0][:10] and v[4] >= vor[1]: inc = v[4] - vor[1]
            elif vor and t[:10] != vor[0][:10]: inc = v[4]
            else: inc = 0
            if t[:13] >= ab: std.setdefault(t[:13], {}).setdefault(st, 0); std[t[:13]][st] += inc
            vor = (t, v[4])
    n = max(1, len(roh))
    return [[k, round(sum(d.values()) / n, 2)] for k, d in sorted(std.items()) if sum(d.values()) > 0]


def main():
    jetzt = dt.datetime.now(TZ)
    try: alt = json.load(open(DATEI, encoding='utf-8'))
    except Exception: alt = {}
    if alt.get('abruf') and (jetzt - dt.datetime.fromisoformat(alt['abruf'])).total_seconds() < 14 * 60: print('Pegel: noch aktuell'); return
    out = dict(abruf=jetzt.isoformat(timespec='minutes'), quelle='Hessisches Landesamt für Naturschutz, Umwelt und Geologie (HLNUG)',
               lizenz='CC BY 4.0', pegel=[])
    for p in PEGEL:
        try:
            wk = {x['ts_name']: x.get('data') or [] for x in holen(p['no'], 'W', 'week.json')}
            w = [(zeit(t), v) for t, v in wk.get('15.P', []) if v is not None]
            ms = {x['ts_name']: (x.get('data') or [[None, None]])[0][1] for x in holen(p['no'], 'W', 'alarmlevel.json')}
            try: q = holen(p['no'], 'Q', 'week.json')[0]['data']; q = q[-1][1] if q else None
            except Exception: q = None
            t_last, v = w[-1]
            # Trend: Median der letzten Stunde gegen Median der Stunde vor 6 Std. (glättet die Schwankungen in Hainstadt)
            jetzt_m = statistics.median([x for t, x in w if t > t_last - dt.timedelta(hours=1)])
            vor = [x for t, x in w if t_last - dt.timedelta(hours=7) < t <= t_last - dt.timedelta(hours=6)]
            trend = round(jetzt_m - statistics.median(vor)) if vor else None
            # Verlauf: Stundenmediane der letzten 7 Tage
            stunden = {}
            for t, x in w: stunden.setdefault(t.strftime('%Y-%m-%dT%H'), []).append(x)
            verlauf = [[k, round(statistics.median(vs))] for k, vs in sorted(stunden.items())]
            vorh = [[zeit(t).strftime('%Y-%m-%dT%H'), v] for t, v in wk.get('vhs.60', []) if v is not None and zeit(t) > t_last]   # HLNUG-Vorhersage
            try:
                wt = [x for x in holen(p['no'], 'WT', 'week.json') if x['ts_name'] == '60.P'][0]['data']
                wt = [x for x in wt if x[1] is not None][-1]; wt = dict(t=round(wt[1], 1), zeit=zeit(wt[0]).isoformat(timespec='minutes'))
            except Exception: wt = None
            a = next((x for x in alt.get('pegel', []) if x.get('no') == p['no']), {})
            stat = a.get('stat')
            if not stat or stat.get('datum') != jetzt.date().isoformat():   # Tageswerte seit 1985 nur 1× am Tag holen
                try: stat = statistik(p['no'], jetzt.month, jetzt.year); stat['datum'] = jetzt.date().isoformat()
                except Exception as e: print('Pegel-Statistik %s nicht abrufbar:' % p['name'], e)
            out['pegel'].append(dict(vorhersage=vorh, wt=wt, stat=stat, name=p['name'], no=p['no'], lage=p['lage'], zeit=t_last.isoformat(timespec='minutes'), w=round(jetzt_m), w_roh=v,
                                     trend6=trend, q=q, ms1=ms.get('Meldestufe1'), ms2=ms.get('Meldestufe2'), ms3=ms.get('Meldestufe3'), hhw=ms.get('HHW'),
                                     verlauf=verlauf))
        except Exception as e:
            print('Pegel %s nicht abrufbar:' % p['name'], e)
            a = next((x for x in alt.get('pegel', []) if x.get('no') == p['no']), None)
            if a: out['pegel'].append(a)
    if not out['pegel']: return
    try: out['regen'] = regen_odenwald(jetzt)
    except Exception as e: print('Regen Odenwald nicht berechnet:', e)
    m = next((x for x in out['pegel'] if x['no'] == '24740606'), None)
    if m and (m.get('trend6') or 0) >= 8 and len(m['verlauf']) > 12:   # Fließzeit: nur wenn Michelstadt deutlich steigt
        v = m['verlauf'][-13:]; tief = min(x[1] for x in v)
        start = [x[0] for x in v if x[1] <= tief + 3][-1]
        t0 = dt.datetime.fromisoformat(start + ':00').replace(tzinfo=TZ)
        out['fliess'] = dict(start=t0.isoformat(timespec='minutes'), anstieg=m['w'] - tief,
                             bk=(t0 + dt.timedelta(hours=FLIESS_BK)).isoformat(timespec='minutes'), hs=(t0 + dt.timedelta(hours=FLIESS_HS)).isoformat(timespec='minutes'),
                             km_bk=9, km_hs=24)
    json.dump(out, open(DATEI, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('Pegel:', [(x['name'], x['w'], x.get('trend6')) for x in out['pegel']])


if __name__ == '__main__':
    main()
