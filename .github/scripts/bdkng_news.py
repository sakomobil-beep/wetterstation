"""BDKNG-Meldungen aus dem offiziellen RSS-Feed https://bdkng.de/rss.xml.

12.12.2026 (Kingman „mach mal 3“): Umgestellt vom Auslesen der BDKNG-Seiten auf den offiziellen RSS-Feed, den Jens Sagmeister
am 12.12.2026 für uns eingerichtet hat (Erlaubnis: Logo, Partnerhinweis, aktuelle Meldung samt Link).
Der Feed liefert je Meldung nur Überschrift, Link, Zeit und Rubrik (aktuell, verkehr, termine, wichtig, sport, genuss, wetter …) –
wir übernehmen ebenfalls nur Überschrift + Link, keine Texte oder Bilder.
- Rubrik „wetter“ fliegt immer raus (das ist BDKNGs Wetterbeitrag mit unseren Daten).
- „wichtig“ (Unfälle, Feuerwehr …) bleibt in der Datei, ist aber mit "heikel": true markiert – wer die Daten nutzt, filtert das weg.
- Überlange Überschriften (manchmal steckt der ganze Text drin) werden am Wortende gekürzt.
Schreibt data/bdkng.json. Bricht nie die Website: bei Fehlern bleibt die alte Datei.
Läuft im 10-Minuten-Ablauf (widget.yml). Seit 12.12.2026 (Kingman „ja super“) wechseln die Meldungen in der BDKNG-Zeile der Startseite (ohne „heikel“).
Aufruf von Hand: python .github/scripts/bdkng_news.py [ziel.json]"""
import json, sys, html, datetime as dt, urllib.request, email.utils
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo
TZ = ZoneInfo('Europe/Berlin')

FEED = 'https://bdkng.de/rss.xml'
WEG = {'wetter'}            # nie übernehmen
HEIKEL = {'wichtig'}        # markieren (Unfälle, Einsätze) – nicht automatisch neben dem Wetter zeigen
MAX_LEN = 110
ANZAHL = 15


def kurz(t):
    t = ' '.join(html.unescape(t or '').split())
    if len(t) <= MAX_LEN: return t
    k = t[:MAX_LEN].rsplit(' ', 1)[0].rstrip(' ,;:–-')
    return k + ' …'


def hole():
    r = urllib.request.Request(FEED, headers={'User-Agent': 'wetter-badkoenig.de (Partner, RSS)'})
    return urllib.request.urlopen(r, timeout=20).read()


def meldungen(xml_bytes):
    ch = ET.fromstring(xml_bytes).find('channel')
    out = []
    for it in ch.findall('item'):
        rub = (it.findtext('category') or '').strip().lower()
        titel, url = kurz(it.findtext('title')), (it.findtext('link') or '').strip()
        if not titel or not url.startswith('https://') or rub in WEG or '🔒' in titel: continue
        try: zeit = email.utils.parsedate_to_datetime(it.findtext('pubDate')).astimezone(TZ).strftime('%Y-%m-%dT%H:%M')
        except Exception: continue
        m = dict(titel=titel, url=url, zeit=zeit, rubrik=rub)
        if rub in HEIKEL: m['heikel'] = True
        out.append(m)
    out.sort(key=lambda x: x['zeit'], reverse=True)
    gesehen = set()
    return [x for x in out if not (x['titel'] in gesehen or gesehen.add(x['titel']))]


def main(ziel, quelle=None):
    if quelle is None:   # höchstens alle 30 Minuten abrufen
        try:
            alt = json.load(open(ziel, encoding='utf-8'))
            if (dt.datetime.now(TZ).replace(tzinfo=None) - dt.datetime.fromisoformat(alt['stand'])).total_seconds() < 28 * 60: print('BDKNG: noch frisch'); return
        except Exception: pass
    try: alle = meldungen(quelle if quelle is not None else hole())
    except Exception as e: print('BDKNG-Feed nicht abrufbar – alte Datei bleibt:', e); return
    if not alle: print('BDKNG: keine Meldung – alte Datei bleibt'); return
    json.dump(dict(stand=dt.datetime.now(TZ).strftime('%Y-%m-%dT%H:%M'), quelle=FEED, meldungen=alle[:ANZAHL]),
              open(ziel, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('BDKNG: %d Meldungen, neueste %s %s' % (len(alle[:ANZAHL]), alle[0]['zeit'], alle[0]['titel']))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data/bdkng.json')
