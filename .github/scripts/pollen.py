"""Pollenflug für die Startseite (17.12.2026, Kingman): DWD-Pollenflug-Gefahrenindex, Teilgebiet Rhein-Main (Hessen, partregion 92).
Quelle: https://opendata.dwd.de/climate_environment/health/alerts/s31fg.json – täglich gegen 11 Uhr neu. Schreibt data/pollen.json."""
import json, os, urllib.request

ZIEL = os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'pollen.json')
NAMEN = {'Hasel': 'Hasel', 'Erle': 'Erle', 'Esche': 'Esche', 'Birke': 'Birke', 'Graeser': 'Gräser',
         'Roggen': 'Roggen', 'Beifuss': 'Beifuß', 'Ambrosia': 'Ambrosia'}
REIHE = ['Hasel', 'Erle', 'Esche', 'Birke', 'Graeser', 'Roggen', 'Beifuss', 'Ambrosia']

r = urllib.request.Request('https://opendata.dwd.de/climate_environment/health/alerts/s31fg.json', headers={'User-Agent': 'wetter-badkoenig.de'})
D = json.load(urllib.request.urlopen(r, timeout=30))
c = next(x for x in D['content'] if x.get('partregion_id') == 92)
P = c['Pollen']
aus = dict(stand=D.get('last_update'), naechste=D.get('next_update'), gebiet=c.get('partregion_name') or 'Rhein-Main',
           pollen=[dict(name=NAMEN[k], heute=P[k]['today'], morgen=P[k]['tomorrow'], uebermorgen=P[k]['dayafter_to']) for k in REIHE if k in P])
alt = None
try: alt = json.load(open(ZIEL, encoding='utf-8'))
except Exception: pass
if alt != aus:
    json.dump(aus, open(ZIEL, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
print('Pollen', aus['stand'], ', '.join('%s %s/%s/%s' % (p['name'], p['heute'], p['morgen'], p['uebermorgen']) for p in aus['pollen']))
