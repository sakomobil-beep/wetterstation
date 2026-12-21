#!/usr/bin/env python3
"""YouTube-Upload für den Kanal „Private Wetterstation Bad König“ (@wetterstation_badkoenig) – 13.12.2026.

Zugang über das Google-Projekt „Wetterstation Drive“ (YouTube Data API v3) mit den Secrets
YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (Scope youtube.upload, freigegeben für den Markenkanal).
Seit 02.11.2026 sperrt YouTube Uploads ungeprüfter Projekte nicht mehr auf „privat“.
Hochkant-Videos unter 3 Minuten erscheinen automatisch als Shorts.

Aufruf zum Testen:  youtube_upload.py <datei in fb/> <titel> [private|unlisted|public]
"""
import json, os, sys, urllib.request, urllib.parse, urllib.error

FB = os.path.join(os.path.dirname(__file__), '..', '..', 'fb')
FEHLER = ''   # Grund des letzten Fehlschlags (für den YouTube-Reiter in Wetter Control)
TAGS = ['Wetter', 'Bad König', 'Odenwald', 'Odenwaldkreis', 'Wetterbericht', 'Wettervorhersage', 'Max', 'Wetterstation', 'Hessen']


def _token():
    cid, sec, ref = (os.environ.get(k) for k in ('YT_CLIENT_ID', 'YT_CLIENT_SECRET', 'YT_REFRESH_TOKEN'))
    if not (cid and sec and ref): return None
    q = urllib.parse.urlencode({'client_id': cid.strip(), 'client_secret': sec.strip(), 'refresh_token': ref.strip(),
                                'grant_type': 'refresh_token'}).encode()
    with urllib.request.urlopen('https://oauth2.googleapis.com/token', data=q, timeout=30) as r:
        return json.loads(r.read().decode())['access_token']


def eingerichtet():
    return all(os.environ.get(k) for k in ('YT_CLIENT_ID', 'YT_CLIENT_SECRET', 'YT_REFRESH_TOKEN'))


def hochladen(datei, titel, beschreibung, privat='public', kategorie='22', tags=None):
    """datei = Dateiname in fb/. Gibt die Video-ID zurück oder None. Fehler stoppen nie das übrige Posten."""
    global FEHLER
    FEHLER = ''
    try:
        tok = _token()
        if not tok: FEHLER = 'keine Zugangsdaten'; print('YouTube: keine Zugangsdaten (YT_*) – übersprungen.'); return None
        pfad = os.path.join(FB, datei)
        daten = open(pfad, 'rb').read()
        titel = titel.replace('<', '').replace('>', '')[:100]
        beschreibung = beschreibung.replace('<', '').replace('>', '')[:4900]
        meta = {'snippet': {'title': titel, 'description': beschreibung, 'tags': tags or TAGS, 'categoryId': kategorie,
                            'defaultLanguage': 'de', 'defaultAudioLanguage': 'de'},
                'status': {'privacyStatus': privat, 'selfDeclaredMadeForKids': False, 'embeddable': True}}
        req = urllib.request.Request('https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status',
                                     data=json.dumps(meta).encode(), method='POST', headers={
                                         'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json; charset=UTF-8',
                                         'X-Upload-Content-Type': 'video/mp4', 'X-Upload-Content-Length': str(len(daten))})
        with urllib.request.urlopen(req, timeout=60) as r: ziel = r.headers['Location']
        req = urllib.request.Request(ziel, data=daten, method='PUT', headers={'Content-Type': 'video/mp4'})
        with urllib.request.urlopen(req, timeout=600) as r: antw = json.loads(r.read().decode())
        vid = antw.get('id'); st = (antw.get('status') or {}).get('privacyStatus')
        print('YouTube hochgeladen:', vid, st, 'https://youtube.com/shorts/%s' % vid)
        if privat == 'public' and st != 'public': FEHLER = 'steht auf ' + str(st); print('YouTube: Video steht nicht auf öffentlich, sondern auf', st)
        return vid
    except urllib.error.HTTPError as e:
        t = e.read().decode()[:500]; print('YouTube-Fehler:', e.code, t)
        try: FEHLER = 'HTTP %s: %s' % (e.code, json.loads(t)['error']['message'][:150])
        except Exception: FEHLER = 'HTTP %s' % e.code
        return None
    except Exception as e:
        FEHLER = str(e)[:150]; print('YouTube-Fehler:', e); return None


if __name__ == '__main__':

    d = sys.argv[1] if len(sys.argv) > 1 else 'wissen.mp4'
    t = sys.argv[2] if len(sys.argv) > 2 else 'Test – bitte ignorieren'
    p = sys.argv[3] if len(sys.argv) > 3 else 'private'
    v = hochladen(d, t, 'Testupload der Wetterstation Bad König (automatisch).', privat=p)
    sys.exit(0 if v else 1)
