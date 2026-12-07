"""05.12.2026 (Kingman, Erlaubnis Jens Sagmeister „Sie können alles gerne umsetzen“):
neueste Meldung von BDKNG (Wichtiges + Aktuelles) – nur Überschrift + Link, keine Texte/Bilder, keine 🔒-Meldungen.
Schreibt data/bdkng.json. Bricht nie die Website: bei Fehlern bleibt die alte Datei."""
import json, re, sys, html, datetime as dt, urllib.request
RUBRIKEN = [('wichtig', 'Wichtiges'), ('aktuell', 'Aktuelles')]
def hole(name):
    r = urllib.request.Request('https://www.bdkng.de/%s.html' % name, headers={'User-Agent': 'wetter-badkoenig.de (Partner-Verlinkung)'})
    return urllib.request.urlopen(r, timeout=20).read().decode('utf-8', 'replace')
def meldungen(name, rub, src=None):
    s = src if src is not None else hole(name)
    heute = dt.date.today().isoformat(); out = []
    for m in re.finditer(r'<article class="news-entry" id="([^"]+)"([^>]*)>(.*?)</article>', s, re.S):
        aid, attr, inn = m.groups()
        bis = re.search(r'data-valid-until="([\d-]+)"', attr)
        if bis and bis.group(1) < heute: continue
        z = re.search(r'Eingestellt:\s*(\d\d)\.(\d\d)\.(\d{4}),\s*(\d\d):(\d\d)', inn)
        t = re.search(r'<h2[^>]*>(.*?)</h2>', inn, re.S)
        if not z or not t: continue
        titel = html.unescape(re.sub(r'<[^>]+>', '', t.group(1))).strip()
        if not titel or '🔒' in titel or '🔒' in inn.split('</h2>')[0]: continue
        d, mo, y, hh, mi = z.groups()
        out.append(dict(titel=titel[:140], url='https://www.bdkng.de/%s.html#%s' % (name, aid), zeit='%s-%s-%sT%s:%s' % (y, mo, d, hh, mi), rubrik=rub))
    return out
def main(ziel, quellen=None):
    if quellen is None:   # höchstens alle 30 Minuten abrufen (läuft im 10-Minuten-Takt der Widget-Daten mit)
        try:
            alt = json.load(open(ziel, encoding='utf-8'))
            if (dt.datetime.now() - dt.datetime.fromisoformat(alt['stand'])).total_seconds() < 28 * 60: print('BDKNG: noch frisch'); return
        except Exception: pass
    alle = []
    for name, rub in RUBRIKEN:
        try: alle += meldungen(name, rub, (quellen or {}).get(name))
        except Exception as e: print('BDKNG %s nicht abrufbar:' % name, e)
    if not alle: print('BDKNG: keine Meldung – alte Datei bleibt'); return
    alle.sort(key=lambda x: x['zeit'], reverse=True)
    gesehen = set(); alle = [x for x in alle if not (x['titel'] in gesehen or gesehen.add(x['titel']))]
    json.dump(dict(stand=dt.datetime.now().strftime('%Y-%m-%dT%H:%M'), meldungen=alle[:5]), open(ziel, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('BDKNG:', alle[0]['zeit'], alle[0]['titel'])
if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data/bdkng.json')
