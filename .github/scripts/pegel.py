#!/usr/bin/env python3
"""10.12.2026 (Kingman): Mümling-Pegel Michelstadt und Hainstadt (HLNUG, Lizenz CC BY 4.0) → data/pegel.json.
Läuft im 10-Minuten-Ablauf (widget.yml), ruft aber höchstens alle 15 Minuten ab. Quelle: hlnug.de/static/pegel/wiskiweb3."""
import json, os, statistics, urllib.request, datetime as dt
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


def main():
    jetzt = dt.datetime.now(TZ)
    try: alt = json.load(open(DATEI, encoding='utf-8'))
    except Exception: alt = {}
    if alt.get('abruf') and (jetzt - dt.datetime.fromisoformat(alt['abruf'])).total_seconds() < 14 * 60: print('Pegel: noch aktuell'); return
    out = dict(abruf=jetzt.isoformat(timespec='minutes'), quelle='Hessisches Landesamt für Naturschutz, Umwelt und Geologie (HLNUG)',
               lizenz='CC BY 4.0', pegel=[])
    for p in PEGEL:
        try:
            w = holen(p['no'], 'W', 'week.json')[0]['data']
            w = [(zeit(t), v) for t, v in w if v is not None]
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
            out['pegel'].append(dict(name=p['name'], no=p['no'], lage=p['lage'], zeit=t_last.isoformat(timespec='minutes'), w=round(jetzt_m), w_roh=v,
                                     trend6=trend, q=q, ms1=ms.get('Meldestufe1'), ms2=ms.get('Meldestufe2'), ms3=ms.get('Meldestufe3'), hhw=ms.get('HHW'),
                                     verlauf=verlauf))
        except Exception as e:
            print('Pegel %s nicht abrufbar:' % p['name'], e)
            a = next((x for x in alt.get('pegel', []) if x.get('no') == p['no']), None)
            if a: out['pegel'].append(a)
    if not out['pegel']: return
    json.dump(out, open(DATEI, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('Pegel:', [(x['name'], x['w'], x.get('trend6')) for x in out['pegel']])


if __name__ == '__main__':
    main()
