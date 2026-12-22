"""Wetter-Wächter, Teil 2 (17.12.2026, Kingman): feste Prüfungen alle 30 Minuten – ohne KI, nur Lesen und Melden.
Prüft: fehlgeschlagene Abläufe, hängende Abläufe (> 45 Min.), veraltete Daten (eigene Station, Odenwald-Live, Widget),
ob die Posts um 7, 12 und 19 Uhr gelaufen sind. Push über ntfy NUR bei neuen Problemen und einmal „wieder in Ordnung“.
Stationsausfälle meldet weiterhin widget_daten.py / odenwald_live.py – hier nicht doppelt.
Der Wächter ändert, startet, stoppt und postet nichts. Merkliste in waechter-stand.json (Cache, kein Commit)."""
import datetime as dt, json, os, sys, time, urllib.request
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Berlin')
REPO = os.environ.get('GITHUB_REPOSITORY', 'sakomobil-beep/wetterstation')
TOKEN = os.environ.get('GH_TOKEN', '')
BASIS = os.path.join(os.path.dirname(__file__), '..', '..')
STAND = os.environ.get('WAECHTER_STAND', 'waechter-stand.json')
jetzt = dt.datetime.now(TZ)
ANZEIGE = os.path.join(BASIS, 'data', 'waechter.json')   # 17.12.2026: für den Reiter „🛡️ Wächter“ in der Zentrale
try: A_ = json.load(open(ANZEIGE, encoding='utf-8'))
except Exception: A_ = {}


def meldung(text, status):
    M = A_.setdefault('meldungen', [])
    M.insert(0, dict(z=jetzt.isoformat(timespec='minutes'), text=text, status=status))
    del M[40:]


def anzeige_speichern():
    A_['stand'] = jetzt.isoformat(timespec='minutes')
    json.dump(A_, open(ANZEIGE, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)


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
    # 18.12.2026 (Kingman): auch das Alter jedes Ortes prüfen – am 18.12. lieferte WU ab 19 Uhr für 4 Orte nichts, die Datei war aber frisch
    try:
        Lo = json.load(open(os.path.join(BASIS, 'data', 'odenwald-live.json'), encoding='utf-8'))
        alt_o = []
        for o in Lo.get('orte', []):
            try: a_ = alter_min(dt.datetime.fromisoformat(o['zeit']))
            except Exception: continue
            if a_ > 60: alt_o.append('%s (%d Min.)' % (o['name'].replace(' i. Odw.', ''), a_))
        if len(alt_o) >= 2: P['orte-alt'] = 'Odenwald-Stationen ohne neue Werte: ' + ', '.join(alt_o) + ' – meist Verzug bei Weather Underground.'
    except Exception as e: print('Ortsalter nicht prüfbar:', e)
    # Anzeige: Posts heute, Abläufe 24 h, Alter der Live-Daten
    posts = {}
    for h in (7, 12, 19):
        soll = jetzt.replace(hour=h, minute=0, second=0, microsecond=0)
        if jetzt < soll + dt.timedelta(minutes=50): posts[str(h)] = 'wartet'
        elif 'post:%d' % h in P: posts[str(h)] = 'fehlt'
        else: posts[str(h)] = 'ok'
    A_['posts'] = posts; A_['posts_tag'] = jetzt.date().isoformat()
    try:
        seit = (jetzt - dt.timedelta(hours=24)).astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        A_['ablaeufe'] = dict(n=api('actions/runs?per_page=1&created=>=' + seit)['total_count'],
                              fehler=api('actions/runs?per_page=1&status=failure&created=>=' + seit)['total_count'])
    except Exception as e: print('Ablaufzahl nicht abrufbar:', e)
    L = {}
    for datei, feld, name in (('live.json', 'erstellt', 'Eigene Station'), ('odenwald-live.json', 'stand', 'Odenwald-Orte')):
        try: L[name] = round(alter_min(dt.datetime.fromisoformat(json.load(open(os.path.join(BASIS, 'data', datei), encoding='utf-8'))[feld])))
        except Exception: L[name] = None
    A_['live'] = L
    return P


def push(titel, text, prio='default', tags='shield'):
    topic = None if os.environ.get('OHNE_PUSH') == 'true' else os.environ.get('NTFY_TOPIC')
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
    try: alt_text = json.load(open(STAND + '.texte', encoding='utf-8'))
    except Exception: alt_text = {}
    neu = {k: v for k, v in P.items() if k not in alt}
    weg = [k for k in alt if k not in P]
    if neu: push('Wächter: %d Problem%s' % (len(neu), 'e' if len(neu) > 1 else ''), '\n'.join(neu.values()), 'high', 'warning')
    if weg and not P: push('Wächter: alles wieder in Ordnung', 'Behoben: ' + ', '.join(k.split(':', 1)[1] for k in weg), 'low', 'white_check_mark')
    for k in neu: meldung(P[k], 'offen')
    for k in weg:
        for m in A_.get('meldungen', []):
            if m['status'] == 'offen' and m['text'] == alt_text.get(k): m['status'] = 'behoben'
    V = A_.setdefault('verlauf', []); V.append(dict(z=jetzt.isoformat(timespec='minutes'), s='problem' if P else 'ok')); del V[:-48]
    A_['offen'] = list(P.values())
    stand = {k: alt.get(k, jetzt.isoformat(timespec='minutes')) for k in P}
    json.dump({k: P[k] for k in P}, open(STAND + '.texte', 'w', encoding='utf-8'), ensure_ascii=False)
    json.dump(stand, open(STAND, 'w', encoding='utf-8'), ensure_ascii=False)
    print('Wächter %s: %d Problem(e) offen, %d neu, %d behoben' % (jetzt.strftime('%H:%M'), len(P), len(neu), len(weg)))
    for v in P.values(): print(' -', v)


def nachtbilanz():
    """17.12.2026 (Kingman): 7:45 Uhr – Max' Nachtwerte vom Abendvideo gegen die gemessenen Tiefstwerte (20–8 Uhr).
    Seit 19.12.2026 jeden Morgen ein Push mit dem Vergleich der Varianten (gepostet / +Live / +Nacht-Check / +Kaltluftsee)."""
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
    zeilen, schlimm, rows = [], False, []
    for ort, v in V['orte'].items():
        t = [w[0] for k, w in (A.get(ort) or {}).items() if von <= k <= bis and w and w[0] is not None]
        if len(t) < 10: continue
        ist = min(t); dif = ist - v['tmin']
        zeilen.append('%s: gesagt %d, gemessen %.1f (%+.1f)' % (ort, v['tmin'], ist, dif))
        # 19.12.2026 (Kingman, Möglichkeit 2): was die abgeschalteten Korrekturen gesagt hätten
        lh = v.get('live_haette') or 0.0; ch = v.get('check_haette') or 0.0; kh = v.get('kls_haette')
        r_ = dict(ort=ort.replace(' i. Odw.', ''), gesagt=v['tmin'], gemessen=round(ist, 1), abw=round(dif, 1))
        if 'live_haette' in v or 'check_haette' in v or 'kls_haette' in v:
            r_['live'] = round(v['tmin'] + lh, 1); r_['check'] = round(v['tmin'] + lh + ch, 1)
            if kh is not None: r_['kls'] = round(v['tmin'] + kh, 1)
        rows.append(r_)
        if abs(dif) >= 2: schlimm = True
    print('Nachtbilanz %s:' % heute, *zeilen, sep='\n ')
    A_['nachtbilanz'] = dict(datum=heute, orte=rows)
    if schlimm:
        meldung('Nachtbilanz: %d Orte 2 Grad oder mehr daneben' % sum(1 for r in rows if abs(r['abw']) >= 2), 'hinweis')
        V = A_.setdefault('verlauf', [])
        if V: V[-1]['s'] = 'hinweis' if V[-1]['s'] == 'ok' else V[-1]['s']
    # 19.12.2026: jeden Morgen Push mit Vergleich der Varianten (mittlerer Fehler je Variante)
    def mf(key):
        if key != 'gesagt' and not any(key in r for r in rows): return None
        e = [abs(r.get(key, r['gesagt']) - r['gemessen']) for r in rows]   # Orte ohne Korrektur zählen mit dem geposteten Wert
        return (sum(e) / len(e), len(e)) if e else None
    var = [('Gepostet (nur Modelle)', mf('gesagt')), ('+ Live-Abgleich', mf('live')), ('+ Live + Nacht-Check', mf('check')), ('+ Kaltluftsee-Anteil', mf('kls'))]
    vtxt = '\n'.join('%s: %.1f Grad daneben' % (n_, m_[0]) for n_, m_ in var if m_)
    A_['nachtbilanz']['varianten'] = [dict(name=n_, fehler=round(m_[0], 2)) for n_, m_ in var if m_]
    if rows and A_['nachtbilanz'].get('varianten'):
        b_ = min(A_['nachtbilanz']['varianten'], key=lambda x: x['fehler'])
        meldung('Nachtbilanz: beste Variante „%s“ (%.1f Grad)' % (b_['name'], b_['fehler']), 'hinweis')
    if rows: push('Nachtbilanz: ' + ('Nacht lag daneben' if schlimm else 'Max lag gut'), 'Im Schnitt pro Ort:\n' + vtxt + '\n\nMax sagte gestern Abend:\n' + '\n'.join(zeilen), 'default', 'thermometer')


# ---------- Teil 4: KI-Textprüfung nach den Posts (17.12.2026, Kingman) ----------
TEXTE = [  # (Datei, Feld, Name, Prüffenster nach Postzeit: von Stunde:Minute bis Stunde)
    ('wetter.json', 'skript', 'Morgenvideo', (7, 20), 10), ('post.json', 'text', 'Mittagspost', (12, 15), 15),
    ('mittag.json', 'text', 'Mittagsbild', (12, 15), 15),
    ('abendvideo.json', 'skript', 'Abendvideo', (19, 25), 22), ('abend.json', 'text', 'Abendpost', (19, 25), 22),
    # 17.12.2026 (Kingman: „Stories bitte auch prüfen“): Bilder ohne Text-Datei – Gemini liest das Bild
    ('story.json', 'bild:story.jpg', 'Morgen-Story', (7, 20), 10), ('mittagstory.json', 'bild:mittagstory.jpg', 'Mittags-Story', (12, 15), 15),
    ('abendstory.json', 'bild:abendstory.jpg', 'Abend-Story', (19, 25), 22)]
KI_SYS = ('Du bist der Prüfer einer privaten Wetterstation im Odenwald (Bad König). Du bekommst einen veröffentlichten Text von '
          'Moderator Max und die Vorhersagedaten, aus denen er gebaut wurde. Melde NUR echte Fehler: Widersprüche im Text selbst '
          '(z. B. erst "kaum Sonne", dann "nutzt die Sonne"), Zahlen, die nicht zu den Daten passen (mehr als 1 Grad daneben), '
          'Regen/Schnee/Frost/Glätte/Nebel-Aussagen, die die Daten nicht hergeben, falscher Wochentag. Keine Stilkritik, keine '
          'Rundungsfragen, keine Verbesserungsvorschläge. Wichtig zu den Daten: tmax/tmin/rp der Tage gelten für die TÄLER (Bad König); '
          'die Höhen (Oberzent, Mossautal) stehen unter "hoch" und sind oft 1–3 Grad kälter. rp = Regenrisiko des ganzen Tages, '
          'rp_vm/rp_nm/rp_ab = Vormittag/Nachmittag/Abend – unter 30 % gilt als trocken. "gemessen_letzte_nacht" sind echte Messwerte '
          'der vergangenen Nacht, die Max zurecht nennen darf (auch wenn die Vorhersage anders war). Fehlt eine Angabe in den Daten, ist '
          'das KEIN Fehler. Melde nur, was du sicher belegen kannst – im Zweifel nichts. Antworte nur mit JSON: {"fehler": ["kurzer Satz", ...]} – leere Liste, wenn alles passt.')


def daten_kurz():
    d = json.load(open(os.path.join(BASIS, 'fb', 'daten.json'), encoding='utf-8'))
    out = []
    for t in d.get('tage', [])[:3]:
        x = {k: v for k, v in t.items() if k not in ('stunden', 'nacht', 'gestern') and not isinstance(v, (dict, list))}
        x['wochentag'] = ('Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag')[dt.date.fromisoformat(t['datum']).weekday()]
        st = {s['h']: s for s in t.get('stunden') or []}
        x['stundenwerte'] = {h: dict(t=st[h]['t'], regenrisiko=st[h]['rp'], wettercode=st[h]['code']) for h in (7, 10, 13, 16, 19, 22) if h in st}
        N = t.get('nacht') or {}
        if N: x['nacht_davor'] = dict(orte={o: v.get('tmin') for o, v in (N.get('orte') or {}).items()}, kratzen=N.get('kratzen'), regen=N.get('regen'))
        for k in ('hoch', 'bk', 'lage'):
            if isinstance(t.get(k), dict): x[k] = {a: b for a, b in t[k].items() if not isinstance(b, (dict, list))}
        out.append(x)
    gem = {}
    try:
        A = json.load(open(os.path.join(BASIS, 'data', 'odenwald-archiv', jetzt.strftime('%Y-%m') + '.json'), encoding='utf-8'))
        von = (jetzt - dt.timedelta(days=1)).strftime('%Y-%m-%dT20:00'); bis = jetzt.strftime('%Y-%m-%dT09:00')
        for o, W in A.items():
            t = [w[0] for k, w in W.items() if von <= k <= bis and w and w[0] is not None]
            if t: gem[o] = min(t)
    except Exception: pass
    return json.dumps(dict(warnungen=d.get('warn'), gemessen_letzte_nacht=gem, tage=out), ensure_ascii=False)[:9000]


def ki(text):
    import urllib.error
    frage = 'DATEN:\n%s\n\nTEXT VON MAX:\n%s' % (daten_kurz(), text[:6000])
    def anfrage(u, body, hdr):
        r = urllib.request.Request(u, data=json.dumps(body).encode(), headers=dict(hdr, **{'Content-Type': 'application/json', 'User-Agent': 'wetter-waechter'}))
        return json.load(urllib.request.urlopen(r, timeout=90))
    versuche = []
    if os.environ.get('GROQ_API_KEY'):
        for m in ('openai/gpt-oss-120b', 'qwen/qwen3.8-27b'):
            versuche.append(('Groq ' + m, lambda m=m: anfrage('https://api.groq.com/openai/v1/chat/completions',
                {'model': m, 'temperature': 0, 'response_format': {'type': 'json_object'},
                 'messages': [{'role': 'system', 'content': KI_SYS}, {'role': 'user', 'content': frage}]},
                {'Authorization': 'Bearer ' + os.environ['GROQ_API_KEY']})['choices'][0]['message']['content']))
    if os.environ.get('GEMINI_API_KEY'):
        versuche.append(('Gemini 3.5 Flash Lite', lambda: anfrage('https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent',
            {'systemInstruction': {'parts': [{'text': KI_SYS}]}, 'contents': [{'parts': [{'text': frage}]}],
             'generationConfig': {'temperature': 0, 'responseMimeType': 'application/json'}},
            {'x-goog-api-key': os.environ['GEMINI_API_KEY']})['candidates'][0]['content']['parts'][0]['text']))
    for name, f in versuche:
        try:
            a = f(); a = a[a.find('{'):a.rfind('}') + 1]
            return name, [str(x) for x in json.loads(a).get('fehler', []) if str(x).strip()]
        except urllib.error.HTTPError as e: print(name, 'HTTP', e.code)
        except Exception as e: print(name, 'nicht nutzbar:', e)
    return None, None


def ki_bild(pfad):
    """Story-Bild an Gemini 3.5 Flash Lite (kann Bilder lesen). Gleiche Prüfregeln wie bei den Texten."""
    import base64, urllib.error
    if not os.environ.get('GEMINI_API_KEY'): return None, None
    frage = ('DATEN:\n%s\n\nDas Bild ist eine Instagram-Story von Max. Lies alle Zahlen, Orte, Wörter und Wettersymbole auf dem Bild '
             'und prüfe sie gegen die Daten. Kartenwerte je Ort dürfen 1–2 Grad von den Talwerten abweichen (Höhenlage). '
             'Gemessene Werte („gerade gemessen“, „jetzt“) sind keine Vorhersage und kein Fehler.' % daten_kurz())
    body = {'systemInstruction': {'parts': [{'text': KI_SYS}]}, 'contents': [{'parts': [
        {'inline_data': {'mime_type': 'image/jpeg', 'data': base64.b64encode(open(pfad, 'rb').read()).decode()}}, {'text': frage}]}],
        'generationConfig': {'temperature': 0, 'responseMimeType': 'application/json'}}
    for m in ('gemini-3.5-flash-lite', 'gemma-4-31b-it'):
        try:
            r = urllib.request.Request('https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent' % m, data=json.dumps(body).encode(),
                                       headers={'Content-Type': 'application/json', 'User-Agent': 'wetter-waechter', 'x-goog-api-key': os.environ['GEMINI_API_KEY']})
            a = json.load(urllib.request.urlopen(r, timeout=120))['candidates'][0]['content']['parts'][0]['text']
            a = a[a.find('{'):a.rfind('}') + 1]
            return 'Gemini ' + m, [str(x) for x in json.loads(a).get('fehler', []) if str(x).strip()]
        except urllib.error.HTTPError as e: print(m, 'HTTP', e.code, e.read().decode()[:200])
        except Exception as e: print(m, 'nicht nutzbar:', e)
    return None, None


KI_PRUEFUNG_AN = False   # 22.12.2026 (Kingman): externe KI-Prüfung (Groq/Gemini, Texte + Story-Bilder) aus – meldete zu oft Falsches
                         # (z. B. Tal-Tiefstwert −1 bis 1 gegen Tageswert 2 verglichen). Von Hand weiter über „alle_texte“ möglich.


def textpruefung(alle=False):
    import hashlib
    if not KI_PRUEFUNG_AN and not alle: return
    datei = os.environ.get('WAECHTER_TEXTE', 'waechter-texte.json')
    try: G = json.load(open(datei, encoding='utf-8'))
    except Exception: G = {}
    meldungen = []
    for f, feld, name, (h, m), bis in TEXTE:
        if not alle and not (jetzt.replace(hour=h, minute=m, second=0, microsecond=0) <= jetzt < jetzt.replace(hour=bis, minute=0, second=0, microsecond=0)): continue
        try: J = json.load(open(os.path.join(BASIS, 'fb', f), encoding='utf-8'))
        except Exception: continue
        bild = os.path.join(BASIS, 'fb', feld[5:]) if feld.startswith('bild:') else None
        if bild and not os.path.exists(bild): continue
        text = __import__('hashlib').sha1(open(bild, 'rb').read()).hexdigest() if bild else (J.get(feld) or '')
        if not text or J.get('probe') is True: continue
        try: erst = dt.datetime.fromisoformat(J['erstellt']).astimezone(TZ)
        except Exception: continue
        if not alle and alter_min(erst) > 180: continue
        hs = hashlib.sha1(text.encode()).hexdigest()[:12]
        if G.get(f) == hs and not alle: continue
        if G: time.sleep(20)   # Groq-Minutenlimit schonen
        modell, fehler = ki_bild(bild) if bild else ki(text)
        if modell is None: print(name, ': keine KI erreichbar, nächster Versuch in 30 Min.'); continue
        G[f] = hs
        T = A_.setdefault('texte', {}); T[name] = dict(z=jetzt.isoformat(timespec='minutes'), modell=modell.split('/')[-1], fehler=fehler)
        if fehler: meldung('KI-Textprüfung %s: %s' % (name, '; '.join(fehler)), 'hinweis')
        print('%s geprüft mit %s: %s' % (name, modell, '; '.join(fehler) or 'keine Fehler'))
        if fehler: meldungen.append('%s (%s Uhr):\n- %s' % (name, erst.strftime('%H:%M'), '\n- '.join(fehler)))
    json.dump(G, open(datei, 'w', encoding='utf-8'))
    if meldungen: push('Wächter: Max hat sich vielleicht vertan', '\n\n'.join(meldungen) + '\n\n(Einschätzung der KI – bitte selbst kurz ansehen.)', 'default', 'mag')


if __name__ == '__main__':
    if A_.get('posts_tag') != jetzt.date().isoformat(): A_['texte'] = {}
    if '--nachtbilanz' in sys.argv: nachtbilanz()
    else:
        main()
        try: textpruefung('--alle-texte' in sys.argv)
        except Exception as e: print('Textprüfung übersprungen:', e)
    if '--alle-texte' not in sys.argv and os.environ.get('OHNE_PUSH') != 'true': anzeige_speichern()
