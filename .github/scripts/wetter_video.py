#!/usr/bin/env python3
"""Täglicher Video-Wetterbericht „Odenwald-Wetter“ mit dem Comic-Moderator Max (Wettersprecher).
Liest fb/daten.json (von fb_post.py), schreibt fb/wetter.mp4 (+ wetter.json) bzw. fb/special.mp4 (+ special.json).
Stimme: Microsoft Neural-Stimme „Conrad“ (Tonhöhe +6 Hz) über edge-tts. Ohne edge-tts (Test) wird eine stumme Spur erzeugt.
Eigene (KI-)Hintergrundbilder: einfach als .jpg/.png in den Ordner video/hintergruende/ legen – sie werden mitbenutzt."""
import json, re, termine as TERMINE, os, sys, math, random, subprocess, asyncio, glob, tempfile, datetime as dt
from zoneinfo import ZoneInfo
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
FB = os.path.join(ROOT, 'fb')
W, H, FPS = 720, 1280, 25
VOICE = 'de-DE-ConradNeural'
PITCH = '+6Hz'   # Conrad etwas höher (Kingmans Wahl 14.11.2026)
TAGE = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']
MONATE = ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember']
B = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
R = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
def F(n, bold=True): return ImageFont.truetype(B if bold else R, n)

sys.path.insert(0, os.path.dirname(__file__))
from fb_post import wort, icon  # gleiche Wetterwörter und Symbole wie das Facebook-Bild
from fb_post import kratzen_stufe   # 02.12.2026: eigene Kratz-Einstufung (Nacht vor dem Tag)
from fb_post import frost_stufe   # 19.12.2026: gemeinsame Frost-Regel
from fb_post import regen_vergleich   # 17.12.2026: Tendenz deutlich nasser/weniger Regen


# =====================================================================
#  1) Moderationstext
# =====================================================================
def zahl(n):
    n = int(round(n))
    return ('minus %d' % -n) if n < 0 else str(n)


WARN_DATEN = [None]   # (Roh-Überschriften, Stufen, Infos) aus fb/daten.json – setzt main() (17.11.2026)
def warn_txt(warn):
    """„eine amtliche Warnung vor …“ – einheitlich für den Odenwaldkreis (warn_einheit.py, 17.11.2026): gleiche Warnart nur einmal,
    „amtliche Warnung“ nur einmal im Satz, stärkere schluckt schwächere derselben Sorte, Ort nur wenn es nur dort gilt."""
    if WARN_DATEN[0]:
        try:
            import warn_einheit
            t = warn_einheit.satz(*WARN_DATEN[0])
            if t: return t
        except Exception as e: print('Warn-Satz einheitlich nicht möglich:', e)
    return ' und '.join(('eine ' + w[0].lower() + w[1:]) if w.lower().startswith('amtliche') else w for w in warn[:2])


def art(d):
    w = wort_tag(d); N = d.get('nied') or {}
    # 07.12.2026 (Kingman, Schritt 1): Niederschlagsart nach Temperatur – gefrierender Regen bzw. Schneeregen statt „Schnee“
    if N.get('gefr') and w in ('Regen', 'Nieselregen', 'Schauer', 'Schnee', 'Flocken'): return 'gefrierenden Regen'
    if N.get('mix') and w in ('Regen', 'Nieselregen', 'Schnee', 'Flocken'): return 'Regen und Schneeregen'
    if w == 'neblig' and d.get('sonne', 0) >= 3: return 'nach Nebel am Morgen auch Sonne'
    return {'sonnig': 'viel Sonne', 'heiter bis wolkig': 'einen Mix aus Sonne und Wolken', 'bedeckt': 'viele Wolken',
            'neblig': 'Nebel', 'Nieselregen': 'Nieselregen', 'Regen': 'Regen', 'Schnee': 'leichten Schneefall' if d.get('schnee_stufe') == 'leicht' else 'Schnee',
            'Flocken': 'ein paar Schneeflocken – liegen bleibt aber nichts', 'Schauer': 'einzelne Schauer', 'Gewitter': 'Gewitter'}.get(w, 'wechselhaftes Wetter')


def regenzeit(d):
    """20.12.2026: „am Morgen“ statt „am Vormittag“ (passt zu den Regenbalken: morgens/vormittags).
    Tageszeiten mit Schauern/Regen – aus derselben Einstufung wie alles andere (d['nied'])."""
    N = d.get('nied')
    if N: t = [('am Morgen', N['vm'] in ('schauer', 'regen', 'gewitter')), ('am Nachmittag', N['nm'] in ('schauer', 'regen', 'gewitter')),
               ('am Abend', N['ab'] in ('schauer', 'regen', 'gewitter'))]
    else: t = [('am Morgen', d['rp_vm'] >= 50), ('am Nachmittag', d['rp_nm'] >= 50), ('am Abend', d['rp_ab'] >= 50)]
    nass = [n for n, x in t if x]
    if not nass: return None
    if len(nass) == 3: return 'GANZTAGS'
    return ' und '.join(nass)


def stufe(d):
    N = d.get('nied')
    if N: return N['stufe']
    return 'trocken' if d['rp'] < 10 else 'vereinzelt' if d['rp'] < 30 else 'regen' if d['rp'] >= 60 and d.get('regen', 0) >= 1 else 'schauer'


def wort_tag(d):
    """Wetterwort für den Tag. (18.11.2026) „Nieselregen“ untertreibt, wenn die gemeinsame Einstufung „Regen“ sagt und 3 l/m² oder mehr fallen."""
    w = wort(d['code'])
    if w == 'Schnee' and d.get('schnee_stufe') == 'flocken': return 'Flocken'   # 24.11.2026: kaum Menge → nur einzelne Flocken
    if w == 'Nieselregen' and stufe(d) == 'regen' and (d.get('regen') or 0) >= 3: return 'Regen'
    # 18.12.2026 (Kingman: „sagt Regen, obwohl nur einzelne Schauer möglich sind“): Wetterwort folgt der gemeinsamen Einstufung –
    # Modell-Symbol „Regen“, aber Einstufung nur Schauer/vereinzelt -> „Schauer“ (wenig Menge) statt „nass“
    if w in ('Regen', 'Nieselregen') and stufe(d) in ('schauer', 'vereinzelt', 'trocken'): return 'Schauer' if stufe(d) != 'trocken' else 'bedeckt'
    return w


def N_vm_nass(d):
    """Nass schon am Vormittag (Regen/Niesel/Schauer laut Einstufung)?"""
    N = d.get('nied')
    return (N['vm'] in ('schauer', 'regen', 'gewitter')) if N else d.get('rp_vm', 0) >= 50


def nass_tag(d):
    """Wird es nass (Schauer, Regen, Gewitter)? Grundlage für Kleidung, Hintergrund, Tipp, Frage, Bemerkung."""
    return stufe(d) in ('schauer', 'regen', 'gewitter')


def nm_freundlich(d):
    """20.12.2026 (Kingman): nass nur am Morgen, Nachmittag und Abend trocken mit etwas Sonne → kein Regentag-Tipp/-Gruß."""
    N = d.get('nied') or {}
    return N.get('nm') in ('trocken', 'vereinzelt') and N.get('ab') in ('trocken', 'vereinzelt') and (d.get('sonne') or 0) >= 2


# --- Tipp-Gedächtnis: kein Freizeittipp doppelt innerhalb von 14 Tagen (fb/tipps.json) ---
TIPP_DATEI = os.path.join(FB, 'tipps.json')
def _tipps_laden():
    try: return json.load(open(TIPP_DATEI, encoding='utf-8'))
    except Exception: return []
TIPP_LOG = _tipps_laden()
def _schluessel(t): return t[:40]


def wahl(rnd, liste, tage=14):
    """Wählt einen Tipp, der in den letzten `tage` Tagen nicht vorkam (falls möglich)."""
    grenze = (dt.date.today() - dt.timedelta(days=tage)).isoformat()
    neu = {e['k'] for e in TIPP_LOG if e['d'] >= grenze}
    orte_neu = {o for e in TIPP_LOG if e['d'] >= grenze for o in e.get('o', [])}   # gleicher Ort (z. B. Elfenbeinmuseum) nicht in neuer Formulierung wiederholen
    frei = [t for t in liste if _schluessel(t) not in neu and not (set(_tipp_orte(t)) & orte_neu)] \
        or [t for t in liste if _schluessel(t) not in neu] or liste
    t = rnd.choice(frei)
    TIPP_LOG.append(dict(d=dt.date.today().isoformat(), k=_schluessel(t), o=_tipp_orte(t)))
    return t


TIPP_ORTE = ('Elfenbein', 'Schloss Erbach', 'Salzgrotte', 'Stadtmuseum', 'Spielzeugmuseum', 'Reichenberg', 'Einhardsbasilika', 'Römerbad', 'Altstadt', 'Tromm')
def _tipp_orte(t): return [o for o in TIPP_ORTE if o in t]


# --- Satz-Gedächtnis: dieselbe Formulierung frühestens nach 10 Tagen wieder (fb/saetze.json) ---
SATZ_DATEI = os.path.join(FB, 'saetze.json')
try: SATZ_LOG = json.load(open(SATZ_DATEI, encoding='utf-8'))
except Exception: SATZ_LOG = []


def frisch(rnd, gruppe, liste, tage=10):
    """Wählt eine Formulierung aus `liste`, die in den letzten `tage` Tagen (ohne heute) nicht benutzt wurde."""
    if not liste: return ''
    heute = dt.date.today().isoformat(); grenze = (dt.date.today() - dt.timedelta(days=tage)).isoformat()
    alt = {e['k'] for e in SATZ_LOG if grenze <= e['d'] < heute and e['g'] == gruppe}
    frei = [x for x in liste if _schluessel(x) not in alt] or liste
    t = rnd.choice(frei)
    SATZ_LOG.append(dict(d=heute, g=gruppe, k=_schluessel(t)))
    return t


def saetze_speichern():
    grenze = (dt.date.today() - dt.timedelta(days=14)).isoformat()
    try: json.dump([e for e in SATZ_LOG if e['d'] >= grenze][-400:], open(SATZ_DATEI, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    except Exception as e: print('Satz-Gedächtnis nicht gespeichert:', e)


# Klimamittel Höchstwert 1991–2020 (DWD Michelstadt-Vielbrunn, auf 184,5 m umgerechnet) – wie im Klima-Tab
KL_TMAX = [2.5, 3.9, 8.3, 13.4, 17.4, 20.8, 22.9, 22.8, 18.0, 12.4, 6.6, 3.3]
MONATSTEIL = ['Anfang', 'Mitte', 'Ende']


def klima_tmax(datum):
    """Normaler Höchstwert für diesen Tag (zwischen den Monatsmitteln gleitend)."""
    m = datum.month - 1; f = (datum.day - 15) / 30.0
    n = (m + 1) % 12 if f >= 0 else (m - 1) % 12
    return KL_TMAX[m] + (KL_TMAX[n] - KL_TMAX[m]) * abs(f)


def einordnung(d, rnd):
    """Ordnet den Höchstwert gegenüber dem Klimamittel ein (nicht jeden Tag)."""
    dif = d['tmax'] - klima_tmax(d['datum'])
    zeit = '%s %s' % (MONATSTEIL[min(2, (d['datum'].day - 1) // 10)], MONATE[d['datum'].month - 1])
    tg = zahl(d['tmax'])   # 10.12.2026 (Kingman): mit Zahl statt „das“ – der Satz kann hinter dem Regensatz stehen
    if dif >= 4:
        return ' ' + frisch(rnd, 'klima_mild', ['Für %s sind %s Grad übrigens ungewöhnlich mild.' % (zeit, tg), '%s Grad sind einige Grad mehr, als um diese Zeit üblich ist.' % tg,
                                                 'Normal wären jetzt eher %s Grad – %s Grad sind also deutlich zu warm für die Jahreszeit.' % (zahl(klima_tmax(d['datum'])), tg),
                                                 'Ganz schön mild für %s, diese %s Grad!' % (zeit, tg)])
    if dif <= -4:
        return ' ' + frisch(rnd, 'klima_kalt', ['Für %s sind %s Grad ziemlich kalt.' % (zeit, tg), 'Normal wären um diese Zeit eher %s Grad.' % zahl(klima_tmax(d['datum'])),
                                                 '%s Grad sind deutlich kälter, als es um diese Jahreszeit üblich ist.' % tg])
    if abs(dif) <= 1.5 and rnd.random() < 0.25:
        return ' ' + frisch(rnd, 'klima_normal', ['%s Grad sind ganz normal für die Jahreszeit.' % tg, 'Für %s liegen die Temperaturen genau im Durchschnitt.' % zeit,
                                                   'Typische Temperaturen für %s, würde ich sagen.' % zeit])
    return ''


def vergleich_gestern(d, rnd):
    """Bezug auf gestern (gemessen an der Station Bad König)."""
    g = d.get('gestern')
    if not g or g.get('tmax') is None: return ''
    dif = round(d['tmax'] - g['tmax'])
    if dif >= 3:
        return ' ' + frisch(rnd, 'gestern_waermer', ['Im Vergleich zu gestern wird es heute rund %d Grad wärmer.' % dif, 'Bei der Temperatur legen wir gegenüber gestern etwa %d Grad zu.' % dif,
                                                     'Temperaturmäßig spürbar milder als gestern – gut %d Grad mehr.' % dif])   # 10.12.2026: ohne „Das/Damit“
    if dif <= -3:
        return ' ' + frisch(rnd, 'gestern_kaelter', ['Im Vergleich zu gestern wird es heute rund %d Grad kälter.' % -dif, ('Temperaturmäßig deutlich kühler als gestern, um etwa %d Grad.' if dif <= -4 else 'Temperaturmäßig kühler als gestern, um etwa %d Grad.') % -dif,
                                                     'Bei der Temperatur geht es gegenüber gestern um etwa %d Grad nach unten.' % -dif])   # 10.12.2026: ohne „Das“
    nass_heute = d['rp'] >= 50
    sf = stufe(d)
    if (g.get('regen') or 0) >= 2 and sf == 'trocken':
        return ' ' + frisch(rnd, 'gestern_trocken', ['Nach dem Regen von gestern bleibt es heute trocken.', 'Endlich mal wieder trocken, nachdem es gestern noch geregnet hat.',
                                                     'Gestern nass, heute trocken – so mag ich das.'])
    if (g.get('regen') or 0) >= 2 and sf == 'vereinzelt':
        return ' ' + frisch(rnd, 'gestern_meist_trocken', ['Nach dem Regen gestern wird es heute deutlich trockener.', 'Damit wird es heute weniger nass als gestern.'])
    if (g.get('regen') or 0) < 0.2 and sf in ('schauer', 'regen', 'gewitter'):
        return ' ' + frisch(rnd, 'gestern_nass', ['Anders als gestern wird es heute nass.', 'Nach dem trockenen Tag gestern kommt heute wieder Regen.']
                            if sf != 'schauer' else ['Anders als gestern sind heute Schauer möglich.', 'Nach dem trockenen Tag gestern kann es heute örtlich Schauer geben.'])
    if abs(dif) <= 1 and rnd.random() < 0.3:
        return ' ' + frisch(rnd, 'gestern_gleich', ['Temperaturmäßig ähnlich wie gestern.', 'Bei der Temperatur kaum anders als gestern.'])
    return ''


UEB_DOPPELT = re.compile(r'((?:Kommen wir zum Wetter für heute|So, jetzt zum Wetter|Und nun zum Tag|Dann mal zum Wetter für heute)\. |(?:Schauen wir, was der Tag bringt)\. |Was erwartet uns heute\? )(?:Und wie wird es heute\?|Wie wird es heute\?|Was erwartet uns heute\?|Was bringt der Tag\?) ')
def ohne_doppel_frage(t):
    """20.12.2026 (Kingman): „Kommen wir zum Wetter für heute. Und wie wird es heute?“ – zweite Überleitung weg."""
    return UEB_DOPPELT.sub(r'\1', t)


FRAGE_TAG = re.compile(r'^(?:Und wie wird es|Wie wird es|Was bringt der Tag|Was erwartet uns) (?:heute|morgen)\? ')
def ohne_zweite_frage(ueberg, t):
    """27.12.2026 (Kingman): „Und wie geht’s morgen weiter? Und wie wird es morgen?“ – fragt die Überleitung schon, fliegt die Frage am Satzanfang raus."""
    if ueberg.strip() and FRAGE_TAG.match(t):
        t = FRAGE_TAG.sub('', t, count=1); t = t[:1].upper() + t[1:]
    return t


def ueberg_sauber(r, u):
    """Reaktion + Überleitung ohne Holperer: kein „So, Was erwartet uns heute?“ und kein „So, So, jetzt …“ (02.12.2026)."""
    if r.endswith(', '):
        if u.startswith(r) or u.startswith('So, ') or u.startswith('Und '): return u
        return r + u[0].lower() + u[1:]
    return r + u


def reaktion(d, rnd):
    """Kurze, menschliche Reaktion vorneweg – sparsam (etwa jedes dritte Mal, wenn es passt)."""
    if rnd.random() > 0.33: return ''
    w = wort_tag(d)
    if d['tmax'] <= 3 or d.get('frost_min', d['tmin']) <= -3: return frisch(rnd, 'r_kalt', ['Brrr! ', 'Puh, das wird frisch. ', 'Tja, der Winter klopft an. '])
    if w in ('Regen', 'Gewitter') or nass_tag(d): return frisch(rnd, 'r_nass', ['Puh. ', 'Tja, ', 'Na ja, '])
    if w == 'sonnig' or (d['sonne'] >= 6 and stufe(d) == 'trocken'): return frisch(rnd, 'r_sonne', ['Herrlich! ', 'Na, das kann sich sehen lassen! ', 'Also, '])
    return frisch(rnd, 'r_neutral', ['Also, ', 'So, ', ''])


def mundart(d, rnd):
    """Ab und zu ein Odenwälder Satz – sehr sparsam (etwa jedes fünfte Video)."""
    if rnd.random() > 0.2: return ''
    w = wort_tag(d)
    if w in ('Regen', 'Schauer', 'Nieselregen', 'Gewitter') or nass_tag(d):
        opt = ['Des werd e nass Sach!', 'Do bleibt mer liewer drinne.']
    elif d['tmax'] <= 5:
        opt = ['Do brauchd mer die dick Jack!', 'Des is e kalt Sach heit.']
    elif w in ('sonnig', 'heiter bis wolkig'):
        opt = ['Do kammer net meckern!', 'Des basst!']
    else:
        opt = ['Ei jo, so is es halt im Odenwald.', 'Kammer nix mache.']
    return ' ' + frisch(rnd, 'mundart', opt, tage=21)


def dwd_zusatz(was):
    """23.11.2026: praktischer Hinweis einmal direkt bei der Warnung (statt später nochmal) – Glätte/Frost bzw. Nebel."""
    w = was.lower(); t = []
    if any(x in w for x in ('glätte', 'glatteis', 'frost')): t.append('vorsichtig fahren, vor allem auf Brücken')
    if 'nebel' in w: t.append('Licht an im Nebel')
    return (' Also: ' + ' – und '.join(t) + '!') if t else ''


def dwd_satz(rnd, was):
    """Hinweis auf eine amtliche DWD-Warnung – abwechslungsreich formuliert, Inhalt bleibt amtlich."""
    z = dwd_zusatz(was); b = _dwd_satz(rnd, was)
    if z.strip():   # 07.12.2026 (homogen): nicht „Seid vorsichtig! Also: vorsichtig fahren …“ – die Mahnung kommt dann nur im Zusatz
        for t_ in (' Seid vorsichtig!', ' Passt auf euch auf!', ' Also Augen auf!'): b = b.replace(t_, '')
    return b + z


def _dwd_satz(rnd, was):
    if not was.startswith('eine ') or ' sowie ' in was:   # mehrere Warnungen: „gelten“ statt „gilt“ (17.11.2026)
        return frisch(rnd, 'dwd', ['Kurz vorweg: Vom Deutschen Wetterdienst gelten %s. Passt auf euch auf!' % was,
                                    'Erst das Wichtige: Der Deutsche Wetterdienst hat %s herausgegeben.' % was,
                                    'Bevor es losgeht – vom Deutschen Wetterdienst gelten %s. Also Augen auf!' % was,
                                    'Ein Hinweis vorab: Für unsere Gegend gelten vom Deutschen Wetterdienst %s.' % was,
                                    'Wichtig zuerst: Der Deutsche Wetterdienst meldet für uns %s. Seid vorsichtig!' % was], tage=4)
    return frisch(rnd, 'dwd', ['Kurz vorweg: Vom Deutschen Wetterdienst gilt %s. Passt auf euch auf!' % was,
                                'Erst das Wichtige: Der Deutsche Wetterdienst hat %s herausgegeben.' % was.replace('gilt ', ''),
                                'Bevor es losgeht – vom Deutschen Wetterdienst gilt %s. Also Augen auf!' % was,
                                'Ein Hinweis vorab: Für unsere Gegend gilt vom Deutschen Wetterdienst %s.' % was,
                                'Wichtig zuerst: Der Deutsche Wetterdienst meldet für uns %s. Seid vorsichtig!' % was], tage=4)


KEIN_AUSFLUG = {   # 17.11.2026, zweite Fassung: allgemein gehalten – kein „Wanderung/Wandern/Tour“ (Kingmans Wunsch)
    'allgemein': ['Heute ist kein guter Tag für einen Ausflug. Macht es euch lieber zu Hause gemütlich.',
                  'Habt ihr heute einen Ausflug vor? Verschiebt ihn lieber – das Wetter spielt nicht mit.',
                  'Einen Ausflugstipp spare ich mir heute – das Wetter spielt einfach nicht mit.',
                  'Falls ihr für heute etwas draußen geplant habt: Schaut, ob es sich verschieben lässt.',
                  'Normalerweise schicke ich euch jetzt raus in den Odenwald. Heute nicht – heute ist Sofawetter.',
                  'Der Odenwald ist morgen auch noch da. Was ihr heute draußen vorhattet, kann warten.',
                  'Heute gibt es von mir keinen Freizeittipp, sondern eine Bitte: Nehmt die Warnung ernst.',
                  'Wer heute nicht raus muss, bleibt am besten drinnen – Tee kochen, Füße hoch.',
                  'Mein Tipp ist heute ausnahmsweise ganz kurz: Bleibt lieber daheim.',
                  'Pläne für draußen? Die hebt ihr euch besser für einen anderen Tag auf.',
                  'Heute bleibt der Ausflug im Kalender stehen – es kommen wieder bessere Tage.',
                  'Für Unternehmungen im Freien ist heute nicht der richtige Tag. Holt es einfach nach.'],
    'wind': ['Bei dem Wind bleibt ihr heute besser aus dem Wald heraus – da können Äste herunterkommen. Den Ausflug holen wir nach.',
             'Sturm und Wald, das passt nicht zusammen. Heute bitte keine Ausflüge in den Odenwald.',
             'Heute pustet es ordentlich. Was ihr draußen vorhattet, verschiebt ihr besser auf einen ruhigeren Tag.',
             'Mütze festhalten! Für einen Ausflug ist es heute zu stürmisch – das kann warten.',
             'Bei den Böen ist draußen heute Vorsicht angesagt. Einen Ausflug würde ich mir heute sparen.'],
    'regen': ['Bei dem Regen macht draußen nichts Spaß. Der Ausflug darf heute ausfallen.',
              'Heute wird man schon auf dem Weg zum Auto nass. Den Ausflug verschieben wir auf einen besseren Tag.',
              'Heute ist ein Tag für Museum, Therme oder Sofa – draußen verpasst ihr nichts.',
              'Alles ist heute aufgeweicht und nass. Unternehmungen im Freien haben Zeit bis zum nächsten trockenen Tag.'],
    'gewitter': ['Bei Gewitter gilt: nicht in den Wald und nicht auf die Höhen. Den Ausflug holen wir nach.',
                 'Heute kann es blitzen und krachen. Plant draußen lieber nichts, was sich nicht schnell abbrechen lässt.',
                 'Ein Ausflug bei Gewitter? Bitte nicht. Heute bleibt ihr besser in der Nähe von einem Dach.'],
    'winter': ['Wer heute nicht fahren muss, lässt das Auto stehen – der Ausflug kann warten.',   # 08.12.2026: ohne „glatt“ (steht schon in der Warnung)
               'Heute ist jeder Weg ein kleines Abenteuer. Bleibt lieber daheim und trinkt was Warmes.',
               'So schön der Winter im Odenwald ist: Heute bitte keine Ausflüge auf die Höhen.',
               'Habt ihr heute eine Fahrt geplant? Überlegt, ob sie wirklich sein muss – sicher ist sicher.'],
    'hitze': ['Bei der Hitze ist heute Schatten angesagt. Trinkt viel und verschiebt euren Ausflug auf einen kühleren Tag.',
              'Heute ist es zu heiß für große Unternehmungen. Macht langsam und sucht euch ein schattiges Plätzchen.']}
def kein_ausflug(rnd):
    """Statt Freizeittipp, wenn eine DWD-Warnung ab Stufe 2 aktiv ist (17.11.2026, Kingmans Wunsch): Max rät vom Ausflug ab –
    abwechslungsreich und passend zur Art der stärksten Warnung (Sturm, Regen, Gewitter, Winter, Hitze)."""
    art = 'allgemein'
    try:
        import warn_einheit
        g = [x for x in warn_einheit.gruppen(*WARN_DATEN[0]) if x.get('stufe', 0) >= 2]
        sorte = g[0].get('sorte') if g else ''
        art = {'wind': 'wind', 'dauerregen': 'regen', 'starkregen': 'regen', 'gewitter': 'gewitter', 'schnee': 'winter', 'schneeverwehung': 'winter',
               'glaette': 'winter', 'frost': 'winter', 'hitze': 'hitze'}.get(sorte, 'allgemein')
    except Exception as e: print('Warnart für Ausflugs-Satz nicht erkannt:', e)
    return frisch(rnd, 'kein_ausflug', (KEIN_AUSFLUG.get(art, []) * 3 if art != 'allgemein' else []) + KEIN_AUSFLUG['allgemein'], tage=14)   # passende Sätze dreifach gewichtet


def frage_fuer(d, heute, rnd):
    """Frage an die Zuschauer zum Schluss – passend zum Wetter, gleiche Frage frühestens nach 10 Tagen."""
    w = wort_tag(d); opt = []
    if kratzen_stufe(d) != 'keins': opt += ['Wie kalt war es heute Morgen bei euch? Schreibt mir eure Temperatur und euren Ort!']   # 08.12.2026: ohne Scheibenkratzen
    if w in ('Regen', 'Schauer', 'Nieselregen', 'Gewitter') or nass_tag(d): opt += ['Regnet es bei euch schon? Schreibt mir euren Ort in die Kommentare!',
                                                                                     'Was macht ihr an so einem Regentag? Verratet es mir in den Kommentaren!']
    if w == 'Schnee' or d.get('schnee', 0) >= 1: opt += ['Liegt bei euch schon Schnee? Schreibt mir euren Ort – und gern ein Foto!']
    if w == 'neblig' or lage(d)['nebel'] == 'wahrscheinlich': opt += ['Wie dicht ist der Nebel bei euch? Schreibt euren Ort in die Kommentare!']
    trueb = w == 'neblig' or lage(d)['nebel'] != 'keiner' or lage(d)['glaette'] != 'keine'
    _st7 = {x['h']: x['t'] for x in d.get('stunden') or []}.get(7, d['tmin'])
    if trueb: opt += ['Wie kommt ihr heute in den Tag – mit Licht an? Schreibt’s mir!',
                      ('Wie sieht es bei euch heute früh aus – Nebel, Reif oder schon Sonne? Schreibt mir euren Ort!' if _st7 <= 2   # 20.12.2026: Reif nur bei Kälte
                       else 'Wie sieht es bei euch heute früh aus – Nebel oder schon Sonne? Schreibt mir euren Ort!')]
    if (w in ('sonnig', 'heiter bis wolkig') or d.get('sonne', 0) >= 5) and not trueb: opt += ['Was habt ihr bei dem schönen Wetter heute vor? Schreibt’s mir!',
                                                                             'Scheint bei euch schon die Sonne? Schreibt mir euren Ort!']
    opt += ['Aus welchem Ort im Odenwald schaut ihr zu? Schreibt’s in die Kommentare!',
            'Wie sieht’s gerade bei euch draußen aus? Schreibt mir euren Ort!',
            'Passt meine Vorhersage bei euch? Sagt’s mir in den Kommentaren!']
    if heute.weekday() == 4: opt += ['Was habt ihr am Wochenende vor? Schreibt’s mir in die Kommentare!']
    return frisch(rnd, 'frage', opt)


def folgen_fuer(heute, rnd, warn=False, abend=False):
    """Kurzer, wechselnder Aufruf zum Folgen – neue Follower anlocken."""
    if abend:   # Abendvideo aus dem Studio
        opt = ['Folgt ihr uns eigentlich schon? Dann verpasst ihr kein Wetter mehr – morgens und abends frisch aus dem Studio!',
               'Noch kein Follower? Ein Klick auf Folgen, und ich bin morgen früh pünktlich wieder bei euch.',
               'Wenn euch der Abendausblick gefällt: Folgen, liken, teilen – damit helft ihr unserem kleinen Wetterprojekt enorm!',
               'Kennt ihr jemanden im Odenwald, der wissen will, wie das Wetter morgen wird? Schickt ihm das Video – und folgt uns!',
               'Das Wetter kommt direkt von unserer eigenen Station in Bad König. Wer uns folgt, ist morgens als Erster informiert!']
        if heute.weekday() == 4: opt.append('Fürs Wochenende bestens informiert: Folgt uns, dann wisst ihr auch Samstag und Sonntag, was das Wetter macht!')
        if warn: opt.append('Bei Warnungen melden wir uns sofort – auch nachts. Folgt uns, damit ihr nichts verpasst!')
        return frisch(rnd, 'folgen_abend', opt)
    opt = ['Folgt ihr uns eigentlich schon? Dann verpasst ihr kein Wetter mehr – jeden Morgen frisch aus dem Odenwald!',
           'Noch kein Follower? Ein Klick auf Folgen, und ich bin jeden Morgen pünktlich bei euch.',
           'Kennt ihr jemanden im Odenwald, der immer wissen will, wie das Wetter wird? Schickt ihm das Video – und folgt uns, falls ihr’s noch nicht tut!',
           'Damit ihr die nächste Unwetterwarnung nicht verpasst: Folgt uns einfach. Kostet nichts – und ich freu mich!',
           'Das Wetter kommt hier direkt von unserer eigenen Station in Bad König. Wenn euch das gefällt: Folgen, liken, teilen!',
           'Helft mir, den ganzen Odenwald zu erreichen: Folgt uns und teilt das Video mit euren Nachbarn!',
           'Wer uns folgt, weiß morgens als Erster Bescheid – ob Frost, Regen oder Sonne. Seid ihr schon dabei?',
           'Ein Daumen hoch und ein Follow – damit helft ihr einem kleinen Wetterprojekt aus dem Odenwald enorm!',
           'Ihr schaut gerade zum ersten Mal zu? Dann herzlich willkommen – und gleich auf Folgen drücken!']
    if heute.weekday() == 0: opt.append('Neue Woche, neue Follower? Wenn ihr uns noch nicht folgt: Jetzt ist der perfekte Moment!')
    if heute.weekday() == 4: opt.append('Bevor’s ins Wochenende geht: Folgt uns, dann wisst ihr auch Samstag und Sonntag, was das Wetter macht!')
    if warn: opt.append('Bei Warnungen melden wir uns sofort – folgt uns, damit ihr nichts verpasst!')
    return frisch(rnd, 'folgen', opt)


def tipps_speichern():
    saetze_speichern()
    grenze = (dt.date.today() - dt.timedelta(days=30)).isoformat()
    json.dump([e for e in TIPP_LOG if e['d'] >= grenze][-80:], open(TIPP_DATEI, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)


def abend_tipp(heute, rnd, regen=False):
    """Weihnachtsmärkte und Christmas Lights, je nach Datum und Wochentag."""
    m, tag, wt = heute.month, heute.day, heute.weekday()
    markt = (m == 11 and tag >= 27) or (m == 12 and tag <= 20)
    lights = (m == 11 and tag >= 13) or m == 12 or (m == 1 and tag <= 10)
    if (m, tag) in ((12, 24), (12, 25), (12, 31), (1, 1)): lights = False   # Ruhetage
    opt = []   # Weihnachtsmärkte, Feiertage und Ferien kommen jetzt aus data/termine.json (termine.py)
    if lights:
        opt.append(('Und wenn es dunkel wird: Von 17 bis 20 Uhr leuchten die Christmas Lights im Kurpark Bad König – dieses Jahr mit „Tonis fantastischen Erinnerungen“. Zeit-Slot vorher online buchen!',
                    'Ein kleiner Lichtblick: Ab 17 Uhr verwandeln die Christmas Lights den Kurpark Bad König in eine Märchenwelt. Tickets mit Zeit-Slot gibt es online.'))
        opt.append(('Tipp für Familien: Bei den Christmas Lights im Kurpark Bad König haben Kinder bis 14 freien Eintritt – Lichterrundgang täglich ab 17 Uhr.',
                    'Abends ab 17 Uhr zu den Christmas Lights im Kurpark Bad König – Kinder bis 14 sind kostenlos dabei. Zeit-Slot online buchen!'))
        if wt >= 2:
            opt.append(('Heute Abend hat auch der Wintermarkt bei den Christmas Lights im Kurpark offen – mit Glühwein, Livebühne und Kunsthandwerk, bis 21 Uhr.',
                        'Aufwärmen im Zirkuszelt: Der Wintermarkt bei den Christmas Lights im Kurpark Bad König hat heute bis 21 Uhr geöffnet – mit Glühwein und Livebühne.'))
    if not opt: return ''
    return ' ' + wahl(rnd, [o[1 if regen else 0] for o in opt], tage=3)


def tipp(d, rnd, heute, zusatz=True):
    """Freizeittipp für den Odenwald passend zum Wetter und zur Jahreszeit (zusatz=False: genau EIN Tipp, ohne Christmas-Lights-Anhang)."""
    if not zusatz:
        global abend_tipp
        _alt = abend_tipp; abend_tipp = lambda *a, **k: ''
        try: return tipp(d, rnd, heute)
        finally: abend_tipp = _alt
    m, tag = heute.month, heute.day
    w = wort_tag(d)
    trocken = (not nass_tag(d) or nm_freundlich(d)) and w not in ('Gewitter', 'Schnee') and (w != 'Regen' or nm_freundlich(d))   # 20.12.2026: Regen nur morgens → kein Regentag-Tipp
    if w == 'Schnee' or d['schnee'] >= 1:
        return wahl(rnd, ['Erst durch den Schnee stapfen, dann ab ins warme Thermalbad der Odenwald-Therme Bad König – besser geht Winter nicht!',
                           'Holt die Schlitten raus! Auf der Tromm und rund um den Katzenbuckel wird es weiß – aber fahrt vorsichtig, es kann glatt sein.',
                           'Winterwunderland Odenwald! Ein Schneespaziergang durchs Mümlingtal – mit festen Schuhen und warmer Mütze.'])
    if w == 'Gewitter':
        return 'Bei Gewitter gilt: raus aus dem Wald und weg von den Höhen. Lieber ab ins Trockene – zum Beispiel ins Elfenbeinmuseum nach Erbach.'
    if not trocken:
        r = wahl(rnd, ['Ideales Wetter für die Odenwald-Therme hier in Bad König – warmes Thermalwasser statt kalter Regen.',
                        'Schwitzen statt nass werden: Die Saunalandschaft der Odenwald-Therme Bad König ist bei Regen genau richtig.',
                        'Ab nach Michelstadt ins Stadtmuseum in der historischen Kellerei – und danach ein Kaffee in der Altstadt.',
                        'Ein Bummel durch die Michelstädter Altstadt geht auch mit Schirm – unter dem Fachwerk-Rathaus von 1484 bleibt man sogar trocken.',
                        'Durchatmen bei Schmuddelwetter: Die Salzgrotte in der Odenwald-Therme Bad König ist wie ein Kurzurlaub am Meer.',
                        'Ein Tag für drinnen: Schloss Erbach oder das Elfenbeinmuseum lohnen sich immer.',
                        'Wer trotzdem raus will: Regenjacke an, Gummistiefel an – der Wald im Mümlingtal riecht nach Regen am besten.',
                        'Ein Regentag für Familien: Das Odenwald- und Spielzeugmuseum in Michelstadt hat Spielsachen aus vielen Jahrzehnten.',
                        'Schmuddelwetter? Dann ab nach Erbach: Im Deutschen Elfenbeinmuseum sieht man, wie fein Odenwälder Schnitzer arbeiten.',
                        'Mit Schirm durchs Fachwerk: Ein Bummel durch Erbachs Altstadt rund ums Schloss geht auch bei Regen.'])
        r += abend_tipp(heute, rnd, regen=True)
        return r
    if d['code'] in (45, 48):   # Nebel: kein „schöner Tag für draußen“
        return wahl(rnd, ['Bei Nebel lieber gemütlich: Ab in die warme Odenwald-Therme Bad König – Sauna und Thermalwasser statt grauer Suppe.',
                           'Grau in grau draußen? Dann ein Besuch im Elfenbeinmuseum in Erbach oder im Schloss Erbach.',
                           'Nebeltage sind Museumstage: Das Stadtmuseum in der Michelstädter Kellerei lohnt sich immer.',
                           'Wer trotzdem raus will: Ein kurzer Spaziergang im Kurpark Bad König – im Nebel wirken die Seen richtig mystisch. Aber warm anziehen!',
                           'Durchatmen trotz Nebel: Die Salzgrotte in der Odenwald-Therme Bad König ist wie ein Kurzurlaub am Meer.',
                           'Ein Tag zum Aufwärmen: Heißer Kakao und ein gutes Buch – und wer mag, schaut nachmittags, ob sich der Nebel auf den Höhen lichtet.',
                           'Im Nebel wirkt die Burg Reichenberg über Reichelsheim richtig geheimnisvoll – ein kurzer Spaziergang lohnt sich.',
                           'Nebel im Tal heißt oft Sonne oben: Fahrt mal hoch Richtung Beerfelden oder auf die Tromm – manchmal liegt der Odenwald dann unter einem Nebelmeer.',
                           'Ein stiller Ort für einen Nebeltag: die Einhardsbasilika in Michelstadt-Steinbach – über 1200 Jahre alt und im Dunst besonders stimmungsvoll.',
                           'Geschichte im Nebel: Das Römerbad am Limes bei Würzberg ist ein kurzer Abstecher – da wirkt der alte Grenzwall gleich noch rätselhafter.']) + abend_tipp(heute, rnd)
    if d['tmax'] <= 3:
        return wahl(rnd, ['Klare, kalte Luft – perfekt für einen Winterspaziergang im Kurpark Bad König. Danach einen heißen Kakao!',
                           'Klare Winterluft auf der Höhe: Ein Spaziergang am Limes bei Würzberg zum römischen Kastellbad – mit warmem Tee im Rucksack.',
                           'Klare Winterluft heißt Fernsicht: Von der Burg Breuberg schaut ihr weit übers Mümlingtal – die Burghöfe sind frei zugänglich.',
                        'Bei klarer, kalter Luft ist die Aussicht von der Burgruine Freienstein über das Gammelsbachtal besonders weit.',
                        'Ein Winterspaziergang durch den Englischen Garten Eulbach – das Rotwild im Wildgehege freut sich über Besuch.',
                        'Erst durch die Kälte, dann in die Wärme: Die Sauna der Odenwald-Therme Bad König wartet schon.',
                           'Nach dem Winterspaziergang ab ins warme Thermalbad der Odenwald-Therme Bad König – herrlich, wenn draußen die Luft klirrt.',
                           'Eine Runde um die beiden Seen im Kurpark Bad König – und danach aufwärmen im Café am See.',
                           'Wenn es früh dunkel wird: Die beleuchteten Spazierwege im Kurpark Bad König sind perfekt für eine Abendrunde.',
                           'Dick einpacken und hoch auf die Odenwälder Höhen: Bei so kalter Luft ist die Fernsicht oft großartig.',
                           'Ein Winterspaziergang in Beerfelden: Zur Mümlingquelle und hoch zum historischen Galgen – mit Blick weit über die Höhen.',
                           'Kalte, klare Luft und alte Mauern: Ein Spaziergang rund um das Kloster Höchst im Mümlingtal.']) + abend_tipp(heute, rnd)
    if d['tmax'] >= 28:
        return wahl(rnd, ['Heute lieber früh los! Morgens wandern, mittags in den Schatten – und viel trinken.',
                        'Ab an den Marbach-Stausee in Oberzent – Liegewiese, Abkühlung im Wasser und ein Spaziergang am Ufer.',
                        'Schattig und kühl: Die Obrunnschlucht bei Höchst führt am Bach entlang durch den Wald – mit Mini-Burgen und Mühlen im Maßstab 1:20.',
                           'Abkühlung gefällig? Füße rein in die Kneipp-Anlage im Kurpark Bad König – und für die Kinder gibt es den Wasserspielplatz.',
                           'Hitze im Tal – ab in den kühlen Wald oder an den Eutersee bei Erbach. Sonnencreme nicht vergessen!'])
    kurpark = ['Ein Spaziergang um die zwei Seen im Kurpark Bad König – mit Pause im Café am See.',
               'Eine Reise durchs Sonnensystem zu Fuß: Der Planetenweg im Kurpark Bad König ist genau das Richtige für heute.',
               'Ab in den Kurpark Bad König: Der Balancierparcours hält Groß und Klein auf Trab.']
    kurpark += ['Zeitreise zu den Römern: Die Villa Haselburg bei Hummetroth ist ein römisches Landgut von 130 nach Christus – frei zugänglich und mit toller Aussicht.',
                'Auf den Spuren der Römer: In der Villa Haselburg bei Hummetroth seht ihr sogar Reste einer römischen Fußbodenheizung – Eintritt frei, rund um die Uhr.']
    kurpark += ['Hoch auf die Burg Breuberg über dem Mümlingtal: Vom 25 Meter hohen Bergfried reicht der Blick bis zum Spessart – Burghöfe und Gräben sind frei zugänglich.',
                'Ritterburg zum Anfassen: Die Burg Breuberg ist eine der am besten erhaltenen Burgen Süddeutschlands – mit tiefem Burggraben und dicken Festungsmauern.']
    fuehrung = (m == 3 and tag >= 15) or 4 <= m <= 10 or (m == 11 and tag <= 15)
    if fuehrung and heute.weekday() >= 5:
        kurpark.append('Wochenendtipp: Auf der Burg Breuberg gibt es heute Burgführungen – mit Rittersaal und dem 85 Meter tiefen Brunnen samt historischem Tretrad.')
    if 4 <= m <= 10 and heute.weekday() == 6:
        kurpark.append('Sonntagstipp: Das Infozentrum der Römischen Villa Haselburg bei Hummetroth hat heute von 13 bis 17 Uhr geöffnet – mit Originalfunden und 3D-Rekonstruktionen.')
    if 4 <= m <= 10:
        kurpark += ['Wie wäre es mit einer Runde Minigolf im Kurpark Bad König? Danach ein Eis im Café am See.',
                    'Für Familien: Wasserspielplatz und Balancierparcours im Kurpark Bad König – da werden die Kids richtig ausgepowert.']
        if d['tmax'] >= 18: kurpark.append('Schuhe aus und rein in die Kneipp-Anlage im Kurpark Bad König – das macht müde Wanderbeine wieder munter.')
    schoen = ('Perfektes Wanderwetter', 'schöner Tag', 'bei Sonne', 'bei diesem Wetter', 'Bei gutem Wetter')
    def passt(liste): return liste if d['code'] <= 2 else [x for x in liste if not any(k in x for k in schoen)]
    r = wahl(rnd, passt(kurpark + ['Perfektes Wanderwetter! Auf dem Limes-Wanderweg geht ihr direkt an der alten römischen Grenze entlang – quer durch den Odenwald.',
                    'Ab nach Vielbrunn zum nachgebauten Limesturm – so sahen die römischen Wachtürme vor fast 1900 Jahren aus. Bei gutem Wetter seht ihr sogar die Segelflieger.',
                    'Römer-Wanderung bei Würzberg: Am Kastell steht ein teilweise wiederaufgebautes Römerbad, mit Infotafeln, Schutzhütte und Bänken für die Rast.',
                    'Eine Limes-Runde bei Vielbrunn: Rund um das alte Kastell Hainhaus lagen einst bis zu 150 römische Soldaten an der Grenze.',
                    'Perfektes Wanderwetter! Eine Runde über die Höhen rund um Reichelsheim, mit Blick auf die Burg Reichenberg.',
                    'Ab nach Beerfelden: Von der Mümlingquelle geht es hoch zum historischen Galgen – mit Aussicht über die Odenwaldhöhen.',
                    'Eine Runde um das Kloster Höchst und dann durchs Mümlingtal – gemütlich und für jedes Alter.',
                        'Ein Ausflug in die Obrunnschlucht bei Höchst: Am Bach entlang warten Miniaturen bekannter Burgen und Mühlen – toll für Familien.',
                        'Eine Runde um den Marbach-Stausee in Oberzent – der größte See im Odenwald, ideal zum Spazieren oder Radeln.',
                        'Hoch zur Burgruine Freienstein bei Gammelsbach – die Aussicht übers Tal ist den Aufstieg wert.',
                        'Für Fotofreunde: Das Himbächel-Viadukt bei Hetzbach – eine riesige Sandsteinbrücke mitten im Grünen, am besten wenn ein Zug drüberfährt.',
                        'Ab in den Englischen Garten Eulbach: Wildgehege, Teiche und alte Steinmonumente – ein Ausflug für die ganze Familie.',
                        'Ein Kulturspaziergang in Steinbach: Erst die Einhardsbasilika aus dem 9. Jahrhundert, dann rüber zum Schloss Fürstenau.',
                        'Bummeln, Eis essen, Fachwerk bestaunen: Die Michelstädter Altstadt mit dem Rathaus von 1484 ist bei Sonne ein Traum.',
                    'Ab aufs Rad: Der Mümlingtal-Radweg ist bei diesem Wetter genau richtig.',
                    'Wie wäre es mit dem Felsenmeer bei Reichenbach? Bei trockenem Wetter klettert es sich dort am besten.',
                    'Ein schöner Tag für einen Ausflug zur Burg Breuberg – mit toller Aussicht übers Mümlingtal.']))
    rz = regenzeit(d)
    if rz: r += ' Packt aber für %s die Regenjacke ein.' % rz.replace('am ', 'den ').replace('den ganzen Tag über', 'alle Fälle')
    r += abend_tipp(heute, rnd)
    return r


ADJ = {'sonnig': 'richtig sonnig', 'heiter bis wolkig': 'freundlich mit ein paar Wolken', 'bedeckt': 'ziemlich grau',
       'neblig': 'neblig und trüb', 'Nieselregen': 'ungemütlich mit Niesel', 'Regen': 'nass', 'Schnee': 'winterlich', 'Flocken': 'grau mit ein paar Flocken',
       'Schauer': 'wechselhaft mit Schauern', 'Gewitter': 'gewittrig'}


def lage(d):
    """Nebel/Glätte/Kaltluft aus EINER Grundlage (fb_post.lage_winter, d['lage']); ohne Daten: nichts ansagen."""
    return dict(dict(nebel='keiner', nebel_bis=None, glaette='keine', glaette_hoch='keine', kaltluft=False, kalt_diff=0), **(d.get('lage') or {}))


def nebel_wind(d):
    """Zu windig für Nebel? Böen in Bad König zwischen 3 und 9 Uhr ab 35 km/h; ohne Stundenwerte: Tagesböe im Kreis ab 60 km/h."""
    st = [x['boe'] for x in d.get('stunden') or [] if 3 <= x['h'] <= 9]
    return (max(st) >= 35) if st else (d.get('boe') or 0) >= 60


def warn_arten():
    """23.11.2026: Welche Warnarten der DWD heute ausgegeben hat (klein geschrieben, für „nicht doppelt sagen“)."""
    try: return ' '.join(str(w) for w in (WARN_DATEN[0][0] or [])).lower() if WARN_DATEN[0] else ''
    except Exception: return ''


def alltag(d, wann, rnd):
    """27.11.2026 Idee 4: höchstens ein Alltags-Tipp, passend zum Wetter (Frost/Glätte/Nebel sagen andere Sätze)."""
    if rnd.random() > 0.6: return ''
    L = lage(d); mo = dt.date.today().month; st = stufe(d); opt = []
    trocken = st == 'trocken' and L.get('nebel') in (None, 'keiner')
    if d['boe'] >= 50: opt += ['Tipp: Gartenmöbel und Mülltonnen lieber sichern.', 'Alles, was im Garten locker steht, besser festmachen.']
    elif st == 'regen' and d['tmax'] > 2: opt += ['Den Regenschirm also besser griffbereit halten.', 'Wer viel unterwegs ist: Regenjacke einpacken.']
    elif st == 'schauer' and d['tmax'] > 2: opt += ['Ein kleiner Schirm in der Tasche schadet nicht.', 'Für den Fall der Fälle: Schirm mitnehmen.']   # 18.12.2026: Schauer ≠ Dauerregen
    elif trocken and 9 <= mo <= 11 and d['sonne'] >= 3 and d['tmax'] >= 5: opt += ['Gutes Wetter, um im Garten noch Laub zu rechen.', 'Ein guter Tag für die letzten Gartenarbeiten.']
    elif trocken and 4 <= mo <= 9 and d['sonne'] >= 5 and d['tmax'] >= 15: opt += ['Wäsche draußen trocknen? Heute klappt das prima.', 'Perfekt, um die Wäsche mal draußen aufzuhängen.']
    elif trocken and d['tmax'] <= 3: opt += ['Für den Spaziergang: Mütze und Handschuhe nicht vergessen.', 'Wer rausgeht, packt sich am besten warm ein.']
    elif trocken and d['sonne'] >= 4 and d['tmax'] < 12: opt += ['Ideal für einen Spaziergang in der Sonne – warm anziehen!', 'Wer kann, nutzt die Sonne für eine Runde an der frischen Luft.']
    return (' ' + frisch(rnd, 'alltag', opt, tage=5)) if opt else ''


def winter_saetze(d, wann, rnd):
    """Nebel am Morgen, Kaltluft in den Tälern, Glätte – nur wenn die Einstufung es hergibt."""
    L = lage(d); out = []
    # 23.11.2026 (Kingman): hat Max die DWD-Warnung vor Glätte/Frost bzw. Nebel schon am Anfang genannt, hier nicht nochmal warnen
    WA = warn_arten() if wann.rstrip(',') == 'Heute' else ''
    gewarnt_glatt = any(x in WA for x in ('glätte', 'glatteis', 'frost')); gewarnt_nebel = 'nebel' in WA
    wk_ = wann.rstrip(','); tagname = wk_[3:] if wk_.startswith('Am ') else wk_ if wk_ in TAGE else None   # 07.12.2026: „Am Dienstag“ → Dienstagfrüh
    morgens = {'Heute': 'heute früh', 'Morgen': 'morgen früh'}.get(wk_, (tagname + 'früh') if tagname else 'morgens')
    tagwort = {'Heute': 'heute', 'Morgen': 'morgen'}.get(wk_, ('am ' + tagname) if tagname else '')
    N = d.get('nied') or {}
    if L['glaette'] == 'glatteis' and N.get('gefr') and not N.get('nacht_gefr'):   # 07.12.2026: gefrierender Regen tagsüber
        zeit = {'vm': 'am Vormittag', 'nm': 'am Nachmittag', 'ab': 'am Abend'}
        wann_ = ' und '.join(zeit[k] for k in N.get('gefr_wann', []) if k in zeit) or 'tagsüber'
        tag_ = tagwort
        if tag_.startswith('am ') and wann_ != 'tagsüber':   # „am Dienstagvormittag“ statt „am Dienstag am Vormittag“
            wann_ = ' und '.join('am ' + tag_[3:] + {'vm': 'vormittag', 'nm': 'nachmittag', 'ab': 'abend'}[k] for k in N.get('gefr_wann', []) if k in zeit)
        elif tag_: wann_ = tag_ + ' ' + wann_
        wann_ = wann_[0].upper() + wann_[1:]
        out.append(frisch(rnd, 'glatteis_t', ['Achtung: Gefrierender Regen – Glatteisgefahr! %s friert der Regen auf dem kalten Boden sofort fest. Fahrt langsam und passt auch zu Fuß gut auf!' % wann_,
                                              'Ganz wichtig: %s fällt gefrierender Regen – Glatteisgefahr! Straßen und Gehwege werden spiegelglatt.' % wann_]))
    elif L['glaette'] == 'glatteis' and N.get('nacht_gefr'):
        out.append(frisch(rnd, 'glatteis', ['Achtung: Gefrierender Regen – Glatteisgefahr! %s können Straßen und Gehwege spiegelglatt sein – lasst euch Zeit.' % morgens.capitalize(),
                                            'Ganz wichtig: %s droht Glatteis durch gefrierenden Regen. Fahrt langsam und passt auch zu Fuß gut auf!' % morgens.capitalize()]))
    elif L['glaette'] == 'glatteis':
        out.append(frisch(rnd, 'glatteis', ['Achtung, %s droht Glatteis! Gefrierender Regen macht Straßen und Gehwege spiegelglatt – lasst euch Zeit.' % morgens,
                                            'Ganz wichtig: %s kann es Glatteis geben. Fahrt langsam und passt auch zu Fuß gut auf!' % morgens.capitalize()]))
    elif L['glaette'] == 'naesse':
        out.append(frisch(rnd, 'glaette_n', ['Vorsicht %s: Die nassen Straßen können überfrieren, es kann glatt werden.' % morgens,
                                             '%s heißt es aufpassen – Nässe und Frost, da wird es auf Straßen und Gehwegen schnell rutschig.' % morgens.capitalize()]))
    elif L['glaette'] == 'reif' and gewarnt_glatt: pass   # steht schon in der DWD-Warnung am Anfang
    elif L['glaette'] == 'reif':
        out.append(frisch(rnd, 'glaette_r', ['%s kann Reif auf Brücken und Nebenstraßen für Glätte sorgen.' % morgens.capitalize(),
                                             'Achtet %s auf Reifglätte, vor allem auf Brücken und in schattigen Ecken.' % morgens]))
    elif L['glaette'] == 'schnee' and not (d.get('hoch') or {}).get('schnee') and (N.get('schnee_tal') or N.get('nacht_schnee')):   # 08.12.2026: nur bei Schnee im Tal laut Einstufung
        out.append(frisch(rnd, 'glaette_s', ['Mit dem Schnee wird es %s auch in den Tälern glatt – lieber etwas früher losfahren.' % morgens]))
    elif L['glaette_hoch'] in ('naesse', 'reif', 'glatteis') and not (d.get('hoch') or {}).get('schnee'):
        out.append(frisch(rnd, 'glaette_h', ['Oben auf den Höhen, Richtung Beerfelden, kann es %s glatt sein.' % morgens]))
    if L['nebel'] != 'keiner' and nebel_wind(d):   # (18.11.2026) bei kräftigem Wind hält sich kein Nebel – nicht ansagen
        L = dict(L, nebel='keiner')
    n_vor = len(out)
    if L['nebel'] == 'wahrscheinlich' and gewarnt_nebel:   # gewarnt: nur noch, wie lange er sich hält
        if L['nebel_bis'] and 7 <= L['nebel_bis'] <= 13: out.append('Der Nebel hält sich in den Tälern bis etwa %d Uhr.' % L['nebel_bis'])
    elif L['nebel'] == 'wahrscheinlich':
        bis = (' bis etwa %d Uhr' % L['nebel_bis']) if L['nebel_bis'] and 7 <= L['nebel_bis'] <= 13 else ''
        out.append(frisch(rnd, 'nebel_w', ['%s liegt in den Tälern Nebel%s – Licht an beim Autofahren!' % (morgens.capitalize(), bis),
                                           'Im Mümlingtal hängt %s der Nebel%s. Also: Licht an und mit Abstand fahren.' % (morgens, bis),
                                           '%s gibt es in den Tälern Nebel%s, oben auf den Höhen ist es oft klarer.' % (morgens.capitalize(), bis)]))
    elif L['nebel'] == 'moeglich' and wort_tag(d) != 'neblig':   # Nebel schon im Wettersatz genannt → nicht nochmal „vielleicht“
        out.append(frisch(rnd, 'nebel_m', ['%s ist in den Tälern stellenweise Nebel möglich.' % morgens.capitalize(),
                                           'Hier und da kann sich %s in den Tälern Nebel bilden.' % morgens]))
    if len(out) > n_vor and nebel_gefriert(d):   # 07.12.2026 (Wortschatz 1): gefrierender Nebel / Raureif
        if any('glatt' in x.lower() or 'glätte' in x.lower() for x in out):   # Glätte schon gesagt → nur Raureif (homogen)
            out[-1] += ' ' + frisch(rnd, 'nebel_gefr2', ['Der Nebel gefriert dabei – Raureif macht Bäume und Zäune weiß.', 'Bei Frost gefriert der Nebel, es gibt Raureif.'], tage=3)
        else:
            out[-1] += ' ' + frisch(rnd, 'nebel_gefr', ['Der Nebel gefriert dabei – Raureif macht Bäume und Zäune weiß, Straßen und Brücken können glatt werden.',
                                                        'Bei Frost gefriert der Nebel: Es gibt Raureif, und auf Brücken und Nebenstraßen kann es glatt werden.'], tage=3)
    if L['kaltluft'] and d.get('frost_min', d['tmin']) <= 3:
        out.append(frisch(rnd, 'kaltluft', ['In der klaren Nacht sammelt sich die kalte Luft in den Tälern – im Mümlingtal wird es dann kälter als oben auf den Höhen.',
                                            'Typisch Odenwald: In der klaren Nacht sackt die Kaltluft in die Täler, da ist es unten frostiger als oben.',
                                            'Kleine Besonderheit: Nachts ist es diesmal in den Tälern kälter als auf den Höhen, weil sich die kalte Luft unten sammelt.']))
    dwd_sn = N.get('nacht_dwd_schnee') or N.get('dwd_schnee_wann')
    if dwd_sn and not N.get('schnee_tal') and not N.get('nacht_schnee'):   # 08.12.2026 (Kingman, Korrektur 2): amtliche DWD-Schneefallwarnung
        zs = morgens if N.get('nacht_dwd_schnee') else (tagwort or 'tagsüber')
        if N.get('nacht_dwd_schnee'): zs = 'in der Nacht' if wk_ in ('Heute', 'Morgen') else zs
        out.insert(1 if out else 0, frisch(rnd, 'dwd_schnee', ['%s ist leichter Schneefall möglich, vor allem auf den Höhen – davor warnt auch der Deutsche Wetterdienst.' % (zs[0].upper() + zs[1:]),
                                                               'Der Deutsche Wetterdienst warnt %s vor leichtem Schneefall, vor allem oben auf den Höhen.' % zs]))
    elif (N.get('nacht_matsch') or N.get('matsch')) and not N.get('schnee_tal') and not N.get('nacht_schnee'):   # 07.12.2026: Höhen-Schneematsch
        zm = morgens if N.get('nacht_matsch') else (tagwort or 'tagsüber')
        # 08.12.2026 (Kingman): ausdrücklich dazusagen, dass der Schnee nur die Höhenlagen betrifft
        # 08.12.2026 (Kingman): Tal-Teil nach der Einstufung – bei gefrierendem Regen nicht „bleibt es bei Regen“
        tal_ = 'fällt gefrierender Regen' if (N.get('gefr') or N.get('nacht_gefr')) else 'fällt Schneeregen' if (N.get('mix') or N.get('nacht_mix')) else 'bleibt es bei Regen'
        tal2 = 'gefrierender Regen' if (N.get('gefr') or N.get('nacht_gefr')) else 'Schneeregen' if (N.get('mix') or N.get('nacht_mix')) else 'Regen'
        out.insert(1 if out else 0, frisch(rnd, 'matsch_h', ['Nur auf den Höhen, Richtung Beerfelden, gibt es %s etwas Schnee und Schneematsch – in den Tälern %s.' % (zm, tal_),
                                                             'Schnee gibt es %s nur oben auf den Höhen, dort etwas Schneematsch – in den Tälern fällt %s.' % (zm, tal2)]))
    elif N.get('flocken_h') and not N.get('schnee_tal') and not (d.get('hoch') or {}).get('schnee'):   # 08.12.2026: nur einzelne Modelle sehen Schnee oben
        out.append(frisch(rnd, 'flocken_h', ['Auf den Höhen sind örtlich ein paar Flocken möglich.', 'Oben auf den Höhen kann es örtlich auch mal ein paar Flocken geben.'], tage=3))
    out = out[:2]   # höchstens zwei Hinweise: Glätte vor Nebel vor Kaltluft
    if len(out) == 2 and morgens.lower() in out[0].lower() and morgens.lower() in out[1].lower():   # Zeitangabe nur einmal sagen
        x = out[1]
        x = ('Dazu' + x[len(morgens):]) if x.startswith(morgens.capitalize()) else x.replace(' ' + morgens + ' ', ' dann ', 1)
        out[1] = x
    return (' ' + ' '.join(out)) if out else ''


def kratz_satz(d, rnd, nacht_abschnitt=False):
    """02.12.2026 (Kingman): Scheibenkratzen nur nach der eigenen Einstufung (fb_post.nacht_kratzen) – nicht mehr,
    sobald irgendein Ort 0 Grad hat. Im Nacht-Abschnitt sagt Max bei Frost unter Wolken auch, dass kaum gekratzt werden muss."""
    return ''   # 08.12.2026 (Kingman): Scheibenkratzen raus aus Bildern, Storys und Max

    st = kratzen_stufe(d); N = d.get('nacht') or {}
    if st == 'ueberall':
        return ' ' + frisch(rnd, 'kratzen', ['Also: morgens Scheiben kratzen!', 'Wer früh losmuss: Zeit zum Kratzen einplanen.', 'Eiskratzer also bereitlegen!',
                                             'Plant morgens ein paar Minuten zum Scheibenkratzen ein.'], tage=3)
    if st == 'stellenweise':
        o = (N.get('kratzen_orte') or [])[:2]; ort = ' und '.join(o)
        if N.get('nur_hoehen'): return ' Auf den Höhen, etwa in %s, müsst ihr morgens die Scheiben freikratzen.' % ort
        return ' ' + frisch(rnd, 'kratzen_st', ['Stellenweise, etwa in %s, heißt es morgens Scheiben kratzen.' % ort,
                                                'Wer in %s wohnt, plant morgens besser ein paar Minuten zum Kratzen ein.' % ort], tage=3)
    if nacht_abschnitt and N and (N.get('tal_min') if N.get('tal_min') is not None else 9) <= 1 and (N.get('wolken') or 0) >= 70:
        return ' ' + frisch(rnd, 'kratzen_nein', ['Weil die Wolken dicht bleiben, müsst ihr morgen früh aber kaum kratzen.',
                                                  'Die Wolkendecke schützt aber – Scheibenkratzen dürfte morgen früh kaum nötig sein.'], tage=3)
    return ''


def nacht_text(a, b, rnd):
    """02.12.2026 (Kingman): eigener Abschnitt „Heute Nacht“ im Abendvideo – Himmel und Regen (gemeinsame Einstufung, Abend),
    Tiefstwerte je Ort (fb_post.nacht_kratzen, 20–8 Uhr, wie die Abend-Story), Nebel/Glätte/Kaltluft (winter_saetze) und Kratzen."""
    N = b['nacht']; st, sm, sn = N.get('regen', 'trocken'), N.get('regen_morgen', 'trocken'), N.get('schnee')
    wo = N.get('wolken') if N.get('wolken') is not None else 80
    himmel = 'klar' if wo <= 30 else 'meist bedeckt' if wo >= 70 else 'teils klar, teils wolkig'
    if b.get('nacht_klar') and wo > 30: himmel = 'gebietsweise aufklarend'   # 17.12.2026 (Wächter-Fund): Nacht-Check sieht klare Abkühlung – nicht mehr „meist bedeckt“
    if st in ('regen', 'gewitter'):
        s = frisch(rnd, 'nacht_nass', ['In der Nacht %s es immer wieder.' % ('schneit' if sn else 'regnet'), 'Die Nacht wird nass, es %s öfter.' % ('schneit' if sn else 'regnet')], tage=3)
    elif st == 'schauer':
        s = 'In der Nacht sind ein paar %s möglich.' % ('Schneeschauer' if sn else 'Schauer')
    elif st == 'vereinzelt':
        s = 'Die Nacht bleibt meist trocken, nur vereinzelt kann es mal %s.' % ('flocken' if sn else 'tröpfeln')
    else:
        s = frisch(rnd, 'nacht_trocken', ['Die Nacht bleibt trocken und %s.' % himmel, 'Es bleibt trocken in der Nacht, der Himmel ist %s.' % himmel], tage=3)
    if st in ('trocken', 'vereinzelt') and sm in ('schauer', 'regen', 'gewitter'):   # gegen Morgen (5–7 Uhr) wird es nass
        s = s.replace('Die Nacht bleibt trocken', 'Die Nacht bleibt lange trocken').replace('Es bleibt trocken in der Nacht', 'Es bleibt lange trocken in der Nacht')
        s += ' Gegen Morgen setzt dann %s ein.' % (('Schneefall' if sn else 'Regen') if sm == 'regen' else ('Schneeschauer' if sn else 'erster Regen'))
    lo, hi, H = N.get('tal_min'), N.get('tal_max'), N.get('hoch_min')
    if lo is not None:
        tw = ('auf rund %s Grad' % zahl(lo)) if lo == hi else ('auf %s bis %s Grad' % (zahl(lo), zahl(hi)))
        s += ' ' + frisch(rnd, 'nacht_temp', ['In den Tälern geht es runter %s.' % tw, 'In den Tälern sinken die Werte %s.' % tw,
                                              'In den Tälern kühlt es ab %s.' % tw], tage=3)
        if H is not None and H != lo: s += ' Auf den Höhen sind es %s Grad.' % zahl(H)
        fs_ = frost_stufe(lo, b.get('nacht_ruhig'))   # 19.12.2026 (Kingman): gemeinsame Frost-Regel
        if fs_ == 'frost': s += ' Es gibt also verbreitet Frost.' if hi is not None and hi < -1 else ' Stellenweise gibt es leichten Frost.'
        elif fs_ == 'moeglich': s += ' ' + frisch(rnd, 'frost_mgl', ['Frost ist möglich.', 'Leichter Frost ist dabei möglich.'], tage=3)
        elif fs_ == 'boden': s += ' Bodenfrost ist möglich.'
    s += winter_saetze(b, 'Morgen', rnd)
    s += kratz_satz(b, rnd, nacht_abschnitt=True)
    s = homogen(s)   # 07.12.2026 (homogen): keine Doppelungen im Nacht-Abschnitt
    return frisch(rnd, 'abend_ueberg_nacht', ['Kommen wir zur Nacht. ', 'Und was bringt die Nacht? ', 'Werfen wir einen Blick auf die Nacht. ', 'Dann zur kommenden Nacht. '], tage=4) + s


def morgen_kurz(a, b, rnd, heute):
    """07.12.2026 (Kingman, Mittelweg): im Morgenausblick zu morgen nur ein Satz – und nur bei echtem Wetterwechsel.
    Gibt (Satz oder '', Hinweis auf den Abend) zurück."""
    sb, sa = stufe(b), stufe(a); N = b.get('nied') or {}
    was = None
    if N.get('schnee_tal'): was = 'winterlich, mit Schnee'
    elif sb == 'gewitter': was = 'gewittrig'
    elif b.get('boe', 0) >= 60: was = 'stürmisch'
    elif sb in ('regen', 'schauer') and sa in ('trocken', 'vereinzelt'): was = 'nass und ungemütlich'
    elif sb in ('trocken', 'vereinzelt') and sa in ('regen', 'schauer', 'gewitter'): was = 'wieder trockener'
    elif b['tmax'] - a['tmax'] >= 5: was = 'deutlich milder'
    elif a['tmax'] - b['tmax'] >= 5: was = 'deutlich kälter'
    elif b.get('sonne', 0) >= 5 and a.get('sonne', 0) < 2: was = 'deutlich freundlicher'
    abend = 'heute Abend um 19 Uhr im Abendausblick'   # 08.12.2026: auch sonntags (Wochenausblick gestrichen)
    if was:
        return frisch(rnd, 'mw_wechsel', ['Morgen wird’s %s – mehr dazu %s.' % (was, abend),
                                          'Und morgen? Da wird’s %s. Alles Genaue gibt’s %s.' % (was, abend),
                                          'Kleiner Vorgeschmack: Morgen wird’s %s – die Details %s.' % (was, abend)], tage=3)
    return frisch(rnd, 'mw_ruhig', ['Wie’s morgen wird, verrate ich euch %s.' % abend,
                                    'Und wie’s morgen weitergeht, erfahrt ihr %s.' % abend,
                                    'Den Blick auf morgen gibt’s %s.' % abend], tage=3)


SAISON_DATEI = os.path.join(FB, 'saison.json')   # 07.12.2026: „erster Schnee im Tal“ dieser Saison (Station misst keinen Schnee)


def saison_start(tag):
    """Saison für „erster Frost / Eistag / Schnee“: 1. August bis 31. Juli."""
    return dt.date(tag.year if tag.month >= 8 else tag.year - 1, 8, 1)


def saison_wort(tag): return 'in diesem Herbst' if 8 <= tag.month <= 11 else 'in diesem Winter'


def saison_erst(d, rnd):
    """07.12.2026 (Kingman, Wortschatz 5): „der erste Eistag / Frost / Schnee bis in die Täler in diesem Winter“.
    Eistag/Frost aus dem Stationsarchiv (nur, wenn das Archiv die ganze Saison abdeckt), Schnee aus fb/saison.json."""
    tag = d['datum'] if isinstance(d['datum'], dt.date) else dt.date.fromisoformat(str(d['datum'])); st = saison_start(tag); sw = saison_wort(tag)
    A = _archiv_tage(); alle = sorted(A)
    voll = bool(alle) and alle[0] <= st
    vorher = [A[t] for t in alle if st <= t < tag]
    out = []
    if voll and d['tmax'] < 0 and not any(hi is not None and hi < 0 for hi, lo, rr in vorher):
        out.append(frisch(rnd, 'erst_eis', ['Das wäre übrigens der erste Eistag %s.' % sw, 'Es wäre der erste Eistag %s.' % sw], tage=2))
    elif voll and d.get('frost_min', d['tmin']) < 0 and not any(lo is not None and lo <= 0 for hi, lo, rr in vorher):
        out.append(frisch(rnd, 'erst_frost', ['Das wäre übrigens der erste Frost %s.' % sw, 'Es wäre der erste Frost %s.' % sw], tage=2))
    N = d.get('nied') or {}
    if N.get('schnee_tal') and (d.get('schnee') or 0) >= 0.5:
        try: S = json.load(open(SAISON_DATEI, encoding='utf-8'))
        except Exception: S = {}
        frueher = [x for x in S.get('schnee_tal', []) if st.isoformat() <= x < tag.isoformat()]
        if not frueher:
            out.append(frisch(rnd, 'erst_schnee', ['Das wäre der erste Schnee bis in die Täler %s.' % sw, 'Es wäre der erste Schnee im Tal %s.' % sw], tage=2))
        if tag.isoformat() not in S.get('schnee_tal', []):
            S.setdefault('schnee_tal', []).append(tag.isoformat()); S['schnee_tal'] = sorted(S['schnee_tal'])[-60:]
            try: json.dump(S, open(SAISON_DATEI, 'w', encoding='utf-8'), ensure_ascii=False)
            except Exception as e: print('saison.json nicht gespeichert:', e)
    return (' ' + ' '.join(out)) if out else ''


def nebel_gefriert(d):
    """07.12.2026 (Wortschatz 1): Nebel bei Frost am Morgen → gefrierender Nebel, Raureif (Stundenwerte 5–10 Uhr bzw. Modell-Code 48)."""
    St = [x for x in d.get('stunden') or [] if 4 <= x['h'] <= 10]
    kalt = [x['t'] for x in St if x.get('t') is not None]
    return (bool(kalt) and min(kalt) <= -0.5) or sum(x.get('code') == 48 for x in St) >= 2


def cm_txt(x):
    """07.12.2026: Neuschnee-Menge gesprochen, als Spanne (Modelle sind bei Schnee unsicher)."""
    return 'ein bis zwei Zentimeter' if x < 2 else 'zwei bis fünf Zentimeter' if x < 5 else 'fünf bis zehn Zentimeter' if x < 10 else 'mehr als zehn Zentimeter'


def tagtext(d, wann, nachtfrost=True, hoch_temp=True, winter=True, nacht_vorn=False, nur_nacht=False):
    """Tagesvorhersage in wechselnden, gesprochen klingenden Formulierungen (pro Tag fest, damit Tests gleich bleiben)."""
    rnd = random.Random('tag' + str(d['datum']) + wann)
    W, w, t = wann, wort_tag(d), zahl(d['tmax'])
    Wk = W.rstrip(',')
    adj = ADJ.get(w, 'wechselhaft')
    if w == 'neblig' and d.get('sonne', 0) >= 3: adj = 'nach Nebel am Morgen freundlich'
    # 08.12.2026: nach Doppelpunkt/Gedankenstrich steht der Nominativ („gefrierender Regen“, nicht „gefrierenden Regen“)
    an = re.sub(r'\b(gefrierend|leicht|kräftig|stark|anhaltend|einzeln)en (Regen|Schauer|Sprühregen|Schneeregen|Schneefall|Schnee)\b', r'\1er \2', art(d))
    A = an[0].upper() + an[1:]
    opt = ['%s gibt es %s bei Höchstwerten um %s Grad.' % (W, art(d), t),
           '%s wird es %s, bei rund %s Grad.' % (W, adj, t),
           '%s erwarten wir %s – die Temperatur schafft es auf etwa %s Grad.' % (W, art(d), t),
           '%s: %s, und das Thermometer klettert auf %s Grad.' % (Wk, A, t),
           '%s zeigt sich das Wetter %s, die Höchstwerte liegen bei %s Grad.' % (W, adj, t),
           '%s haben wir %s, bei bis zu %s Grad.' % (W, art(d), t),
           '%s heißt es: %s, bei etwa %s Grad.' % (W, an, t),
           '%s bekommen wir %s – und um die %s Grad.' % (W, art(d), t),
           '%s wird es %s. Die Temperatur: rund %s Grad.' % (W, adj, t)]
    if Wk in ('Heute', 'Morgen'):
        opt += ['Und wie wird es %s? %s, bei rund %s Grad.' % (Wk.lower(), A, t),
                'Was bringt der Tag %s? %s, und das Thermometer zeigt bis zu %s Grad.' % (Wk.lower(), A, t)]
    if d['tmax'] < 0:   # 24.11.2026: eigene Sätze bei Dauerfrost – 07.12.2026: „Dauerfrost“ sagt jetzt der Eistag-Satz (keine Doppelung)
        opt += ['%s heißt es Jacke an – %s, und nur rund %s Grad.' % (W, an, t),
                '%s bleibt es eisig kalt: %s, höchstens %s Grad.' % (W, an, t)]
    elif d['tmax'] <= 10 and d['tmax'] - klima_tmax(d['datum']) < 4:   # 24.11.2026; 10.12.2026 (Kingman): kein „frisch/kühl“, wenn es für die Jahreszeit deutlich zu mild ist
        opt += ['%s wird es %s, und das Thermometer kommt über %s Grad nicht hinaus.' % (W, adj, t),
                '%s bleibt es frisch: %s, mit höchstens %s Grad.' % (W, an, t),
                '%s gibt es %s, und bei %s Grad ist schon Schluss.' % (W, art(d), t),
                '%s wird es ungemütlich: %s und nur um die %s Grad.' % (W, an, t),
                '%s bleibt es kühl: %s, höchstens %s Grad.' % (W, an, t),
                '%s heißt es Jacke an – %s, und nur rund %s Grad.' % (W, an, t)]
        if 'sonn' in adj: opt.append('%s wird es %s – mehr als %s Grad schafft die Sonne aber nicht.' % (W, adj, t))
    # 27.11.2026 Idee 5: typische Wettersprecher-Wendungen
    if d['sonne'] < 1 and d['tmax'] < 15:
        opt += ['%s lässt sich die Sonne kaum blicken – %s, bei %s Grad.' % (W, art(d), t)]
        if not nass_tag(d):   # 02.12.2026: der Satz nennt das Wetter nicht – an Regentagen fiel der Regen sonst unter den Tisch
            opt += ['%s bleibt die Sonne hinter den Wolken versteckt, die Höchstwerte liegen bei %s Grad.' % (W, t)]
    if 0 <= d['tmax'] <= 5: opt.append('%s kommen die Temperaturen kaum aus dem Keller: %s, höchstens %s Grad.' % (W, art(d), t))
    if d['sonne'] >= 6 and d['tmax'] < 15: opt.append('%s gibt es eine ordentliche Portion Sonne – %s, bei %s Grad.' % (W, art(d), t))
    if d['tmax'] >= 22: opt += ['%s wird es %s – und mit %s Grad schön warm.' % (W, adj, t),
                                '%s wird es richtig angenehm: %s bei %s Grad.' % (W, art(d), t)]
    s = frisch(rnd, 'tag', opt)
    rz = regenzeit(d)
    sf = stufe(d)
    if rz and rz != 'GANZTAGS' and (d.get('rp') or 0) >= 30: rz = None   # 20.12.2026: Regenbalken sagen die Tageszeiten genauer (sonst „am Vormittag“ vs. „ab vormittags trocken“)
    if rz == 'GANZTAGS':
        s += ' ' + (frisch(rnd, 'schauerzeit', ['Schauer sind den ganzen Tag über möglich.', 'Mit Schauern müsst ihr den ganzen Tag rechnen.']) if sf == 'schauer'
                    else frisch(rnd, 'regenzeit', ['Den Schirm braucht ihr den ganzen Tag.', 'Nass bleibt es den ganzen Tag über.', 'Mit Regen müsst ihr den ganzen Tag rechnen.']) if sf in ('regen', 'gewitter') and w not in ('Regen',) else '')
        s = s.rstrip()
    elif rz and sf == 'schauer':
        s += ' ' + frisch(rnd, 'schauerzeit', ['Örtlich sind %s Schauer möglich.' % rz, 'Schauer gibt es am ehesten %s – nicht überall, aber hier und da.' % rz,
                                               'Ein Schirm schadet nicht, %s kann es örtlich schauern.' % rz])
    elif rz and sf in ('regen', 'gewitter') and w not in ('Regen',):
        s += ' ' + frisch(rnd, 'regenzeit', ['Regen ist vor allem %s wahrscheinlich.' % rz, 'Den Schirm braucht ihr vor allem %s.' % rz,
                                             'Nass werden kann es %s.' % rz, 'Mit Regen müsst ihr vor allem %s rechnen.' % rz,
                                             'Wenn es regnet, dann am ehesten %s.' % rz, 'Schirm einpacken – vor allem %s kann es nass werden.' % rz])
    elif sf == 'vereinzelt':
        s += ' ' + frisch(rnd, 'vereinzelt', ['Meist bleibt es trocken, nur vereinzelt ist ein kurzer Schauer möglich.',
                                              'Ganz ausschließen lässt sich ein einzelner Schauer nicht, meistens bleibt es aber trocken.'])
    ex = []   # 07.12.2026 (Kingman „homogen“): Zusatzsätze sammeln, höchstens zwei nach Wichtigkeit (Priorität, Satz)
    tv = d.get('tmax_vor')   # 07.12.2026 (Wortschatz 2b): Temperatursturz / kräftiger Anstieg gegenüber dem Vortag (heute macht das vergleich_gestern)
    if tv is not None and Wk != 'Heute':
        vt = 'heute' if Wk == 'Morgen' else 'am Vortag'; dd = round(d['tmax'] - tv)
        if dd <= -6: ex.append((3, frisch(rnd, 'sturz', ['Ein richtiger Temperatursturz: Das sind rund %s Grad weniger als %s.' % (zahl(-dd), vt), 'Da purzeln die Temperaturen – rund %s Grad weniger als %s.' % (zahl(-dd), vt)], tage=3)))
        elif dd >= 6: ex.append((3, frisch(rnd, 'anstieg', ['Ein kräftiger Temperaturanstieg: rund %s Grad mehr als %s.' % (zahl(dd), vt), 'Da geht es mit den Temperaturen deutlich rauf – rund %s Grad mehr als %s.' % (zahl(dd), vt)], tage=3)))
    # 07.12.2026 (Kingman, Wortschatz 2): Eistag = es taut den ganzen Tag nicht (Höchstwert in den Tälern unter 0 Grad)
    if d['tmax'] < 0:
        ex.append((2, frisch(rnd, 'eistag', ['Ein echter Eistag also – es taut den ganzen Tag nicht.', 'Das wird ein Eistag: Den ganzen Tag bleibt es unter null Grad.'], tage=3)))
    # (Wortschatz 7) Auflockerung im Tagesverlauf aus den Stundenwerten: vormittags grau/neblig, nachmittags trocken mit Sonne
    St = {x['h']: x for x in d.get('stunden') or []}
    vm_ = [St[h]['code'] for h in range(7, 12) if h in St]; nm_ = [St[h]['code'] for h in range(13, 17) if h in St]
    if len(vm_) >= 4 and len(nm_) >= 3 and 'Nebel am Morgen' not in art(d):
        grau = sum(c in (3, 45, 48) or c >= 51 for c in vm_) / len(vm_); hell = sum(c <= 2 for c in nm_) / len(nm_)
        nm_trocken = (d.get('nied') or {}).get('nm', stufe(d)) in ('trocken', 'vereinzelt')
        if grau >= 0.8 and hell >= 0.65 and nm_trocken:
            ex.append((5, frisch(rnd, 'auflockern', ['Am Nachmittag lockert es auf, dann kommt auch mal die Sonne durch.', 'Im Laufe des Nachmittags zeigen sich Wolkenlücken – es heitert auf.',
                                                  'Nach einem grauen Vormittag lockert es nachmittags auf.'], tage=3)))
        elif sum(c <= 2 for c in vm_) / len(vm_) >= 0.8 and sum(c in (3,) or c >= 51 for c in nm_) / len(nm_) >= 0.65:
            ex.append((5, frisch(rnd, 'zuziehen', ['Am Nachmittag ziehen dann Wolken auf.', 'Später am Tag zieht es zu.'], tage=3)))
    N_ = d.get('nied') or {}
    if N_.get('schnee_tal') and (d.get('schnee') or 0) >= 1:   # (Wortschatz 3) Neuschnee im Tal nur, wenn die Einstufung Schnee im Tal sieht
        ex.append((1, frisch(rnd, 'neuschnee_t', ['Auch in den Tälern sind %s Neuschnee möglich.' % cm_txt(d['schnee']), 'In den Tälern kommen etwa %s Neuschnee zusammen.' % cm_txt(d['schnee'])], tage=3)))
    se = saison_erst(d, rnd).strip()   # 07.12.2026 (Wortschatz 5)
    if se:
        if Wk == 'Heute': se = se.replace('Das wäre übrigens', 'Das ist übrigens').replace('Es wäre', 'Es ist').replace('Das wäre', 'Das ist'); d['_saison_gesagt'] = True
        ex.append((4, se))
    if any('Eistag' in x for p_, x in ex if p_ == 4) and any(p_ == 2 for p_, x in ex):   # (2) Eistag nur einmal nennen
        ex = [e for e in ex if e[0] not in (2, 4)] + [(2, 'Ein echter Eistag – und zwar der erste %s: Es taut den ganzen Tag nicht.' % saison_wort(d['datum']))]
    ex = [x for _, x in sorted(ex, key=lambda e: e[0])[:2]]
    if ex: s += ' ' + ' '.join(ex)
    s += wind_satz(d, rnd)   # (1) feste Reihenfolge: Wind gehört zum Tag
    i0 = len(s)   # 07.12.2026: Beginn Nacht-Teil (für nacht_vorn)
    fs_ = frost_stufe(d.get('frost_min', d['tmin']), d.get('nacht_ruhig'))   # 19.12.2026 gemeinsame Frost-Regel
    if nachtfrost and round(d.get('frost_min', d['tmin'])) == 0:
        # 02.12.2026 (Kingman): genau 0 Grad am kältesten Ort ist kein „Frost“ – nur „bis an den Gefrierpunkt“
        tg_ = TAGE[d['datum'].weekday()]; zum = ('In der Nacht zum %s' % tg_) if Wk not in ('Heute',) else 'In der Nacht'
        if round(d['tmin']) != 0:
            s += ' ' + frisch(rnd, 'null2', ['%s kühlt es in den Tälern auf %s Grad ab, stellenweise bis an den Gefrierpunkt.' % (zum, zahl(d['tmin'])),
                                             '%s geht es in den Tälern auf %s Grad runter, an den kältesten Stellen bis null Grad.' % (zum, zahl(d['tmin']))])
        else:
            s += ' ' + frisch(rnd, 'null1', ['%s geht es bis an den Gefrierpunkt.' % zum, '%s rutschen die Werte auf null Grad.' % zum])

    elif nachtfrost and fs_ == 'moeglich':   # 19.12.2026: bis −1 Grad nur „Frost möglich“
        tg_ = TAGE[d['datum'].weekday()]; zum = ('In der Nacht zum %s' % tg_) if Wk not in ('Heute',) else 'In der Nacht'
        s += ' ' + frisch(rnd, 'frost_mgl1', ['%s geht es in den Tälern bis %s Grad runter, Frost ist möglich.' % (zum, zahl(d.get('frost_min', d['tmin']))),
                                              '%s kühlt es stellenweise auf %s Grad ab – Frost ist möglich.' % (zum, zahl(d.get('frost_min', d['tmin'])))])
    elif nachtfrost and d.get('frost_min', d['tmin']) <= 0 and round(d['tmin']) != round(d.get('frost_min', d['tmin'])):
        # 23.11.2026 (Kingman, Variante 1): Tafel zeigt das Tal-Mittel, Max nennt beide Werte – passt dann zur Tafel
        t_, k_ = zahl(d['tmin']), zahl(d['frost_min']); tg_ = TAGE[d['datum'].weekday()]
        zum = ('in der Nacht zum %s' % tg_) if Wk not in ('Heute',) else 'heute Nacht'
        s += ' ' + frisch(rnd, 'frost2', ['%s geht es in den Tälern auf %s Grad runter, stellenweise sogar bis %s Grad.' % (zum[0].upper() + zum[1:], t_, k_),
                                          '%s gibt es Frost: in den Tälern um %s Grad, an den kältesten Stellen bis %s.' % (zum[0].upper() + zum[1:], t_, k_),
                                          'Frostig wird es %s – in den Tälern %s Grad, stellenweise %s Grad.' % (zum, t_, k_)])
    elif nachtfrost and d.get('frost_min', d['tmin']) <= 0:   # Frost nach dem kältesten Talort (Nacht VOR diesem Tag)
        n = zahl(d.get('frost_min', d['tmin'])); tg_ = TAGE[d['datum'].weekday()]
        s += ' ' + frisch(rnd, 'frost', ['In der Nacht zum %s wird es frostig, bis %s Grad.' % (tg_, n),
                                         'In der Nacht zum %s geht es runter auf %s Grad.' % (tg_, n),
                                         'Achtung, in der Nacht zum %s gibt es Frost, bis %s Grad.' % (tg_, n),
                                         'In der Nacht zum %s friert es, bis %s Grad.' % (tg_, n)]) if Wk not in ('Heute',) else ' ' + frisch(rnd, 'frost', ['In der Nacht wird es frostig, bis %s Grad.' % n,
                                         'Nachts geht es runter auf %s Grad.' % n,
                                         'Und Achtung, in der Nacht gibt es Frost, bis %s Grad.' % n,
                                         'Nachts friert es, mit bis zu %s Grad.' % n,
                                         'In der Nacht rutschen die Werte auf %s Grad.' % n,
                                         'Nachts wird es mit %s Grad richtig frostig.' % n,
                                         'Und nachts? Frost, bis %s Grad.' % n])
    elif nachtfrost and fs_ == 'boden':   # 19.12.2026 gemeinsame Frost-Regel (1 Grad immer, 2 Grad ohne dichte Wolken/Wind)
        tg_ = TAGE[d['datum'].weekday()]; zum = ('In der Nacht zum %s' % tg_) if Wk not in ('Heute',) else 'In der Nacht'
        s += ' ' + frisch(rnd, 'bodenfrost', ['%s ist Bodenfrost möglich.' % zum, '%s kann es in Bodennähe frieren – Bodenfrost ist drin.' % zum], tage=3)
    if nachtfrost and fs_ == 'moeglich' and round(d.get('frost_min', d['tmin'])) == 0: s += ' Frost ist möglich.'   # 19.12.2026
    if nachtfrost: s += kratz_satz(d, rnd)   # 02.12.2026: Kratzen nur nach der Kratz-Einstufung
    i1 = len(s)
    H = d.get('hoch')   # Höhenlagen des Odenwaldkreises (Oberzent, Mossautal)
    if H:
        L_ = d.get('lage') or {}; glatt_schon = L_.get('glaette', 'keine') != 'keine' or L_.get('gefr')   # (2) Glätte nur einmal
        viele_zahlen = s.count('Grad') >= 3   # (6) Zahlen sparen
        hoehe_schon = bool(re.search(r'Höhen[^.!?]*Schnee|Schnee[^.!?]*Höhen', s))   # 08.12.2026 (Kingman): Höhen-Schnee nur einmal sagen
        if H['schnee'] and hoehe_schon:
            if (H.get('schnee_cm') or 0) >= 1: s += ' Auf den Höhen sind %s Neuschnee drin.' % cm_txt(H['schnee_cm'])
        elif H['schnee']:
            s += ' ' + rnd.choice(['Auf den Höhen, etwa rund um Beerfelden, kann es dabei schneien%s.' % ('' if glatt_schon else ' – da wird es glatt'),
                                    'Oben auf den Höhen, Richtung Oberzent, fällt das Ganze als Schnee. Also vorsichtig fahren!',
                                    'Und wer hoch hinaus muss: Auf den Odenwaldhöhen ist Schnee drin, bei rund %s Grad.' % zahl(H['tmax'])])
            if (H.get('schnee_cm') or 0) >= 1: s += ' Dort sind %s Neuschnee drin.' % cm_txt(H['schnee_cm'])   # 07.12.2026 (Wortschatz 3)
        elif H.get('tmax') is not None and H['tmax'] < 0 <= d['tmax']:   # 07.12.2026 (Wortschatz 2): Eistag nur oben
            s += ' ' + frisch(rnd, 'eistag_h', ['Auf den Höhen wird es ein Eistag, da taut es den ganzen Tag nicht.', 'Oben auf den Höhen bleibt es ganztags unter null Grad.'], tage=3)
        elif hoch_temp and d['tmax'] - H['tmax'] >= 2 and viele_zahlen:
            s += ' ' + frisch(rnd, 'hoch_ohne_zahl', ['Oben auf den Höhen bleibt es ein paar Grad kühler.', 'Auf den Höhen ist es dagegen %s frischer.' % ('deutlich' if d['tmax'] - H['tmax'] >= 4 else 'etwas')], tage=3)
        elif hoch_temp and d['tmax'] - H['tmax'] >= 2:   # entfällt, wenn gleich danach die Kreiskarte die Orte nennt
            s += ' ' + rnd.choice(['Auf den Höhen, etwa in Oberzent, sind es nur rund %s Grad.' % zahl(H['tmax']),
                                    'Oben auf den Höhen wird es mit etwa %s Grad %s frischer als in den Tälern.' % (zahl(H['tmax']), 'deutlich' if d['tmax'] - H['tmax'] >= 4 else 'etwas'),
                                    'Richtung Beerfelden und Mossautal bleibt es kühler, um %s Grad.' % zahl(H['tmax'])])
        if nachtfrost and H['tmin'] <= 0 < d.get('frost_min', d['tmin']):
            s += ' ' + rnd.choice(['Nachts friert es auf den Höhen, bis %s Grad.' % zahl(H['tmin']),
                                    'Auf den Höhen gibt es nachts leichten Frost, bis %s Grad.' % zahl(H['tmin'])])
    # (14.11.2026) alte Regel „Regen auf gefrorenen Boden“ entfernt – Glätte sagt nur noch die gemeinsame Einstufung (winter_saetze)
    i2 = len(s)
    if winter: s += winter_saetze(d, wann, rnd)   # abends sagt das der Nacht-Abschnitt
    i3 = len(s)
    # 07.12.2026 (Kingman „homogen“, 1/5): Reihenfolge Tag – Wind – Nacht – Glätte/Nebel – Höhen – Alltagstipp;
    # nach einer ernsten Lage (Glatteis, Schnee im Tal, Sturm) kein lockerer Alltagstipp
    N2 = d.get('nied') or {}; L2 = d.get('lage') or {}
    ernst = L2.get('glaette') == 'glatteis' or L2.get('gefr') or N2.get('schnee_tal') or d.get('boe', 0) >= 65
    al = '' if ernst else alltag(d, wann, rnd)   # 27.11.2026 Idee 4
    tag_, nacht_, hoehen_, winter_ = s[:i0], s[i0:i1], s[i1:i2], s[i2:i3]
    # 08.12.2026 (Kingman): Höhen-Schnee nur einmal – sagt es schon der Winter-Satz (mit Tal-Hinweis), fällt der allgemeine Höhen-Schneesatz weg
    HS_ = r'Höhen[^.!?]*(Schnee|schneien)|(Schnee|schneien)[^.!?]*Höhen'
    if re.search(HS_, winter_):
        sz = re.split(r'(?<=[.!?])\s+', hoehen_.strip())
        sz = [x for x in sz if x and not re.search(HS_, x) and x != 'Also vorsichtig fahren!']
        hoehen_ = (' ' + ' '.join(sz).replace('Dort sind ', 'Auf den Höhen sind ')) if sz else ''
    if nur_nacht: return homogen((nacht_ + winter_).strip())
    if nacht_vorn and (nacht_.strip() or winter_.strip()):   # 07.12.2026: erst die Nacht davor, dann der Tag
        return homogen((nacht_ + winter_).strip() + ' ' + (tag_ + hoehen_ + al).strip())
    return homogen((tag_ + nacht_ + winter_ + hoehen_ + al).strip())


def wind_satz(d, rnd):
    """Böen-Satz (bisher am Ende von tagtext) – 07.12.2026 zum Tag gezogen."""
    s = ''
    # 28.11.2026: Hinweise auf uneinige Wettermodelle entfernt (Kingman: „Wir vertrauen darauf, dass die Vorhersage richtig ist“)
    # (18.11.2026) Böen: Tageswert = stärkster Ort im Odenwaldkreis (meist die Höhen) – das sagt Max jetzt dazu,
    # samt Tageszeit, wenn die Spitze nachts liegt; „frischt auf“ nur, wenn der Wind gegenüber dem Vortag wirklich zunimmt.
    b = round(d['boe']); bz = boe_zeit(d)
    if d['boe'] >= 65:   # DWD: Sturmböen 65–89 km/h
        s += ' ' + rnd.choice(['Vorsicht, im Odenwaldkreis sind%s Sturmböen bis %d Kilometer pro Stunde möglich, am stärksten auf den Höhen!' % (bz, b),
                               'Vorsicht beim Wind: Im Odenwaldkreis sind%s Sturmböen bis %d Kilometer pro Stunde drin, am stärksten auf den Höhen.' % (bz, b)])
    elif d['boe'] >= 45:
        vor = d.get('boe_vor')
        if vor is not None and d['boe'] >= vor + 10: s += ' Und der Wind frischt auf, im Odenwaldkreis sind Böen um %d Kilometer pro Stunde drin.' % b
        elif vor is not None and d['boe'] <= vor - 10: s += ' Der Wind lässt nach, es bleibt aber windig – im Odenwaldkreis mit Böen um %d Kilometer pro Stunde.' % b
        else: s += ' Dazu frischer Wind, im Odenwaldkreis mit Böen um %d Kilometer pro Stunde.' % b
    return s


def homogen(text):
    """07.12.2026 (Kingman „homogen“, 2/7): Selbstkontrolle beim Sprechtext – „auf den Höhen“ höchstens zweimal,
    kein Satz doppelt, Glätte-Hinweise ohne „Achtung“ höchstens einmal. Warnungen (Achtung/Vorsicht/Glatteis) bleiben immer."""
    import re as _re
    S = [x for x in _re.split(r'(?<=[.!?])\s+', text.strip()) if x]
    out, hoehen, glatt, gesehen = [], 0, 0, set()
    for x in S:
        k = x.lower(); wichtig = any(w in k for w in ('achtung', 'vorsicht', 'glatteis', 'gefrierend', 'warnung', 'spiegelglatt', 'ganz wichtig'))
        if k in gesehen: continue
        h = k.count('auf den höhen') + k.count('oben auf den höhen') * 0
        if h and hoehen >= 2 and not wichtig and 'schnee' not in k: print('Homogen: gestrichen (Höhen 3x):', x); continue
        gl = ('glatt' in k or 'glätte' in k) and not wichtig
        if gl and glatt >= 1 and 'schnee' not in k and 'raureif' not in k: print('Homogen: gestrichen (Glätte doppelt):', x); continue
        hoehen += h; glatt += 1 if ('glatt' in k or 'glätte' in k) else 0; gesehen.add(k)
        if out:   # (4) Übergänge: gleicher Satzanfang direkt hintereinander → verbinden
            v = out[-1]
            for a_, b_ in (('Auf den Höhen', 'Dort'), ('Oben auf den Höhen', 'Dort oben'), ('In der Nacht', 'Dabei'), ('Morgen früh', 'Dann')):
                if v.startswith(a_) and x.startswith(a_ + ' ') and not wichtig:
                    rest_ = x[len(a_) + 1:]; x = b_ + ' ' + rest_; break
        out.append(x)
    return ' '.join(out)


def boe_zeit(d):
    """Wann am Tag die stärksten Böen kommen – nur wenn die Spitze klar nachts liegt und es tagsüber deutlich ruhiger ist."""
    st = d.get('stunden') or []
    if len(st) < 20: return ''
    pk = max(st, key=lambda x: x['boe'])
    tags = max([x['boe'] for x in st if 7 <= x['h'] <= 20] or [0])
    if not pk['boe'] or tags > pk['boe'] * 0.8: return ''
    if pk['h'] < 6: return ' vor allem in der Nacht und am frühen Morgen'
    if pk['h'] >= 21: return ' vor allem am späten Abend'
    return ''


def komma(v):
    v = round(v, 1)
    return ('minus ' if v < 0 else '') + ('%.1f' % abs(v)).replace('.', ',').replace(',0', '')


def tafel_gestern(g, datum):
    """Tafel zum Rückblick: gestern an der Station Bad König gemessen (Höchst, Tiefst, Regen, Böe)."""
    def k(v): return ('%.1f' % v).replace('.', ',').replace(',0', '')
    w, h = 420, 470
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, w, h], radius=28, fill=(255, 255, 255, 238))
    dr.rounded_rectangle([0, 0, w, 74], radius=28, fill=(70, 80, 110, 255)); dr.rectangle([0, 46, w, 74], fill=(70, 80, 110, 255))
    dr.text((w / 2, 37), 'GESTERN GEMESSEN', font=F(32), fill=(255, 255, 255), anchor='mm')
    dr.text((w / 2, 102), '%s, %d.%d. · Station Bad König' % (TAGE[datum.weekday()], datum.day, datum.month), font=F(20, False), fill=(100, 115, 135), anchor='mm')
    rek = {n['art'] for n in (g.get('jahr') or [])}
    kacheln = [('HÖCHSTWERT', k(g['tmax']) + '°', (230, 100, 40), 'hi'), ('TIEFSTWERT', k(g['tmin']) + '°', (60, 120, 200), 'lo'),
               ('REGEN', (k(g['regen']) + ' l/m²') if g.get('regen') else 'trocken', (40, 110, 200), 'regen'),
               ('STÄRKSTE BÖE', '%d km/h' % round(g.get('boe') or 0), (90, 95, 120), 'boe')]
    for n, (t, v, c, key) in enumerate(kacheln):
        x0 = 20 + (n % 2) * 195; y0 = 130 + (n // 2) * 160
        dr.rounded_rectangle([x0, y0, x0 + 185, y0 + 145], radius=20, fill=tuple(int(255 - (255 - c_) * 0.12) for c_ in c), outline=c, width=3)
        dr.text((x0 + 92, y0 + 28), t, font=F(18), fill=c, anchor='mm')
        dr.text((x0 + 92, y0 + 85), v, font=F(46 if len(v) < 6 else 34), fill=c, anchor='mm')
        if key in rek: dr.text((x0 + 92, y0 + 126), 'JAHRESREKORD!', font=F(16), fill=(200, 40, 40), anchor='mm')
    return im


def gestern_txt(g, rnd):
    """Rückblick: gestern an der Station Bad König gemessen."""
    s = rnd.choice(['Kurzer Blick zurück: An unserer Station in Bad König haben wir gestern höchstens %s Grad gemessen, nachts ging es runter auf %s Grad.',
                    'Gestern an der Station in Bad König gemessen: %s Grad am Tag und %s Grad als Tiefstwert.',
                    'Ein Blick auf die Messwerte von gestern aus Bad König: maximal %s, minimal %s Grad.']) % (komma(g['tmax']), komma(g['tmin']))
    if g['regen'] >= 0.5: s += ' Dazu %s Liter Regen pro Quadratmeter.' % komma(g['regen'])
    elif g['regen'] == 0: s += ' Und es blieb trocken.'
    J = {'hi': ('Neuer Wärmerekord für dieses Jahr', 'Grad'), 'lo': ('Neuer Kälterekord für dieses Jahr', 'Grad'),
         'regen': ('So viel Regen an einem Tag gab es dieses Jahr noch nie', 'Liter pro Quadratmeter'), 'boe': ('Die stärkste Böe des Jahres', 'Kilometer pro Stunde')}
    for n in (g.get('jahr') or [])[:2]:
        t, e = J[n['art']]
        s += ' %s: %s %s an unserer Station! Der alte Rekord lag bei %s.' % (t, komma(n['wert']), e, komma(n['alt']))
    r = g.get('rekord')
    if r:
        if r['seit']:
            d = dt.date.fromisoformat(r['seit'])
            s += ' Und die Nacht heute war mit %s Grad die kälteste seit dem %d. %s!' % (komma(r['wert']), d.day, MONATE[d.month - 1])
        else:
            s += ' Und die Nacht heute war mit %s Grad die kälteste seit Beginn unserer Aufzeichnungen!' % komma(r['wert'])
    return s


def fenster_txt(d, rnd):
    """Kein Zeitfenster-Tipp mehr (auf Wunsch entfernt) – nur noch die Sonnenstunden."""
    if d.get('sonne', 0) >= 2: return ' Insgesamt gibt es heute etwa %d Stunden Sonne.' % round(d['sonne'])
    return ''


def himmel_txt(d, rnd):
    h = d.get('himmel')
    if not h: return ''
    if h['kp'] >= 7 and h['klar']: return 'Und jetzt aufgepasst: Heute Nacht sind sogar Polarlichter bei uns im Odenwald möglich! Schaut mal Richtung Norden. '
    if h['kp'] >= 7: return 'Spannend: Ein Sonnensturm könnte heute Nacht Polarlichter bringen – leider ist es bei uns wohl zu bewölkt. '
    if h['vollmond'] and h['klar']: return 'Heute Abend lohnt der Blick nach oben: Vollmond bei klarem Himmel. '
    if h['vollmond']: return 'Heute ist übrigens Vollmond – mal sehen, ob er sich zwischen den Wolken zeigt. '
    if h['klar']: return rnd.choice(['Heute Abend wird es klar – perfekt für einen Blick auf die Sterne. ', 'Der Himmel klart heute Abend auf, ideal zum Sterne gucken. ']) + ''
    return ''


KURZ = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']
NASS = (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99)


def woche(tage, rnd):
    """Sonntagsvideo: Ausblick auf Montag bis Freitag. Mo–Mi mit Werten, Do/Fr nur als Tendenz (wie auf der Website)."""
    if len(tage) < 5: return None
    vorn, hinten = tage[:3], tage[3:5]
    lo, hi = min(d['tmax'] for d in vorn), max(d['tmax'] for d in vorn)
    t = rnd.choice(['Und weil Sonntag ist: ein Blick auf die neue Woche.', 'Zum Schluss noch der Ausblick auf die neue Woche.', 'Was bringt die neue Woche?'])
    t += ' Von Montag bis Mittwoch gibt es in den Tälern %s Grad.' % ('um ' + zahl(lo) if lo == hi else 'zwischen ' + zahl(lo) + ' und ' + zahl(hi))
    nass = [TAGE[d['datum'].weekday()] for d in vorn if d['code'] in NASS or nass_tag(d)]
    frost = [TAGE[d['datum'].weekday()] for d in vorn if d['tmin'] <= 0]
    def liste(x): return x[0] if len(x) == 1 else ', '.join(x[:-1]) + ' und ' + x[-1]
    if not nass: t += ' Dabei bleibt es meist trocken.'
    elif len(nass) == 3: t += ' Nass wird es leider an allen drei Tagen.'
    else: t += ' Regen gibt es vor allem am %s.' % liste(nass)
    if frost: t += ' Frost in der Nacht auf %s.' % liste(frost)
    sn = [d for d in vorn if d.get('hoch') and d['hoch']['schnee']]
    if sn: t += ' Auf den Höhen kann es am %s schneien.' % liste([TAGE[d['datum'].weekday()] for d in sn])
    hx = sum(d['tmax'] for d in hinten) / 2
    tr = 'milder' if hx - hi >= 2 else 'kühler' if hx - lo <= -2 else 'ähnlich'
    hn = sum(1 for d in hinten if d['code'] in NASS or nass_tag(d))
    t += ' Zum Ende der Woche zeigt die Tendenz: %s%s.' % ({'milder': 'eher milder', 'kühler': 'eher kühler', 'ähnlich': 'ähnliche Temperaturen'}[tr],
                                                          ', und eher nass' if hn == 2 else ', mit etwas Regen' if hn == 1 else ', und eher trocken')
    zeilen = ['%s  %s  %d° / %d°' % (KURZ[d['datum'].weekday()], wort_tag(d).replace('heiter bis wolkig', 'heiter'), d['tmax'], d['tmin']) for d in vorn]
    zeilen.append('Do–Fr: Tendenz %s' % {'milder': 'milder', 'kühler': 'kühler', 'ähnlich': 'gleichbleibend'}[tr])
    return t, zeilen



def skript_woche(days, warn, heute):
    """Sonntagabend-Video aus dem Studio: Wochenausblick Montag–Freitag (Mo–Mi mit Werten, Do/Fr Tendenz)."""
    rnd = random.Random('woche' + heute.isoformat())
    woch = days[1:6]
    m0, f0 = woch[0]['datum'], woch[-1]['datum']
    seg = [dict(art='intro', bg='studio',
                tafel_img=tafel_text('DIE NEUE WOCHE', ['%d. %s – %d. %s' % (m0.day, MONATE[m0.month - 1], f0.day, MONATE[f0.month - 1]),
                                                        '• Montag bis Mittwoch', '• Tendenz bis Freitag'], (40, 130, 80)),
                text=rnd.choice(['Ei gude, Odenwald! Hier ist euer Max mit dem Wochenausblick aus dem Studio.',
                                 'Guten Abend, Odenwald! Max hier im Studio – Zeit für den Blick auf die neue Woche.',
                                 'Sonntagabend im Odenwald – hier ist Max mit dem Wochenausblick!'])
                + ((' ' + dwd_satz(rnd, warn_txt(warn))) if warn else ''))]
    for k, d in enumerate(woch[:3]):
        wann = TAGE[d['datum'].weekday()]
        seg.append(dict(art='tag', tag=d, titel=wann.upper(), bg='studio',
                        text=('Los geht es mit dem %s. ' % wann if k == 0 else '') + tagtext(d, 'Am %s' % wann)))
    wo = woche(woch, rnd)
    if wo:
        t = wo[0].split('Zum Ende der Woche', 1)
        rest = ('Und zum Ende der Woche' + t[1]) if len(t) > 1 else wo[0]
        seg.append(dict(art='woche', tage=woch, bg='studio', zeilen=wo[1], text=rest + ' Genauer wird es dann im Morgenvideo am jeweiligen Tag.'))
    try:
        tl = TERMINE.woche_liste(heute + dt.timedelta(days=1))
        if tl: seg[-1]['text'] += ' Und im Kalender diese Woche: ' + ', '.join(tl) + '.'
    except Exception as e: print('Termine nicht möglich:', e)
    seg.append(dict(art='outro', bg='studio', text=rnd.choice(['Kommt gut in die neue Woche!', 'Ich wünsch euch einen guten Start in die Woche!',
                                                              'Habt eine gute Woche, und passt auf euch auf!'])
                    + ' Jeden Morgen gibt es euer Wettervideo, und alle Live-Werte findet ihr auf wetter-badkoenig.de.'))
    return seg


def karten_txt(orte, tag, rnd, nacht=False):
    """Satz zur Reliefkarte: wärmster und kühlster Ort (abends: kälteste Nacht)."""
    W = []
    for name, la, lo, seite in ORTE_KARTE:
        d = (orte.get(name) or [None] * (tag + 1))[tag] if orte.get(name) and tag < len(orte[name]) else None
        if d: W.append((name, d.get('tmin_kalt', d['tmin']) if nacht else d['tmax'], d))
    if len(W) < 3: return None
    warm, kalt = max(W, key=lambda x: x[1]), min(W, key=lambda x: x[1])
    if nacht:
        frost = [x for x in W if x[1] <= 0]
        s_ = rnd.choice(['Und so wird die Nacht bei euch im Kreis: ', 'Schauen wir auf die Nacht im Odenwaldkreis: ', 'Die kommende Nacht im Kreis: '])
        if frost:
            if len(frost) >= 3:
                s_ += 'Verbreitet Frost – am kältesten wird es in %s mit %s Grad.' % (kalt[0], zahl(kalt[1]))
            elif len(frost) == 2:
                s_ += 'Frost gibt es in %s und %s, am kältesten wird es in %s mit %s Grad.' % (frost[0][0], frost[1][0], kalt[0], zahl(kalt[1]))
            else:
                s_ += 'Frost gibt es nur in %s mit %s Grad.' % (kalt[0], zahl(kalt[1]))
        else:
            s_ += 'Am kältesten wird es in %s mit %s Grad, am mildesten bleibt es in %s mit %s Grad.' % (kalt[0], zahl(kalt[1]), warm[0], zahl(warm[1]))
        return s_
    if warm[1] == kalt[1]:
        return rnd.choice(['Und das gilt ziemlich genau für den ganzen Kreis – überall um die %s Grad.',
                           'Im ganzen Odenwaldkreis sieht es ähnlich aus: überall rund %s Grad.']) % zahl(warm[1])
    oben = 'oben ' if kalt[0] in ('Oberzent', 'Mossautal') else ''   # 05.12.2026 (Kingman): „oben“ nur bei Orten auf der Höhe, nicht z. B. bei Breuberg im Tal
    return rnd.choice(['Und so verteilt sich das über den Kreis: Am mildesten wird es in %s mit %s Grad, am kühlsten ' + oben + 'in %s mit %s Grad.',
                       'Schauen wir in den ganzen Kreis: %s liegt mit %s Grad vorn, %s bleibt mit %s Grad am kühlsten.',
                       'Im Kreis verteilt sich das so: In %s sind %s Grad drin, in %s nur %s Grad.']) % (warm[0], zahl(warm[1]), kalt[0], zahl(kalt[1]))


def tendenz_satz(b, c, rnd):
    """07.12.2026 (Kingman): Im Abendvideo steht morgen im Fokus – übermorgen nur noch EIN Satz als Tendenz, ohne Zahlen.
    Grundlage: gemeinsame Einstufung (nied, lage) und Höchstwerte im Vergleich zu morgen."""
    tg = TAGE[c['datum'].weekday()]; N = c.get('nied') or {}; L = c.get('lage') or {}; teile = []
    dt_ = (c.get('tmax') or 0) - (b.get('tmax') or 0)
    if dt_ >= 3: teile.append('wird es milder')
    elif dt_ <= -3: teile.append('wird es kälter')
    if N.get('gefr') or N.get('nacht_gefr') or L.get('gefr'): teile.append('es kann Glatteis durch gefrierenden Regen geben')
    elif N.get('schnee_tal') or N.get('nacht_schnee'): teile.append('Schnee ist bis in die Täler möglich')
    else:
        nb, nc = nass_tag(b), nass_tag(c)
        if nc and N.get('mix'): teile.append('es kann Regen und Schneeregen geben')
        elif nc and not nb: teile.append('es wird wieder nasser')
        elif nb and not nc: teile.append('es wird trockener')
        elif nb and nc and regen_vergleich(b, c) == 'mehr': teile.append('es wird deutlich nasser, mit längerem Regen')
        elif nb and nc and regen_vergleich(b, c) == 'weniger': teile.append('es regnet weniger')
        if (N.get('matsch') or N.get('nacht_matsch')): teile.append('auf den Höhen gibt es etwas Schnee und Schneematsch')
    if (c.get('boe') or 0) >= 60: teile.append('der Wind wird kräftig')
    if not teile: return frisch(rnd, 'tendenz_gleich', ['Und am %s? Da bleibt es ähnlich.' % tg, 'Danach, am %s, bleibt es ähnlich.' % tg], tage=4)
    if len(teile) > 2: teile = teile[:2]
    satz = ' und '.join(teile)
    if satz.startswith('wird'): return 'Die Tendenz für %s: Dann %s.' % (tg, satz)
    return 'Die Tendenz für %s: %s.' % (tg, satz[0].upper() + satz[1:])


def silvester_check(a, b, rnd):
    """31.12.2026 (Kingman, nur dieses eine Mal): Feuerwerks-Check für Mitternacht im Abendvideo.
    Stundenwerte aus derselben Basis wie die gemeinsame Einstufung (stunden: rp, boe, t)."""
    def h(tag, std): return next((x for x in tag.get('stunden') or [] if x['h'] == std), None)
    x23, x0, x1, x2 = h(a, 23), h(b, 0), h(b, 1), h(b, 2)
    if not (x23 and x0): return None
    rp = max(x23.get('rp') or 0, x0.get('rp') or 0); spaeter = max((x or {}).get('rp') or 0 for x in (x1, x2))
    boe = round(max(x23.get('boe') or 0, x0.get('boe') or 0)); t = x0.get('t', x23.get('t'))
    s = ['Und jetzt noch ein ganz besonderer Blick, denn heute ist Silvester: der Feuerwerks-Check für Mitternacht!']
    if rp < 30: s.append('Um 0 Uhr bleibt es nach jetzigem Stand trocken.' + (' Der Regen kommt erst später in der Nacht.' if spaeter >= 50 else ''))
    elif rp < 60: s.append('Um Mitternacht kann ein Schauer durchziehen – den Schirm also in Reichweite lassen.')
    else: s.append('Um Mitternacht ist Regen wahrscheinlich – die Raketen also möglichst trocken lagern, bis es losgeht.')
    if boe < 35: s.append('Der Wind ist schwach, die Raketen steigen also schön gerade nach oben.')
    elif boe < 55: s.append('Es weht ein böiger Wind mit Böen um %s Kilometer pro Stunde – Raketen nur senkrecht aus einer festen Halterung starten und genug Abstand halten.' % zahl(boe))
    else: s.append('Es ist stürmisch mit Böen um %s Kilometer pro Stunde – lieber auf Raketen verzichten und Abstand halten.' % zahl(boe))
    if t is not None: s.append('Dazu um die %s Grad – also warm anziehen!' % zahl(round(t)))
    s.append('Kurz gesagt: gutes Raketenwetter!' if rp < 30 and boe < 35 else 'Kurz gesagt: Feuerwerk geht, aber mit etwas Vorsicht.' if rp < 60 and boe < 55 else 'Kurz gesagt: kein ideales Raketenwetter.')
    s.append('Kommt gut und sicher ins neue Jahr!')
    regen = 'trocken' if rp < 30 else 'Schauer möglich' if rp < 60 else 'Regen wahrscheinlich'
    wind = 'schwach' if boe < 35 else 'böig, um %d km/h' % boe if boe < 55 else 'stürmisch, um %d km/h' % boe
    return dict(art='tag', bg='studio', titel='FEUERWERKS-CHECK',
                tafel_img=tafel_text('FEUERWERKS-CHECK', ['Mitternacht, 0 Uhr', '• Regen: ' + regen, '• Wind: ' + wind] + (['• um %d Grad' % round(t)] if t is not None else []), (90, 40, 110)),
                text=' '.join(s))


def skript_abend(days, warn, heute, orte=None):
    """Abendvideo (Studio): Rückblick auf heute, Ausblick auf morgen/übermorgen (freitags aufs Wochenende)."""
    rnd = random.Random('abend' + heute.isoformat())
    a = days[0]
    WARMER_ABEND[0] = a['tmax'] >= 25
    wochenende = heute.weekday() == 4   # Freitag
    paar = days[1:3]
    seg = [dict(art='intro', bg='studio', tafel_img=tafel_text('GUTEN ABEND', ['%s, %d. %s' % (TAGE[heute.weekday()], heute.day, MONATE[heute.month - 1]), '• Der Tag in Zahlen', '• Das Wochenende' if wochenende else '• Der Blick auf morgen'], (40, 30, 100)), text=(frisch(rnd, 'abend_gruss',
        ['Guten Abend, Odenwald! Euer Max meldet sich aus dem Studio.',
         'Ei gude wie, Odenwald – hier ist euer Abendwetter mit Max.',
         'Schön, dass ihr einschaltet: Max hier mit dem Odenwald-Wetter am Abend.',
         'N’Abend, Odenwald! Kaffee steht bereit – Max hier, mit dem Wetter vom Tag und für morgen.',
         'Hallo zusammen und guten Abend! Hier ist Max im Studio – schauen wir, was der Tag gebracht hat.',
         'Feierabend im Odenwald – und Zeit für euer Abendwetter. Max hier, schön, dass ihr dabei seid!',
         'Guten Abend aus dem Studio in Bad König! Max hier – los geht’s mit dem Tag in Zahlen.'])
        ).replace(' – los geht’s mit dem Tag in Zahlen.', '.' if warn else ' – los geht’s mit dem Tag in Zahlen.')
        + ((' ' + dwd_satz(rnd, warn_txt(warn))) if warn else ''))]
    hm = a.get('heute_mess')   # gemessen an der Station Bad König (sonst Vorhersage als Rückfall)
    if hm:
        a = dict(a, tmax=hm['tmax'], regen=hm['regen'], boe=hm['boe'] if hm.get('boe') is not None else a.get('boe', 0))
        zahlen = [rnd.choice(['Der Tag in Zahlen: An unserer Station in Bad König haben wir heute bis zu %s Grad gemessen.',
                              'Schauen wir noch mal auf den Tag: Höchstens %s Grad hat unsere Station in Bad König heute gemessen.',
                              'Kurz zu den Zahlen von heute: %s Grad Höchstwert an unserer Station in Bad König.']) % zahl(a['tmax'])]
        if a['regen'] >= 1: zahlen.append('Dazu kamen etwa %s Liter Regen pro Quadratmeter zusammen.' % zahl(round(a['regen'])))
        _sv = (seit_vergleich(a['regen'], 'regen', heute, rnd, gemessen=True) if a['regen'] >= 5 else '') or seit_vergleich(a['tmax'], 'tmax_kalt', heute, rnd, gemessen=True) or seit_vergleich(a['tmax'], 'tmax_warm', heute, rnd, gemessen=True)
        if _sv: zahlen.append(_sv.strip())
    else:
        zahlen = [rnd.choice(['Der Tag in Zahlen: Heute ging es in den Tälern bis auf rund %s Grad.',
                              'Kurz zu den Zahlen von heute: Rund %s Grad Höchstwert in den Tälern.']) % zahl(a['tmax'])]
        if a.get('regen', 0) >= 1: zahlen.append('Dazu kamen etwa %s Liter Regen pro Quadratmeter zusammen.' % zahl(round(a['regen'])))
    b = days[1] if len(days) > 1 else a
    neu_nacht = bool(b.get('nacht'))   # 02.12.2026: eigener Abschnitt „Heute Nacht“ (sonst wie bisher ein Satz im Tag in Zahlen)
    if not neu_nacht:
        # Kommende Nacht = Tiefstwert des Folgetags (wie im Facebook-Abendbeitrag), jeden Abend
        b = days[1] if len(days) > 1 else a
        fm, tn = b.get('frost_min', b['tmin']), b['tmin']
        H = b.get('hoch')
        kaelter = round(fm) <= round(tn) - 1   # „stellenweise“ nur, wenn es irgendwo mind. 1 Grad kälter wird
        if fm <= 0 and kaelter:
            satz = rnd.choice(['Heute Nacht wird es frostig: In den Tälern um %s Grad, an den kältesten Stellen bis %s Grad.',
                               'Und die kommende Nacht: rund %s Grad in den Tälern, stellenweise Frost bis %s Grad.']) % (zahl(tn), zahl(fm))
            if tn <= 0: satz = 'Heute Nacht gibt es Frost: In den Tälern geht es runter auf %s Grad, stellenweise sogar bis %s Grad.' % (zahl(tn), zahl(fm))
        elif tn <= 0:
            satz = rnd.choice(['Heute Nacht gibt es Frost: In den Tälern geht es runter auf %s Grad.',
                               'Die kommende Nacht wird frostig: Tiefstwerte um %s Grad in den Tälern.']) % zahl(tn)
        else:
            satz = rnd.choice(['Heute Nacht sinken die Werte in den Tälern auf etwa %s Grad.',
                               'Die kommende Nacht: Tiefstwerte um %s Grad in den Tälern.',
                               'In der Nacht kühlt es in den Tälern auf rund %s Grad ab.']) % zahl(tn)
        if H and H.get('tmin') is not None and round(H['tmin']) != round(tn):
            satz += ' Auf den Höhen um %s Grad.' % zahl(H['tmin'])
        satz = frisch(rnd, 'abend_ueberg_nacht', ['Kommen wir zur Nacht. ', 'Und was bringt die Nacht? ', 'Werfen wir einen Blick auf die Nacht. ', 'Dann zur kommenden Nacht. '], tage=4) + satz
        zahlen.append(satz)
    zb, zm = zahlen_folge(a, None if neu_nacht else tn)
    anker = {'HOECH': zahlen[0][:25]}
    if not neu_nacht: anker['NACHT'] = satz[:25]
    if a.get('regen', 0) >= 1: anker['REGEN'] = 'Dazu kamen etwa'
    seg.append(dict(art='tag', bg='studio', titel='DER TAG IN ZAHLEN',
                    tafel_seq=zb, seq_t=zm, seq_anker=anker,
                    text=' '.join(zahlen)))
    if neu_nacht:   # Tafel: dieselben Tiefstwerte je Ort wie die Abend-Story
        on = {o: [None, dict(tmin=v['tmin'], tmin_kalt=v['tmin'])] for o, v in b['nacht']['orte'].items()}
        seg.append(dict(art='tag', bg='studio', titel='HEUTE NACHT', tafel_seq=karten_folge(on, 1, nacht=True), text=nacht_text(a, b, rnd)))
    if heute.isoformat() == '2026-12-31' and len(days) > 1:   # 31.12.2026 (Kingman): nur dieses eine Mal
        _sc = silvester_check(a, days[1], rnd)
        if _sc: seg.append(_sc)
    if wochenende:
        seg.append(dict(art='wochenende', bg='studio', tage=paar, tafel_img=tafel_wochenende(paar),
                        text='Und jetzt der Blick aufs Wochenende: ' + tagtext(paar[0], 'Samstag', nachtfrost=False, winter=not neu_nacht) + ' ' + tagtext(paar[1], 'Sonntag')))
    else:
        kt = karten_txt(orte or {}, 1, rnd)
        seg.append(dict(art='tag', bg='studio', titel='MORGEN', tag=paar[0], grafiken=(['regen'] if paar[0]['rp'] >= 30 else []),
                        tafel_img=tafel_tag('MORGEN', paar[0]), text=(lambda _u: _u + ohne_zweite_frage(_u, tagtext(paar[0], 'Morgen', nachtfrost=False, hoch_temp=not kt, winter=not neu_nacht)))(frisch(rnd, 'abend_ueberg_morgen', ['Und wie geht’s morgen weiter? ', 'Schauen wir auf morgen. ', 'Jetzt der Blick nach vorn. ', 'Was bringt der nächste Tag? '], tage=4)) + grafik_saetze(paar[0], (['regen'] if paar[0]['rp'] >= 30 else []), rnd, 'morgen', nacht=not neu_nacht)))
        if kt:   # Reliefkarte des Kreises: die Orte erscheinen nacheinander, während Max spricht
            seg.append(dict(art='tag', bg='studio', titel='MORGEN IM KREIS',
                            tafel_seq=karten_folge(orte, 1), text=kt))
    nacht_frost = any((orte or {}).get(n) and len((orte or {})[n]) > 1 and ((orte or {})[n][1] or {}).get('tmin_kalt', 99) <= 0 for n, *_ in ORTE_KARTE)
    if nacht_frost and not neu_nacht:   # alte Nachtkarte nur noch ohne neuen Nacht-Abschnitt
        nt = karten_txt(orte or {}, 1, rnd, nacht=True)
        if nt: seg.append(dict(art='tag', bg='studio', titel='HEUTE NACHT', tafel_seq=karten_folge(orte, 1, nacht=True), text=nt))
    if not wochenende and paar:   # 22.11.2026: Merksatz zum Schluss
        seg[-1]['text'] += ' ' + kurz_gesagt(paar[0], 'morgen', paar[1] if len(paar) > 1 else None); seg[-1]['kurz_tag'] = paar[0]   # 02.12.2026: Selbstkontrolle prüft ihn gegen morgen, nicht übermorgen
        if len(paar) > 1: seg[-1]['text'] += ' ' + tendenz_satz(paar[0], paar[1], rnd)   # 07.12.2026: übermorgen nur als Tendenz
    seg.append(dict(art='cta', bg='studio', text=folgen_fuer(heute, rnd, bool(warn), abend=True)))   # Aufruf zum Folgen (wie im Morgenvideo)
    if bdkng_dran(heute, 'abend'): seg.append(bdkng_segment(rnd, 'studio', abend=True))
    seg.append(dict(art='outro', bg='studio', text=frisch(rnd, 'abend_ende', ['Das war euer Odenwald-Wetter am Abend.', 'So viel für heute aus dem Studio.', 'Das war es für heute von mir.',
                                                                             'Und damit Feierabend hier im Studio.', 'Das war der Tag in Zahlen.'], tage=4)
                    + ' ' + frisch(rnd, 'abend_gute_nacht', ['Kommt gut durch die Nacht – bis morgen früh beim Morgenvideo!',
                                                             'Schlaft gut – morgen früh bin ich mit dem Morgenvideo wieder da!',
                                                             'Macht’s gut und gute Nacht – wir sehen uns morgen früh!',
                                                             'Gute Nacht, Odenwald – bis morgen früh!',
                                                             'Habt einen schönen Abend – morgen früh gibt’s das neue Wetter!'], tage=4)
                    + ' ' + frisch(rnd, 'abend_live', ['Alle Live-Werte gibt es auf wetter-badkoenig.de.', 'Die aktuellen Messwerte findet ihr jederzeit auf wetter-badkoenig.de.',
                                                       'Wer nachts mal nachschauen will: wetter-badkoenig.de zeigt alles live.', 'Live dabei seid ihr auf wetter-badkoenig.de.'], tage=3)))
    return seg


def special_grund(days, warn):
    a = days[0]; g = []
    if warn: g.append('warn')
    if wort_tag(a) == 'Schnee' or a['schnee'] >= 1 or wort_tag(days[1]) == 'Schnee': g.append('schnee')
    if a['boe'] >= 60: g.append('sturm')
    if a['tmin'] <= -5: g.append('kaelte')
    if a['tmax'] >= 30: g.append('hitze')
    if a['regen'] >= 20: g.append('regen')
    if wort_tag(a) == 'Gewitter': g.append('gewitter')
    return g


# --- Max' Persönlichkeit: Wettersprecher aus dem Odenwald, freundlich und bodenständig,
#     mag Tee, Therme und Glühwein lieber als Kälte ---
def bdkng_tipp(heute, rnd):
    """29.11.2026 (Kingmans Wunsch): gelegentlicher Hinweis auf bdkng.de (Bad König kompakt) – frühestens ab 05.12.2026,
    höchstens alle 14 Tage, nur mit etwa jeder dritten Chance. Fr/Sa: Wochenend-Satz (1), sonst allgemeiner Satz (3).
    Ersetzt an dem Tag den Freizeittipp (nur EIN Tipp pro Video, Kingmans Wunsch 29.11.2026)."""
    if heute < dt.date(2026, 12, 5): return ''
    grenze = (heute - dt.timedelta(days=14)).isoformat()
    if any(e.get('k') == 'bdkng' and e['d'] >= grenze for e in TIPP_LOG): return ''
    if rnd.random() > 0.35: return ''
    TIPP_LOG.append(dict(d=heute.isoformat(), k='bdkng', o=[]))
    if heute.weekday() in (4, 5):
        return ' Und falls ihr noch nicht wisst, was ihr am Wochenende machen sollt: Auf bdkng.de findet ihr alle Termine aus Bad König und den Ortsteilen.'
    return ' Mein Tipp für alle, die wissen wollen, was in Bad König los ist: Schaut mal auf bdkng.de vorbei. Da gibt\'s Nachrichten, Vereine und Termine – alles auf einen Blick.'


def max_privat(d, rnd, heute):
    """Kleine persönliche Bemerkung – nur an etwa jedem dritten Tag."""
    if rnd.random() > 0.35: return ''
    w = wort_tag(d)
    nass = w in ('Regen', 'Nieselregen', 'Schauer', 'Gewitter') or nass_tag(d)
    if w == 'Schnee' or d['schnee'] >= 1:
        opt = ['Ich geb’s zu: Beim Schnee freu ich mich jedes Jahr wie ein Kind.',
               'Den Schlitten hab ich schon mal aus dem Keller geholt – man weiß ja nie.']
    elif nass:
        opt = ['Ich verrate euch was: Bei so einem Wetter sitz ich am liebsten mit einem guten Buch auf dem Sofa.',
               'Regenschirm nicht vergessen – ich spreche da aus Erfahrung.',
               'Bei Regen ist mein Lieblingsplatz das warme Becken in der Therme. Vielleicht sieht man sich!']
    elif d['code'] in (45, 48, 3):
        opt = ['Bei so grauem Wetter hilft nur eins: eine Tasse heißer Tee.',
               'Ich mag Nebel ja irgendwie. Im Wald am Limes wirkt dann alles ein bisschen geheimnisvoll.',
               'Ganz ehrlich: An so einem grauen Tag darf man sich auch mal einfach eine Decke schnappen.']
    elif d['tmax'] <= 4:
        opt = ['Ganz ehrlich: Bei der Kälte ist mir ein heißer Glühwein lieber als alles andere.',
               'Ich hab heute Morgen extra die dicken Socken rausgeholt.']
    else:
        opt = ['Bei so einem Wetter freu ich mich jetzt schon auf den Feierabend.',
               'Ich sag’s ja immer: Wetter gibt’s überall – aber so eine Aussicht wie im Odenwald nicht.',
               'So ein Tag ist doch genau richtig, um den Odenwald einfach mal zu genießen.']
    return ' ' + rnd.choice(opt)


FRAGE = ['']        # Frage des Tages an die Zuschauer (geht auch in den Facebook-Text)
WEIHNACHT = [False]   # wird in baue() für 23.11.–28.12. gesetzt


def weihnachtszeit(heute): return (heute.month == 11 and heute.day >= 23) or (heute.month == 12 and heute.day <= 27)   # einheitlich 23.11.–27.12. (17.11.2026, vorher bis 28.12.)
ADVENT_KERZEN = [0]   # brennende Kerzen am Adventskranz im Studio (setzt baue())
MORGEN_STUDIO = [False]   # Morgenvideo aus dem Morgenmagazin-Studio (18.11.2026, Entwurf D) – setzt main() nur für wetter.mp4
STUDIO_FUNKELN = [None]   # funkelnde Lichter im Weihnachts-Studio (3 Ebenen, setzt baue())
FLACKERN = {}   # flackernde Adventskranz-Kerzen (29.11.2026): 'studio' (Abendstudio) und 'ms' (Morgenstudio), setzt baue()


def advent_gruss(heute, rnd):
    """Weihnachtlicher Gruß am Ende (nur 23.11.–28.12.)."""
    if not weihnachtszeit(heute): return ''
    if heute.month == 12 and heute.day == 24: return ' Und euch allen einen frohen Heiligabend!'
    if heute.month == 12 and heute.day in (25, 26): return ' Frohe Weihnachten, Odenwald!'
    w4 = dt.date(heute.year, 12, 24) - dt.timedelta(days=(dt.date(heute.year, 12, 24).weekday() + 1) % 7)   # 4. Advent = Sonntag vor dem 25.12.
    for n in range(4):
        if heute == w4 - dt.timedelta(weeks=3 - n): return ' Und euch allen einen schönen %d. Advent!' % (n + 1)
    if heute.month == 12 and heute.day >= 27: return ''
    return rnd.choice(['', ' Eine schöne Adventszeit!', '']) if heute.month == 12 or heute.day >= 27 else ''


def abschied(d, rnd):
    w = wort_tag(d)
    if w == 'Gewitter' or d['boe'] >= 60:
        return 'Heute lieber drinnen bleiben – passt auf euch auf!'
    if w == 'Schnee' or d['schnee'] >= 1:
        return 'Warm einpacken, vorsichtig fahren – und viel Spaß im Schnee!'
    if (w in ('Regen', 'Nieselregen', 'Schauer') or nass_tag(d)) and not nm_freundlich(d):   # 20.12.2026
        return rnd.choice(['Macht es euch heute gemütlich – der Odenwald läuft nicht weg!',
                           'Tee kochen, Füße hoch – das nächste schöne Wetter kommt bestimmt!'])
    if d['code'] in (45, 48):
        return frisch(rnd, 'schluss_nebel', ['Licht an im Nebel, fahrt vorsichtig – und macht es euch gemütlich!',
                           'Warm einpacken und vorsichtig fahren – bis heute Abend!',
                           'Kommt gut durch die graue Suppe – oben auf den Höhen wartet vielleicht schon die Sonne!',
                           'Abblendlicht an, Abstand halten – und dann einen schönen Tag, wir sehen uns heute Abend!',
                           'Nebel hin oder her – macht was Schönes aus dem Tag. Bis heute Abend!'], tage=5)
    if d['code'] == 3:
        return rnd.choice(['Auch ein grauer Tag kann schön werden – macht was draus!', 'Jacke an und los – bis heute Abend!'])
    if d['tmax'] <= 3:
        return 'Dick einpacken – und dann raus an die frische Luft!'
    return rnd.choice(['Genießt den Tag – bis heute Abend!', 'Macht was draus – wir sehen uns heute Abend!'])


def lage_fx(d):
    """Wetterlage für Hintergrund-Effekte: schnee, gewitter, sturm, regen oder None."""
    if not d: return None
    w = wort_tag(d)
    if w == 'Schnee' or d['schnee'] >= 1: return 'schnee'
    if w == 'Gewitter': return 'gewitter'
    if d['boe'] >= 55: return 'sturm'
    if w in ('Regen', 'Nieselregen') or d['regen'] >= 5: return 'regen'
    if w == 'Schauer' or nass_tag(d): return 'schauer'    # nur zeitweise Schauer: Sonne + Schauer in der Ferne
    L = lage(d)
    if L['nebel'] == 'wahrscheinlich' and (L['nebel_bis'] or 0) >= 11: return 'nebel'   # Nebel hält sich bis in den Vormittag
    return None


def special_tipps(warn, sp, rnd):
    """Kurze, sachliche Verhaltenstipps für das Special – passend zur Warnung (Text der Tafel, gesprochener Text)."""
    w = ' '.join(warn).lower()
    schluss = rnd.choice([' Bleibt sicher, Odenwald – ich halte euch auf dem Laufenden.', ' Passt auf euch auf! Alles Aktuelle findet ihr auf wetter-badkoenig.de.',
                          ' Kommt gut durch, Odenwald. Folgt uns, dann verpasst ihr keine Warnung.'])
    if 'gewitter' in w or 'gewitter' in sp:
        return ('Drinnen bleiben · Wald und einzelne Bäume meiden · Lose Gegenstände sichern',
                'Mein Rat: Bleibt möglichst drinnen. Meidet Waldränder, einzelne Bäume und offene Flächen. Sichert lose Gegenstände auf Balkon und Terrasse, '
                'und fahrt nur, wenn es wirklich sein muss. Bei Blitzschlag in der Nähe: nicht duschen und empfindliche Geräte vom Strom nehmen.' + schluss)
    if 'orkan' in w or 'sturm' in w or 'wind' in w or 'sturm' in sp:
        return ('Wälder meiden · Lose Gegenstände sichern · Vorsicht auf der B45/B47',
                'Mein Rat: Geht bei Sturm nicht in den Wald – Äste und ganze Bäume können umstürzen. Sichert alles, was wegfliegen kann, '
                'und fahrt auf der B45 und B47 vorsichtig, besonders auf Brücken und in Schneisen.' + schluss)
    if 'glätte' in w or 'glatteis' in w or 'frost' in w:
        return ('Nur wenn nötig fahren · Mehr Zeit einplanen · Gehwege streuen',
                'Mein Rat: Wenn möglich zu Hause bleiben oder deutlich mehr Zeit einplanen. Fahrt langsam, haltet Abstand und denkt ans Streuen vor der Haustür.' + schluss)
    if 'schnee' in w or 'schnee' in sp:
        return ('Winterreifen · Mehr Zeit einplanen · Schnee räumen',
                'Mein Rat: Fahrt nur mit Winterreifen und plant mehr Zeit ein. Auf den Höhen in Oberzent kann es besonders glatt werden. Und denkt ans Räumen vor der Haustür.' + schluss)
    if 'regen' in w or 'regen' in sp:
        return ('Keller und Abflüsse prüfen · Unterführungen meiden · Abstand von Bächen',
                'Mein Rat: Prüft Keller und Abflüsse, meidet überflutete Unterführungen und bleibt weg von der Mümling und den Bächen, wenn das Wasser steigt.' + schluss)
    if 'hitze' in w or 'hitze' in sp:
        return ('Viel trinken · Mittagssonne meiden · An Ältere denken',
                'Mein Rat: Trinkt viel, meidet die Mittagssonne und schaut nach älteren Nachbarn. Tiere und Kinder nie im Auto lassen.' + schluss)
    return None


def special_fx(sp, warn, a):
    """Wetterlage fürs ganze Special-Video – aus DWD-Warnung oder Special-Grund."""
    t = ' '.join(warn).upper()
    for wort_, fx in (('GEWITTER', 'gewitter'), ('SCHNEE', 'schnee'), ('GLATTEIS', 'glatteis'), ('GEFRIER', 'glatteis'), ('GLÄTTE', 'frost'),   # 29.11.2026: Glatteis/gefrierender Regen mit eigenem Effekt
                      
                      ('FROST', 'frost'), ('NEBEL', 'nebel'), ('ORKAN', 'sturm'), ('STURM', 'sturm'), ('WIND', 'sturm'),
                      ('STARKREGEN', 'regen'), ('DAUERREGEN', 'regen'), ('TAUWETTER', 'regen'), ('HITZE', None)):
        if wort_ in t: return fx
    if warn: return None   # andere Warnung: keine Wetter-Effekte raten
    for g in sp:
        if g in ('schnee', 'gewitter', 'sturm', 'regen'): return g
        if g == 'kaelte': return 'frost'
        if g == 'hitze': return None
    return lage_fx(a)


WISSEN = os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'wetterwissen.json')


def wetterwissen(a, heute, rnd):
    """„Wetter-Wissen in 20 Sekunden“: Mo, Mi, Fr, Sa ein Fun-Fact passend zu Wetter und Jahreszeit (Wiederholung frühestens nach ~30 Tagen)."""
    if heute.weekday() not in (0, 2, 4, 5): return None
    try: L = json.load(open(WISSEN, encoding='utf-8'))
    except Exception: return None
    w = wort_tag(a); m = heute.month
    kat = []
    if a['code'] in (45, 48): kat.append('nebel')
    if w == 'Schnee' or a.get('schnee', 0) >= 1: kat.append('schnee')
    if w == 'Gewitter': kat.append('gewitter')
    if a.get('boe', 0) >= 50: kat.append('sturm')
    if a['tmin'] <= 0: kat.append('frost')
    if w in ('Regen', 'Nieselregen', 'Schauer') or nass_tag(a): kat.append('regen')
    if w in ('sonnig', 'heiter bis wolkig'): kat.append('sonne')
    kat.append({12: 'winter', 1: 'winter', 2: 'winter', 3: 'fruehling', 4: 'fruehling', 5: 'fruehling', 6: 'sommer', 7: 'sommer', 8: 'sommer'}.get(m, 'herbst'))
    kat += ['wolken', 'allgemein']
    for k in kat:
        kand = [x for x in L if x['k'] == k]
        if not kand: continue
        frei = [x for x in kand if _schluessel(x['s']) not in {e['k'] for e in TIPP_LOG if e['d'] >= (dt.date.today() - dt.timedelta(days=30)).isoformat()}]
        if frei:
            x = rnd.choice(frei); TIPP_LOG.append(dict(d=dt.date.today().isoformat(), k=_schluessel(x['s'])))
            return x
    return None


def _uhr(iso, heute):
    try:
        t = dt.datetime.fromisoformat(iso.replace('Z', '+00:00')).astimezone(ZoneInfo('Europe/Berlin'))
    except Exception: return ''
    d = t.date(); tag = 'heute' if d == heute else 'morgen' if d == heute + dt.timedelta(days=1) else TAGE[d.weekday()]
    return '%s %d Uhr' % (tag, t.hour) if not t.minute else '%s %d Uhr %d' % (tag, t.hour, t.minute)

def _kurz(s, n=3):
    import re
    s = re.sub(r'\s+', ' ', s or '').strip().replace('z.B.', 'z\u0001B\u0001').replace('z. B.', 'z\u0001 B\u0001')
    s = s.replace('Handlungsempfehlungen:', '')   # DWD-Überschrift nicht vorlesen
    return ' '.join(re.split(r'(?<=[.!])\s', s)[:n]).replace('\u0001', '.').replace('  ', ' ')

def skript_unwetter(warn, roh, info, heute):
    """Reines Warnvideo (15.11.2026): nur die DWD-Warnung – Zeitraum, Beschreibung, DWD-Verhaltenstipps. Kein Tageswetter."""
    rnd = random.Random(heute.isoformat() + ''.join(roh))
    seg = []
    for i, (w, r) in enumerate(zip(warn[:2], roh[:2])):
        I = info.get(r) or {}
        von, bis = _uhr(I.get('von') or '', heute), _uhr(I.get('bis') or '', heute)
        zeit = ('Gültig von %s bis %s.' % (von, bis)) if von and bis else ('Gültig bis %s.' % bis) if bis else ''
        gebiet = I.get('gebiet') or 'ganzer Odenwaldkreis'
        start = 'Achtung, Unwetterwarnung für den Odenwaldkreis! ' if i == 0 else 'Außerdem gilt: '
        seg.append(dict(art='special', bg='sturm', karte='%s\n%s\n%s' % (w, zeit, gebiet),
                        text=start + 'Der Deutsche Wetterdienst warnt: %s. %s%s' % (w.split(' für ')[0], zeit + ' ' if zeit else '', '' if gebiet == 'ganzer Odenwaldkreis' else 'Betroffen: %s. ' % gebiet)
                             + _kurz(I.get('text'), 3)))
        if I.get('rat') and i == 0:   # 08.12.2026 (Kingman): Handlungsempfehlungen nicht vorlesen – Verweis auf den DWD (gilt für alle Warnvideos)
            seg.append(dict(art='special', bg='sturm', karte='Handlungsempfehlungen\ndes Deutschen Wetterdienstes:\nwww.dwd.de',
                            text=rnd.choice(['Die Handlungsempfehlungen des Deutschen Wetterdienstes findet ihr unter dwd.de.',
                                             'Was ihr jetzt beachten solltet, findet ihr in den Handlungsempfehlungen des Deutschen Wetterdienstes unter dwd.de.'])))
    seg.append(dict(art='outro', bg='schloss', text=rnd.choice(['Passt auf euch auf!', 'Kommt gut durch und passt auf euch auf!']) + ' Aktuelle Infos auf wetter-badkoenig.de.'))
    fx = special_fx(['gewitter'] if any('gewitter' in x.lower() for x in roh) else ['sturm'], warn, {}) if True else None
    for x in seg:
        if fx: x['fx'] = fx
    return seg

def station_jetzt_satz(rnd):
    """Satz mit dem aktuellen Messwert der eigenen Station (höchstens 10 Min. alt), sonst leer."""
    try:
        from fb_post import station_direkt
        j = station_direkt(max_alter=600)
        if not j: return ''
        o = j['observations'][0]; t = (o.get('metric') or {}).get('temp')
        if t is None: return ''
        z = dt.datetime.fromtimestamp(o['epoch'], ZoneInfo('Europe/Berlin'))
        gr = ('%.1f' % t).replace('.', ',').replace('-', 'minus ')
        return rnd.choice(['Gerade eben, um %s Uhr, zeigt unsere Station in Bad König %s Grad.',
                           'Ganz frisch von unserer Station in Bad König: %s Uhr, %s Grad.',
                           'Ein Blick auf unsere Station in Bad König – um %s Uhr waren es %s Grad.']) % ('%d:%02d' % (z.hour, z.minute), gr)
    except Exception as e:
        print('Jetzt-Wert der Station nicht verfügbar:', e); return ''


# --- 22.11.2026 (Kingman: Ideen 1, 3, 7 – mehr Wettersprecher) ---
ARCHIV_TAGE = [None]
def _archiv_tage():
    """Eigenes Archiv der Station: {datum: (tmax, tmin, regen)} aus data/archiv/tage-JJJJ.json (Vorjahr + dieses Jahr)."""
    if ARCHIV_TAGE[0] is None:
        A = {}
        for j in (dt.date.today().year - 1, dt.date.today().year):
            try:
                for x in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data', 'archiv', 'tage-%d.json' % j), encoding='utf-8'))['tage']:
                    m = x.get('metric') or {}
                    if m.get('tempHigh') is None: continue
                    A[dt.date.fromisoformat(x['obsTimeLocal'][:10])] = (m['tempHigh'], m.get('tempLow'), m.get('precipTotal') or 0)
            except Exception: pass
        ARCHIV_TAGE[0] = A
    return ARCHIV_TAGE[0]


def _seit_txt(tag, heute):
    """„seit dem 3. November“ bzw. „seit gut zwei Wochen“."""
    n = (heute - tag).days
    if n >= 28: return 'seit dem %d. %s' % (tag.day, MONATE[tag.month - 1]) + (' %d' % tag.year if tag.year != heute.year else '')
    if n >= 14: return 'seit gut %s Wochen' % {2: 'zwei', 3: 'drei'}.get(n // 7, str(n // 7))
    return 'seit dem %d. %s' % (tag.day, MONATE[tag.month - 1])


def seit_vergleich(wert, art, heute, rnd, gemessen=False, min_tage=10):
    """Idee 3: Vergleich mit dem eigenen Archiv – „der kälteste Tag seit …“, „erster Frost seit …“, „meister Regen seit …“.
    art: 'tmax_kalt', 'tmax_warm', 'frost', 'regen'. Nur, wenn es mindestens min_tage zurückreicht (sonst nicht erwähnenswert)."""
    A = _archiv_tage(); tage = sorted((t for t in A if t < heute), reverse=True)
    if not tage or wert is None: return ''
    treffer = None
    for t in tage:
        hi, lo, rr = A[t]
        if art == 'tmax_kalt' and hi <= wert: treffer = t; break
        if art == 'tmax_warm' and hi >= wert: treffer = t; break
        if art == 'frost' and lo is not None and lo <= 0: treffer = t; break
        if art == 'regen' and rr >= wert: treffer = t; break
    if treffer is None or (heute - treffer).days < min_tage: return ''
    seit = _seit_txt(treffer, heute)
    if art == 'tmax_kalt':
        return ' ' + frisch(rnd, 'seit_kalt', ['Damit wird das der kälteste Tag %s.' % seit, 'So kalt war es tagsüber zuletzt %s.' % seit.replace('seit dem', 'am').replace('seit gut', 'vor gut')] if not gemessen
                            else ['Das war der kälteste Tag %s.' % seit, 'So kalt war es tagsüber %s nicht mehr.' % seit])
    if art == 'tmax_warm':
        return ' ' + frisch(rnd, 'seit_warm', ['Damit wird das der wärmste Tag %s.' % seit, 'So mild war es zuletzt %s.' % seit.replace('seit dem', 'am').replace('seit gut', 'vor gut')] if not gemessen
                            else ['Das war der wärmste Tag %s.' % seit, 'So mild war es %s nicht mehr.' % seit])
    if art == 'frost':
        return ' ' + frisch(rnd, 'seit_frost', ['Das wäre übrigens der erste Frost %s.' % seit, 'Frost hatten wir zuletzt %s nicht mehr.' % seit])
    if art == 'regen':
        return ' ' + frisch(rnd, 'seit_regen', ['Das war der meiste Regen an einem Tag %s.' % seit, 'So viel Regen an einem Tag gab es %s nicht mehr.' % seit])
    return ''


def heute_vergleich(d, heute, rnd):
    """Idee 3 im Morgenvideo: Höchstwert und Frost von heute gegen das eigene Archiv (höchstens ein Satz)."""
    e = '' if d.get('_saison_gesagt') else saison_erst(d, rnd)   # 07.12.2026 (Wortschatz 5): „der erste … in diesem Winter“ geht vor „seit …“ (nicht doppelt)
    if e: return e.replace('Das wäre übrigens', 'Das ist übrigens').replace('Es wäre', 'Es ist').replace('Das wäre', 'Das ist')
    if (d.get('frost_min', d['tmin']) <= 0):
        t = seit_vergleich(None if d.get('frost_min', d['tmin']) > 0 else 0, 'frost', heute, rnd, min_tage=14)
        if t: return t
    for art in ('tmax_kalt', 'tmax_warm'):
        t = seit_vergleich(d['tmax'], art, heute, rnd)
        if t: return t
    return ''


def tag_extras(d, rnd):
    """02.12.2026 (Kingman: „alle Infos für den Tag drin?“): Ergänzungen im Teil HEUTE des Morgenvideos –
    Temperaturverlauf (morgens/mittags/abends aus den Stundenwerten, nie über dem Höchstwert), Regenmenge an nassen Tagen
    (gemeinsame Einstufung) und spürbarer Wind unterhalb der Windgrafik (Böen 30–44 km/h)."""
    s = ''
    st = {x['h']: x for x in d.get('stunden') or []}
    if all(h in st for h in (7, 13, 19)):
        cap = lambda v: min(int(round(v)), int(round(d['tmax'])))
        mo, mi, ab = cap(st[7]['t']), cap(st[13]['t']), cap(st[19]['t'])
        # 05.12.2026 (Kingman): „morgens“ = nur der Wert um 7 Uhr – nicht mehr durch den Tagestiefstwert ersetzen (der lag z. B. erst spät abends)
        if max(mo, mi, ab) - min(mo, mi, ab) <= 1:
            s += ' ' + frisch(rnd, 'verlauf_gleich', ['Die Temperatur ändert sich über den Tag kaum.', 'Viel tut sich bei der Temperatur heute nicht.'], tage=3)
        else:
            s += ' ' + frisch(rnd, 'verlauf', ['Der Verlauf: am Morgen %s, mittags %s und am Abend %s Grad.', 'Am Morgen sind es %s Grad, mittags %s und am Abend noch %s Grad.',
                                               'Zum Anziehen: morgens %s, mittags %s und abends %s Grad.'], tage=3) % (zahl(mo), zahl(mi), zahl(ab))   # 20.12.2026: endet auf „Grad.“
    N = d.get('nied') or {}; mm = int(round(N.get('mm', d.get('regen', 0)) or 0))
    if nass_tag(d) and mm >= 1 and not N.get('schnee_tal'):
        s += ' Insgesamt kommen etwa %s Liter Regen pro Quadratmeter zusammen' % zahl(mm) + (' – das ist nicht viel.' if mm < 3 else ' – das ist eine ordentliche Menge.' if mm >= 10 else '.')
    try:   # 04.12.2026 (Kingman): gemessene Schneehöhe der DWD-Stationen im Odenwald (7 Uhr), nur wenn Schnee liegt
        S = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data', 'schnee.json'), encoding='utf-8'))
        L_ = sorted([v for v in (S.get('stationen') or {}).values() if v.get('sh')], key=lambda v: -v['sh'])
        alt = (d['datum'] - dt.date.fromisoformat(L_[0]['datum'])).days if L_ else 99
        if L_ and alt <= 1:
            kurz_ = lambda v: v['name'].split('-')[-1]
            s += ' ' + ('Laut Wetterdienst lagen %s früh in %s %s Zentimeter Schnee' % ('heute' if alt == 0 else 'gestern', kurz_(L_[0]), zahl(L_[0]['sh']))
                         + ((', in %s %s.' % (kurz_(L_[1]), zahl(L_[1]['sh']))) if len(L_) > 1 else '.'))
    except Exception: pass
    b = d.get('boe') or 0
    if 30 <= b < 45:
        s += ' ' + frisch(rnd, 'wind_leicht', ['Dazu weht ein spürbarer Wind, mit Böen um %d Kilometer pro Stunde.', 'Der Wind ist heute zu spüren, in Böen um %d Kilometer pro Stunde.'], tage=3) % round(b)
    return s


def kurz_gesagt(d, wann='heute', folge=None):
    """Idee 7: Merksatz zum Schluss – „Kurz gesagt: morgens frostig, nachmittags freundlich bei 4 Grad, abends klar und kalt.“
    Nur aus der gemeinsamen Einstufung (d['nied'], d['lage']) und den Tageswerten – sagt nichts, was dem übrigen Video widerspricht."""
    N = d.get('nied') or {}; L = lage(d)
    def nass(x):   # 07.12.2026: gefrierender Regen / Schneeregen aus der Einstufung
        w_ = nass0(x)
        if w_ in ('Schauer', 'Regen') and x in (N.get('gefr_wann') or []): return 'gefrierender Regen'
        mx = x in (N.get('mix_wann') if 'mix_wann' in N else (['vm', 'nm', 'ab'] if N.get('mix') else []))   # 08.12.2026: je Tageszeit
        if w_ == 'Regen' and mx: return 'Regen und Schneeregen'
        if w_ == 'Schauer' and mx: return 'Schauer, teils Schneeregen'   # 07.12.2026 (Kingman: Punkt 2)
        return w_
    def nass0(x): return ('ein paar Flocken' if N.get(x) in ('schauer', 'regen', 'vereinzelt') else None) if wort_tag(d) == 'Flocken' else {'schauer': 'Schauer', 'regen': 'Regen', 'gewitter': 'Gewitter'}.get(N.get(x))
    schnee = (d.get('schnee', 0) >= 1 and (N.get('schnee_tal') or not N)) or wort_tag(d) == 'Schnee'   # 08.12.2026: Kreis-Schnee (Höhen) ist kein Schnee im Tal
    if N.get('gefr'): schnee = False   # 08.12.2026: gefrierender Regen geht vor
    if schnee: vm = 'Schnee' if N.get('vm') in ('schauer', 'regen') else None
    else: vm = nass('vm')
    # 27.12.2026 (Kingman): Tageszeit wie bei den Regenbalken – Regen nur um die Mittagszeit heißt „vormittags/mittags“, nicht „morgens/nachmittags“
    _st = [x for x in d.get('stunden') or [] if x.get('rp') is not None]
    def _mx(a, b): return max([x['rp'] for x in _st if a <= x['h'] < b] or [-1])
    LV = 'vormittags' if vm and _mx(6, 10) != -1 and _mx(6, 10) < 30 and _mx(10, 12) >= 30 else 'morgens'
    if vm: m = LV + ' ' + vm
    elif d['code'] in (45, 48) or L['nebel'] == 'wahrscheinlich': m = 'morgens neblig'
    elif round(d.get('frost_min', d['tmin'])) < 0: m = 'morgens frostig'
    elif round(d.get('frost_min', d['tmin'])) == 0: m = 'morgens kalt'   # 02.12.2026: 0 Grad ist kein Frost
    else: m = 'morgens ' + ('freundlich' if d.get('sonne', 0) >= 4 else 'grau')
    nm = nass('nm')
    if nm and schnee: nm = 'Schnee'
    LN = 'mittags' if nm and _mx(14, 18) != -1 and _mx(14, 18) < 30 and _mx(12, 14) >= 30 else 'nachmittags'
    if nm: n = '%s %s bei %s Grad' % (LN, nm, zahl(d['tmax']))
    else: n = 'nachmittags %s bei %s Grad' % ('freundlich' if d.get('sonne', 0) >= 3 else 'grau' if d['code'] in (45, 48, 3) else 'freundlich', zahl(d['tmax']))
    ab = nass('ab')
    if ab: a_ = 'abends ' + ab
    # 17.12.2026 (Kingman): „abends“ gehört zur KOMMENDEN Nacht (Merker nacht_klar des Folgetags), nicht zur vergangenen
    elif folge is not None and folge.get('nacht_klar') and folge['tmin'] <= 2: a_ = 'abends klar und kalt'
    elif d['tmax'] <= 5: a_ = 'abends trocken und kalt'
    else: a_ = 'abends trocken'
    if m.endswith('freundlich') and n.startswith('nachmittags freundlich'): m, n = 'den ganzen Tag freundlich', n.replace('nachmittags freundlich bei', 'bis')
    kopf = {'heute': 'Kurz gesagt', 'morgen': 'Kurz gesagt für morgen'}[wann]
    if vm and vm == nm == ab:   # 02.12.2026 (Kingman): dreimal dasselbe -> zusammenfassen statt „morgens Schauer, nachmittags Schauer, abends Schauer“
        ganz = {'gefrierender Regen': 'den ganzen Tag über gefrierender Regen – Glatteisgefahr', 'Regen und Schneeregen': 'den ganzen Tag über Regen und Schneeregen', 'Schauer': 'den ganzen Tag über Schauer möglich', 'Regen': 'den ganzen Tag über Regen', 'Gewitter': 'den ganzen Tag über Gewitter möglich',
                'Schnee': 'den ganzen Tag über Schnee', 'ein paar Flocken': 'den ganzen Tag über immer wieder ein paar Flocken'}.get(vm)
        if ganz: return '%s: %s, bei %s Grad.' % (kopf, ganz, zahl(d['tmax']))
    # 02.12.2026 (Kingman): zwei gleiche Abschnitte zusammenziehen – „morgens und nachmittags Regen bei 5 Grad, abends Schauer“
    if vm and vm == nm: return ('%s: %s und %s %s bei %s Grad, %s.' % (kopf, LV, LN, vm, zahl(d['tmax']), a_)).replace('teils Schneeregen bei', 'teils Schneeregen, bei')
    if nm and nm == ab: return ('%s: %s, %s und abends %s bei %s Grad.' % (kopf, m, LN, nm, zahl(d['tmax']))).replace('teils Schneeregen bei', 'teils Schneeregen, bei')
    return ('%s: %s, %s, %s.' % (kopf, m, n, a_)).replace('teils Schneeregen bei', 'teils Schneeregen, bei')


def wetterlage_text(tag=None, rnd=None):
    """22.11.2026: „Zur Wetterlage: …“ aus Europa-Druckkarte (Open-Meteo) + DWD-Wetterlage-Text; Namen nur, wenn der DWD sie nennt."""
    try:
        import wetterlage
        if tag is not None: tag = dict(tag, _stufe=stufe(tag))
        return wetterlage.wetterlage_satz(rnd, tag)
    except Exception as e:
        print('Wetterlage nicht möglich:', e); return ''


def skript(days, warn, heute, nur_special=False):
    rnd = random.Random(heute.isoformat())
    a, b = days[0], days[1]
    seg = []
    gruss = rnd.choice(['Ei gude, Odenwald! Hier ist euer Max.', 'Guten Morgen, Odenwald! Hier ist Max mit eurem Wetter.',
                        'Ei gude wie, Odenwald? Max hier, mit dem Wetter für heute.', 'Guten Morgen aus dem Mümlingtal – hier ist euer Max.'])
    sp = special_grund(days, warn)
    if nur_special:   # eigenes Special-Video (mittags/nachmittags bei neuer Warnung)
        if warn:
            t = 'Achtung, Wetter-Special! Der Deutsche Wetterdienst warnt: %s.' % '. '.join(warn[:2])
        elif 'schnee' in sp: t = 'Wetter-Special: Es wird winterlich im Odenwald – Schnee ist im Anmarsch!'
        elif 'sturm' in sp: t = 'Wetter-Special: Sturm über dem Odenwald – Böen bis %d Kilometer pro Stunde.' % round(a['boe'])
        elif 'kaelte' in sp: t = 'Wetter-Special: Strenger Frost! Heute Nacht bis %s Grad.' % zahl(a['tmin'])
        elif 'hitze' in sp: t = 'Wetter-Special: Hitze im Odenwald – bis %s Grad!' % zahl(a['tmax'])
        elif 'gewitter' in sp: t = 'Wetter-Special: Heute drohen Gewitter im Odenwald.'
        else: t = 'Wetter-Special: Heute fällt viel Regen, über %d Liter pro Quadratmeter.' % round(a['regen'])
        karte = ('DWD warnt: ' + '. '.join(warn[:2])) if warn else t.replace('Wetter-Special: ', '')
        bg_ = 'sturm' if sp and sp[0] in ('warn', 'sturm', 'gewitter', 'regen') else 'winter' if 'schnee' in sp else 'hoehen'
        seg.append(dict(art='special', karte=karte, bg=bg_, text=(gruss + ' ' if not nur_special else '') + t))
        sptipp = special_tipps(warn, sp, rnd)   # Verhaltenstipps je nach Lage (15.11.2026)
        if sptipp: seg.append(dict(art="special", karte=sptipp[0], bg=bg_, text=sptipp[1]))
    else:
        hinweis = (' ' + dwd_satz(rnd, warn_txt(warn))) if warn else ''
        seg.append(dict(art='intro', bg='schloss', text=gruss + (' Für alle, die neu dabei sind: Ich bin Max, euer Wettersprecher für den Odenwald.' if heute.weekday() == 0 else '') + ' Das ist euer Odenwald-Wetter für %s.' % TAGE[heute.weekday()] + hinweis))
    if not nur_special:   # 19.11.2026: echter Minutenwert der Station direkt vor dem Bau (Cloudflare-Empfänger)
        jetzt_satz = station_jetzt_satz(rnd)
        if jetzt_satz: seg[-1]['text'] += ' ' + jetzt_satz
        try:   # 30.11.2026 (Kingman): Hitliste – kältester Ort der Nacht aus den Stationen in „Aktuell Odenwald“ (kein Tipp)
            import hitliste
            _hl = hitliste.max_satz(rnd)
            if _hl: seg[-1]['text'] += ' ' + _hl
        except Exception as e: print('Hitliste nicht möglich:', e)
    if not nur_special and a.get('gestern'):
        seg.append(dict(art='rueckblick', bg='schloss', tafel_img=tafel_gestern(a['gestern'], heute - dt.timedelta(days=1)),
                        text=gestern_txt(a['gestern'], rnd)))
    # 05.12.2026 (Kingman: „immer die Werte der kommenden Nacht nehmen“): Tafel HEUTE zeigt als Tiefstwert die kommende Nacht (heute auf morgen)
    a_tafel = dict(a, tmin=b['tmin'], frost_min=b.get('frost_min', b['tmin']), nacht_klar=b.get('nacht_klar'),
                   hoch=(dict(a['hoch'], tmin=b['hoch']['tmin']) if a.get('hoch') and b.get('hoch') and b['hoch'].get('tmin') is not None else a.get('hoch')))
    seg.append(dict(art='tag', tag=a_tafel, titel='HEUTE', bg='auto', grafiken=(['regen'] if a['rp'] >= 30 else []) + (['wind'] if a.get('boe', 0) >= 45 else []),
                    text=ueberg_sauber(reaktion(a, rnd), frisch(rnd, 'ueberg_heute2', ['Kommen wir zum Wetter für heute. ', 'So, jetzt zum Wetter. ', 'Und nun zum Tag. ', 'Schauen wir, was der Tag bringt. ', 'Was erwartet uns heute? ', 'Dann mal zum Wetter für heute. ']))
                         + ((wetterlage_text(a, rnd) + ' ').lstrip() if not nur_special else '') + tagtext(a, 'Heute', nachtfrost=False) + (tag_extras(a, rnd) if not nur_special else '') + vergleich_gestern(a, rnd) + einordnung(a, rnd) + heute_vergleich(a, heute, rnd) + mundart(a, rnd) + fenster_txt(a, rnd) + grafik_saetze(a, (['regen'] if a['rp'] >= 30 else []) + (['wind'] if a.get('boe', 0) >= 45 else []), rnd)))
    seg[-1]['text'] = ohne_doppel_frage(seg[-1]['text'])   # 20.12.2026
    # 17.11.2026 (Kingmans Wunsch): Ist eine DWD-Warnung ab Stufe 2 aktiv, gibt Max keinen Ausflugstipp.
    warnstufe = max(list((WARN_DATEN[0][1] or {}).get(r, 0) for r in (WARN_DATEN[0][0] or [])) or [0]) if WARN_DATEN[0] else 0
    if warnstufe < 3 and not nur_special:   # 07.12.2026 (Kingman): Merksatz für heute direkt nach dem Heute-Teil, nicht nach dem Blick auf morgen
        _h = next((x for x in reversed(seg) if x.get('titel') == 'HEUTE'), None)
        if _h: _h['text'] = _h['text'].rstrip() + ' ' + kurz_gesagt(a, folge=b); _h['kurz_tag'] = a
    if warnstufe >= 2:
        print('DWD-Warnung Stufe %d aktiv – kein Ausflugstipp, Max rät vom Ausflug ab.' % warnstufe)
        seg.append(dict(art='ausflug', bg='schloss', text=kein_ausflug(rnd)))
    else:
        _bdk = '' if bdkng_dran(heute, 'morgen') else bdkng_tipp(heute, rnd)   # 12.12.2026: an Tafel-Tagen kein zusätzlicher Tipp   # gelegentlicher Hinweis auf bdkng.de (29.11.2026)
        seg.append(dict(art='tipp', tag=a, bg='wald' if not nass_tag(a) else 'schloss', text=frisch(rnd, 'ueberg_tipp', ['Mein Tipp für heute: ', 'Max-Tipp des Tages: ', 'Und jetzt mein Tipp: ', 'Übrigens, mein Tipp für heute: ',
                                                                               'Was könnt ihr heute machen? ', 'Und wenn ihr noch nichts vorhabt: ', 'Bevor ich’s vergesse – mein Tipp: ',
                                                                               'Noch was für eure Freizeit: ', 'Ihr sucht noch was für heute? ', 'Kleiner Tipp am Rande: ']) + tipp(a, rnd, heute, zusatz=False) + max_privat(a, rnd, heute), nur_tipp=True))
        if _bdk: seg[-1]['text'] = _bdk.strip().replace('Und falls', 'Falls') + max_privat(a, rnd, heute)   # bdkng.de ersetzt an dem Tag den Freizeittipp – immer nur EIN Tipp (29.11.2026)
    if not nur_special:
        seg.append(dict(art='tag', tag=b, titel='MORGEN', bg='hoehen', grafiken=[],
                        text=(lambda _n: ((frisch(rnd, 'mw_nacht', ['Kurz noch zur kommenden Nacht: ', 'Ein Blick auf die Nacht: ', 'Und für heute Nacht: '], tage=3) + _n + ' ') if _n else '')
                              + morgen_kurz(a, b, rnd, heute))(tagtext(b, 'Am %s' % TAGE[b['datum'].weekday()], nur_nacht=True))))   # 07.12.2026 (Kingman, Mittelweg): Nacht nur wenn wichtig, morgen nur ein Satz + Hinweis auf den Abendausblick
        if heute.weekday() == 4 and len(days) >= 7: seg.pop()   # freitags kein eigener Samstag-Teil – Samstag kommt im Wochenendwetter
        if 3 <= heute.weekday() <= 4 and len(days) >= 7:   # Wochenendwetter erst ab Donnerstag (vorher zu ungenau)
            sa = next(d for d in days if d['datum'].weekday() == 5)
            so = next(d for d in days if d['datum'].weekday() == 6)
            if sa['datum'] > b['datum'] or so['datum'] > b['datum']:
                nass = (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99)
                gut = [n for n, d in (('Samstag', sa), ('Sonntag', so)) if not nass_tag(d) and d['code'] not in nass]
                grau = any(d['code'] in (45, 48) or d['code'] == 3 for d in (sa, so))
                def kurz_(d): return 'nach Nebel freundlich' if wort_tag(d) == 'neblig' and d.get('sonne', 0) >= 3 else wort_tag(d)
                t = '%s Im Odenwald Samstag %s bei %s Grad, Sonntag %s bei %s Grad.' % (rnd.choice(['Ein Blick aufs Wochenende:', 'Und das Wochenende?', 'Kurz noch zum Wochenende:']), kurz_(sa), zahl(sa['tmax']), kurz_(so), zahl(so['tmax']))
                t += (' %s bleibt es trocken, %s wird es nass.' % (gut[0], 'Sonntag' if gut[0] == 'Samstag' else 'Samstag')) if len(gut) == 1 else ((' Beide Tage bleiben wohl trocken – zieht euch aber warm an.' if grau else ' Beide Tage sehen gut aus für draußen!') if gut else ' Plant lieber etwas für drinnen ein.')
                if heute.weekday() == 4:   # freitags: kurze Glätte-/Nebel-Hinweise für Samstagfrüh (eigener Samstag-Teil entfällt)
                    sa_ = dict(sa, lage=dict(sa.get('lage') or {}, kaltluft=False))
                    if sa.get('frost_min', sa['tmin']) <= 0: t += ' Samstagfrüh gibt es Frost, bis %s Grad.' % zahl(sa.get('frost_min', sa['tmin']))
                    _h = winter_saetze(sa_, 'Samstag', rnd)
                    if 'Samstagfrüh' in t or _h.count('Samstagfrüh') > 1:   # „Samstagfrüh“ nur einmal sagen
                        _e = 'Samstagfrüh' not in t
                        _r = []
                        for _x in _h.split('. '):
                            if 'Samstagfrüh' in _x and _e: _e = False
                            elif _x.lstrip().startswith('Samstagfrüh '): _x = _x.replace('Samstagfrüh ', 'Dazu ', 1)
                            else: _x = _x.replace(' Samstagfrüh ', ' dann ')
                            _r.append(_x)
                        _h = '. '.join(_r)
                    t += _h
                seg.append(dict(art='wochenende', tage=[sa, so], bg='wald', text=t))
    if not nur_special:
        try:
            th = TERMINE.max_hinweis(heute, rnd)
            veranst = th and th.startswith(('Heute hat der', 'Tipp für heute', 'Schon mal vormerken'))
            if veranst and not th.startswith('Schon mal vormerken'):   # Dauerveranstaltung (z. B. Christmas Lights): nur jeden 3. Tag, sonst Wetter-Tipp
                for t_ in TERMINE.laden().get('termine', []):
                    if th and t_['name'] in th and not t_.get('daten') and t_.get('von') != heute.isoformat() and heute.toordinal() % 3:
                        veranst, th = False, None
            ts = next((x for x in seg if x.get('nur_tipp')), None)
            if veranst and ts:   # nur EIN Tipp im Morgenvideo: Veranstaltung ersetzt den Wetter-Tipp
                ts['text'] = rnd.choice(['Mein Tipp für heute: ', 'Und jetzt mein Tipp: ', 'Noch was für eure Freizeit: ']) + th.replace('Tipp für heute: ', '')
            elif th and not (veranst and warnstufe >= 2): seg[-1 if seg[-1]['art'] != 'wochenende' else -1]['text'] += ' ' + th   # bei Warnung ab Stufe 2 auch kein Veranstaltungs-Tipp (17.11.2026)   # Feiertag/Ferien: nur Hinweis, kein Tipp
        except Exception as e: print('Termine nicht möglich:', e)
    if False:   # (14.11.2026) Wetter-Wissen ist jetzt eine eigene Rubrik (wissen_video.py, Mo–Fr 15 Uhr)
        try:
            ww = wetterwissen(a, heute, rnd)
            if ww: seg.append(dict(art='wissen', bg='wald', titel_w=ww['t'], text=rnd.choice(['Und jetzt: Wetter-Wissen in 20 Sekunden! ', 'Zum Schluss noch Wetter-Wissen in 20 Sekunden: ', 'Wetter-Wissen in 20 Sekunden: ']) + ww['s']))
        except Exception as e: print('Wetter-Wissen nicht möglich:', e)
    hm = himmel_txt(a, rnd) if not nur_special else ''
    if not nur_special:   # Frage an die Zuschauer (Interaktion auf Facebook/Instagram)
        FRAGE[0] = frage_fuer(a, heute, rnd)
        seg.append(dict(art='frage', bg='schloss', frage=FRAGE[0], text=FRAGE[0]))   # 07.12.2026: „Kurz gesagt“ steht jetzt am Ende vom Heute-Teil
        seg.append(dict(art='cta', bg='schloss', text=folgen_fuer(heute, rnd, bool(warn))))   # Aufruf zum Folgen
        if bdkng_dran(heute, 'morgen'): seg.append(bdkng_segment(rnd, 'schloss'))
    seg.append(dict(art='outro', bg='schloss', text=hm + rnd.choice(['Alle Live-Werte findet ihr auf wetter-badkoenig.de.', 'Mehr gibt es live auf wetter-badkoenig.de.',
                                                       'Die aktuellen Werte von meiner Station gibt es jederzeit auf wetter-badkoenig.de.', 'Schaut gern mal rein auf wetter-badkoenig.de.'])
                       + ' ' + abschied(a, rnd) + advent_gruss(heute, rnd)))
    # Wetter-Effekte: Tages-Tafeln zeigen das Wetter ihres Tages, im Special das ganze Video
    gfx = special_fx(sp, warn, a) if nur_special else None
    for x in seg:
        if gfx: x['fx'] = gfx
        elif x['art'] == 'tag': x['fx'] = lage_fx(x['tag'])
    return seg


def verlauf(w, h, oben, unten):
    a = np.linspace(0, 1, h)[:, None, None]
    arr = np.array(oben)[None, None, :] * (1 - a) + np.array(unten)[None, None, :] * a
    return Image.fromarray(np.repeat(arr, w, axis=1).astype('uint8'))


def huegel(dr, w, y, amp, col, seed, step=6):
    r = random.Random(seed); ph = [r.uniform(0, 6) for _ in range(3)]
    pts = [(0, 99999)]
    for x in range(0, w + step, step):
        pts.append((x, y + amp * (0.5 * math.sin(x / 170 + ph[0]) + 0.3 * math.sin(x / 70 + ph[1]) + 0.2 * math.sin(x / 33 + ph[2]))))
    pts.append((w, 99999))
    dr.polygon(pts, fill=col)
    return pts


def tanne(dr, x, y, h, col):
    for k in range(3):
        t = y - h * (0.25 + k * 0.25)
        dr.polygon([(x, t - h * 0.35), (x - h * (0.32 - k * 0.07), t + h * 0.12), (x + h * (0.32 - k * 0.07), t + h * 0.12)], fill=col, outline=(30, 50, 35))
    dr.rectangle([x - h * 0.04, y - h * 0.25, x + h * 0.04, y], fill=(90, 60, 40))


def bg_landschaft(art_, seed):
    BW, BH = 1000, 1500
    frost = art_ == 'frost'
    if frost: art_ = 'winter'   # Raureif-Landschaft wie Winter, aber ohne Schneeflocken
    if art_ == 'sturm': im = verlauf(BW, BH, (70, 80, 100), (150, 160, 175))
    elif art_ == 'regen': im = verlauf(BW, BH, (105, 115, 130), (175, 185, 195))
    elif art_ == 'gewitter': im = verlauf(BW, BH, (35, 35, 55), (95, 90, 110))
    elif art_ == 'winter': im = verlauf(BW, BH, (150, 185, 225), (235, 242, 250))
    else: im = verlauf(BW, BH, (70, 150, 225), (250, 215, 165))
    dr = ImageDraw.Draw(im)
    r = random.Random(seed)
    if art_ in ('regen', 'gewitter', 'sturm'):   # dicke Wolkenbänke
        wc = {'regen': (135, 140, 150), 'gewitter': (55, 55, 75), 'sturm': (95, 100, 115)}[art_]
        for _ in range(28):
            x, y, rr = r.uniform(-100, BW + 100), r.uniform(-60, 420), r.uniform(90, 190)
            dr.ellipse([x - rr * 1.6, y - rr * 0.6, x + rr * 1.6, y + rr * 0.6], fill=tuple(max(0, v + r.randint(-12, 12)) for v in wc))
    if art_ not in ('sturm', 'regen', 'gewitter'):
        dr.ellipse([680, 230, 860, 410], fill=(255, 225, 120))
    farben = {'wald': [(120, 160, 140), (80, 130, 90), (50, 105, 70), (35, 80, 55)],
              'hoehen': [(150, 170, 200), (115, 150, 170), (85, 125, 120), (60, 100, 80)],
              'sturm': [(100, 110, 125), (80, 95, 100), (60, 80, 75), (45, 65, 55)],
              'regen': [(125, 135, 145), (95, 115, 110), (70, 100, 85), (55, 85, 65)],
              'gewitter': [(70, 70, 90), (55, 65, 70), (45, 60, 55), (35, 50, 45)],
              'winter': [(205, 215, 230), (225, 232, 242), (240, 244, 250), (250, 252, 255)]}[art_]
    for k, c in enumerate(farben):
        y = 700 + k * 170
        huegel(dr, BW, y, 60 + k * 25, c, seed * 10 + k)
        if k >= 1 and art_ != 'hoehen' or k >= 2:
            for _ in range(10 + k * 6):
                x = r.uniform(0, BW)
                tanne(dr, x, y + 80 + r.uniform(-10, 30), 40 + k * 35, tuple(max(0, v - 25) for v in c) if art_ != 'winter' else (70, 110, 90))
        if k == 2 and art_ == 'wald':  # die Mümling
            dr.polygon([(0, y + 150), (BW, y + 110), (BW, y + 160), (0, y + 215)], fill=(120, 180, 215))
        if k == 1 and art_ == 'hoehen':  # Aussichtsturm auf der Höhe
            x0 = 760
            dr.rectangle([x0, y - 150, x0 + 26, y + 10], fill=(110, 95, 85), outline=(40, 30, 25), width=3)
            dr.polygon([(x0 - 12, y - 150), (x0 + 13, y - 190), (x0 + 38, y - 150)], fill=(160, 70, 50), outline=(40, 30, 25))
    if art_ == 'winter' and not frost:
        for _ in range(250):
            x, y = r.uniform(0, BW), r.uniform(0, BH); s = r.uniform(2, 5)
            dr.ellipse([x - s, y - s, x + s, y + s], fill=(255, 255, 255))
    return im.filter(ImageFilter.SMOOTH)


def laubbaum(dr, x, y, h, krone, r):
    dr.rectangle([x - h * 0.05, y - h * 0.45, x + h * 0.05, y], fill=(85, 60, 40))
    for _ in range(6):
        dx, dy, rr = r.uniform(-0.28, 0.28) * h, r.uniform(-0.75, -0.45) * h, r.uniform(0.18, 0.28) * h
        c = tuple(max(0, min(255, v + r.randint(-18, 18))) for v in krone)
        dr.ellipse([x + dx - rr, y + dy - rr, x + dx + rr, y + dy + rr], fill=c)


def haus(dr, x, y, w, dach=(170, 70, 50), wand=(240, 230, 210), licht=False):
    h = w * 0.7
    dr.rectangle([x, y - h, x + w, y], fill=wand, outline=(60, 45, 35), width=2)
    dr.polygon([(x - w * 0.1, y - h), (x + w / 2, y - h - w * 0.55), (x + w * 1.1, y - h)], fill=dach, outline=(60, 40, 30))
    for fx in (0.2, 0.6):
        dr.rectangle([x + w * fx, y - h * 0.7, x + w * (fx + 0.18), y - h * 0.4], fill=(255, 205, 110) if licht else (110, 130, 150))


def bg_land(art_, seed):
    """Gemalte Mümlingtal-Ansicht aus der Fantasie: bewaldete Höhenzüge, Wiesen mit Streuobst, die Mümling im Talgrund,
    ein Städtchen mit roten Dächern und spitzem Kirchturm, vorn ein Feld. Je nach Jahreszeit/Stimmung andere Farben."""
    BW, BH = 1000, 1500
    r = random.Random(seed * 7 + len(art_))
    P = {  # himmel oben/unten, ferne Höhe, nahe Höhe, Waldtupfer, Wiese, Feld vorn, Obstbaum, Dach, Wand, Wasser
        'fruehling': ((120, 170, 225), (225, 235, 240), (120, 150, 165), (60, 105, 70), (95, 150, 80), (150, 195, 95), (140, 190, 70), (245, 235, 240), (200, 90, 55), (240, 232, 215), (150, 190, 215)),
        'sommer':    ((90, 145, 215), (235, 235, 220), (105, 130, 145), (45, 85, 55), (70, 125, 60), (135, 175, 75), (195, 185, 90), (85, 140, 60), (205, 95, 55), (240, 232, 215), (140, 180, 205)),
        'herbst':    ((130, 160, 200), (240, 220, 185), (135, 140, 150), (90, 95, 60), (185, 120, 50), (140, 160, 80), (150, 125, 70), (210, 140, 50), (190, 85, 50), (235, 225, 205), (150, 175, 195)),
        'abend':     ((70, 75, 135), (250, 170, 110), (105, 90, 125), (55, 55, 75), (85, 75, 80), (95, 95, 70), (110, 95, 60), (70, 75, 55), (150, 80, 60), (230, 190, 150), (230, 160, 120)),
        'nebel':     ((190, 195, 202), (226, 229, 233), (170, 176, 184), (120, 135, 130), (115, 130, 120), (150, 165, 140), (140, 150, 120), (120, 135, 115), (170, 110, 90), (225, 222, 215), (190, 200, 205)),
        'dorfwinter':((150, 175, 210), (232, 238, 246), (175, 190, 210), (80, 100, 95), (110, 115, 110), (236, 240, 247), (240, 243, 249), (130, 120, 110), (175, 120, 110), (238, 232, 222), (170, 190, 205)),
    }[art_]
    h_o, h_u, ferne, nahe, wald, wiese, feld, obst, dach, wand, wasser = P
    im = verlauf(BW, BH, h_o, h_u); dr = ImageDraw.Draw(im)
    def var(c, d=14): return tuple(max(0, min(255, v + r.randint(-d, d))) for v in c)
    # Sonne / Wolken (weich)
    ov = Image.new('RGBA', (BW, BH)); od = ImageDraw.Draw(ov)
    if art_ == 'abend': od.ellipse([620, 470, 760, 610], fill=(255, 200, 120, 255))
    for _ in range(0 if art_ == 'nebel' else 6):   # Haufenwolken aus vielen Bällchen, flacher Boden
        cx_, cy_, w_ = r.uniform(-50, BW), r.uniform(90, 420), r.uniform(160, 320)
        for _ in range(14):
            bx = cx_ + r.uniform(-w_ / 2, w_ / 2); br = r.uniform(25, 55) * (1 - abs(bx - cx_) / w_)
            od.ellipse([bx - br, cy_ - br * 1.3, bx + br, cy_ + br * 0.3], fill=(255, 250, 245, 200) if art_ != 'abend' else (255, 175, 140, 190))
    im = Image.alpha_composite(im.convert('RGBA'), ov.filter(ImageFilter.GaussianBlur(6))).convert('RGB'); dr = ImageDraw.Draw(im)
    def kamm(y, amp, f, ph):
        return [(x, y + amp * (0.6 * math.sin(x / f + ph) + 0.4 * math.sin(x / (f * 0.37) + ph * 2))) for x in range(0, BW + 10, 10)]
    # zwei bewaldete Höhenzüge (hinten bläulich, vorn dunkelgrün) mit Baumtupfern
    for k, (y, amp, col) in enumerate(((610, 45, ferne), (690, 55, nahe))):
        pts = kamm(y, amp, 260 + k * 60, r.uniform(0, 6))
        dr.polygon([(0, BH)] + pts + [(BW, BH)], fill=col)
        for _ in range(1400 if k else 700):
            x = r.uniform(0, BW); i = min(len(pts) - 1, int(x / 10)); yt = pts[i][1]
            yy = r.uniform(yt + 4, yt + 190); rr = r.uniform(4, 9) * (1 + k * 0.4)
            c = var(col if not k else wald, 18)
            if art_ == 'herbst' and k and r.random() < 0.35: c = var((90, 105, 60), 15)   # Tannen zwischen buntem Laub
            if art_ == 'dorfwinter': c = var((215, 222, 232), 10) if r.random() < 0.55 else var((85, 100, 95), 12)
            dr.ellipse([x - rr, yy - rr * 0.8, x + rr, yy + rr * 0.8], fill=c)
    # Talgrund: Wiesen und Felder
    tal = kamm(860, 18, 300, r.uniform(0, 6))
    dr.polygon([(0, BH)] + tal + [(BW, BH)], fill=wiese)
    for _ in range(14):
        x, y = r.uniform(-60, BW), r.uniform(850, 1000); w_ = r.uniform(120, 260)
        dr.polygon([(x, y), (x + w_, y - 10), (x + w_ + 40, y + 45), (x + 25, y + 55)], fill=var(wiese, 22 if art_ != 'dorfwinter' else 4))
    # die Mümling: schlängelt sich durch den Talgrund, mit Ufergehölz
    fl = [(x, 985 + 22 * math.sin(x / 120 + 1.3) + 10 * math.sin(x / 47)) for x in range(-20, BW + 30, 15)]
    dr.line(fl, fill=wasser, width=14, joint='curve')
    dr.line([(x, y - 3) for x, y in fl], fill=tuple(min(255, v + 35) for v in wasser), width=3)
    for x, y in fl[::2]:
        if r.random() < 0.55:
            rr = r.uniform(8, 15); dr.ellipse([x - rr, y - 18 - rr, x + rr, y - 18 + rr * 0.8], fill=var(wald, 15) if art_ != 'dorfwinter' else var((120, 110, 100), 10))
    # Städtchen mit roten Dächern und Kirchturm
    cx = r.uniform(330, 620); haeuser = []
    for _ in range(140):
        x = r.gauss(cx, 150); y = r.gauss(930, 26)
        if 0 < x < BW: haeuser.append((y, x))
    haeuser.sort()
    for y, x in haeuser:
        w_ = r.uniform(14, 24); h_ = w_ * 0.55
        dr.rectangle([x, y - h_, x + w_, y], fill=var(wand, 10))
        dr.polygon([(x - 2, y - h_), (x + w_ / 2, y - h_ - w_ * 0.45), (x + w_ + 2, y - h_)], fill=var(dach if art_ != 'dorfwinter' else (240, 243, 248), 18))
        if art_ in ('abend', 'dorfwinter') and r.random() < 0.6: dr.rectangle([x + w_ * 0.3, y - h_ * 0.7, x + w_ * 0.5, y - h_ * 0.35], fill=(255, 205, 110))
        if r.random() < 0.18:
            rr = r.uniform(6, 11); dr.ellipse([x - rr, y - rr * 1.6, x + rr, y], fill=var(wald, 15) if art_ != 'dorfwinter' else var((120, 110, 100), 10))
    ky = 935
    dr.rectangle([cx, ky - 95, cx + 22, ky], fill=var(wand, 6), outline=(80, 65, 55))
    dr.polygon([(cx - 2, ky - 95), (cx + 11, ky - 190), (cx + 24, ky - 95)], fill=(55, 60, 75))
    dr.rectangle([cx - 50, ky - 38, cx, ky], fill=var(wand, 6)); dr.polygon([(cx - 54, ky - 38), (cx - 25, ky - 62), (cx + 4, ky - 38)], fill=var(dach, 8))
    # Streuobstwiese am Hang vorn
    hang = kamm(1090, 30, 340, r.uniform(0, 6))
    dr.polygon([(0, BH)] + hang + [(BW, BH)], fill=feld)
    for _ in range(9):
        x = r.choice((r.uniform(10, 330), r.uniform(650, 990))); i = min(len(hang) - 1, int(x / 10)); y = hang[i][1] + r.uniform(10, 60)
        hh = r.uniform(70, 120)
        dr.line([(x, y), (x, y - hh * 0.5)], fill=(90, 65, 45), width=6)
        for _ in range(9 if art_ != 'dorfwinter' else 0):
            rr = r.uniform(14, 26); dx, dy = r.uniform(-30, 30), r.uniform(-hh, -hh * 0.45)
            dr.ellipse([x + dx - rr, y + dy - rr, x + dx + rr, y + dy + rr], fill=var(obst, 20))
        if art_ == 'dorfwinter':
            for a_ in (-1, 1): dr.line([(x, y - hh * 0.45), (x + a_ * 30, y - hh * 0.9)], fill=(95, 80, 70), width=4)
    for _ in range(2600):   # Pinselstriche im Feld
        x, y = r.uniform(0, BW), r.uniform(1110, BH); l = r.uniform(8, 22)
        dr.line([(x, y), (x + r.uniform(-3, 3), y - l)], fill=var(feld, 22), width=2)
    if art_ == 'nebel':
        ov = Image.new('RGBA', (BW, BH)); od = ImageDraw.Draw(ov)
        for _ in range(16):
            x, y, w_ = r.uniform(-250, BW), r.uniform(700, 1060), r.uniform(350, 750)
            od.ellipse([x, y, x + w_, y + r.uniform(50, 120)], fill=(238, 240, 244, 185))
        im = Image.alpha_composite(im.convert('RGBA'), ov.filter(ImageFilter.GaussianBlur(40))).convert('RGB'); dr = ImageDraw.Draw(im)
    if art_ == 'dorfwinter':
        for _ in range(200):
            x, y = r.uniform(0, BW), r.uniform(0, BH); s_ = r.uniform(1.5, 4)
            dr.ellipse([x - s_, y - s_, x + s_, y + s_], fill=(255, 255, 255))
    # leicht gemalter Look: weichzeichnen + feines Korn
    im = im.filter(ImageFilter.GaussianBlur(1.1))
    arr = np.asarray(im).astype('int16') + np.random.RandomState(seed % 1000).randint(-7, 8, (BH, BW, 1))
    return Image.fromarray(np.clip(arr, 0, 255).astype('uint8'))


LAND_SAISON = {'fruehling': (3, 4, 5), 'sommer': (6, 7, 8), 'herbst': (9, 10, 11), 'dorfwinter': (12, 1, 2), 'abend': tuple(range(1, 13))}

# Studio fürs Abendvideo: Holzvertäfelung, Fenster mit Blick auf Schloss/Wald, Bildschirm für die Vorhersagekarte.
# Bildraum 1000x1500, Bildschirmfläche fix (siehe STUDIO_SCREEN) – wird beim Rendern auf Bildschirmkoordinaten umgerechnet.
STUDIO_SCREEN = (530, 190, 890, 700)
STUDIO_TISCH = 905   # Oberkante des Tisches im fertigen Bild (720x1280)


STUDIO_ZEIT = [None]   # (Datum, Stunde) des Studio-Videos – für Tag/Dämmerung/Nacht im Fenster
SONNENUNTERGANG = [16.7, 17.5, 18.3, 20.1, 20.9, 21.5, 21.4, 20.7, 19.7, 18.6, 16.9, 16.5]   # Bad König, Ortszeit, je Monat


def fenster_blick(w, h):
    """Blick aus dem Studiofenster aufs Schloss Bad König (eigene gemalte Bilder in video/studio/),
    in der Adventszeit mit Weihnachtsbaum; nach Sonnenuntergang abgedunkelt, Lichter leuchten weiter."""
    from PIL import ImageEnhance, ImageChops
    name = 'studio-fenster_advent.jpg' if WEIHNACHT[0] else 'studio-fenster.jpg'
    pfad = os.path.join(ROOT, 'video', 'studio', name)
    if not os.path.exists(pfad): pfad = os.path.join(ROOT, 'video', 'studio', 'studio-fenster.jpg')
    try: src = Image.open(pfad).convert('RGB')
    except Exception:
        return Image.new('RGB', (w, h), (160, 195, 220))
    s = h / (src.height * 0.70)              # Ausschnitt um das Schloss (Himmel + Gebäude, wenig Pflaster)
    src = src.resize((int(src.width * s), int(src.height * s)), Image.LANCZOS)
    x0 = max(0, min(src.width - w, int(src.width * 0.53 - w / 2)))
    y0 = int(src.height * 0.10)
    blick = src.crop((x0, y0, x0 + w, y0 + h))
    datum, stunde = STUDIO_ZEIT[0] or (None, None)
    if datum is not None and stunde is not None:
        su = SONNENUNTERGANG[datum.month - 1]
        if stunde >= su + 0.5 or stunde < 7:      # Nacht
            dunkel = ImageEnhance.Brightness(blick).enhance(0.38)
            dunkel = Image.blend(dunkel, Image.new('RGB', blick.size, (18, 28, 62)), 0.35)
            g = blick.convert('L').point(lambda v: 255 if v > 165 else 0)
            r_, g_, b_ = blick.split()
            warm = ImageChops.subtract(r_, b_).point(lambda v: 255 if v > 75 else 0)
            licht = ImageChops.multiply(g, warm)
            hell = ImageEnhance.Brightness(blick).enhance(1.25)
            blick = Image.composite(hell, dunkel, licht.filter(ImageFilter.GaussianBlur(1)))   # Lichterkette/Lampen bleiben hell
            glow = Image.new('RGB', blick.size, (255, 190, 90))
            blick = Image.composite(glow, blick, licht.filter(ImageFilter.GaussianBlur(6)).point(lambda v: int(v * 0.45)))
        elif stunde >= su - 1:                       # Dämmerung / Abendrot
            blick = Image.blend(ImageEnhance.Brightness(blick).enhance(0.75), Image.new('RGB', blick.size, (230, 140, 90)), 0.18)
    glas = Image.new('L', blick.size, 0); gd = ImageDraw.Draw(glas)   # leichte Spiegelung auf der Scheibe
    for k in range(0, w + h, 6):
        a = int(26 * max(0, 1 - abs(k - (w + h) * 0.35) / (w * 0.35)))
        if a: gd.line([(k, 0), (k - h, h)], fill=a, width=6)
    return Image.composite(Image.new('RGB', blick.size, (235, 240, 250)), blick, glas)


def bg_studio(seed):
    BW, BH = 1000, 1500
    r = random.Random(seed * 13 + 7)
    im = Image.new('RGB', (BW, BH), (107, 78, 52))
    dr = ImageDraw.Draw(im)
    for x in range(0, BW, 92):   # Holzvertäfelung
        dr.line([(x, 0), (x, 1500)], fill=(93, 66, 43), width=4)
    for y in range(0, 1100, 70):
        dr.line([(0, y), (BW, y)], fill=(118, 87, 58), width=1)
    # Fenster mit Blick auf Schloss Bad König und Wald
    fx0, fy0, fx1, fy1 = 90, 140, 430, 720
    dr.rectangle([fx0 - 18, fy0 - 18, fx1 + 18, fy1 + 18], fill=(78, 56, 36), outline=(50, 36, 22), width=6)
    sky = fenster_blick(fx1 - fx0, fy1 - fy0)
    im.paste(sky, (fx0, fy0))
    dr.line([(fx0 + (fx1 - fx0) // 2, fy0), (fx0 + (fx1 - fx0) // 2, fy1)], fill=(78, 56, 36), width=10)
    dr.line([(fx0, fy0 + (fy1 - fy0) // 2), (fx1, fy0 + (fy1 - fy0) // 2)], fill=(78, 56, 36), width=10)
    # Bildschirm an der Wand (Inhalt kommt beim Rendern dazu)
    for _ in range(90):   # leichtes Korn, damit die Wand nicht zu glatt wirkt
        x, y = r.uniform(0, BW), r.uniform(760, 1100)
        dr.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(130, 98, 66))
    sx0, sy0, sx1, sy1 = STUDIO_SCREEN
    dr.rounded_rectangle([sx0 - 14, sy0 - 14, sx1 + 14, sy1 + 14], radius=10, fill=(30, 28, 26))
    dr.rectangle([sx0, sy0, sx1, sy1], fill=(24, 36, 48))
    im = im.filter(ImageFilter.SMOOTH)
    if WEIHNACHT[0]:   # Weihnachtsdeko Variante B (17.11.2026): Lichterkette, Girlande, Baum
        try:
            import studio_weihnacht; im = studio_weihnacht.hintergrund(im)
        except Exception as e: print('Studio-Weihnachtsdeko nicht gezeichnet:', e)
    elif studio_gemuetlich_an():   # 31.12.2026 (Kingman): Lampe, Pflanze, Schlossplatz-Bild
        try:
            import studio_gemuetlich; im = studio_gemuetlich.hintergrund(im)
        except Exception as e: print('Gemütliches Studio nicht gezeichnet:', e)
    return im


def studio_gemuetlich_an():
    """Gemütliches Abendstudio außerhalb der Weihnachtsdeko – ab 1.1.2027 (Probevideos schon vorher)."""
    import datetime as _d
    return not WEIHNACHT[0] and (_d.date.today() >= _d.date(2027, 1, 1) or os.environ.get('PROBE') == '1')


GETRAENK = ['kaffee']
WARMER_ABEND = [False]   # abends noch ≥ 20 °C (Höchstwert ≥ 25 °C) → Limo   # Getränk auf dem Studiotisch


def dampf(t, cx, y0):
    """Aufsteigender Dampf über der Tasse: 3 weiche, schlängelnde Schwaden, die oben verblassen.
    Liefert (Bild, (x, y)) – kleines Bild, wird an Position eingesetzt (schnell)."""
    bw_, bh_ = 140, 220; ox, oy = cx - bw_ // 2, y0 - bh_ + 10
    im = Image.new('RGBA', (bw_, bh_), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    for k in range(3):
        ph = (t * 0.45 + k / 3) % 1
        for j in range(26):
            q = j / 25
            hoehe = q * 150 * (0.55 + 0.45 * ph) + ph * 30
            x = cx + (k - 1) * 12 + 16 * math.sin(q * 4.5 + t * 2.2 + k * 2) * q - ox
            y = y0 - hoehe - oy
            a = int(210 * (1 - q) * math.sin(math.pi * ph) * (0.6 + 0.4 * (1 - q)))
            r = 5 + 10 * q
            if a > 4: d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, a))
    return im.filter(ImageFilter.GaussianBlur(4)), (ox, oy)


def tasse(desk, art, top):
    """Getränk auf dem Studiotisch: kaffee (weiße Tasse), gluehwein (roter Becher mit Zimtstange), limo (Glas mit Eis/Zitrone)."""
    d = ImageDraw.Draw(desk)
    O = (25, 30, 40, 255)
    if art == 'kaffee':
        d.rounded_rectangle([430, top - 34, 500, top + 20], radius=8, fill=(240, 240, 235, 255), outline=O, width=4)
        d.arc([488, top - 22, 522, top + 10], 270, 90, fill=O, width=5)
        d.ellipse([436, top - 38, 494, top - 28], fill=(92, 58, 34, 255), outline=O, width=3)
        lx, ly = 465, top - 6   # Handzeichen auf der Tasse (gespreizte Finger, 2 + 2)
        H_ = (25, 30, 40, 255)
        d.rounded_rectangle([lx - 9, ly - 4, lx + 9, ly + 14], radius=5, outline=H_, width=2)          # Handfläche
        for fx_, l_, w_ in ((-7, 13, -6), (-3, 15, -5), (3, 15, 5), (7, 13, 6)):                     # Finger: zwei Paare, gespreizt
            d.line([(lx + fx_, ly - 3), (lx + fx_ + w_, ly - 3 - l_)], fill=H_, width=3)
        d.line([(lx - 9, ly + 6), (lx - 16, ly - 2)], fill=H_, width=3)                              # Daumen
    elif art == 'gluehwein':
        d.rounded_rectangle([430, top - 34, 500, top + 20], radius=8, fill=(178, 34, 40, 255), outline=O, width=4)
        d.arc([488, top - 22, 522, top + 10], 270, 90, fill=O, width=5)
        for k in range(5): d.ellipse([440 + k * 12, top - 6, 446 + k * 12, top], fill=(255, 255, 255, 255))   # Schneeflocken-Punkte
        d.ellipse([436, top - 38, 494, top - 28], fill=(110, 20, 35, 255), outline=O, width=3)
        d.line([(452, top - 34), (478, top - 66)], fill=(120, 72, 40, 255), width=7)   # Zimtstange
        d.line([(452, top - 34), (478, top - 66)], fill=(150, 95, 55, 255), width=3)
        d.ellipse([462, top - 40, 476, top - 32], fill=(240, 150, 40, 255))           # Orangenscheibe
    elif art == 'limo':
        d.polygon([(434, top - 50), (496, top - 50), (490, top + 20), (440, top + 20)], fill=(200, 230, 245, 140), outline=O)
        d.line([(434, top - 50), (440, top + 20)], fill=O, width=3); d.line([(496, top - 50), (490, top + 20)], fill=O, width=3)
        d.polygon([(437, top - 30), (493, top - 30), (490, top + 16), (440, top + 16)], fill=(250, 210, 80, 230))
        for (x, y) in ((448, top - 26), (468, top - 20), (458, top - 8)): d.rectangle([x, y, x + 14, y + 12], fill=(235, 248, 255, 220), outline=(170, 200, 220, 255))
        d.ellipse([480, top - 62, 512, top - 30], fill=(245, 225, 60, 255), outline=O, width=3)      # Zitronenscheibe am Rand
        d.line([(470, top - 72), (462, top - 10)], fill=(230, 60, 60, 255), width=5)                # Strohhalm
    return desk


def studio_desk_overlay():
    """Holztisch im Vordergrund (Bildkoordinaten) – verdeckt Max' Beine, sodass er am Tisch zu sitzen scheint."""
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    top = STUDIO_TISCH
    dr.rectangle([0, top, W, top + 46], fill=(150, 108, 68, 255))                    # Tischplatte
    dr.rectangle([0, top + 46, W, top + 58], fill=(110, 78, 48, 255))                # Kante
    dr.rectangle([0, top + 58, W, H], fill=(74, 52, 34, 255))                        # Front
    for y in range(top + 90, H, 34):
        dr.line([(0, y), (W, y)], fill=(62, 44, 28, 255), width=2)
    tasse(im, GETRAENK[0], top)   # Kaffee / Glühwein (Advent) / Limo (warmer Sommerabend)
    deko = False
    if WEIHNACHT[0]:   # Advent: Adventskranz und Geschenke statt Notizblock (17.11.2026)
        try:
            import studio_weihnacht; studio_weihnacht.tisch(im, top, ADVENT_KERZEN[0], flamme=not FLACKERN.get('studio')); dr = ImageDraw.Draw(im); deko = True
        except Exception as e: print('Adventskranz nicht gezeichnet:', e)
    if not deko and studio_gemuetlich_an():   # 31.12.2026: Laptop und Kerze im Glas statt Notizzettel
        try:
            import studio_gemuetlich; studio_gemuetlich.tisch(im, top, flamme=not FLACKERN.get('studio')); dr = ImageDraw.Draw(im); deko = True
        except Exception as e: print('Gemütlicher Tisch nicht gezeichnet:', e)
    if not deko: dr.rounded_rectangle([560, top + 4, 690, top + 24], radius=4, fill=(235, 235, 240, 255), outline=(25, 30, 40, 255), width=3)    # Notizen
    dr.text((W / 2, top + 150), 'ODENWALD-WETTER', font=F(34), fill=(215, 180, 130, 255), anchor='mm')
    return im


# Eigene Bilder: Dateiname = Ort, optional _saison (_sommer, _herbst, _winter, _fruehling, _advent)
EIGEN_NAME = {}

# ---------------------------------------------------------------------
#  Pflasterweg draußen: Max steht vorne auf einem Weg, das Bild dahinter ist
#  leicht unscharf eingeblendet (wie Greenscreen) und etwas hochgesetzt.
#  Zustand nach Wetter: trocken / regen (nass, Spiegelung, Pfützen) / frost (Reif) / schnee
# ---------------------------------------------------------------------
PF_TOP = H - 270          # Oberkante des Weges (links), rechts 30 px tiefer
PF_HOCH = 150             # so weit wird das Hintergrundbild hochgesetzt
PF_MAUER = ('stausee', 'nebel', 'schauer', 'kurpark-see', 'christmas-lights-see')   # Weitblick/Wasser: Steinmauer als Abschluss
PF_SCHNEEBILD = ('winter', 'schnee')
PFUETZEN = [(110, H - 130, 110), (560, H - 60, 140), (420, H - 200, 70)]
_PF_CACHE = {}


def pf_zustand(fx, bg_name):
    n = (bg_name or '').lower()
    if fx == 'schnee' or any(k in n for k in PF_SCHNEEBILD): return 'schnee'
    if fx in ('regen', 'gewitter', 'sturm'): return 'regen'
    if fx == 'frost': return 'frost'
    if fx == 'glatteis': return 'glatteis'   # 29.11.2026: nasser Eisspiegel
    return 'trocken'


def pf_maske():
    m = Image.new('L', (W, H), 0); ImageDraw.Draw(m).polygon([(0, H), (W, H), (W, PF_TOP + 30), (0, PF_TOP)], fill=255)
    return m


def pflaster(bgi, zust, bg_name):
    """Weg-Ebene (RGBA, W x H) passend zu Bild und Wetter – einmal je Hintergrund/Zustand berechnet."""
    from PIL import ImageStat, ImageEnhance
    key = (id(bgi), zust, bg_name)
    if key in _PF_CACHE and _PF_CACHE[key][0] is bgi: return _PF_CACHE[key][1]
    r = random.Random(3)
    hell = sum(ImageStat.Stat(bgi.convert('RGB').resize((64, 96))).mean) / 3
    nacht = hell < 95
    fak = 0.72 if zust == 'regen' else 1.0
    if nacht: fak *= max(0.35, hell / 130)
    p = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(p)
    d.polygon([(0, H), (W, H), (W, PF_TOP + 30), (0, PF_TOP)], fill=tuple(int(c * fak) for c in (120, 105, 95)) + (255,))
    steine = []
    for row in range(16):
        y = PF_TOP + row * 20; hh = 10 + row * 2
        for k in range(-2, 40):
            bw = 24 + row * 4; xx = k * bw + (row % 2) * bw // 2 + r.randint(-3, 3)
            c = r.choice([(140, 120, 108), (126, 104, 92), (150, 132, 118), (118, 98, 88), (160, 140, 125), (134, 96, 80)])
            d.rounded_rectangle([xx, y, xx + bw - 4, y + hh], radius=4, fill=tuple(int(q * fak) for q in c) + (255,))
            steine.append((xx, y, bw, hh))
    d.line([(0, PF_TOP), (W, PF_TOP + 30)], fill=tuple(int(c * fak) for c in (90, 80, 70)) + (255,), width=4)
    maske = pf_maske()
    p.putalpha(ImageChops_min(p.split()[3], maske))
    if nacht:   # Farbschein der Lichter im Bild aufs Pflaster
        mittel = tuple(int(c) for c in ImageStat.Stat(bgi.convert('RGB').resize((32, 48))).mean)
        tint = Image.new('RGBA', (W, H), mittel + (0,)); tint.putalpha(maske.point(lambda v: int(v * 0.25)))
        p.alpha_composite(tint)
    if zust == 'regen':   # nasse Spiegelung des Bildes
        b = bgi.convert('RGB'); sc = W / b.width
        b = b.resize((W, int(b.height * sc))).transpose(Image.FLIP_TOP_BOTTOM).filter(ImageFilter.GaussianBlur(4))
        sp = Image.new('RGBA', (W, H), (0, 0, 0, 0)); sp.paste(b.convert('RGBA'), (0, PF_TOP))
        grad = Image.linear_gradient('L').resize((W, H - PF_TOP)).point(lambda v: int(105 * (1 - v / 255)))
        a = Image.new('L', (W, H), 0); a.paste(grad, (0, PF_TOP))
        sp.putalpha(ImageChops_min(a, maske)); p.alpha_composite(sp)
        pm = Image.new('L', (W, H), 0); pd = ImageDraw.Draw(pm)   # Pfützen, weich und unregelmäßig
        for (cx, cy, rw) in PFUETZEN:
            for j in range(5):
                ox, oy, f_ = r.uniform(-rw * .35, rw * .35), r.uniform(-4, 4), r.uniform(.45, .8)
                pd.ellipse([cx + ox - rw * f_, cy + oy - rw * .16 * f_, cx + ox + rw * f_, cy + oy + rw * .16 * f_], fill=230)
        pm = pm.filter(ImageFilter.GaussianBlur(4))
        himmel = bgi.convert('RGB').crop((0, 0, bgi.width, int(bgi.height * 0.35))).transpose(Image.FLIP_TOP_BOTTOM)   # Pfützen spiegeln den Himmel
        b2 = ImageEnhance.Brightness(himmel.resize((W, H - PF_TOP)).filter(ImageFilter.GaussianBlur(2))).enhance(0.9)
        sp2 = Image.new('RGBA', (W, H), (0, 0, 0, 0)); sp2.paste(b2.convert('RGBA'), (0, PF_TOP))
        sp2.putalpha(pm); p.alpha_composite(sp2)
    elif zust in ('frost', 'glatteis'):
        o = Image.new('RGBA', (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(o)
        for (xx, y, bw, hh) in steine:
            for _ in range(int(bw / 3)): od.point((xx + r.uniform(0, bw - 4), y + r.uniform(0, hh * .5)), fill=(235, 242, 250, 220))
            od.line([(xx + 3, y + 1), (xx + bw - 7, y + 1)], fill=(225, 235, 248, 200), width=2)
        o.putalpha(ImageChops_min(o.split()[3], maske)); p.alpha_composite(o)
        bl = Image.new('RGBA', (W, H), (200, 220, 245, 0)); bl.putalpha(maske.point(lambda v: int(v * (.38 if zust == 'glatteis' else .23)))); p.alpha_composite(bl)
        if zust == 'glatteis':   # 29.11.2026: spiegelglatter Eisfilm – helle Glanzstreifen auf dem Weg
            o = Image.new('RGBA', (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(o)
            for _ in range(26):
                y = r.uniform(PF_TOP + 20, H - 10); x = r.uniform(-100, W); l = r.uniform(80, 260)
                od.line([(x, y), (x + l, y - l * .08)], fill=(245, 250, 255, int(r.uniform(90, 180))), width=int(r.uniform(2, 5)))
            o = o.filter(ImageFilter.GaussianBlur(1.5)); o.putalpha(ImageChops_min(o.split()[3], maske)); p.alpha_composite(o)
    elif zust == 'schnee':
        o = Image.new('RGBA', (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(o)
        od.polygon([(0, H), (W, H), (W, PF_TOP + 30), (0, PF_TOP)], fill=tuple(int(c * (0.55 if nacht else 1)) for c in (240, 244, 250)) + (240,))
        for _ in range(500):
            x = r.uniform(0, W); y = r.uniform(PF_TOP + 10, H); od.ellipse([x - 6, y - 2, x + 6, y + 3], fill=(212, 220, 232, 150))
        for (xx, y, bw, hh) in steine:
            if r.random() < 0.06: od.rounded_rectangle([xx + 4, y + 3, xx + bw - 8, y + hh - 3], radius=3, fill=(130, 115, 105, 150))
        p.alpha_composite(o)
    if any(k in (bg_name or '').lower() for k in PF_MAUER):   # niedrige Steinmauer als Abschluss (Aussichtsterrasse)
        o = Image.new('RGBA', (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(o); x = -10
        while x < W:
            bw = r.randint(38, 62); y0 = PF_TOP - 26 + 30 * x / W
            c = tuple(int(q * fak) for q in r.choice([(150, 128, 105), (138, 116, 96), (160, 140, 118)]))
            od.rounded_rectangle([x, y0, x + bw - 3, y0 + 28], radius=5, fill=c + (255,))
            od.line([(x + 3, y0 + 2), (x + bw - 7, y0 + 2)], fill=tuple(min(255, q + 30) for q in c) + (255,), width=2)
            if zust == 'schnee': od.rounded_rectangle([x, y0 - 4, x + bw - 3, y0 + 6], radius=4, fill=(240, 244, 250, 255))
            x += bw
        p.alpha_composite(o)
    sh = Image.new('RGBA', (W, H), (0, 0, 0, 0)); ImageDraw.Draw(sh).ellipse([110, H - 165, 470, H - 120], fill=(0, 0, 0, 95))
    p.alpha_composite(sh.filter(ImageFilter.GaussianBlur(8)))   # Schatten unter Max
    _PF_CACHE[key] = (bgi, p)
    return p


def ImageChops_min(a, b):
    from PIL import ImageChops
    return ImageChops.darker(a, b)


def pf_hintergrund(bgi):
    """Hintergrund leicht unscharf (Greenscreen-Tiefe), einmal je Bild."""
    from PIL import ImageEnhance
    key = ('bg', id(bgi))
    if key not in _PF_CACHE or _PF_CACHE[key][0] is not bgi:
        _PF_CACHE[key] = (bgi, ImageEnhance.Brightness(bgi.convert('RGB').filter(ImageFilter.GaussianBlur(2.2))).enhance(0.94))
    return _PF_CACHE[key][1]
ORT_WORTE = {'kurpark': ('Kurpark',), 'therme': ('Therme', 'Sauna', 'Salzgrotte', 'Thermalbad'), 'limesturm': ('Limesturm', 'Vielbrunn'),
             'wuerzberg': ('Würzberg', 'Römerbad', 'Kastellbad'), 'haselburg': ('Haselburg',), 'eulbach': ('Eulbach',),
             'erbach': ('Schloss Erbach', 'Erbach'), 'felsenmeer': ('Felsenmeer',), 'michelstadt': ('Michelstadt', 'Michelstädter'),
             'stausee': ('Stausee', 'Marbach'), 'viadukt': ('Viadukt',), 'christmas-lights': ('Christmas Lights', 'Wintermarkt'),
             'burg-breuberg': ('Breuberg',), 'burg-freienstein': ('Freienstein',),
             'schnee': ('Schlitten', 'Schnee', 'Winterwunderland'), 'nebel': ('Nebel', 'Grau in grau')}


def saison_ok(name, heute):
    m, t = heute.month, heute.day
    if name.startswith('christmas-lights'):   # Christmas Lights im Kurpark: 13.11. bis 10.01. (nur wenn Max sie erwähnt, siehe nur_bei_nennung)
        return (m == 11 and t >= 13) or m == 12 or (m == 1 and t <= 10)
    if name.endswith('_advent'): return (m == 11 and t >= 15) or m == 12 or (m == 1 and t <= 6)
    if name.endswith('_winter'): return m in (11, 12, 1, 2)
    if name.endswith('_herbst'): return m in (9, 10, 11)
    if name.endswith('_fruehling'): return m in (3, 4, 5)
    if name.endswith('_sommer'): return m in (5, 6, 7, 8, 9)
    return True


def nur_bei_nennung(name):
    """Bilder, die nur kommen, wenn Max den Ort ausdrücklich nennt (nicht zufällig im Wechsel)."""
    return (name or '').startswith('christmas-lights')


def bild_zum_text(text, kandidaten, n_=0):
    """Passendes Bild zum Text. Spezifischere Orte (Christmas Lights) vor allgemeinen (Kurpark); bei mehreren Bildern wird gewechselt."""
    for ort, worte in sorted(ORT_WORTE.items(), key=lambda x: x[0] != 'christmas-lights'):
        if any(w in text for w in worte):
            tr = [k for k in kandidaten if EIGEN_NAME.get(k, '').startswith(ort)]
            if tr: return tr[n_ % len(tr)]
    return None


def lichterkette(im, seed):
    """Advents-Look: Lichterketten quer übers Bild und leuchtende Punkte (auf Raureif- bzw. Schneelandschaft)."""
    im = im.copy(); dr = ImageDraw.Draw(im); r = random.Random(seed); W_, H_ = im.size
    farben = [(255, 210, 90), (255, 90, 80), (120, 220, 130), (110, 170, 255), (255, 240, 200)]
    for k, y0 in enumerate((70, 190)):
        pts = [(x, y0 + 45 * math.sin(math.pi * x / W_) + 10 * k) for x in range(0, W_ + 20, 20)]
        dr.line(pts, fill=(60, 70, 60), width=3)
        for i, (x, y) in enumerate(pts[1::2]):
            c = farben[(i + k) % len(farben)]
            dr.ellipse([x - 9, y + 4, x + 9, y + 24], fill=c, outline=(80, 80, 60))
    for _ in range(30):
        x, y = r.uniform(0, W_), r.uniform(H_ * 0.62, H_ * 0.85); c = r.choice(farben)
        dr.ellipse([x - 4, y - 4, x + 4, y + 4], fill=c)
    return im


def hintergruende(seed):
    bgs = {}
    sch = Image.open(os.path.join(ROOT, 'vorschau.jpg')).convert('RGB')
    s = 1500 / sch.height
    bgs['schloss'] = sch.resize((int(sch.width * s), 1500), Image.LANCZOS)
    for k in ('wald', 'hoehen', 'sturm', 'winter', 'frost', 'regen', 'gewitter'):
        bgs[k] = bg_landschaft(k, seed)
    for k in ('fruehling', 'sommer', 'herbst', 'abend', 'nebel', 'dorfwinter'):
        bgs['land_' + k] = bg_land(k, seed)
    bgs['studio'] = bg_studio(seed)
    if WEIHNACHT[0]:
        bgs['advent'] = lichterkette(bg_landschaft('frost', seed), seed)
        bgs['advent_schnee'] = lichterkette(bg_landschaft('winter', seed), seed + 1)
    eigene = sorted(glob.glob(os.path.join(ROOT, 'video', 'hintergruende', '*.[jp][pn]g')))
    for i, p in enumerate(eigene):  # eigene KI-Bilder ersetzen reihum die gezeichneten Landschaften
        try:
            im = Image.open(p).convert('RGB'); s = max(1000 / im.width, 1500 / im.height)
            bgs['eigen%d' % i] = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
            EIGEN_NAME['eigen%d' % i] = os.path.splitext(os.path.basename(p))[0].lower()
        except Exception as e:
            print('Bild übersprungen:', p, e)
    return bgs


# --- der Moderator ---
HAUT, HAAR, JACKE, JACKE2, HOSE, LINIE = (247, 205, 170), (95, 60, 35), (30, 130, 120), (240, 140, 40), (55, 65, 80), (25, 30, 40)


def look_fuer(d):
    """Kleidung nach Wetterlage: winter, regen, kuehl, normal, warm, sonne."""
    w = wort_tag(d)
    if w == 'Schnee' or d['schnee'] >= 1 or d['tmax'] <= 4: return 'winter'
    if w in ('Regen', 'Gewitter', 'Nieselregen', 'Schauer') or nass_tag(d): return 'regen'
    if d['tmax'] <= 11: return 'kuehl'
    if d['tmax'] >= 20: return 'sonne' if w in ('sonnig', 'heiter bis wolkig') else 'warm'
    return 'normal'


# Oberteil je Look: (Farbe Jacke/Shirt, Farbe Weste oder None, kurze Ärmel)
OUTFIT = {'winter': ((200, 45, 50), None, False),          # dicke rote Daunenjacke
          'regen': ((250, 200, 30), None, False),          # gelbe Regenjacke (Friesennerz)
          'kuehl': ((30, 130, 120), (60, 70, 85), False),  # Softshell mit dunkler Weste
          'normal': ((30, 130, 120), (60, 70, 85), False),     # Wettersprecher: Jacke mit dunkler Weste
          'sturm': ((30, 130, 120), (60, 70, 85), False),   # Softshell, Mütze ist weggeflogen
          'warm': ((70, 140, 200), None, True),            # blaues Funktions-Shirt
          'sonne': ((240, 140, 40), None, True)}           # oranges T-Shirt


def schippe(d, P, L):
    """Schneeschippe in der linken Hand (Stiel bis zum Boden, Schaufelblatt neben den Schuhen)."""
    d.line(P(118, 520, 100, 718), fill=LINIE, width=16 * 2)
    d.line(P(118, 520, 100, 718), fill=(150, 100, 55), width=10 * 2)
    d.rounded_rectangle(P(100, 500, 140, 516), radius=6 * 2, fill=(40, 40, 45), outline=LINIE, width=L)   # Griff
    d.polygon(P(52, 712, 148, 712, 140, 758, 60, 758), fill=(30, 110, 200), outline=LINIE)                # Blatt
    d.line(P(58, 738, 142, 738), fill=(250, 250, 255), width=8 * 2)                                       # Schnee drauf


def schirm(d, P, L):
    """Roter Regenschirm über dem Kopf, Griff in der linken Hand."""
    d.line(P(118, 530, 112, 90), fill=LINIE, width=10 * 2)
    d.chord(P(-8, 4, 262, 176), 180, 360, fill=(200, 40, 50), outline=LINIE, width=L)
    for x in (32, 77, 127, 172, 217): d.line(P(127, 6, x, 88), fill=(150, 25, 35), width=3 * 2)


# ---------------------------------------------------------------------
#  Max in Ebenen: Beine, Oberkörper (beide Arme), Kopf (Mundformen, Mimik, Augen),
#  Schal mit schwingendem Ende, Mützenzipfel/Bommel und Requisiten.
#  MaxFigur setzt die Ebenen Bild für Bild zusammen, MaxAnimation steuert die Bewegung.
# ---------------------------------------------------------------------
SCHULTER_R, SCHULTER_L = (262, 330), (118, 330)
POSEN = {   # rechter Arm: Ellbogen (x, y), Hand (x, y) in Grundkoordinaten
    'haengt': (288, 450, 261, 533),
    'zeigt': (320, 270, 355, 181),
    'daumen': (300, 430, 311, 375),
    'winkt': (318, 300, 331, 185),
    'offen': (300, 452, 338, 410),
    'finger': (306, 432, 318, 352),   # Zeigefinger hoch: „Aufgepasst!“
}
POSEN_L = {'haengt': (92, 450, 121, 533), 'offen': (80, 452, 42, 410)}
POSE_NR = {0: 'haengt', 1: 'zeigt', 2: 'daumen', 3: 'winkt', 4: 'offen', 5: 'finger'}
KOPF_DREH = (190, 262)   # Drehpunkt am Hals (Kopf-Koordinaten)
KOPF_H = 312             # Kopf-Ebene reicht von y=0 bis hier
KOPF_Y = 18              # Kopf sitzt so viel tiefer auf dem Hals (kürzerer Hals)
HUEFTE = (190, 540)      # Drehpunkt des Oberkörpers
SCHAL_DREH = (168, 288)  # Schalende hängt hier
VISEME = ('ruhe', 'A', 'E', 'I', 'O', 'U', 'MBP', 'FV', 'L', 'etc')


def _hand_typ(pose, tabelle=POSEN):
    best, dist = 'haengt', 1e9
    for k, v in tabelle.items():
        dd = sum((a - b) ** 2 for a, b in zip(pose, v)) ** 0.5
        if k == 'winkt': dd = min(dd, sum((a - b) ** 2 for a, b in zip(pose, (v[0], v[1], v[2] + 22, v[3]))) ** 0.5)
        if dd < dist: best, dist = k, dd
    return best if dist < 18 else 'haengt'


def _aermel(d, P, pts, look):
    JACKE_, WESTE, KURZ = OUTFIT.get(look, OUTFIT['normal'])
    S = 2
    d.line(pts, fill=LINIE, width=48 * S, joint='curve')
    if not KURZ:
        d.line(pts, fill=JACKE_, width=36 * S, joint='curve'); return
    d.line(pts, fill=HAUT, width=36 * S, joint='curve')
    x0, y0, x1, y1 = pts[0], pts[1], pts[2], pts[3]
    xm, ym = x0 + (x1 - x0) * 0.45, y0 + (y1 - y0) * 0.45
    d.line([x0, y0, xm, ym], fill=LINIE, width=50 * S)
    d.line([x0, y0, xm, ym], fill=JACKE_, width=40 * S)


def _hand(d, P, hx, hy, typ, spiegel=False):
    S, L = 2, 10
    sx = -1 if spiegel else 1
    if typ == 'winkt':
        for k in range(4):
            fx = hx - 19 + k * 12
            d.rounded_rectangle(P(fx, hy - 57 + abs(k - 1.5) * 6, fx + 11, hy - 13), radius=5 * S, fill=HAUT, outline=LINIE, width=3 * S)
    elif typ == 'offen':
        for k in range(4):
            fx = hx - 14 + k * 10 if not spiegel else hx + 5 - k * 10
            d.rounded_rectangle(P(fx, hy - 44 + abs(k - 1.5) * 5, fx + 9, hy - 10), radius=4 * S, fill=HAUT, outline=LINIE, width=3 * S)
    d.ellipse(P(hx - 21, hy - 21, hx + 21, hy + 21), fill=HAUT, outline=LINIE, width=L)
    if typ == 'daumen':
        d.rounded_rectangle(P(hx - 9, hy - 57, hx + 11, hy - 13), radius=9 * S, fill=HAUT, outline=LINIE, width=4 * S)
    elif typ == 'zeigt':
        d.line(P(hx + 7, hy - 9, hx + 23, hy - 41), fill=LINIE, width=16 * S)
        d.line(P(hx + 7, hy - 9, hx + 23, hy - 41), fill=HAUT, width=9 * S)
    elif typ == 'finger':
        d.line(P(hx + 3, hy - 14, hx + 6, hy - 52), fill=LINIE, width=16 * S)
        d.line(P(hx + 3, hy - 14, hx + 6, hy - 52), fill=HAUT, width=9 * S)


def max_beine():
    """Beide Beine einzeln (für die Laufbewegung): Liste [(bild, drehpunkt)]."""
    S = 2; L = 5 * S
    def P(*xy): return [v * S for v in xy]
    aus = []
    for (x0, x1, s0, s1, hx) in ((130, 182, 120, 188, 156), (198, 250, 192, 260, 224)):
        im = Image.new('RGBA', (380 * S, 760 * S), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        d.rounded_rectangle(P(x0, 520, x1, 725), radius=20 * S, fill=HOSE, outline=LINIE, width=L)
        d.rounded_rectangle(P(s0, 712, s1, 744), radius=13 * S, fill=(50, 38, 32), outline=LINIE, width=L)
        aus.append((im.resize((380, 760), Image.LANCZOS), (hx, 528)))
    return aus


def max_oberkoerper(pose_r, pose_l, look='normal', studio=False, prop=None):
    """Oberkörper mit beiden Armen in beliebiger Stellung und Hals (ohne Kopf, ohne Beine)."""
    S = 2
    w, h = 380 * S, 760 * S
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    L = 5 * S
    def P(*xy): return [v * S for v in xy]
    JACKE_, WESTE, KURZ = OUTFIT.get(look, OUTFIT['normal'])
    # linker Arm (hinter dem Rumpf)
    ex, ey, hx, hy = pose_l
    _aermel(d, P, P(SCHULTER_L[0], SCHULTER_L[1], ex, ey, hx, hy), look)
    _hand(d, P, hx, hy, _hand_typ(pose_l, POSEN_L), spiegel=True)
    d.rounded_rectangle(P(108, 290, 272, 560), radius=46 * S, fill=JACKE_, outline=LINIE, width=L)
    if WESTE:
        d.polygon(P(150, 300, 190, 300, 182, 560, 150, 560), fill=WESTE, outline=LINIE)
        d.polygon(P(230, 300, 190, 300, 198, 560, 230, 560), fill=WESTE, outline=LINIE)
    if look == 'winter':
        for y in (360, 410, 460, 510): d.line(P(116, y, 264, y), fill=(160, 30, 40), width=4 * S)
    if not KURZ: d.line(P(190, 300, 190, 560), fill=(220, 220, 225), width=4 * S)
    dunkel = tuple(int(v * 0.72) for v in (WESTE or JACKE_))
    d.line(P(150, 470, 178, 470), fill=dunkel, width=5 * S)
    d.line(P(202, 470, 230, 470), fill=dunkel, width=5 * S)
    if KURZ:
        d.chord(P(160, 270, 220, 320), 0, 180, fill=HAUT, outline=LINIE, width=L)
    else:
        d.polygon(P(148, 278, 190, 330, 232, 278, 224, 300, 190, 345, 156, 300), fill=JACKE_, outline=LINIE)
        d.polygon(P(166, 284, 190, 318, 214, 284), fill=(245, 245, 245), outline=LINIE)
    d.rounded_rectangle(P(203, 336, 263, 360), radius=6 * S, fill=(255, 255, 255), outline=LINIE, width=3 * S)
    d.text(P(233, 348), 'MAX', font=ImageFont.truetype(B, 13 * S), fill=(30, 130, 120), anchor='mm')
    d.rounded_rectangle(P(158, 338, 170, 352), radius=2 * S, fill=(70, 70, 78), outline=LINIE, width=2 * S)
    d.ellipse(P(156, 324, 172, 340), fill=(35, 35, 40), outline=LINIE, width=2 * S)
    d.line(P(164, 352, 160, 380), fill=(35, 35, 40), width=2 * S)
    # rechter Arm (vor dem Rumpf)
    ex, ey, hx, hy = pose_r
    _aermel(d, P, P(SCHULTER_R[0], SCHULTER_R[1], ex, ey, hx, hy), look)
    _hand(d, P, hx, hy, _hand_typ(pose_r))
    d.rectangle(P(172, 250, 208, 295), fill=HAUT, outline=LINIE, width=L)   # Hals
    return im.resize((w // S, h // S), Image.LANCZOS)


def max_koerper(pose, look='normal', studio=False):
    """Ganzer Körper ohne Kopf (Beine + Oberkörper, linker Arm hängt) – für Einzelbilder."""
    im = Image.new('RGBA', (380, 760), (0, 0, 0, 0))
    for b, _ in max_beine(): im.alpha_composite(b)
    im.alpha_composite(max_oberkoerper(pose, POSEN_L['haengt'], look, studio))
    return im


def _mund(d, P, vis, auf, ausdruck):
    """Mundform zeichnen. vis: Mundbild (Visem), auf 1..3 = wie weit offen."""
    S = 2
    ROT, ZUNGE, ZAHN = (140, 40, 50), (220, 90, 100), (255, 255, 255)
    if vis == 'ruhe':
        if ausdruck == 'freude':
            d.chord(P(164, 196, 216, 228), 10, 170, fill=ROT, outline=LINIE, width=4 * S)
            d.rectangle(P(172, 212, 208, 216), fill=ZAHN)
        elif ausdruck == 'besorgt':
            d.arc(P(166, 210, 214, 236), 200, 340, fill=LINIE, width=5 * S)
        elif ausdruck == 'staunen':
            d.ellipse(P(183, 204, 199, 222), fill=ROT, outline=LINIE, width=4 * S)
        elif ausdruck == 'nachdenklich':
            d.line(P(172, 214, 210, 210), fill=LINIE, width=5 * S)
        else:
            d.arc(P(160, 190, 220, 228), 10, 170, fill=LINIE, width=5 * S)
        return
    f = (0.65, 0.85, 1.0)[max(1, min(3, auf)) - 1]
    if vis == 'MBP':
        d.line(P(168, 211, 212, 211), fill=LINIE, width=6 * S)
        d.arc(P(164, 196, 216, 222), 25, 155, fill=(150, 70, 70), width=3 * S)
    elif vis == 'A':
        o = 26 * f; top, bot = 204, 212 + o
        d.chord(P(162, top, 218, bot), 0, 180, fill=ROT, outline=LINIE, width=4 * S)
        d.rectangle(P(172, (top + bot) / 2 + 1, 208, (top + bot) / 2 + 6), fill=ZAHN)
        d.ellipse(P(180, bot - 10, 200, bot - 3), fill=ZUNGE)
    elif vis == 'E':
        o = 21 * f
        d.chord(P(158, 202, 222, 212 + o), 0, 180, fill=ROT, outline=LINIE, width=4 * S)
        d.rectangle(P(168, 208, 212, 213), fill=ZAHN)
    elif vis == 'I':
        o = 13 * f
        d.chord(P(156, 203, 224, 212 + o), 0, 180, fill=ROT, outline=LINIE, width=4 * S)
        d.rectangle(P(166, 208, 214, 212), fill=ZAHN)
    elif vis == 'O':
        o = 30 * f
        d.ellipse(P(176, 202, 204, 204 + o), fill=ROT, outline=LINIE, width=4 * S)
        d.ellipse(P(183, 198 + o, 197, 202 + o), fill=ZUNGE)
    elif vis == 'U':
        d.ellipse(P(181, 203, 199, 223), fill=ROT, outline=LINIE, width=5 * S)
        d.arc(P(176, 199, 204, 227), 0, 360, fill=(170, 80, 80), width=2 * S)
    elif vis == 'FV':
        d.chord(P(166, 204, 214, 222), 0, 180, fill=ROT, outline=LINIE, width=4 * S)
        d.rectangle(P(170, 206, 210, 212), fill=ZAHN)
        d.line(P(168, 214, 212, 214), fill=(170, 80, 80), width=4 * S)
    elif vis == 'L':
        o = 18 * f
        d.chord(P(162, 204, 218, 212 + o), 0, 180, fill=ROT, outline=LINIE, width=4 * S)
        d.rectangle(P(172, 208, 208, 212), fill=ZAHN)
        d.ellipse(P(182, 210, 198, 218), fill=ZUNGE)
    else:   # etc: leicht geöffnet mit Zähnen
        o = 10 * f
        d.chord(P(162, 205, 218, 212 + o), 0, 180, fill=ROT, outline=LINIE, width=4 * S)
        d.rectangle(P(172, 209, 208, 213), fill=ZAHN)


def max_kopf(vis, auf, auge, blick, braue, ausdruck='neutral', look='normal', prop=None, ohne_zipfel=False):
    """Kopf-Ebene (y 0..KOPF_H). vis = Mundbild, auf 1..3, auge 0 offen/1 halb/2 zu, blick -1..1,
    braue -1 ernst/0/1/2 hoch, ausdruck neutral/freude/staunen/nachdenklich/besorgt."""
    S = 2
    w, h = 380 * S, KOPF_H * S
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    L = 5 * S
    def P(*xy): return [v * S for v in xy]
    d.ellipse(P(110, 60, 270, 260), fill=HAUT, outline=LINIE, width=L)
    bart = Image.new('RGBA', im.size, (0, 0, 0, 0)); bd = ImageDraw.Draw(bart)
    bd.chord(P(124, 150, 256, 258), 15, 165, fill=HAAR + (38,))
    im.alpha_composite(bart); d = ImageDraw.Draw(im)
    d.ellipse(P(100, 140, 126, 190), fill=HAUT, outline=LINIE, width=L)
    d.ellipse(P(254, 140, 280, 190), fill=HAUT, outline=LINIE, width=L)
    d.chord(P(108, 52, 272, 176), 180, 360, fill=HAAR, outline=LINIE, width=L)
    d.pieslice(P(118, 36, 262, 150), 200, 340, fill=HAAR)
    d.polygon(P(128, 108, 150, 62, 205, 40, 258, 70, 262, 108, 230, 88, 190, 98, 160, 90), fill=HAAR)
    d.line(P(150, 62, 205, 40, 258, 70), fill=LINIE, width=4 * S, joint='curve')
    d.arc(P(160, 60, 240, 110), 200, 300, fill=(70, 42, 22), width=3 * S)
    d.rectangle(P(114, 108, 128, 146), fill=HAAR)
    d.rectangle(P(252, 108, 266, 146), fill=HAAR)
    bx = blick * 5
    by = -3 if ausdruck == 'nachdenklich' else 0
    gross = 2 if ausdruck == 'staunen' else 0
    for n_, ex in enumerate((158, 222)):
        if auge >= 2:
            if ausdruck == 'freude': d.arc(P(ex - 15, 148, ex + 15, 168), 180, 360, fill=LINIE, width=4 * S)   # Lachaugen
            else: d.arc(P(ex - 15, 145, ex + 15, 165), 0, 180, fill=LINIE, width=4 * S)
        else:
            d.ellipse(P(ex - 13 - gross, 138 - gross, ex + 13 + gross, 168 + gross), fill=(255, 255, 255), outline=LINIE, width=3 * S)
            d.ellipse(P(ex - 7 + bx, 146 + by, ex + 7 + bx, 162 + by), fill=(60, 90, 140))
            d.ellipse(P(ex - 2 + bx, 148 + by, ex + 3 + bx, 153 + by), fill=(255, 255, 255))
            if auge == 1:
                d.chord(P(ex - 13, 138, ex + 13, 168), 180, 360, fill=HAUT)
                d.line(P(ex - 13, 153, ex + 13, 153), fill=LINIE, width=4 * S)
            if ausdruck == 'freude':   # Wangen schieben das Unterlid hoch
                d.chord(P(ex - 15, 158, ex + 15, 182), 180, 360, fill=HAUT)
                d.arc(P(ex - 14, 158, ex + 14, 180), 200, 340, fill=LINIE, width=3 * S)
        hoch = {0: 0, 1: 4, 2: 8, -1: 0}.get(braue, 0)
        if ausdruck in ('freude',): hoch += 2
        if ausdruck == 'staunen': hoch = max(hoch, 9)
        l_y, r_y = 126 - hoch, 122 - hoch
        innen = 0
        if braue == -1: innen = 6           # ernst: innere Enden tiefer
        if ausdruck == 'besorgt': innen = -7  # besorgt: innere Enden hoch
        if n_ == 0: r_y += innen
        else: l_y += innen
        if ausdruck == 'nachdenklich' and n_ == 1: l_y -= 7; r_y -= 9   # eine Braue hoch
        d.line(P(ex - 16, l_y, ex + 14, r_y), fill=HAAR, width=6 * S)
    d.line(P(190, 165, 182, 195, 194, 198), fill=(200, 140, 110), width=4 * S)
    wange = 1.0 if ausdruck != 'freude' else 1.25
    for cx_ in (143, 237):
        rx, ry = 13 * wange, 9 * wange
        d.ellipse(P(cx_ - rx, 194 - ry, cx_ + rx, 194 + ry), fill=(250, 170, 150))
    _mund(d, P, vis, auf, ausdruck)
    if WEIHNACHT[0] and look != 'sturm':
        d.polygon(P(108, 112, 272, 112, 250, 50, 232, 40, 214, 34, 150, 52), fill=(200, 35, 45), outline=LINIE)
        d.line(P(108, 112, 150, 52, 214, 34), fill=LINIE, width=L); d.line(P(250, 50, 272, 112), fill=LINIE, width=L)
        if not ohne_zipfel:
            d.polygon(P(250, 50, 300, 20, 214, 34), fill=(200, 35, 45), outline=LINIE)
            d.ellipse(P(286, 4, 326, 44), fill=(245, 245, 245), outline=LINIE, width=L)
        d.rounded_rectangle(P(98, 94, 282, 130), radius=16 * S, fill=(245, 245, 245), outline=LINIE, width=L)
    elif look == 'winter':
        d.chord(P(104, 30, 276, 190), 180, 360, fill=(200, 45, 50), outline=LINIE, width=L)
        d.rounded_rectangle(P(100, 96, 280, 128), radius=14 * S, fill=(240, 240, 240), outline=LINIE, width=L)
        for x in range(120, 270, 22): d.line(P(x, 40 + abs(x - 190) // 3, x, 96), fill=(170, 30, 40), width=4 * S)
        if not ohne_zipfel: d.ellipse(P(166, 0, 214, 48), fill=(240, 240, 240), outline=LINIE, width=L)
    elif look == 'kuehl':
        d.chord(P(108, 40, 272, 200), 180, 360, fill=(40, 110, 70), outline=LINIE, width=L)
        d.rounded_rectangle(P(106, 104, 274, 130), radius=10 * S, fill=(30, 90, 55), outline=LINIE, width=L)
        for x in range(128, 262, 18): d.line(P(x, 108, x, 126), fill=(50, 130, 85), width=3 * S)
    elif look == 'regen' and prop != 'schirm':
        d.ellipse(P(80, 92, 300, 140), fill=(250, 200, 30), outline=LINIE, width=L)
        d.chord(P(122, 34, 258, 170), 180, 360, fill=(250, 200, 30), outline=LINIE, width=L)
        d.line(P(124, 104, 256, 104), fill=(210, 160, 20), width=6 * S)
    elif look == 'sonne':
        d.chord(P(112, 40, 268, 180), 180, 360, fill=(30, 130, 120), outline=LINIE, width=L)
        d.pieslice(P(200, 88, 320, 128), 180, 360, fill=(25, 105, 95), outline=LINIE, width=L)
        d.text(P(190, 78), 'ODW', font=ImageFont.truetype(B, 18 * S), fill=(255, 255, 255), anchor='mm')
        for ex in (158, 222):
            d.rounded_rectangle(P(ex - 24, 136, ex + 24, 170), radius=12 * S, fill=(30, 40, 60), outline=LINIE, width=4 * S)
            d.line(P(ex - 14, 142, ex - 4, 142), fill=(120, 150, 200), width=3 * S)
        d.line(P(182, 148, 198, 148), fill=LINIE, width=5 * S)
    if look == 'sturm':
        for k in range(6): d.line(P(120 + k * 26, 70, 150 + k * 26, 36 + (k % 2) * 10), fill=HAAR, width=9 * S)
    return im.resize((w // S, h // S), Image.LANCZOS)


def max_schal(look, teil='knoten'):
    """Schal: 'knoten' (um den Hals) oder 'ende' (hängendes Ende, schwingt nach)."""
    S = 2
    im = Image.new('RGBA', (380 * S, 760 * S), (0, 0, 0, 0)); d = ImageDraw.Draw(im); L = 5 * S
    def P(*xy): return [v * S for v in xy]
    weih = WEIHNACHT[0] and look != 'sturm'
    if not weih and look != 'winter': return None
    rot = (200, 35, 45) if weih else (200, 45, 50)
    if teil == 'knoten':
        d.rounded_rectangle(P(140, 250, 240, 296), radius=20 * S, fill=rot, outline=LINIE, width=L)
        if weih:
            for x in (160, 190, 220): d.line(P(x, 254, x, 292), fill=(30, 120, 60), width=8 * S)
    else:
        d.rounded_rectangle(P(150, 280, 186, 400), radius=10 * S, fill=rot, outline=LINIE, width=L)
        if weih:
            for y in (310, 340, 370): d.line(P(152, y, 184, y), fill=(30, 120, 60), width=8 * S)
            for x in (156, 168, 180): d.line(P(x, 400, x, 414), fill=(245, 245, 245), width=4 * S)
        else:
            for y in (330, 360): d.line(P(150, y, 186, y), fill=(240, 240, 240), width=6 * S)
    return im.resize((380, 760), Image.LANCZOS)


def max_prop(prop):
    S = 2
    if prop not in ('schippe', 'schirm'): return None
    im = Image.new('RGBA', (380 * S, 760 * S), (0, 0, 0, 0)); d = ImageDraw.Draw(im); L = 5 * S
    def P(*xy): return [v * S for v in xy]
    (schippe if prop == 'schippe' else schirm)(d, P, L)
    return im.resize((380, 760), Image.LANCZOS)


class Feder:
    """Gedämpfte Feder: folgt einem Ziel weich, schießt leicht über (Zeichentrick-Bewegung)."""
    def __init__(self, wert, k=0.14, daempf=0.72):
        self.x = list(wert) if isinstance(wert, (list, tuple)) else [wert]
        self.v = [0.0] * len(self.x); self.k, self.dm = k, daempf
    def zu(self, ziel):
        z = list(ziel) if isinstance(ziel, (list, tuple)) else [ziel]
        for j in range(len(self.x)):
            self.v[j] = (self.v[j] + (z[j] - self.x[j]) * self.k) * self.dm
            self.x[j] += self.v[j]
        return tuple(self.x) if len(self.x) > 1 else self.x[0]


def _dreh(px, py, cx, cy, grad):
    """Punkt um (cx, cy) drehen – wie PIL rotate (positiv = gegen den Uhrzeigersinn)."""
    a = math.radians(grad); dx, dy = px - cx, py - cy
    return cx + dx * math.cos(a) + dy * math.sin(a), cy - dx * math.sin(a) + dy * math.cos(a)


# --- Weihnachtspullis für Max im Studio (23.11.–28.12.), täglich wechselnd -----------------
PULLI = [None]          # Name des Pullis heute im Studio (None = kein Pulli)
MUETZE_STUDIO = [False] # Weihnachtsmütze im Studio (nur Nikolaus 6.12. und Heiligabend 24.12.)
PULLI_NAMEN = ['rentier', 'baum', 'rot', 'lichter', 'schneemann', 'lebkuchen', 'pinguin']
_PX0, _PX1, _PY0, _PY1 = 77, 303, 291, 552   # Oberkörper im Grundbild 380 x 760
_PULLI_CACHE = {}


def _flocken(d, r, n, c=(255, 255, 255)):
    for _ in range(n):
        x = r.uniform(_PX0 - 40, _PX1 + 40); y = r.uniform(_PY0, _PY1); s = r.uniform(3, 6)
        for k in range(3):
            an = k * math.pi / 3; d.line([(x - s * math.cos(an), y - s * math.sin(an)), (x + s * math.cos(an), y + s * math.sin(an))], fill=c, width=2)


def _band(d, y, c1, c2):   # Norweger-Strickband
    d.rectangle([0, y, 380, y + 14], fill=c1)
    for x in range(0, 380, 12): d.polygon([(x, y + 7), (x + 6, y + 1), (x + 12, y + 7), (x + 6, y + 13)], fill=c2)


def pulli_muster(name):
    if name in _PULLI_CACHE: return _PULLI_CACHE[name]
    cx, cy = (_PX0 + _PX1) // 2, int(_PY0 + (_PY1 - _PY0) * 0.42)
    grund = {'rentier': (30, 32, 38), 'baum': (28, 36, 80), 'rot': (205, 35, 40), 'lichter': (22, 22, 26),
             'schneemann': (25, 110, 60), 'lebkuchen': (120, 30, 40), 'pinguin': (70, 140, 200)}[name]
    p = Image.new('RGBA', (380, 760), grund + (255,)); d = ImageDraw.Draw(p); r = random.Random(name)
    W_ = (250, 250, 250)
    if name == 'rentier':
        _flocken(d, r, 40); br = (176, 110, 60)
        for s in (-1, 1):
            bx = cx + s * 30
            d.line([(bx, cy - 25), (bx + s * 22, cy - 70)], fill=W_, width=8); d.line([(bx + s * 12, cy - 48), (bx + s * 36, cy - 55)], fill=W_, width=7)
            d.line([(bx + s * 18, cy - 60), (bx + s * 14, cy - 82)], fill=W_, width=6); d.ellipse([bx + s * 28 - 14, cy - 30, bx + s * 28 + 14, cy - 12], fill=br)
        d.ellipse([cx - 38, cy - 40, cx + 38, cy + 45], fill=br); d.ellipse([cx - 24, cy + 5, cx + 24, cy + 45], fill=(225, 170, 110))
        for s in (-1, 1): d.ellipse([cx + s * 15 - 10, cy - 22, cx + s * 15 + 10, cy + 2], fill='white'); d.ellipse([cx + s * 15 - 4, cy - 14, cx + s * 15 + 4, cy - 4], fill='black')
        d.ellipse([cx - 14, cy + 8, cx + 14, cy + 30], fill=(220, 30, 35)); d.arc([cx - 18, cy + 18, cx + 18, cy + 42], 20, 160, fill=(120, 30, 30), width=3)
        _band(d, _PY1 - 28, (240, 240, 240), grund)
    elif name == 'baum':
        _flocken(d, r, 25, (200, 215, 255)); _band(d, _PY0 + 30, (30, 120, 60), (230, 40, 50)); _band(d, _PY1 - 28, (30, 120, 60), (230, 40, 50))
        for k in range(4):
            w_ = 20 + k * 16; ty = cy - 50 + k * 24; d.polygon([(cx, ty - 20), (cx - w_, ty + 20), (cx + w_, ty + 20)], fill=(35, 140, 70))
        d.rectangle([cx - 7, cy + 50, cx + 7, cy + 64], fill=(110, 70, 40))
        d.polygon([(cx, cy - 82), (cx + 7, cy - 68), (cx - 7, cy - 68)], fill=(250, 210, 60)); d.polygon([(cx, cy - 62), (cx + 7, cy - 76), (cx - 7, cy - 76)], fill=(250, 210, 60))
        for _ in range(26):
            k = r.randint(0, 3); ty = cy - 45 + k * 24 + r.uniform(0, 16); wx = (20 + k * 16) * (ty - (cy - 70 + k * 24)) / 40
            x = cx + r.uniform(-wx, wx); d.ellipse([x - 3, ty - 3, x + 3, ty + 3], fill=r.choice([(255, 220, 80), (255, 80, 80), (90, 170, 255), W_]))
    elif name == 'rot':
        _flocken(d, r, 30)
        for s in (-1, 1):
            bx = cx + s * 32; by = cy - 20
            d.polygon([(bx - s * 22, by + 6), (bx + s * 14, by - 4), (bx + s * 20, by - 16), (bx + s * 26, by - 12), (bx + s * 18, by + 4), (bx + s * 10, by + 14), (bx - s * 18, by + 16)], fill=W_)
            d.line([(bx + s * 22, by - 14), (bx + s * 16, by - 30)], fill=W_, width=3); d.line([(bx + s * 26, by - 14), (bx + s * 30, by - 30)], fill=W_, width=3)
            d.line([(bx - s * 16, by + 14), (bx - s * 26, by + 30)], fill=W_, width=4); d.line([(bx + s * 6, by + 14), (bx + s * 14, by + 30)], fill=W_, width=4)
        d.ellipse([cx - 7, cy - 52, cx, cy - 45], fill=W_); d.ellipse([cx, cy - 52, cx + 7, cy - 45], fill=W_); d.polygon([(cx - 7, cy - 48), (cx + 7, cy - 48), (cx, cy - 40)], fill=W_)
        d.rectangle([0, cy + 30, 380, cy + 56], fill=(30, 130, 70))
        for x in range(0, 380, 22):
            d.line([(x, cy + 36), (x, cy + 50)], fill='white', width=3); d.arc([x, cy + 33, x + 8, cy + 41], 180, 360, fill=(230, 40, 50), width=3)
        _band(d, _PY1 - 28, W_, grund)
    elif name == 'lichter':
        for k in range(7):
            yy = _PY0 + 20 + k * 38; pts = [(x, yy + 8 * math.sin(x / 14 + k)) for x in range(0, 386, 6)]
            d.line(pts, fill=(240, 240, 240), width=3)
            for j, x in enumerate(range(6, 380, 18)):
                y_ = yy + 8 * math.sin(x / 14 + k) + 6; d.ellipse([x - 4, y_ - 2, x + 4, y_ + 8], fill=[(230, 50, 50), (60, 190, 90), (250, 210, 60), (90, 160, 255)][(j + k) % 4])
            if k % 2:
                sx = cx + r.choice([-40, 0, 40])
                d.polygon([(sx, yy - 14), (sx + 4, yy - 4), (sx + 13, yy - 4), (sx + 6, yy + 2), (sx + 9, yy + 11), (sx, yy + 5), (sx - 9, yy + 11), (sx - 6, yy + 2), (sx - 13, yy - 4), (sx - 4, yy - 4)], fill=(250, 210, 60))
        for _ in range(9):
            x = r.uniform(_PX0, _PX1); y = r.uniform(_PY0 + 20, _PY1 - 20); d.ellipse([x - 9, y - 9, x + 9, y + 9], fill=r.choice([(220, 40, 40), (40, 170, 70)]))
    elif name == 'schneemann':   # NEU: Schneemann mit Zylinder und Schal
        _flocken(d, r, 45); _band(d, _PY0 + 30, (200, 30, 40), W_); _band(d, _PY1 - 28, (200, 30, 40), W_)
        d.ellipse([cx - 34, cy + 2, cx + 34, cy + 66], fill=W_); d.ellipse([cx - 24, cy - 40, cx + 24, cy + 8], fill=W_)
        d.rectangle([cx - 18, cy - 70, cx + 18, cy - 42], fill=(25, 25, 30)); d.rectangle([cx - 26, cy - 46, cx + 26, cy - 40], fill=(25, 25, 30))
        d.rectangle([cx - 18, cy - 52, cx + 18, cy - 47], fill=(200, 30, 40))
        for s in (-1, 1): d.ellipse([cx + s * 9 - 3, cy - 26, cx + s * 9 + 3, cy - 20], fill=(25, 25, 30))
        d.polygon([(cx, cy - 16), (cx + 18, cy - 12), (cx, cy - 9)], fill=(240, 130, 30))
        d.rectangle([cx - 24, cy + 2, cx + 24, cy + 10], fill=(200, 30, 40)); d.rectangle([cx + 8, cy + 6, cx + 16, cy + 30], fill=(200, 30, 40))
        for k in range(3): d.ellipse([cx - 3, cy + 20 + k * 13, cx + 3, cy + 26 + k * 13], fill=(25, 25, 30))
        for s in (-1, 1): d.line([(cx + s * 30, cy + 22), (cx + s * 56, cy + 4)], fill=(110, 70, 40), width=4)
    elif name == 'lebkuchen':   # NEU: Lebkuchenmänner und Zuckerguss-Zacken
        _band(d, _PY0 + 30, W_, (200, 150, 90)); _band(d, _PY1 - 28, W_, (200, 150, 90)); _flocken(d, r, 20)
        for (gx, gy, g) in ((cx, cy + 5, 1.0), (cx - 62, cy + 20, 0.6), (cx + 62, cy + 20, 0.6)):
            c = (190, 120, 60)
            d.ellipse([gx - 14 * g, gy - 46 * g, gx + 14 * g, gy - 18 * g], fill=c); d.rounded_rectangle([gx - 16 * g, gy - 22 * g, gx + 16 * g, gy + 18 * g], radius=8 * g, fill=c)
            d.line([(gx - 14 * g, gy - 14 * g), (gx - 32 * g, gy - 2 * g)], fill=c, width=int(12 * g)); d.line([(gx + 14 * g, gy - 14 * g), (gx + 32 * g, gy - 2 * g)], fill=c, width=int(12 * g))
            d.line([(gx - 8 * g, gy + 14 * g), (gx - 14 * g, gy + 40 * g)], fill=c, width=int(12 * g)); d.line([(gx + 8 * g, gy + 14 * g), (gx + 14 * g, gy + 40 * g)], fill=c, width=int(12 * g))
            for s in (-1, 1): d.ellipse([gx + s * 5 * g - 2, gy - 36 * g - 2, gx + s * 5 * g + 2, gy - 36 * g + 2], fill=W_)
            d.arc([gx - 6 * g, gy - 32 * g, gx + 6 * g, gy - 24 * g], 20, 160, fill=W_, width=2)
            for k in range(3): d.ellipse([gx - 3, gy - 12 * g + k * 9 * g, gx + 3, gy - 6 * g + k * 9 * g], fill=(230, 40, 50) if k != 1 else (40, 170, 70))
    elif name == 'pinguin':   # NEU: Pinguin mit Weihnachtsmütze auf hellblauem Pulli mit Schnee
        _flocken(d, r, 50); _band(d, _PY1 - 28, W_, (40, 90, 160))
        d.polygon([(0, _PY1 - 40), (100, _PY1 - 60), (200, _PY1 - 46), (300, _PY1 - 64), (380, _PY1 - 44), (380, _PY1 - 28), (0, _PY1 - 28)], fill=W_)
        d.ellipse([cx - 30, cy - 34, cx + 30, cy + 54], fill=(30, 32, 40)); d.ellipse([cx - 20, cy - 14, cx + 20, cy + 50], fill=W_)
        for s in (-1, 1): d.ellipse([cx + s * 8 - 4, cy - 22, cx + s * 8 + 4, cy - 14], fill=W_); d.ellipse([cx + s * 8 - 2, cy - 20, cx + s * 8 + 2, cy - 16], fill='black')
        d.polygon([(cx - 6, cy - 10), (cx + 6, cy - 10), (cx, cy - 2)], fill=(245, 150, 30))
        d.polygon([(cx - 26, cy - 30), (cx + 26, cy - 30), (cx + 34, cy - 66)], fill=(215, 35, 40)); d.rectangle([cx - 28, cy - 34, cx + 28, cy - 26], fill=W_); d.ellipse([cx + 28, cy - 72, cx + 40, cy - 60], fill=W_)
        for s in (-1, 1): d.ellipse([cx + s * 14 - 10, cy + 48, cx + s * 14 + 10, cy + 56], fill=(245, 150, 30))
        d.polygon([(cx - 30, cy + 4), (cx - 46, cy + 30), (cx - 28, cy + 26)], fill=(30, 32, 40)); d.polygon([(cx + 30, cy + 4), (cx + 46, cy + 30), (cx + 28, cy + 26)], fill=(30, 32, 40))
    tex = Image.effect_noise((380, 760), 30).convert('L').point(lambda v: int(v * 0.07))   # leichte Strick-Struktur
    p = Image.composite(Image.new('RGBA', p.size, (0, 0, 0, 255)), p, tex)
    _PULLI_CACHE[name] = p
    return p


def pulli_anziehen(im, name):
    """Jacke (Türkis, Innenfutter, Reißverschluss, Namensschild) im Oberkörper durch das Pulli-Muster ersetzen; Umrisse bleiben."""
    a = np.array(im)
    r_, g_, b_ = a[:, :, 0].astype(int), a[:, :, 1].astype(int), a[:, :, 2].astype(int)
    al = a[:, :, 3] > 200
    band = np.zeros(al.shape, bool); band[_PY0 - 40:_PY1 + 30, :] = True
    tuerkis = (g_ - r_ > 35) & (b_ - r_ > 25)                                  # Jacke + Reißverschluss/Nähte
    futter = (abs(r_ - 58) <= 6) & (abs(g_ - 68) <= 6) & (abs(b_ - 83) <= 6)   # dunkles Innenteil
    schild = (r_ > 225) & (g_ > 225) & (b_ > 225); schild[:_PY0 + 30, :] = False   # Namensschild (Hemdkragen oben bleibt)
    m_ = (tuerkis | futter | schild) & al & band
    M = Image.fromarray((m_ * 255).astype('uint8'))
    M = M.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.MinFilter(7))   # dünne Innenlinien (Reißverschluss, Taschen, Schild) mit schließen
    inner = Image.fromarray((al * 255).astype('uint8')).filter(ImageFilter.MinFilter(9))   # Außenumriss bleibt erhalten
    M = Image.fromarray(np.minimum(np.array(M), np.array(inner)))
    out = im.copy(); out.paste(pulli_muster(name), (0, 0), M)
    return out


def pulli_zeit(heute):
    return (heute.month == 11 and heute.day >= 23) or (heute.month == 12 and heute.day <= 27)   # einheitlich bis 27.12. (17.11.2026, vorher 26.12.)


class MaxFigur:
    """Setzt Max Bild für Bild aus den Ebenen zusammen (mit Zwischenspeicher)."""
    def __init__(self, look='normal', prop=None, studio=False, gr=1.0):
        self.look, self.prop, self.studio, self.gr = look, prop, studio, gr
        self.K, self.KO, self.SR, self.PR = {}, {}, {}, {}
        self.weih = (MUETZE_STUDIO[0] if studio else WEIHNACHT[0])   # im Studio: Mütze nur an Nikolaus/Heiligabend
        _alt = WEIHNACHT[0]; WEIHNACHT[0] = self.weih
        self.w, self.h = int(380 * gr), int(760 * gr)
        def sk(im): return None if im is None else im.resize((self.w, self.h), Image.LANCZOS)
        self.beine = [(sk(b), (p[0] * gr, p[1] * gr)) for b, p in max_beine()]
        self.beine_fest = Image.new('RGBA', (self.w, self.h), (0, 0, 0, 0))
        for b, _ in self.beine: self.beine_fest.alpha_composite(b)
        self.knoten, self.ende, self.req = sk(max_schal(look, 'knoten')), sk(max_schal(look, 'ende')), sk(max_prop(prop))
        self.zipfel = 'weih' if WEIHNACHT[0] and look != 'sturm' else 'bommel' if look == 'winter' else None
        self.zf = None   # Feder für Bommel/Mützenzipfel
        if studio and PULLI[0]: self.knoten, self.ende = None, None   # zum Weihnachtspulli kein Schal
        WEIHNACHT[0] = _alt

    def oberkoerper(self, pr, pl):
        q = (tuple(int(round(v / 3.0)) * 3 for v in pr), tuple(int(round(v / 3.0)) * 3 for v in pl))
        if q not in self.K:
            ok_ = max_oberkoerper(q[0], q[1], self.look, self.studio, self.prop)
            if self.studio and PULLI[0]: ok_ = pulli_anziehen(ok_.convert('RGBA'), PULLI[0])   # Weihnachtspulli im Studio
            self.K[q] = ok_.resize((self.w, self.h), Image.LANCZOS)
        return self.K[q]

    def kopf(self, vis, auf, auge, blick, braue, ausdruck):
        k = (vis, auf if vis not in ('ruhe', 'MBP', 'U', 'FV') else 0, auge, round(blick * 2) / 2, braue, ausdruck)
        if k not in self.KO:
            _alt = WEIHNACHT[0]; WEIHNACHT[0] = self.weih
            im = max_kopf(vis, max(1, k[1]), auge, k[3], braue, ausdruck, self.look, self.prop, ohne_zipfel=self.zipfel is not None)
            WEIHNACHT[0] = _alt
            self.KO[k] = im.resize((self.w, int(KOPF_H * self.gr)), Image.LANCZOS)
        return self.KO[k]

    def bild(self, pose=POSEN['haengt'], pose_l=POSEN_L['haengt'], vis='ruhe', auf=2, auge=0, blick=0, braue=0, ausdruck='neutral',
             winkel=0.0, nick=0.0, atem=0.0, koerper=0.0, schal=0.0, schirm=0.0, lauf=None, mund=None):
        """winkel: Kopfneigung (Grad), nick: Kopf runter (Grundpixel), atem 0..1, koerper: Neigung des Oberkörpers (Grad),
        schal: Auslenkung des Schalendes (Grad), schirm: Schirm wackelt (Grad), lauf: Phase der Laufbewegung oder None."""
        if mund is not None:   # alte Aufrufe: mund 0..3 / 'o' / 'm'
            vis, auf = {0: ('ruhe', 1), 1: ('etc', 1), 2: ('E', 2), 3: ('A', 3), 'o': ('O', 2), 'm': ('MBP', 1)}.get(mund, ('ruhe', 1))
        g = self.gr
        out = Image.new('RGBA', (self.w, self.h), (0, 0, 0, 0))
        if lauf is None:
            out.alpha_composite(self.beine_fest)
        else:
            for j, (b, (px, py)) in enumerate(self.beine):
                a = 16 * math.sin(lauf + j * math.pi)
                out.alpha_composite(b.rotate(a, resample=Image.BICUBIC, center=(px, py)))
        ob = self.oberkoerper(pose, pose_l).copy()
        ko = self.kopf(vis, auf, auge, blick, braue, ausdruck)
        px, py = KOPF_DREH[0] * g, KOPF_DREH[1] * g
        wq = round(winkel * 4) / 4
        if wq: ko = ko.rotate(wq, resample=Image.BICUBIC, center=(px, py))
        ky = (nick + KOPF_Y) * g
        ob.alpha_composite(ko, (0, int(round(ky))))
        if self.knoten is not None:
            ob.alpha_composite(self.knoten)
            sq = round(schal * 2) / 2
            if sq not in self.SR: self.SR[sq] = self.ende.rotate(sq, resample=Image.BICUBIC, center=(SCHAL_DREH[0] * g, SCHAL_DREH[1] * g)) if sq else self.ende
            ob.alpha_composite(self.SR[sq])
        if self.zipfel:   # Bommel bzw. Mützenzipfel schwingen nach
            d = ImageDraw.Draw(ob); lw = max(2, int(5 * g))
            def kp(x, y):
                xx, yy = _dreh(x * g, y * g, px, py, wq); return xx, yy + ky
            if self.zipfel == 'bommel':
                ax, ay = kp(190, 24)
                if self.zf is None or abs(self.zf.x[0] - ax) > 60 * g: self.zf = Feder((ax, ay), 0.22, 0.78)
                bx, by = self.zf.zu((ax, ay)); r = 24 * g
                d.ellipse([bx - r, by - r, bx + r, by + r], fill=(240, 240, 240), outline=LINIE, width=lw)
            else:
                ax, ay = kp(306, 24)
                if self.zf is None or abs(self.zf.x[0] - ax) > 60 * g: self.zf = Feder((ax, ay), 0.16, 0.80)
                bx, by = self.zf.zu((ax, ay))
                p1, p2 = kp(250, 50), kp(214, 34)
                d.polygon([p1, (bx - 6 * g, by - 4 * g), p2], fill=(200, 35, 45), outline=LINIE)
                d.line([p2, (bx - 6 * g, by - 4 * g), p1], fill=LINIE, width=lw)
                r = 20 * g
                d.ellipse([bx - r, by - r, bx + r, by + r], fill=(245, 245, 245), outline=LINIE, width=lw)
        if self.req is not None:
            sq = round(schirm * 2) / 2 if self.prop == 'schirm' else 0
            if sq not in self.PR: self.PR[sq] = self.req.rotate(sq, resample=Image.BICUBIC, center=(118 * g, 530 * g)) if sq else self.req
            ob.alpha_composite(self.PR[sq])
        kq = round(koerper * 4) / 4
        if kq: ob = ob.rotate(kq, resample=Image.BICUBIC, center=(HUEFTE[0] * g, HUEFTE[1] * g))
        out.alpha_composite(ob, (0, -int(round(atem * 3 * g))))
        return out


def moderator(mund, blinzeln, zeigen, wink=0, look='normal', prop=None, studio=False):
    """Einzelbild von Max (für Themenvideos): zeigen 0 hängt, 1 zeigt, 2 Daumen, 3 winkt, 4 offene Hand, 5 Zeigefinger."""
    pose = list(POSEN[POSE_NR.get(zeigen, 'haengt')])
    if zeigen == 3: pose[2] += wink
    return MaxFigur(look, prop, studio, 1.0).bild(tuple(pose), mund=mund, auge=2 if blinzeln else 0)


# --- Lippensynchronität: deutsche Schreibung -> Mundbilder (Viseme) ---
_LAUT_REGELN = [('tsch', ['U']), ('sch', ['U']), ('chs', ['etc']), ('ch', ['etc']), ('ck', ['etc']), ('ph', ['FV']), ('pf', ['FV']),
                ('qu', ['etc', 'FV']), ('ei', ['A', 'I']), ('ai', ['A', 'I']), ('ay', ['A', 'I']), ('au', ['A', 'U']), ('eu', ['O', 'I']),
                ('äu', ['O', 'I']), ('ie', ['I']), ('aa', ['A']), ('ah', ['A']), ('ee', ['E']), ('eh', ['E']), ('oo', ['O']), ('oh', ['O']),
                ('uh', ['U']), ('äh', ['E']), ('öh', ['O']), ('üh', ['U']), ('th', ['etc'])]
_LAUT_EINZEL = {'a': 'A', 'ä': 'E', 'e': 'E', 'i': 'I', 'y': 'I', 'o': 'O', 'ö': 'O', 'u': 'U', 'ü': 'U',
                'b': 'MBP', 'm': 'MBP', 'p': 'MBP', 'f': 'FV', 'v': 'FV', 'w': 'FV', 'l': 'L'}


def laute(wort):
    """Wort -> Folge von Mundbildern (grobe deutsche Ausspracheregeln)."""
    w = ''.join(c for c in wort.lower() if c.isalnum())
    if not w: return []
    if w.isdigit(): return ['etc', 'A', 'etc', 'E'][:max(2, min(4, len(w) + 1))]
    out, i = [], 0
    while i < len(w):
        if w.endswith('er') and i == len(w) - 2 and len(w) > 3: out.append('A'); break   # vokalisches r: „Wetter“
        for mu, v in _LAUT_REGELN:
            if w.startswith(mu, i): out += v; i += len(mu); break
        else:
            c = w[i]; i += 1
            if c == 'h': continue
            out.append(_LAUT_EINZEL.get(c, 'etc'))
    z = []
    for v in out:
        if not z or z[-1] != v: z.append(v)
    return z


def _gewicht(v): return 2.0 if v in ('A', 'E', 'I', 'O', 'U') else 1.3 if v == 'MBP' else 1.0


class MaxAnimation:
    """Bewegungsablauf: Lippensynchronität, Mimik, Blinzeln, Blick, Brauen, Kopf, Oberkörper, beide Arme mit Federbewegung,
    Gesten, Atmung, nachschwingender Schal, wackelnder Schirm und Hereinlaufen am Anfang."""
    def __init__(self, lv, rund=None, seed=1, segmente=None):
        self.lv = lv; n = len(lv)
        self.r = random.Random(seed)
        self.blink = np.zeros(n, dtype=int); i = int(self.r.uniform(1, 3) * FPS)
        while i < n:
            folge = [1, 2, 1]
            if self.r.random() < 0.18: folge += [0, 0, 1, 2, 1]
            for k, v in enumerate(folge):
                if i + k < n: self.blink[i + k] = v
            i += len(folge) + int(self.r.uniform(2.0, 6.0) * FPS)
        sm = np.convolve(lv, np.ones(3) / 3, mode='same')
        self.betont = np.zeros(n, dtype=bool); sperre = 0
        for i in range(4, n):
            if sm[i] > 0.9 and sm[i] - sm[i - 4] > 0.45 and i > sperre:
                self.betont[i] = True; sperre = i + int(0.7 * FPS)
        self.spricht = lv >= 0.15
        self.vis = self._viseme(segmente or [], rund)
        self.arm_r = Feder(POSEN['haengt'], 0.14, 0.72); self.arm_l = Feder(POSEN_L['haengt'], 0.14, 0.72)
        self.blick = 0.0; self.braue = 0.0; self.nick = 0.0; self.nv = 0.0
        self.koerper = Feder(0.0, 0.08, 0.82); self.schal = Feder(0.0, 0.10, 0.86); self.schal_v = 0.0
        self.atem = 0.0; self.geste_bis = -1; self.geste_art = 'r'; self.naechste_geste = int(self.r.uniform(3, 6) * FPS)
        self.blick_bis = -1; self.blick_ziel = 0.0; self.ruhe = 0; self.letzte_koerper = 0.0
        self.ph = [self.r.uniform(0, 6.3) for _ in range(5)]

    def _viseme(self, segmente, rund):
        n = len(self.lv); vis = ['ruhe'] * n
        for s in segmente:
            t0 = s.get('t0'); woerter = s.get('woerter')
            if t0 is None: continue
            if woerter:
                for a, b, w in woerter:
                    seq = laute(w)
                    if not seq: continue
                    f0, f1 = int((t0 + a) * FPS), max(int((t0 + a) * FPS) + 1, int((t0 + b) * FPS))
                    ges = sum(_gewicht(v) for v in seq); pos = f0
                    for v in seq:
                        l = (f1 - f0) * _gewicht(v) / ges
                        for f in range(int(round(pos)), int(round(pos + l))):
                            if 0 <= f < n: vis[f] = v
                        pos += l
            else:   # ohne Wortzeiten: Laute gleichmäßig auf die gesprochenen Bilder des Abschnitts verteilen
                fr = [f for f in range(int(t0 * FPS), min(n, int((t0 + s.get('dauer', 0) - 0.6) * FPS))) if self.lv[f] >= 0.15]
                seq = [v for w in sprechtext(s.get('text', '')).split() for v in laute(w)]
                if not fr or not seq: continue
                gw = [_gewicht(v) for v in seq]; ges = sum(gw); acc = 0
                for v, g_ in zip(seq, gw):
                    a_, acc = acc, acc + g_
                    for f in fr[int(len(fr) * a_ / ges):int(len(fr) * acc / ges)]: vis[f] = v
        if not segmente and rund is not None:   # ganz ohne Text: alte Methode über den Klang
            for f in range(n):
                if self.lv[f] >= 0.15: vis[f] = 'O' if f < len(rund) and rund[f] else 'A' if self.lv[f] >= 0.8 else 'E' if self.lv[f] >= 0.45 else 'etc'
        return vis

    def mund(self, i):
        lv = self.lv; v = lv[i] if i < len(lv) else 0
        vis = self.vis[i] if i < len(self.vis) else 'ruhe'
        if v < 0.12:
            vor = any(lv[j] >= 0.3 for j in range(max(0, i - 3), i))
            nach = any(lv[j] >= 0.3 for j in range(i + 1, min(len(lv), i + 4)))
            return ('MBP' if vor and nach else 'ruhe'), 1
        if vis == 'ruhe': vis = 'etc'
        return vis, 1 if v < 0.5 else 2 if v < 0.9 else 3

    @staticmethod
    def ausdruck_fuer(s, lt, special=False):
        txt = s.get('text', '')
        if s.get('art') == 'special' or (special and s.get('art') in ('tag', 'intro')): return 'besorgt'
        if any(w in txt for w in ('Rekord', 'noch nie', 'Wahnsinn', 'unglaublich')) and lt < 2.5: return 'staunen'
        if s.get('art') in ('tipp', 'intro', 'outro', 'cta', 'frage', 'partner'): return 'freude'
        if lt < 1.6 and txt.split('.')[0].rstrip().endswith('?'): return 'nachdenklich'
        tg = s.get('tag') or {}
        if tg:
            w = wort(tg.get('code', 3))
            if w in ('Gewitter',) or tg.get('boe', 0) >= 60: return 'besorgt'
            if tg.get('code') in (0, 1) or (tg.get('tmax', 0) >= 20 and tg.get('rp', 100) < 30): return 'freude'
        return 'neutral'

    def schritt(self, i, t, s, lt, zeigt_alt, ernst=False, studio=False, prop=None, erster=False, special=False):
        n = len(self.lv); v = self.lv[i] if i < n else 0
        spricht = bool(self.spricht[i]) if i < n else False
        # --- Arme: Grundgeste aus dem Ablauf, beim Reden Erklär-Gesten (rechts, links oder beide)
        ziel = zeigt_alt
        if ernst and ziel == 0 and 0.8 < lt < 2.3 and s.get('art') in ('special', 'intro'): ziel = 5   # Zeigefinger: aufgepasst
        if ziel == 0 and spricht and i >= self.naechste_geste and 1.0 < lt < s['dauer'] - 1.5:
            self.geste_bis = i + int(self.r.uniform(1.0, 1.8) * FPS)
            self.naechste_geste = i + int(self.r.uniform(3.5, 6.5) * FPS)
            self.geste_art = self.r.choice(('r', 'r', 'l', 'beide')) if prop is None else 'r'
        links = 'haengt'
        if ziel == 0 and i < self.geste_bis:
            if self.geste_art in ('r', 'beide'): ziel = 4
            if self.geste_art in ('l', 'beide'): links = 'offen'
        zp = list(POSEN[POSE_NR[ziel]])
        if ziel == 3: zp[2] += 11 + 11 * math.sin(t * 2 * math.pi * 2.4)
        if ziel == 4: zp[3] += 6 * math.sin(t * 5.5); zp[2] += 3 * math.sin(t * 3.1)
        zl = list(POSEN_L[links])
        if links == 'offen': zl[3] += 6 * math.sin(t * 5.1 + 1); zl[2] -= 3 * math.sin(t * 2.9)
        self.arm_r.k = 0.30 if ziel == 3 else 0.14
        pose = self.arm_r.zu(zp); pose_l = self.arm_l.zu(zl)
        # --- Blick
        if zeigt_alt == 1: self.blick_ziel, self.blick_bis = 1.0, i + int(0.4 * FPS)
        elif i > self.blick_bis:
            self.blick_ziel = 0.0
            if self.r.random() < 0.004: self.blick_ziel, self.blick_bis = self.r.choice((-0.5, 0.5)), i + int(0.6 * FPS)
        self.blick += (self.blick_ziel - self.blick) * 0.35
        # --- Mimik und Brauen
        ausdruck = self.ausdruck_fuer(s, lt, special)
        if i < n and self.betont[i]: self.braue = 2.0
        txt = s.get('text', '').rstrip()
        if txt.endswith('?') and lt > s['dauer'] - 1.6: self.braue = max(self.braue, 1.5)
        self.braue *= 0.88
        braue = 2 if self.braue > 1.3 else 1 if self.braue > 0.5 else (-1 if ernst and ausdruck != 'besorgt' else 0)
        # --- Kopf
        if i < n and self.betont[i]: self.nv += 2.6
        self.nv += -self.nick * 0.35; self.nv *= 0.70; self.nick += self.nv
        sp = min(1.0, v)
        winkel = (1.2 * math.sin(t * 0.6 + self.ph[0]) + 1.6 * sp * math.sin(t * 2.1 + self.ph[1])
                  + 0.8 * math.sin(t * 1.3 + self.ph[2]) - 2.5 * self.blick * (zeigt_alt == 1))
        if lt < 0.6: winkel += 1.5 * math.sin(lt / 0.6 * math.pi)
        if ausdruck == 'nachdenklich': winkel += 3
        # --- Oberkörper: Gewicht verlagern, zur Geste hin neigen
        kz = 0.9 * math.sin(t * 0.45 + self.ph[3]) + 0.5 * math.sin(t * 1.1 + self.ph[4]) * sp
        if ziel in (1, 3, 4, 5): kz -= 1.2
        if links == 'offen': kz += 1.0
        if i < n and self.betont[i]: self.koerper.v[0] += 0.6
        koerper = self.koerper.zu(kz)
        # --- Atmung (in Pausen deutlicher), Schulterzucken bei Betonung
        self.ruhe = self.ruhe + 1 if not spricht else 0
        tief = 1.0 if self.ruhe > FPS * 0.35 else 0.35
        self.atem += (tief * (0.5 + 0.5 * math.sin(t * 2 * math.pi / 3.6)) - self.atem) * 0.15
        # --- Schalende schwingt der Körperbewegung hinterher
        dk = koerper - self.letzte_koerper; self.letzte_koerper = koerper
        self.schal.v[0] -= dk * 2.5
        schal = self.schal.zu(-koerper * 0.6)
        # --- Schirm wackelt im Wind
        schirm = 2.0 * math.sin(t * 1.7) + 1.0 * math.sin(t * 4.3) if prop == 'schirm' else 0.0
        # --- Hereinlaufen am Anfang (nur draußen, erstes Intro)
        lauf, xoff = None, 0
        if erster and not studio and lt < 1.1:
            q = min(1.0, lt / 1.1); e = 1 - (1 - q) ** 3
            xoff = -380 * (1 - e)
            if q < 0.95: lauf = lt * 2 * math.pi * 2.2
        auge = int(self.blink[i]) if i < n else 0
        vis, auf = self.mund(i)
        return dict(pose=pose, pose_l=pose_l, vis=vis, auf=auf, auge=auge, blick=self.blick, braue=braue, ausdruck=ausdruck,
                    winkel=winkel, nick=self.nick, atem=self.atem, koerper=koerper, schal=schal, schirm=schirm, lauf=lauf), xoff


def rundheit(wav, n_frames):
    """Je Bild: True, wenn der Klang dunkel/rund ist (O/U) – Anteil tiefer Frequenzen hoch (Rückfall ohne Text)."""
    raw = subprocess.check_output(['ffmpeg', '-loglevel', 'error', '-i', wav, '-f', 's16le', '-ac', '1', '-ar', '16000', '-'])
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    per = 16000 // FPS
    fr = np.fft.rfftfreq(per, 1 / 16000)
    tief, hoch = (fr >= 150) & (fr < 700), (fr >= 700) & (fr < 3500)
    q = []
    for i in range(n_frames):
        c = a[i * per:(i + 1) * per]
        if len(c) < per: q.append(0.0); continue
        sp = np.abs(np.fft.rfft(c * np.hanning(per)))
        q.append(float(sp[tief].sum() / (sp[hoch].sum() + 1e-6)))
    q = np.array(q)
    stimme = q[q > 0]
    if len(stimme) < 10: return np.zeros(n_frames, dtype=bool)
    return q > np.percentile(stimme, 80)


def baum(sway):
    """Großer Laubbaum im Vordergrund – Krone neigt sich im Sturm (sway in Grad)."""
    im = Image.new('RGBA', (360, 620), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.polygon([(165, 620), (195, 620), (190, 300), (172, 300)], fill=(85, 60, 40), outline=LINIE)
    for (x, y, r_, c) in ((180, 170, 120, (55, 110, 60)), (110, 220, 85, (45, 95, 50)), (250, 215, 90, (60, 120, 65)),
                          (180, 90, 85, (70, 130, 70)), (130, 130, 70, (50, 105, 55)), (235, 135, 70, (65, 125, 65))):
        d.ellipse([x - r_, y - r_, x + r_, y + r_], fill=c, outline=(30, 60, 35), width=3)
    return im.rotate(sway, resample=Image.BICUBIC, center=(180, 610))


def kappe():
    im = Image.new('RGBA', (130, 80), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.chord([10, 5, 100, 95], 180, 360, fill=(30, 130, 120), outline=LINIE, width=4)
    d.pieslice([60, 30, 128, 60], 180, 360, fill=(25, 105, 95), outline=LINIE, width=4)
    return im


# --- Tafeln ---
def schatten_text(d, xy, t, f, fill=(255, 255, 255), anchor='la'):
    d.text((xy[0] + 2, xy[1] + 3), t, font=f, fill=(0, 0, 0, 150), anchor=anchor)
    d.text(xy, t, font=f, fill=fill, anchor=anchor)


# --- Reliefkarte des Odenwaldkreises (Bildschirm im Studio) ---
ORTE_KARTE = [('Breuberg', 49.818, 9.040, 'r'), ('Höchst', 49.799, 8.994, 'l'), ('Bad König', 49.743, 9.006, 'r'),
              ('Mossautal', 49.667, 8.937, 'l'), ('Michelstadt', 49.678, 9.004, 'r'), ('Oberzent', 49.567, 8.976, 'r')]
RELIEF = os.path.join(ROOT, 'data', 'odenwald-relief.png')
GRENZE = os.path.join(ROOT, 'data', 'odenwald-grenze.json')


def relief_ausschnitt(breite, hoehe, blau=False):
    """Reliefkarte auf die echte Kreisgrenze zugeschnitten (kein Rechteck) – gibt Bild und Grenzlinie zurück."""
    G = json.load(open(os.path.join(ROOT, 'data', 'odenwald-relief.json'), encoding='utf-8'))
    (lo0, lo1), (la0, la1) = G['lo'], G['la']
    pts = json.load(open(GRENZE, encoding='utf-8'))['punkte']
    xy = [((lo - lo0) / (lo1 - lo0) * breite, (la1 - la) / (la1 - la0) * hoehe) for lo, la in pts]
    rel = Image.open(RELIEF).convert('RGB').resize((breite, hoehe), Image.LANCZOS)
    if blau:
        rel = Image.alpha_composite(rel.convert('RGBA'), Image.new('RGBA', rel.size, (40, 60, 120, 90))).convert('RGB')
    maske = Image.new('L', (breite, hoehe), 0)
    ImageDraw.Draw(maske).polygon(xy, fill=255)
    aus = rel.convert('RGBA'); aus.putalpha(maske)
    return aus, xy


def kreiskarte(orte, tag, nacht=False, bis=None):
    """Karte des Odenwaldkreises mit den Werten je Ort. nacht=True: Tiefstwerte, Frost blau hervorgehoben.
    bis = wie viele Orte schon eingeblendet sind (für das Nacheinander-Erscheinen)."""
    KW, KH = 332, 537
    kopf = 74
    w, h = 452, kopf + KH + 36
    KX = (w - KW) // 2
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    farbe = (35, 70, 140) if nacht else (25, 85, 160)
    dr.rounded_rectangle([0, 0, w, h], radius=28, fill=(255, 255, 255, 238))
    dr.rounded_rectangle([0, 0, w, kopf], radius=28, fill=farbe + (255,)); dr.rectangle([0, 46, w, kopf], fill=farbe + (255,))
    dr.text((w / 2, 37), 'HEUTE NACHT' if nacht else 'MORGEN IM KREIS', font=F(34), fill=(255, 255, 255), anchor='mm')
    try:
        rel, rand = relief_ausschnitt(KW, KH, blau=nacht)
        im.alpha_composite(rel, (KX, kopf + 6))
        dr.line([(KX + x, kopf + 6 + y) for x, y in rand] + [(KX + rand[0][0], kopf + 6 + rand[0][1])],
                fill=(70, 85, 105, 255), width=3, joint='curve')
    except Exception as e:
        print('Reliefkarte nicht gezeichnet:', e)
    G = json.load(open(os.path.join(ROOT, 'data', 'odenwald-relief.json'), encoding='utf-8'))
    (lo0, lo1), (la0, la1) = G['lo'], G['la']
    f, fk = F(27), F(20, False)
    for n, (name, la, lo, seite) in enumerate(ORTE_KARTE):
        if bis is not None and n >= bis: continue
        d = (orte.get(name) or [None])[tag] if orte.get(name) and tag < len(orte[name]) else None
        if not d: continue
        x = KX + (lo - lo0) / (lo1 - lo0) * KW
        y = kopf + 6 + (la1 - la) / (la1 - la0) * KH
        wert = d.get('tmin_kalt', d['tmin']) if nacht else d['tmax']
        frost = nacht and wert <= 0
        bg = (40, 90, 190) if frost else (25, 45, 85) if nacht else (210, 85, 35)
        txt = '%d°' % wert
        bw_ = max(dr.textlength(name, font=fk), dr.textlength(txt, font=f)) + 24
        bx = x + 14 if seite == 'r' else x - 14 - bw_
        bx = max(3, min(bx, w - bw_ - 3))
        by = max(kopf + 4, min(y - 28, h - 92))
        dr.rounded_rectangle([bx, by, bx + bw_, by + 58], radius=13, fill=bg + (245,))
        dr.text((bx + bw_ / 2, by + 16), name, font=fk, fill=(235, 240, 250), anchor='mm')
        dr.text((bx + bw_ / 2, by + 40), txt, font=f, fill=(255, 255, 255), anchor='mm')
        dr.ellipse([x - 7, y - 7, x + 7, y + 7], fill=(255, 255, 255), outline=(30, 40, 60), width=3)
        if frost: dr.text((bx + bw_ - 7, by + 5), '*', font=F(28), fill=(190, 225, 255), anchor='mm')
    dr.text((w / 2, h - 19), '* Frost  ·  Tiefstwerte' if nacht else 'Höchstwerte im Odenwaldkreis', font=F(20, False), fill=(105, 120, 142), anchor='mm')
    return im


def karten_folge(orte, tag, nacht=False):
    """Bildfolge: die Orte erscheinen nacheinander."""
    return [kreiskarte(orte, tag, nacht, bis=k) for k in range(1, len(ORTE_KARTE) + 1)]


def tafel_tag(titel, d):
    w, h = 400, (565 if d.get('hoch') else 520)
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, w, h], radius=28, fill=(255, 255, 255, 238))
    dr.rounded_rectangle([0, 0, w, 74], radius=28, fill=(25, 85, 160, 255)); dr.rectangle([0, 46, w, 74], fill=(25, 85, 160, 255))
    dr.text((w / 2, 37), titel, font=F(38), fill=(255, 255, 255), anchor='mm')
    dr.text((w / 2, 104), '%s, %d. %s' % (TAGE[d['datum'].weekday()], d['datum'].day, MONATE[d['datum'].month - 1]), font=F(24, False), fill=(100, 115, 135), anchor='mm')
    dr.rounded_rectangle([90, 130, w - 90, 290], radius=26, fill=(120, 175, 225))
    icon(dr, w / 2, 200, 130, d['code'])
    dr.text((w / 2 - 20, 345), '%d°' % d['tmax'], font=F(88), fill=(230, 100, 40), anchor='rm')
    dr.text((w / 2 + 20, 352), '%d°' % d['tmin'], font=F(58), fill=(60, 120, 200), anchor='lm')
    dr.text((w / 2, 425), wort_tag(d).capitalize(), font=F(32), fill=(35, 50, 70), anchor='mm')
    dr.text((w / 2, 470), ('Regen %d %%  ·  Böen %d km/h' % (d['rp'], round(d['boe']))), font=F(22, False), fill=(90, 105, 125), anchor='mm')
    if d.get('hoch'):
        H = d['hoch']
        dr.text((w / 2, 515), 'Höhen: %d° / %d°%s' % (H['tmax'], H['tmin'], '  ·  Schnee' if H['schnee'] else ''), font=F(26), fill=(57, 73, 171), anchor='mm')
    return im


def tafel_wochenende(tage):
    w, h = 420, 470
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, w, h], radius=28, fill=(255, 255, 255, 238))
    dr.rounded_rectangle([0, 0, w, 74], radius=28, fill=(40, 130, 80, 255)); dr.rectangle([0, 46, w, 74], fill=(40, 130, 80, 255))
    dr.text((w / 2, 37), 'WOCHENENDE', font=F(36), fill=(255, 255, 255), anchor='mm')
    for k, d in enumerate(tage):
        x = w / 4 + k * w / 2
        dr.text((x, 110), TAGE[d['datum'].weekday()][:2].upper(), font=F(34), fill=(40, 130, 80), anchor='mm')
        dr.rounded_rectangle([x - 80, 140, x + 80, 270], radius=22, fill=(120, 175, 225))
        icon(dr, x, 200, 100, d['code'])
        dr.text((x, 320), '%d°' % d['tmax'], font=F(64), fill=(230, 100, 40), anchor='mm')
        dr.text((x, 380), '%d°' % d['tmin'], font=F(40), fill=(60, 120, 200), anchor='mm')
        dr.text((x, 425), 'Regen %d %%' % d['rp'], font=F(22, False), fill=(90, 105, 125), anchor='mm')
    dr.line([w / 2, 100, w / 2, 440], fill=(220, 228, 235), width=3)
    return im


def zahlen_tafel(kacheln, thermo, nacht, hoch_anz=None, nacht_anz=False):
    """„Der Tag in Zahlen“: Kacheln (Symbol, Wert, Beschriftung, Farbe) im Raster, darunter Thermometer + Nacht-Kachel.
    thermo = aktuell angezeigte Temperatur (oder None), nacht = Tiefstwert der kommenden Nacht."""
    w, h = 440, 600
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, w, h], radius=28, fill=(255, 255, 255, 240))
    dr.rounded_rectangle([0, 0, w, 74], radius=28, fill=(25, 85, 160, 255)); dr.rectangle([0, 46, w, 74], fill=(25, 85, 160, 255))
    dr.text((w / 2, 37), 'DER TAG IN ZAHLEN', font=F(32), fill=(255, 255, 255), anchor='mm')
    for k, (sym, wert, txt, col) in enumerate(kacheln):   # 2 x 2 Raster
        x0, y0 = 20 + (k % 2) * 205, 90 + (k // 2) * 118
        dr.rounded_rectangle([x0, y0, x0 + 195, y0 + 108], radius=18, fill=tuple(int(255 - (255 - c) * 0.14) for c in col) + (255,), outline=col + (255,), width=3)
        sym_kachel(dr, sym, x0 + 34, y0 + 42, col)
        dr.text((x0 + 120, y0 + 44), wert, font=F(40), fill=col, anchor='mm')
        dr.text((x0 + 97, y0 + 88), txt, font=F(19, False), fill=(70, 85, 105), anchor='mm')
    # Thermometer (links unten)
    tx, ty0, ty1 = 70, 340, 560
    lo, hi = -15, 25
    def ypos(v): return ty1 - 30 - (min(hi, max(lo, v)) - lo) / (hi - lo) * (ty1 - 30 - ty0 - 10)
    dr.rounded_rectangle([tx - 16, ty0, tx + 16, ty1 - 20], radius=16, fill=(235, 238, 242), outline=(150, 160, 175), width=3)
    dr.ellipse([tx - 30, ty1 - 52, tx + 30, ty1 + 8], fill=(235, 238, 242), outline=(150, 160, 175), width=3)
    for g in range(lo, hi + 1, 5):   # Skala
        y = ypos(g); dr.line([(tx + 20, y), (tx + 30, y)], fill=(130, 140, 155), width=2)
        dr.text((tx + 36, y), ('%d°' % g), font=F(16, False), fill=(110, 120, 135), anchor='lm')
    y0g = ypos(0); dr.line([(tx - 22, y0g), (tx + 30, y0g)], fill=(60, 120, 200), width=2)
    if thermo is not None:
        col = (230, 100, 40) if thermo > 0 else (60, 130, 220)
        dr.rounded_rectangle([tx - 9, ypos(thermo), tx + 9, ty1 - 30], radius=9, fill=col)
        dr.ellipse([tx - 23, ty1 - 45, tx + 23, ty1 + 1], fill=col)
        if hoch_anz is not None:   # Marke für den Höchstwert bleibt stehen
            yh = ypos(hoch_anz); dr.line([(tx - 26, yh), (tx - 16, yh)], fill=(230, 100, 40), width=4)
    # Nacht-Kachel (rechts unten)
    if nacht_anz:
        frost = nacht <= 0
        col = (40, 110, 210) if frost else (70, 80, 150)
        x0, y0 = 170, 360
        dr.rounded_rectangle([x0, y0, x0 + 250, y0 + 190], radius=22, fill=col + (255,))
        dr.text((x0 + 125, y0 + 34), 'HEUTE NACHT', font=F(26), fill=(255, 255, 255), anchor='mm')
        dr.text((x0 + 125, y0 + 105), '%s°' % zahl(nacht).replace('minus ', '−'), font=F(78), fill=(255, 255, 255), anchor='mm')
        dr.text((x0 + 125, y0 + 165), ('❄ Frost' if frost else 'Tiefstwert'), font=F(24), fill=(215, 235, 255), anchor='mm')
    return im


def schneeflocke(dr, x, y, r):
    for k in range(6):
        a = k * math.pi / 3
        dr.line([(x, y), (x + r * math.cos(a), y + r * math.sin(a))], fill=(255, 255, 255), width=3)


def sym_kachel(dr, sym, x, y, col):
    """Einfache Symbole ohne Emoji-Schrift: Thermometer, Tropfen, Sonne, Wind."""
    if sym == 'temp':
        dr.rounded_rectangle([x - 6, y - 24, x + 6, y + 10], radius=6, outline=col, width=3); dr.ellipse([x - 12, y + 4, x + 12, y + 28], fill=col)
    elif sym == 'regen':
        dr.polygon([(x, y - 24), (x - 15, y + 4), (x + 15, y + 4)], fill=col); dr.ellipse([x - 15, y - 10, x + 15, y + 20], fill=col)
    elif sym == 'sonne':
        dr.ellipse([x - 13, y - 13, x + 13, y + 13], fill=col)
        for k in range(8):
            a = k * math.pi / 4; dr.line([(x + 18 * math.cos(a), y + 18 * math.sin(a)), (x + 26 * math.cos(a), y + 26 * math.sin(a))], fill=col, width=3)
    elif sym == 'wind':
        for k, l in enumerate((34, 26, 30)):
            yy = y - 14 + k * 14; dr.line([(x - 18, yy), (x - 18 + l, yy)], fill=col, width=4)


def zahlen_folge(a, tn):
    """Bildfolge „Der Tag in Zahlen“ + Zeitmarken (Satzanfang, Versatz in Sek.):
    Kacheln ploppen nacheinander auf, das Thermometer steigt auf den Höchstwert und fällt dann auf die Nacht."""
    K = [('temp', '%d°' % round(a['tmax']), 'Höchstwert', (220, 90, 30))]
    if a.get('regen', 0) >= 1: K.append(('regen', '%d l' % round(a['regen']), 'Regen pro m²', (40, 110, 200)))
    if a.get('sonne', 0) >= 0.5: K.append(('sonne', '%d h' % round(a['sonne']), 'Sonne', (225, 160, 20)))
    if a.get('boe', 0) >= 25: K.append(('wind', '%d' % round(a['boe']), 'Böen km/h', (90, 110, 130)))
    bilder, marken = [], []
    tmax = a['tmax']
    for k in range(8):   # Thermometer steigt, Höchstwert-Kachel steht
        v = tmax * (k + 1) / 8 if tmax > 0 else tmax
        bilder.append(zahlen_tafel(K[:1], v, tn)); marken.append(('HOECH', 0.15 * k))
    for j in range(1, len(K)):   # weitere Kacheln nacheinander
        bilder.append(zahlen_tafel(K[:j + 1], tmax, tn, hoch_anz=tmax)); marken.append(('REGEN' if K[j][0] == 'regen' else 'HOECH', 1.6 + 0.9 * j if K[j][0] != 'regen' else 0.0))
    for k in range(10 if tn is not None else 0):   # Thermometer fällt auf die Nacht, Nacht-Kachel erscheint (02.12.2026: entfällt mit Nacht-Abschnitt)
        v = tmax + (tn - tmax) * (k + 1) / 10
        bilder.append(zahlen_tafel(K, v, tn, hoch_anz=tmax, nacht_anz=k >= 6)); marken.append(('NACHT', 0.12 * k))
    return bilder, marken


def seq_zeiten(s):
    """Startzeiten der Bilder aus den Zeitmarken: Satzanfang laut Wortzeiten + Versatz; immer aufsteigend."""
    txt = s['text']; w = s.get('woerter') or []; n_txt = max(1, len(txt.split())); dauer = s.get('dauer', 10)
    anf = s.get('seq_anker', {})
    def t_von(key):
        pos = txt.find(anf.get(key, '\x00'))
        if pos < 0: return None
        nw = len(txt[:pos].split())
        return (w[min(nw, len(w) - 1)][0] if w else (dauer - 0.6) * nw / n_txt)
    out, last = [], 0.0
    for key, off in s['seq_t']:
        t0 = t_von(key)
        if t0 is None: t0 = last
        t = max(last + 0.04, t0 + off) if out else max(0.0, t0 + off)
        out.append(t); last = t
    return out


# 05.12.2026 (Kingman, Idee 1): BDKNG-Partner-Hinweis am Schluss von Morgen- und Abendvideo – vorerst NUR im Probevideo
# (Schalter BDKNG_PARTNER=1, Knopf „Video neu erstellen“), live erst nach Freigabe.
BDKNG_AN = os.environ.get('BDKNG_PARTNER') == '1'
# 12.12.2026 (Kingman): Partnertafel in echten Videos nur zu festen Terminen („einmal morgen früh, dann in Abständen“).
# Einmalig: So 13.12.2026 früh. Ab 14.12.2026 fester Rhythmus 3× pro Woche (Kingman: „3x ok“):
# Montag früh (Wochenstart), Mittwoch abends, Freitag früh (vor dem Wochenende).
BDKNG_TERMINE = {('2026-12-13', 'morgen')}
BDKNG_RHYTHMUS = {(0, 'morgen'), (2, 'abend'), (4, 'morgen')}   # Wochentag (Mo=0), Video
def bdkng_dran(heute, wann):
    if BDKNG_AN or (heute.isoformat(), wann) in BDKNG_TERMINE: return True
    return heute >= dt.date(2026, 12, 14) and (heute.weekday(), wann) in BDKNG_RHYTHMUS
def bdkng_segment(rnd, bg, abend=False):
    # 12.12.2026 (Kingman): Max nennt die Adresse – gesprochen „B D K N G, punkt, d e“ mit Mini-Pausen (siehe sprechtext)
    morgens = ['Was heute sonst in Bad König los ist, lest ihr bei unserem Partner bdkng.de.',
               'Verkehr, Termine und alles Wichtige aus Bad König gibt es bei unserem Partner bdkng.de.',
               'Und was in Bad König sonst so passiert, steht bei unserem Partner bdkng.de.']
    abends = ['Und was es Neues aus Bad König gibt, findet ihr bei unserem Partner bdkng.de.',
              'Die Nachrichten aus Bad König gibt es bei unserem Partner bdkng.de.',
              'Was morgen in Bad König ansteht, Termine und Verkehr, lest ihr bei unserem Partner bdkng.de.']
    return dict(art='partner', bg=bg, text=frisch(rnd, 'bdkng_abend' if abend else 'bdkng_morgen', abends if abend else morgens, tage=3))
def tafel_partner():
    w, h = 440, 330; gr = (27, 77, 46)
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, w, h], radius=28, fill=(255, 255, 255, 242))
    dr.rounded_rectangle([0, 0, w, 74], radius=28, fill=gr + (255,)); dr.rectangle([0, 46, w, 74], fill=gr + (255,))
    dr.text((w / 2, 37), 'UNSER PARTNER', font=F(34), fill=(255, 255, 255), anchor='mm')
    try:
        lg = Image.open(os.path.join(os.path.dirname(__file__), '..', '..', 'bdkng-logo.png')).convert('RGBA')
        lg = lg.resize((int(lg.width * 120 / lg.height), 120), Image.LANCZOS); im.alpha_composite(lg, ((w - lg.width) // 2, 92))
    except Exception as e: print('BDKNG-Logo fehlt:', e)
    dr.text((w / 2, 245), 'Nachrichten aus Bad König', font=F(25), fill=(35, 50, 70), anchor='mm')
    dr.text((w / 2, 287), 'bdkng.de', font=F(30), fill=gr, anchor='mm')
    return im


def tafel_text(kopf, zeilen, farbe):
    w = 440
    f = F(30); dr0 = ImageDraw.Draw(Image.new('RGB', (1, 1)))
    lines = []
    for z in zeilen:
        cur = ''
        for wd in z.split():
            if dr0.textlength((cur + ' ' + wd).strip(), font=f) > w - 50: lines.append(cur); cur = wd
            else: cur = (cur + ' ' + wd).strip()
        lines.append(cur)
    h = 100 + len(lines) * 42 + 20
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, w, h], radius=28, fill=(255, 255, 255, 238))
    dr.rounded_rectangle([0, 0, w, 74], radius=28, fill=farbe + (255,)); dr.rectangle([0, 46, w, 74], fill=farbe + (255,))
    dr.text((w / 2, 37), kopf, font=F(34), fill=(255, 255, 255), anchor='mm')
    for k, l in enumerate(lines):
        dr.text((25, 100 + k * 42), l, font=f, fill=(35, 50, 70))
    return im


# ---------------------------------------------------------------------
#  Wettergrafiken für die Tafel: bauen sich von links nach rechts auf
#  (Bild.info['leer'] = Tafel ohne Inhalt, Bild.info['bereich'] = aufzudeckender Bereich)
# ---------------------------------------------------------------------
GW, GH = 440, 540


def _grafik_rahmen(kopf, farbe, unter):
    im = Image.new('RGBA', (GW, GH), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, GW, GH], radius=28, fill=(255, 255, 255, 238))
    dr.rounded_rectangle([0, 0, GW, 74], radius=28, fill=farbe + (255,)); dr.rectangle([0, 46, GW, 74], fill=farbe + (255,))
    dr.text((GW / 2, 37), kopf, font=F(30), fill=(255, 255, 255), anchor='mm')
    dr.text((GW / 2, 100), unter, font=F(21, False), fill=(100, 115, 135), anchor='mm')
    return im, dr


def _fertig(leer, voll, x0, x1, y0=118, y1=GH - 8):
    voll.info['leer'] = leer; voll.info['bereich'] = (x0, y0, x1, y1)
    return voll


def tafel_zeigen(tf, seit, dauer=1.4):
    """Grafik-Tafel schrittweise aufdecken (seit = Sekunden seit Erscheinen)."""
    if 'leer' not in tf.info or seit >= dauer: return tf
    x0, y0, x1, y1 = tf.info['bereich']
    q = max(0.0, seit / dauer); q = 1 - (1 - q) ** 2
    xr = int(x0 + (x1 - x0) * q)
    out = tf.info['leer'].copy()
    if xr > x0: out.paste(tf.crop((x0, y0, xr, y1)), (x0, y0))
    return out


def _datum_txt(d): return '%s, %d. %s' % (TAGE[d['datum'].weekday()], d['datum'].day, MONATE[d['datum'].month - 1])


def tafel_temperatur(d, titel='HEUTE', von=6, bis=23):
    st = [x for x in d.get('stunden') or [] if von <= x['h'] <= bis]
    if len(st) < 6: return None
    im, dr = _grafik_rahmen('TEMPERATUR ' + titel, (230, 100, 40), _datum_txt(d) + ' · Bad König')
    x0, x1, y0, y1 = 48, GW - 28, 150, 385
    ts = [x['t'] for x in st]; lo, hi = math.floor(min(ts)) - 1, math.ceil(max(ts)) + 1
    if hi - lo < 6: m_ = (hi + lo) / 2; lo, hi = math.floor(m_ - 3), math.ceil(m_ + 3)
    def X(h): return x0 + (x1 - x0) * (h - von) / (bis - von)
    def Y(t): return y1 - (y1 - y0) * (t - lo) / (hi - lo)
    schritt = 2 if hi - lo <= 10 else 4
    for v in range(int(lo), int(hi) + 1):   # Hilfslinien
        if v % schritt: continue
        dr.line([x0, Y(v), x1, Y(v)], fill=(225, 230, 238), width=1)
        dr.text((x0 - 8, Y(v)), '%d°' % v, font=F(16, False), fill=(130, 140, 155), anchor='rm')
    if lo < 0 < hi: dr.line([x0, Y(0), x1, Y(0)], fill=(120, 170, 230), width=2)   # Frostlinie
    for x in st:
        if x['h'] % 3 == 0: dr.text((X(x['h']), 505), '%d' % x['h'], font=F(18, False), fill=(110, 120, 135), anchor='mm')
    leer = im.copy()
    pts = [(X(x['h']), Y(x['t'])) for x in st]
    fl = Image.new('RGBA', im.size, (0, 0, 0, 0)); fd = ImageDraw.Draw(fl)
    fd.polygon(pts + [(pts[-1][0], y1), (pts[0][0], y1)], fill=(245, 150, 70, 70))
    im.alpha_composite(fl); dr = ImageDraw.Draw(im)
    for a, b in zip(pts, pts[1:]):
        t_ = (a[1] + b[1]) / 2; kalt = Y(0) if lo < 0 < hi else None
        dr.line([a, b], fill=(60, 120, 200) if kalt and t_ > kalt else (230, 100, 40), width=6)
    kmax = max(range(len(st)), key=lambda k: st[k]['t']); kmin = min(range(len(st)), key=lambda k: st[k]['t'])
    for k, x in enumerate(st):
        px, py = pts[k]
        if x['h'] % 3 == 0 or k in (kmax, kmin):
            hv = k == kmax
            dr.ellipse([px - 7, py - 7, px + 7, py + 7], fill=(255, 255, 255), outline=(230, 100, 40) if hv or k != kmin else (60, 120, 200), width=4)
        if k in (kmax, kmin):
            dr.text((px, py - 26 if k == kmax else py + 26), '%d°' % round(x['t']), font=F(24),
                    fill=(230, 100, 40) if k == kmax else (60, 120, 200), anchor='mm', stroke_width=3, stroke_fill=(255, 255, 255))
    for x in st:   # Wettersymbole alle 3 Stunden
        if x['h'] % 3 == 0: icon(dr, X(x['h']), 440, 44, x['code'])
    return _fertig(leer, im, x0 - 10, x1 + 12)


def tafel_regen(d, titel='HEUTE', von=6, bis=23):
    st = [x for x in d.get('stunden') or [] if von <= x['h'] <= bis]
    if len(st) < 6: return None
    summe = sum(x['mm'] for x in st)
    im, dr = _grafik_rahmen('REGEN ' + titel, (40, 110, 200), _datum_txt(d) + ' · je Stunde')
    x0, x1, y0, y1 = 48, GW - 24, 150, 420
    for v in (0, 25, 50, 75, 100):
        y = y1 - (y1 - y0) * v / 100
        dr.line([x0, y, x1, y], fill=(225, 230, 238), width=1)
        dr.text((x0 - 8, y), '%d%%' % v, font=F(15, False), fill=(130, 140, 155), anchor='rm')
    bw = (x1 - x0) / len(st)
    for k, x in enumerate(st):
        if x['h'] % 3 == 0: dr.text((x0 + bw * (k + 0.5), 445), '%d' % x['h'], font=F(18, False), fill=(110, 120, 135), anchor='mm')
    leer = im.copy()
    for k, x in enumerate(st):
        p = x['rp']; xa = x0 + bw * k + 2; xb = xa + bw - 4
        y = y1 - (y1 - y0) * p / 100
        c = (150, 190, 235) if p < 30 else (70, 140, 220) if p < 60 else (30, 85, 175)
        if p > 0: dr.rounded_rectangle([xa, y, xb, y1], radius=4, fill=c)
        if x['mm'] >= 0.3 and x['h'] % 3 == 0: dr.text(((xa + xb) / 2, y - 12), ('%.1f' % x['mm']).replace('.', ','), font=F(13), fill=(30, 85, 175), anchor='mm')
    fazit = 'Bleibt trocken' if max(x['rp'] for x in st) < 20 and summe < 0.2 else 'Zusammen ca. %s l/m²' % ('%.1f' % summe).replace('.', ',') if summe >= 0.2 else 'Kaum Regen erwartet'
    dr.text((GW / 2, 490), fazit, font=F(26), fill=(30, 85, 175), anchor='mm')
    return _fertig(leer, im, x0 - 4, x1 + 4)


def tafel_wind(d, titel='HEUTE', von=6, bis=23):
    st = [x for x in d.get('stunden') or [] if von <= x['h'] <= bis]
    if len(st) < 6: return None
    im, dr = _grafik_rahmen('WINDBÖEN ' + titel, (90, 95, 120), _datum_txt(d) + ' · km/h')
    x0, x1, y0, y1 = 48, GW - 24, 150, 420
    top = max(80, (max(x['boe'] for x in st) // 20 + 1) * 20)
    for v in range(0, top + 1, 20):
        y = y1 - (y1 - y0) * v / top
        dr.line([x0, y, x1, y], fill=(225, 230, 238), width=1)
        dr.text((x0 - 8, y), str(v), font=F(15, False), fill=(130, 140, 155), anchor='rm')
    y60 = y1 - (y1 - y0) * 65 / top
    dr.line([x0, y60, x1, y60], fill=(220, 60, 60), width=2); dr.text((x1, y60 - 12), 'Sturmböen', font=F(15), fill=(200, 40, 40), anchor='rm')
    bw = (x1 - x0) / len(st)
    for k, x in enumerate(st):
        if x['h'] % 3 == 0: dr.text((x0 + bw * (k + 0.5), 445), '%d' % x['h'], font=F(18, False), fill=(110, 120, 135), anchor='mm')
    leer = im.copy()
    for k, x in enumerate(st):
        b = x['boe']; xa = x0 + bw * k + 2; xb = xa + bw - 4; y = y1 - (y1 - y0) * b / top
        c = (120, 190, 140) if b < 40 else (240, 180, 50) if b < 65 else (220, 60, 60)
        dr.rounded_rectangle([xa, y, xb, y1], radius=4, fill=c)
    km = max(st, key=lambda x: x['boe'])
    dr.text((GW / 2, 490), 'Stärkste Böen: %d km/h (%d Uhr)' % (km['boe'], km['h']), font=F(22), fill=(70, 75, 95), anchor='mm')
    return _fertig(leer, im, x0 - 4, x1 + 4)


def regen_abschnitte(d, st):
    """19.12.2026 (Kingman): Regenrisiko nach Tagesabschnitten statt „zwischen 6 und 22 Uhr … 92 Prozent“.
    Je Abschnitt das höchste Risiko: ab 60 % wahrscheinlich, 30–59 % möglich, darunter trocken. Wort nach der gemeinsamen Einstufung."""
    N = d.get('nied') or {}
    stufe = N.get('stufe') or ''
    mm = N.get('mm') if N.get('mm') is not None else (d.get('regen') or 0)
    schnee = bool(N.get('schnee_tal'))
    wenig = mm < 1
    teile = [('morgens', 6, 10), ('vormittags', 10, 12), ('mittags', 12, 14), ('nachmittags', 14, 18), ('abends', 18, 24)]   # 19.12.2026: vormittags/mittags getrennt
    gr = []
    for n, a, b in teile:
        rp = [x['rp'] for x in st if a <= x['h'] < b]
        if not rp: continue
        m = max(rp); gr.append((n, 2 if m >= 60 else 1 if m >= 30 else 0))
    if not gr: return 'Es bleibt meist trocken.'
    wort = 'Schnee' if schnee else 'Schauer' if stufe in ('schauer', 'vereinzelt') else 'Regen'
    def satz(k):
        if k == 0: return 'bleibt es trocken' if wenig else 'bleibt es meist trocken'
        if wenig and schnee: return 'fallen zeitweise ein paar Flocken' if k == 2 else 'kann es ein paar Flocken geben'   # 19.12.2026 (Kingman): natürlicher als „Tropfen sind möglich“
        if wenig: return 'regnet es zeitweise leicht' if k == 2 else 'kann es leicht regnen'
        if wort == 'Schauer' and k == 1: return 'kann es einen kurzen Schauer geben'
        if wort == 'Schauer': return 'sind Schauer %s' % ('wahrscheinlich' if k == 2 else 'möglich')
        return 'ist %s %s' % (wort, 'wahrscheinlich' if k == 2 else 'möglich')
    # gleiche Stufen nebeneinander zusammenfassen
    grp = []
    for n, k in gr:
        if grp and grp[-1][1] == k: grp[-1][0].append(n)
        else: grp.append(([n], k))
    if len(grp) == 1:
        t = 'Den ganzen Tag über ' + satz(grp[0][1]) + '.'
    else:
        teile_t = []
        for i, (ns, k) in enumerate(grp):
            wo = ns[0] if len(ns) == 1 else ', '.join(ns[:-1]) + ' und ' + ns[-1]
            if len(ns) >= 3: wo = 'von %s bis %s' % (ns[0], ns[-1])
            if len(ns) > 1 and ns[0] != 'morgens' and ns[-1] == 'abends': wo = 'ab ' + ns[0]
            teile_t.append(wo + ' ' + satz(k))
        t = ', '.join(teile_t[:-1]) + ' und ' + teile_t[-1] + '.'
        t = t[0].upper() + t[1:]
    if wenig and any(k for _, k in gr): t += ' Insgesamt kommt aber kaum was zusammen.'
    return t


def grafik_saetze(d, grafiken, rnd, wann='heute', nacht=True):
    """Max erklärt die Grafiken – so bleibt jede Tafel lange genug stehen."""
    st = [x for x in d.get('stunden') or [] if 6 <= x['h'] <= 23]
    if len(st) < 6: return ''
    out = []
    if 'temp' in grafiken:
        hi = max(st, key=lambda x: x['t']); lo = min(st, key=lambda x: x['t'])
        out.append(rnd.choice(['Schaut mal auf die Temperaturkurve: ', 'Hier seht ihr den Verlauf über den Tag: ', 'Die Kurve zeigt es: '])
                   + ('Am %s wird es %s gegen %d Uhr mit etwa %s Grad, am %s ist es um %d Uhr mit %s Grad.'   # 23.11.2026: Wort nach Temperatur
                      % ('wenigsten frostig' if hi['t'] < 0 else 'wärmsten', wann, hi['h'], zahl(hi['t']), 'kältesten' if lo['t'] < 0 else 'kühlsten', lo['h'], zahl(lo['t']))))
    if 'regen' in grafiken:
        nass = [x for x in st if x['rp'] >= 30]
        if not nass and max(x['rp'] for x in st) < 10:
            out.append('Bei den Regenbalken sieht es gut aus: Es bleibt trocken.')
        elif nass:
            nachtregen = nacht; nacht = [x for x in d.get('stunden') or [] if x['h'] < 6 and x['rp'] >= 30]   # 02.12.2026: nacht=False, wenn der Nacht-Abschnitt das sagt
            if wann != 'heute' and nacht and nachtregen:   # (18.11.2026) Regen in der Nacht davor nicht unterschlagen – die Tafel zeigt erst ab 6 Uhr
                out.append('Schon in der Nacht ist Regen wahrscheinlich, mit bis zu %d Prozent.' % max(x['rp'] for x in nacht))
            out.append('Bei den Regenbalken seht ihr: ' + regen_abschnitte(d, st))   # 19.12.2026 (Kingman): morgens/vormittags/mittags/nachmittags/abends, ohne Prozent
        else:
            out.append('Das Regenrisiko bleibt über den Tag gering, höchstens %d Prozent.' % max(x['rp'] for x in st))
    if 'wind' in grafiken:
        km = max(st, key=lambda x: x['boe'])
        out.append('Und beim Wind: Bei uns in Bad König kommen die stärksten Böen tagsüber gegen %d Uhr, mit bis zu %d Kilometern pro Stunde.' % (km['h'], km['boe']))
    return ' ' + ' '.join(out)


def grafiken_fuer(s):
    """Tafel-Folge für einen Abschnitt mit s['grafiken'] (erst die normale Tafel, dann die Grafiken)."""
    aus = []
    d = s.get('tag')
    for g in s.get('grafiken') or []:
        try:
            im = (tafel_temperatur(d, s.get('titel', '')) if g == 'temp' else tafel_regen(d, s.get('titel', '')) if g == 'regen'
                  else tafel_wind(d, s.get('titel', '')) if g == 'wind' else None)
        except Exception as e:
            print('Grafik %s nicht möglich: %s' % (g, e)); im = None
        if im is not None: aus.append(im); s.setdefault('grafik_namen', []).append(g)
    return aus


GRAFIK_ANFANG = {'temp': ('Schaut mal auf die Temperaturkurve', 'Hier seht ihr den Verlauf über den Tag', 'Die Kurve zeigt es'),
                 'regen': ('Bei den Regenbalken', 'Das Regenrisiko bleibt'),
                 'wind': ('Und beim Wind:',)}


def grafik_zeiten(s):
    """Startzeit (Sek. im Abschnitt) je Grafik = Moment, in dem Max den passenden Satz beginnt.
    None, wenn ein Satz nicht gefunden wird (dann gleichmäßige Verteilung wie bisher)."""
    txt = s['text']; w = s.get('woerter') or []; n_txt = max(1, len(txt.split()))
    zeiten = []
    for g in s.get('grafik_namen') or []:
        pos = min([txt.find(a) for a in GRAFIK_ANFANG.get(g, ()) if txt.find(a) >= 0] or [-1])
        if pos < 0: return None
        nw = len(txt[:pos].split())
        if w: t_ = w[min(nw, len(w) - 1)][0] if nw < len(w) else w[-1][0]
        else: t_ = (s['dauer'] - 0.6) * nw / n_txt
        zeiten.append(max(1.5, t_ - 0.3))   # kurz bevor er den Satz beginnt
    if any(b <= a for a, b in zip(zeiten, zeiten[1:])): return None
    return zeiten


def kurz(t, n=95):
    return t if len(t) <= n else t[:n].rsplit(' ', 1)[0] + ' …'


def tafel_fuer(s, special):
    if s.get('tafel_img') is not None: return s['tafel_img']
    if s['art'] == 'tag': return tafel_tag(s['titel'], s['tag'])
    if s['art'] == 'wochenende': return tafel_wochenende(s['tage'])
    if s['art'] == 'woche': return tafel_text('DIE NEUE WOCHE', s['zeilen'], (40, 130, 80))
    if s['art'] == 'tipp':
        t_ = s['text'].split(': ', 1)[-1]
        return tafel_text('MAX\' FREIZEIT-TIPP', [kurz(t_.split('. ')[0].rstrip('.!') + ('' if t_.split('. ')[0][-1:] in '.!' else '.'), 110)], (230, 130, 30))
    if s['art'] == 'special': return tafel_text('⚠ WETTER-SPECIAL'.replace('⚠ ', ''), [kurz(s.get('karte', s['text']), 120)], (200, 40, 40))
    if s['art'] == 'wissen': return tafel_text('WETTER-WISSEN', [kurz(s.get('titel_w', ''), 80)], (215, 160, 20))
    if s['art'] == 'frage': return tafel_text('💬 SCHREIBT UNS!'.replace('💬 ', ''), [kurz(s['frage'], 120)], (254, 44, 85))
    if s['art'] == 'cta': return tafel_text('FOLGST DU UNS?', ['+ Folgen', '❤ Liken', '↻ Teilen', 'auf Facebook,', 'Instagram & YouTube'], (24, 119, 242))
    if s['art'] == 'partner': return tafel_partner()
    if s['art'] == 'outro': return tafel_text('LIVE IM NETZ', ['wetter-badkoenig.de', 'Station Bad König · 184,5 m', 'Wetter für den ganzen Odenwald'], (25, 85, 160))
    return None


def kopfband(heute, special, titel=None):
    im = Image.new('RGBA', (W, 170), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    farbe = (200, 40, 40, 235) if special else (40, 30, 100, 235) if titel else (20, 60, 120, 230)
    dr.rectangle([0, 30, W, 120], fill=farbe)
    dr.rectangle([0, 120, W, 128], fill=(245, 175, 40, 255))
    if titel or special: schatten_text(dr, (28, 75), titel or 'WETTER-SPECIAL', F(40), anchor='lm')
    else:   # 19.11.2026: Zusatz je nach Tageszeit
        schatten_text(dr, (28, 62), 'ODENWALD-WETTER', F(36), anchor='lm')
        dr.text((30, 100), 'ABENDAUSBLICK' if '--abend' in sys.argv else 'WOCHENAUSBLICK' if '--woche' in sys.argv else 'MORGENAUSBLICK', font=F(22), fill=(255, 210, 110), anchor='lm')
    jetzt = dt.datetime.now(ZoneInfo('Europe/Berlin'))
    dr.text((W - 30, 60), '%d.%d.%d' % (heute.day, heute.month, heute.year), font=F(24, False), fill=(230, 238, 250), anchor='rm')
    dr.text((W - 30, 93), jetzt.strftime('%H:%M') + ' Uhr', font=F(22, False), fill=(200, 215, 240), anchor='rm')
    dr.text((30, 150), 'Private Wetterstation Bad König', font=F(22), fill=(255, 255, 255), anchor='lm', stroke_width=3, stroke_fill=(20, 40, 70))
    return im


def untertitel_bild(t):
    f = F(30); dr0 = ImageDraw.Draw(Image.new('RGB', (1, 1)))
    lines, cur = [], ''
    for wd in t.split():
        if dr0.textlength((cur + ' ' + wd).strip(), font=f) > W - 80: lines.append(cur); cur = wd
        else: cur = (cur + ' ' + wd).strip()
    lines.append(cur)
    h = 26 + 40 * len(lines)
    im = Image.new('RGBA', (W - 40, h), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, W - 40, h], radius=18, fill=(10, 20, 35, 200))
    for k, l in enumerate(lines):
        dr.text(((W - 40) / 2, 13 + 20 + 40 * k), l, font=f, fill=(255, 255, 255), anchor='mm')
    return im


# =====================================================================
#  3) Stimme
# =====================================================================
def sprechtext(t):
    """Text für die Stimme natürlicher machen (Untertitel bleiben unverändert)."""
    for a, b in (('wetter-badkoenig.de', 'wetter bad könig punkt d e'), ('bdkng.de', 'B D K N G, punkt, d e'), ('°C', ' Grad'), ('km/h', 'Kilometer pro Stunde'),
                 ('l/m²', 'Liter pro Quadratmeter'), ('z. B.', 'zum Beispiel'), ('ca.', 'circa'), (' – ', ', '), ('!', '! '), ('Ei gude', 'Ei gude,')):
        t = t.replace(a, b)
    t = t.replace('Ei gude,,', 'Ei gude,').replace('Ei gude, wie', 'Ei gude wie')
    # 28.11.2026: Zahlen vor Satzzeichen als Wort sprechen – sonst liest die Stimme „minus 5.“ als „minus fünften“, „3,“ als „dreien“
    import re as _r2
    EIN = ['null', 'eins', 'zwei', 'drei', 'vier', 'fünf', 'sechs', 'sieben', 'acht', 'neun', 'zehn', 'elf', 'zwölf', 'dreizehn', 'vierzehn', 'fünfzehn', 'sechzehn', 'siebzehn', 'achtzehn', 'neunzehn']
    ZEH = {20: 'zwanzig', 30: 'dreißig', 40: 'vierzig', 50: 'fünfzig', 60: 'sechzig', 70: 'siebzig', 80: 'achtzig', 90: 'neunzig'}
    def _wort(n):
        if n < 20: return EIN[n]
        e, z = n % 10, n - n % 10
        return ZEH[z] if not e else ('ein' if e == 1 else EIN[e]) + 'und' + ZEH[z]
    # 02.12.2026 (Kingman): Datumsangaben als Ordnungszahl sprechen – „am 21. November“ → „am einundzwanzigsten November“,
    # „der 27. Juni“ → „der siebenundzwanzigste Juni“ (vorher wurde daraus „am einundzwanzig November“). Auch „21. Jahrhundert“.
    ORD = {1: 'erst', 3: 'dritt', 7: 'siebt', 8: 'acht'}
    def _ord(n, endung):
        if n < 20: return ORD.get(n, _wort(n)) + 't' * (n not in ORD) + endung
        return _wort(n) + 'st' + endung
    MON = 'Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember|Jahrhundert|Jahrhunderts'
    def _datum(m):
        vor = (m.group(1) or '').strip().lower()
        return (m.group(1) or '') + _ord(int(m.group(2)), 'e' if vor in ('der', 'die') else 'en') + ' '
    t = _r2.sub(r'(\b\w+\s+)?(?<![\d,.:])(\d{1,2})\.\s+(?=(?:' + MON + r')\b)', _datum, t)
    t = _r2.sub(r'(?<![\d,.:])(\d{1,2})(?=[.!?;:](?!\d)|,(?!\d))', lambda m: _wort(int(m.group(1))), t)
    # 02.12.2026 (Kingman): alle übrigen ganzen Zahlen bis 99 als Wort („21 Grad“ → „einundzwanzig Grad“) – Kommazahlen, Uhrzeiten und Jahreszahlen bleiben
    t = _r2.sub(r'(?<![\d,.:])(\d{1,2})(?![\d]|[,.:]\d)(?=(\s+(Grad|Uhr|Liter|Tag|Kilometer|Millimeter|Zentimeter|Meter|Stunde|Minute|Woche|Monat|Jahr|Prozent|Hektopascal)\b)?)', lambda m: 'ein' if m.group(1) == '1' and m.group(2) else _wort(int(m.group(1))), t)
    # 28.11.2026: Betonung/Pausen wie ein Wettersprecher – kurze Atempause vor Warnungen, „Kurz gesagt“ und der Wetterlage,
    # „Achtung“ mit Nachdruck (edge-tts kennt kein SSML-Betonen, daher über Satzzeichen)
    import re as _re
    # 02.12.2026 (Kingman): nach der Web-Adresse am Satzende eine Atempause – „… punkt d e.“ las die Stimme wie eine Abkürzung
    # und hängte den Abschied ohne Pause an
    t = _re.sub(r'punkt(,?) d e[.!]\s+(?=\S)', lambda m: 'punkt' + m.group(1) + ' d e ... ', t)
    t = _re.sub(r'(^|[.!?]\s+)(Und )?Achtung,', lambda m: m.group(1) + '... ' + (m.group(2) or '') + 'Achtung! ', t)
    t = _re.sub(r'(^|[.!?]\s+)Kurz gesagt( für [^:]+)?:', lambda m: m.group(1) + '... Kurz gesagt' + (m.group(2) or '') + ' ... ', t)
    t = _re.sub(r'(^|[.!?]\s+)Zur Wetterlage:', lambda m: m.group(1) + '... Zur Wetterlage ... ', t)
    t = _re.sub(r'(^|[.!?]\s+)(Eine amtliche|Der Deutsche Wetterdienst warnt|Es gilt)', lambda m: m.group(1) + '... ' + m.group(2), t)
    return ' '.join(t.split())


TEMPO = {'rueck': '+1%', 'rueckblick': '+1%', 'wissen': '+2%', 'special': '-6%', 'tag': '+0%', 'wochenende': '+2%', 'woche': '+2%', 'tipp': '+5%', 'intro': '+4%', 'outro': '+3%'}


def sprich(text, pfad, rate='+2%', woerter=None):
    """Sprachausgabe; woerter (Liste) bekommt die Wortzeiten (start, ende, wort) für die Lippensynchronität."""
    text = sprechtext(text)
    try:
        import edge_tts
        async def go():
            try: c = edge_tts.Communicate(text, VOICE, rate=rate, pitch=PITCH, boundary='WordBoundary')
            except TypeError: c = edge_tts.Communicate(text, VOICE, rate=rate, pitch=PITCH)
            n = 0
            with open(pfad, 'wb') as f:
                async for ch in c.stream():
                    if ch['type'] == 'audio': f.write(ch['data']); n += 1
                    elif ch['type'] == 'WordBoundary' and woerter is not None:
                        woerter.append((ch['offset'] / 1e7, (ch['offset'] + ch['duration']) / 1e7, ch['text']))
            if not n: raise RuntimeError('keine Audiodaten')
        try:
            asyncio.run(go())
        except Exception as e:   # Rückfall: Stimme ohne Wortzeiten wie früher (Mundbilder dann aus dem Text verteilt)
            print('Wortzeiten nicht verfügbar (%s) – Stimme ohne Wortzeiten.' % e)
            if woerter is not None: woerter.clear()
            asyncio.run(edge_tts.Communicate(text, VOICE, rate=rate, pitch=PITCH).save(pfad))
        return True
    except Exception as e:
        print('Sprachausgabe nicht verfügbar (%s) – stumme Testspur.' % e)
        dauer = max(2.5, len(text) / 15)
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono', '-t', '%.2f' % dauer, pfad], check=True)
        return False


def _wav_laenge(p):
    import wave
    with wave.open(p, 'rb') as w: return w.getnframes() / float(w.getframerate())


def dauer(p):
    return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p]).decode().strip())


def pegel(wav, n_frames):
    raw = subprocess.check_output(['ffmpeg', '-loglevel', 'error', '-i', wav, '-f', 's16le', '-ac', '1', '-ar', '16000', '-'])
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    per = 16000 // FPS
    out = []
    for i in range(n_frames):
        c = a[i * per:(i + 1) * per]
        out.append(float(np.sqrt(np.mean(c * c))) if len(c) else 0.0)
    out = np.array(out)
    if out.max() > 0: out = out / np.percentile(out[out > 0], 90)
    return out


# =====================================================================
#  4) Video zusammensetzen
# =====================================================================
def musik_fuer(ziel, titel=None):
    """21.11.2026 (Kingmans Wunsch): eigene Hintergrundmusik je Videoart (Pixabay, ohne Content-ID). Rückfall: hintergrund.mp3.
    Im Weihnachts-Studio (23.11.–27.12.) weihnacht.mp3, sobald vorhanden – nicht bei Unwetter-Specials."""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'video', 'musik')
    n = os.path.basename(ziel).split('.')[0]; t = (titel or '').upper()
    art = 'unwetter' if n.startswith('special') else 'abend' if n.startswith('abend') else 'rueckblick' if (n.startswith('woche') or 'RÜCKBLICK' in t) else 'morgen' if n == 'wetter' else None
    wahl = []
    if WEIHNACHT[0] and art != 'unwetter':   # 7 Weihnachtstitel, täglich (und je Videoart versetzt) im Wechsel
        import glob, datetime as _d
        wt = sorted(os.path.basename(x) for x in glob.glob(os.path.join(d, 'weihnacht*.mp3')))
        if wt: wahl.append(wt[(_d.date.today().toordinal() + ['morgen', 'abend', 'rueckblick', None].index(art)) % len(wt)])
    if art: wahl.append(art + '.mp3')
    wahl.append('hintergrund.mp3')
    for w in wahl:
        p = os.path.join(d, w)
        if os.path.exists(p): print('Hintergrundmusik:', w); return p
    return os.path.join(d, 'hintergrund.mp3')


def baue(segmente, heute, ziel, special, titel=None):
    tmp = tempfile.mkdtemp()
    seed = int(heute.strftime('%Y%m%d'))
    WEIHNACHT[0] = weihnachtszeit(heute)
    PULLI[0] = PULLI_NAMEN[heute.toordinal() % len(PULLI_NAMEN)] if pulli_zeit(heute) else None   # täglich ein anderer Pulli
    MUETZE_STUDIO[0] = (heute.month, heute.day) in ((12, 6), (12, 24))
    STUDIO_ZEIT[0] = (heute, 20 if '--woche' in sys.argv else 17 if '--monat' in sys.argv else 19)
    bgs = hintergruende(seed)
    eigene = [k for k in bgs if k.startswith('eigen') and saison_ok(EIGEN_NAME.get(k, ''), heute)]
    land = [k for k in bgs if k.startswith('land_') and heute.month in LAND_SAISON.get(k[5:], ())]   # gezeichnete Odenwald-Szenen der Jahreszeit
    WETTERBILD = ('schnee', 'nebel', 'regen', 'schauer', 'gewitter', 'sturm', 'frost')   # Wetterbilder nur bei passender Lage
    pool = [e for e in eigene if not EIGEN_NAME.get(e, '').startswith(WETTERBILD) and not nur_bei_nennung(EIGEN_NAME.get(e))] + land
    echt = True
    # Audio je Abschnitt
    for i, s in enumerate(segmente):
        p = os.path.join(tmp, 's%02d.mp3' % i)
        s['woerter'] = []
        echt = sprich(s['text'], p, TEMPO.get(s['art'], '+2%'), s['woerter']) and echt
        s['dauer'] = dauer(p) + 0.6
        s['audio'] = p
    liste = os.path.join(tmp, 'liste.txt')
    with open(liste, 'w') as f:
        for s in segmente:
            pad = s['audio'].replace('.mp3', '_p.wav')
            subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', s['audio'], '-af', 'apad=pad_dur=0.6', '-ar', '24000', '-ac', '1', pad], check=True)
            # 07.12.2026 (Kingman: „Video nicht synchron mit der Stimme“): Länge exakt an der WAV messen, die wirklich in die Tonspur kommt –
            # die MP3-Längenangabe ist nur geschätzt, die Abweichungen summierten sich über die Abschnitte (Mund/Untertitel liefen neben dem Ton)
            s['dauer'] = os.path.getsize(pad) and _wav_laenge(pad)
            f.write("file '%s'\n" % pad)
    ton = os.path.join(tmp, 'ton.wav')
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', liste, '-c', 'copy', ton], check=True)
    gesamt = sum(s['dauer'] for s in segmente) + 0.8
    N = int(gesamt * FPS)
    lv = pegel(ton, N)
    try: rund = rundheit(ton, N)
    except Exception as e: print('Mundform-Analyse übersprungen:', e); rund = np.zeros(N, dtype=bool)
    if not echt:  # Testmodus: künstliche Sprechbewegung
        lv = np.array([max(0, 0.8 + 0.7 * math.sin(i * 1.7) * math.sin(i * 0.23)) for i in range(N)]); rund = np.array([(i // 7) % 5 == 0 for i in range(N)])
    # Hintergrundmusik (Pixabay, Sonican – lizenzfrei): leise darunter, bei Sprache zusätzlich abgesenkt
    musik = musik_fuer(ziel, titel)
    if os.path.exists(musik):
        mix = os.path.join(tmp, 'ton_mix.wav')
        fo = max(gesamt - 2.0, 0)
        fk = ('[0:a]aformat=sample_rates=44100:channel_layouts=stereo,apad,atrim=0:%.2f,asplit[v][sc];'
              '[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.03,afade=t=in:d=1.5,afade=t=out:st=%.2f:d=2,atrim=0:%.2f[m];'
              '[m][sc]sidechaincompress=threshold=0.03:ratio=5:attack=30:release=500[md];'
              '[v][md]amix=inputs=2:duration=first:normalize=0' % (gesamt, fo, gesamt))
        try:
            subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', ton, '-stream_loop', '-1', '-i', musik,
                            '-filter_complex', fk, mix], check=True)
            ton = mix
        except Exception as e:
            print('Musik übersprungen:', e)

    # vorbereiten
    MODS = {}
    lk0 = next((look_fuer(s['tag']) for s in segmente if s.get('tag')), 'kuehl' if heute.month in (11, 12, 1, 2, 3) else 'normal')   # ohne Tageswerte (z. B. Jahresrückblick): nach Jahreszeit
    def mods_fuer(look, prop, st=False):
        if (look, prop, st) not in MODS: MODS[(look, prop, st)] = MaxFigur(look, prop, bool(st), 1.12 if st == 'ms' else 1.2 if st else 0.92)
        return MODS[(look, prop, st)]
    FX_LOOK = {'frost': ('winter', None), 'nebel': ('kuehl', None), 'schnee': ('winter', 'schippe'), 'regen': ('regen', 'schirm'), 'schauer': ('regen', None), 'gewitter': ('regen', None), 'sturm': ('sturm', None), 'glatteis': ('regen', 'schirm')}
    BAEUME = [baum(a_) for a_ in range(-14, 15, 2)]
    KAPPE = kappe()
    GETRAENK[0] = 'gluehwein' if WEIHNACHT[0] else ('limo' if WARMER_ABEND[0] else 'kaffee')
    STUDIO_FUNKELN[0] = None
    if WEIHNACHT[0]:
        try:
            import studio_weihnacht; ADVENT_KERZEN[0] = studio_weihnacht.advent_kerzen(heute); STUDIO_FUNKELN[0] = studio_weihnacht.funkeln()
        except Exception as e: print('Studio-Funkeln nicht vorbereitet:', e)
    FLACKERN.clear()
    if WEIHNACHT[0] and ADVENT_KERZEN[0]:
        try:
            import studio_weihnacht; FLACKERN['studio'] = studio_weihnacht.flackern(STUDIO_TISCH, ADVENT_KERZEN[0])
        except Exception as e: print('Kerzen-Flackern nicht vorbereitet:', e)
    elif studio_gemuetlich_an():   # 31.12.2026: Kerze im Glas flackert
        try:
            import studio_gemuetlich; FLACKERN['studio'] = studio_gemuetlich.flackern(STUDIO_TISCH)
        except Exception as e: print('Kerzen-Flackern (gemütliches Studio) nicht vorbereitet:', e)
    STUDIO_DESK = studio_desk_overlay()
    MS = None
    if MORGEN_STUDIO[0]:   # Morgenmagazin-Studio: Wetterbild läuft auf der LED-Wand, Max steht am Stehtisch
        import morgenstudio as MSTUDIO
        if WEIHNACHT[0] and ADVENT_KERZEN[0]:
            try:
                import studio_weihnacht; FLACKERN['ms'] = studio_weihnacht.flackern(MSTUDIO.TISCH - 6, ADVENT_KERZEN[0])
            except Exception as e: print('Kerzen-Flackern (Morgenstudio) nicht vorbereitet:', e)
        MS = (MSTUDIO.basis(WEIHNACHT[0]), MSTUDIO.tisch(WEIHNACHT[0], ADVENT_KERZEN[0] or 0, flamme=not FLACKERN.get('ms')), MSTUDIO)
        if not PULLI[0]:   # Outfit des Tages (Advent: Weihnachtspulli bleibt)
            o_ = MSTUDIO.outfit_fuer(heute)
            if o_: _PULLI_CACHE[o_] = MSTUDIO.muster(o_, sys.modules[__name__]); PULLI[0] = o_
        globals()['pulli_anziehen'] = MSTUDIO.anziehen_voll(sys.modules[__name__])   # Ärmel mit umfärben (Max winkt/zeigt)
    kopf = kopfband(heute, special, titel)
    zeit = 0.0
    for k, s in enumerate(segmente):
        s['t0'] = zeit; zeit += s['dauer']
        bg = s['bg']
        fx = s.get('fx')
        if bg == 'auto': bg = 'hoehen'
        if bg != 'studio' and not fx and s['art'] in ('tipp', 'intro', 'outro'):   # passendes eigenes Bild zum genannten Ort / Advent
            treffer = bild_zum_text(s['text'], eigene, seed + k)
            if not treffer and s['art'] == 'intro': treffer = next((e for e in eigene if EIGEN_NAME[e].endswith('_advent') and not nur_bei_nennung(EIGEN_NAME[e])), None)
            if treffer: bg = treffer
        if bg == 'studio': fx = None   # im Studio keine Wetter-Effekte
        if fx and bg != 'schloss' or fx and s['art'] in ('tag', 'special'):
            bg = {'schnee': 'winter', 'frost': 'frost', 'nebel': 'land_nebel', 'regen': 'regen', 'schauer': 'hoehen', 'gewitter': 'gewitter', 'sturm': 'sturm', 'glatteis': 'regen'}[fx]   # Glatteis: grauer Regenhimmel + Eisweg
            passend = [e for e in eigene if EIGEN_NAME[e].startswith(fx)]   # eigenes Stimmungsbild (z. B. schnee-…, nebel-…) bevorzugen
            if passend: bg = passend[(seed + k) % len(passend)]
        elif bg != 'studio' and s['art'] == 'tag' and s.get('tag') and s['tag']['code'] in (45, 48) and any(EIGEN_NAME[e].startswith('nebel') for e in eigene):
            nb = [e for e in eigene if EIGEN_NAME[e].startswith('nebel')]; bg = nb[(seed + k) % len(nb)]   # Nebeltag
        elif WEIHNACHT[0] and bg in ('wald', 'hoehen'):   # Adventszeit: eigene Advents-Bilder oder Lichterketten-Landschaft
            adv = [e for e in eigene if EIGEN_NAME.get(e, '').endswith('_advent') and not nur_bei_nennung(EIGEN_NAME.get(e))]
            bg = adv[(k + seed) % len(adv)] if adv and k % 2 else ('advent_schnee' if lk0 == 'winter' else 'advent')
        elif pool and bg in ('wald', 'hoehen'): bg = pool[(k + seed) % len(pool)]
        s['look'], s['prop'] = FX_LOOK.get(fx, (lk0, None))
        if s['look'] == 'regen' and s['prop'] is None and fx == 'regen': s['prop'] = 'schirm'
        s['bgimg'] = bgs[bg]
        s['bg_key'] = bg
        if bg == 'studio' or MS: s['look'], s['prop'] = 'normal', None   # drinnen: kein Umziehen nach Wetter (Morgenstudio: Outfit des Tages)
        s['tafel'] = s['tafel_seq'][-1] if s.get('tafel_seq') else tafel_fuer(s, special)
        if s.get('grafiken') and s['tafel'] is not None:   # Wettergrafiken: Tafeln wechseln, während Max spricht
            gr_ = grafiken_fuer(s)
            if gr_: s['tafel_seq'] = [s['tafel']] + gr_; s['tafel_wechsel'] = True; s['grafik_t'] = grafik_zeiten(s)
        # Untertitel: Sätze, Zeit nach Zeichenanzahl verteilt
        saetze, cur = [], ''
        for teil in s['text'].replace('! ', '!|').replace('. ', '.|').replace('? ', '?|').split('|'):
            if len(cur) + len(teil) < 70: cur = (cur + ' ' + teil).strip()
            else:
                if cur: saetze.append(cur)
                cur = teil
        if cur: saetze.append(cur)
        ges = sum(len(x) for x in saetze); t = s['t0']; s['ut'] = []
        for x in saetze:
            d_ = (s['dauer'] - 0.35) * len(x) / ges
            s['ut'].append((t, t + d_, untertitel_bild(x))); t += d_
        s['partikel'] = fx
        s['bg_name'] = EIGEN_NAME.get(bg, bg)
        s['pf_zust'] = pf_zustand(fx, s['bg_name'])

    rnd = random.Random(1)
    tropfen = [(rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(14, 26)) for _ in range(110)]
    flocken = [(rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(2, 5), rnd.uniform(0, 6)) for _ in range(140)]
    blaetter = [(rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(6, 11), rnd.uniform(0, 6), rnd.choice([(200, 120, 30), (170, 70, 30), (220, 170, 40)])) for _ in range(40)]
    blitze = [rnd.uniform(0, 1) for _ in range(50)]

    ANIM = MaxAnimation(lv, rund, seed, segmente)
    erstes_intro = next((x for x in segmente if x['art'] == 'intro'), None)
    ff = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % (W, H), '-r', str(FPS), '-i', '-',
                           '-i', ton, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '27', '-pix_fmt', 'yuv420p',
                           '-c:a', 'aac', '-b:a', '96k', '-af', 'apad', '-shortest', '-movflags', '+faststart', ziel], stdin=subprocess.PIPE)
    for i in range(N):
        t = i / FPS
        s = next((x for x in segmente if x['t0'] <= t < x['t0'] + x['dauer']), segmente[-1])
        lt = t - s['t0']; p = min(1, lt / max(1, s['dauer']))
        # Hintergrund mit langsamer Kamerafahrt
        studio = s.get('bg_key') == 'studio'
        bgi = s['bgimg']; bw, bh = bgi.size
        sc = 1.0 if studio else 1.0 + 0.06 * p
        cw, ch = int(W * bh / H / sc * (H / bh) * (bh / H)), 0
        HB = H if studio or MS else PF_TOP + 36   # draußen endet das Bild genau an der Oberkante des Pflasterwegs
        cw = int(min(bw, bh * W / HB) / sc); ch = int(cw * HB / W)
        x0 = (bw - cw) // 2 if studio else int((bw - cw) * (0.15 + 0.7 * p)) if bw > cw + 10 else (bw - cw) // 2
        y0 = int((bh - ch) * 0.4) if not studio else 0
        if not studio and not MS: bgi = pf_hintergrund(bgi); y0 = bh - ch   # Bild unten anliegend: unterer Bildrand sitzt am Weg
        fr = bgi.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, HB), Image.BILINEAR).convert('RGBA')
        if studio and STUDIO_FUNKELN[0]: fr.alpha_composite(STUDIO_FUNKELN[0][int(t * 2.2) % 3])   # Lichterkette und Baum funkeln
        if not studio and not MS:   # davor der Pflasterweg
            fr2 = Image.new('RGBA', (W, H)); fr2.paste(fr, (0, 0)); fr2.paste(fr.crop((0, HB - 2, W, HB)).resize((W, H - HB)), (0, HB))
            fr = fr2; fr.alpha_composite(pflaster(s['bgimg'], s['pf_zust'], s.get('bg_name')))
        # Übergang: kurzes Einblenden aus Weiß
        if lt < 0.3 and i > 0:
            fr = Image.blend(Image.new('RGBA', (W, H), (255, 255, 255, 255)), fr, lt / 0.3)
        pk = s['partikel']
        if pk == 'sturm':    # Baum im Wind, rechts hinten
            sw = 12 * math.sin(t * 3.1) + 5 * math.sin(t * 7.3)
            bm = BAEUME[max(0, min(len(BAEUME) - 1, int(round((sw + 14) / 2))))]
            fr.alpha_composite(bm, (W - bm.width + 40, H - bm.height - 120))
        if pk == 'gewitter':  # Blitz: alle paar Sekunden kurzes Aufleuchten mit Blitzstrahl
            z = int(t / 2.7); ph = t - z * 2.7
            if blitze[z % len(blitze)] < 0.7 and ph < 0.22:
                rb = random.Random(z); bx = rb.uniform(W * 0.35, W * 0.9)
                fr = Image.blend(fr, Image.new('RGBA', (W, H), (255, 255, 240, 255)), 0.55 if ph < 0.08 else 0.2)
                pts = [(bx, 0)]
                for _ in range(7): pts.append((pts[-1][0] + rb.uniform(-45, 45), pts[-1][1] + rb.uniform(60, 110)))
                bd = ImageDraw.Draw(fr); bd.line(pts, fill=(255, 255, 200, 255), width=7); bd.line(pts, fill=(255, 255, 255, 255), width=3)
        dr = ImageDraw.Draw(fr)
        if pk == 'glatteis':   # 29.11.2026: feiner Regen, der am Boden sofort gefriert – dünne Tropfen, Eisglanz blinkt
            for (x, y, l) in tropfen[::2]:
                yy = (y + t * 750) % H; xx = (x - t * 60) % W
                dr.line([xx, yy, xx - 3, yy + l * .7], fill=(225, 238, 255, 170), width=2)
            for j_ in range(10):   # Tropfen treffen auf und gefrieren: kurzes weißes Aufblitzen am Boden
                sx = (j_ * 71 + int(t * 5) * 137) % W; sp_ = (t * 5 + j_ * 0.41) % 1
                if sp_ < .5: dr.line([sx - 9, H - 160 - j_ % 4 * 30, sx + 9, H - 160 - j_ % 4 * 30], fill=(255, 255, 255, int(230 * (1 - sp_ * 2))), width=3)
            for (x, y, r_, ph) in flocken[:25]:
                a_ = int(255 * max(0, math.sin(t * 3 + ph * 2)))
                if a_ > 80 and y > H * .55: dr.line([x - r_ * 2, y, x + r_ * 2, y], fill=(255, 255, 255, a_), width=2); dr.line([x, y - r_ * 2, x, y + r_ * 2], fill=(255, 255, 255, a_), width=2)
            fr.alpha_composite(Image.new('RGBA', (W, H), (170, 200, 240, 34))); dr = ImageDraw.Draw(fr)   # kalter, eisiger Schimmer (überblendet, nicht übermalt)
        if pk in ('regen', 'gewitter', 'sturm'):
            schraeg = 260 if pk == 'sturm' else 120
            for (x, y, l) in tropfen:
                yy = (y + t * 900) % H; xx = (x - t * schraeg) % W
                dr.line([xx, yy, xx - 5 - schraeg / 40, yy + l], fill=(200, 215, 235, 200), width=2)
            for j_, (cx_, cy_, rw_) in enumerate(PFUETZEN * 3):   # Ringe in den Pfützen
                ph_ = (t * 1.3 + j_ * 0.29) % 1; rx_ = cx_ + ((j_ * 37) % 60 - 30) * rw_ / 80
                dr.ellipse([rx_ - 18 * ph_ - 2, cy_ - 4 * ph_ - 1, rx_ + 18 * ph_ + 2, cy_ + 4 * ph_ + 1], outline=(225, 235, 248, int(170 * (1 - ph_))), width=2)
            for j_ in range(14):   # Spritzer am Boden
                sx = (j_ * 53 + int(t * 7) * 131) % W; sp_ = (t * 6 + j_ * 0.37) % 1
                dr.ellipse([sx - 6 * sp_ - 2, H - 175 - 3 * sp_, sx + 6 * sp_ + 2, H - 171 + 3 * sp_], outline=(220, 230, 245, int(200 * (1 - sp_))), width=2)
        if pk == 'sturm':    # herumwirbelnde Blätter
            for (x, y, r_, ph, c) in blaetter:
                xx = (x + t * 420) % W; yy = (y + 60 * math.sin(t * 2 + ph) + t * 40) % H
                dr.ellipse([xx - r_, yy - r_ / 2, xx + r_, yy + r_ / 2], fill=c + (230,))
        elif pk == 'frost':   # glitzernde Eiskristalle, kein Niederschlag
            for j_, (x, y, r_, ph) in enumerate(flocken[:60]):
                a_ = int(255 * max(0, math.sin(t * 3 + ph * 2)))
                if a_ > 60:
                    dr.line([x - r_ * 2, y, x + r_ * 2, y], fill=(255, 255, 255, a_), width=2)
                    dr.line([x, y - r_ * 2, x, y + r_ * 2], fill=(255, 255, 255, a_), width=2)
        elif pk == 'nebel':   # ziehende Nebelschleier
            for j_ in range(5):
                yy = 500 + j_ * 230; xx = ((t * 25 + j_ * 300) % (W + 600)) - 300
                dr.ellipse([xx - 500, yy - 90, xx + 500, yy + 90], fill=(235, 238, 242, 70))
            dr.rectangle([0, 0, W, H], fill=(230, 233, 238, 60))
        elif pk == 'schnee':
            for (x, y, r_, ph) in flocken:
                yy = (y + t * 60 * r_) % H; xx = (x + 20 * math.sin(t + ph)) % W
                dr.ellipse([xx - r_, yy - r_, xx + r_, yy + r_], fill=(255, 255, 255, 230))
        if MS and not studio:   # Morgenstudio: Wetterbild ganz eingepasst auf die LED-Wand, Effekte nur dort; bei Tafel abgedunkelt
            fx_w = pk   # 28.11.2026: kein Deko-Schneefall mehr auf Advents-Bildern – Schnee nur, wenn es laut Einstufung wirklich schneit (Kingman: verwirrt die Zuschauer)
            wb, wm, wp = MS[2].wand(s['bgimg'], fx_w, t, p, dunkel=s['tafel'] is not None); fr = MS[0].copy(); fr.paste(wb, wp, wm)
        # Tafel: im Studio auf dem Bildschirm an der Wand, sonst rechts oben, schiebt sich herein
        tafel_seit = lt; tf_alt = None
        if s.get('tafel_wechsel'):   # Wettergrafiken: Tafeln wechseln gleichmäßig über den Abschnitt
            sq_ = s['tafel_seq']
            if s.get('grafik_t'):   # synchron: jede Grafik erscheint, wenn Max über sie spricht, und bleibt bis zur nächsten
                st_ = [0.0] + s['grafik_t']
                k_ = max(i_ for i_, a_ in enumerate(st_) if lt >= a_); tafel_seit = lt - st_[k_]
            else:
                schritt_ = max(4.0, (s['dauer'] - 0.6) / len(sq_))
                erst_ = max(2.5, (s['dauer'] - 0.6) - schritt_ * (len(sq_) - 1))   # Tageskarte bekommt den Rest
                if lt < erst_: k_, tafel_seit = 0, lt
                else: k_ = min(len(sq_) - 1, 1 + int((lt - erst_) / schritt_)); tafel_seit = lt - erst_ - (k_ - 1) * schritt_
            if k_ and tafel_seit < 0.3: tf_alt = sq_[k_ - 1]
            tf_wechsel = tafel_zeigen(sq_[k_], tafel_seit - 0.3 if k_ else tafel_seit)
        if s['tafel'] is not None and (studio or MS):
            tf = s['tafel']
            sq = s.get('tafel_seq')
            if s.get('tafel_wechsel'):
                tf = tf_wechsel if tf_alt is None else tf_alt
            elif sq and s.get('seq_t'):   # zeitgesteuerte Bildfolge (Der Tag in Zahlen)
                if '_seqz' not in s: s['_seqz'] = seq_zeiten(s)
                tf = sq[max([0] + [i_ for i_, a_ in enumerate(s['_seqz']) if lt >= a_])]
            elif sq:   # die Orte erscheinen nacheinander
                schritt = max(0.55, (s['dauer'] - 1.4) / len(sq))
                tf = sq[min(len(sq) - 1, int(lt / schritt))]
            if MS and not studio:   # Morgenstudio: rechte Hälfte der LED-Wand (links steht Max davor)
                wx0, wy0, wx1, wy1 = MS[2].WAND; rfx0, rfy0, rfw, rfh = 270, wy0 + 10, wx1 - 270 - 10, wy1 - wy0 - 20
            else:
                scl = W / cw
                rx0, ry0, rx1, ry1 = STUDIO_SCREEN
                rfx0, rfy0 = (rx0 - x0) * scl, (ry0 - y0) * scl
                rfw, rfh = (rx1 - rx0) * scl, (ry1 - ry0) * scl
            fit = min(rfw / tf.width, rfh / tf.height) * 0.92
            tfr = tf.resize((max(1, int(tf.width * fit)), max(1, int(tf.height * fit))), Image.LANCZOS)
            ein = min(1, lt / 0.5)
            if s.get('tafel_wechsel'): ein = 1 - min(1, tafel_seit / 0.3) if tf_alt is not None else min(1, (tafel_seit - (0.3 if lt > 1 else 0)) / 0.3) if lt > 1 else min(1, lt / 0.5)
            ein = max(0.0, ein)
            if ein < 1: tfr = Image.blend(Image.new('RGBA', tfr.size, (0, 0, 0, 0)), tfr, ein)
            tx = int(rfx0 + (rfw - tfr.width) / 2); ty = int(rfy0 + (rfh - tfr.height) / 2)
            fr.alpha_composite(tfr, (tx, ty))
        elif s['tafel'] is not None:
            tf = s['tafel']; ein = min(1, lt / 0.45); ein = 1 - (1 - ein) ** 3
            if s.get('tafel_wechsel'):
                if tf_alt is not None:   # alte Tafel schiebt sich hinaus …
                    tf = tf_alt; ein = 1 - (tafel_seit / 0.3) ** 2
                else:                    # … die neue schiebt sich herein und baut sich auf
                    tf = tf_wechsel; e_ = tafel_seit - (0.3 if lt > 1 else 0); ein = min(1, max(0, e_) / 0.45); ein = 1 - (1 - ein) ** 3
            tx = int(W - tf.width - 24 + (1 - ein) * (tf.width + 40)); ty = 215
            fr.alpha_composite(tf, (tx, ty))
        # Moderator (links unten), Mund nach Lautstärke
        zeigt = 1 if s['tafel'] is not None and s['art'] in ('tag', 'wochenende', 'woche', 'special', 'rueckblick', 'frage') and (lt < 2.2 or s.get('tafel_wechsel') and 0.3 < tafel_seit < 1.9) else 0
        if s['art'] in ('intro', 'outro') and lt < 2.0: zeigt = 3
        elif s['art'] in ('cta', 'partner') and (lt < 1.5 or lt > s['dauer'] - 2.5): zeigt = 3
        elif s['art'] == 'tipp' and 0.6 < lt < 2.6: zeigt = 2
        zst, xoff = ANIM.schritt(i, t, s, lt, zeigt, ernst=bool(special) and s['art'] in ('special', 'tag', 'intro'), studio=studio,
                                 prop=s['prop'], erster=s is erstes_intro and i < 3 * FPS + int(s['t0'] * FPS), special=bool(special))
        mm = mods_fuer(s['look'], s['prop'], 'ms' if MS and not studio else studio).bild(**zst)
        bob = int(4 * math.sin(t * 2.2))
        if pk == 'sturm': bob += int(5 * math.sin(t * 9))   # Max wackelt im Wind
        mx, my = -20, H - mm.height - 150 + bob
        if studio: mx, my = 10, STUDIO_TISCH - int(mm.height * 0.70) + bob // 2   # Hüfte auf Tischhöhe: Max sitzt
        if MS and not studio: my = MS[2].TISCH - int(mm.height * 0.62) + bob // 2   # steht hinter dem Stehtisch
        fr.alpha_composite(mm, (mx + int(xoff), my))
        if MS and not studio:
            fr.alpha_composite(MS[1], (0, 0)); _dm, _dp = dampf(t, *MS[2].TASSE); fr.alpha_composite(_dm, _dp)
            if FLACKERN.get('ms'): _fl, _fp = FLACKERN['ms'][int(t * 9) % len(FLACKERN['ms'])]; fr.alpha_composite(_fl, _fp)   # Kerzen flackern
        if studio:
            fr.alpha_composite(STUDIO_DESK, (0, 0))
            if FLACKERN.get('studio'): _fl, _fp = FLACKERN['studio'][int(t * 9) % len(FLACKERN['studio'])]; fr.alpha_composite(_fl, _fp)   # Kerzen flackern
            if GETRAENK[0] != 'limo': _dm, _dp = dampf(t, 465, STUDIO_TISCH - 36); fr.alpha_composite(_dm, _dp)   # heißes Getränk dampft
        if pk == 'sturm' and lt < 2.4 and not MS:   # die Kappe fliegt ihm vom Kopf davon (draußen)
            q = lt / 2.4
            kp = KAPPE.rotate(-q * 540, expand=True)
            fr.alpha_composite(kp, (int(mx + 120 + q * 700), int(my + 20 - 260 * q + 300 * q * q)))
        fr.alpha_composite(kopf, (0, 0))
        # Untertitel
        for (a, b_, img) in s['ut']:
            if a <= t < b_:
                fr.alpha_composite(img, (20, H - img.height - 40)); break
        ff.stdin.write(fr.convert('RGB').tobytes())
    ff.stdin.close(); ff.wait()
    return gesamt, echt


NASS_WORTE = ('Schirm', 'nass werden', 'wird es heute nass', 'wieder Regen', 'Regen ist vor allem', 'Mit Regen müsst', 'Wenn es regnet',
              'regnet es', 'Regnet es', 'kann es nass', 'Regenjacke', 'Schauer gibt es', 'schauern', 'Schauer möglich')
TROCKEN_WORTE = ('heute trocken', 'wieder trocken', 'Es bleibt trocken', 'bleibt es trocken', 'Dabei bleibt es meist trocken')


GLAETTE_W = ('glatt', 'Glätte', 'Glatteis', 'rutschig')


def entwiederholen(segs):
    """08.12.2026 (Kingman: „Er plappert heute früh oft dasselbe“): Kontrolle über das GANZE Video, nicht nur je Abschnitt.
    - Glätte höchstens zweimal je Tag (Warnsätze mit „Achtung/Ganz wichtig“, „Kurz gesagt“ und der DWD-Hinweis bleiben immer, zählen aber mit)
    - der Fahr-Tipp beim DWD-Hinweis entfällt, wenn später eine ausführliche Glatteis-Warnung kommt
    - „auf den Höhen“ höchstens dreimal im ganzen Video
    - (fast) gleiche Sätze nur einmal"""
    import re
    schutz = tuple(a for v in GRAFIK_ANFANG.values() for a in v)
    alle = ' '.join(sg.get('text', '') for sg in segs)
    warn_spaeter = any(w in alle for w in ('Glatteisgefahr', 'Achtung, morgen früh droht Glatteis', 'Glatteis durch gefrierenden Regen'))
    glatt, hoehen, gesehen, weg = {}, 0, set(), []
    fragen, vorsatz = set(), ''   # 10.12.2026 (Kingman): Überleitungsfrage je Tag nur einmal („Was erwartet uns heute? … Was bringt der Tag heute?“)
    FRAGE = re.compile(r'^(?:So, )?(Was erwartet uns|Was bringt der Tag|Und wie wird es|Wie wird es) (heute|morgen)\?$')
    tag0 = next((sg['tag'] for sg in segs if sg.get('tag')), None)
    for sg in segs:
        tag = (sg.get('tag') or tag0 or {}).get('datum'); neu = []
        for x in re.split(r'(?<=[.!?])\s+', sg.get('text', '').strip()):
            if not x: continue
            fm = FRAGE.match(x)
            if fm:
                if fm.group(2) in fragen: weg.append(x); vorsatz = fm.group(2).capitalize() + ': '; continue
                fragen.add(fm.group(2))
            if vorsatz: x = vorsatz + x; vorsatz = ''
            k = re.sub(r'\W+', ' ', x.lower()).strip()[:60]
            fest = x.startswith(schutz) or x.startswith('Kurz gesagt') or 'Deutsche Wetterdienst' in x or 'Deutschen Wetterdienst' in x
            warnung = any(w in x for w in ('Achtung', 'Ganz wichtig', 'Vorsicht'))
            if x.startswith('Also: vorsichtig fahren') and warn_spaeter and sg.get('art') == 'intro': weg.append(x); continue
            if k in gesehen and not fest: weg.append(x); continue
            ist_glatt = any(w in x for w in GLAETTE_W)
            if ist_glatt:
                n = glatt.get(tag, 0)
                if n >= 2 and not (fest or warnung): weg.append(x); continue
                glatt[tag] = n + 1
            if 'auf den höhen' in x.lower():
                if hoehen >= 3 and not (fest or warnung or 'Schnee' in x): weg.append(x); continue
                hoehen += 1
            gesehen.add(k); neu.append(x)
        sg['text'] = ' '.join(neu)
    if weg: print('Wiederholungen gestrichen:\n  ' + '\n  '.join(weg))
    return weg


def pruefen(segs):
    """Selbstkontrolle vor dem Rendern: Passt jeder Satz über Regen, Nebel, Glätte und Kaltluft zur Einstufung des Tages?
    Widersprüchliche Sätze werden entfernt (Grafik-Sätze bleiben, damit die Tafeln stimmen), dazu eine Push-Nachricht."""
    import re
    fehler = []
    for sg in segs:
        d = sg.get('tag')
        if not d or sg.get('art') == 'rueckblick': continue
        schutz = tuple(a for v in GRAFIK_ANFANG.values() for a in v)
        saetze = re.split(r'(?<=[.!?])\s+', sg['text']); neu = []; d0 = d
        for x in saetze:
            d = sg['kurz_tag'] if sg.get('kurz_tag') and x.startswith('Kurz gesagt') else d0   # Merksatz gehört zu morgen (02.12.2026)
            sf = stufe(d); L = lage(d); schnee_ = (d.get('hoch') or {}).get('schnee') or d.get('schnee', 0) >= 0.5 or wort_tag(d) == 'Schnee'
            falsch_w = ('Nebel' in x and L['nebel'] == 'keiner' and d['code'] not in (45, 48)) \
                       or (any(w_ in x for w_ in ('glatt', 'Glätte', 'Glatteis', 'rutschig')) and L['glaette'] == 'keine' and L['glaette_hoch'] == 'keine' and not schnee_) \
                       or ('Glatteis' in x and L['glaette'] != 'glatteis') \
                       or ('Tälern kälter' in x or 'Kaltluft' in x or 'kalte Luft in den Tälern' in x) and not L['kaltluft']
            if falsch_w and not x.startswith(schutz): fehler.append('%s (Nebel/Glätte): „%s“' % (d['datum'], x)); continue
            falsch = (sf in ('trocken', 'vereinzelt') and any(w_ in x for w_ in NASS_WORTE) and not ('vereinzelt' in x or 'einzelner Schauer' in x or 'kurzer Schauer' in x)) \
                     or (sf == 'trocken' and 'Schauer' in x) \
                     or (sf in ('schauer', 'regen', 'gewitter') and any(w_ in x for w_ in TROCKEN_WORTE))
            if falsch and not x.startswith(schutz): fehler.append('%s (%s): „%s“' % (d['datum'], sf, x))
            else: neu.append(x)
        sg['text'] = ' '.join(neu)
    if fehler:
        print('Selbstkontrolle – entfernt:\n  ' + '\n  '.join(fehler))
        topic = os.environ.get('NTFY_TOPIC')
        if topic:
            try:
                import urllib.request
                urllib.request.urlopen(urllib.request.Request('https://ntfy.sh/' + topic, data=('Max-Video: %d widersprüchliche(r) Satz/Sätze (Regen, Nebel, Glätte) entfernt – Video kommt trotzdem.\n' % len(fehler)
                                                                                            + '\n'.join(fehler))[:3000].encode('utf-8'),
                                                              headers={'Title': 'Max: Selbstkontrolle', 'Tags': 'umbrella'}), timeout=15)
            except Exception as e: print('Push nicht möglich:', e)
    return fehler


def main():
    daten = json.load(open(os.path.join(FB, 'daten.json'), encoding='utf-8'))
    days = [dict(d, datum=dt.date.fromisoformat(d['datum'])) for d in daten['tage']]
    for i in range(1, len(days)): days[i]['boe_vor'] = days[i - 1].get('boe'); days[i]['tmax_vor'] = days[i - 1].get('tmax')   # „Wind frischt auf / lässt nach“, Temperatursturz (07.12.2026)
    # Videos = Odenwald-Wetter: Talwerte aus der Modellmischung für Breuberg, Höchst, Bad König, Michelstadt (wie die Odenwald-Vorhersage der Website)
    for d in days:
        T = d.get('tal')
        if T: d.update(tmax=T['tmax'], tmin=T['tmin'], code=T['code']); d.setdefault('frost_min', T.get('tmin_kalt', T['tmin']))
    test_gl = '--test-glatteis' in sys.argv   # 29.11.2026: Vorschau Special bei Glatteis (gefrierender Regen)
    test = '--test-gewitter' in sys.argv or test_gl   # Vorschau: Special bei extremem Gewitter (nicht posten, eigene Datei)
    if test_gl:
        daten['warn'] = ['Amtliche UNWETTERWARNUNG vor GLATTEIS']; daten['warn_stufe'] = {daten['warn'][0]: 3}
        _n = dt.datetime.now(ZoneInfo('Europe/Berlin')).replace(minute=0, second=0, microsecond=0)
        daten['warn_info'] = {daten['warn'][0]: dict(von=(_n + dt.timedelta(hours=1)).isoformat(), bis=(_n + dt.timedelta(hours=12)).isoformat(), gebiet='ganzer Odenwaldkreis',
            text='Es tritt gefrierender Regen mit Glatteis auf. Es besteht erhebliche Glättegefahr.',
            rat='Verzichten Sie auf nicht notwendige Fahrten! Passen Sie Ihr Verhalten im Straßenverkehr an. Achten Sie besonders auf Fußwegen auf Glätte!')}
        sys.argv.append('--special')
    elif test:
        daten['warn'] = ['Amtliche UNWETTERWARNUNG vor EXTREMEM GEWITTER']; daten['warn_stufe'] = {daten['warn'][0]: 4}
        _n = dt.datetime.now(ZoneInfo('Europe/Berlin')).replace(minute=0, second=0, microsecond=0)
        daten['warn_info'] = {daten['warn'][0]: dict(von=(_n + dt.timedelta(hours=1)).isoformat(), bis=(_n + dt.timedelta(hours=6)).isoformat(), gebiet='ganzer Odenwaldkreis',
            text='Es treten extrem heftige Gewitter auf. Dabei gibt es extreme Orkanböen um 140 km/h, extrem heftigen Starkregen um 60 l/m² in kurzer Zeit sowie großen Hagel um 5 cm.',
            rat='Schließen Sie alle Fenster und Türen! Sichern Sie Gegenstände im Freien! Halten Sie Abstand von Gebäuden, Bäumen, Gerüsten und Hochspannungsleitungen. Vermeiden Sie den Aufenthalt im Freien!')}
        sys.argv.append('--special')
    roh = list(daten.get('warn') or []); stufe_von = daten.get('warn_stufe') or {}
    schoen = lambda x: ' '.join(w_.capitalize() if w_.isupper() and len(w_) > 2 else w_ for w_ in x.split())
    if '--unwetter' in sys.argv:   # Viertelstunden-Lauf: nur Unwetter (Stufe 3/4)
        roh = [r for r in roh if stufe_von.get(r, 0) >= 3]
    warn = [schoen(x) for x in roh]
    heute = days[0]['datum']
    nur_special = '--special' in sys.argv
    if nur_special and not test:
        # 17.11.2026 (Kingmans Wunsch): Specials gibt es nur noch ab DWD-Stufe 3 und nur als reines Warnvideo – kein Wetterbericht.
        # Warnungen der Stufe 1/2, Schnee, Sturm, Hitze usw. lösen kein Special mehr aus (vorher mittags/nachmittags mit Tageswetter).
        roh = [r for r in roh if stufe_von.get(r, 0) >= 3]; warn = [schoen(x) for x in roh]
        if not roh:
            print('Keine Warnung ab Stufe 3 – kein Special.'); return
    if nur_special and not test and '--unwetter' not in sys.argv:
        # Mittags/Nachmittags: nur wenn eine NEUE Warnung dazukommt
        alt = []
        for n in ('wetter.json', 'special.json'):
            try:
                j = json.load(open(os.path.join(FB, n), encoding='utf-8'))
                if j.get('datum') == heute.isoformat(): alt += j.get('warn', [])
            except Exception: pass
        neu = [w for w in warn if w not in alt]
        if not neu:
            print('Keine neue Warnung – kein Special.'); return
    wochen = '--woche' in sys.argv
    abends = '--abend' in sys.argv   # Abendvideo aus dem Studio (eigene Datei, kommt als „abends“ auch in die Videothek)
    if nur_special and daten.get('warn_info') is not None and any(stufe_von.get(r, 0) >= 3 for r in roh):
        roh = [r for r in roh if stufe_von.get(r, 0) >= 3]; warn = [schoen(x) for x in roh]
    WARN_DATEN[0] = (roh, stufe_von, daten.get('warn_info') or {})
    segs = skript_unwetter(warn, roh, daten.get('warn_info') or {}, heute) if nur_special and roh and stufe_von.get(roh[0], 0) >= 3 else \
        skript_abend(days, warn, heute, daten.get('orte') or {}) if abends else skript_woche(days, warn, heute) if wochen else skript(days, warn, heute, nur_special)
    entwiederholen(segs)   # 08.12.2026: Wiederholungen über das ganze Video
    pruefen(segs)
    special = nur_special   # das Morgenvideo ist immer das normale Video
    name = 'abendvideo' if abends else ('special-test' if test else 'special') if nur_special else 'woche' if wochen else 'wetter'
    stufe = max([stufe_von.get(r, 0) for r in roh] or [0])
    ziel = os.path.join(FB, name + '.mp4')
    # 18.11.2026: Morgenvideo aus dem Morgenmagazin-Studio (Specials bleiben vorerst draußen). Live erst nach Kingmans OK:
    # bis dahin nur bei Probe-Videos (PROBE=1); eingeschaltet wird es mit der Datei data/morgenstudio.an
    MORGEN_STUDIO[0] = name == 'wetter' and (os.environ.get('PROBE') == '1' or os.path.exists(os.path.join(ROOT, 'data', 'morgenstudio.an')))
    gesamt, echt = baue(segs, heute, ziel, special, titel='WOCHENAUSBLICK' if wochen else 'ODENWALD AM ABEND' if abends else None)
    if abends: feed_fassung(ziel)
    text = ' '.join(s['text'] for s in segs)
    tipps_speichern()
    if nur_special and roh and stufe >= 3:   # Story-Bild zum Unwetter-Special (15.11.2026)
        try:
            import uw_story; uw_story.bauen(roh, daten.get('warn_info') or {}, stufe, heute, os.path.join(FB, name + '-story.jpg'))
        except Exception as e: print('Unwetter-Story nicht gebaut:', e)
    json.dump({'erstellt': dt.datetime.now().astimezone().isoformat(timespec='minutes'), 'datum': heute.isoformat(),
               'special': special, 'warn': warn, 'warn_roh': roh, 'stufe': stufe, 'autopost': bool(special and stufe >= 3 and not test),
               'probe': os.environ.get('PROBE') == '1',   # von Hand neu erstellt (video-neu.yml) – Abendvideo/Wochenausblick werden so nie gepostet (18.11.2026)
               'dauer': round(gesamt, 1), 'stimme': echt, 'skript': text, 'frage': FRAGE[0],
               **({'zeilen': next((x['zeilen'] for x in segs if x['art'] == 'woche'), [])} if wochen else {})},
              open(os.path.join(FB, name + '.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    if not test: archiv(name, heute, special, warn, gesamt)
    if name in ('abendvideo', 'woche') and not test and os.environ.get('PROBE') != '1' and len(days) > 1:
        odw_treffer_merken(days[1], name)   # 02.12.2026: Max' Odenwald-Vorhersage für morgen festhalten (Trefferquote Odenwald)
    print('Video fertig: %s (%.0f s)\n%s' % (ziel, gesamt, text))


def odw_treffer_merken(d, name):
    """Trefferquote Odenwald (02.12.2026, Kingman): genau die Werte, die Max im Abendvideo bzw. Wochenausblick für morgen nennt –
    Täler (Höchst-/Tiefstwert), Höhen (Oberzent, Mossautal), Niederschlag, Böen -> fb/treffer-odenwald.json.
    Der letzte gepostete Lauf vor dem Tag zählt (Probe-Videos nicht). Gemessen wird in odw_treffer.py (data/odenwald-ist.json)."""
    p = os.path.join(FB, 'treffer-odenwald.json')
    try: T = json.load(open(p, encoding='utf-8'))
    except Exception: T = {}
    h = d.get('hoch') or {}
    rnd = lambda x: None if x is None else round(x)
    try:
        # Trefferquote misst Kalendertage (0–24 Uhr) -> dafür den Kalendertag-Tiefstwert merken (seit 04.12.2026 tmin_tag)
        T[d['datum'].isoformat()] = {'tal_max': rnd(d['tmax']), 'tal_min': rnd(d.get('tmin_tag', d['tmin'])), 'hoch_max': rnd(h.get('tmax')), 'hoch_min': rnd(h.get('tmin_tag', h.get('tmin'))),
                                     'regen': round(d.get('regen') or 0, 1), 'rp': d.get('rp'), 'boe': rnd(d.get('boe')), 'video': name,
                                     'am': dt.datetime.now(ZoneInfo('Europe/Berlin')).isoformat(timespec='minutes')}
        grenze = (d['datum'] - dt.timedelta(days=90)).isoformat()
        json.dump({k: T[k] for k in sorted(T) if k >= grenze}, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
        print('Odenwald-Vorhersage für die Trefferquote gemerkt:', d['datum'])
    except Exception as e: print('Odenwald-Trefferquote nicht gemerkt:', e)


def feed_fassung(quelle):
    """Zweite Fassung im Format 4:5 (1080x1350) für den Instagram-Feed: das Hochkant-Video mittig,
    links und rechts Holzfarbe wie der Studiotisch. Hochkant (9:16) nimmt Instagram nur als Reel an."""
    ziel = quelle.replace('.mp4', '-feed.mp4')
    try:
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', quelle,
                        '-vf', 'scale=760:1350,pad=1080:1350:160:0:color=0x4A3422', '-c:v', 'libx264', '-preset', 'veryfast',
                        '-crf', '27', '-pix_fmt', 'yuv420p', '-c:a', 'copy', '-movflags', '+faststart', ziel], check=True)
        print('Feed-Fassung (4:5): %s' % ziel)
    except Exception as e:
        print('Feed-Fassung nicht möglich:', e)


ARCHIV_REIHE = {'morgen': '06:30', 'special': '12:00', 'monat': '15:00', 'abend': '19:00', 'woche': '20:00'}   # Ersatz-Uhrzeit für ältere Einträge


def archiv_art(e):
    n = e['datei']
    return e.get('art') or ('special' if '-special' in n else 'woche' if '-woche' in n else 'abend' if '-abend' in n else 'monat' if '-monat' in n else 'morgen')


def archiv_sortierung(e):
    """Neuestes zuerst: nach Datum, dann nach Erstellzeit (oder Tagesablauf morgens → Special → abends → Wochenausblick)."""
    return (e['datum'], e.get('erstellt', '')[11:16] or ARCHIV_REIHE.get(archiv_art(e), '06:30'))


def archiv(name, heute, special, warn, gesamt, tage=7):
    """Videothek: Kopie + Vorschaubild nach fb/archiv/, alles älter als 7 Tage wird gelöscht.
    Probe-Videos („Video neu erstellen (ohne Posten)“, video-neu.yml setzt PROBE=1) kommen seit 18.11.2026 NICHT in die
    Videothek – sie werden stattdessen in Google Drive abgelegt (drive_ablage.py --probe)."""
    if os.environ.get('PROBE') == '1':
        print('Probe-Video: nicht in die Videothek (Ablage in Google Drive unter Probevideos).'); return
    import shutil
    ad = os.path.join(FB, 'archiv'); os.makedirs(ad, exist_ok=True)
    art_ = {'special': 'special', 'woche': 'woche', 'abendvideo': 'abend', 'monat': 'monat'}.get(name, 'morgen')
    datei = heute.isoformat() + ('' if art_ == 'morgen' else '-' + art_) + '.mp4'
    # Seit 18.11.2026: ein schon gepostetes Video bleibt in der Videothek, wie es gepostet wurde – ein späterer Neubau
    # (z. B. nach einer Code-Änderung) überschreibt es nicht mehr.
    merk = {'morgen': 'video', 'abend': 'abend', 'woche': 'woche'}.get(art_)
    try: gep = json.load(open(os.path.join(FB, 'gepostet.json'), encoding='utf-8'))
    except Exception: gep = {}
    if merk and gep.get(merk) == heute.isoformat() and os.path.exists(os.path.join(ad, datei.replace('.mp4', '.jpg'))):
        print('Videothek: %s ist heute schon gepostet – die gepostete Fassung bleibt.' % datei); return
    # 19.12.2026 (Kingman, Speicher): KEINE Videokopie mehr – die Videothek spielt die Videos von YouTube; nur das Vorschaubild (größer für den Player)
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-ss', '3', '-i', os.path.join(FB, name + '.mp4'), '-frames:v', '1', '-vf', 'scale=540:-2', '-q:v', '5',
                    os.path.join(ad, datei.replace('.mp4', '.jpg'))], check=False)
    lp = os.path.join(ad, 'liste.json')
    try: liste = json.load(open(lp, encoding='utf-8'))
    except Exception: liste = []
    liste = [e for e in liste if e['datei'] != datei]
    liste.append({'datum': heute.isoformat(), 'datei': datei, 'art': art_, 'erstellt': dt.datetime.now().astimezone().isoformat(timespec='minutes'),
                  'special': special, 'warn': warn, 'dauer': round(gesamt, 1)})
    grenze = (heute - dt.timedelta(days=tage - 1)).isoformat()
    for e in [e for e in liste if e['datum'] < grenze]:
        for x in (e['datei'], e['datei'].replace('.mp4', '.jpg')):
            try: os.remove(os.path.join(ad, x))
            except OSError: pass
    for f in glob.glob(os.path.join(ad, '*.mp4')) + glob.glob(os.path.join(ad, '*.jpg')):  # Reste aufräumen
        if os.path.basename(f)[:10] < grenze: os.remove(f)
    liste = sorted([e for e in liste if e['datum'] >= grenze], key=archiv_sortierung, reverse=True)
    json.dump(liste, open(lp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
