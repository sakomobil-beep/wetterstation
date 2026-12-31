#!/usr/bin/env python3
"""App-Push „Odenwald-Wetter mit Max“ (29.11.2026).
Meldungen stehen in app/push.json (die App liest dort den Text); der Cloudflare-Worker schickt nur ein leeres Signal an alle
passenden Abos. Ablauf:
  melde(id, themen, titel, text, url)  – Meldung eintragen (gleiche id nie doppelt), z. B. aus dwd_push.py
  python app_push.py                   – neue Beiträge aus fb/gepostet.json als Meldungen eintragen, app/push.json hochladen,
                                         warten bis sie auf wetter-badkoenig.de ist, dann den Worker senden lassen.
Themen: unwetter (DWD 3/4), warn (alle DWD-Warnungen), video (neues Video von Max), morgen (Wetter am Morgen)."""
import json, os, sys, time, subprocess, urllib.request, datetime as dt
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Berlin')
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
DATEI = os.path.join(ROOT, 'app', 'push.json')
GEP = os.path.join(ROOT, 'fb', 'gepostet.json')
WORKER = 'https://wetter-badkoenig.sakomobil.workers.dev/push/pruefen'
SEITE = 'https://wetter-badkoenig.de/app/push.json'


def _lesen():
    try: return json.load(open(DATEI, encoding='utf-8'))
    except Exception: return {'nachrichten': []}


def melde(id_, themen, titel, text, url='./'):
    d = _lesen(); L = d.setdefault('nachrichten', [])
    if any(n['id'] == id_ for n in L): return False
    L.append(dict(id=id_, themen=themen, titel=titel, text=text[:300], url=url, zeit=dt.datetime.now(TZ).isoformat(timespec='seconds')))
    d['nachrichten'] = L[-30:]
    json.dump(d, open(DATEI, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('App-Push vorgemerkt:', titel); return True


def sammeln():
    """Neue Videos/Morgen-Story von heute (laut fb/gepostet.json) als Meldungen – nur, was in den letzten 3 Stunden erschien."""
    try: G = json.load(open(GEP, encoding='utf-8'))
    except Exception: return
    jetzt = dt.datetime.now(TZ); heute = jetzt.date().isoformat()
    def frisch(k):
        z = G.get(k + '_zeit') or ''
        if str(G.get(k, ''))[:10] != heute or not z: return False
        try: return jetzt - dt.datetime.fromisoformat(z) < dt.timedelta(hours=3)
        except Exception: return False
    V = {'video': ('🎬 Max ist da: Das Wetter für heute', 'Das neue Morgenvideo für den ganzen Odenwald – jetzt ansehen!'),
         'abend': ('🌙 Abendvideo: So wird morgen', 'Max mit dem Wetter für morgen im Odenwald.'),
         'woche': ('🗓️ Wochenausblick mit Max', 'So wird die neue Woche im Odenwald.'),
         'wissen': ('💡 Neue Folge Wetterwissen', 'Max erklärt das Wetter – jetzt ansehen!')}
    for k, (ti, tx) in V.items():
        if frisch(k): melde('%s-%s' % (k, heute), ['video'], ti, tx, './#heute')
    if frisch('story'):
        try:
            D = json.load(open(os.path.join(ROOT, 'fb', 'daten.json'), encoding='utf-8')); t = D['tage'][0]
            n = t.get('nied') or {}
            regen = {'regen': 'Regen', 'schnee': 'Schnee', 'schauer': 'Schauer'}.get(n.get('stufe'), '')
            wann = [w for w, k in (('vormittags', 'vm'), ('nachmittags', 'nm'), ('abends', 'ab')) if n.get(k) not in (None, 'trocken')]
            tx = 'Heute %d bis %d Grad' % (round(t['tmin']), round(t['tmax'])) + ('. %s %s.' % (regen, ' und '.join(wann)) if regen and wann else ', meist trocken.')
            if (t.get('lage') or {}).get('glaette') not in (None, 'keine'): tx += ' Vorsicht, Glätte möglich!'
        except Exception: tx = 'Die Morgen-Story ist da.'
        melde('morgen-' + heute, ['morgen'], '☀️ Guten Morgen, Odenwald!', tx, './')


def hochladen():
    subprocess.run(['git', 'add', DATEI], cwd=ROOT)
    if subprocess.run(['git', 'diff', '--cached', '--quiet'], cwd=ROOT).returncode == 0: return
    subprocess.run(['git', 'commit', '-q', '-m', 'App-Push ' + dt.datetime.now(TZ).strftime('%d.%m. %H:%M')], cwd=ROOT)
    for i in range(6):
        if subprocess.run('git pull --rebase --autostash -X theirs -q && git push -q', shell=True, cwd=ROOT).returncode == 0: return
        subprocess.run(['git', 'rebase', '--abort'], cwd=ROOT); time.sleep(5 * (i + 1))


def senden():
    L = _lesen().get('nachrichten') or []
    neu = [n for n in L if dt.datetime.now(TZ) - dt.datetime.fromisoformat(n['zeit']) < dt.timedelta(hours=6)]
    if not neu: print('App-Push: nichts Neues.'); return
    letzte = max(neu, key=lambda n: n['zeit'])['id']
    for _ in range(30):   # warten, bis die Website die neue Datei hat (GitHub Pages, meist 1–2 Min.)
        try:
            with urllib.request.urlopen(SEITE + '?v=%d' % time.time(), timeout=20) as r:
                if letzte in r.read().decode('utf-8'): break
        except Exception: pass
        time.sleep(10)
    for _ in range(40):
        try:
            with urllib.request.urlopen(urllib.request.Request(WORKER, headers={'User-Agent': 'wetter-badkoenig.de'}), timeout=60) as r: a = json.loads(r.read())
        except Exception as e: print('App-Push: Worker nicht erreichbar:', e); return
        print('App-Push:', a)
        if a.get('fertig') or a.get('fehler'): return


if __name__ == '__main__':
    try:
        sammeln(); hochladen(); senden()
    except Exception as e: print('App-Push nicht möglich:', e)
