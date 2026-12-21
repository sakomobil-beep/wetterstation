#!/usr/bin/env python3
"""19.12.2026 (Kingman): Wetterwissen-Folgen 1–21 nachträglich auf YouTube (YouTube gibt es erst ab Folge 22).
Lädt pro Lauf höchstens ANZAHL Folgen (älteste zuerst) aus fb/wissen-archiv hoch – das YouTube-Tageskontingent reicht nur
für wenige Uploads am Tag, die täglichen Videos (Morgen, Abend, Wetterwissen) haben Vorrang.
Fortschritt in fb/wissen-yt.json {folge: video-id}. Bricht beim ersten Fehler (z. B. Kontingent erschöpft) ab.
Bewusst NICHT im YouTube-Log von fb/gepostet.json (das hält nur 40 Einträge und speist die Videothek)."""
import json, os, sys, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
import youtube_upload, fb_senden as s

FB = os.path.join(os.path.dirname(__file__), '..', '..', 'fb')
BIS = 21
ANZAHL = int(os.environ.get('ANZAHL') or 3)
P = os.path.join(FB, 'wissen-yt.json')
try: fertig = json.load(open(P, encoding='utf-8'))
except Exception: fertig = {}
liste = sorted(json.load(open(os.path.join(FB, 'wissen-archiv', 'liste.json'), encoding='utf-8')), key=lambda e: e['folge'])
offen = [e for e in liste if e['folge'] <= BIS and str(e['folge']) not in fertig]
print('Offen:', [e['folge'] for e in offen])
n = 0
for e in offen[:ANZAHL]:
    titel = 'Wetterwissen mit Max – Folge %d: %s' % (e['folge'], e['titel'])
    text = ('💡 Wetterwissen mit Max – Folge %d: %s\n\nMax, euer Wettersprecher aus Bad König, erklärt in unter einer Minute, '
            'was hinter dem Wetter im Odenwald steckt. Neue Folgen jeden Werktag um 15 Uhr.\n\n'
            '👉 Abonniere den Kanal, dann verpasst du kein Wetter aus dem Odenwald!') % (e['folge'], e['titel'])
    vid = youtube_upload.hochladen('wissen-archiv/' + e['datei'], titel, s.yt_text(text), kategorie='27')
    if not vid:
        print('Abbruch bei Folge %d: %s' % (e['folge'], youtube_upload.FEHLER)); break
    fertig[str(e['folge'])] = vid; n += 1
    json.dump(fertig, open(P, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
rest = len(offen) - n
print('Hochgeladen: %d, noch offen: %d' % (n, rest))
top = os.environ.get('NTFY_TOPIC')
if top and (n or rest):
    import urllib.request
    try: urllib.request.urlopen(urllib.request.Request('https://ntfy.sh/' + top, data=('Wetterwissen nachgeholt: %d Folge(n) auf YouTube, noch offen: %d' % (n, rest)).encode(), headers={'Title': 'YouTube Wetterwissen'}), timeout=20)
    except Exception: pass
