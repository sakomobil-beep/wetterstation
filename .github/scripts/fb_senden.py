#!/usr/bin/env python3
"""Postet Beiträge automatisch auf die Facebook-Seite „Private Wetterstation Bad König“
und zusätzlich auf das verknüpfte Instagram-Konto (Bild bzw. Reel; Variable IG_AUTO=aus schaltet das ab).

Gepostet wird direkt über die Facebook Graph API (Secrets FB_PAGE_TOKEN + FB_PAGE_ID).
Fehlen die Secrets, wird nichts gepostet (Beiträge bleiben zum Teilen von Hand in der Zentrale).

Aufruf:  fb_senden.py video  -> Video-Wetterbericht (fb/wetter.mp4) ab 7 Uhr, 1x pro Tag
         fb_senden.py special -> Unwetter-Special mit Max (fb/special.mp4), nur bei DWD-Stufe 3/4, 6–22 Uhr, je Special 1x
         fb_senden.py tag      -> Tagesbeitrag (fb/post.jpg + fb/post.json), höchstens 1x pro Tag (wird nicht mehr automatisch gepostet)
         fb_senden.py mittag   -> Mittagsbeitrag ab 12 Uhr (fb/mittag.jpg): Karte des Kreises mit dem Rest des Tages
         fb_senden.py abend    -> Abendvideo aus dem Studio ab 19 Uhr (fb/abendvideo.mp4), Text aus fb/abend.json; sonntags nicht
         fb_senden.py story      -> Morgen-Story (fb/story.jpg) auf Facebook + Instagram, ab 7 Uhr (seit 08.12.2026 auch Sa/So)
         fb_senden.py mittagstory -> Mittags-Story (fb/mittagstory.jpg) auf Facebook + Instagram, ab 12 Uhr
         fb_senden.py abendstory -> Abend-Story mit dem Wetter für morgen (fb/abendstory.jpg) auf Facebook + Instagram, ab 19 Uhr
         fb_senden.py glaette  -> Glätte-Karte der Gemeinden (fb/glaette.jpg) – nur von Hand über das Control Center (GLAETTE_HAND=1), 1x pro Tag
         fb_senden.py hand     -> Frost-Hinweis/Sondermeldung von Hand (fb/hand.json, hand-post.yml), Bildbeitrag oder Story (01.12.2026)
         fb_senden.py woche    -> Wochenausblick-Video (fb/woche.mp4), sonntags ab 20 Uhr, 1x pro Woche (seit 08.12.2026 gestrichen)
         fb_senden.py wochenprognose -> Wetter-Prognose der Woche als Bild (fb/wochenprognose.jpg), sonntags ab 20:30 Uhr (13.12.2026)
         fb_senden.py sonder   -> neue Sondermeldungen aus fb/sonder.json, je Lage 1x pro Tag; standardmäßig nur amtliche DWD-Warnungen
                          (Variable FB_SONDER_AUTO: amtlich | alle | aus)
Gemerkt wird in fb/gepostet.json, damit nichts doppelt erscheint."""
import json, os, sys, time, urllib.request, urllib.parse, urllib.error, datetime as dt
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Berlin')
FB = os.path.join(os.path.dirname(__file__), '..', '..', 'fb')
BASIS = 'https://wetter-badkoenig.de/fb/'
MERK = os.path.join(FB, 'gepostet.json')


def post_json(url, daten):
    req = urllib.request.Request(url, data=json.dumps(daten).encode(), headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, r.read().decode()[:300]


FB_LETZT = IG_LETZT = None   # Ergebnis des letzten Feed-Posts (für die Push-Bestätigung)
TH_LETZT = None   # True/False = letzter Feed-Post auf Threads geklappt/nicht, None = kein Threads-Versuch
YT_LOG = []   # 13.12.2026: YouTube-Uploads dieses Laufs → gepostet.json „youtube“ (Reiter ▶️ YouTube in Wetter Control)
YT_LETZT = None   # 13.12.2026: True/False = YouTube-Upload geklappt/nicht, None = kein YouTube-Versuch


def push(titel, text, prio='default', tags='white_check_mark'):
    """Handy-Push über ntfy (Secret NTFY_TOPIC) – Fehler stoppen das Posten nie."""
    global TH_LETZT, IG_LETZT, FB_LETZT, YT_LETZT
    if FB_LETZT:   # Feed-Post: Ergebnis je Plattform anhängen (19.11.2026)
        for alt in (' auf Facebook und Instagram', ' auf Facebook'): text = text.replace(alt, '')
        z = ['✅ Facebook', ('✅' if IG_LETZT else '⚠️') + ' Instagram' if IG_LETZT is not None else None,
             ('✅' if TH_LETZT else '⚠️') + ' Threads' if TH_LETZT is not None else None,
             ('✅' if YT_LETZT else '⚠️') + ' YouTube' if YT_LETZT is not None else None]
        text = text.rstrip() + '\n' + ' · '.join(x for x in z if x)
        if IG_LETZT is False or TH_LETZT is False or YT_LETZT is False: text += '\n(⚠️ = dort nicht geklappt)'
    TH_LETZT = IG_LETZT = FB_LETZT = YT_LETZT = None
    topic = os.environ.get('NTFY_TOPIC')
    if not topic: return
    try:
        req = urllib.request.Request('https://ntfy.sh/' + topic, data=text.encode('utf-8'), headers={
            'Title': titel.encode('utf-8').decode('latin-1'), 'Priority': prio, 'Tags': tags,
            'Click': 'https://www.facebook.com/profile.php?id=' + (os.environ.get('FB_PAGE_ID') or '')
            if os.environ.get('FB_PAGE_ID') else 'https://www.facebook.com/'})
        urllib.request.urlopen(req, timeout=20).read(); print('Push gesendet:', titel)
    except Exception as e: print('Push fehlgeschlagen:', e)


GRAPH = 'https://graph.facebook.com/v21.0/'


def _ig_id(tok, page):
    """Instagram-Business-Konto, das mit der Facebook-Seite verknüpft ist (wird selbst abgefragt)."""
    with urllib.request.urlopen(GRAPH + '%s?fields=instagram_business_account&access_token=%s' % (page, tok), timeout=30) as r:
        return (json.loads(r.read().decode()).get('instagram_business_account') or {}).get('id')


IG_TAGS = '#odenwald #odenwaldwetter #badkönig #wetter #odenwaldkreis #michelstadt #erbach #höchst #breuberg #wetterbericht #hessen #wettervorhersage'


def ist_live(datei, max_warten=480):   # 01.12.2026: 8 statt 4 Minuten (Mittagskarte verpasste es um 34 s)
    """Facebook/Instagram holen Bilder/Videos selbst von wetter-badkoenig.de. Erst posten, wenn dort GENAU die
    neue Datei veröffentlicht ist (sonst wird z. B. noch das alte Warnbild gepostet – Fehler vom 16.11.2026).
    Vergleich mit der lokalen Datei: Bilder per Prüfsumme, Videos per Dateigröße."""
    import hashlib
    lokal = os.path.join(FB, datei)
    if not os.path.exists(lokal): return True
    gross = os.path.getsize(lokal); video = datei.endswith('.mp4')
    soll = None if video else hashlib.sha256(open(lokal, 'rb').read()).hexdigest()
    ende = time.time() + max_warten
    while True:
        try:
            req = urllib.request.Request(BASIS + datei + '?v=' + str(int(time.time())), method='HEAD' if video else 'GET')
            with urllib.request.urlopen(req, timeout=30) as r:
                if video: ok = int(r.headers.get('Content-Length') or 0) == gross
                else: ok = hashlib.sha256(r.read()).hexdigest() == soll
            if ok: return True
        except Exception: pass
        if time.time() > ende: break
        time.sleep(20)
    print('%s ist auf der Website noch nicht in der neuen Fassung – nicht gepostet, nächster Lauf versucht es erneut.' % datei)
    push('Posten verschoben', '%s war auf der Website noch nicht aktuell. Der nächste Lauf postet es.' % datei, tags='hourglass')
    return False


def ig_text(text):
    """Instagram-Text: Hashtag-Zeilen vom Facebook-Text weg, dafür fester Instagram-Hashtag-Block."""
    z = [l for l in text.rstrip().split('\n') if not (l.strip().startswith('#') and all(w.startswith('#') for w in l.split()))]
    return ('\n'.join(z).rstrip() + '\n\n' + IG_TAGS)[:2200]


def instagram(datei, text, video=False, story=False):
    """Postet dasselbe zusätzlich auf Instagram (Bild oder Reel). Fehler stoppen Facebook nie.
    Variable IG_AUTO=aus schaltet Instagram ab."""
    if (os.environ.get('IG_AUTO') or '').lower() == 'aus': return False
    tok, page = os.environ.get('FB_PAGE_TOKEN'), os.environ.get('FB_PAGE_ID')
    if not (tok and page): return False
    try:
        ig = _ig_id(tok, page)
        if not ig: print('Instagram: kein Konto mit der Seite verknüpft – übersprungen.'); return False
        if not ist_live(datei): return False
        url = BASIS + datei + '?v=' + str(int(time.time()))
        d = {'caption': ig_text(text), 'access_token': tok}
        if story: d = {'media_type': 'STORIES', 'image_url': url, 'access_token': tok}
        elif video: d.update(media_type='REELS', video_url=url, share_to_feed='true')
        else: d['image_url'] = url
        with urllib.request.urlopen(GRAPH + ig + '/media', data=urllib.parse.urlencode(d).encode(), timeout=120) as r:
            cid = json.loads(r.read().decode())['id']
        for _ in range(60):   # Instagram verarbeitet Medien erst (Videos dauern)
            with urllib.request.urlopen(GRAPH + cid + '?fields=status_code&access_token=' + tok, timeout=30) as r:
                st = json.loads(r.read().decode()).get('status_code')
            if st == 'FINISHED': break
            if st == 'ERROR': print('Instagram: Verarbeitung fehlgeschlagen.'); return False
            time.sleep(10)
        q = urllib.parse.urlencode({'creation_id': cid, 'access_token': tok}).encode()
        with urllib.request.urlopen(GRAPH + ig + '/media_publish', data=q, timeout=60) as r:
            print('Instagram direkt:', r.status, r.read().decode()[:200])
        return True
    except urllib.error.HTTPError as e:
        print('Instagram-Fehler:', e.code, e.read().decode()[:300])
    except Exception as e:
        print('Instagram-Fehler:', e)
    return False


TH_GRAPH = 'https://graph.threads.net/v1.0/'
TH_LOG = {}   # erfolgreiche Threads-Posts dieses Laufs → gepostet.json als th_<datei> (für den Threads-Tagesplan, 19.11.2026)


def th_text(text):
    """Threads-Text: ohne Hashtag-Zeilen, höchstens 500 Zeichen (sicherheitshalber nach Bytes gekürzt), mit Link."""
    z = [l for l in text.rstrip().split('\n') if not (l.strip().startswith('#') and all(w.startswith('#') for w in l.split()))]
    t = '\n'.join(z).strip()
    zus = '\n\nwetter-badkoenig.de'
    if len((t + zus).encode('utf-8')) <= 490: return t + zus
    while len((t + '…' + zus).encode('utf-8')) > 490:
        k = max(t.rfind('. ', 0, len(t) - 1), t.rfind('\n', 0, len(t) - 1))
        t = t[:k + 1].rstrip() if k > 80 else t[:-20]
    return t + ' …' + zus


TH_AN = False   # 14.12.2026 (Kingman): Threads abgeschaltet – brachte kaum Reichweite (1 Follower, 176 Aufrufe/Monat). Wieder an: True


def th_an():
    return TH_AN and bool(os.environ.get('THREADS_TOKEN')) and (os.environ.get('TH_AUTO') or '').lower() != 'aus'


def threads(datei, text, video=False):
    """Postet dasselbe zusätzlich auf Threads (19.11.2026). Ohne Secret THREADS_TOKEN still übersprungen;
    Variable TH_AUTO=aus schaltet Threads ab. Fehler stoppen Facebook/Instagram nie."""
    tok = os.environ.get('THREADS_TOKEN')
    if not th_an(): return False
    try:
        url = BASIS + datei + '?v=' + str(int(time.time()))
        d = {'media_type': 'VIDEO' if video else 'IMAGE', ('video_url' if video else 'image_url'): url, 'text': th_text(text), 'access_token': tok}
        with urllib.request.urlopen(TH_GRAPH + 'me/threads', data=urllib.parse.urlencode(d).encode(), timeout=120) as r:
            cid = json.loads(r.read().decode())['id']
        for _ in range(60):   # Threads verarbeitet Medien erst (Videos dauern)
            time.sleep(10)
            with urllib.request.urlopen(TH_GRAPH + cid + '?fields=status,error_message&access_token=' + tok, timeout=30) as r:
                st = json.loads(r.read().decode())
            if st.get('status') == 'FINISHED': break
            if st.get('status') in ('ERROR', 'EXPIRED'): print('Threads: Verarbeitung fehlgeschlagen:', st.get('error_message')); return False
        q = urllib.parse.urlencode({'creation_id': cid, 'access_token': tok}).encode()
        with urllib.request.urlopen(TH_GRAPH + 'me/threads_publish', data=q, timeout=60) as r:
            print('Threads direkt:', r.status, r.read().decode()[:200])
        TH_LOG[os.path.splitext(os.path.basename(datei))[0]] = dt.datetime.now(TZ).isoformat(timespec='minutes')
        return True
    except urllib.error.HTTPError as e:
        print('Threads-Fehler:', e.code, e.read().decode()[:300])
    except Exception as e:
        print('Threads-Fehler:', e)
    return False


def yt_text(text):
    """Beschreibung für YouTube: Facebook-Text plus Kanal-Hinweise."""
    t = text.replace('👉 Folg uns, dann verpasst du kein Wetter aus dem Odenwald!', '👉 Abonniere den Kanal, dann verpasst du kein Wetter aus dem Odenwald!')
    if 'wetter-badkoenig.de' not in t: t += '\n\nLive-Werte & Vorhersage 👉 https://wetter-badkoenig.de'
    return t.rstrip() + '\n\nPrivate Wetterstation Bad König – gemessen in Bad König, erklärt von Max. #Shorts'


def video_senden(datei, text, yt=None):
    """yt = (Titel, Kategorie) → zusätzlich als Short auf YouTube (13.12.2026: Morgenvideo, Abendvideo, Wetterwissen)."""
    if not ist_live(datei): return False
    url = BASIS + datei + '?v=' + str(int(time.time()))
    tok, page = os.environ.get('FB_PAGE_TOKEN'), os.environ.get('FB_PAGE_ID')
    if tok and page:
        q = urllib.parse.urlencode({'file_url': url, 'description': text, 'access_token': tok}).encode()
        with urllib.request.urlopen('https://graph-video.facebook.com/v21.0/%s/videos' % page, data=q, timeout=300) as r:
            print('Facebook-Video direkt:', r.status, r.read().decode()[:200])
        global IG_LETZT, FB_LETZT
        FB_LETZT = True
        if (os.environ.get('IG_AUTO') or '').lower() != 'aus': IG_LETZT = instagram(datei, text, video=True)
        global TH_LETZT
        if th_an(): TH_LETZT = threads(datei, text, video=True)
        if yt and (os.environ.get('YT_AUTO') or '').lower() != 'aus':
            try:
                sys.path.insert(0, os.path.dirname(__file__)); import youtube_upload
                if youtube_upload.eingerichtet():
                    global YT_LETZT
                    vid = youtube_upload.hochladen(datei, yt[0], yt_text(text), kategorie=yt[1]); YT_LETZT = bool(vid)
                    YT_LOG.append(dict(art=yt[2], zeit=dt.datetime.now(TZ).isoformat(timespec='minutes'), titel=yt[0][:100], id=vid, ok=bool(vid),
                                       fehler=None if vid else (youtube_upload.FEHLER or 'Upload fehlgeschlagen')))
            except Exception as e: print('YouTube übersprungen:', e)
        try:   # live gegangenes Video zusätzlich in Google Drive ablegen (15.11.2026)
            sys.path.insert(0, os.path.dirname(__file__)); import drive_ablage; drive_ablage.ablegen(datei, text)
        except Exception as e: print('Drive-Ablage übersprungen:', e)
        return True
    print('Kein Facebook-Zugang eingerichtet (FB_PAGE_TOKEN/FB_PAGE_ID).')
    return False


def ergebnis(typ, art, ok, grund='', wo=None):
    """Rückmeldung für die Selbst-Post-Knöpfe im Control Center (01.12.2026): fb/hand-ergebnis.json."""
    try:
        json.dump(dict(typ=typ, art=art, ok=bool(ok), grund=grund, wo=wo or [], zeit=dt.datetime.now(TZ).isoformat(timespec='seconds')),
                  open(os.path.join(FB, 'hand-ergebnis.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    except Exception as e: print('Ergebnis nicht gespeichert:', e)


def feed_wo():
    return [p_ for p_, v in (('Facebook', FB_LETZT), ('Instagram', IG_LETZT), ('Threads', TH_LETZT)) if v]


def story_wo(M, key, jetzt):
    z = jetzt.isoformat(timespec='minutes')
    return [p_ for p_, k in (('Facebook', 'fb_' + key), ('Instagram', key)) if M.get(k + '_zeit') == z]


NICHT_ONLINE = 'Das Bild war auf der Website noch nicht online – bitte in ein paar Minuten nochmal drücken.'


def senden(bild, text, art):
    """bild = Dateiname in fb/, text = Beitragstext. Gibt True zurück, wenn gepostet."""
    if not ist_live(bild): return False
    url = BASIS + bild + '?v=' + str(int(time.time()))
    tok, page = os.environ.get('FB_PAGE_TOKEN'), os.environ.get('FB_PAGE_ID')
    if tok and page:
        q = urllib.parse.urlencode({'url': url, 'caption': text, 'access_token': tok}).encode()
        with urllib.request.urlopen('https://graph.facebook.com/v21.0/%s/photos' % page, data=q, timeout=60) as r:
            print('Facebook direkt:', r.status, r.read().decode()[:200])
        global IG_LETZT, FB_LETZT
        FB_LETZT = True
        if (os.environ.get('IG_AUTO') or '').lower() != 'aus': IG_LETZT = instagram(bild, text)
        global TH_LETZT
        if th_an(): TH_LETZT = threads(bild, text)
        try: sys.path.insert(0, os.path.dirname(__file__)); import drive_ablage; drive_ablage.ablegen(bild, text)   # Bild in Google Drive (15.11.2026)
        except Exception as e: print('Drive-Ablage Bild:', e)
        return True
    print('Kein Facebook-Zugang eingerichtet (FB_PAGE_TOKEN/FB_PAGE_ID) – nichts gepostet.')
    return False


def fb_story(datei):
    """Foto-Story auf der Facebook-Seite: Bild unveröffentlicht hochladen, dann als Story veröffentlichen."""
    tok, page = os.environ.get('FB_PAGE_TOKEN'), os.environ.get('FB_PAGE_ID')
    if not (tok and page): return False
    if not ist_live(datei): return False
    try:
        url = BASIS + datei + '?v=' + str(int(time.time()))
        q = urllib.parse.urlencode({'url': url, 'published': 'false', 'access_token': tok}).encode()
        with urllib.request.urlopen(GRAPH + '%s/photos' % page, data=q, timeout=60) as r:
            pid = json.loads(r.read().decode())['id']
        q = urllib.parse.urlencode({'photo_id': pid, 'access_token': tok}).encode()
        with urllib.request.urlopen(GRAPH + '%s/photo_stories' % page, data=q, timeout=60) as r:
            print('Facebook-Story direkt:', r.status, r.read().decode()[:200])
        return True
    except urllib.error.HTTPError as e:
        print('Facebook-Story-Fehler:', e.code, e.read().decode()[:300])
    except Exception as e:
        print('Facebook-Story-Fehler:', e)
    return False


TH_STORY = {'story': '🌤️ So wird der Vormittag in Bad König und im Odenwald – mehr zum Nachmittag ab 12 Uhr.',   # 05.12.2026
            'abendstory': '🌙 So wird das Wetter morgen im Odenwald.'}


def story_beide(M, key, datei, heute, jetzt, titel, text, tags):
    """Postet eine Story auf Instagram (Schlüssel key) und Facebook (Schlüssel fb_key), jede höchstens 1x pro Tag."""
    wo = []
    if M.get(key) != heute and not frisch_gepostet(key, heute):
        if instagram(datei, '', story=True):
            M[key] = heute; M[key + '_zeit'] = jetzt.isoformat(timespec='minutes'); wo.append('Instagram')
    fk = 'fb_' + key
    if M.get(fk) != heute and not frisch_gepostet(fk, heute):
        if fb_story(datei):
            M[fk] = heute; M[fk + '_zeit'] = jetzt.isoformat(timespec='minutes'); wo.append('Facebook')
    tk = 'th_' + key   # Threads kennt keine Stories: Morgen- und Abend-Story dort als Bildbeitrag (19.11.2026)
    if key in TH_STORY and th_an() and M.get(tk) != heute and not frisch_gepostet(tk, heute):
        if threads(datei, TH_STORY[key]):
            M[tk] = heute; M[tk + '_zeit'] = jetzt.isoformat(timespec='minutes'); wo.append('Threads')
    if wo:   # Bestätigung je Plattform (19.11.2026)
        plat = ['Instagram', 'Facebook'] + (['Threads'] if key in TH_STORY and th_an() else [])
        push(titel, text + '\n' + ' · '.join(('✅ ' if p_ in wo else '⚠️ ') + p_ for p_ in plat) + ('\n(⚠️ = dort nicht geklappt)' if len(wo) < len(plat) else ''), tags=tags)
        try: sys.path.insert(0, os.path.dirname(__file__)); import drive_ablage; drive_ablage.ablegen(datei, titel)   # Story in Google Drive (15.11.2026)
        except Exception as e: print('Drive-Ablage Story:', e)


def seiten_token():
    """Ist FB_PAGE_TOKEN ein Benutzer-Token, holen wir daraus den Seiten-Token (sonst 403 beim Posten)."""
    tok, page = os.environ.get('FB_PAGE_TOKEN', '').strip(), os.environ.get('FB_PAGE_ID', '').strip()
    if not tok or not page: return
    try:
        with urllib.request.urlopen(GRAPH + '%s?fields=access_token&access_token=%s' % (page, tok), timeout=30) as r:
            pt = json.load(r).get('access_token')
        if pt and pt != tok:
            os.environ['FB_PAGE_TOKEN'] = pt
            print('Seiten-Token aus Benutzer-Token geholt.')
    except Exception as e:
        print('Seiten-Token nicht ermittelt (nutze Token wie hinterlegt):', e)


def frisch_gepostet(schluessel, heute):
    """Prüft direkt vor dem Posten den aktuellen Stand von fb/gepostet.json bei GitHub.
    Verhindert Doppelposts, wenn zwei Läufe (Zeitplan + cron-job.org-Weckruf) fast gleichzeitig starten:
    ein wartender Lauf arbeitet sonst mit dem alten Stand vom Startzeitpunkt."""
    import subprocess
    try:
        subprocess.run(['git', 'fetch', '-q', 'origin'], timeout=60, check=True)
        ref = subprocess.run(['git', 'rev-parse', '--abbrev-ref', 'origin/HEAD'], capture_output=True, text=True).stdout.strip() or 'origin/main'
        aktuell = json.loads(subprocess.run(['git', 'show', ref + ':fb/gepostet.json'], capture_output=True, text=True, timeout=30).stdout or '{}')
        if aktuell.get(schluessel) == heute:
            print('Schon von einem anderen Lauf gepostet (%s) – übersprungen.' % schluessel); return True
    except Exception as e:
        print('Frischer Stand nicht prüfbar:', e)
    return False


def abends_gebaut(j, jetzt, ab=18):
    """True, wenn der Beitrag heute am Abend (ab 18 Uhr Ortszeit) und nicht als Probe gebaut wurde (18.11.2026).
    Sonst könnte ein morgens von Hand erstelltes Probe-Abendvideo oder eine nach einer Code-Änderung neu gebaute
    Abend-Story um 19 Uhr gepostet werden, wenn der frische Bau ausfällt oder der Weckruf zu spät kommt."""
    if j.get('probe'): return False
    try:
        e = dt.datetime.fromisoformat(j['erstellt'])
        if e.tzinfo is None: e = e.replace(tzinfo=TZ)
        e = e.astimezone(TZ)
        return e.date() == jetzt.date() and e.hour >= ab
    except Exception:
        return False


def uw_merken(M, merk):
    """Warnungen als erledigt eintragen (18.11.2026) – erst nach erfolgreichem Posten. Gedächtnis von unwetter_check.py."""
    if not merk: return
    U = M.get('uw_merk') if isinstance(M.get('uw_merk'), dict) else None
    if U is None:   # erster Lauf: bisheriges Gedächtnis aus fb/uw_gemeldet.json übernehmen
        try: U = json.load(open(os.path.join(FB, 'uw_gemeldet.json'), encoding='utf-8'))
        except Exception: U = {}
    jetzt = dt.datetime.now(TZ).isoformat()
    U = {k: v for k, v in U.items() if isinstance(v, dict) and v.get('bis', '') >= jetzt}
    for k, v in merk.items():
        alt = U.get(k) or {}
        U[k] = {'stufe': max(alt.get('stufe', 0), v.get('stufe', 0)), 'bis': max(alt.get('bis', ''), v.get('bis', ''))}
    M['uw_merk'] = U


def main():
    seiten_token()
    modus = sys.argv[1] if len(sys.argv) > 1 else 'tag'
    if modus == 'pushtest':
        push('Wetterstation verbunden', 'Ab jetzt bekommst du eine Nachricht, sobald etwas automatisch auf Facebook gepostet wurde 👍'); return
    heute = dt.datetime.now(TZ).date().isoformat()
    try: M = json.load(open(MERK, encoding='utf-8'))
    except Exception: M = {}
    if modus == 'tag':
        j = json.load(open(os.path.join(FB, 'post.json'), encoding='utf-8'))
        if not j.get('erstellt', '').startswith(heute): print('Tagesbeitrag ist nicht von heute – übersprungen.'); return
        if M.get('tag') == heute: print('Tagesbeitrag heute schon gepostet.'); return
        # warten, bis GitHub Pages das neue Bild ausliefert (sonst holt Facebook das alte)
        time.sleep(int(os.environ.get('FB_WARTEN', '90')))
        if frisch_gepostet('tag', heute): return
        if senden('post.jpg', j['text'], 'tag'): M['tag'] = heute
    elif modus == 'abend':   # Abendvideo aus dem Studio, täglich ab 19 Uhr (seit 08.12.2026 auch sonntags, Wochenausblick gestrichen); der ausführliche Abendtext ist die Beschreibung
        jetzt = dt.datetime.now(TZ)
        if jetzt.hour < 19: print('Abendvideo erst ab 19 Uhr.'); return
        j = json.load(open(os.path.join(FB, 'abend.json'), encoding='utf-8'))
        if not j.get('erstellt', '').startswith(heute): print('Abendtext ist nicht von heute – übersprungen.'); return
        try: v = json.load(open(os.path.join(FB, 'abendvideo.json'), encoding='utf-8'))
        except Exception: print('Kein Abendvideo vorhanden.'); return
        if v.get('datum') != heute: print('Abendvideo ist nicht von heute.'); return
        if not abends_gebaut(v, jetzt): print('Abendvideo ist eine Probe oder nicht von heute Abend – wird nicht gepostet.'); return
        if M.get('abend') == heute: print('Abendvideo heute schon gepostet.'); return
        time.sleep(int(os.environ.get('FB_WARTEN', '90')))
        if frisch_gepostet('abend', heute): return
        tg = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']; mo = dt.date.fromisoformat(heute) + dt.timedelta(days=1)
        if video_senden('abendvideo.mp4', j['text'].rstrip() + ' #Wettervideo',
                        yt=('Wetter für morgen (%s, %d.%d.) – Bad König & Odenwald | Max am Abend' % (tg[mo.weekday()], mo.day, mo.month), '22', 'abend')):
            M['abend'] = heute; M['abend_zeit'] = jetzt.isoformat(timespec='minutes')
            push('Abendvideo gepostet', 'Max aus dem Studio ist jetzt auf Facebook und Instagram online.', tags='crescent_moon,movie_camera')
    elif modus == 'video':
        jetzt = dt.datetime.now(TZ)
        ab = 7   # 08.12.2026: auch am Wochenende ab 7 Uhr
        if jetzt.hour < ab: print('Vor %d Uhr – Video kommt später.' % ab); return
        j = json.load(open(os.path.join(FB, 'wetter.json'), encoding='utf-8'))
        if j.get('datum') != heute: print('Video ist nicht von heute.'); return
        if M.get('video') == heute: print('Video heute schon gepostet.'); return
        try: zeilen = json.load(open(os.path.join(FB, 'post.json'), encoding='utf-8'))['text'].split('\n')[1:]
        except Exception: zeilen = ['', 'Live-Werte & Vorhersage 👉 https://wetter-badkoenig.de', '#BadKönig #Odenwald #Wetter']
        time.sleep(int(os.environ.get('FB_WARTEN', '90')))   # warten, bis GitHub Pages das frisch erstellte Video ausliefert
        if frisch_gepostet('video', heute): return
        d = dt.date.fromisoformat(heute)
        tage = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']
        kopf = ('⚠️ Wetter-Special' if j.get('special') else '🎬 Morgenausblick: Euer Odenwald-Wetter') + ' für %s, %d.%d. – mit Max, eurem Wettersprecher!' % (tage[d.weekday()], d.day, d.month)
        if j.get('frage'): kopf += '\n\n💬 ' + j['frage']   # Frage an die Zuschauer – bringt Kommentare
        kopf += '\n👉 Folg uns, dann verpasst du kein Wetter aus dem Odenwald!'
        yt_t = ('⚠️ Wetter-Special' if j.get('special') else 'Wetter heute') + ' – Bad König & Odenwald, %s %d.%d. | Max am Morgen' % (tage[d.weekday()], d.day, d.month)
        if video_senden('wetter.mp4', '\n'.join([kopf] + zeilen).strip() + ' #Wettervideo', yt=(yt_t, '22', 'video')):
            M['video'] = heute; M['video_zeit'] = jetzt.isoformat(timespec='minutes'); push('Wettervideo gepostet', kopf + '\nMax ist jetzt auf Facebook online.', tags='movie_camera,white_check_mark')
    elif modus == 'story':   # Facebook + Instagram: Story mit dem Wetter von heute, zusammen mit dem Morgenvideo
        jetzt = dt.datetime.now(TZ); ab = 7   # 08.12.2026: täglich 7 Uhr
        if jetzt.hour < ab: print('Vor %d Uhr – Story kommt später.' % ab); return
        if jetzt.hour >= 11: print('Story nur morgens (bis 11 Uhr).'); return
        try: j = json.load(open(os.path.join(FB, 'story.json'), encoding='utf-8'))
        except Exception: print('Keine Story vorhanden.'); return
        if j.get('datum') != heute: print('Story ist nicht von heute.'); return
        if M.get('story') == heute and M.get('fb_story') == heute: print('Story heute schon gepostet.'); return
        time.sleep(int(os.environ.get('FB_WARTEN', '90')))
        story_beide(M, 'story', 'story.jpg', heute, jetzt, 'Morgen-Story gepostet', 'Die Morgen-Story mit dem Wetter von heute.', 'camera,white_check_mark')
    elif modus == 'mittag':   # Mittagsbeitrag: Karte des Kreises mit dem Rest des Tages
        jetzt = dt.datetime.now(TZ)
        if jetzt.hour < 12: print('Mittagsbeitrag erst ab 12 Uhr.'); return
        if jetzt.hour >= 16: print('Zu spät für den Mittagsbeitrag.'); return
        try: j = json.load(open(os.path.join(FB, 'mittag.json'), encoding='utf-8'))
        except Exception: print('Kein Mittagsbeitrag vorhanden.'); return
        if j.get('datum') != heute: print('Mittagsbeitrag ist nicht von heute.'); return
        if M.get('mittag') == heute: print('Mittagsbeitrag heute schon gepostet.'); return
        time.sleep(int(os.environ.get('FB_WARTEN', '90')))
        if frisch_gepostet('mittag', heute): return
        if senden('mittag.jpg', j['text'], 'mittag'):
            M['mittag'] = heute; M['mittag_zeit'] = jetzt.isoformat(timespec='minutes')
            push('Mittagsbeitrag gepostet', 'Die Karte mit dem Rest des Tages ist jetzt auf Facebook und Instagram online.', tags='map,white_check_mark')
    elif modus == 'glaette':   # Glätte-Karte der Gemeinden – seit 01.12.2026 (21:30) NUR von Hand: Kingman stößt den Post im Control Center an
        # (Knopf „Glätte-Karte jetzt posten“ → glaette-karte.yml mit GLAETTE_HAND=1). Der stündliche DWD-Lauf rechnet nur noch.
        jetzt = dt.datetime.now(TZ)
        if os.environ.get('GLAETTE_HAND') != '1': print('Glätte-Karte wird nur von Hand gepostet (Control Center).'); return
        art = 'story' if os.environ.get('GLAETTE_ART') == 'story' else 'post'
        try: j = json.load(open(os.path.join(FB, 'glaette.json'), encoding='utf-8'))
        except Exception: print('Keine Glätte-Karte vorhanden.'); ergebnis('glaette', art, False, 'Keine Glätte-Karte vorhanden.'); return
        try: alter = (jetzt - dt.datetime.fromisoformat(j.get('erstellt'))).total_seconds() / 60
        except Exception: alter = 9999
        if alter > 30: print('Glätte-Karte ist nicht frisch (%d Min. alt) – nicht gepostet.' % alter); ergebnis('glaette', art, False, 'Die Karte ließ sich nicht frisch berechnen – nicht gepostet.'); return
        if art == 'story':   # 01.12.2026: Kingman wählt Bildbeitrag oder Story
            if M.get('glaettestory') == heute and M.get('fb_glaettestory') == heute: print('Glätte-Story heute schon gepostet.'); ergebnis('glaette', art, False, 'Heute schon als Story gepostet.'); return
            time.sleep(int(os.environ.get('FB_WARTEN', '90')))
            if not ist_live('glaette-story.jpg'): ergebnis('glaette', art, False, NICHT_ONLINE); return
            story_beide(M, 'glaettestory', 'glaette-story.jpg', heute, jetzt, 'Glätte-Story gepostet', 'Die Glätte-Karte als Story.', 'snowflake,map')
            wo = story_wo(M, 'glaettestory', jetzt); ergebnis('glaette', art, bool(wo), '' if wo else 'Die Story ging nirgends raus.', wo)
            json.dump(M, open(MERK, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            return
        if M.get('glaette') == heute: print('Glätte-Karte heute schon gepostet.'); ergebnis('glaette', art, False, 'Heute schon als Bildbeitrag gepostet.'); return
        time.sleep(int(os.environ.get('FB_WARTEN', '90')))
        if frisch_gepostet('glaette', heute): ergebnis('glaette', art, False, 'War gerade eben schon gepostet.'); return
        if senden('glaette.jpg', j['text'], 'glaette'):
            M['glaette'] = heute; M['glaette_zeit'] = jetzt.isoformat(timespec='minutes')
            ergebnis('glaette', art, True, '', feed_wo())
            push('Glätte-Karte gepostet', j['text'].split('\n')[2][:200] if len(j['text'].split('\n')) > 2 else 'Die Glätte-Karte ist online.', tags='snowflake,map')
        else: ergebnis('glaette', art, False, NICHT_ONLINE)
    elif modus == 'hand':   # 01.12.2026: Frost-Hinweis / Sondermeldung von Hand aus dem Control Center (hand_post.py → fb/hand.json)
        jetzt = dt.datetime.now(TZ)
        try: j = json.load(open(os.path.join(FB, 'hand.json'), encoding='utf-8'))
        except Exception: print('Kein Hand-Beitrag vorhanden.'); return
        key, art = j.get('key', ''), j.get('art', 'post')
        if j.get('abgelehnt'): print(j['abgelehnt']); ergebnis(key, art, False, j['abgelehnt']); push('Nicht gepostet', j['abgelehnt'], tags='information_source'); return
        try: alter = (jetzt - dt.datetime.fromisoformat(j.get('erstellt'))).total_seconds() / 60
        except Exception: alter = 9999
        if alter > 30: print('Hand-Beitrag ist nicht frisch – nicht gepostet.'); ergebnis(key, art, False, 'Beitrag war nicht frisch – nicht gepostet.'); return
        if art == 'story':
            if M.get(key + 'story') == heute and M.get('fb_' + key + 'story') == heute: print('Diese Story heute schon gepostet.'); ergebnis(key, art, False, 'Heute schon als Story gepostet.'); return
            time.sleep(int(os.environ.get('FB_WARTEN', '20')))
            if not ist_live(j['story']): ergebnis(key, art, False, NICHT_ONLINE); return
            story_beide(M, key + 'story', j['story'], heute, jetzt, j['titel'] + ' als Story gepostet', 'Von Hand aus dem Control Center.', 'camera')
            wo = story_wo(M, key + 'story', jetzt); ergebnis(key, art, bool(wo), '' if wo else 'Die Story ging nirgends raus.', wo)
            json.dump(M, open(MERK, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            return
        if M.get(key) == heute: print('Heute schon gepostet:', j['titel']); ergebnis(key, art, False, 'Heute schon als Bildbeitrag gepostet.'); return
        time.sleep(int(os.environ.get('FB_WARTEN', '20')))
        if frisch_gepostet(key, heute): ergebnis(key, art, False, 'War gerade eben schon gepostet.'); return
        if senden(j['bild'], j['text'], 'hand'):
            M[key] = heute; M[key + '_zeit'] = jetzt.isoformat(timespec='minutes'); M[key + '_titel'] = j['titel']
            ergebnis(key, art, True, '', feed_wo())
            push(j['titel'] + ' gepostet', j['text'].split('\n')[0][:200] + '\nVon Hand aus dem Control Center.', tags='white_check_mark')
        else: ergebnis(key, art, False, NICHT_ONLINE)
    elif modus == 'abendstory':   # Facebook + Instagram: Story mit dem Wetter von morgen, zusammen mit dem Abendvideo
        jetzt = dt.datetime.now(TZ)
        if jetzt.hour < 19: print('Vor 19 Uhr – Abend-Story kommt später.'); return
        try: j = json.load(open(os.path.join(FB, 'abendstory.json'), encoding='utf-8'))
        except Exception: print('Keine Abend-Story vorhanden.'); return
        if j.get('datum') != heute: print('Abend-Story ist nicht von heute.'); return
        if not abends_gebaut(j, jetzt): print('Abend-Story ist nicht von heute Abend – wird nicht gepostet.'); return
        if M.get('abendstory') == heute and M.get('fb_abendstory') == heute: print('Abend-Story heute schon gepostet.'); return
        time.sleep(int(os.environ.get('FB_WARTEN', '90')))
        story_beide(M, 'abendstory', 'abendstory.jpg', heute, jetzt, 'Abend-Story gepostet', 'Die Story mit dem Wetter für morgen.', 'camera,crescent_moon')
    elif modus == 'mittagstory':   # Facebook + Instagram: Mittagskarte als Story, ab 12 Uhr
        jetzt = dt.datetime.now(TZ)
        if jetzt.hour < 12: print('Mittags-Story erst ab 12 Uhr.'); return
        if jetzt.hour >= 16: print('Zu spät für die Mittags-Story.'); return
        try: j = json.load(open(os.path.join(FB, 'mittagstory.json'), encoding='utf-8'))
        except Exception: print('Keine Mittags-Story vorhanden.'); return
        if j.get('datum') != heute: print('Mittags-Story ist nicht von heute.'); return
        if M.get('mittagstory') == heute and M.get('fb_mittagstory') == heute: print('Mittags-Story heute schon gepostet.'); return
        story_beide(M, 'mittagstory', 'mittagstory.jpg', heute, jetzt, 'Mittags-Story gepostet', 'Die Mittagskarte als Story.', 'camera,map')
    elif modus == 'jahr':   # Jahresrückblick: am 30.12. ab 18 Uhr, einmal
        jetzt = dt.datetime.now(TZ)
        if not (jetzt.month == 12 and jetzt.day >= 30 and jetzt.hour >= 18): print('Jahresrückblick nur am 30.12. ab 18 Uhr.'); return
        try: j = json.load(open(os.path.join(FB, 'jahr.json'), encoding='utf-8'))
        except Exception: print('Kein Jahresrückblick vorhanden.'); return
        if j.get('jahr') != jetzt.year or not j.get('datum', '').startswith(str(jetzt.year) + '-12-3'): print('Jahresrückblick ist nicht aktuell.'); return
        if (M.get('jahr') or '')[:4] == str(jetzt.year): print('Jahresrückblick dieses Jahr schon gepostet.'); return   # 18.11.2026: einmal pro Jahr (vorher pro Tag -> wäre am 31.12. erneut gepostet worden)
        time.sleep(int(os.environ.get('FB_WARTEN', '90')))
        if frisch_gepostet('jahr', heute) or frisch_gepostet('jahr', str(jetzt.year) + '-12-30'): return
        if video_senden('jahr.mp4', j['text']):
            M['jahr'] = heute; M['jahr_zeit'] = jetzt.isoformat(timespec='minutes'); push('Jahresrückblick gepostet', 'Max mit dem Wetterjahr %d ist jetzt auf Facebook und Instagram online.' % j['jahr'], tags='fireworks,white_check_mark')
    elif modus == 'monat':   # Monatsrückblick aus dem Studio: am 1. des Monats ab 21 Uhr (seit 01.12.2026 auf Kingmans Wunsch; vorher 17 Uhr), einmal je Monat
        jetzt = dt.datetime.now(TZ)
        if jetzt.day != 1 or jetzt.hour < 21: print('Monatsrückblick nur am 1. ab 21 Uhr.'); return
        try: j = json.load(open(os.path.join(FB, 'monat.json'), encoding='utf-8'))
        except Exception: print('Kein Monatsrückblick vorhanden.'); return
        vm = (jetzt.date().replace(day=1) - dt.timedelta(days=1)).strftime('%Y-%m')
        if j.get('monat') != vm or j.get('datum') != heute: print('Monatsrückblick ist nicht aktuell.'); return
        if M.get('monat') == vm: print('Monatsrückblick schon gepostet.'); return
        try:   # 01.12.2026: Kingman kann einen späteren Postzeitpunkt festlegen (fb/halt.json, z. B. {"monat": "2026-12-01T21:00"})
            ab = json.load(open(os.path.join(FB, 'halt.json'), encoding='utf-8')).get('monat')
            if ab and jetzt.strftime('%Y-%m-%dT%H:%M') < ab: print('Monatsrückblick wird erst ab %s Uhr gepostet (Kingmans Wunsch).' % ab[11:16]); return
        except FileNotFoundError: pass
        except Exception as e: print('halt.json nicht lesbar:', e)
        time.sleep(int(os.environ.get('FB_WARTEN', '90')))
        if frisch_gepostet('monat', vm): return
        if video_senden('monat.mp4', j['text']):
            M['monat'] = vm; M['monat_zeit'] = jetzt.isoformat(timespec='minutes'); push('Monatsrückblick gepostet', 'Max mit dem Rückblick auf %s ist jetzt auf Facebook und Instagram online.' % vm, tags='calendar,white_check_mark')
    elif modus == 'wissen':   # Wetterwissen mit Max: nur wenn ausdrücklich für Autopost gebaut (z. B. Premiere), ab 15 Uhr, einmal
        jetzt = dt.datetime.now(TZ)
        try: j = json.load(open(os.path.join(FB, 'wissen.json'), encoding='utf-8'))
        except Exception: print('Kein Wetterwissen vorhanden.'); return
        if not j.get('autopost') or j.get('probe'): print('Wetterwissen wird von Hand geteilt.'); return
        if jetzt.weekday() >= 5 and not j.get('premiere'): print('Wetterwissen kommt nur Montag bis Freitag – am Wochenende kein Autopost.'); return   # 18.11.2026
        if j.get('datum') != heute or jetzt.hour < 15: print('Wetterwissen-Autopost erst am %s ab 15 Uhr.' % j.get('datum')); return
        if M.get('wissen') == heute: print('Wetterwissen heute schon gepostet.'); return
        if frisch_gepostet('wissen', heute): return
        if video_senden('wissen.mp4', j['beitrag'], yt=('Wetterwissen mit Max – Folge %s: %s' % (j.get('folge') or '', j.get('titel') or 'Wetterwissen'), '27', 'wissen')):
            M['wissen'] = heute; M['wissen_zeit'] = dt.datetime.now(TZ).isoformat(timespec='minutes')
            push('Wetterwissen gepostet', ('Die Premiere von Wetterwissen mit Max ist online!' if j.get('premiere') else 'Wetterwissen mit Max ist online.'), tags='bulb')
    elif modus == 'wochenprognose':   # 13.12.2026 (Kingman): Wetter-Prognose der Woche als Bildpost, sonntags 20:30 Uhr, FB + IG + Threads
        jetzt = dt.datetime.now(TZ)
        if jetzt.weekday() != 6 or (jetzt.hour, jetzt.minute) < (20, 30): print('Wochenprognose nur sonntags ab 20:30 Uhr.'); return
        if M.get('wochenprognose') == heute: print('Wochenprognose heute schon gepostet.'); return
        try: j = json.load(open(os.path.join(FB, 'wochenprognose.json'), encoding='utf-8'))
        except Exception: print('Keine Wochenprognose gebaut.'); return
        if j.get('datum') != heute or j.get('probe'): print('Wochenprognose ist eine Probe oder nicht von heute – wird nicht gepostet.'); return
        if frisch_gepostet('wochenprognose', heute): return
        if senden('wochenprognose.jpg', j['text'], 'wochenprognose'):
            M['wochenprognose'] = heute; M['wochenprognose_zeit'] = dt.datetime.now(TZ).isoformat(timespec='minutes')
            push('Wochenprognose gepostet', 'Die Wetter-Prognose der Woche (%s) ist jetzt auf Facebook, Instagram und Threads online.' % ' bis '.join(j.get('woche') or []), tags='calendar,white_check_mark')
    elif modus == 'woche':
        jetzt = dt.datetime.now(TZ)
        if jetzt.weekday() != 6 or jetzt.hour < 20: print('Wochenausblick nur sonntags ab 20 Uhr.'); return
        j = json.load(open(os.path.join(FB, 'woche.json'), encoding='utf-8'))
        if j.get('datum') != heute: print('Wochenausblick ist nicht von heute.'); return
        if not abends_gebaut(j, jetzt, 19): print('Wochenausblick ist eine Probe oder nicht von heute Abend – wird nicht gepostet.'); return
        if M.get('woche') == heute: print('Wochenausblick heute schon gepostet.'); return
        time.sleep(int(os.environ.get('FB_WARTEN', '90')))
        if frisch_gepostet('woche', heute): return
        txt = '\n'.join(['📅 Euer Wochenausblick für den Odenwald – mit Max, eurem Wettersprecher!', ''] +
                        ['• ' + z for z in j.get('zeilen', [])] +
                        ['', '📍 Vorhersage für den Odenwaldkreis aus mehreren Wettermodellen – Messwerte von unserer Station in Bad König.',
                         'Live-Werte & Vorhersage 👉 https://wetter-badkoenig.de', '#Odenwald #Odenwaldkreis #BadKönig #Wetter #Wochenausblick #Wettervideo'])
        if video_senden('woche.mp4', txt):
            M['woche'] = heute; M['woche_zeit'] = dt.datetime.now(TZ).isoformat(timespec='minutes'); push('Wochenausblick gepostet', 'Max mit dem Wochenausblick ist jetzt auf Facebook online.', tags='calendar,white_check_mark')
    elif modus == 'special':   # Unwetter-Special mit Max: automatisch nur bei DWD-Stufe 3/4 (15.11.2026), 6–22 Uhr
        jetzt = dt.datetime.now(TZ)
        try: j = json.load(open(os.path.join(FB, 'special.json'), encoding='utf-8'))
        except Exception: return
        hand = os.environ.get('SPECIAL_HAND') == '1'
        # 08.12.2026 (Kingman): Das Unwetter-Video mit Max wird NICHT mehr automatisch gepostet – es wird weiter gebaut und
        # liegt in der Zentrale (Max › ⚠️ Unwetter) zum Selbstposten bereit. Automatisch gehen nur Story + Warnbild raus.
        if not hand:
            if j.get('erstellt') and M.get('special_bereit') != j.get('erstellt') and j.get('stufe', 0) >= 3:
                M['special_bereit'] = j.get('erstellt')
                push('Unwetter-Video liegt bereit', 'Max hat ein Unwetter-Video gebaut – posten per Knopf in der Zentrale (Max › ⚠️ Unwetter).', tags='movie_camera')
                json.dump(M, open(MERK, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            # 14.12.2026 (Kingman): auf YouTube geht das Unwetter-Video ab Stufe 3 sofort als Short (jede Warnung nur einmal; Sicherung: höchstens 1 Std. alt)
            try:
                alt_h = (jetzt - dt.datetime.fromisoformat(j['erstellt'])).total_seconds() / 3600
            except Exception: alt_h = 99
            if (j.get('erstellt') and j.get('stufe', 0) >= 3 and not j.get('probe') and alt_h <= 1 and M.get('yt_special') != j.get('erstellt')
                    and (os.environ.get('YT_AUTO') or '').lower() != 'aus'):
                try:
                    sys.path.insert(0, os.path.dirname(__file__)); import youtube_upload
                    if youtube_upload.eingerichtet():
                        w = [x for x in (j.get('warn') or []) if x][:3]
                        kurz_ = (w[0].split(':')[0] if w else 'Unwetterwarnung').strip()
                        kurz_ = kurz_[9:] if kurz_.lower().startswith('amtliche ') else kurz_
                        kurz_ = kurz_[:1].upper() + kurz_[1:].replace('UNWETTERWARNUNG', 'Unwetterwarnung')
                        titel = ('⚠️ %s – Odenwald | Max informiert' % kurz_)[:100]
                        txt_ = '\n'.join(['⚠️ %s im Odenwald – Max erklärt, worauf ihr jetzt achten müsst!' % ('EXTREMES UNWETTER' if j.get('stufe', 0) >= 4 else 'UNWETTER'), '']
                                          + ['• ' + x for x in w] + ['', 'Amtliche Warnung des Deutschen Wetterdienstes für den Odenwaldkreis. Bitte teilt das Video, damit alle Bescheid wissen.'])
                        vid = youtube_upload.hochladen('special.mp4', titel, yt_text(txt_), kategorie='25')
                        M['yt_special'] = j.get('erstellt')
                        M['youtube'] = ([dict(art='special', zeit=jetzt.isoformat(timespec='minutes'), titel=titel, id=vid, ok=bool(vid),
                                              fehler=None if vid else (youtube_upload.FEHLER or 'Upload fehlgeschlagen'))] + (M.get('youtube') or []))[:40]
                        json.dump(M, open(MERK, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
                        push('Unwetter-Video auf YouTube' if vid else 'Unwetter-Video: YouTube fehlgeschlagen',
                             titel + ('\n✅ YouTube: https://youtube.com/shorts/%s' % vid if vid else '\n⚠️ ' + (youtube_upload.FEHLER or '')),
                             prio='high', tags='warning,arrow_forward')
                except Exception as e: print('YouTube Unwetter-Video:', e)
            print('Unwetter-Video wird nicht automatisch gepostet (Selbstpost in der Zentrale).'); return
        if not j.get('autopost') and not hand: print('Kein Unwetter-Special zum Posten.'); return
        if hand and M.get('special_erstellt') == j.get('erstellt'): print('Schon gepostet.'); ergebnis('special', 'post', False, 'Dieses Unwetter-Video ist schon gepostet.'); return
        try:   # 18.11.2026: höchstens 3 Stunden alt (wie die Warn-Story) – vorher zählte nur das Datum, ein Special vom Vortag konnte noch rausgehen
            if (jetzt - dt.datetime.fromisoformat(j['erstellt'])).total_seconds() > (24 if hand else 3) * 3600:
                print('Unwetter-Special ist zu alt – wird nicht mehr gepostet.'); 
                if hand: ergebnis('special', 'post', False, 'Das Video ist älter als 24 Stunden – bitte neu erstellen.')
                return
        except Exception: print('Unwetter-Special ohne gültige Erstellzeit – übersprungen.'); return
        if M.get('special_erstellt') == j.get('erstellt'): print('Unwetter-Special schon gepostet.'); return
        try: u3 = json.load(open(os.path.join(FB, 'uw3.json'), encoding='utf-8'))
        except Exception: u3 = {}
        time.sleep(int(os.environ.get('FB_WARTEN', '90')))
        if frisch_gepostet('special_erstellt', j.get('erstellt')): return
        stufe = 'EXTREMES UNWETTER' if j.get('stufe', 0) >= 4 else 'UNWETTER'
        txt = '\n'.join(['⚠️ %s im Odenwald – Max erklärt, worauf ihr jetzt achten müsst!' % stufe, ''] +
                        ['• ' + w for w in (j.get('warn') or [])[:3]] +
                        ['', 'Amtliche Warnung des Deutschen Wetterdienstes für den Odenwaldkreis. Bitte teilt das Video, damit alle Bescheid wissen.',
                         'Live-Werte & Radar 👉 https://wetter-badkoenig.de', '#Odenwald #Odenwaldkreis #BadKönig #Unwetter #Wetterwarnung #Wettervideo'])
        if video_senden('special.mp4', txt):
            M['special_erstellt'] = j.get('erstellt'); M['special'] = heute; M['special_zeit'] = jetzt.isoformat(timespec='minutes')
            if hand: ergebnis('special', 'post', True, '', feed_wo())
            uw_merken(M, u3.get('merk'))
            if M.get('uw3_erstellt') and M.get('uw3_erstellt') == u3.get('erstellt'): print('Unwetter-Story ist schon vorab gepostet.')
            elif os.path.exists(os.path.join(FB, 'special-story.jpg')):   # Story mit Warnung, Zeitraum und DWD-Hinweisen (15.11.2026)
                story_beide(M, 'special_story', 'special-story.jpg', j.get('erstellt'), jetzt, 'Unwetter-Story gepostet', 'Story zur Unwetterwarnung.', 'warning')
                if M.get('uw3_threads') != u3.get('erstellt') and threads('special-story.jpg', '⚠️ Unwetterwarnung für den Odenwald: ' + '; '.join((j.get('warn') or [])[:2]) + '.'): M['uw3_threads'] = u3.get('erstellt')   # 19.11.2026
            push('Unwetter-Special gepostet', 'Max warnt jetzt auf Facebook und Instagram: ' + '; '.join((j.get('warn') or [])[:2]), prio='high', tags='warning,movie_camera')
        elif hand: ergebnis('special', 'post', False, NICHT_ONLINE)
    elif modus == 'uw3story':   # DWD-Stufe 3/4: Story sofort, das Video mit Max folgt (18.11.2026)
        jetzt = dt.datetime.now(TZ)
        try: j = json.load(open(os.path.join(FB, 'uw3.json'), encoding='utf-8'))
        except Exception: return
        if M.get('uw3_erstellt') == j.get('erstellt'): return
        if (jetzt - dt.datetime.fromisoformat(j['erstellt'])).total_seconds() > 3 * 3600: return
        story_beide(M, 'uw3_story', 'special-story.jpg', j.get('erstellt'), jetzt, 'Unwetter-Story gepostet', 'UNWETTER: ' + '; '.join(j.get('warn', [])[:2]) + '.', 'warning')
        if os.path.exists(os.path.join(FB, 'special-post.jpg')) and j.get('text') and M.get('uw3_post') != j.get('erstellt'):   # 08.12.2026: zusätzlich als Bildbeitrag (FB + IG)
            try:
                if senden('special-post.jpg', j['text'], 'uw3'): M['uw3_post'] = j.get('erstellt'); M['uw3_post_zeit'] = jetzt.isoformat(timespec='minutes')
            except Exception as e: print('Unwetter-Bildbeitrag nicht gepostet:', e)
        if M.get('uw3_threads') != j.get('erstellt'):   # Threads kennt keine Stories → Unwetter-Story als Bildpost (19.11.2026)
            if threads('special-story.jpg', '⚠️ UNWETTER im Odenwald: ' + '; '.join(j.get('warn', [])[:2]) + '.'): M['uw3_threads'] = j.get('erstellt')
        if M.get('uw3_story') == j.get('erstellt') or M.get('fb_uw3_story') == j.get('erstellt'):
            M['uw3_erstellt'] = j.get('erstellt'); uw_merken(M, j.get('merk'))
            if not str(M.get('special_zeit', '')).startswith(jetzt.date().isoformat()): M['special_zeit'] = jetzt.isoformat(timespec='minutes')   # Tagesplan der Zentrale
    elif modus == 'warnstory':   # DWD-Stufe 2: nur Story (FB + IG), rund um die Uhr (15.11.2026)
        jetzt = dt.datetime.now(TZ)
        try: j = json.load(open(os.path.join(FB, 'warn2.json'), encoding='utf-8'))
        except Exception: return
        if M.get('warn2_erstellt') == j.get('erstellt'): return
        if (jetzt - dt.datetime.fromisoformat(j['erstellt'])).total_seconds() > 3 * 3600: return
        story_beide(M, 'warn2_story', 'warn2-story.jpg', j.get('erstellt'), jetzt, 'Warn-Story gepostet', 'DWD-Warnung: ' + '; '.join(j.get('warn', [])[:2]) + '.', 'warning')
        if os.path.exists(os.path.join(FB, 'warn2-post.jpg')) and j.get('text') and M.get('warn2_post') != j.get('erstellt'):   # zusätzlich als Beitrag (15.11.2026)
            try:
                if senden('warn2-post.jpg', j['text'], 'warn2'): M['warn2_post'] = j.get('erstellt'); M['warn2_post_zeit'] = jetzt.isoformat(timespec='minutes')
            except Exception as e: print('Warn-Beitrag nicht gepostet:', e)
        if not os.path.exists(os.path.join(FB, 'warn2-post.jpg')) and M.get('warn2_threads') != j.get('erstellt'):   # Threads kennt keine Stories → Bildbeitrag (19.11.2026)
            if threads('warn2-story.jpg', j.get('text') or ('⚠️ DWD-Warnung für den Odenwaldkreis: ' + '; '.join(j.get('warn', [])[:2]) + '.')): M['warn2_threads'] = j.get('erstellt')
        if M.get('warn2_story') == j.get('erstellt') or M.get('fb_warn2_story') == j.get('erstellt'):
            M['warn2_erstellt'] = j.get('erstellt'); M['warn2_zeit'] = jetzt.isoformat(timespec='minutes'); M['warn2_titel'] = '; '.join(j.get('warn', [])[:2])
            uw_merken(M, j.get('merk'))   # erst jetzt als erledigt merken (18.11.2026)
    elif modus == 'pegelstory':   # 10.12.2026 (Kingman): Mümling-Meldestufe → Story (FB + IG) + Bildpost (FB, IG, Threads), rund um die Uhr
        jetzt = dt.datetime.now(TZ)
        try: j = json.load(open(os.path.join(FB, 'pegel.json'), encoding='utf-8'))
        except Exception: return
        if M.get('pegel_erstellt') == j.get('erstellt'): return
        if (jetzt - dt.datetime.fromisoformat(j['erstellt'])).total_seconds() > 3 * 3600: print('Hochwasser-Info zu alt – nicht gepostet.'); return
        story_beide(M, 'pegel_story', 'pegel-story.jpg', j.get('erstellt'), jetzt, 'Hochwasser-Story gepostet', j.get('titel', 'Mümling-Pegel') + '.', 'ocean')
        if M.get('pegel_post') != j.get('erstellt'):
            try:
                if senden('pegel-post.jpg', j['text'], 'pegel'): M['pegel_post'] = j.get('erstellt'); M['pegel_post_zeit'] = jetzt.isoformat(timespec='minutes')
            except Exception as e: print('Hochwasser-Bildpost nicht gepostet:', e)
        if M.get('pegel_post') == j.get('erstellt') and (M.get('pegel_story') == j.get('erstellt') or M.get('fb_pegel_story') == j.get('erstellt')):
            M['pegel_erstellt'] = j.get('erstellt'); M['pegel_zeit'] = jetzt.isoformat(timespec='minutes'); M['pegel_titel'] = j.get('titel', '')
            push('Hochwasser-Info gepostet', j['text'].split('\n')[0][:200] + '\nStory + Bildpost sind online.', prio='high', tags='ocean,white_check_mark')
    elif modus == 'youtube':   # 13.12.2026: ein Video nur auf YouTube (nach)reichen – Ablauf „YouTube nachreichen“ (art = video | abend | wissen)
        art = sys.argv[2] if len(sys.argv) > 2 else 'abend'
        sys.path.insert(0, os.path.dirname(__file__)); import youtube_upload
        tg = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']; d = dt.date.fromisoformat(heute)
        if art == 'abend':
            mo = d + dt.timedelta(days=1); datei = 'abendvideo.mp4'; kat = '22'
            titel = 'Wetter für morgen (%s, %d.%d.) – Bad König & Odenwald | Max am Abend' % (tg[mo.weekday()], mo.day, mo.month)
            text = json.load(open(os.path.join(FB, 'abend.json'), encoding='utf-8'))['text'].rstrip() + ' #Wettervideo'
        elif art == 'wissen':
            j = json.load(open(os.path.join(FB, 'wissen.json'), encoding='utf-8')); datei = 'wissen.mp4'; kat = '27'; text = j['beitrag']
            titel = 'Wetterwissen mit Max – Folge %s: %s' % (j.get('folge') or '', j.get('titel') or 'Wetterwissen')
        else:
            datei = 'wetter.mp4'; kat = '22'; art = 'video'
            titel = 'Wetter heute – Bad König & Odenwald, %s %d.%d. | Max am Morgen' % (tg[d.weekday()], d.day, d.month)
            try: text = json.load(open(os.path.join(FB, 'post.json'), encoding='utf-8'))['text']
            except Exception: text = 'Euer Odenwald-Wetter mit Max.'
        vid = youtube_upload.hochladen(datei, titel, yt_text(text), kategorie=kat)
        YT_LOG.append(dict(art=art, zeit=dt.datetime.now(TZ).isoformat(timespec='minutes'), titel=titel[:100], id=vid, ok=bool(vid),
                           fehler=None if vid else (youtube_upload.FEHLER or 'Upload fehlgeschlagen')))
        push('YouTube nachgereicht' if vid else 'YouTube-Upload fehlgeschlagen', titel + ('\n✅ YouTube: https://youtube.com/shorts/%s' % vid if vid else '\n⚠️ ' + (youtube_upload.FEHLER or '')),
             prio='default' if vid else 'high', tags='arrow_forward' if vid else 'warning')
    elif modus == 'merkfehler':   # Merkzettel ließ sich nicht speichern (16.11.2026)
        push('Merkzettel nicht gespeichert', 'Facebook-Merkzettel konnte nicht gesichert werden – bitte prüfen, es droht ein Doppelpost.', prio='high', tags='warning')
        return
    elif modus == 'sonder':
        modus_s = os.environ.get('FB_SONDER_AUTO') or 'aus'   # seit 15.11.2026 aus: Warnungen laufen über Warn-Story (Stufe 2) bzw. Unwetter-Special (3/4) | amtlich | alle
        if modus_s == 'aus': print('Sondermeldungen werden von Hand geteilt.'); return
        try: j = json.load(open(os.path.join(FB, 'sonder.json'), encoding='utf-8'))
        except Exception: return
        neu = [m for m in j.get('meldungen', []) if M.get('sonder-' + m['typ']) != heute and (m.get('amtlich') or modus_s == 'alle')]
        if neu: time.sleep(int(os.environ.get('FB_WARTEN', '90')))
        neu = [m for m in neu if not frisch_gepostet('sonder-' + m['typ'], heute)]
        for m in neu:
            if senden(m['bild'], m['text'], 'sonder'):
                M['sonder-' + m['typ']] = heute; M['sonder_zeit'] = dt.datetime.now(TZ).isoformat(timespec='minutes')
                M['sonder-' + m['typ'] + '_zeit'] = M['sonder_zeit']   # je Warnart, für den Tagesplan der Zentrale (15.11.2026)
                M['sonder-' + m['typ'] + '_titel'] = (m.get('emoji', '⚠️') + ' ' + m.get('titel', m['typ'])).strip()
                push('Sondermeldung gepostet', m['text'].split('\n')[0][:200] + '\nAutomatisch auf Facebook veröffentlicht.',
                     prio='high' if m.get('amtlich') else 'default', tags='warning,white_check_mark')
    for _k, _z in TH_LOG.items(): M['th_' + _k] = _z[:10]; M['th_' + _k + '_zeit'] = _z
    if YT_LOG: M['youtube'] = (YT_LOG[::-1] + (M.get('youtube') or []))[:40]
    json.dump(M, open(MERK, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
