"""Wetter-Wächter, Teil 2 (17.12.2026, Kingman): feste Prüfungen alle 30 Minuten – ohne KI, nur Lesen und Melden.
Prüft: fehlgeschlagene Abläufe, hängende Abläufe (> 45 Min.), veraltete Daten (eigene Station, Odenwald-Live, Widget),
ob die Posts um 7, 12 und 19 Uhr gelaufen sind. Push über ntfy NUR bei neuen Problemen und einmal „wieder in Ordnung“.
Stationsausfälle meldet weiterhin widget_daten.py / odenwald_live.py – hier nicht doppelt.
Der Wächter ändert, startet, stoppt und postet nichts. Merkliste in waechter-stand.json (Cache, kein Commit)."""
import datetime as dt, json, os, sys, urllib.request
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Berlin')
REPO = os.environ.get('GITHUB_REPOSITORY', 'sakomobil-beep/wetterstation')
TOKEN = os.environ.get('GH_TOKEN', '')
BASIS = os.path.join(os.path.dirname(__file__), '..', '..')
STAND = os.environ.get('WAECHTER_STAND', 'waechter-stand.json')
jetzt = dt.datetime.now(TZ)
IGNORIEREN = {'pages build and deployment', 'Wetter-Wächter'}   # GitHub-intern bzw. er selbst


def api(pfad):
    r = urllib.request.Request('https://api.github.com/repos/%s/%s' % (REPO, pfad),
                               headers={'Authorization': 'Bearer ' + TOKEN, 'Accept': 'application/vnd.github+json'})
    return json.load(urllib.request.urlopen(r, timeout=30))


def zeit(s): return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(TZ)


def alter_min(t): return (jetzt - t).total_seconds() / 60


def pruefen():
    P = {}   # Schlüssel -> Meldetext
    runs = api('actions/runs?per_page=100&created=>=' + (jetzt - dt.timedelta(hours=3)).astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))['workflow_runs']
    for r in runs:
        if r['name'] in IGNORIEREN: continue
        t = zeit(r['created_at'])
        if r['status'] == 'completed' and r['conclusion'] == 'failure' and alter_min(t) <= 90:
            P['fehler:%s' % r['name']] = 'Ablauf „%s“ (%s Uhr) ist fehlgeschlagen.' % (r['name'], t.strftime('%H:%M'))
        if r['status'] in ('in_progress', 'queued') and alter_min(t) > 45:
            P['haengt:%s' % r['name']] = 'Ablauf „%s“ läuft seit %d Minuten (gestartet %s Uhr) – hängt vermutlich.' % (r['name'], alter_min(t), t.strftime('%H:%M'))
    # Posts 7, 12, 19 Uhr: Lauf „Facebook-Vorhersage + Video“ mit Erfolg im Fenster bis 60 Min. danach
    for h in (7, 12, 19):
        soll = jetzt.replace(hour=h, minute=0, second=0, microsecond=0)
        if not (soll + dt.timedelta(minutes=50) <= jetzt <= soll + dt.timedelta(hours=3)): continue
        ok = [r for r in runs if r['name'] == 'Facebook-Vorhersage + Video' and r['conclusion'] == 'success'
              and soll - dt.timedelta(minutes=45) <= zeit(r['created_at']) <= soll + dt.timedelta(minutes=50)]
        if not ok: P['post:%d' % h] = 'Für %d Uhr finde ich keinen erfolgreichen Post-Lauf – bitte in Wetter Control nachsehen.' % h
    # Datenfrische
    def frisch(datei, feld, grenze, name):
        try:
            d = json.load(open(os.path.join(BASIS, 'data', datei), encoding='utf-8'))
            a = alter_min(dt.datetime.fromisoformat(d[feld]))
            if a > grenze: P['alt:' + datei] = '%s ist %d Minuten alt (erwartet alle 10 Min.).' % (name, a)
        except Exception as e: P['alt:' + datei] = '%s nicht lesbar (%s).' % (name, e)
    frisch('live.json', 'erstellt', 40, 'Live-Daten der eigenen Station')
    frisch('odenwald-live.json', 'stand', 45, 'Odenwald-Live-Daten')
    return P


def push(titel, text, prio='default', tags='shield'):
    topic = os.environ.get('NTFY_TOPIC')
    print('PUSH', titel, '|', text)
    if not topic: return
    try: urllib.request.urlopen(urllib.request.Request('https://ntfy.sh/' + topic, data=text.encode('utf-8'), headers={
        'Title': titel.encode('utf-8').decode('latin-1'), 'Tags': tags, 'Priority': prio,
        'Click': 'https://sakomobil-beep.github.io/zentrale/'}), timeout=20).read()
    except Exception as e: print('Push fehlgeschlagen:', e)


def main():
    try: alt = json.load(open(STAND, encoding='utf-8'))
    except Exception: alt = {}
    P = pruefen()
    neu = {k: v for k, v in P.items() if k not in alt}
    weg = [k for k in alt if k not in P]
    if neu: push('Wächter: %d Problem%s' % (len(neu), 'e' if len(neu) > 1 else ''), '\n'.join(neu.values()), 'high', 'warning')
    if weg and not P: push('Wächter: alles wieder in Ordnung', 'Behoben: ' + ', '.join(k.split(':', 1)[1] for k in weg), 'low', 'white_check_mark')
    stand = {k: alt.get(k, jetzt.isoformat(timespec='minutes')) for k in P}
    json.dump(stand, open(STAND, 'w', encoding='utf-8'), ensure_ascii=False)
    print('Wächter %s: %d Problem(e) offen, %d neu, %d behoben' % (jetzt.strftime('%H:%M'), len(P), len(neu), len(weg)))
    for v in P.values(): print(' -', v)


def nachtbilanz():
    """17.12.2026 (Kingman): 7:45 Uhr – Max' Nachtwerte vom Abendvideo gegen die gemessenen Tiefstwerte (20–8 Uhr).
    Push nur, wenn ein Ort um 2 Grad oder mehr danebenlag."""
    heute = jetzt.date().isoformat()
    try: V = json.load(open(os.path.join(BASIS, 'fb', 'nachtbilanz.json'), encoding='utf-8')).get(heute)
    except Exception: V = None
    if not V: print('Keine Abendvorhersage für die Nacht vor', heute); return
    A = {}
    for m in {jetzt.strftime('%Y-%m'), (jetzt - dt.timedelta(days=1)).strftime('%Y-%m')}:
        try:
            for ort, W in json.load(open(os.path.join(BASIS, 'data', 'odenwald-archiv', m + '.json'), encoding='utf-8')).items(): A.setdefault(ort, {}).update(W)
        except Exception: pass
    von = (jetzt - dt.timedelta(days=1)).strftime('%Y-%m-%dT20:00'); bis = jetzt.strftime('%Y-%m-%dT08:00')
    zeilen, schlimm = [], False
    for ort, v in V['orte'].items():
        t = [w[0] for k, w in (A.get(ort) or {}).items() if von <= k <= bis and w and w[0] is not None]
        if len(t) < 10: continue
        ist = min(t); dif = ist - v['tmin']
        zeilen.append('%s: gesagt %d, gemessen %.1f (%+.1f)' % (ort, v['tmin'], ist, dif))
        if abs(dif) >= 2: schlimm = True
    print('Nachtbilanz %s:' % heute, *zeilen, sep='\n ')
    if schlimm: push('Nachtbilanz: Nacht lag daneben', 'Max sagte gestern Abend:\n' + '\n'.join(zeilen), 'default', 'thermometer')


if __name__ == '__main__': nachtbilanz() if '--nachtbilanz' in sys.argv else main()
