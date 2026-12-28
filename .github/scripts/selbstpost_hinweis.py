"""Push „Lohnt sich ein Selbst-Post?“ (01.12.2026, Kingman).

Glätte-Karte und Frost-Hinweis werden nicht mehr automatisch gepostet – Kingman stößt sie im Control Center (WC) an.
Damit er nicht selbst nachsehen muss, kommt einmal am Abend (erster stündlicher Lauf ab 18 Uhr, außerhalb der
Postzeit-Schutzfenster, bis 22 Uhr) eine Push-Nachricht, wenn es wirklich ansteht:
  • Glätte-Karte: in mindestens einer Gemeinde Gelb (Reif) oder Rot (Glätte) – gleiche Einstufung wie die Karte
  • Frost-Hinweis: Frost morgen früh sicher – gleiche Prüfung wie beim Posten (hand_post.frost)
Antippen öffnet direkt die passende Seite im WC. Merker: data/selbstpost-push.json (1× pro Tag).
"""
import datetime as dt, json, os, sys, urllib.request
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(__file__))
TZ = ZoneInfo('Europe/Berlin')
BASIS = os.path.join(os.path.dirname(__file__), '..', '..')
MERK = os.path.join(BASIS, 'data', 'selbstpost-push.json')
WC = 'https://sakomobil-beep.github.io/zentrale/?seite='


def push(titel, text, link):
    topic = os.environ.get('NTFY_TOPIC')
    if not topic: print('Kein NTFY_TOPIC – Push:', titel, text); return False
    try:
        req = urllib.request.Request('https://ntfy.sh/' + topic, data=text.encode('utf-8'), headers={
            'Title': titel.encode('utf-8').decode('latin-1'), 'Priority': 'default', 'Tags': 'snowflake', 'Click': link})
        urllib.request.urlopen(req, timeout=20).read(); print('Push gesendet:', titel); return True
    except Exception as e: print('Push fehlgeschlagen:', e); return False


def glaette():
    try:
        K = json.load(open(os.path.join(BASIS, 'data', 'glaette-karte.json'), encoding='utf-8'))
        G = json.load(open(os.path.join(BASIS, 'fb', 'glaette.json'), encoding='utf-8'))
    except Exception: return None
    if not G.get('posten'): return None
    rot = sorted(n for n, k in K.get('gemeinden', {}).items() if k.get('farbe') == 'rot')
    gelb = sorted(n for n, k in K.get('gemeinden', {}).items() if k.get('farbe') == 'gelb')
    def liste(L): return ', '.join(L[:4]) + (' …' if len(L) > 4 else '')
    t = []
    if rot: t.append('Glätte in %d Gemeinde%s (%s)' % (len(rot), '' if len(rot) == 1 else 'n', liste(rot)))
    if gelb: t.append('Reif möglich in %d Gemeinde%s (%s)' % (len(gelb), '' if len(gelb) == 1 else 'n', liste(gelb)))
    return '🧊 Glätte-Karte: ' + ' · '.join(t) if t else None


def frost():
    try:
        import hand_post
        e, grund = hand_post.frost()
    except BaseException as x: print('Frost-Prüfung nicht möglich:', x); return None
    if not e: return None
    z = [l for l in e['text'].split('\n') if l.startswith('🌡️')]
    return '❄️ Frost-Hinweis: Frost morgen früh ist sicher' + (' – ' + z[0].split('etwa ')[1].split(' –')[0] if z and 'etwa ' in z[0] else '')


def main():
    jetzt = dt.datetime.now(TZ); heute = jetzt.date().isoformat()
    if not (18 <= jetzt.hour < 22): return   # abends 18–22 Uhr; kommt erst später etwas dazu, wird es im nächsten Lauf gemeldet
    try: M = json.load(open(MERK, encoding='utf-8'))
    except Exception: M = {}
    if M.get('datum') == heute: return
    import sperrzeit
    if sperrzeit.fenster(jetzt): print('Postzeit-Schutzfenster – Hinweis kommt im nächsten Lauf.'); return
    g, f = glaette(), frost()
    if not (g or f): print('Heute (noch) nichts zum Selbst-Posten.'); return
    zeilen = [x for x in (g, f) if x] + ['', 'Zum Posten antippen – im WC wählst du Bildbeitrag oder Story.']
    if push('Heute lohnt sich ein Selbst-Post', '\n'.join(zeilen), WC + ('glk' if g else 'thv')):
        json.dump({'datum': heute, 'zeit': jetzt.isoformat(timespec='minutes'), 'glaette': bool(g), 'frost': bool(f)},
                  open(MERK, 'w', encoding='utf-8'), ensure_ascii=False)


if __name__ == '__main__':
    main()
