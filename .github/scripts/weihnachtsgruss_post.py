#!/usr/bin/env python3
"""22.12.2026 (Kingman, Freigabe: „am 24.12. das Video gegen 10 Uhr, die Karte gegen 17 Uhr“): Weihnachtsgruß posten.
    python weihnachtsgruss_post.py video   → fb/weihnachtsgruss.mp4 auf Facebook, Instagram (Reel) und YouTube
    python weihnachtsgruss_post.py karte   → fb/weihnachtskarte.jpg auf Facebook und Instagram (Bildbeitrag)
Schutz: postet nur am 24.12.2026 und je Teil nur einmal (Merkzettel fb/gepostet.json). Push-Nachricht mit dem Ergebnis."""
import datetime as dt, json, os, sys, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
import fb_senden as s
import nachreichen as n

TEIL = (sys.argv[1] if len(sys.argv) > 1 else '').strip()
TAG = '2026-12-24'
TEXT_VIDEO = '\n'.join(['🎄 Frohe Weihnachten aus Bad König! 🎄', '',
    'Max und die Private Wetterstation Bad König wünschen euch und euren Familien ein wunderschönes Weihnachtsfest, gemütliche Feiertage und ganz viel Gesundheit. ✨',
    '', 'Danke, dass ihr jeden Tag dabei seid – ihr seid die Besten! ❤️', '',
    '🌦️ Das Wetter gibt es natürlich auch an den Feiertagen: https://wetter-badkoenig.de', '',
    '#FroheWeihnachten #BadKönig #Odenwald #Wetterstation #Weihnachten'])
TEXT_KARTE = '\n'.join(['🎄✨ Frohe Weihnachten und schöne Feiertage! ✨🎄', '',
    'Das wünschen euch Max und die Private Wetterstation Bad König. Genießt den Heiligabend mit euren Liebsten!', '',
    'Danke, dass ihr jeden Tag dabei seid. ❤️', '', '👉 https://wetter-badkoenig.de', '',
    '#FroheWeihnachten #Heiligabend #BadKönig #Odenwald #Wetterstation'])


def merk():
    try: return json.load(open(s.MERK, encoding='utf-8'))
    except Exception: return {}


def push(text):
    top = os.environ.get('NTFY_TOPIC')
    if not top: return
    try: urllib.request.urlopen(urllib.request.Request('https://ntfy.sh/' + top, data=text.encode(), headers={'Title': 'Weihnachtsgruss', 'Tags': 'christmas_tree'}), timeout=20)
    except Exception: pass


def main():
    if TEIL not in ('video', 'karte'): raise SystemExit('Aufruf: weihnachtsgruss_post.py video|karte')
    jetzt = dt.datetime.now(s.TZ)
    if jetzt.date().isoformat() != TAG: print('Heute ist nicht der 24.12.2026 – nichts gepostet.'); return
    key = 'weihnachtsgruss_' + TEIL
    if merk().get(key): print('Schon gepostet (%s) – Ende.' % merk()[key]); return
    s.seiten_token(); os.environ['IG_AUTO'] = ''
    erg = {}
    if TEIL == 'video':
        datei = 'weihnachtsgruss.mp4'
        erg['Facebook'] = n.fb_beitrag(datei, TEXT_VIDEO, True)
        erg['Instagram'] = s.instagram(datei, TEXT_VIDEO, video=True)
        try:
            import youtube_upload
            titel = 'Frohe Weihnachten aus Bad König! 🎄 Max und die Wetterstation wünschen ein schönes Fest'
            vid = youtube_upload.hochladen(datei, titel, s.yt_text(TEXT_VIDEO), kategorie='22')
            erg['YouTube'] = bool(vid)
            s.YT_LOG.append(dict(art='weihnachtsgruss', zeit=jetzt.isoformat(timespec='minutes'), titel=titel[:100], id=vid, ok=bool(vid),
                                 fehler=None if vid else (youtube_upload.FEHLER or 'Upload fehlgeschlagen')))
        except Exception as e: print('YouTube-Fehler:', e); erg['YouTube'] = False
    else:
        datei = 'weihnachtskarte.jpg'
        erg['Facebook'] = n.fb_beitrag(datei, TEXT_KARTE, False)
        erg['Instagram'] = s.instagram(datei, TEXT_KARTE)
    M = merk()
    if any(erg.values()): M[key] = jetzt.isoformat(timespec='minutes')
    if s.YT_LOG: M['youtube'] = (s.YT_LOG[::-1] + (M.get('youtube') or []))[:40]
    json.dump(M, open(s.MERK, 'w', encoding='utf-8'), ensure_ascii=False)
    zeile = ', '.join('%s %s' % (k, 'ok' if v else 'FEHLER') for k, v in erg.items())
    print('Ergebnis:', zeile)
    push('Weihnachtsgruß (%s): %s' % ('Video' if TEIL == 'video' else 'Grußkarte', zeile))
    if not all(erg.values()): sys.exit(1)


if __name__ == '__main__':
    main()
