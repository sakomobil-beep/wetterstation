"""Schneehöhen der DWD-Stationen im Odenwald (04.12.2026, Kingman: „erstmal so machen“).

Quelle: DWD Open Data, tägliche Niederschlagsstationen (more_precip/recent) – SH_TAG = Schneehöhe um 7 Uhr (cm),
NSH_TAG = Neuschneehöhe der letzten 24 Std. (cm). Frei nutzbar, ohne Schlüssel. Die Werte erscheinen beim DWD zeitverzögert.
Ergebnis -> data/schnee.json  {stand, stationen: {kurz: {id, name, el, datum, sh, nsh}}, orte: {Ort: kurz}}
Aufruf stündlich im Ablauf „DWD-Warnung (schnell)“; lädt nur neu, wenn die Datei älter als 2 Std. ist.
"""
import datetime as dt, io, json, os, sys, urllib.request, zipfile
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Berlin')
BASIS = os.path.join(os.path.dirname(__file__), '..', '..')
DATEI = os.path.join(BASIS, 'data', 'schnee.json')
URL = 'https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/more_precip/recent/tageswerte_RR_%s_akt.zip'
STATIONEN = {   # kurz: (DWD-ID, Name, Höhe)
    'Annelsbach': ('15171', 'Höchst-Annelsbach', 219),
    'Michelstadt': ('03284', 'Michelstadt', 240),
    'Hammelbach': ('01742', 'Grasellenbach-Hammelbach', 447),
    'Vielbrunn': ('03287', 'Michelstadt-Vielbrunn', 453),
    'Beerfelden': ('00330', 'Oberzent-Beerfelden', 455),
}
ORTE = {'Höchst i. Odw.': 'Annelsbach', 'Höchst': 'Annelsbach', 'Breuberg': 'Annelsbach', 'Lützelbach': 'Annelsbach',
        'Bad König': 'Michelstadt', 'Michelstadt': 'Michelstadt', 'Brombachtal': 'Michelstadt',
        'Oberzent': 'Beerfelden', 'Mossautal': 'Hammelbach', 'Reichelsheim': 'Hammelbach'}


def zahl(v):
    try: x = float(v)
    except Exception: return None
    return None if x < 0 else int(round(x))


def station(sid):
    with urllib.request.urlopen(URL % sid, timeout=60) as r: z = zipfile.ZipFile(io.BytesIO(r.read()))
    n = [x for x in z.namelist() if x.startswith('produkt_nieder_tag')][0]
    zeilen = z.read(n).decode('latin1').splitlines()
    kopf = [x.strip() for x in zeilen[0].split(';')]
    for l in reversed(zeilen[1:]):   # neuester Tag mit gültiger Schneehöhe
        d = dict(zip(kopf, [x.strip() for x in l.split(';')]))
        sh = zahl(d.get('SH_TAG'))
        if sh is not None:
            t = d['MESS_DATUM']; return dict(datum='%s-%s-%s' % (t[:4], t[4:6], t[6:8]), sh=sh, nsh=zahl(d.get('NSH_TAG')))
    return None


def main():
    jetzt = dt.datetime.now(TZ)
    try:
        alt = json.load(open(DATEI, encoding='utf-8'))
        if '--neu' not in sys.argv and (jetzt - dt.datetime.fromisoformat(alt['stand'])).total_seconds() < 2 * 3600: print('Schneehöhen aktuell.'); return
    except Exception: alt = {}
    S = {}
    for k, (sid, name, el) in STATIONEN.items():
        try: w = station(sid)
        except Exception as e: print('DWD-Schnee %s:' % name, e); w = (alt.get('stationen') or {}).get(k)
        if w: S[k] = dict(id=sid, name=name, el=el, **{x: w[x] for x in ('datum', 'sh', 'nsh')})
    json.dump(dict(stand=jetzt.isoformat(timespec='minutes'), stationen=S, orte=ORTE), open(DATEI, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('DWD-Schneehöhen:', {k: (v['datum'], v['sh']) for k, v in S.items()})


if __name__ == '__main__':
    main()
