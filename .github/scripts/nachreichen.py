"""Selbst posten / nachreichen (04.12.2026, Kingman: „dass ich Bilder, Stories und Videos selber posten kann, falls was hängen geblieben ist“).

Aufruf (Ablauf „Selbst posten (Wetter Control)“, nachreichen.yml):
    python nachreichen.py <datei in fb/> <ziele: fb,ig,th> [text]
Die Art ergibt sich aus der Datei: *.mp4 = Video (Facebook-Video, Instagram-Reel, Threads-Video),
*story*.jpg = Story (Facebook-Story, Instagram-Story, auf Threads als Bild), sonst Bildbeitrag.
Der Text kommt aus der passenden JSON in fb/ (wie beim automatischen Posten), außer es wird ein eigener Text übergeben.
Erfolgreiche Posts werden in fb/gepostet.json vermerkt (wenn der Inhalt von heute ist), damit der Automatik-Lauf nicht doppelt postet.
Ergebnis je Plattform -> fb/nachreichen-ergebnis.json.
"""
import datetime as dt, json, os, sys, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
import fb_senden as s

FB = os.path.join(os.path.dirname(__file__), '..', '..', 'fb')
TZ = s.TZ
TAGE = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']

# Datei -> (Name, JSON mit Datum, Merkzettel-Schlüssel)
KATALOG = {
    'wetter.mp4': ('Morgenvideo', 'wetter.json', 'video'),
    'abendvideo.mp4': ('Abendvideo', 'abendvideo.json', 'abend'),
    'wissen.mp4': ('Wetterwissen', 'wissen.json', 'wissen'),
    'woche.mp4': ('Wochenausblick', 'woche.json', 'woche'),
    'mittag.jpg': ('Mittagskarte', 'mittag.json', 'mittag'),
    'glaette.jpg': ('Glätte-Karte', 'glaette.json', 'glaette'),
    'warn2-post.jpg': ('DWD-Warnung', 'warn2.json', None),
    'story.jpg': ('Morgen-Story', 'story.json', 'story'),
    'mittagstory.jpg': ('Mittags-Story', 'mittagstory.json', 'mittagstory'),
    'abendstory.jpg': ('Abend-Story', 'abendstory.json', 'abendstory'),
}


def lade(n):
    try: return json.load(open(os.path.join(FB, n), encoding='utf-8'))
    except Exception: return {}


def text_fuer(datei):
    """Gleicher Text wie beim automatischen Posten."""
    if datei == 'wetter.mp4':
        j = lade('wetter.json'); d = dt.date.fromisoformat(j.get('datum') or dt.date.today().isoformat())
        try: zeilen = lade('post.json')['text'].split('\n')[1:]
        except Exception: zeilen = ['', 'Live-Werte & Vorhersage 👉 https://wetter-badkoenig.de', '#BadKönig #Odenwald #Wetter']
        kopf = ('⚠️ Wetter-Special' if j.get('special') else '🎬 Morgenausblick: Euer Odenwald-Wetter') + ' für %s, %d.%d. – mit Max, eurem Wettersprecher!' % (TAGE[d.weekday()], d.day, d.month)
        if j.get('frage'): kopf += '\n\n💬 ' + j['frage']
        kopf += '\n👉 Folg uns, dann verpasst du kein Wetter aus dem Odenwald!'
        return '\n'.join([kopf] + zeilen).strip() + ' #Wettervideo'
    if datei == 'abendvideo.mp4': return (lade('abend.json').get('text') or '').rstrip() + ' #Wettervideo'
    if datei == 'wissen.mp4': return lade('wissen.json').get('beitrag') or ''
    if datei == 'woche.mp4':
        return '\n'.join(['📅 Euer Wochenausblick für den Odenwald – mit Max, eurem Wettersprecher!', ''] + ['• ' + z for z in lade('woche.json').get('zeilen', [])] +
                         ['', '📍 Vorhersage für den Odenwaldkreis aus mehreren Wettermodellen – Messwerte von unserer Station in Bad König.',
                          'Live-Werte & Vorhersage 👉 https://wetter-badkoenig.de', '#Odenwald #Odenwaldkreis #BadKönig #Wetter #Wochenausblick #Wettervideo'])
    if datei in ('story.jpg', 'mittagstory.jpg', 'abendstory.jpg'):
        return s.TH_STORY.get(datei[:-4], '🌤️ Das Wetter im Odenwald.') + '\nLive-Werte & Vorhersage 👉 https://wetter-badkoenig.de'
    return lade(KATALOG[datei][1]).get('text') or ''


def fb_beitrag(datei, text, video):
    tok, page = os.environ.get('FB_PAGE_TOKEN'), os.environ.get('FB_PAGE_ID')
    if not (tok and page) or not s.ist_live(datei): return False
    url = s.BASIS + datei + '?v=' + str(int(dt.datetime.now().timestamp()))
    try:
        if video:
            q = urllib.parse.urlencode({'file_url': url, 'description': text, 'access_token': tok}).encode()
            u = 'https://graph-video.facebook.com/v21.0/%s/videos' % page
        else:
            q = urllib.parse.urlencode({'url': url, 'caption': text, 'access_token': tok}).encode()
            u = 'https://graph.facebook.com/v21.0/%s/photos' % page
        with urllib.request.urlopen(u, data=q, timeout=300) as r:
            print('Facebook:', r.status, r.read().decode()[:200])
        return True
    except urllib.error.HTTPError as e: print('Facebook-Fehler:', e.code, e.read().decode()[:300])
    except Exception as e: print('Facebook-Fehler:', e)
    return False


def main():
    datei = sys.argv[1].strip(); ziele = {z.strip() for z in (sys.argv[2] if len(sys.argv) > 2 else 'fb,ig,th').split(',') if z.strip()}
    eigen = (sys.argv[3] if len(sys.argv) > 3 else '').strip()
    if datei not in KATALOG: raise SystemExit('Unbekannte Datei: %s' % datei)
    name, js, key = KATALOG[datei]
    video = datei.endswith('.mp4'); story = 'story' in datei
    text = eigen or text_fuer(datei)
    s.seiten_token()
    os.environ['IG_AUTO'] = ''   # beim Selbst-Posten bestimmt Kingman die Plattformen
    erg = {}
    if 'fb' in ziele: erg['Facebook'] = s.fb_story(datei) if story else fb_beitrag(datei, text, video)
    if 'ig' in ziele: erg['Instagram'] = s.instagram(datei, text, video=video, story=story)
    if 'th' in ziele and s.th_an(): erg['Threads'] = s.threads(datei, text, video=video)   # 14.12.2026: Threads abgeschaltet
    YT_ART = {'wetter.mp4': 'video', 'abendvideo.mp4': 'abend', 'wissen.mp4': 'wissen'}
    if 'yt' in ziele and datei in YT_ART:   # 14.12.2026: YouTube statt Threads (nur Morgenvideo, Abendvideo, Wetterwissen)
        import youtube_upload
        tg = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']; d = dt.datetime.now(TZ).date(); art = YT_ART[datei]
        if art == 'abend': mo = d + dt.timedelta(days=1); titel = 'Wetter für morgen (%s, %d.%d.) – Bad König & Odenwald | Max am Abend' % (tg[mo.weekday()], mo.day, mo.month)
        elif art == 'wissen': w = lade('wissen.json'); titel = 'Wetterwissen mit Max – Folge %s: %s' % (w.get('folge') or '', w.get('titel') or 'Wetterwissen')
        else: titel = 'Wetter heute – Bad König & Odenwald, %s %d.%d. | Max am Morgen' % (tg[d.weekday()], d.day, d.month)
        vid = youtube_upload.hochladen(datei, titel, s.yt_text(text), kategorie='27' if art == 'wissen' else '22')
        erg['YouTube'] = bool(vid)
        s.YT_LOG.append(dict(art=art, zeit=dt.datetime.now(TZ).isoformat(timespec='minutes'), titel=titel[:100], id=vid, ok=bool(vid),
                             fehler=None if vid else (youtube_upload.FEHLER or 'Upload fehlgeschlagen')))
    jetzt = dt.datetime.now(TZ); heute = jetzt.date().isoformat(); z = jetzt.isoformat(timespec='minutes')
    # Merkzettel: nur für Inhalte von heute (sonst würde der Automatik-Lauf morgen nichts posten)
    j = lade(js); vom = j.get('datum') or (j.get('erstellt') or '')[:10]
    if s.YT_LOG:   # YouTube-Uploads immer vermerken (Reiter ▶️ YouTube)
        try: M = json.load(open(s.MERK, encoding='utf-8'))
        except Exception: M = {}
        M['youtube'] = (s.YT_LOG[::-1] + (M.get('youtube') or []))[:40]
        json.dump(M, open(s.MERK, 'w', encoding='utf-8'), ensure_ascii=False)
    if key and vom == heute and any(erg.values()):
        try: M = json.load(open(s.MERK, encoding='utf-8'))
        except Exception: M = {}
        if story:
            if erg.get('Facebook'): M['fb_' + key] = heute; M['fb_' + key + '_zeit'] = z
            if erg.get('Instagram'): M[key] = heute; M[key + '_zeit'] = z
        elif erg.get('Facebook') or erg.get('Instagram'): M[key] = heute; M[key + '_zeit'] = z
        if erg.get('Threads'): M['th_' + datei.rsplit('.', 1)[0]] = heute; M['th_' + datei.rsplit('.', 1)[0] + '_zeit'] = z
        json.dump(M, open(s.MERK, 'w', encoding='utf-8'), ensure_ascii=False)
    json.dump(dict(datei=datei, name=name, ergebnis=erg, zeit=jetzt.isoformat(timespec='seconds')),
              open(os.path.join(FB, 'nachreichen-ergebnis.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    print('Ergebnis:', name, erg)
    ok = [p for p, v in erg.items() if v]; fehl = [p for p, v in erg.items() if not v]
    if ok: s.push('%s nachgereicht' % name, 'Gepostet auf: ' + ', '.join(ok) + ('. Nicht geklappt: ' + ', '.join(fehl) if fehl else '.'), tags='outbox_tray')
    if fehl: raise SystemExit(1)


if __name__ == '__main__':
    main()
