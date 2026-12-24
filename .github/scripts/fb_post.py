#!/usr/bin/env python3
"""Erstellt jeden Morgen das Facebook-Vorhersagebild + Text für die Private Wetterstation Bad König.
Ausgabe: fb/post.txt, fb/post.json (Tagesbild post.jpg seit 15.11.2026 entfallen)
Quellen: Präzisions-Vorhersage wie auf der Website (0–48 h DWD ICON-D2 + MOSMIX, lernende Korrektur mit Messwerten der Station IBADKN33), danach DWD ICON (Open-Meteo),
amtliche Warnungen des DWD (Bright Sky)."""
import json, os, re, sys, math, statistics, time, textwrap, urllib.request, datetime as dt
import subprocess
import om_weg   # 24.12.2026: Open-Meteo zuerst über Cloudflare
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont


# --- Sicherung: Texte passen immer ins Bild (gilt für alle Tafeln, Grafiken und Facebook-Bilder) ---
# Ragt ein Text links oder rechts aus dem Bild, wird die Schrift schrittweise verkleinert, bis er mit Rand hineinpasst.
_PIL_TEXT = ImageDraw.ImageDraw.text
def _text_passend(self, xy, text, fill=None, font=None, anchor=None, *a, **k):
    try:
        if font is not None and hasattr(font, 'font_variant') and isinstance(text, str) and '\n' not in text:
            W_ = self.im.size[0]; rand = 6; sw = k.get('stroke_width', 0)
            bb = self.textbbox(xy, text, font=font, anchor=anchor, stroke_width=sw)
            n = font.size
            while (bb[0] < rand or bb[2] > W_ - rand) and n > 10 and bb[2] - bb[0] > 0:
                n -= 1; font = font.font_variant(size=n)
                bb = self.textbbox(xy, text, font=font, anchor=anchor, stroke_width=sw)
                if anchor in (None, 'la', 'ls', 'lt', 'lm', 'lb') and bb[0] < rand: break   # linksbündig: nur rechts kürzen
    except Exception:
        pass
    return _PIL_TEXT(self, xy, text, fill, font, anchor, *a, **k)
ImageDraw.ImageDraw.text = _text_passend

LAT, LON = 49.750, 9.017
STATION, WU_KEY = 'IBADKN33', '43a8f308d89b471ba8f308d89b671b69'
TZ = ZoneInfo('Europe/Berlin')
OUT = os.path.join(os.path.dirname(__file__), '..', '..', 'fb')
DEMO = '--demo' in sys.argv
# Odenwaldkreis: Täler = Station Bad König (an die Messwerte angepasst), Höhen = Mischung der Modelle für die Höhe des Ortes
HOEHEN = [('Oberzent', 49.567, 8.976, 430), ('Mossautal', 49.667, 8.937, 380)]
TAELER = [('Breuberg', 49.818, 9.040, 160), ('Höchst', 49.799, 8.994, 170), ('Bad König', 49.743, 9.006, 185), ('Michelstadt', 49.678, 9.004, 208)]
# 19.11.2026 (Kingman): ab 25.11.2026, wenn ihre Lernkurve greift, zählen Brombachtal und Reichelsheim mit zu den Tälern (wie die Vorhersage-Karte der Website)
if dt.date.today() >= dt.date(2026, 11, 25): TAELER = TAELER + [('Brombachtal', 49.733, 8.945, 250), ('Reichelsheim', 49.713, 8.838, 215)]
KREIS_PUNKTE = [(LAT, LON), (49.567, 8.976), (49.678, 9.004)]   # Bad König, Oberzent, Michelstadt
MODELLE = ('icon_d2', 'meteofrance_arome_france_hd', 'ecmwf_ifs025', 'icon_eu', 'icon_global', 'ecmwf_aifs025_single', 'ukmo_seamless')   # 19.12.2026: + ICON global, ECMWF-KI (AIFS), UKMO für ab übermorgen
TAGE = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']
MONATE = ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember']


# ---------- Open-Meteo-Reserve (15.11.2026) ----------
# Jede erfolgreiche Open-Meteo-Antwort wird als Reserve gespeichert (GitHub-Cache, Ordner .om-reserve);
# der Viertelstunden-Lauf frischt sie stündlich auf (--reserve). Fällt Open-Meteo aus, nimmt der Bau die Reserve:
# Morgenvideo bis 6 h alt, Mittag/Abend/Wochenausblick nur bis 2 h alt – ältere Daten werden nie gepostet.
OM_RESERVE = os.path.join(OUT, '..', '.om-reserve', 'reserve.json')
OM_GEAENDERT = '/tmp/om-reserve-geaendert'
WARN_INFO = {}     # Warntext -> Zeitraum, DWD-Beschreibung und DWD-Verhaltenstipps (15.11.2026)
WARN_STUFE = {}    # Warntext -> DWD-Stufe 1–4 (für Unwetter-Specials, 15.11.2026)
def warn_zeilen(warn, n):
    """Zeilen „🚨 DWD: …“ einheitlich wie in Max' Videos (warn_einheit.py, 17.11.2026); bei Fehler wie bisher die DWD-Überschriften."""
    try:
        import warn_einheit
        return warn_einheit.zeilen(warn, WARN_STUFE, WARN_INFO, n) or list(warn[:n])
    except Exception as e:
        print('Warn-Zeilen einheitlich nicht möglich:', e); return list(warn[:n])
OM_AUS = []        # Open-Meteo in diesem Lauf schon als ausgefallen erkannt -> nicht jede Adresse lange wiederholen
BS_AUS = []        # 14.12.2026: dasselbe für Bright Sky – sonst hängt der Lauf (12 Gemeinden × 5 Versuche mit Pausen)
OM_GENUTZT = []    # Zeitstempel der benutzten Reserve (für die Push-Nachricht)


def reserve_lesen():
    try: return json.load(open(OM_RESERVE, encoding='utf-8'))
    except Exception: return {}


def reserve_merken(url, daten):
    R = reserve_lesen()
    R[url] = {'zeit': dt.datetime.now(TZ).isoformat(timespec='minutes'), 'daten': daten}
    grenze = dt.datetime.now(TZ) - dt.timedelta(days=2)   # nicht mehr gebrauchte Adressen nach 2 Tagen löschen
    R = {k: v for k, v in R.items() if dt.datetime.fromisoformat(v['zeit']) > grenze}
    os.makedirs(os.path.dirname(OM_RESERVE), exist_ok=True)
    json.dump(R, open(OM_RESERVE, 'w', encoding='utf-8'))
    open(OM_GEAENDERT, 'w').close()


def reserve_grenze():
    # 20.12.2026 (Kingman): Daten vor einem Post höchstens 30 Minuten alt – ältere Reserve nicht mehr nehmen,
    # stattdessen springt der DWD ein (om_ersatz.py). Vorher: morgens 6 h, sonst 2 h.
    return 0.5


def reserve_push(zeit, alter):
    if OM_GENUTZT: return
    OM_GENUTZT.append(zeit)
    topic = os.environ.get('NTFY_TOPIC')
    if not topic: return
    try:
        urllib.request.urlopen(urllib.request.Request('https://ntfy.sh/' + topic, data=(
            'Open-Meteo war nicht erreichbar. Der Beitrag wurde mit den Reserve-Daten von %s Uhr gebaut (%.1f h alt) und kommt trotzdem.'
            % (zeit[11:16], alter)).encode('utf-8'), headers={
            'Title': 'Wetterdaten aus der Reserve'.encode('utf-8').decode('latin-1'), 'Tags': 'floppy_disk'}), timeout=20).read()
    except Exception as e: print('Reserve-Push fehlgeschlagen:', e)


def get(url):
    try:   # 19.11.2026: eigene Station aus eigenen Daten statt WU
        from eigene_daten import ersatz
        e = ersatz(url)
        if e is not None: return e
    except ImportError: pass
    req = urllib.request.Request(url, headers={'User-Agent': 'wetter-badkoenig.de facebook-bot'})
    om = 'api.open-meteo.com' in url
    bs = 'api.brightsky.dev' in url
    versuche = 1 if ((om and OM_AUS) or (bs and BS_AUS)) else (2 if bs else 5)
    for versuch in range(versuche):
        try:
            with urllib.request.urlopen(req, timeout=20 if ((om and OM_AUS) or bs) else 45) as r:
                daten = json.loads(r.read().decode())
            if om:
                try: reserve_merken(url, daten)
                except Exception as e: print('Reserve nicht gespeichert:', e)
            return daten
        except Exception as e:
            # 18.11.2026: Weather Underground gesperrt/gedrosselt (401/403/429) -> sofort aufgeben, Wiederholen verlängert nur die Sperre
            if 'api.weather.com' in url and getattr(e, 'code', None) in (401, 403, 429):
                print('WU-Schlüssel gesperrt/gedrosselt (%s) – kein neuer Versuch.' % e, flush=True); raise
            if versuch == versuche - 1:
                if bs: BS_AUS.append(1)
                if om:
                    OM_AUS.append(1)
                    E_ = reserve_lesen().get(url)
                    if E_:
                        alter = (dt.datetime.now(TZ) - dt.datetime.fromisoformat(E_['zeit'])).total_seconds() / 3600
                        if alter <= reserve_grenze():
                            print('Open-Meteo nicht erreichbar (%s) – nehme Reserve von %s (%.1f h alt).' % (e, E_['zeit'], alter), flush=True)
                            reserve_push(E_['zeit'], alter)
                            return E_['daten']
                        print('Reserve ist %.1f h alt – zu alt, wird nicht verwendet.' % alter)
                    else:
                        print('Keine Reserve für diese Abfrage vorhanden.')
                    # 20.12.2026 (Kingman): Ausfallschutz – frische Daten vom DWD (Bright Sky) im Open-Meteo-Format
                    try:
                        import om_ersatz
                        daten = om_ersatz.laden(url)
                        print('Open-Meteo nicht erreichbar (%s) – nehme frische DWD-Daten (Ausfallschutz).' % e, flush=True)
                        om_ersatz.push_einmal()
                        return daten
                    except Exception as e2:
                        print('DWD-Ausfallschutz nicht möglich:', e2)
                raise
            warte = 5 if bs else 20 * (versuch + 1)
            print('Abruf fehlgeschlagen (%s) – neuer Versuch in %s s' % (e, warte), flush=True)
            time.sleep(warte)


def reserve_auffrischen():
    """Viertelstunden-Lauf: alle gemerkten Open-Meteo-Abfragen höchstens einmal pro Stunde neu holen."""
    R = reserve_lesen()
    if not R: print('Noch keine Reserve – sie entsteht beim nächsten Beitrags-Bau.'); return
    jetzt = dt.datetime.now(TZ); neu = 0
    for url, E_ in R.items():
        if (jetzt - dt.datetime.fromisoformat(E_['zeit'])).total_seconds() < 50 * 60: continue
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'wetter-badkoenig.de reserve'}), timeout=45) as r:
                reserve_merken(url, json.loads(r.read().decode())); neu += 1
        except Exception as e:
            print('Reserve-Abruf fehlgeschlagen:', e); break   # Open-Meteo gerade weg -> beim nächsten Lauf wieder versuchen
    print('Open-Meteo-Reserve: %d von %d Abfragen aufgefrischt.' % (neu, len(R)))


# ---------- Daten ----------
def load():
    om = get('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&models=icon_seamless'
             '&hourly=temperature_2m,weather_code,precipitation_probability,cloud_cover,wind_speed_10m,precipitation,wind_gusts_10m,relative_humidity_2m,shortwave_radiation&past_days=5&forecast_days=8'
             '&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,'
             'precipitation_probability_max,wind_gusts_10m_max,sunshine_duration,snowfall_sum&timezone=Europe%%2FBerlin' % (LAT, LON))
    # Stationskorrektur: Median-Abweichung Station – Modell der letzten Tage (Tag/Nacht getrennt)
    bias = {'tag': 0.0, 'nacht': 0.0}
    try:
        st = get('https://api.weather.com/v2/pws/observations/hourly/7day?stationId=%s&format=json&units=m&apiKey=%s'
                 % (STATION, WU_KEY)).get('observations') or []
        idx = {t: i for i, t in enumerate(om['hourly']['time'])}
        d, n = [], []
        for o in st:
            t = dt.datetime.fromtimestamp(o['epoch'], TZ).replace(minute=0).strftime('%Y-%m-%dT%H:00')
            i = idx.get(t); v = (o.get('metric') or {}).get('tempAvg')
            if i is None or v is None or om['hourly']['temperature_2m'][i] is None: continue
            h = int(t[11:13]); diff = v - om['hourly']['temperature_2m'][i]
            (d if 9 <= h <= 18 else n).append(diff)
        if len(d) >= 8: bias['tag'] = max(-3, min(3, statistics.median(d)))
        if len(n) >= 8: bias['nacht'] = max(-3, min(3, statistics.median(n)))
    except Exception as e:
        print('Stationskorrektur nicht möglich:', e)
        st = []
    nah, wf = praezision(om, st)
    stunden = korrigierte_stunden(om, st, nah)
    warn = []
    try:
        sys.path.insert(0, os.path.dirname(__file__))
        import kreis   # Warnungen für alle Gemeinden des Odenwaldkreises
        for a in kreis.warnungen(get):
            if a.get('severity') in ('moderate', 'severe', 'extreme') or a.get('event_de'):
                w_ = a.get('headline_de') or a.get('event_de')
                if a.get('gebiet') and a['gebiet'] != 'ganzer Odenwaldkreis': w_ += ' für ' + a['gebiet']   # für wen sie gilt
                if w_ not in warn: warn.append(w_)
                WARN_INFO.setdefault(w_, dict(von=a.get('onset'), bis=a.get('expires'), text=a.get('description_de') or '', rat=a.get('instruction_de') or '', gebiet=a.get('gebiet') or ''))
                WARN_STUFE[w_] = max(WARN_STUFE.get(w_, 0), {'minor': 1, 'moderate': 2, 'severe': 3, 'extreme': 4}.get(a.get('severity'), 1))
    except Exception as e:
        print('Warnungen nicht abrufbar:', e)
    today = dt.datetime.now(TZ).date().isoformat()
    D = om['daily']; i0 = D['time'].index(today)
    days = []
    Hh = om['hourly']
    for i in range(i0, min(i0 + LOAD_TAGE, len(D['time']))):   # 13.12.2026: LOAD_TAGE (Wochenprognose braucht 8 Tage)
        def teil(a, b, _d=D['time'][i]):
            v = [Hh['precipitation_probability'][k] or 0 for k, t in enumerate(Hh['time']) if t[:10] == _d and a <= int(t[11:13]) < b]
            return max(v) if v else 0
        days.append(dict(
            datum=dt.date.fromisoformat(D['time'][i]),
            code=(2 if D['weather_code'][i] == 3 and (D['sunshine_duration'][i] or 0) >= 4 * 3600 else 1 if D['weather_code'][i] in (2, 3) and (D['sunshine_duration'][i] or 0) >= 7 * 3600 else D['weather_code'][i]),
            tmax=round(max(stunden[D['time'][i]]) if stunden.get(D['time'][i]) else D['temperature_2m_max'][i] + bias['tag']),
            tmin=round(min(stunden[D['time'][i]]) if stunden.get(D['time'][i]) else D['temperature_2m_min'][i] + bias['nacht']),
            regen=tagwert(nah, D['time'][i], 'regen', sum, D['precipitation_sum'][i] or 0),
            rp=D['precipitation_probability_max'][i] or 0,
            boe=tagwert(nah, D['time'][i], 'boe', max, D['wind_gusts_10m_max'][i] or 0),   # ohne Windfaktor (15.11.2026): Sensor 2 m im Tal
            sonne=(D['sunshine_duration'][i] or 0) / 3600,
            schnee=D['snowfall_sum'][i] or 0, rp_vm=teil(6, 12), rp_nm=teil(12, 18), rp_ab=teil(18, 24)))
        # Nacht vor diesem Tag (Vortag 20 Uhr bis 8 Uhr): Wolken und Wind – Bodenfrost nur bei klar + windstill
        _vt = (dt.date.fromisoformat(D['time'][i]) - dt.timedelta(days=1)).isoformat()
        _nk = [k for k, t in enumerate(Hh['time']) if (t[:10] == _vt and int(t[11:13]) >= 20) or (t[:10] == D['time'][i] and int(t[11:13]) < 8)]
        _c = [Hh['cloud_cover'][k] for k in _nk if Hh['cloud_cover'][k] is not None]
        _w = [Hh['wind_speed_10m'][k] for k in _nk if Hh['wind_speed_10m'][k] is not None]
        days[-1]['nacht_klar'] = bool(_c) and sum(_c) / len(_c) <= 30 and (not _w or sum(_w) / len(_w) <= 10)
        days[-1]['nacht_ruhig'] = bool(_c) and sum(_c) / len(_c) < 70 and (not _w or sum(_w) / len(_w) <= 15)   # 19.12.2026: keine dichten Wolken, kein Wind
        # 22.11.2026: Hitzestress – höchster geschätzter WBGT des Tages (9–19 Uhr), gleiche Rechnung wie die Website
        try:
            _tk = [k for k, t in enumerate(Hh['time']) if t[:10] == D['time'][i] and 9 <= int(t[11:13]) <= 19]
            _wb = [wbgt(Hh['temperature_2m'][k], Hh['relative_humidity_2m'][k], Hh['shortwave_radiation'][k], Hh['wind_speed_10m'][k]) for k in _tk]
            _wb = [x for x in _wb if x is not None]
            days[-1]['wbgt'] = round(max(_wb), 1) if _wb else None
        except Exception: days[-1]['wbgt'] = None
        # Abgleich: Wettersymbol „Regen/Niesel/Schauer“, aber laut Präzisions-Vorhersage kaum Regen → kein Regen
        t_ = days[-1]
        if t_['code'] in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82) and t_['regen'] < 0.3 and t_['rp'] < 30:
            t_['code'] = 1 if t_['sonne'] >= 7 else 2 if t_['sonne'] >= 4 else 3
    for d in days[:3]:   # Stundenwerte für die Wettergrafiken in den Videos (Station Bad König)
        try: d['stunden'] = stundenwerte(Hh, stunden, d['datum'].isoformat())
        except Exception as e: print('Stundenwerte nicht möglich:', e)
    if MORGEN_CHECK_AN: morgen_check(days)
    sicherheit(days)
    hoehen(days)
    try: days[0]['gestern'] = rueckblick(st)
    except Exception as e: print('Rückblick nicht möglich:', e)
    try: days[0]['heute_mess'] = heute_gemessen(st)
    except Exception as e: print('Rückblick nicht möglich:', e)
    for d in days[:2]:
        try: d['fenster'] = fenster(KREIS_OM or om, d)
        except Exception as e: print('Zeitfenster nicht möglich:', e)
    try: days[0]['himmel'] = himmel(om)
    except Exception as e: print('Himmel nicht möglich:', e)
    return days, warn


MORGEN_CHECK_AN = False   # 18.12.2026, 21:39 Kingman: „Morgencheck aus“ (Stundenwerte + Reif-Glätte nach Messung)


def morgen_check(days):
    """17.12.2026 Morgen-Check (Kingman): zwischen 5 und 9 Uhr die Stundenwerte von heute (Bad König) an die Messung anlehnen.
    Liegt die Station jetzt um mindestens 1 Grad neben der Vorhersage, wird die Abweichung übernommen und baut sich bis Mittag ab
    (bei Nebel langsamer, bis 13 Uhr) – damit „Zum Anziehen: morgens …“ zum Blick aus dem Fenster passt."""
    try:
        jetzt = dt.datetime.now(TZ)
        if not days or not (5 <= jetzt.hour <= 9) or days[0]['datum'] != jetzt.date(): return
        L = json.load(open(os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'odenwald-live.json'), encoding='utf-8'))
        o = next((x for x in L.get('orte', []) if x['name'] == 'Bad König'), None)
        if not o or o.get('t') is None or (jetzt - dt.datetime.fromisoformat(o.get('zeit') or L['stand'])).total_seconds() > 45 * 60: return
        st = days[0].get('stunden') or []; jetzt_h = next((x for x in st if x['h'] == jetzt.hour), None)
        if not jetzt_h: return
        a = float(o['t']) - jetzt_h['t']
        if abs(a) < 1.0: return
        a = max(-5.0, min(4.0, a)); ende = 13 if (o.get('wx') == 'nebel' or (o.get('rh') or 0) >= 98) else 12
        for x in st:
            if jetzt.hour <= x['h'] < ende: x['t'] = round(x['t'] + a * (ende - x['h']) / (ende - jetzt.hour), 1)
        days[0]['morgen_check'] = round(a, 1)
        print('Morgen-Check: Bad König gemessen %.1f, Vorhersage %.1f -> %+.1f Grad bis %d Uhr' % (float(o['t']), jetzt_h['t'] - 0, a, ende))
    except Exception as e: print('Morgen-Check übersprungen:', e)


def stundenwerte(Hh, stunden, tag):
    """24 Stunden eines Tages: Temperatur (korrigiert bzw. gemessen), Regenrisiko, Regenmenge, Böen, Wettercode."""
    idx = [k for k, t in enumerate(Hh['time']) if t[:10] == tag]
    kor = stunden.get(tag) or []
    out = []
    for j, k in enumerate(idx):
        tm = Hh['temperature_2m'][k]
        if tm is None: continue
        t = kor[j] if len(kor) == len(idx) else tm
        out.append(dict(h=int(Hh['time'][k][11:13]), t=round(t, 1), rp=Hh['precipitation_probability'][k] or 0,
                        mm=round((Hh.get('precipitation') or [0] * len(Hh['time']))[k] or 0, 1),
                        boe=round((Hh.get('wind_gusts_10m') or [0] * len(Hh['time']))[k] or 0), code=Hh['weather_code'][k] or 0))
    return out


REK_START = '2026-01-20'   # Messbeginn der Station IBADKN33


def jahresrekorde(gestern, g):
    """Jahresrekorde (wärmster/kältester/nassester Tag, stärkste Böe) in fb/rekorde.json fortschreiben.
    Gibt die gestern neu aufgestellten Rekorde zurück (Liste) und schickt eine Push-Nachricht."""
    p = os.path.join(OUT, 'rekorde.json'); jahr = gestern[:4]
    try: R = json.load(open(p, encoding='utf-8'))
    except Exception: R = {}
    if R.get('jahr') != jahr:
        R = {'jahr': jahr, 'bis': None}
        d = max(dt.date.fromisoformat(jahr + '-01-01'), dt.date.fromisoformat(REK_START)); ende = dt.date.fromisoformat(gestern)
        while d < ende:   # erstmalig: alle Tage des Jahres bis vorgestern von Weather Underground holen
            try:
                o = (get('https://api.weather.com/v2/pws/history/daily?stationId=%s&format=json&units=m&date=%s&apiKey=%s'
                         % (STATION, d.strftime('%Y%m%d'), WU_KEY)).get('observations') or [])
                m = (o[-1].get('metric') or {}) if o else {}
                for k, w, besser in (('hi', m.get('tempHigh'), max), ('lo', m.get('tempLow'), min), ('regen', m.get('precipTotal'), max), ('boe', m.get('windgustHigh'), max)):
                    if w is None: continue
                    if k not in R or besser(w, R[k]['v']) == w and w != R[k]['v']: R[k] = {'v': round(w, 1), 'd': d.isoformat()}
            except Exception as e: print('Rekorde: Tag', d, 'nicht abrufbar:', e)
            d += dt.timedelta(days=1)
        R['bis'] = (ende - dt.timedelta(days=1)).isoformat()
    if R.get('bis') and R['bis'] >= gestern: return R.get('neu_' + gestern, [])
    neu = []
    for k, w, besser, txt in (('hi', g['tmax'], max, 'Wärmster Tag'), ('lo', g['tmin'], min, 'Kältester Tag'),
                              ('regen', g['regen'], max, 'Nassester Tag'), ('boe', g.get('boe'), max, 'Stärkste Böe')):
        if w is None or (k == 'regen' and w < 1): continue
        if k not in R or (besser(w, R[k]['v']) == w and w != R[k]['v']):
            if k in R: neu.append({'art': k, 'name': txt, 'wert': w, 'alt': R[k]['v'], 'alt_d': R[k]['d']})
            R[k] = {'v': w, 'd': gestern}
    R['bis'] = gestern; R = {k: v for k, v in R.items() if not k.startswith('neu_')}; R['neu_' + gestern] = neu
    json.dump(R, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if neu:
        E = {'hi': '°C', 'lo': '°C', 'regen': 'l/m²', 'boe': 'km/h'}
        txt = '\n'.join('%s %s: %s %s (bisher %s)' % (n['name'], jahr, n['wert'], E[n['art']], n['alt']) for n in neu)
        topic = os.environ.get('NTFY_TOPIC')
        if topic:
            try:
                urllib.request.urlopen(urllib.request.Request('https://ntfy.sh/' + topic, data=txt.encode('utf-8'), headers={
                    'Title': 'Neuer Rekord an der Station Bad König'.encode('utf-8').decode('latin-1'), 'Tags': 'trophy',
                    'Click': 'https://wetter-badkoenig.de/'}), timeout=20).read()
                print('Rekord-Push gesendet')
            except Exception as e: print('Rekord-Push fehlgeschlagen:', e)
    return neu


def heute_gemessen(st):
    """Heute bisher an der Station Bad König gemessen (Höchst, Regen, Böe) – für „Der Tag in Zahlen“ im Abendvideo."""
    heute = dt.datetime.now(TZ).date().isoformat()
    hi, regen, boe = [], 0.0, []
    for o in st:
        if dt.datetime.fromtimestamp(o['epoch'], TZ).date().isoformat() != heute: continue
        m = o.get('metric') or {}
        if m.get('tempHigh') is not None: hi.append(m['tempHigh'])
        if m.get('precipTotal') is not None: regen = max(regen, m['precipTotal'])
        if m.get('windgustHigh') is not None: boe.append(m['windgustHigh'])
    if not hi: return None
    return dict(tmax=round(max(hi), 1), regen=round(regen, 1), boe=round(max(boe)) if boe else None)


def rueckblick(st):
    """Gestern an der Station Bad König gemessen (Höchst, Tiefst, Regen) + kälteste/wärmste Nacht seit … aus dem Lern-Archiv."""
    gestern = (dt.datetime.now(TZ) - dt.timedelta(days=1)).date().isoformat()
    hi, lo, regen, boe = [], [], 0.0, []
    for o in st:
        if dt.datetime.fromtimestamp(o['epoch'], TZ).date().isoformat() != gestern: continue
        m = o.get('metric') or {}
        if m.get('tempHigh') is not None: hi.append(m['tempHigh'])
        if m.get('tempLow') is not None: lo.append(m['tempLow'])
        if m.get('precipTotal') is not None: regen = max(regen, m['precipTotal'])
        if m.get('windgustHigh') is not None: boe.append(m['windgustHigh'])
    if not hi or not lo: return None
    out = dict(tmax=round(max(hi), 1), tmin=round(min(lo), 1), regen=round(regen, 1), boe=round(max(boe)) if boe else None, rekord=None)
    try: out['jahr'] = jahresrekorde(gestern, out)
    except Exception as e: print('Jahresrekorde nicht möglich:', e)
    # Nacht-Tiefstwerte (0–9 Uhr) aus data/lernen/*.json, um „kälteste Nacht seit …“ zu finden
    heute = dt.datetime.now(TZ).date().isoformat()
    LD = os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'lernen'); nacht = {}
    for f in sorted(os.listdir(LD)) if os.path.isdir(LD) else []:
        if not f.endswith('.json'): continue
        for k, r in json.load(open(os.path.join(LD, f), encoding='utf-8')).items():
            if 'st' in r and int(k[11:13]) <= 9: nacht[k[:10]] = min(nacht.get(k[:10], 99), r['st'])
    # Fix 13.11.2026: zusätzlich das komplette Stundenarchiv (data/archiv, ab Messbeginn 20.01.2026) einbeziehen –
    # vorher kannte die Suche nur das Lern-Archiv (ab Oktober) und meldete fälschlich „seit Beginn der Aufzeichnungen“.
    AD = os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'archiv')
    for f in sorted(os.listdir(AD)) if os.path.isdir(AD) else []:
        if not f.startswith('stunden-'): continue
        try:
            for tag, obs in json.load(open(os.path.join(AD, f), encoding='utf-8')).get('tage', {}).items():
                for o in obs:
                    v = (o.get('metric') or {}).get('tempLow'); h = int(str(o.get('obsTimeLocal', ''))[11:13] or 99)
                    if v is not None and h <= 9: nacht[tag] = min(nacht.get(tag, 99), v)
        except Exception as e: print('Archiv', f, 'nicht lesbar:', e)
    for o in st:
        t = dt.datetime.fromtimestamp(o['epoch'], TZ); v = (o.get('metric') or {}).get('tempLow')
        if v is not None and t.hour <= 9: nacht[t.date().isoformat()] = min(nacht.get(t.date().isoformat(), 99), v)
    if heute in nacht and len(nacht) >= 10:
        jetzt_n = nacht[heute]; frueher = sorted(d for d in nacht if d < heute)
        kaelter = [d for d in frueher if nacht[d] <= jetzt_n]
        seit = kaelter[-1] if kaelter else None
        tage = (dt.date.fromisoformat(heute) - dt.date.fromisoformat(seit or frueher[0])).days
        if tage >= 10:
            # „seit Beginn“ nur, wenn das Archiv wirklich ab Messbeginn reicht – sonst lieber gar keine Aussage
            if seit or frueher[0] <= REK_START:
                out['rekord'] = dict(wert=round(jetzt_n, 1), seit=seit, beginn=frueher[0], tage=tage)
    return out


def fenster(om, d):
    """Bestes 2-Stunden-Fenster für draußen (9–17 Uhr): wenig Regen, wenig Wolken, eher warm."""
    H = om['hourly']; tag = d['datum'].isoformat(); kand = []
    for i, t in enumerate(H['time']):
        if t[:10] != tag or not 9 <= int(t[11:13]) <= 15: continue
        if i + 1 >= len(H['time']): continue
        p = max(H['precipitation_probability'][i] or 0, H['precipitation_probability'][i + 1] or 0)
        c = ((H['cloud_cover'][i] or 0) + (H['cloud_cover'][i + 1] or 0)) / 2
        T = ((H['temperature_2m'][i] or 0) + (H['temperature_2m'][i + 1] or 0)) / 2
        kand.append((p * 2 + c * 0.5 - T, int(t[11:13]), p, c))
    if not kand: return None
    sc, h, p, c = min(kand)
    if p >= 50: return None
    if dt.datetime.now(TZ).date().isoformat() == tag and h + 2 <= dt.datetime.now(TZ).hour: return None
    return dict(von=h, bis=h + 2, sonnig=c < 50)


def himmel(om):
    """Besonderes am Himmel heute Nacht: Polarlicht-Chance (NOAA Kp), Vollmond, klare Sternennacht."""
    H = om['hourly']; heute = dt.datetime.now(TZ).date().isoformat()
    wolken = [H['cloud_cover'][i] for i, t in enumerate(H['time']) if t[:10] == heute and int(t[11:13]) >= 20 and H['cloud_cover'][i] is not None]
    klar = bool(wolken) and sum(wolken) / len(wolken) < 30
    ref = dt.datetime(2000, 1, 6, 18, 14, tzinfo=dt.timezone.utc)   # Neumond als Bezug
    alter = ((dt.datetime.now(dt.timezone.utc).replace(hour=21) - ref).total_seconds() / 86400) % 29.530589
    vollmond = abs(alter - 14.77) < 1.0
    kp = 0
    try:
        rows = get('https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json')
        bis = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=18)).strftime('%Y-%m-%d %H')
        ab = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H')
        for r in rows:   # NOAA liefert je nach Version Listen ([Zeit, Kp, …]) oder Objekte ({time_tag, kp, …})
            if isinstance(r, dict): z, v = str(r.get('time_tag') or ''), r.get('kp')
            elif isinstance(r, list) and r and r[0] != 'time_tag': z, v = str(r[0]), r[1]
            else: continue
            z = z.replace('T', ' ')
            if ab <= z[:13] <= bis and v is not None: kp = max(kp, float(v))
    except Exception as e:
        print('Kp-Vorhersage nicht abrufbar:', e)
    return dict(klar=klar, vollmond=vollmond, kp=kp)


def gewicht(m, n):
    """Grundgewicht je Modell nach Vorhersagetag (wie auf der Website)."""
    if n < 2: return {'icon_d2': 0.55, 'meteofrance_arome_france_hd': 0.05, 'ecmwf_ifs025': 0.10, 'icon_eu': 0.30}.get(m, 0)   # 19.12.2026 Kingman: mehr ICON-D2/ICON-EU (Rückrechnung 5.–19.12.: Nacht 1,05 -> 0,94 Grad, Tag 0,71 -> 0,67); vorher 40/30/15/15
    # 19.12.2026 Kingman (Rückrechnung Previous Runs 5.–19.12.): ab übermorgen ICON-EU/ECMWF-KI/ICON global statt ECMWF/ICON-EU
    # (2 Tage: Nacht 1,41 -> 1,32, Tag 1,30 -> 0,96 Grad; 3 Tage: 1,55/1,48 -> 1,39/1,08); ab Tag 5 UKMO/AIFS/ICON global (1,89/2,24 -> 1,66/1,28).
    # vorher: Tag 2–4 ECMWF 55 / ICON-EU 45, ab Tag 5 ECMWF 65 / ICON-EU 35
    if n < 5: return {'icon_eu': 0.40, 'ecmwf_aifs025_single': 0.30, 'icon_global': 0.30}.get(m, 0)
    return {'ukmo_seamless': 0.40, 'ecmwf_aifs025_single': 0.30, 'icon_global': 0.30}.get(m, 0)


ORT_CACHE = {}
ORT_KEY = {'Brombachtal': 'brombachtal', 'Reichelsheim': 'reichelsheim', 'Breuberg': 'breuberg', 'Höchst': 'hoechst', 'Bad König': 'badkoenig', 'Michelstadt': 'michelstadt', 'Oberzent': 'oberzent', 'Mossautal': 'mossautal'}


def lern_kreis():
    """Gelernte Korrektur je Ort und Modell (data/lernen-kreis.json) – erst ab 3 Tagen Daten."""
    try: O = json.load(open(os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'lernen-kreis.json'), encoding='utf-8'))['orte']
    except Exception: return {}
    out = {}
    for k, E in O.items():
        if E.get('unbrauchbar') or E.get('tage', 0) < 3 or not E.get('mae'): continue
        ms = sorted(E['mae'].values()); med = ms[len(ms) // 2]
        out[k] = {'bias': E['bias'], 'f': {m: max(0.5, min(2.0, (med / v) ** 2)) for m, v in E['mae'].items() if v}}
    return out


LERN = None
KREIS_OM = None
LOAD_TAGE = 7   # 13.12.2026: wochen_prognose.py setzt 8 (heute + Montag bis Sonntag)


def ort_daten(name, la, lo, el):
    """Tages- und Stundenwerte eines Ortes für alle vier Modelle (einmal je Lauf abgerufen)."""
    if name not in ORT_CACHE:
        url = ('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&elevation=%s&models=%s'
               '&daily=temperature_2m_max,temperature_2m_min,weather_code,snowfall_sum,precipitation_sum,wind_gusts_10m_max,sunshine_duration'
               '&hourly=precipitation,cloud_cover,temperature_2m,snowfall,weather_code,relative_humidity_2m,dew_point_2m,wind_speed_10m&forecast_days=8&timezone=Europe%%2FBerlin' % (la, lo, el, ','.join(MODELLE)))
        ORT_CACHE[name] = None
        for v in range(3):   # kurze Aussetzer (Zeitüberschreitung) nicht gleich den ganzen Ort kosten
            try:
                ORT_CACHE[name] = get(url); break
            except Exception as e:
                print('Vorhersage %s nicht abrufbar (Versuch %d):' % (name, v + 1), e)
                if v < 2: time.sleep(4)
    return ORT_CACHE[name]


def orte_mix(liste, days):
    """Mischung aus ICON-D2, AROME, ECMWF, ICON-EU für mehrere Orte (je mit seiner Höhe), wie die Odenwald-Vorhersage der Website.
    Je Tag: tmax (Mittel), tmin (kältester Ort), code (Mehrheit), schnee, regen (Mittel), boe (stärkster Ort), sonne (Mittel),
    rp / rp_vm / rp_nm / rp_ab (Anteil der Orte×Modelle mit Regen, in %)."""
    global LERN
    if LERN is None: LERN = lern_kreis()
    orte = [(x, LERN.get(ORT_KEY.get(o[0]), {})) for o, x in ((o, ort_daten(*o)) for o in liste) if x]
    out = []
    for n, d in enumerate(days):
        tag = d['datum'].isoformat(); tx, tn, sn, rg, gb, so, stim = [], [], [], [], [], [], {}
        nass = {'tag': [0.0, 0.0], 'vm': [0.0, 0.0], 'nm': [0.0, 0.0], 'ab': [0.0, 0.0]}
        for O, L in orte:
            D, H = O['daily'], O.get('hourly') or {}
            if tag not in D['time']: continue
            i = D['time'].index(tag); sw = vx = vn = vs = vr = vg = vo = 0.0
            def v(k, m, idx=i, Q=D): a = Q.get(k + '_' + m); return a[idx] if a and idx < len(a) else None
            for m in MODELLE:
                w = gewicht(m, n); a, b = v('temperature_2m_max', m), v('temperature_2m_min', m)
                if not w or a is None or b is None: continue
                if L.get('bias', {}).get(m):   # gelernte Korrektur dieses Modells an diesem Ort: Nachmittag für Höchst-, früher Morgen für Tiefstwert
                    a += L['bias'][m][3]; b += L['bias'][m][1]; w *= L['f'].get(m, 1.0)
                sw += w; vx += w * a; vn += w * b; vs += w * (v('snowfall_sum', m) or 0)
                vr += w * (v('precipitation_sum', m) or 0); vg += w * (v('wind_gusts_10m_max', m) or 0); vo += w * (v('sunshine_duration', m) or 0)
                c = v('weather_code', m)
                if c is not None and m != 'meteofrance_arome_france_hd': stim[c] = stim.get(c, 0) + w
                p = v('precipitation_sum', m)
                if p is not None: nass['tag'][0] += w; nass['tag'][1] += w if p >= 1 else 0
                for key, a_, b_ in (('vm', 6, 12), ('nm', 12, 18), ('ab', 18, 24)):
                    hs = [H.get('precipitation_' + m, [None] * len(H.get('time', [])))[k] for k, t in enumerate(H.get('time', []))
                          if t[:10] == tag and a_ <= int(t[11:13]) < b_]
                    hs = [x for x in hs if x is not None]
                    if hs: nass[key][0] += w; nass[key][1] += w if max(hs) >= 0.1 else 0
            if sw: tx.append(vx / sw); tn.append(vn / sw); sn.append(vs / sw); rg.append(vr / sw); gb.append(vg / sw); so.append(vo / sw)
        if not tx: out.append(None); continue
        code = max(stim, key=stim.get) if stim else d['code']
        schnee = max(sn) >= 0.5 or 71 <= code <= 77 or code in (85, 86)
        pr = lambda k: round(100 * nass[k][1] / nass[k][0]) if nass[k][0] else 0
        out.append(dict(tmax=round(sum(tx) / len(tx)), tmin=round(sum(tn) / len(tn)), tmin_kalt=round(min(tn)), code=code, schnee=bool(schnee), schnee_cm=round(sum(sn) / len(sn), 1),
                        regen=round(sum(rg) / len(rg), 1), boe=round(max(gb)), sonne=round(sum(so) / len(so) / 3600, 1),
                        rp=pr('tag'), rp_vm=pr('vm'), rp_nm=pr('nm'), rp_ab=pr('ab')))
    return out


def orte_einzeln(days):
    """Werte je Ort des Odenwaldkreises (für die Reliefkarte im Abendvideo) – gleiche Modellmischung
    und gelernte Korrektur wie die Odenwald-Vorhersage, nur ohne Mittelung über die Orte.
    Die Abrufe liegen schon im Cache (orte_mix), kostet also keine zusätzlichen Anfragen."""
    out = {}
    for o in TAELER + HOEHEN:
        try:
            w = orte_mix([o], days)
            out[o[0]] = [None if x is None else {k: x[k] for k in ('tmax', 'tmin', 'tmin_kalt', 'code', 'schnee')} for x in w]
        except Exception as e:
            print('Ortswerte %s nicht möglich:' % o[0], e)
    return out


def orte_rest(heute, ab=None, bis=19, extra=()):
    """Werte je Ort für den Rest des Tages (Mittagskarte): höchste Stundentemperatur von jetzt bis `bis` Uhr
    und der Anteil der Modelle mit Regen in dem Fenster. Nutzt die schon abgerufenen Stundenwerte."""
    jetzt = dt.datetime.now(TZ)
    ab = ab if ab is not None else max(12, jetzt.hour)
    tag = heute.isoformat()
    out = {}
    for name, la, lo, el in list(TAELER + HOEHEN) + list(extra):
        O = ort_daten(name, la, lo, el)
        if not O or not O.get('hourly'): continue
        H = O['hourly']; idx = [k for k, t in enumerate(H['time']) if t[:10] == tag and ab <= int(t[11:13]) <= bis]
        if not idx: continue
        sw = tmax = 0.0; nass = [0.0, 0.0]; warm = None
        for m in MODELLE:
            w = gewicht(m, 0)
            T = H.get('temperature_2m_' + m); P = H.get('precipitation_' + m)
            if not w or not T: continue
            vals = [T[k] for k in idx if k < len(T) and T[k] is not None]
            if not vals: continue
            sw += w; tmax += w * max(vals)
            if P:
                ps = [P[k] for k in idx if k < len(P) and P[k] is not None]
                if ps: nass[0] += w; nass[1] += w if max(ps) >= 0.1 else 0
        if sw: out[name] = dict(tmax=round(tmax / sw), rp=round(100 * nass[1] / nass[0]) if nass[0] else 0, von=ab, bis=bis)
    return out


DIREKT_URL = 'https://wetter-badkoenig.sakomobil.workers.dev/'


def station_direkt(max_alter=900):
    """18.11.2026: Live-Werte direkt von der Station (sendet jede Minute an den Cloudflare-Worker) – ohne WU-Abruf.
    Gibt die Antwort im WU-Format zurück oder None (dann wie bisher bei WU abrufen)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(DIREKT_URL, headers={'User-Agent': 'wetter-badkoenig.de'}), timeout=15) as r: j = json.loads(r.read().decode())
        o = j['observations'][0]
        if o.get('quelle') == 'station' and time.time() - o['epoch'] <= max_alter: return j
        print('Direktwerte zu alt oder nur WU-Reserve.')
    except Exception as e: print('Direktwerte nicht verfügbar:', e)
    return None


def live_station():
    """Aktueller Messwert der eigenen Station aus data/live.json (vom Widget-Lauf gefüllt)."""
    try:
        o = json.load(open(os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'live.json'), encoding='utf-8'))['cur']['observations'][0]
        t = dt.datetime.fromisoformat(o['obsTimeUtc'].replace('Z', '+00:00')).astimezone(TZ)
        if (dt.datetime.now(TZ) - t).total_seconds() > 3600: print('Messwert ist älter als eine Stunde – wird nicht gezeigt.'); return None
        return dict(temp=o['metric']['temp'], feuchte=o.get('humidity'), wind=o['metric'].get('windSpeed'),
                    boe=o['metric'].get('windGust'), zeit=t.strftime('%H:%M'))
    except Exception as e:
        print('Live-Messwert nicht verfügbar:', e); return None


def kreis_stunden(liste):
    """Stundenwerte der Talorte gemittelt (für das beste Zeitfenster): Regen-Anteil in %, Wolken, Temperatur."""
    orte = [x for x in (ort_daten(*o) for o in liste) if x and x.get('hourly')]
    if not orte: return None
    T = orte[0]['hourly']['time']; out = {'time': T, 'precipitation_probability': [], 'cloud_cover': [], 'temperature_2m': []}
    for k in range(len(T)):
        nw = n = 0; cc = []; tt = []
        for O in orte:
            H = O['hourly']
            for m in MODELLE:
                p = (H.get('precipitation_' + m) or [None] * len(T))[k]; c = (H.get('cloud_cover_' + m) or [None] * len(T))[k]
                t = (H.get('temperature_2m_' + m) or [None] * len(T))[k]
                if p is not None: n += 1; nw += p >= 0.1
                if c is not None: cc.append(c)
                if t is not None: tt.append(t)
        out['precipitation_probability'].append(round(100 * nw / n) if n else None)
        out['cloud_cover'].append(sum(cc) / len(cc) if cc else None); out['temperature_2m'].append(sum(tt) / len(tt) if tt else None)
    return {'hourly': out}


def hoehen(days):
    """Odenwald-Wetter für den ganzen Kreis (Facebook-Beiträge und Videos):
    Täler (Breuberg, Höchst, Bad König, Michelstadt) -> Hauptwerte des Tages, Höhen (Oberzent, Mossautal) -> d['hoch'],
    Regen, Böen, Sonne über alle sechs Orte. Die ursprünglichen, an die Station Bad König angepassten Werte bleiben in d['bk']."""
    global KREIS_OM
    for d, h in zip(days, orte_mix(HOEHEN, days)):
        if h: d['hoch'] = h
    alle = orte_mix(TAELER + HOEHEN, days)
    for d, t, a in zip(days, orte_mix(TAELER, days), alle):
        if not t or not a: continue
        d['tal'] = t
        d['bk'] = {k: d[k] for k in ('tmax', 'tmin', 'code', 'regen', 'rp', 'boe', 'sonne')}
        d['frost_min'] = t['tmin_kalt']   # kältester Talort – nur für Frost-Hinweise
        d.update(tmax=t['tmax'], tmin=t['tmin'], code=t['code'], regen=a['regen'], rp=a['rp'], rp_vm=a['rp_vm'], rp_nm=a['rp_nm'], rp_ab=a['rp_ab'],
                 boe=a['boe'], sonne=t['sonne'], schnee=a['schnee_cm'])
    try: KREIS_OM = kreis_stunden(TAELER)
    except Exception as e: print('Kreis-Stundenwerte nicht möglich:', e)
    try: niederschlag(days)
    except Exception as e: print('Niederschlags-Einstufung nicht möglich:', e)
    try: lage_winter(days)
    except Exception as e: print('Nebel-/Glätte-Einstufung nicht möglich:', e)
    try: nacht_kratzen(days)
    except Exception as e: print('Nacht-/Kratz-Einstufung nicht möglich:', e)


GLAETTE_REIHE = ('keine', 'reif', 'naesse', 'schnee', 'glatteis')


def nebel_live(tal, tag):
    """21.11.2026: Live-Nebel. Morgens (4–11 Uhr) zählen die gemessenen Odenwald-Orte (data/odenwald-live.json, alle 10 Min.):
    Feuchte >= 98 %, Wind <= 4 km/h, kein Regen. Ab der Hälfte der Orte „wahrscheinlich“, ab einem Drittel „moeglich“.
    Hebt die Modell-Einstufung nur an (nie ab), damit Max sagt, was gerade draußen ist."""
    try:
        jetzt = dt.datetime.now(TZ)
        if jetzt.date().isoformat() != tag or not (4 <= jetzt.hour <= 11): return
        L = json.load(open(os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'odenwald-live.json'), encoding='utf-8'))
        st = dt.datetime.fromisoformat(L['stand'])
        if (jetzt - st).total_seconds() > 3600: return
        orte = [o for o in L.get('orte', []) if o.get('rh') is not None]
        if len(orte) < 3: return
        nass = [o['name'] for o in orte if o['rh'] >= 98 and (o.get('w') or 0) <= 4 and not (o.get('rr') or 0)]
        anteil = len(nass) / len(orte)
        stufe = 'wahrscheinlich' if anteil >= 0.5 else 'moeglich' if anteil >= 1 / 3 else 'keiner'
        reihe = ('keiner', 'moeglich', 'wahrscheinlich')
        if reihe.index(stufe) > reihe.index(tal.get('nebel', 'keiner')):
            tal.update(nebel=stufe, nebel_p=max(tal.get('nebel_p') or 0, round(100 * anteil)), nebel_bis=max(tal.get('nebel_bis') or 0, 11), nebel_quelle='live')
        print('Live-Nebel: %d von %d Orten nebelverdächtig (%s) -> %s' % (len(nass), len(orte), ', '.join(nass), tal.get('nebel')))
        # 17.12.2026 Morgen-Check (Kingman): melden Talorte jetzt Frost bei hoher Feuchte, ist Reif-Glätte möglich – auch wenn die Modelle nichts sehen
        reif = [o['name'] for o in orte if o.get('t') is not None and o['t'] <= 0.5 and o['rh'] >= 90 and o.get('el', 999) < 300]
        if reif and MORGEN_CHECK_AN and tal.get('glaette', 'keine') == 'keine':
            tal['glaette'] = 'reif'; tal['glaette_quelle'] = 'live'
            print('Live-Glätte: Reif möglich (%s)' % ', '.join(reif))
    except Exception as e:
        print('Live-Nebel nicht auswertbar:', e)


def lage_winter(days):
    """EINE Grundlage für Nebel, Kaltluft in den Tälern und Glätte (Max, Facebook, Instagram) – wie die Regen-Einstufung.
    Stundenwerte der Talorte (Breuberg, Höchst, Bad König, Michelstadt) bzw. der Höhen × Modelle, gewichtet wie die Vorhersage.
    Zeitraum: die Nacht vor dem Tag und der Vormittag (Vortag 18 Uhr bis 10 Uhr). Je Ort×Modell wird geprüft:
      Nebel    – Wettercode 45/48 oder Luftfeuchte >= 97 % bei Wind <= 6 km/h (zwischen 4 und 10 Uhr)
      Glätte   – Glatteis (gefrierender Regen, Code 56/57/66/67) > Schnee (Schneefall bei <= 1 °C)
                 > überfrierende Nässe (<= 0,5 °C und in den 6 Stunden davor nass) > Reif (<= 0 °C, Taupunkt nah, klar, windstill)
    Stufe = Anteil der Ort×Modell-Kombinationen (gewichtet): Nebel >= 50 % „wahrscheinlich“, >= 25 % „moeglich“;
    Glätte: schwerste Art mit >= 30 % Anteil (Glatteis schon ab 20 %).
    Kaltluft: klare, windstille Nacht und der kälteste Talort ist so kalt wie die Höhen oder kälter (sonst sind die Täler ~1,5 Grad wärmer).
    Ergebnis: d['lage'] = {nebel, nebel_p, nebel_bis, glaette, glaette_p, glaette_hoch, kaltluft, kalt_diff}."""
    def auswerten(liste, n, tag, vt):
        nb = [0.0, 0.0]; bis = []; gl = {k: 0.0 for k in GLAETTE_REIHE}; gsum = 0.0
        for o in liste:
            O = ort_daten(*o)
            if not O or not O.get('hourly'): continue
            H = O['hourly']; T = H['time']
            idx = [k for k, t in enumerate(T) if (t[:10] == vt and int(t[11:13]) >= 18) or (t[:10] == tag and int(t[11:13]) <= 10)]
            if not idx: continue
            for m in MODELLE:
                w = gewicht(m, n)
                tt = H.get('temperature_2m_' + m)
                if not w or not tt: continue
                g = lambda k_, key: (H.get(key + '_' + m) or [None] * len(T))[k_]
                nebel_h = []; art = 'keine'
                for k in idx:
                    t_ = tt[k]
                    if t_ is None: continue
                    c, rh, wi = g(k, 'weather_code'), g(k, 'relative_humidity_2m'), g(k, 'wind_speed_10m')
                    stunde = int(T[k][11:13]); morgen = T[k][:10] == tag and 4 <= stunde <= 10
                    if morgen and (c in (45, 48) or (rh is not None and rh >= 97 and (wi or 0) <= 6)): nebel_h.append(stunde)
                    pr, sn, td, cc = g(k, 'precipitation') or 0, g(k, 'snowfall') or 0, g(k, 'dew_point_2m'), g(k, 'cloud_cover')
                    nass_vorher = any((g(j, 'precipitation') or 0) >= 0.1 for j in range(max(0, k - 6), k + 1))
                    if c in (56, 57, 66, 67): neu = 'glatteis'
                    elif sn > 0 and t_ <= 1: neu = 'schnee'
                    elif t_ <= 0.5 and nass_vorher: neu = 'naesse'
                    elif t_ <= 0 and td is not None and td >= t_ - 1 and (wi or 0) <= 8 and (cc is None or cc <= 40): neu = 'reif'
                    else: neu = 'keine'
                    if GLAETTE_REIHE.index(neu) > GLAETTE_REIHE.index(art): art = neu
                nb[0] += w; gsum += w
                if nebel_h: nb[1] += w; bis.append(max(nebel_h))
                gl[art] += w
        if not gsum: return None
        p_nebel = round(100 * nb[1] / nb[0])
        anteil = {k: round(100 * v / gsum) for k, v in gl.items()}
        glaette = 'keine'
        for k in reversed(GLAETTE_REIHE[1:]):   # schwerste Art zuerst; Anteil zählt inkl. schwererer Arten
            ab = sum(anteil[x] for x in GLAETTE_REIHE[GLAETTE_REIHE.index(k):])
            if ab >= (20 if k == 'glatteis' else 30): glaette = k; break
        return dict(nebel='wahrscheinlich' if p_nebel >= 50 else 'moeglich' if p_nebel >= 25 else 'keiner', nebel_p=p_nebel,
                    nebel_bis=(sorted(bis)[len(bis) // 2] + 1) if bis else None,
                    glaette=glaette, glaette_p=sum(anteil[x] for x in GLAETTE_REIHE[1:]))
    for n, d in enumerate(days):
        tag = d['datum'].isoformat(); vt = (d['datum'] - dt.timedelta(days=1)).isoformat()
        tal = auswerten(TAELER, n, tag, vt)
        if not tal: continue
        hoch = auswerten(HOEHEN, n, tag, vt) or {}
        T_, H_ = d.get('tal'), d.get('hoch')
        diff = round(H_['tmin'] - T_['tmin_kalt']) if T_ and H_ else 0
        tal.update(glaette_hoch=hoch.get('glaette', 'keine'), kaltluft=bool(d.get('nacht_klar') and diff >= 0), kalt_diff=diff)
        if n == 0: nebel_live(tal, tag)
        N_ = d.get('nied') or {}   # 07.12.2026 (Kingman/DWD): gefrierender Regen laut Einstufung → überall Glatteis, auch tagsüber
        if N_.get('nacht_gefr') or N_.get('gefr'): tal['glaette'] = 'glatteis'; tal['gefr'] = True
        # 08.12.2026 (Kingman: „Max hat Schnee erwähnt, obwohl die Karte keinen zeigt“): Schneeglätte im Tal nur, wenn die
        # Niederschlags-Einstufung Schnee im Tal sieht – sonst überfrierende Nässe; auf den Höhen nur bei Schnee/Schneematsch dort.
        schnee_t = N_.get('schnee_tal') or N_.get('nacht_schnee'); schnee_h = schnee_t or N_.get('schnee_hoch') or N_.get('matsch') or N_.get('nacht_matsch')
        if tal.get('glaette') == 'schnee' and not schnee_t: tal['glaette'] = 'naesse'
        if tal.get('glaette_hoch') == 'schnee' and not schnee_h: tal['glaette_hoch'] = 'naesse'
        # 08.12.2026 (Kingman, Korrektur 3): „Glatteis“ (Tal und Höhen) nur bei echtem gefrierendem Regen laut Einstufung (MOSMIX/Modelle,
        # gefrorener Boden) oder amtlicher DWD-Glatteiswarnung – sonst „überfrierende Nässe“.
        V_ = (days[n - 1].get('nied') or {}) if n > 0 else {}
        echt = bool(N_.get('nacht_gefr') or 'vm' in (N_.get('gefr_wann') or []) or 'ab' in (V_.get('gefr_wann') or []) or dwd_warn_zeit(('GLATTEIS',), vt, 18, 35))
        for k_ in ('glaette', 'glaette_hoch'):
            if tal.get(k_) == 'glatteis' and not echt and not N_.get('gefr'): tal[k_] = 'naesse'
        tal['glatteis_dwd'] = dwd_warn_zeit(('GLATTEIS',), vt, 18, 35)
        d['lage'] = tal
        # 22.12.2026 (Kingman, Website-Check): Wetterwort „neblig“ (Modell-Symbol 45/48) nur, wenn die gemeinsame Nebel-Einstufung
        # „wahrscheinlich“ sagt – sonst Symbol nach Sonnenstunden (22.12.: „neblig“ bei Nebel nur möglich 31 % und 4,5 h Sonne).
        if tal.get('nebel') != 'wahrscheinlich':
            for x_ in (d, d.get('hoch') or {}):
                if x_.get('code') in (45, 48):
                    so_ = x_.get('sonne') if x_.get('sonne') is not None else (d.get('sonne') or 0)
                    x_['code_modell'] = x_['code']; x_['code'] = 1 if so_ >= 4 else 2 if so_ >= 1.5 else 3
        print('Lage %s: Nebel %s (%d %%, bis %s Uhr), Glätte Tal %s / Höhen %s, Kaltluft %s (%+d)' % (
            tag, tal['nebel'], tal['nebel_p'], tal['nebel_bis'], tal['glaette'], tal['glaette_hoch'], tal['kaltluft'], diff))


LIVE_ANKER = None
NACHT_EXTRA = {}
NACHT_HAETTE = {}   # 18.12.2026: was der Nacht-Check heute gesagt hätte (Kingman: „heute weglassen, morgen gucken“)
NACHT_CHECK_PAUSE = dt.date(2026, 12, 18)
NACHT_CHECK_AN = False   # 18.12.2026, 21:36 Kingman: „Nacht-Check aus“ – wird nur noch gerechnet und gemerkt (check_haette), nicht angewendet
# 18.12.2026 Kaltluftsee prozentual (Rückrechnung 33 Nächte: mittl. Fehler 1,05 -> 0,92 Grad): Talorte bekommen p × −3 Grad,
# p nach Wolken/Wind der Nacht in Bad König (Modellmischung 20–8 Uhr): <40 %% Wolken & <8 km/h 70 %%, <70 %% & <12 km/h 40 %%, sonst 10 %%
KLS_VOLL = 0.0   # 18.12.2026, 21:26 Kingman: „lass den Kaltluftsee raus als Berechnung“ (Nacht 18./19.: ~1 Grad zu kalt) – vorher −3.0
def kls_anteil(wolken, wind):
    if wolken is None or wind is None: return 0.1
    return 0.7 if wolken < 40 and wind < 8 else 0.4 if wolken < 70 and wind < 12 else 0.1
NACHT_CHECK = []   # 17.12.2026: Meldungen des Nacht-Checks (Push an Kingman)


def abkuehl_trend(web_name, jetzt):
    """17.12.2026 Nacht-Check (Kingman): Abkühlung der letzten ~2 Stunden in Grad pro Stunde und mittlerer Wind (km/h)
    aus data/odenwald-archiv/<Monat>.json -> (rate, wind) oder None."""
    try:
        A = json.load(open(os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'odenwald-archiv', jetzt.strftime('%Y-%m') + '.json'), encoding='utf-8')).get(web_name) or {}
        P = []
        for k, v in A.items():
            z = dt.datetime.fromisoformat(k).replace(tzinfo=TZ); h = (jetzt - z).total_seconds() / 3600
            if 0 <= h <= 2.5 and v and v[0] is not None: P.append((h, v[0], v[2] if len(v) > 2 and v[2] is not None else 0.0))
        if len(P) < 3: return None
        P.sort(); jung = [p for p in P if p[0] <= 0.6]; alt = [p for p in P if p[0] >= 1.6]
        if not jung or not alt: return None
        tj = sum(p[1] for p in jung) / len(jung); ta = sum(p[1] for p in alt) / len(alt)
        hj = sum(p[0] for p in jung) / len(jung); ha = sum(p[0] for p in alt) / len(alt)
        return ((tj - ta) / (ha - hj), sum(p[2] for p in P) / len(P))
    except Exception as e:
        print('Abkühltrend %s: %s' % (web_name, e)); return None


def nacht_check_push():
    """Push an Kingman, wenn der Nacht-Check die Vorhersage deutlich verändert hat."""
    if not NACHT_CHECK: return
    topic = os.environ.get('NTFY_TOPIC')
    txt = 'Max nimmt für heute Nacht die korrigierten Werte: ' + '; '.join(NACHT_CHECK[:6])
    print('Nacht-Check:', txt)
    if not topic: return
    try:
        urllib.request.urlopen(urllib.request.Request('https://ntfy.sh/' + topic, data=txt.encode('utf-8'), headers={
            'Title': 'Nacht-Check: Nacht kaelter als vorhergesagt', 'Tags': 'thermometer'}), timeout=20).read()
    except Exception as e: print('Nacht-Check-Push fehlgeschlagen:', e)


LIVE_ABGLEICH_AN = False


def live_messung():
    """16.12.2026 (Kingman: „4 Grad angesagt, gemessen schon 1,9“): aktuelle Messwerte der Odenwald-Orte aus data/odenwald-live.json
    (höchstens 45 Minuten alt) -> {Name: (Temperatur, Wind km/h, Wetter-Schlüssel)}; Namen wie in TAELER/HOEHEN."""
    global LIVE_ANKER
    if LIVE_ANKER is not None: return LIVE_ANKER
    LIVE_ANKER = {}
    # 19.12.2026 (Kingman, Möglichkeit 2): Messungen werden immer gelesen; ob sie die Werte ändern, steuert LIVE_ABGLEICH_AN (sonst nur 'hätte')
    try:
        L = json.load(open(os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'odenwald-live.json'), encoding='utf-8'))
        jetzt = dt.datetime.now(TZ); rueck = {v: k for k, v in WEB_NAMEN.items()}
        for o in (L.get('orte') or []) + (L.get('extra') or []):
            try:
                if o.get('t') is None or (jetzt - dt.datetime.fromisoformat(o.get('zeit') or L['stand'])).total_seconds() > 45 * 60: continue
                LIVE_ANKER[rueck.get(o['name'], o['name'])] = (float(o['t']), o.get('w'), o.get('wx'), abkuehl_trend(o['name'], jetzt), o.get('rh'))
            except Exception: pass
    except Exception as e:
        print('Live-Abgleich: keine Messwerte –', e)
    return LIVE_ANKER


def nacht_kratzen(days):
    """02.12.2026 (Kingman): EINE Grundlage für die Nacht und das Scheibenkratzen (Abend-Story, Max, Facebook).
    Für jeden Tag die Nacht DAVOR, je Ort der Kreiskarte (Täler, Höhen, Reichelsheim, Brombachtal, Lützelbach), Stundenwerte × Modelle,
    gleiche Gewichtung und gelernte Korrektur (früher Morgen) wie die Vorhersage:
      Tiefstwert  – tiefste Stunde von 20 Uhr (Vortag) bis 8 Uhr, Bewölkung = Mittel in dieser Zeit
      Kratzen     – zwischen 3 und 8 Uhr: <= 0 °C und Feuchte (in den 6 Std. davor nass oder Taupunkt höchstens 1,5 Grad darunter)
                    ODER <= 2 °C in klarer (<= 30 % Wolken), windstiller (<= 8 km/h) Nacht mit Taupunkt höchstens 3 Grad darunter
                    (die Autoscheibe kühlt dann stärker aus als die Luft). Ein Ort kratzt, wenn >= 50 % der Modelle (gewichtet) das ergeben
                    und sein Tiefstwert auf der Karte passt (<= 0 Grad, oder <= 2 Grad bei höchstens 40 % Wolken).
    Stufe: mindestens die Hälfte der Talorte -> 'ueberall'; sonst einzelne Orte -> 'stellenweise' (mit Ortsnamen); sonst 'keins'.
    Ergebnis: d['nacht'] = {orte: {Name: {tmin, wolken, kratzen_p}}, kratzen, kratzen_orte, nur_hoehen, tal_min, tal_max, hoch_min, wolken}."""
    global LERN
    if LERN is None: LERN = lern_kreis()
    liste = list(TAELER + HOEHEN) + [x for x in MITTAG_EXTRA if x[0] not in [t[0] for t in TAELER]]
    hoehen_n = [h[0] for h in HOEHEN]
    for n, d in enumerate(days):
        tag = d['datum'].isoformat(); vt = (d['datum'] - dt.timedelta(days=1)).isoformat(); orte = {}
        for o in liste:
            O = ort_daten(*o)
            if not O or not O.get('hourly'): continue
            H = O['hourly']; T = H['time']; L = LERN.get(ORT_KEY.get(o[0]), {})
            idx = [k for k, t in enumerate(T) if (t[:10] == vt and int(t[11:13]) >= 20) or (t[:10] == tag and int(t[11:13]) <= 8)]
            if not idx: continue
            # 16.12.2026 Live-Abgleich: liegt die Messung jetzt deutlich neben der Modellmischung (z. B. Kaltluftsee im Tal, den die Modelle
            # mit Wolken nicht sehen), wird die Abweichung in die kommende Nacht mitgenommen – kälter hält bis zum Morgen an (ab 9 Uhr Abbau), wärmer klingt nach ~4 h ab.
            anker = 0.0; ex = 0.0; jetzt = dt.datetime.now(TZ); jk = jetzt.strftime('%Y-%m-%dT%H:00')
            lv = live_messung().get(o[0])
            if lv is not None and jk in T and (T[idx[0]] <= jk <= T[idx[-1]] or (T[idx[0]] > jk and (dt.datetime.fromisoformat(T[idx[0]]).replace(tzinfo=TZ) - jetzt).total_seconds() < 6 * 3600)):
                kj = T.index(jk); sw0 = mx0 = 0.0
                for m in MODELLE:
                    w = gewicht(m, n); tt = H.get('temperature_2m_' + m)
                    if not w or not tt or tt[kj] is None: continue
                    b = (L.get('bias') or {}).get(m); sw0 += w; mx0 += w * (tt[kj] + (b[1] if b else 0.0))
                if sw0:
                    a_ = lv[0] - mx0 / sw0
                    if abs(a_) >= 1.0:
                        anker = max(-6.0, min(4.0, a_))
                        print('Live-Abgleich %s: gemessen %.1f, Modell %.1f -> %+.1f Grad in die Nacht' % (o[0], lv[0], mx0 / sw0, anker))
                    # 17.12.2026 Nacht-Check (Kingman): kühlt ein Ort abends windstill schnell ab, geht es meist noch weiter runter,
                    # als die Modelle rechnen (16./17.12.: Bad König 19 Uhr −1,1 Grad/h, danach noch −2,9 Grad). Zuschlag = Tempo × 2,5 h
                    # minus der Abkühlung, die die Mischung selbst noch erwartet; max. 4 Grad, nur 17–23 Uhr, nur Talorte, nur wenn der Ort schon ≥1 Grad kälter als das Modell ist.
                    tr = lv[3] if len(lv) > 3 else None
                    if tr and anker <= -1.0 and 17 <= jetzt.hour <= 23 and tr[0] <= -0.4 and tr[1] <= 3 and (lv[1] or 0) <= 3 and o[0] not in [h_[0] for h_ in HOEHEN]:
                        mm = []
                        for k_ in idx:
                            sw1 = mx1 = 0.0
                            for m in MODELLE:
                                w = gewicht(m, n); tt = H.get('temperature_2m_' + m)
                                if not w or not tt or tt[k_] is None: continue
                                b = (L.get('bias') or {}).get(m); sw1 += w; mx1 += w * (tt[k_] + (b[1] if b else 0.0))
                            if sw1 and T[k_] >= jk: mm.append(mx1 / sw1)
                        modell_fall = max(0.0, mx0 / sw0 - min(mm)) if mm else 0.0
                        extra = -min(4.0, max(0.0, -tr[0] * 2.5 - modell_fall))
                        # 18.12.2026 (Nachtbilanz 17./18.: Höchst/Bad König/Lützelbach 0,8–1,7 Grad zu kalt): ab 95 % Feuchte bildet sich meist
                        # Nebel/tiefe Wolke und bremst die Abkühlung -> nur halber Zuschlag
                        rh_ = lv[4] if len(lv) > 4 else None
                        if rh_ is not None and rh_ >= 95: extra *= 0.5
                        if extra <= -0.5 and (NACHT_CHECK_PAUSE == jetzt.date() or not NACHT_CHECK_AN):
                            print('Nacht-Check PAUSE (nur gemerkt) %s: %+.1f Grad' % (o[0], extra)); NACHT_HAETTE[o[0]] = extra
                        elif extra <= -0.5:
                            print('Nacht-Check %s: %.1f Grad/h, Wind %.0f km/h, Feuchte %s %% -> %+.1f Grad Zuschlag' % (o[0], tr[0], tr[1], rh_, extra))
                            NACHT_EXTRA[o[0]] = extra; ex = extra
            live_h = anker
            if not LIVE_ABGLEICH_AN: anker = 0.0   # 19.12.2026: nur im Hintergrund mitrechnen (live_haette), Werte bleiben reine Modellmischung
            def ank(k_):
                if ex:   # Zuschlag baut sich über ~3 h auf
                    dh_ = max(0.0, (dt.datetime.fromisoformat(T[k_]).replace(tzinfo=TZ) - jetzt).total_seconds() / 3600)
                    zt_ = dt.datetime.fromisoformat(T[k_]).replace(tzinfo=TZ); neun_ = (jetzt + dt.timedelta(hours=1 if jetzt.hour < 9 else 25)).replace(hour=9, minute=0, second=0, microsecond=0)
                    zus = ex * min(1.0, dh_ / 3.0) * math.exp(-max(0.0, (zt_ - neun_).total_seconds() / 3600) / 3.0)
                else: zus = 0.0
                return zus + _ank(k_)
            def _ank(k_):
                if not anker: return 0.0
                zt = dt.datetime.fromisoformat(T[k_]).replace(tzinfo=TZ)
                if anker > 0: return anker * math.exp(-max(0.0, (zt - jetzt).total_seconds() / 3600) / 4.0)
                # kälter (Kaltluftsee): hält die ganze Nacht, erst ab 9 Uhr mischt die Sonne die Luft durch
                neun = (jetzt + dt.timedelta(hours=1 if jetzt.hour < 9 else 25)).replace(hour=9, minute=0, second=0, microsecond=0)
                return anker * math.exp(-max(0.0, (zt - neun).total_seconds() / 3600) / 3.0)
            sw = tn = 0.0; cw = cc = 0.0; ja = 0.0; vw = vv = 0.0
            for m in MODELLE:
                w = gewicht(m, n); tt = H.get('temperature_2m_' + m)
                if not w or not tt: continue
                g = lambda k_, key: (H.get(key + '_' + m) or [None] * len(T))[k_]
                b = (L.get('bias') or {}).get(m); kor = b[1] if b else 0.0
                vals = [tt[k] + kor + ank(k) for k in idx if tt[k] is not None]
                if not vals: continue
                sw += w; tn += w * min(vals)
                c = [g(k, 'cloud_cover') for k in idx if g(k, 'cloud_cover') is not None]
                if c: cw += w; cc += w * sum(c) / len(c)
                v_ = [g(k, 'wind_speed_10m') for k in idx if g(k, 'wind_speed_10m') is not None]
                if v_: vw += w; vv += w * sum(v_) / len(v_)
                eis = False
                for k in idx:
                    if T[k][:10] != tag or int(T[k][11:13]) < 3 or tt[k] is None: continue
                    t_ = tt[k] + kor + ank(k); td = g(k, 'dew_point_2m'); wo = g(k, 'cloud_cover'); wi = g(k, 'wind_speed_10m') or 0
                    td = None if td is None else td + kor + ank(k)
                    nass = any((g(j, 'precipitation') or 0) >= 0.1 for j in range(max(0, k - 6), k + 1))
                    if t_ <= 0 and (nass or (td is not None and td >= t_ - 1.5)): eis = True
                    elif t_ <= 2 and wo is not None and wo <= 30 and wi <= 8 and td is not None and td >= t_ - 3: eis = True
                ja += w if eis else 0
            if sw:
                orte[o[0]] = dict(tmin=round(tn / sw), tn=tn / sw, wolken=round(cc / cw) if cw else None, wind=round(vv / vw, 1) if vw else None, kratzen_p=round(100 * ja / sw))
                if NACHT_HAETTE.get(o[0]): orte[o[0]]['check_haette'] = NACHT_HAETTE.pop(o[0])
                if anker: orte[o[0]]['live'] = round(anker, 1)
                if live_h and not LIVE_ABGLEICH_AN: orte[o[0]]['live_haette'] = round(live_h, 1)
                if ex:
                    orte[o[0]]['trend'] = ex
                    if orte[o[0]]['tmin'] <= 2: NACHT_CHECK.append('%s bis %d °C' % (WEB_NAMEN.get(o[0], o[0]), orte[o[0]]['tmin']))
                # klare, windstille Nacht trotz Modell-Wolken: Station deutlich kälter, Nebel/klar gemeldet, kaum Wind -> wie klare Nacht werten
                if anker <= -1.5 and lv and (lv[1] or 0) <= 3 and o[0] not in [h[0] for h in HOEHEN]:
                    orte[o[0]]['wolken'] = min(orte[o[0]]['wolken'] if orte[o[0]]['wolken'] is not None else 100, 30); d['nacht_klar'] = True
        if len(orte) < 4: continue
        bk_ = orte.get('Bad König') or {}
        p_ = kls_anteil(bk_.get('wolken'), bk_.get('wind'))
        for k, v in orte.items():   # 19.12.2026: Kaltluftsee-Anteil nur im Hintergrund (kls_haette), solange KLS_VOLL = 0
            if k not in hoehen_n and 'tn' in v and not KLS_VOLL: v['kls_haette'] = round(p_ * -3.0, 1)
        for k, v in orte.items():
            if k in hoehen_n or 'tn' not in v: continue
            v['ohne_kls'] = v['tmin']; v['tmin'] = round(v['tn'] + p_ * KLS_VOLL); v['kls'] = p_
        d['kls_anteil'] = p_
        # 18.12.2026 (Nachtbilanz 17./18.: Brombachtal, Michelstadt, Reichelsheim, Mossautal 1,2–2,5 Grad zu warm, weil der Nacht-Check
        # dort nicht griff): erkennt der Check in einem Teil der Täler einen Kaltluftsee, werden die übrigen Talorte mit dem halben
        # mittleren Zuschlag abgesenkt (nicht unter den kältesten korrigierten Ort)
        mit = [v['trend'] for k, v in orte.items() if v.get('trend') and k not in hoehen_n]
        if mit:
            z_ = 0.5 * sum(mit) / len(mit); kalt_ = min(v['tmin'] for k, v in orte.items() if v.get('trend') and k not in hoehen_n)
            for k, v in orte.items():
                if k in hoehen_n or v.get('trend'): continue
                neu_ = max(kalt_, round(v['tmin'] + z_))
                if neu_ < v['tmin']: print('Nacht-Check mitgezogen %s: %d -> %d Grad' % (k, v['tmin'], neu_)); v['tmin'] = neu_; v['mit'] = round(z_, 1)
        tal = {k: v for k, v in orte.items() if k not in hoehen_n}; hoch = {k: v for k, v in orte.items() if k in hoehen_n}
        # Ort kratzt nur, wenn auch sein Tiefstwert auf der Karte dazu passt (<= 0 Grad, oder <= 2 Grad in klarer Nacht)
        kr = [k for k, v in orte.items() if v['kratzen_p'] >= 50 and (v['tmin'] <= 0 or (v['tmin'] <= 2 and (v['wolken'] if v['wolken'] is not None else 100) <= 40))]
        kr_tal = [k for k in kr if k not in hoehen_n]
        stufe = 'ueberall' if tal and len(kr_tal) * 2 >= len(tal) else 'stellenweise' if kr else 'keins'
        wl = [v['wolken'] for v in orte.values() if v['wolken'] is not None]
        # Regen in der Nacht aus den Stundenwerten der Grafik (an die gemeinsame Einstufung angeglichen): 20–4 Uhr und gegen Morgen 5–7 Uhr
        vor = days[n - 1].get('stunden') if n > 0 else []
        h1 = [x for x in (vor or []) if x['h'] >= 20] + [x for x in (d.get('stunden') or []) if x['h'] <= 4]
        h2 = [x for x in (d.get('stunden') or []) if 5 <= x['h'] <= 7]
        rg = lambda hs: stufe_aus(max(x['rp'] for x in hs), sum(x['mm'] for x in hs), 0) if hs else 'trocken'
        sn = bool(((days[n - 1].get('nied') or {}) if n > 0 else {}).get('schnee_tal') or (d.get('nied') or {}).get('schnee_tal'))
        d['nacht'] = dict(regen=rg(h1), regen_morgen=rg(h2), schnee=sn, orte=orte, kratzen=stufe, kratzen_orte=kr, nur_hoehen=bool(kr) and not kr_tal,
                          tal_min=min(v['tmin'] for v in tal.values()) if tal else None, tal_max=max(v['tmin'] for v in tal.values()) if tal else None,
                          hoch_min=min(v['tmin'] for v in hoch.values()) if hoch else None, wolken=round(sum(wl) / len(wl)) if wl else None)
        # 04.12.2026 (Kingman: „Tiefstwert immer von heute auf morgen“): der Tiefstwert eines Tages ist überall die Nacht DAVOR
        # (20–8 Uhr) statt des Kalendertags 0–24 Uhr (der schon die folgende Nacht anschneidet). Alter Wert bleibt in tmin_tag.
        tv = [v['tmin'] for v in tal.values()]; hv = [v['tmin'] for v in hoch.values()]
        if tv:
            d.setdefault('tmin_tag', d['tmin']); d.setdefault('frost_min_tag', d.get('frost_min', d['tmin']))
            d['tmin'] = min(round(sum(tv) / len(tv)), round(d['tmax'])); d['frost_min'] = min(tv)
        if hv and d.get('hoch') and d['hoch'].get('tmin') is not None:
            d['hoch'].setdefault('tmin_tag', d['hoch']['tmin']); d['hoch']['tmin'] = min(round(sum(hv) / len(hv)), round(d['hoch'].get('tmax', 99)))
        print('Nacht vor %s: Kratzen %s %s, Täler %s bis %s Grad, Höhen %s Grad, Wolken %s %%' % (
            tag, stufe, kr, d['nacht']['tal_min'], d['nacht']['tal_max'], d['nacht']['hoch_min'], d['nacht']['wolken']))


def kratzen_stufe(d):
    """Kratz-Stufe der Nacht vor Tag d ('ueberall' / 'stellenweise' / 'keins'); ohne neue Einstufung die alte Frost-Regel."""
    N = d.get('nacht')
    if N: return N['kratzen']
    return 'ueberall' if d.get('frost_min', d['tmin']) <= 0 else 'keins'


def kratzen_text(d):
    """Kurzer Hinweis zum Scheibenkratzen aus der Einstufung oder None."""
    st = kratzen_stufe(d); N = d.get('nacht') or {}
    if st == 'ueberall': return 'Morgens Scheiben kratzen!'
    if st == 'stellenweise':
        o = N.get('kratzen_orte') or []
        ort = ' und '.join(o) if len(o) <= 2 else ', '.join(o[:-1]) + ' und ' + o[-1]
        return ('Auf den Höhen Scheiben kratzen (%s)' if N.get('nur_hoehen') else 'Stellenweise Scheiben kratzen (%s)') % ort
    return None


NASS_CODES = (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99)
STUFEN = ('trocken', 'vereinzelt', 'schauer', 'regen', 'gewitter')


def stufe_aus(P, S, G):
    """Einheitliche Regen-Einstufung aus max. Regen-Anteil P (%), Menge S (l/m²) und Gewitter-Anteil G (%)."""
    if P < 10 or (P < 20 and S < 0.05): return 'trocken'
    if G >= 30 and P >= 30: return 'gewitter'
    if P < 30: return 'vereinzelt'
    if P >= 60 and S >= 1: return 'regen'
    return 'schauer'


# 08.12.2026 (Kingman, „BITTE JA“): DWD MOSMIX als zusätzliche Quelle für die Niederschlagsart (gefrierender Regen, Schnee, Schneeregen).
# MOSMIX = statistisch nachbearbeitete DWD-Punktvorhersage (berücksichtigt Erfahrung an der Station). Tal: Michelstadt (K2507, 204 m),
# Höhen: Michelstadt-Vielbrunn (10648, 453 m) und Beerfelden (K2667, 450 m). Fehlt MOSMIX, gilt die bisherige Regel.
MOS_TAL = ['K2507']
MOS_HOCH = ['10648', 'K2667']
MOS = None
MOS_GEFR = (56, 57, 66, 67)
MOS_SCHNEE = tuple(range(70, 80)) + (85, 86)
MOS_MIX = (68, 69, 83, 84)


def mosmix():
    """Lädt MOSMIX_L der drei Stationen. Ergebnis: {Station: {'YYYY-MM-DDTHH' (Ortszeit, Ende der Stunde): dict(t, rr, ww, P, S, Z)}}."""
    global MOS
    if MOS is not None: return MOS
    MOS = {}
    import zipfile, io, re
    for sid in MOS_TAL + MOS_HOCH:
        try:
            url = 'https://opendata.dwd.de/weather/local_forecasts/mos/MOSMIX_L/single_stations/%s/kml/MOSMIX_L_LATEST_%s.kmz' % (sid, sid)
            raw = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'wetter-badkoenig.de facebook-bot'}), timeout=40).read()
            z = zipfile.ZipFile(io.BytesIO(raw)); kml = z.read(z.namelist()[0]).decode('utf-8', 'replace')
            zeiten = re.findall(r'<dwd:TimeStep>([^<]+)</dwd:TimeStep>', kml)
            def el(name):
                m = re.search(r'elementName="%s">\s*<dwd:value>([^<]*)</dwd:value>' % name, kml)
                if not m: return [None] * len(zeiten)
                out = []
                for v in m.group(1).split():
                    try: out.append(None if v == '-' else float(v))
                    except ValueError: out.append(None)
                return (out + [None] * len(zeiten))[:len(zeiten)]
            TTT, RR, WW, P, S, Z = el('TTT'), el('RR1c'), el('ww'), el('wwP'), el('wwS'), el('wwF')   # wwF = gefrierender Regen (wwZ wäre Sprühregen)
            st = {}
            for i, t in enumerate(zeiten):
                lok = dt.datetime.strptime(t[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc).astimezone(TZ)
                st[lok.strftime('%Y-%m-%dT%H')] = dict(t=None if TTT[i] is None else round(TTT[i] - 273.15, 1), rr=RR[i], ww=None if WW[i] is None else int(WW[i]),
                                                       P=P[i], S=S[i], Z=Z[i])
            MOS[sid] = st
        except Exception as e:
            print('MOSMIX %s nicht abrufbar:' % sid, e)
    print('MOSMIX geladen:', {k: len(v) for k, v in MOS.items()})
    return MOS


def mos_art(stationen, tag, a, b):
    """Niederschlagsart laut MOSMIX für die Stunden [a, b) des Tages (Stundenwert gilt für die Stunde davor).
    Liefert None (keine Daten) oder dict(nass, gefr, schnee, mix, regen, p, tmin)."""
    M = mosmix(); x = []
    for sid in stationen:
        st = M.get(sid) or {}
        for h in range(a + 1, b + 1):
            k = (dt.date.fromisoformat(tag) + dt.timedelta(days=h // 24)).isoformat() + 'T%02d' % (h % 24)
            if k in st: x.append(st[k])
    if not x: return None
    nass = [v for v in x if (v['ww'] or 0) >= 50 or ((v['rr'] or 0) >= 0.1 and (v['P'] or 0) >= 40)]
    gefr = any((v['ww'] or 0) in MOS_GEFR or ((v['Z'] or 0) >= 25 and (v['P'] or 0) >= 40) for v in x)
    schnee = any((v['ww'] or 0) in MOS_SCHNEE or ((v['S'] or 0) >= 50 and (v['P'] or 0) >= 40) for v in x)
    mix = any((v['ww'] or 0) in MOS_MIX for v in x)
    ts = [v['t'] for v in x if v['t'] is not None]
    return dict(nass=bool(nass) or gefr or schnee or mix, gefr=gefr, schnee=schnee, mix=mix, regen=bool(nass) and not (gefr or schnee or mix),
                p=round(max((v['P'] or 0) for v in x)), tmin=min(ts) if ts else None)


def dwd_warn_zeit(woerter, tag, a, b):
    """True, wenn eine amtliche DWD-Warnung (Überschrift enthält eines der Wörter) den Abschnitt [a, b) Uhr des Tages überlappt."""
    t0 = dt.datetime.fromisoformat(tag).replace(tzinfo=TZ) + dt.timedelta(hours=a); t1 = t0 + dt.timedelta(hours=b - a)
    for w_, info in WARN_INFO.items():
        if not any(x in w_.upper() for x in woerter): continue
        try:
            von = dt.datetime.fromisoformat(info['von']) if info.get('von') else None
            bis = dt.datetime.fromisoformat(info['bis']) if info.get('bis') else None
        except Exception: continue
        if (von is None or von < t1) and (bis is None or bis > t0): return True
    return False


def niederschlag(days):
    """EINE Grundlage für alles, was über Regen gesagt/gezeigt wird (Max, Facebook, Instagram, Grafiken):
    Stundenwerte aller sechs Kreis-Orte × Modelle (gewichtet wie die Vorhersage).
    Je Stunde: p = Anteil mit Niederschlag >= 0,1 l/m², mm = gewichtetes Mittel, Schnee-Anteil Tal/Höhen, Gewitter-Anteil.
    Ergebnis: d['nied'] (Stufe für Tag, Vormittag, Nachmittag, Abend; Schnee Tal/Höhen) – und rp, rp_vm/nm/ab, regen,
    code sowie die Stundenwerte der Grafik werden daran angeglichen, damit nichts mehr widersprüchlich ist."""
    orte = [(o[0] in [h[0] for h in HOEHEN], ort_daten(*o)) for o in TAELER + HOEHEN]
    orte = [(hoch, x['hourly']) for hoch, x in orte if x and x.get('hourly')]
    if not orte: return
    for n, d in enumerate(days):
        tag = d['datum'].isoformat(); std = {}
        for hoch, H in orte:
            T = H.get('time') or []
            for k, t in enumerate(T):
                if t[:10] != tag: continue
                h = int(t[11:13]); e = std.setdefault(h, dict(w=0.0, nw=0.0, mm=0.0, g=0.0, sn_t=[0.0, 0.0], sn_h=[0.0, 0.0], tt=[0.0, 0.0], th=[0.0, 0.0]))
                for m in MODELLE:
                    w = gewicht(m, n); p = (H.get('precipitation_' + m) or [None] * len(T))[k]
                    if not w or p is None: continue
                    sf = (H.get('snowfall_' + m) or [None] * len(T))[k] or 0; c = (H.get('weather_code_' + m) or [None] * len(T))[k] or 0
                    e['w'] += w; e['mm'] += w * p
                    tm = (H.get('temperature_2m_' + m) or [None] * len(T))[k]   # 07.12.2026: Temperatur für gefrierenden Regen / Schneeregen
                    if tm is not None: z = e['th'] if hoch else e['tt']; z[0] += w; z[1] += w * tm
                    if p >= 0.1:
                        e['nw'] += w; e['g'] += w if c >= 95 else 0
                        z = e['sn_h'] if hoch else e['sn_t']; z[0] += w; z[1] += w if sf > 0 else 0
        if not std: continue
        H_ = {h: dict(p=round(100 * e['nw'] / e['w']), mm=e['mm'] / e['w'], g=100 * e['g'] / e['w'],
                      sn_t=(e['sn_t'][1] / e['sn_t'][0]) if e['sn_t'][0] else 0, sn_h=(e['sn_h'][1] / e['sn_h'][0]) if e['sn_h'][0] else 0,
                      tt=(e['tt'][1] / e['tt'][0]) if e['tt'][0] else None, th=(e['th'][1] / e['th'][0]) if e['th'][0] else None)
              for h, e in std.items() if e['w']}
        def teil(a, b):
            x = [v for h, v in H_.items() if a <= h < b]
            if not x: return dict(stufe='trocken', p=0, mm=0.0)
            P = max(v['p'] for v in x); S = sum(v['mm'] for v in x); G = max(v['g'] for v in x)
            nass = [v for v in x if v['p'] >= 30]
            nass_h = [h for h, v in H_.items() if a <= h < b and v['p'] >= 30]
            # 07.12.2026 (Kingman, DWD: gefrierender Regen/Schneeregen): Niederschlagsart aus Temperatur + Schnee-Anteil
            gefr = any(v['tt'] is not None and v['tt'] <= 0.3 and v['sn_t'] < 0.5 for v in nass)          # Regen auf gefrorenen Boden im Tal
            # 08.12.2026 (Kingman: „Webseite sieht Schnee, obwohl andere Modelle ihn nicht sehen“): Schneeregen nur, wenn die Modelle
            # wirklich Schnee mitrechnen (gewichteter Anteil ≥ 0,5, also mindestens die Hälfte) UND es höchstens 1,5 °C hat – die Temperatur allein reicht nicht.
            mix = any(v['sn_t'] >= 0.5 and v['tt'] is not None and v['tt'] <= 1.5 for v in nass)   # 08.12.2026: ohne Temperatur kein Schneeregen   # mind. die Hälfte der Modelle
            matsch = any(v['sn_h'] >= 0.5 and v['th'] is not None and v['th'] <= 0.5 for v in nass)       # Höhen: mindestens die Hälfte der Modelle
            flocken_h = not matsch and any(v['sn_h'] > 0 and v['th'] is not None and v['th'] <= 1.0 for v in nass)   # nur einzelne Modelle → „örtlich ein paar Flocken“
            schnee_tal = bool(nass) and sum(v['sn_t'] for v in nass) / len(nass) >= 0.5
            schnee_hoch = bool(nass) and sum(v['sn_h'] for v in nass) / len(nass) >= 0.5
            # 08.12.2026 (Kingman, Korrektur 1): gefrierender Regen auch auf gefrorenem Boden – Regen bis ca. 1 °C nach einer Frostnacht
            # (in den 6 Stunden davor im Tal höchstens −0,5 °C).
            def frost_vorher(h):
                w_ = [H_[j]['tt'] for j in range(h - 6, h) if j in H_ and H_[j]['tt'] is not None]
                return bool(w_) and min(w_) <= -0.5
            boden = any(H_[h]['tt'] is not None and H_[h]['tt'] <= 1.0 and H_[h]['sn_t'] < 0.5 and frost_vorher(h) for h in nass_h)
            # 08.12.2026 (Kingman, „BITTE JA“): DWD MOSMIX hat bei der Niederschlagsart Vorrang vor der Temperaturregel.
            mt = mh = None
            try: mt = mos_art(MOS_TAL, tag, a, b); mh = mos_art(MOS_HOCH, tag, a, b)
            except Exception as e: print('MOSMIX-Auswertung nicht möglich:', e)
            quelle = 'modelle'
            if mt and (nass or mt['nass']):
                quelle = 'mosmix'
                gefr = mt['gefr']
                schnee_tal = mt['schnee'] and not mt['gefr'] and (schnee_tal or not nass)   # Schnee nur, wenn die Modelle nicht klar Regen rechnen
                mix = not schnee_tal and not mt['gefr'] and (mt['mix'] or mt['schnee'])      # MOSMIX Schnee, Modelle Regen → Schneeregen
            if mh and (nass or mh['nass']):
                schnee_hoch = mh['schnee']; matsch = mh['schnee'] or (mh['mix'] and matsch); flocken_h = not matsch and mh['mix']
            gefr = gefr or boden
            # 08.12.2026 (Kingman, Korrektur 2): amtliche DWD-Warnungen fließen ein
            dwd_gefr = dwd_warn_zeit(('GLATTEIS',), tag, a, b)
            dwd_schnee = dwd_warn_zeit(('SCHNEEFALL', 'SCHNEEVERWEHUNG'), tag, a, b)
            if dwd_gefr: gefr = True; schnee_tal = False; mix = False
            if dwd_schnee and not schnee_tal: matsch = True; flocken_h = False; schnee_hoch = True
            st = stufe_aus(P, S, G)
            if st == 'trocken' and ((mt and mt['nass'] and mt['p'] >= 40) or (mh and mh['nass'] and mh['p'] >= 40) or dwd_gefr or dwd_schnee): st = 'vereinzelt'
            return dict(stufe=st, p=P, mm=round(S, 1),
                        schnee_tal=schnee_tal, schnee_hoch=schnee_hoch,
                        gefr=gefr, mix=mix, matsch=matsch, flocken_h=flocken_h, boden=boden and not (mt and mt['gefr']),
                        dwd_gefr=dwd_gefr, dwd_schnee=dwd_schnee, quelle=quelle)
        N = dict(tag=teil(6, 24), vm=teil(6, 12), nm=teil(12, 18), ab=teil(18, 24), nacht=teil(0, 6), fa=teil(16, 19), mi=teil(12, 19))
        d['nied'] = dict(stufe=N['tag']['stufe'], vm=N['vm']['stufe'], nm=N['nm']['stufe'], ab=N['ab']['stufe'],
                         p=N['tag']['p'], mm=N['tag']['mm'], schnee_tal=N['tag'].get('schnee_tal', False), schnee_hoch=N['tag'].get('schnee_hoch', False),
                         fa=N['fa']['stufe'], fa_schnee=N['fa'].get('schnee_tal', False),
                         mi=N['mi']['stufe'], mi_p=N['mi']['p'], mi_mm=N['mi']['mm'], mi_schnee=N['mi'].get('schnee_tal', False),
                         gefr=any(N[k].get('gefr') for k in ('vm', 'nm', 'ab')), gefr_wann=[k for k in ('vm', 'nm', 'ab') if N[k].get('gefr')],
                         mix_wann=[] if N['tag'].get('schnee_tal') else [k for k in ('vm', 'nm', 'ab') if N[k].get('mix') or N[k].get('schnee_tal')],   # 08.12.2026: je Tageszeit (Tag ohne Schnee → Schnee-Abschnitt = Schneeregen)
                         mix=not N['tag'].get('schnee_tal') and any(N[k].get('mix') or N[k].get('schnee_tal') for k in ('vm', 'nm', 'ab')),   # Tag = irgendein Abschnitt (gleiche Regel wie mix_wann)
                         matsch=N['tag'].get('matsch', False), flocken_h=N['tag'].get('flocken_h', False) and not N['nacht'].get('matsch', False),
                         nacht=N['nacht']['stufe'], nacht_gefr=N['nacht'].get('gefr', False), nacht_matsch=N['nacht'].get('matsch', False),
                         nacht_schnee=N['nacht'].get('schnee_tal', False), nacht_mix=N['nacht'].get('mix', False),
                         # 08.12.2026: Herkunft – DWD-Warnung / gefrorener Boden / MOSMIX
                         dwd_gefr_wann=[k for k in ('vm', 'nm', 'ab') if N[k].get('dwd_gefr')], nacht_dwd_gefr=N['nacht'].get('dwd_gefr', False),
                         dwd_schnee_wann=[k for k in ('vm', 'nm', 'ab') if N[k].get('dwd_schnee')], nacht_dwd_schnee=N['nacht'].get('dwd_schnee', False),
                         boden=any(N[k].get('boden') for k in ('nacht', 'vm', 'nm', 'ab')), quelle=N['tag'].get('quelle', 'modelle'))
        d['rp'], d['rp_vm'], d['rp_nm'], d['rp_ab'] = N['tag']['p'], N['vm']['p'], N['nm']['p'], N['ab']['p']
        d['regen'] = round(sum(v['mm'] for v in H_.values()), 1)
        st_ = d['nied']['stufe']; c = d['code']
        # Wettersymbol an die Einstufung angleichen: nass nur, wenn es wirklich nach Regen aussieht
        if st_ in ('trocken', 'vereinzelt') and c in NASS_CODES:
            if d['nied']['schnee_tal'] and st_ == 'vereinzelt': pass
            else: c = 1 if d.get('sonne', 0) >= 7 else 2 if d.get('sonne', 0) >= 4 else 3
        elif st_ == 'gewitter': c = 95
        elif st_ in ('schauer', 'regen'):
            if d['nied']['schnee_tal']: c = 73 if st_ == 'regen' else 85
            elif st_ == 'regen' and (c not in NASS_CODES or c >= 80 or 71 <= c <= 77): c = 63 if d['nied']['mm'] >= 5 else 61   # 07.12.2026: kein Schnee-Symbol, wenn die Einstufung im Tal keinen Schnee sieht
            elif st_ == 'schauer' and (c not in NASS_CODES or c >= 95 or 71 <= c <= 77 or c in (85, 86)): c = 80
        if c != d['code']: print('Wettersymbol %s angeglichen: %s -> %s (Regen-Stufe %s, %s %%)' % (tag, d['code'], c, st_, d['rp']))
        d['code'] = c
        # 24.11.2026: Schnee nach Menge abstufen (einzelne Flocken / leichter Schneefall / Schnee)
        if 71 <= c <= 77 or c in (85, 86):
            cm_ = max(d.get('schnee') or 0, (d.get('tal') or {}).get('schnee_cm') or 0)
            d['schnee_stufe'] = 'schnee' if cm_ >= 1 else 'leicht' if (d['nied'].get('mm') or 0) >= 0.5 else 'flocken'
        if d.get('tal'): d['tal']['code'] = c
        if d.get('hoch'): d['hoch']['schnee'] = bool(d['nied']['schnee_hoch'] or d['nied']['schnee_tal'])   # 07.12.2026 (Kingman): Schnee auf den Höhen nur nach der gemeinsamen Einstufung
        # Stundenwerte der Grafik: Regenrisiko/-menge aus derselben Grundlage, Symbole passend
        for x in d.get('stunden') or []:
            v = H_.get(x['h'])
            if not v: continue
            x['rp'] = v['p']; x['mm'] = round(v['mm'], 1)
            if v['p'] < 30 and x.get('code', 0) in NASS_CODES: x['code'] = 3
            elif v['p'] >= 30 and x.get('code', 0) not in NASS_CODES: x['code'] = 80


def sicherheit(days):
    """Präzision 2.0: Wie einig sind sich ICON-D2, AROME, ECMWF und ICON-EU? -> d['sicher'] = hoch / mittel / gering,
    d['modelle_nass'] = Anteil der Modelle mit Regen (>= 1 mm). Gleiche Schwellen wie auf der Website."""
    try:
        mm = get('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&models=icon_d2,meteofrance_arome_france_hd,ecmwf_ifs025,icon_eu'
                 '&daily=temperature_2m_max,precipitation_sum&forecast_days=8&timezone=Europe%%2FBerlin' % (LAT, LON))['daily']
    except Exception as e:
        print('Modellvergleich nicht möglich:', e); return
    for d in days:
        tag = d['datum'].isoformat()
        if tag not in mm['time']: continue
        i = mm['time'].index(tag)
        tx, rr = [], []
        for m in ('icon_d2', 'meteofrance_arome_france_hd', 'ecmwf_ifs025', 'icon_eu'):
            a = (mm.get('temperature_2m_max_' + m) or [None] * (i + 1))[i]
            b = (mm.get('precipitation_sum_' + m) or [None] * (i + 1))[i]
            if a is not None: tx.append(a)
            if b is not None: rr.append(b)
        if len(tx) < 2: continue
        streu = statistics.pstdev(tx)
        p = sum(1 for x in rr if x >= 1) / len(rr) if rr else 0
        dis = 4 * p * (1 - p)
        d['sicher'] = 'gering' if streu >= 2.2 or dis >= 0.95 else 'mittel' if streu >= 1.2 or dis >= 0.7 else 'hoch'
        d['modelle_nass'] = round(p, 2)


def praezision(om, st):
    """Wie die Präzisions-Vorhersage der Website: für 0–48 h DWD ICON-D2 (70 %) + DWD MOSMIX (30 %),
    Regen 60/40, Böen mit dem an der Station gelernten Windfaktor. Liefert {'JJJJ-MM-TTTHH': {...}}, Windfaktor."""
    nah, wf = {}, 1.0
    try:
        d2 = get('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&models=icon_d2'
                 '&hourly=temperature_2m,precipitation,wind_speed_10m,wind_gusts_10m&past_days=1&forecast_days=2'
                 '&timezone=Europe%%2FBerlin' % (LAT, LON))['hourly']
    except Exception as e:
        print('ICON-D2 nicht abrufbar:', e); return nah, wf
    mos = {}
    try:
        h = dt.datetime.now(TZ).date()
        for r in get('https://api.brightsky.dev/weather?lat=%s&lon=%s&date=%s&last_date=%s&tz=Europe/Berlin'
                     % (LAT, LON, (h - dt.timedelta(days=1)).isoformat(), (h + dt.timedelta(days=2)).isoformat())).get('weather') or []:
            mos[r['timestamp'][:13]] = r
    except Exception as e:
        print('MOSMIX nicht abrufbar:', e)
    def mix(a, b, wa):
        if a is None: return b
        return a if b is None else wa * a + (1 - wa) * b
    for k, t in enumerate(d2['time']):
        m = mos.get(t[:13], {})
        nah[t[:13]] = dict(t2=d2['temperature_2m'][k], tm=m.get('temperature'),
                           regen=mix(d2['precipitation'][k], m.get('precipitation'), 0.6),
                           boe=mix(d2['wind_gusts_10m'][k], m.get('wind_gust_speed'), 0.7))
    # Windfaktor: Stationswind / Modellwind der letzten 7 Tage (wie auf der Website)
    try:
        idx = {t[:13]: i for i, t in enumerate(om['hourly']['time'])}
        sw = mw = 0
        for o in st:
            i = idx.get(dt.datetime.fromtimestamp(o['epoch'], TZ).strftime('%Y-%m-%dT%H'))
            v = (o.get('metric') or {}).get('windspeedAvg'); mv = om['hourly']['wind_speed_10m'][i] if i is not None else None
            if v is not None and mv is not None and mv > 3: sw += v; mw += mv
        if mw > 20: wf = max(0.4, min(1.5, sw / mw))
    except Exception:
        pass
    return nah, wf


def tagwert(nah, tag, feld, fn, ersatz, faktor=1.0):
    """Tageswert aus den Präzisionsstunden – nur wenn der Tag komplett abgedeckt ist, sonst Tageswert des Modells."""
    v = [x[feld] for t, x in nah.items() if t[:10] == tag and x[feld] is not None]
    if len(v) < 24: return ersatz
    return round(fn(v) * faktor, 1)


def korrigierte_stunden(om, st, nah=None):
    """Stündliche Temperaturen je Tag: vergangene Stunden = Messwerte der Station,
    künftige = Modell + gelernte Korrektur nach Wetterlage (data/lernen-bias.json) + Anker am aktuellen Messwert."""
    try:
        sys.path.insert(0, os.path.dirname(__file__))
        from lernen import lage, block
        B = json.load(open(os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'lernen-bias.json'), encoding='utf-8'))
        if B.get('tage', 0) < 3: return {}
    except Exception as e:
        print('Keine gelernte Korrektur:', e); return {}
    Hh = om['hourly']; jetzt = dt.datetime.now(TZ)
    gemessen = {}
    for o in st:
        v = (o.get('metric') or {}).get('tempAvg')
        if v is not None: gemessen[dt.datetime.fromtimestamp(o['epoch'], TZ).strftime('%Y-%m-%dT%H')] = v
    try:
        cur = station_direkt() or get('https://api.weather.com/v2/pws/observations/current?stationId=%s&format=json&units=m&apiKey=%s' % (STATION, WU_KEY))
        jetzt_t = cur['observations'][0]['metric']['temp']
    except Exception:
        jetzt_t = None
    out, anker = {}, None
    for k, t in enumerate(Hh['time']):
        m = Hh['temperature_2m'][k]
        if m is None: continue
        zt = dt.datetime.fromisoformat(t).replace(tzinfo=TZ)
        if zt <= jetzt - dt.timedelta(hours=1) and t[:13] in gemessen:
            v = gemessen[t[:13]]
        else:
            b_ = B['bias'][lage(Hh['cloud_cover'][k], Hh['wind_speed_10m'][k])][block(zt.hour)]
            p_ = (nah or {}).get(t[:13]) or {}
            if p_.get('t2') is not None:   # 0–48 h: ICON-D2 korrigiert 70 % + MOSMIX 30 %
                v = p_['t2'] + b_ if p_.get('tm') is None else 0.7 * (p_['t2'] + b_) + 0.3 * p_['tm']
            else:
                v = m + b_
            dh = (zt - jetzt).total_seconds() / 3600
            if anker is None and jetzt_t is not None and dh >= -1:
                anker = max(-8, min(8, jetzt_t - v))
            if anker is not None:
                v += anker * math.exp(-max(0, dh) / 5)
        out.setdefault(t[:10], []).append(v)
    return out


def demo():
    t = dt.datetime.now(TZ).date()
    base = [dict(code=2, tmax=11, tmin=-2, regen=0, rp=10, boe=25, sonne=5.2, schnee=0, rp_vm=0, rp_nm=10, rp_ab=5),
            dict(code=61, tmax=9, tmin=3, regen=4.2, rp=80, boe=48, sonne=0.5, schnee=0, rp_vm=20, rp_nm=80, rp_ab=60)]
    return [dict(base[k % 2], datum=t + dt.timedelta(days=k)) for k in range(7)], (['Amtliche WARNUNG vor FROST'] if '--demo-warn' in sys.argv else [])


# ---------- Wettertexte ----------
def wort(c):
    if c == 0: return 'sonnig'
    if c in (1, 2): return 'heiter bis wolkig'
    if c == 3: return 'bedeckt'
    if c in (45, 48): return 'neblig'
    if 51 <= c <= 57: return 'Nieselregen'
    if 61 <= c <= 67: return 'Regen'
    if 71 <= c <= 77 or c in (85, 86): return 'Schnee'
    if 80 <= c <= 82: return 'Schauer'
    if c >= 95: return 'Gewitter'
    return 'wechselhaft'


def wort_d(d):
    """Wetterwort für einen Tag, Schnee nach Menge abgestuft (24.11.2026)."""
    w = wort(d['code'])
    if w == 'Schnee': w = {'flocken': 'einzelne Flocken', 'leicht': 'leichter Schneefall'}.get(d.get('schnee_stufe'), w)
    return w


def emoji(c):
    return {'sonnig': '☀️', 'heiter bis wolkig': '⛅', 'bedeckt': '☁️', 'neblig': '🌫️', 'Nieselregen': '🌦️',
            'Regen': '🌧️', 'Schnee': '❄️', 'Schauer': '🌦️', 'Gewitter': '⛈️'}.get(wort(c), '🌤️')


def wbgt(t, rh, s=None, ws=None):
    """Hitzestress WBGT (Schätzung, 22.11.2026): Schatten-Näherung des australischen Wetterdienstes
    0,567·T + 0,393·e + 3,94 (e = Dampfdruck hPa) plus Zuschlag bei starker Sonne (bis +2 °C bei 1000 W/m², weniger bei Wind)."""
    if t is None or rh is None: return None
    e = rh / 100 * 6.105 * math.exp(17.27 * t / (237.7 + t))
    w = 0.567 * t + 0.393 * e + 3.94
    if s is not None and s > 500: w += min(2, (s - 500) / 250) / (1 + (ws or 0) / 20)
    return w


def frost_stufe(lo, ruhig=False):
    """19.12.2026 (Kingman): Frost-Wortwahl nach dem kältesten Talwert (2 m) – gilt für Videos und Posts.
    unter −1 → 'frost' (wie bisher), 0 bis −1 → 'moeglich' („Frost möglich“),
    1 → 'boden' („Bodenfrost möglich“), 2 → 'boden' nur ohne dichte Wolken/Wind, sonst None."""
    if lo is None: return None
    r = round(lo)
    if r < -1: return 'frost'
    if r <= 0: return 'moeglich'
    if r == 1 or (r == 2 and ruhig): return 'boden'
    return None


def hinweise(d):
    h = []
    W = d.get('wbgt')   # Hitzestress ab Stufe „hoch“ (WBGT 28 °C)
    if W is not None and W >= 33: h.insert(0, 'extremer Hitzestress (WBGT %d °C) – Anstrengung draußen vermeiden' % round(W))
    elif W is not None and W >= 31: h.insert(0, 'sehr hoher Hitzestress (WBGT %d °C) – schwere Arbeit und Sport draußen meiden' % round(W))
    elif W is not None and W >= 28: h.append('hoher Hitzestress (WBGT %d °C) – Sport nur morgens oder abends, viel trinken' % round(W))
    fm = d.get('frost_min', d['tmin'])   # Frost: vorsichtig nach dem kältesten Talort
    L = d.get('lage') or {}
    N = d.get('nied') or {}
    if L.get('gefr'): h.insert(0, 'Gefrierender Regen – Glatteisgefahr!')   # 07.12.2026 (Kingman, Schritt 1)
    elif L.get('glaette') == 'glatteis': h.insert(0, 'Glatteis möglich')
    elif L.get('glaette') in ('naesse', 'reif'): h.append('Glätte möglich')
    if L.get('nebel') == 'wahrscheinlich': h.append('morgens Nebel in den Tälern')
    # 08.12.2026 (Kingman): Scheibenkratzen raus aus Bildern, Storys und Max
    fs_ = frost_stufe(fm, d.get('nacht_ruhig'))   # 19.12.2026: gemeinsame Frost-Regel
    if fs_ == 'frost': h.append('Frost bis %d °C' % fm)
    elif fs_ == 'moeglich': h.append('Frost möglich')
    elif fs_ == 'boden': h.append('Bodenfrost möglich')
    if d['boe'] >= 65: h.append('Sturmböen bis %d km/h' % round(d['boe']))   # DWD: Sturmböen ab 65 km/h
    elif d['boe'] >= 45: h.append('Windböen bis %d km/h' % round(d['boe']))
    if d['regen'] >= 10: h.append('viel Regen (%.0f l/m²)' % d['regen'])
    if N.get('mix') and not L.get('gefr'): h.append('Regen und Schneeregen')
    H = d.get('hoch')
    if (N.get('matsch') or N.get('nacht_matsch')) and not (N.get('schnee_tal') or N.get('nacht_schnee') or (H and H.get('schnee'))):
        h.insert(1 if h else 0, 'auf den Höhen etwas Schnee und Schneematsch')
    if H and H['schnee']: h.insert(0, 'Schnee auf den Höhen – Glätte möglich')
    elif L.get('glaette_hoch') in ('naesse', 'reif', 'glatteis') and L.get('glaette') == 'keine': h.append('Glätte auf den Höhen möglich')
    elif H and H['tmin'] <= 0 < d['tmin']: h.append('Frost auf den Höhen bis %d °C' % H['tmin'])
    return h


def hoehe_txt(d):
    H = d.get('hoch')
    if not H: return ''
    return ' Höhen (z. B. Oberzent): %d bis %d °C%s.' % (H['tmin'], H['tmax'], ', Schnee möglich ❄️' if H['schnee'] else '')


def text(days, warn):
    a, b = days[:2]
    gruss = 'Mahlzeit, Odenwald! %s Euer Wetter für den Rest des Tages:' % emoji(a['code'])
    rest = [n for n, p in (('am Nachmittag', a['rp_nm']), ('am Abend', a['rp_ab'])) if p >= 40]
    zeilen = [gruss, '',
              'Heute Nachmittag (%s): %s, in den Tälern bis %d °C%s.%s' % (TAGE[a['datum'].weekday()], wort_d(a), a['tmax'],
                  (', Regen vor allem ' + ' und '.join(rest)) if rest else ', meist trocken',
                  (' Auf den Höhen um %d °C%s.' % (a['hoch']['tmax'], ', Schnee möglich ❄️' if a['hoch']['schnee'] else '')) if a.get('hoch') else ''),
              '🌃 Heute Nacht: Täler um %d °C%s.' % (b['tmin'], (', Höhen um %d °C' % b['hoch']['tmin']) if b.get('hoch') else '')]
    # mittags zählt der Frost der kommenden Nacht (Tiefstwert von morgen früh), nicht der von heute früh
    # 17.12.2026 (Kingman): auch „klare Nacht“ und Glätte/Nebel-Einstufung der KOMMENDEN Nacht (sonst „Bodenfrost möglich“ aus der vergangenen klaren Nacht)
    nacht = dict(a, tmin=b['tmin'], frost_min=b.get('frost_min', b['tmin']), nacht_klar=b.get('nacht_klar'), nacht_ruhig=b.get('nacht_ruhig'), lage=b.get('lage', a.get('lage')), hoch=(dict(a['hoch'], tmin=b['hoch']['tmin']) if a.get('hoch') and b.get('hoch') else a.get('hoch')))
    for x in hinweise(nacht): zeilen.append('⚠️ ' + x.replace('Frost bis', 'Heute Nacht Frost bis'))
    zeilen.append('Morgen (%s): %s %s, Täler %d bis %d °C%s' % (TAGE[b['datum'].weekday()], emoji(b['code']), wort_d(b), b['tmin'], b['tmax'],
                  (', Höhen um %d °C.' % b['hoch']['tmax']) if b.get('hoch') else '.'))
    for w in warn_zeilen(warn, 3): zeilen.append('🚨 DWD: ' + w)
    zeilen += ['', '📍 Vorhersage für den Odenwaldkreis (Täler und Höhen) aus mehreren Wettermodellen – Messwerte von unserer Station in Bad König.',
               'Live-Werte & Vorhersage 👉 https://wetter-badkoenig.de', '#Odenwald #Odenwaldkreis #BadKönig #Wetter']
    return '\n'.join(zeilen)


# ---------- Bild ----------
def font(size, bold=False):
    for p in (['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'] if bold else ['/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']):
        if os.path.exists(p): return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def icon(dr, cx, cy, s, c, auf_weiss=False, tropfen=(60, 130, 220)):
    w = wort(c)
    sun, cloud, dark = (250, 190, 50), ((178, 192, 201) if auf_weiss else (255, 255, 255)), (150, 165, 185)
    def wolke(x, y, k, col):
        # gleiche Wolkenform wie die Website (19.11.2026): vier Bögen auf rundem Sockel
        u = 1.75 * k / 34
        for cx0, cy0, r0 in ((13.5, 23.5, 6), (21.5, 17, 8), (30.5, 16.5, 6.5), (36, 24, 5.5)):
            X, Y = x + (cx0 - 24.5) * u, y + (cy0 - 21) * u
            dr.ellipse([X - r0 * u, Y - r0 * u, X + r0 * u, Y + r0 * u], fill=col)
        dr.rounded_rectangle([x - 17 * u, y + 1 * u, x + 17 * u, y + 9 * u], radius=4 * u, fill=col)
    if w == 'sonnig':
        r = s * 0.42
        for k in range(12):
            import math
            a = k * math.pi / 6
            dr.line([cx + math.cos(a) * r * 1.25, cy + math.sin(a) * r * 1.25, cx + math.cos(a) * r * 1.6, cy + math.sin(a) * r * 1.6], fill=sun, width=int(s * 0.07))
        dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=sun)
        return
    if w in ('heiter bis wolkig', 'Schauer'):
        r = s * 0.32; dr.ellipse([cx - r + s * 0.18, cy - r - s * 0.22, cx + r + s * 0.18, cy + r - s * 0.22], fill=sun)
    col = dark if w in ('Regen', 'Gewitter', 'Nieselregen', 'bedeckt', 'neblig') else cloud
    if not auf_weiss: wolke(cx, cy, s * 0.6, (120, 135, 155))  # Schatten
    wolke(cx - s * 0.03, cy - s * 0.04, s * 0.6, (col if col != dark else (205, 212, 222)) if not auf_weiss else ((151, 168, 179) if col == dark else col))
    if w in ('Regen', 'Schauer', 'Nieselregen', 'Gewitter'):
        for k in range(-1, 2):
            x = cx + k * s * 0.25
            dr.line([x, cy + s * 0.42, x - s * 0.08, cy + s * 0.62], fill=tropfen, width=int(s * 0.06))
    if w == 'Schnee':
        for k in range(-1, 2):
            x = cx + k * s * 0.25; dr.ellipse([x - s * 0.05, cy + s * 0.45, x + s * 0.05, cy + s * 0.55], fill=(120, 170, 230))
    if w == 'Gewitter':
        dr.polygon([(cx, cy + s * 0.3), (cx - s * 0.12, cy + s * 0.6), (cx, cy + s * 0.58), (cx - s * 0.06, cy + s * 0.82), (cx + s * 0.14, cy + s * 0.48), (cx + s * 0.02, cy + s * 0.5)], fill=(250, 200, 40))
    if w == 'neblig':
        for k in range(3):
            y = cy + s * (0.5 + k * 0.1); dr.line([cx - s * 0.5, y, cx + s * 0.5, y], fill=(170, 180, 195), width=int(s * 0.05))


def bild(days, warn, path, labels=('HEUTE', 'MORGEN'), kopf=None, nacht=False):
    W = H = 1200
    im = Image.new('RGB', (W, H))
    dr = ImageDraw.Draw(im)
    for y in range(H):  # heller Himmelverlauf wie die Website
        t = y / H
        if nacht:  # Abendhimmel: tiefes Nachtblau -> Violett -> Dämmerungsorange am Horizont
            fill = (int(14 + t * 60), int(22 + t * 30), int(58 + t * 50)) if t < 0.8 else (int(74 + (t - .8) * 600), int(52 + (t - .8) * 180), int(108 - (t - .8) * 150))
        else:
            fill = (int(62 + t * 120), int(140 + t * 85), int(205 + t * 40))
        dr.line([(0, y), (W, y)], fill=fill)
    if nacht:
        import random
        rnd = random.Random(7)
        for _ in range(140):
            x, y, r = rnd.randint(0, W), rnd.randint(0, H - 200), rnd.choice((1, 1, 1.5, 2, 2.5))
            g = rnd.randint(170, 255); dr.ellipse([x - r, y - r, x + r, y + r], fill=(g, g, min(255, g + 15)))
        mx, my, mr = 62, 62, 30   # Mondsichel
        dr.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(255, 238, 180))
        dr.ellipse([mx - mr + 16, my - mr - 6, mx + mr + 16, my + mr - 6], fill=(17, 24, 61))
        dr.rectangle([0, H - 150, W, H], fill=(28, 36, 72))
    else:
        dr.rectangle([0, H - 150, W, H], fill=(229, 210, 178))
    a = days[0]
    dat = '%s, %d. %s %d' % (TAGE[a['datum'].weekday()], a['datum'].day, MONATE[a['datum'].month - 1], a['datum'].year)
    def ct(t, y, f, fill=(255, 255, 255), sh=True):
        w = dr.textlength(t, font=f)
        if sh: dr.text(((W - w) / 2 + 2, y + 3), t, font=f, fill=(30, 60, 100))
        dr.text(((W - w) / 2, y), t, font=f, fill=fill)
    ct('Odenwald-Wetter', 40, font(64, True))
    ct(kopf or ('Mittagswetter · ' + dat), 125, font(38))
    ct('Private Wetterstation Bad König', 180, font(28), fill=(235, 242, 252))
    # zwei Karten
    for k, d in enumerate(days[:2]):
        if k == 0 and labels[0] == 'HEUTE': d = heute_anzeige(days)   # 05.12.2026: Heute = kommende Nacht
        x0 = 60 + k * 555; y0 = 230; x1 = x0 + 525; y1 = 870
        dr.rounded_rectangle([x0, y0, x1, y1], radius=36, fill=(255, 255, 255))
        cx = (x0 + x1) / 2
        lab = labels[k]
        f = font(40, True); w = dr.textlength(lab, font=f); dr.text((cx - w / 2, y0 + 30), lab, font=f, fill=(57, 73, 171) if nacht else (60, 110, 170))
        f = font(30); t = TAGE[d['datum'].weekday()]; w = dr.textlength(t, font=f); dr.text((cx - w / 2, y0 + 80), t, font=f, fill=(110, 125, 145))
        dr.rounded_rectangle([x0 + 110, y0 + 135, x1 - 110, y0 + 335], radius=30, fill=(92, 107, 192) if nacht else (120, 175, 225))
        icon(dr, cx, y0 + 215, 160, d['code'])
        f = font(96, True); t = '%d°' % d['tmax']; w = dr.textlength(t, font=f); dr.text((cx - w / 2 - 70, y0 + 355), t, font=f, fill=(230, 100, 40))
        f = font(64, True); t = '%d°' % d['tmin']; w = dr.textlength(t, font=f); dr.text((cx + 50, y0 + 385), t, font=f, fill=(60, 120, 200))
        f = font(34, True); t = wort_d(d)[0].upper() + wort_d(d)[1:]; w = dr.textlength(t, font=f); dr.text((cx - w / 2, y0 + 485), t, font=f, fill=(40, 55, 75))
        f = font(28)
        info = ('Regen %d %%  ·  %.1f l/m²' % (d['rp'], d['regen'])).replace('.', ',')
        w = dr.textlength(info, font=f); dr.text((cx - w / 2, y0 + (525 if d.get('hoch') else 540)), info, font=f, fill=(90, 105, 125))
        info = 'Böen %d km/h  ·  Sonne %.0f h' % (round(d['boe']), d['sonne'])
        w = dr.textlength(info, font=f); dr.text((cx - w / 2, y0 + (562 if d.get('hoch') else 580)), info, font=f, fill=(90, 105, 125))
        if d.get('hoch'):   # Täler (oben, große Zahlen) und Höhen (Oberzent/Mossautal)
            f = font(26, True); t = 'TAL'; dr.text((x0 + 40, y0 + 380), t, font=font(22, True), fill=(150, 160, 175))
            info = 'Höhen: %d° / %d°%s' % (d['hoch']['tmax'], d['hoch']['tmin'], '  ·  Schnee' if d['hoch']['schnee'] else '')
            w = dr.textlength(info, font=f); dr.text((cx - w / 2, y0 + 598), info, font=f, fill=(57, 73, 171))
    # Hinweisband
    ah = a
    if not nacht and kopf is None and len(days) > 1:   # Mittagsbeitrag: Frost der kommenden Nacht
        b_ = days[1]; ah = dict(a, tmin=b_['tmin'], frost_min=b_.get('frost_min', b_['tmin']), nacht_klar=b_.get('nacht_klar'), nacht_ruhig=b_.get('nacht_ruhig'), lage=b_.get('lage', a.get('lage')), hoch=(dict(a['hoch'], tmin=b_['hoch']['tmin']) if a.get('hoch') and b_.get('hoch') else a.get('hoch')))
    h = (['DWD: ' + w for w in warn[:1]] + [x.replace('Frost bis', 'Nachts Frost bis') if ah is not a else x for x in hinweise(ah)])[:2]
    if h:
        dr.rounded_rectangle([60, 900, W - 60, 1020], radius=28, fill=(255, 243, 205) if not warn else (255, 222, 210))
        f = font(36, True); t = '⚠  ' if False else ''
        y = 960 - 24 * len(h)
        for line in h:
            w = dr.textlength(line, font=f); dr.text(((W - w) / 2, y), line, font=f, fill=(150, 70, 20)); y += 48
    ct('wetter-badkoenig.de', H - 105, font(52, True), fill=(255, 220, 140) if nacht else (70, 95, 140), sh=False)
    im.save(path, quality=90)


def regenwort(p):
    return 'trocken' if p < 10 else 'vereinzelt Schauer möglich' if p < 30 else 'örtlich Schauer möglich' if p < 60 else 'nass'


def tagesablauf(d):
    return 'Vormittag %s, Nachmittag %s, Abend %s' % (regenwort(d['rp_vm']), regenwort(d['rp_nm']), regenwort(d['rp_ab']))


def details(d):
    t = []
    t.append('☀️ Sonne: etwa %.0f Stunden' % d['sonne'] if d['sonne'] >= 1 else '☁️ Kaum Sonne')
    t.append('💨 Wind: Böen bis %d km/h' % round(d['boe']) + (' – ruhig' if d['boe'] < 25 else ''))
    if d['regen'] >= 0.5: t.append(('🌧️ Regenmenge: etwa %.1f l/m²' % d['regen']).replace('.', ','))
    if d['schnee'] >= 0.5: t.append(('❄️ Neuschnee: etwa %.0f cm' % d['schnee']))
    return t


def tipp(d):
    w = wort(d['code'])
    if d.get('hoch') and d['hoch']['schnee'] and d['schnee'] < 1: return 'Auf den Höhen kann es schneien – Richtung Beerfelden und Oberzent vorsichtig fahren! 🚗❄️'
    if d['schnee'] >= 1: return 'Schnee im Odenwald – warm anziehen, auf den Höhen kann es glatt werden. ⛄'
    if w == 'Gewitter': return 'Bei Gewitter Wanderungen lieber verschieben und rechtzeitig Schutz suchen.'
    gl = (d.get('lage') or {}).get('glaette', 'keine')
    if (d.get('lage') or {}).get('gefr'): return 'Achtung: Gefrierender Regen – Glatteisgefahr! Nur losfahren, wenn es sein muss, und vorsichtig gehen! 🧊'
    if gl == 'glatteis': return 'Achtung, Glatteis möglich – morgens langsam fahren und vorsichtig gehen! 🧊'
    if gl in ('naesse', 'schnee', 'reif'): return 'Morgens auf Glätte achten und etwas mehr Zeit einplanen! 🧊'   # 08.12.2026: ohne Scheibenkratzen
    if d.get('nied', {}).get('stufe') == 'regen' or d['rp'] >= 70: return 'Ein guter Tag für drinnen – oder mit Regenjacke raus. ☔'
    if d['sonne'] >= 5 and d['rp'] < 30: return 'Ideales Wetter für eine Runde im Odenwald – raus an die frische Luft! 🥾'
    if d['rp'] < 30: return 'Für einen Spaziergang passt es, eine Jacke sollte aber mit.'
    return 'Schirm griffbereit halten – Schauer sind möglich.'


def wort_art(d):
    """07.12.2026 (Kingman): Wetterwort mit Niederschlagsart aus der Einstufung – wie Max im Abendvideo."""
    N = d.get('nied') or {}; w = wort_d(d); nass_ = N.get('stufe') in ('schauer', 'regen', 'gewitter')
    if nass_ and N.get('gefr') and w not in ('Gewitter',): return '🧊', 'Gefrierender Regen'
    if nass_ and N.get('mix') and not N.get('schnee_tal') and w in ('Regen', 'Nieselregen', 'Schauer', 'Schnee', 'leichter Schneefall', 'einzelne Flocken'):
        return '🌨️', 'Regen und Schneeregen' if w != 'Schauer' else 'Schauer, teils Schneeregen'
    return emoji(d['code']), w


def regen_vergleich(b, c):
    """17.12.2026 (Wächter-Fund): beide Tage nass, aber einer deutlich nasser (Regen statt Schauer bzw. mind. 2 mm und dreimal so viel)."""
    nb, nc = (b.get('nied') or {}), (c.get('nied') or {})
    mb, mc = nb.get('mm', b.get('regen') or 0) or 0, nc.get('mm', c.get('regen') or 0) or 0
    rang = {'vereinzelt': 0, 'schauer': 1, 'regen': 2, 'gewitter': 2}
    sb, sc = rang.get(nb.get('stufe'), 0), rang.get(nc.get('stufe'), 0)
    if (sc > sb and mc >= 1) or (mc >= 2 and mc >= 3 * max(mb, 0.3)): return 'mehr'
    if (sb > sc and mb >= 1) or (mb >= 2 and mb >= 3 * max(mc, 0.3)): return 'weniger'
    return None


def tendenz_kurz(b, c):
    """07.12.2026 (Kingman): übermorgen nur als Tendenz ohne Zahlen (gleiche Regeln wie Max im Abendvideo)."""
    N = c.get('nied') or {}; L = c.get('lage') or {}; t = []
    dt_ = (c.get('tmax') or 0) - (b.get('tmax') or 0)
    if dt_ >= 3: t.append('milder')
    elif dt_ <= -3: t.append('kälter')
    nass = lambda x: (x.get('nied') or {}).get('stufe') in ('schauer', 'regen', 'gewitter')
    if N.get('gefr') or N.get('nacht_gefr') or L.get('gefr'): t.append('Glatteis durch gefrierenden Regen möglich')
    elif N.get('schnee_tal') or N.get('nacht_schnee'): t.append('Schnee bis in die Täler möglich')
    else:
        if nass(c) and N.get('mix'): t.append('Regen und Schneeregen')
        elif nass(c) and not nass(b): t.append('wieder nasser')
        elif nass(b) and not nass(c): t.append('trockener')
        elif nass(b) and nass(c) and regen_vergleich(b, c) == 'mehr': t.append('deutlich nasser, längerer Regen')
        elif nass(b) and nass(c) and regen_vergleich(b, c) == 'weniger': t.append('weniger Regen')
        if N.get('matsch') or N.get('nacht_matsch'): t.append('auf den Höhen etwas Schnee und Schneematsch')
    if (c.get('boe') or 0) >= 60: t.append('kräftiger Wind')
    return ', '.join(t[:3]) if t else 'ähnlich wie morgen'


def text_abend(paar, wochenende, warn, rest=()):
    a, b = paar
    zeilen = ['Guten Abend Odenwald! 🌙 Abendausblick – ' + ('euer Wochenendwetter für den Odenwald:' if wochenende else 'hier kommt das Wetter für morgen:'), '']
    # 17.12.2026 (Wächter-Fund): Spanne der Talorte wie im Abendvideo („−1 bis 4 °C“) statt nur Mittel – sonst gehen frostige Talorte unter
    N_ = a.get('nacht') or {}; lo_, hi_ = N_.get('tal_min'), N_.get('tal_max')
    if lo_ is not None and hi_ is not None and round(lo_) != round(hi_):
        tal_txt, kalt = 'in den Tälern %d bis %d °C' % (round(lo_), round(hi_)), round(lo_)
    else:
        tal_txt, kalt = 'in den Tälern um %d °C' % a['tmin'], a['tmin']
    zeilen.append('🌃 Heute Nacht: %s%s%s.' % (tal_txt, {'frost': ' – Frost!' if a['tmin'] <= 0 else ' – stellenweise leichter Frost', 'moeglich': ', Frost möglich', 'boden': ', Bodenfrost möglich'}.get(frost_stufe(kalt, a.get('nacht_ruhig')), ''),   # 19.12.2026 gemeinsame Frost-Regel
                  (', auf den Höhen um %d °C' % a['hoch']['tmin']) if a.get('hoch') else ''))
    zeilen.append('')
    for name, d in ((('Samstag', a), ('Sonntag', b)) if wochenende else (('Morgen', a),)):
        zeilen.append('📅 %s (%s): %s %s, Täler %d bis %d °C' % ((name, TAGE[d['datum'].weekday()]) + wort_art(d) + (d['tmin'], d['tmax'])))
        if d.get('hoch'): zeilen.append('⛰️ Höhen (Oberzent, Mossautal): %d bis %d °C%s' % (d['hoch']['tmin'], d['hoch']['tmax'], ' – Schnee möglich ❄️' if d['hoch']['schnee'] else ''))
        zeilen.append('🕒 ' + tagesablauf(d))
        zeilen += details(d)
        zeilen.append('👉 Tipp: ' + tipp(d))
        zeilen.append('')
    if not wochenende:   # 07.12.2026 (Kingman): übermorgen nur als Tendenz ohne Zahlen, keine „Danach“-Zeile mehr
        zeilen.append('🔭 Tendenz %s: %s' % (TAGE[b['datum'].weekday()], tendenz_kurz(a, b)))
    for w in warn_zeilen(warn, 3): zeilen.append('🚨 DWD: ' + w)
    zeilen += ['', 'Gute Nacht und bis morgen früh beim Wettervideo! 🎬',
               '📍 Vorhersage für den Odenwaldkreis aus mehreren Wettermodellen – Messwerte von unserer Station in Bad König.',
               'Live-Werte & Vorhersage 👉 https://wetter-badkoenig.de', '#Odenwald #Odenwaldkreis #BadKönig #Wetter #Wetterbericht']
    return '\n'.join(zeilen)


def nacht_merken(days, now):
    """17.12.2026 (Wächter-Nachtbilanz): Tiefstwerte je Ort, die Max im Abendvideo für die kommende Nacht sagt -> fb/nachtbilanz.json"""
    p = os.path.join(OUT, 'nachtbilanz.json')
    try: T = json.load(open(p, encoding='utf-8'))
    except Exception: T = {}
    try:
        morgen = now.date() + dt.timedelta(days=1)
        d = next((x for x in days if x['datum'] == morgen), None)
        orte = ((d or {}).get('nacht') or {}).get('orte') or {}
        alt_ = T.get(morgen.isoformat())
        if alt_ and alt_.get('am', '')[:10] == now.date().isoformat() and int(alt_['am'][11:13]) >= 19:
            print('Nachtbilanz: Abendwerte von %s bleiben (gepostet), spätere Läufe überschreiben nicht' % alt_['am'][11:16]); orte = {}
        if orte:
            T[morgen.isoformat()] = {'am': now.isoformat(timespec='minutes'), 'orte': {WEB_NAMEN.get(k, k): {'tmin': v['tmin'], 'trend': v.get('trend'), 'ohne_kls': v.get('ohne_kls'), 'kls': v.get('kls'), 'check_haette': v.get('check_haette'), 'live_haette': v.get('live_haette'), 'kls_haette': v.get('kls_haette')} for k, v in orte.items()}}
        grenze = (now.date() - dt.timedelta(days=60)).isoformat()
        json.dump({k: T[k] for k in sorted(T) if k >= grenze}, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
    except Exception as e: print('Nachtbilanz nicht gemerkt:', e)


def treffer_merken(days, now):
    """Trefferquote: Vorhersage für Bad König (Vorabend ab 18 Uhr / früh vor 10 Uhr) und Messwert von gestern -> fb/treffer.json"""
    p = os.path.join(OUT, 'treffer.json')
    try: T = json.load(open(p, encoding='utf-8'))
    except Exception: T = {}
    def v(x):
        b = x.get('bk') or x
        return {'tmax': b['tmax'], 'tmin': b['tmin'], 'regen': round(b.get('regen') or 0, 1), 'rp': b.get('rp'), 'boe': round(b['boe']) if b.get('boe') is not None else None, 'am': now.isoformat(timespec='minutes')}
    try:
        heute = now.date()
        for x in days[:2]:
            D = x['datum']; k = D.isoformat()
            if D == heute + dt.timedelta(days=1) and now.hour >= 18: T.setdefault(k, {})['abend'] = v(x)
            elif D == heute and now.hour < 10 and 'morgen' not in T.get(k, {}): T.setdefault(k, {})['morgen'] = v(x)
        g = days[0].get('gestern') if days and days[0]['datum'] == heute else None
        if g and g.get('tmax') is not None:
            T.setdefault((heute - dt.timedelta(days=1)).isoformat(), {})['ist'] = {'tmax': g['tmax'], 'tmin': g['tmin'], 'regen': g.get('regen'), 'boe': g.get('boe')}
        grenze = (heute - dt.timedelta(days=60)).isoformat()
        T = {k: T[k] for k in sorted(T) if k >= grenze}
        json.dump(T, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
    except Exception as e:
        print('Trefferquote nicht gespeichert:', e)


ORTE_KARTE = [('Breuberg', 49.818, 9.040, 'r'), ('Höchst', 49.799, 8.994, 'l'), ('Bad König', 49.743, 9.006, 'r'),
              ('Mossautal', 49.667, 8.937, 'l'), ('Michelstadt', 49.678, 9.004, 'r'), ('Oberzent', 49.567, 8.976, 'r')]


NASS_WORTE = ('Regen', 'Schauer', 'Nieselregen', 'Gewitter', 'Schnee')


def mittag_kreis(d):
    """Kreis-Einstufung für die Mittagskarte (12–19 Uhr, bis zum Abendpost) aus der gemeinsamen Einstufung (19.11.2026)."""
    N = d.get('nied') or {}
    st, sn = N.get('mi') or N.get('nm') or 'trocken', N.get('mi_schnee', False)
    trocken = d['code'] if wort(d['code']) not in NASS_WORTE else (1 if d.get('sonne', 0) >= 7 else 2 if d.get('sonne', 0) >= 4 else 3)
    nass = {'gewitter': 95, 'regen': 73 if sn else (63 if N.get('mi_mm', 0) >= 5 else 61), 'schauer': 85 if sn else 80}.get(st)
    return st, nass, trocken


def ort_code(r, d):
    """Symbol je Ort (Variante B): die gemeinsame Einstufung entscheidet; nur bei Schauer/vereinzelt
    verteilen die Modellwerte des Ortes, wo es nass wird und wo es trocken bleibt."""
    st, nass, trocken = mittag_kreis(d)
    if st in ('regen', 'gewitter'): return nass
    if st in ('schauer', 'vereinzelt'): return (nass or 80) if r.get('rp', 0) >= 30 else trocken
    return trocken


def t_farbe(v):
    """Temperaturfarbe wie auf der Website (owFarbe)."""
    return ((59, 91, 219) if v < 0 else (43, 123, 214) if v < 3 else (31, 143, 192) if v < 6 else (47, 158, 68) if v < 9
            else (217, 160, 16) if v < 15 else (232, 89, 12) if v < 25 else (201, 42, 42))


MITTAG_EXTRA = [('Reichelsheim', 49.713, 8.838, 215), ('Brombachtal', 49.735, 8.946, 250), ('Lützelbach', 49.784, 9.077, 230)]
WEB_NAMEN = {'Höchst': 'Höchst i. Odw.'}


def wx_schluessel(c):
    """WMO-Code -> Wetter-Schlüssel der Website-Karte (OW_WX)."""
    if c >= 95: return 'gewitter'
    if 71 <= c <= 77 or c in (85, 86): return 'schnee'
    if c >= 80: return 'schauer'
    if 51 <= c <= 67: return 'regen'
    if c in (45, 48): return 'nebel'
    return 'sonne' if c <= 1 else 'wolkig' if c == 2 else 'bedeckt'


def web_karte(rest, d, codef=None, gross=1, nacht=False, werte=None):
    """Die echte Karte von wetter-badkoenig.de/#odenwald mit den Vorhersagewerten bis 19 Uhr und den Symbolen nach
    Variante B (Chrome ohne Bildschirm, karte_shot.mjs). Gibt ein RGBA-Bild zurück oder None (dann zeichnet Python selbst)."""
    try:
        W = werte or {WEB_NAMEN.get(n, n): dict(t=r['tmax'], wx=wx_schluessel((codef or ort_code)(r, d))) for n, r in rest.items()}
        if not W: return None
        import tempfile; ziel = os.path.join(tempfile.gettempdir(), 'mittag-karte.png')
        url = os.environ.get('KARTE_URL', 'https://wetter-badkoenig.de/') + '?karte=%d#odenwald' % int(time.time())
        cmd = ['node', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'karte_shot.mjs'), url,
               json.dumps(W, ensure_ascii=False), ziel, str(gross)] + (['nacht'] if nacht else [])
        try: subprocess.run(cmd, check=True, timeout=130)
        except Exception as e1:   # 03.12.2026: ein zweiter Versuch (Abend-Story kam ohne Karte und ohne Nacht, weil Chrome einmal zu langsam startete)
            print('Website-Karte: 1. Versuch fehlgeschlagen (%s) – zweiter Versuch' % e1); time.sleep(5)
            subprocess.run(cmd, check=True, timeout=130)
        k = Image.open(ziel).convert('RGBA'); bb = k.getbbox()
        return k.crop(bb) if bb else None
    except Exception as e:
        print('Website-Karte nicht verfügbar, zeichne selbst:', e)
        return None


def mittagskarte(days, warn, path):
    """Mittagsbeitrag (1200x1200): Reliefkarte des Odenwaldkreises mit den Werten für den Rest des Tages,
    dazu der aktuelle Messwert der eigenen Station in Bad König.
    02.12.2026 (Kingman: „informativer – unser Hauptpost mittags, ohne Max-Video“): Messwert mit Feuchte/Wind/Böen,
    Kasten „Bis zum Abend“, „Gut zu wissen“ bzw. DWD-Warnung, Stundenleiste 13–19 Uhr, „Heute Nacht“ (Kratz-Einstufung), „Morgen“."""
    W = H = 1200
    d = days[0]; m = days[1] if len(days) > 1 else None
    rest = orte_rest(d['datum'], extra=MITTAG_EXTRA)
    live = live_station()
    web = web_karte(rest, d, gross=1.2)
    im = Image.new('RGB', (W, H), (238, 242, 247)); dr = ImageDraw.Draw(im)
    for y in range(150):   # Kopfband
        dr.line([0, y, W, y], fill=(int(22 + 16 * y / 150), int(70 + 22 * y / 150), int(130 + 30 * y / 150)))
    dr.rectangle([0, 150, W, 158], fill=(245, 175, 40))
    dr.text((40, 44), 'NACHMITTAG IM ODENWALDKREIS', font=font(52, True), fill=(255, 255, 255))
    dr.text((40, 102), 'Mittagsausblick · %s, %d. %s' % (TAGE[d['datum'].weekday()], d['datum'].day, MONATE[d['datum'].month - 1]), font=font(34), fill=(205, 222, 245))
    if web is not None:   # 19.11.2026: echte Website-Karte (9 Orte)
        sk = min(790 / web.width, 728 / web.height); web = web.resize((int(web.width * sk), int(web.height * sk)), Image.LANCZOS)
        im.paste(web, (400 + (790 - web.width) // 2, 168 + (728 - web.height) // 2), web)
    else:
        # Reliefkarte mittig
        KW, KH = 440, 712
        KX, KY = 520, 172
        DAT = os.path.join(os.path.dirname(__file__), '..', '..', 'data')
        G = json.load(open(os.path.join(DAT, 'odenwald-relief.json'), encoding='utf-8'))
        (lo0, lo1), (la0, la1) = G['lo'], G['la']
        try:   # Relief auf die echte Kreisgrenze zuschneiden (kein Rechteck)
            grenze = json.load(open(os.path.join(DAT, 'odenwald-grenze.json'), encoding='utf-8'))['punkte']
            rand = [((lo - lo0) / (lo1 - lo0) * KW, (la1 - la) / (la1 - la0) * KH) for lo, la in grenze]
            rel = Image.open(os.path.join(DAT, 'odenwald-relief.png')).convert('RGBA').resize((KW, KH), Image.LANCZOS)
            maske = Image.new('L', (KW, KH), 0); ImageDraw.Draw(maske).polygon(rand, fill=255)
            rel.putalpha(maske)
            im.paste(rel, (KX, KY), rel)
            dr.line([(KX + x, KY + y) for x, y in rand] + [(KX + rand[0][0], KY + rand[0][1])],
                    fill=(70, 85, 105), width=4, joint='curve')
        except Exception as e:
            print('Reliefkarte nicht gezeichnet:', e)
        fn, fw = font(26), font(40, True)
        for name, la, lo, seite in ORTE_KARTE:
            r = rest.get(name)
            if not r: continue
            x = KX + (lo - lo0) / (lo1 - lo0) * KW
            y = KY + (la1 - la) / (la1 - la0) * KH
            txt = '%d°' % r['tmax']
            fv, fnm = font(44, True), font(22, True)
            bw = 92 + max(dr.textlength(txt, font=fv), dr.textlength(name, font=fnm)) + 18; bh = 84
            bx = x + 26 if seite == 'r' else x - 26 - bw
            if bx < 400: bx = x + 26   # nicht unter die Kästen links
            bx = min(bx, W - bw - 8); by = max(165, min(y - 42, 810))
            ax, ay = max(bx, min(bx + bw, x)), max(by, min(by + bh, y))
            dr.line([x, y, ax, ay], fill=(18, 37, 46), width=3)
            dr.rounded_rectangle([bx + 3, by + 4, bx + bw + 3, by + bh + 4], radius=20, fill=(190, 198, 208))
            dr.rounded_rectangle([bx, by, bx + bw, by + bh], radius=20, fill=(255, 255, 255), outline=(205, 212, 220), width=2)
            dr.rounded_rectangle([bx + 11, by + 12, bx + 22, by + bh - 12], radius=5, fill=t_farbe(r['tmax']))
            icon(dr, bx + 56, by + 38, 50, ort_code(r, d), auf_weiss=True)
            dr.text((bx + 92, by + 34), txt, font=fv, fill=(18, 37, 46), anchor='lm')
            dr.text((bx + 92, by + 66), name, font=fnm, fill=(45, 55, 65), anchor='lm')
            dr.ellipse([x - 10, y - 10, x + 10, y + 10], fill=(18, 37, 46), outline=(255, 255, 255), width=4)
    grau, dunkel = (120, 135, 155), (35, 55, 85)
    def kasten(x0, y0, x1, y1, titel):
        dr.rounded_rectangle([x0, y0, x1, y1], radius=26, fill=(255, 255, 255))
        dr.text(((x0 + x1) / 2, y0 + 32), titel, font=font(25, True), fill=grau, anchor='mm')
    # 1) Messwert der eigenen Station mit Feuchte, Wind, Böen
    y0 = 178
    if live:
        kasten(40, y0, 390, y0 + 300, 'JETZT GEMESSEN')
        dr.text((215, y0 + 105), ('%.1f°' % live['temp']).replace('.', ','), font=font(100, True), fill=(214, 88, 36), anchor='mm')
        dr.text((215, y0 + 175), 'Bad König · %s Uhr' % live['zeit'], font=font(26, True), fill=dunkel, anchor='mm')
        dr.line([65, y0 + 205, 365, y0 + 205], fill=(225, 230, 238), width=2)
        km = lambda v: '–' if v is None else '%d km/h' % round(v)
        sp = [('Feuchte', '–' if live.get('feuchte') is None else '%d %%' % live['feuchte']), ('Wind', km(live.get('wind'))), ('Böen', km(live.get('boe')))]
        for i, (a_, b_) in enumerate(sp):
            x = 98 + i * 117
            dr.text((x, y0 + 232), a_, font=font(21), fill=grau, anchor='mm'); dr.text((x, y0 + 265), b_, font=font(25, True), fill=dunkel, anchor='mm')
        y0 += 318
    # 2) Bis zum Abend (gemeinsame Einstufung 12–19 Uhr)
    st_m, nass_m, trocken_m = mittag_kreis(d); p_m = (d.get('nied') or {}).get('mi_p', d['rp'])
    std = [x for x in d.get('stunden') or [] if 12 <= x['h'] <= 19]
    kasten(40, y0, 390, y0 + 270, 'BIS ZUM ABEND')
    wt = {'regen': 'Regen', 'gewitter': 'Gewitter', 'schauer': 'Schauer', 'vereinzelt': 'Vereinzelt Schauer'}.get(st_m, wort(trocken_m).capitalize())
    icon(dr, 100, y0 + 100, 76, nass_m or trocken_m, auf_weiss=True)
    fw = 34
    while fw > 22 and dr.textlength(wt, font=font(fw, True)) > 225: fw -= 2
    dr.text((150, y0 + 84), wt, font=font(fw, True), fill=dunkel, anchor='lm')
    dr.text((150, y0 + 122), 'bis %d° in den Tälern' % d['tmax'], font=font(23), fill=grau, anchor='lm')
    zz = [('Regen', ('%d %%' % p_m) if p_m >= 20 else 'kaum (%d %%)' % p_m)]
    if std: zz.append(('Böen bis', '%d km/h' % max(x['boe'] for x in std)))
    if d.get('hoch'): zz.append(('Auf den Höhen', 'bis %d°' % hoehen_max(rest, d)))
    for i, (a_, b_) in enumerate(zz):
        y = y0 + 168 + i * 34
        dr.text((65, y), a_, font=font(24), fill=grau, anchor='lm'); dr.text((365, y), b_, font=font(25, True), fill=dunkel, anchor='rm')
    y0 += 288
    # 3) DWD-Warnung oder „Gut zu wissen“
    if warn:
        fz = font(22); zl, cur = [], ''
        for wd in warn[0].split():
            if dr.textlength((cur + ' ' + wd).strip(), font=fz) > 310: zl.append(cur); cur = wd
            else: cur = (cur + ' ' + wd).strip()
        zl.append(cur)
        if len(zl) > 2: zl = zl[:2]; zl[1] = zl[1].rstrip(' .,') + ' …'
        dr.rounded_rectangle([40, y0, 390, y0 + 110], radius=26, fill=(200, 45, 45))
        dr.text((215, y0 + 30), 'DWD-WARNUNG', font=font(26, True), fill=(255, 255, 255), anchor='mm')
        for i, z in enumerate(zl): dr.text((215, y0 + (76 if len(zl) == 1 else 62 + i * 27)), z, font=fz, fill=(255, 230, 230), anchor='mm')
    else:
        kasten(40, y0, 390, y0 + 110, 'GUT ZU WISSEN')
        tip = {'trocken': 'Draußen bleibt es trocken', 'vereinzelt': 'Meist trocken, kaum Regen', 'schauer': 'Schirm lieber mitnehmen',
               'regen': 'Schirm nicht vergessen', 'gewitter': 'Gewitter möglich – aufpassen'}.get(st_m, 'Draußen bleibt es trocken')
        if (d.get('nied') or {}).get('mi_schnee') and st_m in ('schauer', 'regen'): tip = 'Schnee möglich – vorsichtig fahren'
        dr.text((215, y0 + 74), tip, font=font(23, True), fill=dunkel, anchor='mm')
    # 4) Unteres Band: Stundenleiste · Heute Nacht · Morgen
    yb, hb = 905, 205
    kasten(40, yb, 600, yb + hb, 'SO GEHT ES WEITER')
    hs = [x for x in d.get('stunden') or [] if 13 <= x['h'] <= 19]
    for i, x in enumerate(hs):
        cx = 50 + 540 / len(hs) * (i + .5)
        tt = min(round(x['t']), d['tmax'])   # nie über dem Höchstwert der Karte
        dr.text((cx, yb + 68), '%d Uhr' % x['h'], font=font(20), fill=grau, anchor='mm')
        icon(dr, cx, yb + 108, 46, x.get('code', 3) if x['rp'] < 30 or x.get('code', 3) >= 51 else 80, auf_weiss=True)
        dr.text((cx, yb + 150), '%d°' % tt, font=font(28, True), fill=t_farbe(tt), anchor='mm')
        dr.text((cx, yb + 181), '%d %%' % x['rp'], font=font(19, True), fill=(43, 123, 214) if x['rp'] >= 30 else (165, 175, 190), anchor='mm')
    NA = (m or {}).get('nacht')
    dr.rounded_rectangle([615, yb, 885, yb + hb], radius=26, fill=(40, 50, 105))
    dr.text((750, yb + 32), 'HEUTE NACHT', font=font(25, True), fill=(255, 230, 150), anchor='mm')
    if m:
        if NA and NA.get('tal_min') is not None: tn = '%d°' % NA['tal_min'] if NA['tal_min'] == NA['tal_max'] else '%d bis %d°' % (NA['tal_min'], NA['tal_max'])
        else: tn = '%d°' % m['tmin']
        dr.text((750, yb + 88), tn, font=font(50 if len(tn) <= 9 else 42, True), fill=(255, 255, 255), anchor='mm')
        z1 = nacht_zeile(days).split('  ·  ')[0] if NA else ''
        fz1 = 22
        while fz1 > 16 and dr.textlength(z1, font=font(fz1, True)) > 250: fz1 -= 1
        dr.text((750, yb + 138), z1, font=font(fz1, True), fill=(225, 232, 250), anchor='mm')
        ks = kratzen_stufe(m); L = m.get('lage') or {}
        z2 = 'Glätte möglich' if L.get('glaette', 'keine') != 'keine' else 'Nachtfrost' if (NA or {}).get('tal_min') is not None and NA['tal_min'] < 0 else ''   # 08.12.2026: ohne Kratzen
        if z2: dr.text((750, yb + 172), z2, font=font(22, True), fill=(255, 245, 200), anchor='mm')
        kasten(900, yb, 1160, yb + hb, 'MORGEN · ' + TAGE[m['datum'].weekday()][:2].upper())
        icon(dr, 955, yb + 100, 70, m['code'], auf_weiss=True)
        dr.text((1005, yb + 86), '%d°' % m['tmax'], font=font(50, True), fill=(214, 88, 36), anchor='lm')
        dr.text((1005, yb + 128), 'früh %d°' % m['tmin'], font=font(22), fill=grau, anchor='lm')
        wm = wort_d(m); wm = wm[0].upper() + wm[1:] + (' · %d %%' % m['rp'] if m['rp'] >= 30 else '')
        fm = 22
        while fm > 15 and dr.textlength(wm, font=font(fm, True)) > 240: fm -= 1
        dr.text((1030, yb + 172), wm, font=font(fm, True), fill=dunkel, anchor='mm')
    dr.text((W / 2, H - 62), 'Messwert aus Bad König · übrige Werte aus der Modellmischung', font=font(22), fill=(95, 110, 130), anchor='mm')
    dr.text((W / 2, H - 28), 'Live-Werte & Vorhersage: wetter-badkoenig.de', font=font(30, True), fill=(25, 85, 160), anchor='mm')
    im.save(path, quality=90)
    return rest, live


def hoehen_max(rest, d):
    """17.12.2026 (Kingman): „Auf den Höhen bis …“ = höchster Kartenwert von Oberzent/Mossautal (vorher Mittel beider: Mossautal 9°, aber „bis 8°“)."""
    v = [rest[n]['tmax'] for n in ('Oberzent', 'Mossautal') if (rest or {}).get(n) and rest[n].get('tmax') is not None]
    return max(v) if v else d['hoch']['tmax']


def text_mittag(days, rest, live, warn):
    d = days[0]
    z = ['🗺️ Mittagsausblick: Nachmittag im Odenwaldkreis – so geht der Tag weiter:', '']
    if live: z += ['🌡️ Jetzt an unserer Station in Bad König: %s °C (%s Uhr)' % (('%.1f' % live['temp']).replace('.', ','), live['zeit']), '']
    teile = ['%s %d°' % (n, rest[n]['tmax']) for n, *_ in ORTE_KARTE if rest.get(n)]
    if teile: z += ['📍 Höchstwerte bis zum Abend: ' + ' · '.join(teile), '']
    z.append('%s %s%s.' % (emoji(d['code']), wort_d(d)[0].upper() + wort_d(d)[1:],
                           ', Regenrisiko %d %%' % d['rp'] if d['rp'] >= 30 else ', meist trocken'))
    if d.get('hoch'): z.append('⛰️ Auf den Höhen (Oberzent, Mossautal) bis %d °C.' % hoehen_max(rest, d))
    for w in warn_zeilen(warn, 2): z.append('🚨 DWD: ' + w)
    z += ['', 'Gemessen wird in Bad König, die übrigen Orte kommen aus unserer Modellmischung (u. a. ICON-D2, ICON-EU, ECMWF) – je Ort mit seiner Höhe.',
          'Live-Werte, Radar & Vorhersage 👉 https://wetter-badkoenig.de',
          '#Odenwald #Odenwaldkreis #BadKönig #Wetter #Michelstadt #Erbach #Höchst #Breuberg']
    return '\n'.join(z)


def ort_code_tag(r, d):
    """Symbol je Ort für einen ganzen Tag (Stories, Variante B): die gemeinsame Einstufung des Tages entscheidet,
    nur bei Schauer/vereinzelt verteilen die Modellwerte des Ortes (rp >= 30 %), wo es nass wird."""
    N = d.get('nied') or {}; st = N.get('stufe', 'trocken')
    trocken = d['code'] if wort(d['code']) not in NASS_WORTE else (1 if d.get('sonne', 0) >= 7 else 2 if d.get('sonne', 0) >= 4 else 3)
    nass = {'gewitter': 95, 'regen': 73 if N.get('schnee_tal') else (63 if N.get('mm', 0) >= 5 else 61), 'schauer': 85 if N.get('schnee_tal') else 80}.get(st)
    if st in ('regen', 'gewitter'): return nass
    if st in ('schauer', 'vereinzelt'): return (nass or 80) if r.get('rp', 0) >= 30 else trocken
    return trocken


def story_orte(days, n):
    """Höchstwert und Regenanteil je Ort (9 Orte der Website-Karte) für Tag n – gleiche Mischung + Lernkurve wie die Vorhersage."""
    out = {}
    for o in list(TAELER + HOEHEN) + [x for x in MITTAG_EXTRA if x[0] not in [t[0] for t in TAELER]]:
        try:
            w = orte_mix([o], days)[n]
            if w: out[o[0]] = dict(tmax=w['tmax'], rp=w['rp'])
        except Exception as e:
            print('Story-Ort %s nicht möglich:' % o[0], e)
    return out


def nacht_wx(name, v, days):
    """Kartensymbol je Ort für die kommende Nacht – aus der gemeinsamen Einstufung (Regen am Abend, Nebel/Glätte der Nacht)."""
    N = days[1].get('nacht') or {}; st = N.get('regen', 'trocken'); L = days[1].get('lage') or {}
    if st in ('regen', 'gewitter', 'schauer'): return 'schnee' if N.get('schnee') else st
    if L.get('nebel') == 'wahrscheinlich' and name not in [h[0] for h in HOEHEN]: return 'nebel'
    return 'nacht' if (v.get('wolken') or 100) < 50 else 'bedeckt'


def nacht_zeile(days):
    """Eine Zeile zur kommenden Nacht aus den gemeinsamen Einstufungen: Regen, Nebel, Glätte."""
    N = days[1].get('nacht') or {}; st, sm = N.get('regen', 'trocken'), N.get('regen_morgen', 'trocken'); L = days[1].get('lage') or {}
    nw = 'Schnee' if N.get('schnee') else 'Regen'
    t = ['Nacht ' + {'trocken': 'trocken', 'vereinzelt': 'meist trocken', 'schauer': 'mit Schauern', 'regen': 'mit ' + nw, 'gewitter': 'mit Gewittern'}.get(st, 'trocken')]
    if st in ('trocken', 'vereinzelt') and sm in ('schauer', 'regen', 'gewitter'): t[0] += ', früh ' + nw
    t.append({'wahrscheinlich': 'Nebel', 'moeglich': 'stellenweise Nebel'}.get(L.get('nebel'), 'kein Nebel'))
    gl = {'reif': 'Reifglätte', 'naesse': 'überfrierende Nässe', 'schnee': 'Schneeglätte', 'glatteis': 'Glatteis'}
    if L.get('glaette', 'keine') != 'keine': t.append(gl[L['glaette']])
    elif L.get('glaette_hoch', 'keine') != 'keine': t.append(gl[L['glaette_hoch']] + ' auf den Höhen')
    else: t.append('keine Glätte')
    return '  ·  '.join(t)


def heute_anzeige(days):
    """05.12.2026 (Kingman: „immer die Werte der kommenden Nacht nehmen“): Tag „Heute“ für Karten und Stories –
    als Tiefstwert die kommende Nacht (heute auf morgen) statt der vergangenen Nacht."""
    a = days[0]
    if len(days) < 2: return a
    b = days[1]
    return dict(a, tmin=b['tmin'], frost_min=b.get('frost_min', b['tmin']), nacht_klar=b.get('nacht_klar'), nacht_ruhig=b.get('nacht_ruhig'), lage=b.get('lage', a.get('lage')),
                hoch=(dict(a['hoch'], tmin=b['hoch']['tmin']) if a.get('hoch') and b.get('hoch') and b['hoch'].get('tmin') is not None else a.get('hoch')))


def nacht_tief(m):
    """04.12.2026 (Kingman: „Tiefstwert immer von heute auf morgen“): Tiefstwert der kommenden Nacht (20–8 Uhr) in den Tälern.
    m = Tag von morgen. Fällt ohne Nachtdaten auf den Tagestiefstwert zurück."""
    return m['tmin']   # seit 04.12.2026 ist tmin selbst schon die Nacht davor (Mittel der Talorte, siehe nacht_kratzen)


def abendstory_info(days, warn, path, k):
    """Abend-Story (1080x1920) so informativ wie die Mittagskarte – Vorschlag 04.12.2026:
    Jetzt gemessen · Heute Nacht · Nachtkarte · Stundenleiste 20–8 Uhr · Morgen · Gut zu wissen / DWD."""
    d, m = days[0], days[1]; NA = m.get('nacht') or {}
    W, H = 1080, 1920
    im = Image.new('RGB', (W, H)); dr = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H; dr.line([0, y, W, y], fill=(int(24 + 40 * t), int(30 + 40 * t), int(78 + 55 * t)))
    for y in range(150):
        dr.line([0, y, W, y], fill=(int(28 + 10 * y / 150), int(36 + 14 * y / 150), int(96 + 24 * y / 150)))
    dr.rectangle([0, 150, W, 157], fill=(245, 175, 40))
    dr.text((40, 34), 'ABEND IM ODENWALDKREIS', font=font(56, True), fill=(255, 255, 255))
    dr.text((40, 100), 'Abendausblick · %s, %d. %s' % (TAGE[d['datum'].weekday()], d['datum'].day, MONATE[d['datum'].month - 1]), font=font(34), fill=(205, 215, 245))
    grau, dunkel, weiss = (120, 135, 155), (35, 55, 85), (255, 255, 255)
    def kasten(x0, y0, x1, y1, titel, dunkelk=False):
        dr.rounded_rectangle([x0, y0, x1, y1], radius=28, fill=(40, 50, 105) if dunkelk else weiss)
        dr.text(((x0 + x1) / 2, y0 + 34), titel, font=font(27, True), fill=(255, 230, 150) if dunkelk else grau, anchor='mm')
    # 1) Jetzt gemessen | Heute Nacht
    y0, h0 = 180, 290
    live = live_station()
    kasten(40, y0, 520, y0 + h0, 'JETZT GEMESSEN')
    if live:
        dr.text((280, y0 + 112), ('%.1f°' % live['temp']).replace('.', ','), font=font(104, True), fill=(214, 88, 36), anchor='mm')
        dr.text((280, y0 + 180), 'Bad König · %s Uhr' % live['zeit'], font=font(27, True), fill=dunkel, anchor='mm')
        km = lambda v: '–' if v is None else '%d km/h' % round(v)
        for i, (a_, b_) in enumerate([('Feuchte', '–' if live.get('feuchte') is None else '%d %%' % live['feuchte']), ('Wind', km(live.get('wind'))), ('Böen', km(live.get('boe')))]):
            x = 120 + i * 160
            dr.text((x, y0 + 222), a_, font=font(22), fill=grau, anchor='mm'); dr.text((x, y0 + 256), b_, font=font(27, True), fill=dunkel, anchor='mm')
    else:
        dr.text((280, y0 + 150), 'Messwert gerade nicht da', font=font(26), fill=grau, anchor='mm')
    kasten(560, y0, 1040, y0 + h0, 'HEUTE NACHT', True)
    tn = '%d°' % NA['tal_min'] if NA.get('tal_min') is not None and NA['tal_min'] == NA['tal_max'] else ('%d bis %d°' % (NA['tal_min'], NA['tal_max']) if NA.get('tal_min') is not None else '%d°' % m['tmin'])
    dr.text((800, y0 + 112), tn, font=font(76 if len(tn) <= 9 else 62, True), fill=weiss, anchor='mm')
    dr.text((800, y0 + 168), 'in den Tälern' + (' · Höhen %d°' % NA['hoch_min'] if NA.get('hoch_min') is not None else ''), font=font(25), fill=(200, 212, 240), anchor='mm')
    z1 = nacht_zeile(days).split('  ·  ')[0] if NA else ''
    fz = 27
    while fz > 18 and dr.textlength(z1, font=font(fz, True)) > 440: fz -= 1
    dr.text((800, y0 + 212), z1, font=font(fz, True), fill=(225, 232, 250), anchor='mm')
    ks = kratzen_stufe(m); L = m.get('lage') or {}
    z2 = 'Glätte möglich' if L.get('glaette', 'keine') != 'keine' else 'Nachtfrost' if (NA or {}).get('tal_min') is not None and NA['tal_min'] < 0 else ''   # 08.12.2026: ohne Kratzen
    dr.text((800, y0 + 254), z2, font=font(27, True), fill=(255, 235, 160), anchor='mm')
    # 2) Nachtkarte
    y1 = y0 + h0 + 20; hk = 720
    dr.rounded_rectangle([40, y1, W - 40, y1 + hk], radius=28, fill=(225, 232, 245))
    dr.text((W / 2, y1 + 36), 'TIEFSTWERTE HEUTE NACHT', font=font(30, True), fill=(40, 50, 105), anchor='mm')
    sk = min(980 / k.width, (hk - 80) / k.height); kk = k.resize((int(k.width * sk), int(k.height * sk)), Image.LANCZOS)
    im.paste(kk, ((W - kk.width) // 2, y1 + 66 + (hk - 76 - kk.height) // 2), kk); dr = ImageDraw.Draw(im)
    # 3) Stundenleiste durch die Nacht
    y2 = y1 + hk + 20; h2 = 230
    kasten(40, y2, W - 40, y2 + h2, 'SO GEHT ES DURCH DIE NACHT · BAD KÖNIG')
    hs = [dict(x) for x in d.get('stunden') or [] if x['h'] in (20, 22)] + [dict(x) for x in m.get('stunden') or [] if x['h'] in (0, 2, 4, 6, 8)]
    bk = (NA.get('orte') or {}).get('Bad König')
    if hs and bk and bk.get('tmin') is not None:   # Stundenwerte an den Nacht-Tiefstwert von Bad König angleichen (keine Widersprüche zur Karte)
        off = bk['tmin'] - min(x['t'] for x in hs)
        if off < 0:
            for x in hs: x['t'] += off * (1 if x['h'] < 12 else 0.5)
    for i, x in enumerate(hs):
        cx = 50 + 980 / len(hs) * (i + .5); nt = x['h'] >= 18 or x['h'] < 8
        dr.text((cx, y2 + 76), '%d Uhr' % x['h'], font=font(23), fill=grau, anchor='mm')
        c_ = x.get('code', 3) if x['rp'] < 30 or x.get('code', 3) >= 51 else 80
        if nt and c_ <= 2:   # nachts Mond statt Sonne
            dr.ellipse([cx - 22, y2 + 100, cx + 22, y2 + 144], fill=(245, 200, 70)); dr.ellipse([cx - 8, y2 + 92, cx + 32, y2 + 132], fill=weiss)
            if c_: icon(dr, cx + 8, y2 + 132, 34, 3, auf_weiss=True)
        else: icon(dr, cx, y2 + 122, 52, c_, auf_weiss=True)
        tt = round(x['t'])
        dr.text((cx, y2 + 170), '%d°' % tt, font=font(31, True), fill=t_farbe(tt), anchor='mm')
        dr.text((cx, y2 + 204), '%d %%' % x['rp'], font=font(21, True), fill=(43, 123, 214) if x['rp'] >= 30 else (165, 175, 190), anchor='mm')
    # 4) Morgen | Gut zu wissen
    y3 = y2 + h2 + 20; h3 = 290
    kasten(40, y3, 520, y3 + h3, 'MORGEN · %s' % TAGE[m['datum'].weekday()].upper())
    icon(dr, 120, y3 + 125, 96, m['code'], auf_weiss=True)
    dr.text((190, y3 + 108), '%d°' % m['tmax'], font=font(72, True), fill=(214, 88, 36), anchor='lm')
    dr.text((300 + 10 * (m['tmax'] >= 10 or m['tmax'] < 0), y3 + 96), 'früh %d°' % nacht_tief(m), font=font(26), fill=grau, anchor='lm')
    dr.text((300 + 10 * (m['tmax'] >= 10 or m['tmax'] < 0), y3 + 130), 'Höhen %d°' % m['hoch']['tmax'] if m.get('hoch') else '', font=font(26), fill=grau, anchor='lm')
    wm = wort_d(m); wm = wm[0].upper() + wm[1:]
    fw_ = 30
    while fw_ > 20 and dr.textlength(wm, font=font(fw_, True)) > 420: fw_ -= 1
    dr.text((280, y3 + 190), wm, font=font(fw_, True), fill=dunkel, anchor='mm')
    zz = [('Regen', ('%d %%' % m['rp']) if m['rp'] >= 20 else 'kaum (%d %%)' % m['rp']), ('Böen bis', '%d km/h' % round(m['boe']) if m.get('boe') else '–')]
    for i, (a_, b_) in enumerate(zz):
        yy = y3 + 232 + i * 36
        dr.text((70, yy), a_, font=font(25), fill=grau, anchor='lm'); dr.text((490, yy), b_, font=font(26, True), fill=dunkel, anchor='rm')
    if warn:
        dr.rounded_rectangle([560, y3, 1040, y3 + h3], radius=28, fill=(200, 45, 45))
        dr.text((800, y3 + 34), 'DWD-WARNUNG', font=font(28, True), fill=weiss, anchor='mm')
        fz = font(25); zl, cur = [], ''
        for wd in warn[0].split():
            if dr.textlength((cur + ' ' + wd).strip(), font=fz) > 430: zl.append(cur); cur = wd
            else: cur = (cur + ' ' + wd).strip()
        zl.append(cur); zl = zl[:6]
        for i, z in enumerate(zl): dr.text((800, y3 + 90 + i * 34), z, font=fz, fill=(255, 230, 230), anchor='mm')
    else:
        kasten(560, y3, 1040, y3 + h3, 'GUT ZU WISSEN')
        tips = []   # 08.12.2026: ohne Scheibenkratzen
        if L.get('glaette', 'keine') != 'keine': tips.append('Glätte möglich – langsam fahren')
        if L.get('nebel', 'keiner') != 'keiner': tips.append('Morgens Nebel möglich')
        if m['rp'] >= 40: tips.append('Schirm für morgen einpacken')
        if (m.get('boe') or 0) >= 50: tips.append('Morgen stürmische Böen')
        if not tips: tips = ['Ruhige Nacht', 'Morgen trocken unterwegs' if m['rp'] < 30 else 'Morgen zeitweise nass']
        for i, t_ in enumerate(tips[:3]):
            yy = y3 + 104 + i * 62
            dr.ellipse([590, yy - 8, 606, yy + 8], fill=(245, 175, 40))
            fz = 28
            while fz > 20 and dr.textlength(t_, font=font(fz, True)) > 400: fz -= 1
            dr.text((622, yy), t_, font=font(fz, True), fill=dunkel, anchor='lm')
    dr.text((W / 2, H - 100), 'Messwert aus Bad König · übrige Werte aus der Modellmischung', font=font(24), fill=(190, 200, 230), anchor='mm')
    dr.text((W / 2, H - 52), 'wetter-badkoenig.de', font=font(48, True), fill=weiss, anchor='mm')
    im.save(path, quality=90)


def morgenstory_info(days, warn, path, k):
    """Morgen-Story (1080x1920) nur für den Vormittag – 05.12.2026 (Kingman): Jetzt gemessen · Bis Mittag ·
    Karte um 10 Uhr · Stundenleiste 7–13 Uhr · Gut zu wissen · Hinweis auf die Mittagsstory."""
    d = days[0]; L = d.get('lage') or {}
    W, H = 1080, 1920
    im = Image.new('RGB', (W, H)); dr = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H; dr.line([0, y, W, y], fill=(int(60 + 90 * t), int(130 + 70 * t), int(205 + 30 * t)))
    for y in range(150):
        dr.line([0, y, W, y], fill=(int(30 + 20 * y / 150), int(90 + 30 * y / 150), int(170 + 20 * y / 150)))
    dr.rectangle([0, 150, W, 157], fill=(245, 175, 40))
    dr.text((40, 34), 'HEUTE VORMITTAG', font=font(56, True), fill=(255, 255, 255))
    dr.text((40, 100), 'Odenwaldkreis · %s, %d. %s' % (TAGE[d['datum'].weekday()], d['datum'].day, MONATE[d['datum'].month - 1]), font=font(34), fill=(225, 238, 252))
    grau, dunkel, weiss = (120, 135, 155), (35, 55, 85), (255, 255, 255)
    def kasten(x0, y0, x1, y1, titel, farbe=None):
        dr.rounded_rectangle([x0, y0, x1, y1], radius=28, fill=farbe or weiss)
        fz = 27
        while fz > 18 and dr.textlength(titel, font=font(fz, True)) > (x1 - x0) - 50: fz -= 1
        dr.text(((x0 + x1) / 2, y0 + 34), titel, font=font(fz, True), fill=(255, 230, 150) if farbe else grau, anchor='mm')
    vm = [x for x in d.get('stunden') or [] if 7 <= x['h'] <= 13]
    # 1) Jetzt gemessen | Bis Mittag
    y0, h0 = 180, 290
    live = live_station()
    kasten(40, y0, 520, y0 + h0, 'JETZT GEMESSEN')
    if live:
        dr.text((280, y0 + 112), ('%.1f°' % live['temp']).replace('.', ','), font=font(104, True), fill=(214, 88, 36), anchor='mm')
        dr.text((280, y0 + 180), 'Bad König · %s Uhr' % live['zeit'], font=font(27, True), fill=dunkel, anchor='mm')
        km = lambda v: '–' if v is None else '%d km/h' % round(v)
        for i, (a_, b_) in enumerate([('Feuchte', '–' if live.get('feuchte') is None else '%d %%' % live['feuchte']), ('Wind', km(live.get('wind'))), ('Böen', km(live.get('boe')))]):
            x = 120 + i * 160
            dr.text((x, y0 + 222), a_, font=font(22), fill=grau, anchor='mm'); dr.text((x, y0 + 256), b_, font=font(27, True), fill=dunkel, anchor='mm')
    kasten(560, y0, 1040, y0 + h0, 'BIS MITTAG · ODENWALDKREIS', (40, 95, 170))
    # 05.12.2026 (Kingman): „Bis Mittag“ für den ganzen Odenwaldkreis (alle Orte, 7–13 Uhr) statt nur Bad König
    OW = None
    try:
        S = json.load(open(os.path.join(os.path.dirname(OUT), 'data', 'odenwald-stunden.json'), encoding='utf-8'))
        ix = [i for i, z in enumerate(S['zeiten']) if z[:10] == d['datum'].isoformat() and 7 <= int(z[11:13]) <= 13]
        if len(ix) >= 4: OW = (S['orte'], ix)
    except Exception as e: print('Odenwald-Stundenwerte für „Bis Mittag“ fehlen:', e)
    hn = {n for n, *_ in HOEHEN}
    if OW:
        orte, ix = OW
        def spanne(namen):
            v = [orte[o]['t'][i] for o in namen for i in ix if orte[o]['t'][i] is not None]
            return (round(min(v)), round(max(v))) if v else None
        st, sh = spanne([o for o in orte if o not in hn]), spanne([o for o in orte if o in hn])
        wx = [orte[o]['wx'][i] for o in orte for i in ix if orte[o]['wx'][i]]
        hw = max(set(wx), key=wx.count) if wx else 'bedeckt'
        wv = {'sonne': 'Sonnig', 'wolkig': 'Wechselnd bewölkt', 'bedeckt': 'Bedeckt', 'nebel': 'Neblig', 'regen': 'Regen', 'schauer': 'Schauer', 'schnee': 'Schnee', 'gewitter': 'Gewitter'}.get(hw, hw.capitalize())
        rps = [orte[o]['rp'][i] for o in orte for i in ix if orte[o].get('rp') and orte[o]['rp'][i] is not None]
        rpv = max(rps) if rps else max(x['rp'] for x in vm)
    else:
        st, sh = (round(min(x['t'] for x in vm)), round(max(x['t'] for x in vm))), None
        cvm = max(set(x.get('code', 3) for x in vm), key=lambda c: sum(1 for x in vm if x.get('code', 3) == c))
        wv = wort(cvm); wv = wv[0].upper() + wv[1:]; rpv = max(x['rp'] for x in vm)
    sp = lambda a: '%d°' % a[1] if a[0] == a[1] else '%d bis %d°' % a
    tv = sp(st)
    dr.text((800, y0 + 112), tv, font=font(76 if len(tv) <= 9 else 62, True), fill=weiss, anchor='mm')
    dr.text((800, y0 + 168), 'in den Tälern' + (' · Höhen %s' % sp(sh) if sh else ''), font=font(25), fill=(215, 228, 248), anchor='mm')
    dr.text((800, y0 + 212), wv, font=font(29, True), fill=(235, 242, 252), anchor='mm')
    z2 = 'bis Mittag trocken' if rpv < 30 else 'bis Mittag Regen möglich (%d %%)' % rpv
    dr.text((800, y0 + 254), z2, font=font(27, True), fill=(255, 235, 160) if rpv >= 30 else (205, 222, 245), anchor='mm')
    # 2) Karte um 10 Uhr
    y1 = y0 + h0 + 20; hk = 720
    dr.rounded_rectangle([40, y1, W - 40, y1 + hk], radius=28, fill=(232, 240, 250))
    dr.text((W / 2, y1 + 36), 'SO SIEHT ES UM 10 UHR AUS', font=font(30, True), fill=(40, 70, 130), anchor='mm')
    if k is not None:
        sk = min(980 / k.width, (hk - 80) / k.height); kk = k.resize((int(k.width * sk), int(k.height * sk)), Image.LANCZOS)
        im.paste(kk, ((W - kk.width) // 2, y1 + 66 + (hk - 76 - kk.height) // 2), kk); dr = ImageDraw.Draw(im)
    # 3) Stundenleiste 7–13 Uhr
    y2 = y1 + hk + 20; h2 = 230
    kasten(40, y2, W - 40, y2 + h2, 'SO GEHT ES DURCH DEN VORMITTAG · BAD KÖNIG')
    for i, x in enumerate(vm):
        cx = 50 + 980 / len(vm) * (i + .5)
        dr.text((cx, y2 + 76), '%d Uhr' % x['h'], font=font(23), fill=grau, anchor='mm')
        c_ = x.get('code', 3) if x['rp'] < 30 or x.get('code', 3) >= 51 else 80
        icon(dr, cx, y2 + 122, 52, c_, auf_weiss=True)
        tt = round(x['t'])
        dr.text((cx, y2 + 170), '%d°' % tt, font=font(31, True), fill=t_farbe(tt), anchor='mm')
        dr.text((cx, y2 + 204), '%d %%' % x['rp'], font=font(21, True), fill=(43, 123, 214) if x['rp'] >= 30 else (165, 175, 190), anchor='mm')
    # 4) Gut zu wissen | Am Nachmittag
    y3 = y2 + h2 + 20; h3 = 240 if warn else 290   # 08.12.2026 (Kingman, Variante 2): bei Warnung 3 Tipps, Balken + Hinweis untereinander
    kasten(40, y3, 1040, y3 + h3, 'GUT ZU WISSEN FÜR DEN VORMITTAG')
    tips = []   # 08.12.2026: ohne Scheibenkratzen
    if L.get('glaette', 'keine') != 'keine': tips.append('Glätte möglich – vorsichtig fahren')
    if L.get('nebel', 'keiner') != 'keiner': tips.append('Nebel möglich bis etwa %d Uhr' % L.get('nebel_bis', 10))
    tips.append('Bis Mittag trocken – kein Schirm nötig' if rpv < 30 else 'Schirm einpacken')
    if (d.get('boe') or 0) >= 45: tips.append('Böiger Wind bis %d km/h' % round(d['boe']))
    fe = d.get('fenster') or {}
    if fe.get('sonnig') and fe.get('von') is not None: tips.append(('Sonne erst am Nachmittag (ca. %d–%d Uhr)' if fe['von'] >= 12 else 'Sonnig etwa %d–%d Uhr') % (fe['von'], fe['bis']))
    if live and live.get('temp') is not None and live['temp'] < 3: tips.append('Frisch – warm anziehen')
    for i, t_ in enumerate(tips[:3 if warn else 4]):
        yy = y3 + 96 + i * 50
        dr.ellipse([80, yy - 8, 96, yy + 8], fill=(245, 175, 40))
        dr.text((112, yy), t_, font=font(30, True), fill=dunkel, anchor='lm')
    if warn:
        dr.rounded_rectangle([40, y3 + h3 + 14, 1040, y3 + h3 + 66], radius=20, fill=(200, 45, 45))
        wt = re.sub(r'^(VORABINFORMATION|Vorabinformation) ((?:EXTREMES )?UNWETTER|(?:Extremes )?Unwetter) (vor|VOR) ', lambda m_: 'VORABINFO: ' + m_.group(2).upper() + ' DURCH ', warn[0])   # 08.12.2026: kürzer
        wt = re.sub(r'^Amtliche (UNWETTERWARNUNG|Unwetterwarnung|WARNUNG|Warnung) vor ', '', wt)
        fw = 26
        while fw > 18 and dr.textlength('DWD: ' + wt, font=font(fw, True)) > 960: fw -= 1
        dr.text((540, y3 + h3 + 40), 'DWD: ' + wt, font=font(fw, True), fill=weiss, anchor='mm')
    dr.text((W / 2, H - 100), 'Mehr zum Nachmittag ab 12 Uhr in der Mittagsstory ›', font=font(28, True), fill=(30, 60, 110), anchor='mm')
    dr.text((W / 2, H - 52), 'wetter-badkoenig.de', font=font(48, True), fill=(20, 45, 95), anchor='mm')
    im.save(path, quality=90)


def story(days, warn, path, abends=False):
    """Instagram-Story (1080x1920). morgens: das Wetter von heute (fb/story.jpg),
    abends: der Ausblick auf morgen in Abendfarben (fb/abendstory.jpg).
    Seit 19.11.2026 mit der Website-Kreiskarte (9 Orte, Höchstwerte, Symbole nach Variante B)."""
    n = 1 if abends else 0; d = days[n] if abends else heute_anzeige(days)
    W, H = 1080, 1920
    im = Image.new('RGB', (W, H)); dr = ImageDraw.Draw(im)
    for y in range(H):   # Verlauf: morgens Morgenhimmel, abends Abendhimmel
        t = y / H
        dr.line([0, y, W, y], fill=(int(30 + 60 * t), int(35 + 55 * t), int(90 + 60 * t)) if abends
                else (int(40 + 90 * t), int(110 + 80 * t), int(200 + 30 * t)))
    def mitte(y, txt, f, col=(255, 255, 255)):
        w = dr.textlength(txt, font=f); dr.text(((W - w) / 2, y), txt, font=f, fill=col)
    k = None; NA = d.get('nacht') if abends else None
    try:
        if NA: k = web_karte({}, d, gross=1.35, nacht=True, werte={WEB_NAMEN.get(o, o): dict(t=v['tmin'], wx=nacht_wx(o, v, days)) for o, v in NA['orte'].items()})
        elif abends: k = web_karte(story_orte(days, n), d, codef=ort_code_tag, gross=1.35)
    except Exception as e: print('Story-Karte nicht möglich:', e)
    if not abends:   # 05.12.2026 (Kingman): Morgen-Story zeigt nur den Vormittag – Karte mit den Werten um 10 Uhr
        try:
            S = json.load(open(os.path.join(os.path.dirname(OUT), 'data', 'odenwald-stunden.json'), encoding='utf-8'))
            i10 = next(i for i, z in enumerate(S['zeiten']) if z.endswith('T10:00'))
            k10 = web_karte({}, d, gross=1.35, werte={WEB_NAMEN.get(o, o): dict(t=v['t'][i10], wx=v['wx'][i10]) for o, v in S['orte'].items() if v['t'][i10] is not None})
        except Exception as e:
            print('Vormittagskarte (10 Uhr) nicht möglich, nehme Tageskarte:', e); k10 = web_karte(story_orte(days, n), d, codef=ort_code_tag, gross=1.35)
        try: return morgenstory_info(days, warn, path, k10)
        except Exception as e: print('Neue Morgen-Story nicht möglich, bisheriger Aufbau:', e); k = k10
    if abends and NA and k is not None:   # 04.12.2026 (Kingman: „so informativ wie den Mittagsausblick“)
        try: return abendstory_info(days, warn, path, k)
        except Exception as e: print('Neue Abend-Story nicht möglich, bisheriger Aufbau:', e)
    wt = wort_d(d)[0].upper() + wort_d(d)[1:]
    z = ['Regen %d %%' % d['rp'] if d['rp'] >= 20 else 'meist trocken', 'Böen bis %d km/h' % round(d['boe']) if d.get('boe') else '',
         ('Höhen %d° / %d°' % (d['hoch']['tmax'], d['hoch']['tmin'])) if d.get('hoch') else '']
    z = [x for x in z if x]
    if k is None:   # Reserve: bisheriger Aufbau ohne Karte
        mitte(150, 'ODENWALD-WETTER', font(64, True), (255, 230, 150))
        mitte(235, ('Morgen, ' if abends else '') + '%s, %d. %s' % (TAGE[d['datum'].weekday()], d['datum'].day, MONATE[d['datum'].month - 1]), font(52))
        icon(dr, W / 2, 560, 380, d['code'], tropfen=(150, 200, 255))
        mitte(830, wt, font(64, True)); mitte(940, '%d° / %d°' % (d['tmax'], d['tmin']), font(170, True))
        mitte(1135, 'Täler Höchst / Tiefst', font(40), (225, 235, 250))
        y = 1240; dr.rounded_rectangle([90, y, W - 90, y + 330], radius=40, fill=(255, 255, 255))
        for i, x in enumerate(z[:3]): mitte(y + 40 + i * 95, x, font(56, True), (30, 60, 110))
        yw = 1610
    else:
        mitte(112, 'ODENWALD-WETTER · ' + ('ABENDAUSBLICK' if abends else 'MORGENAUSBLICK'), font(44, True), (255, 230, 150))
        mitte(185, ('Morgen, ' if abends else '') + '%s, %d. %s' % (TAGE[d['datum'].weekday()], d['datum'].day, MONATE[d['datum'].month - 1]), font(46))
        icon(dr, 250, 380, 230, d['code'], tropfen=(150, 200, 255))
        dr.text((440, 270), wt, font=font(58, True), fill=(255, 255, 255))
        dr.text((440, 335), '%d° / %d°' % (d['tmax'], d['tmin']), font=font(120, True), fill=(255, 255, 255))
        dr.text((446, 470), 'Täler Höchst / Tiefst', font=font(34), fill=(225, 235, 250))
        y0 = 560
        if NA:   # 02.12.2026 (Kingman): abends zeigt die Karte die kommende Nacht (Tiefstwerte je Ort, 20–8 Uhr)
            dr.rounded_rectangle([40, y0, W - 40, y0 + 990], radius=40, fill=(225, 232, 245))
            dr.rounded_rectangle([40, y0, W - 40, y0 + 86], radius=40, fill=(40, 50, 105)); dr.rectangle([40, y0 + 50, W - 40, y0 + 86], fill=(40, 50, 105))
            mitte(y0 + 18, 'HEUTE NACHT · TIEFSTWERTE', font(44, True), (255, 230, 150))
            sk = min(1000 / k.width, 880 / k.height); k = k.resize((int(k.width * sk), int(k.height * sk)), Image.LANCZOS)
            im.paste(k, ((W - k.width) // 2, y0 + 98), k); dr = ImageDraw.Draw(im)
            zeile = nacht_zeile(days)
            fz = 42
            while fz > 30 and dr.textlength(zeile, font=font(fz, True)) > W - 50: fz -= 2
            mitte(1572, zeile, font(fz, True))
            m2 = 'Morgen: ' + ('Regen %d %%' % d['rp'] if d['rp'] >= 20 else 'meist trocken') + (('  ·  Höhen %d° / %d°' % (d['hoch']['tmax'], d['hoch']['tmin'])) if d.get('hoch') else '')
            mitte(1630, m2, font(40), (230, 240, 255))
        else:
            sk = min(1000 / k.width, 960 / k.height); k = k.resize((int(k.width * sk), int(k.height * sk)), Image.LANCZOS)
            dr.rounded_rectangle([40, y0, W - 40, y0 + 990], radius=40, fill=(238, 243, 248))
            im.paste(k, ((W - k.width) // 2, y0 + 15), k); dr = ImageDraw.Draw(im)
            if len(z) >= 2: mitte(1572, z[0] + '  ·  ' + z[1], font(44, True))
            if len(z) >= 3: mitte(1630, z[2], font(44, True))
            elif len(z) == 1: mitte(1600, z[0], font(44, True))
        yw = 1690
    kt = kratzen_text(d)   # 02.12.2026: eigene Kratz-Einstufung statt „irgendein Ort <= 0 Grad“
    if kt:
        fk = 50
        while fk > 34 and dr.textlength(kt, font=font(fk, True)) > W - 60: fk -= 2
        mitte(yw, kt, font(fk, True), (255, 245, 200))
    elif warn: mitte(yw, 'DWD-Warnung beachten!', font(50, True), (255, 220, 200))
    mitte(1762, 'Live-Werte & Vorhersage', font(40), (230, 240, 255))
    mitte(1812, 'wetter-badkoenig.de', font(56, True))
    im.save(path, quality=90)


# ---------- Mittags-Story „Jetzt im Odenwald“ (15.11.2026) ----------
# Messwerte der sechs Orte der Kreiskarte (gleiche Stationen wie die Lernkurve), Regen-Radar 2 h (DWD-RADOLAN über Bright Sky)
# für jeden Ort, Feierabend-Wetter 17 Uhr aus der gemeinsamen Regen-Einstufung (Täler/Höhen getrennt).
STORY_ORTE = [('Breuberg', 160, 'wu:IBREUB3', 49.818, 9.040), ('Höchst', 170, 'wu:IHCHST74', 49.799, 8.994),
              ('Bad König', 185, 'wu:IBADKN33', 49.743, 9.006), ('Michelstadt', 250, 'wu:IMICHE124', 49.673, 9.014),
              ('Mossautal', 315, 'wu:IMOSSA13', 49.667, 8.937), ('Oberzent', 461, 'wu:IBEERFEL4', 49.567, 8.976)]   # 15.11.2026 WU statt DWD


WX_CODE = {'regen': 61, 'schauer': 80, 'schnee': 73, 'nebel': 45, 'sonne': 0, 'wolkig': 2, 'bedeckt': 3, 'tag': 2, 'gewitter': 95}


def live_orte():
    """Messwerte der 9 Orte von „Jetzt im Odenwald“ (data/odenwald-live.json, alle 10 Min. erneuert): [(Name, Höhe, Temp, Wetter)].
    Werte älter als 75 Minuten zählen nicht; Fränkisch-Crumbach ist wie auf der Website ausgeblendet."""
    try:
        d = json.load(open(os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'odenwald-live.json'), encoding='utf-8'))
        jetzt = dt.datetime.now(TZ); out = []
        for o in (d.get('orte') or []) + (d.get('extra') or []):
            if 'Fränkisch-Crumbach' in o['name']: continue
            alt = not o.get('zeit') or (jetzt - dt.datetime.fromisoformat(o['zeit'])).total_seconds() > 75 * 60
            out.append((o['name'].replace(' i. Odw.', ''), o.get('el') or 0, None if alt else o.get('t'), None if alt else o.get('wx')))
        return out if sum(1 for x in out if x[2] is not None) >= 4 else None
    except Exception as e:
        print('Live-Orte nicht lesbar:', e); return None


def messwert_jetzt(q):
    """Aktuelle Temperatur einer Station (höchstens 75 Min. alt) oder None."""
    art, sid = q.split(':', 1); jetzt = dt.datetime.now(TZ)
    try:
        if art == 'wu':
            o = (get('https://api.weather.com/v2/pws/observations/current?stationId=%s&format=json&units=m&apiKey=%s' % (sid, WU_KEY)).get('observations') or [None])[0]
            if not o: return None
            t = dt.datetime.fromtimestamp(o['epoch'], TZ); v = (o.get('metric') or {}).get('temp')
        else:
            w = get('https://api.brightsky.dev/current_weather?dwd_station_id=%s&tz=Europe/Berlin' % sid).get('weather') or {}
            t = dt.datetime.fromisoformat(w['timestamp']).astimezone(TZ); v = w.get('temperature')
        if v is None or (jetzt - t).total_seconds() > 75 * 60: return None
        return round(v, 1)
    except Exception as e:
        print('Messwert %s nicht abrufbar:' % q, e); return None


def radar_ort(la, lo):
    """RADOLAN-Nowcast 2 h für einen Ort: Liste (Zeit, mm je 5 Min.) oder None."""
    import gzip
    for extra in ('&distance=0', '&distance=1000', ''):
        try:
            req = urllib.request.Request('https://api.brightsky.dev/radar?lat=%s&lon=%s&format=plain%s' % (la, lo, extra),
                                         headers={'User-Agent': 'wetter-badkoenig.de', 'Accept-Encoding': 'gzip'})
            with urllib.request.urlopen(req, timeout=30) as r:
                roh = r.read()
                if r.headers.get('Content-Encoding') == 'gzip': roh = gzip.decompress(roh)
            out = []
            for e in json.loads(roh).get('radar') or []:
                v = e.get('precipitation_5')
                while isinstance(v, list): v = v[0] if v else 0
                out.append((dt.datetime.fromisoformat(e['timestamp']).astimezone(TZ), (v or 0) / 100))
            return sorted(out)
        except Exception as e: print('Radar %s,%s:' % (la, lo), e)
    return None


def radar_satz():
    """Ein Satz für den ganzen Kreis (Regen jetzt / ab wann wo / trocken). None, wenn das Radar nicht abrufbar ist."""
    jetzt = dt.datetime.now(TZ); bis = jetzt + dt.timedelta(hours=2); S = 0.02
    jetzt_nass, start, ok = [], [], 0
    for n, el, q, la, lo in STORY_ORTE + [('Reichelsheim', 215, '', 49.713, 8.838), ('Brombachtal', 250, '', 49.735, 8.946), ('Lützelbach', 230, '', 49.784, 9.077)]:   # 9 Orte (19.11.2026)
        R = radar_ort(la, lo)
        if not R: continue
        ok += 1
        R = [(t, v) for t, v in R if jetzt - dt.timedelta(minutes=10) <= t <= bis]
        if any(v >= S for t, v in R if t <= jetzt + dt.timedelta(minutes=10)): jetzt_nass.append(n); continue
        z = next((t for t, v in R if v >= S), None)
        if z: start.append((z, n))
    if ok < 3: return None
    start.sort()
    def liste(xs): return xs[0] if len(xs) == 1 else ', '.join(xs[:-1]) + ' und ' + xs[-1]
    if not jetzt_nass and not start: return 2, 'Die nächsten 2 Stunden bleibt es im ganzen Kreis trocken.'
    if jetzt_nass:
        s = 'Gerade Regen in %s.' % liste(jetzt_nass)
        if start: s += ' Bald auch in %s.' % liste([n for z, n in start])
        elif len(jetzt_nass) < ok: s += ' Sonst bleibt es vorerst trocken.'
        return 61, s
    z0, n0 = start[0]; rest = [n for z, n in start[1:]]
    z0 = z0 - dt.timedelta(minutes=z0.minute % 5)
    s = 'Regen im Anmarsch: ab ca. %s Uhr in %s' % (z0.strftime('%H:%M'), n0)
    s += (', danach auch in %s.' % liste(rest)) if rest else '.'
    if len(start) < ok: s += ' Woanders bleibt es bis auf Weiteres trocken.'
    return 80, s


def feierabend(days):
    """17 Uhr: Temperatur Täler/Höhen (gewichtete Modellmischung) + Wetter aus der gemeinsamen Regen-Einstufung."""
    tag = days[0]['datum'].isoformat(); out = {}
    for grp, liste_ in (('tal', TAELER), ('hoch', HOEHEN)):
        werte = []
        for o in liste_:
            O = ort_daten(*o)
            if not O or not O.get('hourly'): continue
            H = O['hourly']; k = next((i for i, t in enumerate(H['time']) if t[:10] == tag and t[11:13] == '17'), None)
            if k is None: continue
            sw = sv = 0.0
            for m in MODELLE:
                w = gewicht(m, 0); v = (H.get('temperature_2m_' + m) or [None] * (k + 1))[k]
                if w and v is not None: sw += w; sv += w * v
            if sw: werte.append(sv / sw)
        out[grp] = round(sum(werte) / len(werte)) if werte else None
    st = (days[0].get('nied') or {}).get('fa', 'trocken'); sn = (days[0].get('nied') or {}).get('fa_schnee')
    out['wetter'] = {'trocken': (3 if (days[0].get('sonne') or 0) < 3 else 2, 'trocken'),
                     'vereinzelt': (3, 'kaum Regen'), 'schauer': (85 if sn else 80, 'Schnee-Schauer möglich' if sn else 'Schauer möglich'),
                     'regen': (73 if sn else 61, 'Schneefall' if sn else 'zeitweise Regen'), 'gewitter': (95, 'Gewitter möglich')}[st]
    return out


def sonnenuntergang(tag, la=49.743, lo=9.006):
    n = tag.timetuple().tm_yday; g = 2 * math.pi / 365 * (n - 1)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    de = 0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
    ha = math.degrees(math.acos(math.cos(math.radians(90.833)) / (math.cos(math.radians(la)) * math.cos(de)) - math.tan(math.radians(la)) * math.tan(de)))
    utc_min = 720 - 4 * (lo - ha) - eq
    off = 60 if tag.month in (11, 12, 1, 2, 3) else 120
    m = int(round(utc_min + off)); return '%d:%02d' % (m // 60, m % 60)


def mittagstory_info(days, warn, path):
    """Mittags-Story (1080x1920) für Nachmittag und Abend – 05.12.2026 (Kingman: „ja das passt“): Gerade gemessen (Kreis) ·
    Bis zum Abend (Odenwaldkreis) · Karte 15 Uhr · Leiste 13–20 Uhr Bad König · Gut zu wissen · Hinweis Abendausblick."""
    d = days[0]; m = days[1]; jetzt = dt.datetime.now(TZ)
    W, H = 1080, 1920
    im = Image.new('RGB', (W, H)); dr = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H; dr.line([0, y, W, y], fill=(int(70 + 80 * t), int(120 + 60 * t), int(190 + 30 * t)))
    for y in range(150):
        dr.line([0, y, W, y], fill=(int(32 + 18 * y / 150), int(82 + 28 * y / 150), int(150 + 22 * y / 150)))
    dr.rectangle([0, 150, W, 157], fill=(245, 175, 40))
    dr.text((40, 34), 'HEUTE NACHMITTAG', font=font(56, True), fill=(255, 255, 255))
    dr.text((40, 100), 'Odenwaldkreis · %s, %d. %s' % (TAGE[d['datum'].weekday()], d['datum'].day, MONATE[d['datum'].month - 1]), font=font(34), fill=(225, 238, 252))
    grau, dunkel, weiss = (120, 135, 155), (35, 55, 85), (255, 255, 255)
    def kasten(x0, y0, x1, y1, titel, farbe=None):
        dr.rounded_rectangle([x0, y0, x1, y1], radius=28, fill=farbe or weiss)
        fz = 27
        while fz > 18 and dr.textlength(titel, font=font(fz, True)) > (x1 - x0) - 50: fz -= 1
        dr.text(((x0 + x1) / 2, y0 + 34), titel, font=font(fz, True), fill=(255, 230, 150) if farbe else grau, anchor='mm')
    S = None
    if not DEMO:   # 17.12.2026 (Kingman): Stundenwerte frisch rechnen – der Lauf um 12:07 speichert in der Postzeit nicht (Werte waren 1 h alt und zu kalt)
        try:
            import odw_stunden, tempfile
            tmp = os.path.join(tempfile.gettempdir(), 'odw-mittag.json'); odw_stunden.ZIEL = tmp; odw_stunden.main()
            S = json.load(open(tmp, encoding='utf-8')); print('Mittags-Story: Stundenwerte frisch gerechnet')
        except BaseException as e: print('Mittags-Story: frische Stundenwerte nicht möglich, nehme gespeicherte:', e)
    if S is None: S = json.load(open(os.path.join(os.path.dirname(OUT), 'data', 'odenwald-stunden.json'), encoding='utf-8'))
    orte = S['orte']; hn = {n for n, *_ in HOEHEN}
    ix = [i for i, z in enumerate(S['zeiten']) if z[:10] == d['datum'].isoformat() and 13 <= int(z[11:13]) <= 19]
    # 1) Gerade gemessen (kurz) | Bis zum Abend
    y0, h0 = 180, 290
    kasten(40, y0, 520, y0 + h0, 'GERADE GEMESSEN')
    L = [x for x in (live_orte() or []) if x[2] is not None]
    if L:
        w_, k_ = max(L, key=lambda x: x[2]), min(L, key=lambda x: x[2])
        tv = '%d bis %d°' % (round(k_[2]), round(w_[2]))
        dr.text((280, y0 + 112), tv, font=font(70 if len(tv) <= 9 else 58, True), fill=(214, 88, 36), anchor='mm')
        dr.text((280, y0 + 168), 'im Odenwaldkreis · %s Uhr' % jetzt.strftime('%H:%M'), font=font(25), fill=grau, anchor='mm')
        dr.text((280, y0 + 212), 'wärmster: %s %s°' % (w_[0], ('%.1f' % w_[2]).replace('.', ',')), font=font(26, True), fill=dunkel, anchor='mm')
        dr.text((280, y0 + 252), 'kühlster: %s %s°' % (k_[0], ('%.1f' % k_[2]).replace('.', ',')), font=font(26, True), fill=dunkel, anchor='mm')
    kasten(560, y0, 1040, y0 + h0, 'BIS ZUM ABEND · ODENWALDKREIS', (40, 95, 170))
    def spanne(namen):
        v = [orte[o]['t'][i] for o in namen for i in ix if orte[o]['t'][i] is not None]
        return (round(min(v)), round(max(v))) if v else None
    sp = lambda a: '%d°' % a[1] if a[0] == a[1] else '%d bis %d°' % a
    st, sh = spanne([o for o in orte if o not in hn]), spanne([o for o in orte if o in hn])
    wx = [orte[o]['wx'][i] for o in orte for i in ix if orte[o]['wx'][i]]
    hw = max(set(wx), key=wx.count) if wx else 'bedeckt'
    wv = {'sonne': 'Sonnig', 'wolkig': 'Wechselnd bewölkt', 'bedeckt': 'Bedeckt', 'nebel': 'Neblig', 'regen': 'Regen', 'schauer': 'Schauer', 'schnee': 'Schnee', 'gewitter': 'Gewitter'}.get(hw, hw.capitalize())
    rps = [orte[o]['rp'][i] for o in orte for i in ix if orte[o]['rp'][i] is not None]; rpv = max(rps) if rps else 0
    tv = sp(st)
    dr.text((800, y0 + 112), tv, font=font(76 if len(tv) <= 9 else 62, True), fill=weiss, anchor='mm')
    dr.text((800, y0 + 168), 'in den Tälern' + (' · Höhen %s' % sp(sh) if sh else ''), font=font(25), fill=(215, 228, 248), anchor='mm')
    dr.text((800, y0 + 212), wv, font=font(29, True), fill=(235, 242, 252), anchor='mm')
    dr.text((800, y0 + 254), 'bis zum Abend trocken' if rpv < 30 else 'Regen möglich (%d %%)' % rpv, font=font(27, True), fill=(255, 235, 160) if rpv >= 30 else (205, 222, 245), anchor='mm')
    # 2) Karte 15 Uhr
    y1 = y0 + h0 + 20; hk = 700
    dr.rounded_rectangle([40, y1, W - 40, y1 + hk], radius=28, fill=(232, 240, 250))
    dr.text((W / 2, y1 + 36), 'SO SIEHT ES UM 15 UHR AUS', font=font(30, True), fill=(40, 70, 130), anchor='mm')
    i15 = next((i for i, z in enumerate(S['zeiten']) if z[:10] == d['datum'].isoformat() and z.endswith('T15:00')), None)
    k = web_karte({}, d, gross=1.35, werte={WEB_NAMEN.get(o, o): dict(t=v['t'][i15], wx=v['wx'][i15]) for o, v in orte.items()}) if i15 is not None else None
    if k is not None:
        sk = min(980 / k.width, (hk - 80) / k.height); kk = k.resize((int(k.width * sk), int(k.height * sk)), Image.LANCZOS)
        im.paste(kk, ((W - kk.width) // 2, y1 + 66 + (hk - 76 - kk.height) // 2), kk); dr = ImageDraw.Draw(im)
    # 3) Leiste 13–20 Uhr
    su = sonnenuntergang(d['datum']); suh = int(su.split(':')[0]) + 1
    y2 = y1 + hk + 20; h2 = 230
    kasten(40, y2, W - 40, y2 + h2, 'SO GEHT ES DURCH DEN NACHMITTAG · BAD KÖNIG')
    hs = [x for x in d.get('stunden') or [] if 13 <= x['h'] <= 20]
    for i, x in enumerate(hs):
        cx = 50 + 980 / len(hs) * (i + .5); nt = x['h'] >= suh
        dr.text((cx, y2 + 76), '%d Uhr' % x['h'], font=font(23), fill=grau, anchor='mm')
        c_ = x.get('code', 3) if x['rp'] < 30 or x.get('code', 3) >= 51 else 80
        if nt and c_ <= 2:
            dr.ellipse([cx - 22, y2 + 100, cx + 22, y2 + 144], fill=(245, 200, 70)); dr.ellipse([cx - 8, y2 + 92, cx + 32, y2 + 132], fill=weiss)
            if c_: icon(dr, cx + 8, y2 + 132, 34, 3, auf_weiss=True)
        else: icon(dr, cx, y2 + 122, 52, c_, auf_weiss=True)
        tt = round(x['t'])
        dr.text((cx, y2 + 170), '%d°' % tt, font=font(31, True), fill=t_farbe(tt), anchor='mm')
        dr.text((cx, y2 + 204), '%d %%' % x['rp'], font=font(21, True), fill=(43, 123, 214) if x['rp'] >= 30 else (165, 175, 190), anchor='mm')
    # 4) Gut zu wissen
    y3 = y2 + h2 + 20; h3 = 320
    kasten(40, y3, 1040, y3 + h3, 'GUT ZU WISSEN FÜR NACHMITTAG UND ABEND')
    tips = []
    rs = radar_satz()
    tips.append('Radar: ' + (rs[1] if rs else 'gerade nicht abrufbar'))
    # 17.12.2026 (Kingman): gleicher korrigierter Wert wie die Stundenleiste darüber (vorher Mittel der Roh-Talwerte: 6° statt 8°)
    x17 = next((x for x in d.get('stunden') or [] if x['h'] == 17), None)
    if x17: tips.append('Feierabend 17 Uhr: um %d° in Bad König' % round(x17['t']))
    tips.append('Sonnenuntergang %s Uhr' % su)
    NA = m.get('nacht') or {}; Lg = m.get('lage') or {}
    if Lg.get('glaette', 'keine') != 'keine': tips.append('Am Abend Glätte möglich')
    elif (m.get('frost_min') if m.get('frost_min') is not None else m['tmin']) < 0:
        fs = [x['h'] for x in d.get('stunden') or [] if x['h'] >= 17 and x['t'] <= 0]
        tips.append(('Ab etwa %d Uhr Frost' % fs[0]) if fs else 'In der Nacht Frost – Auto abdecken')
    for i, t_ in enumerate(tips[:5]):
        yy = y3 + 92 + i * 46
        dr.ellipse([80, yy - 8, 96, yy + 8], fill=(245, 175, 40))
        fz = 28
        while fz > 20 and dr.textlength(t_, font=font(fz, True)) > 900: fz -= 1
        dr.text((112, yy), t_, font=font(fz, True), fill=dunkel, anchor='lm')
    dr.text((W / 2, H - 100), 'Abendausblick mit der Nacht und morgen ab 19 Uhr ›', font=font(28, True), fill=(30, 60, 110), anchor='mm')
    dr.text((W / 2, H - 52), 'wetter-badkoenig.de', font=font(48, True), fill=(20, 45, 95), anchor='mm')
    im.save(path, quality=90)


def mittag_story(days, path):
    """05.12.2026: neue Mittags-Story „Heute Nachmittag“; klappt sie nicht, die bisherige „Jetzt im Odenwald“."""
    try: return mittagstory_info(days, [], path)
    except Exception as e:
        print('Neue Mittags-Story nicht möglich, bisherige:', e); return jetzt_story(days, path)


def jetzt_story(days, path):
    """Mittags-Story 1080x1920 „Jetzt im Odenwald“ (ersetzt seit 15.11.2026 die Kopie der Mittagskarte)."""
    W, H = 1080, 1920; jetzt = dt.datetime.now(TZ)
    im = Image.new('RGB', (W, H)); dr = ImageDraw.Draw(im)
    for y in range(H):   # Himmel: oben kräftig blau, unten hell
        t = y / H; a = (26, 107, 166); b = (207, 226, 239)
        dr.line([0, y, W, y], fill=tuple(int(a[i] + (b[i] - a[i]) * t ** 1.3) for i in range(3)))
    hug = Image.new('RGBA', (W, H), (0, 0, 0, 0)); hd = ImageDraw.Draw(hug)
    hd.ellipse([-300, 1480, 1500, 2500], fill=(79, 127, 74, 150)); hd.ellipse([-500, 1600, 860, 2600], fill=(62, 107, 59, 170))
    im = Image.alpha_composite(im.convert('RGBA'), hug).convert('RGB'); dr = ImageDraw.Draw(im)
    WT = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag']
    dr.text((72, 90), 'ODENWALD-WETTER · MITTAGSAUSBLICK', font=font(30, True), fill=(255, 230, 150))
    dr.text((68, 136), 'Jetzt im Odenwald', font=font(80, True), fill=(255, 255, 255))
    dr.text((72, 236), '%s, %d. %s · %s Uhr' % (WT[jetzt.weekday()], jetzt.day, MONATE[jetzt.month - 1], jetzt.strftime('%H:%M')), font=font(34), fill=(235, 244, 252))
    def karte(y0, h):
        sh = Image.new('RGBA', (W, H), (0, 0, 0, 0)); ImageDraw.Draw(sh).rounded_rectangle([72, y0 + 8, W - 72, y0 + h + 8], 44, fill=(0, 0, 0, 45))
        base = Image.alpha_composite(im.convert('RGBA'), sh).convert('RGB'); ImageDraw.Draw(base).rounded_rectangle([72, y0, W - 72, y0 + h], 44, fill=(232, 241, 249))
        return base
    BL, DK, GR = (26, 107, 166), (18, 37, 46), (106, 122, 131)
    # 1) Gerade gemessen
    werte = live_orte()   # 19.11.2026: dieselben 9 Orte und Messwerte wie „Jetzt im Odenwald“ auf der Website
    if not werte: werte = [(n, el, messwert_jetzt(q), None) for n, el, q, la, lo in STORY_ORTE]
    werte.sort(key=lambda x: -(x[2] if x[2] is not None else -99))
    da = [(n, v) for n, el, v, wx in werte if v is not None]
    RZ = 66 if len(werte) > 6 else 74
    y = 300; h1 = 110 + RZ * len(werte) + 70
    im = karte(y, h1); dr = ImageDraw.Draw(im)
    dr.text((112, y + 40), 'GERADE GEMESSEN', font=font(32, True), fill=BL)
    yy = y + 104
    for i, (n, el, v, wx) in enumerate(werte):
        dr.text((112, yy), n, font=font(38), fill=DK); w_ = dr.textlength(n, font=font(38))
        dr.text((112 + w_ + 18, yy + 12), '%d m' % el, font=font(26), fill=GR)
        t = ('%d°' % round(v)) if v is not None else '–'; tw = dr.textlength(t, font=font(46, True))
        dr.text((W - 112 - tw, yy - 6), t, font=font(46, True), fill=DK)
        if wx == 'nass':   # Tropfen wie auf der Website
            cx, cy = W - 112 - 150, yy + 22
            dr.polygon([(cx, cy - 22), (cx - 13, cy + 2), (cx + 13, cy + 2)], fill=(47, 127, 193)); dr.ellipse([cx - 14, cy - 6, cx + 14, cy + 20], fill=(47, 127, 193))
        elif WX_CODE.get(wx) is not None: icon(dr, W - 112 - 150, yy + 14, 50, WX_CODE[wx], auf_weiss=True)
        if i < len(werte) - 1: dr.line([112, yy + RZ - 12, W - 112, yy + RZ - 12], fill=(220, 230, 238), width=2)
        yy += RZ
    if len(da) >= 2:
        hi = max(da, key=lambda x: x[1]); lo_ = min(da, key=lambda x: x[1])
        satz = 'Überall ähnlich, um %d°.' % round(hi[1]) if hi[1] - lo_[1] < 1 else '%s in %s, %s in %s.' % ('Am wenigsten frostig' if hi[1] < 0 else 'Am wenigsten kalt' if hi[1] < 10 else 'Am mildesten' if hi[1] < 18 else 'Am wärmsten', hi[0], 'am kältesten' if lo_[1] < 0 else 'am kühlsten', lo_[0])   # 23.11.2026
        dr.text((112, yy + 4), satz, font=font(28), fill=(75, 91, 99))
    # 2) Regen-Radar
    y += h1 + 36; rs = radar_satz()
    ic, txt = rs if rs else (3, 'Das Regen-Radar ist gerade nicht abrufbar.')
    zeilen = textwrap.wrap(txt, 31)[:5]; h2 = max(230, 120 + 46 * len(zeilen))
    im = karte(y, h2); dr = ImageDraw.Draw(im)
    dr.text((112, y + 40), 'REGEN-RADAR · NÄCHSTE 2 STUNDEN', font=font(32, True), fill=BL)
    icon(dr, 165, y + 150, 92, ic)
    for k, z in enumerate(zeilen): dr.text((236, y + 100 + k * 46), z, font=font(36), fill=DK)
    # 3) Feierabend
    y += h2 + 36; fa = feierabend(days); h3 = 240
    im = karte(y, h3); dr = ImageDraw.Draw(im)
    dr.text((112, y + 40), 'FEIERABEND-WETTER · 17 UHR', font=font(32, True), fill=BL)
    spalten = [('%s°' % fa['tal'] if fa.get('tal') is not None else '–', 'Täler'), ('%s°' % fa['hoch'] if fa.get('hoch') is not None else '–', 'Höhen'),
               (fa['wetter'][0], fa['wetter'][1])]
    for k, (gr, kl) in enumerate(spalten):
        cx = 112 + (W - 224) * (k * 2 + 1) / 6
        if isinstance(gr, int): icon(dr, cx, y + 124, 72, gr)
        else: f = font(60, True); w_ = dr.textlength(gr, font=f); dr.text((cx - w_ / 2, y + 100), gr, font=f, fill=DK)
        f2 = font(28); w_ = dr.textlength(kl, font=f2); dr.text((cx - w_ / 2, y + 186), kl, font=f2, fill=GR)
    t = 'Mehr auf wetter-badkoenig.de · Folgt uns!'; f = font(32, True); w_ = dr.textlength(t, font=f)
    dr.text(((W - w_) / 2, H - 92), t, font=f, fill=(255, 255, 255), stroke_width=2, stroke_fill=(30, 60, 40))
    im.save(path, quality=90)


def mittagstory(src, path):
    """Mittags-Story (1080x1920) für Facebook + Instagram: die quadratische Mittagskarte im Hochformat,
    oben und unten Rahmen, damit in der Story nichts abgeschnitten wird."""
    W, H = 1080, 1920
    im = Image.new('RGB', (W, H)); dr = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H
        dr.line([0, y, W, y], fill=(int(22 + 30 * t), int(70 + 50 * t), int(130 + 60 * t)))
    def mitte(y, txt, f, col=(255, 255, 255)):
        w = dr.textlength(txt, font=f); dr.text(((W - w) / 2, y), txt, font=f, fill=col)
    mitte(190, 'ODENWALD-WETTER', font(64, True), (255, 230, 150))
    mitte(275, 'Mittags-Update', font(52))
    karte = Image.open(src).convert('RGB').resize((W - 60, W - 60))
    im.paste(karte, (30, 420))
    mitte(1530, 'So geht der Tag weiter', font(54, True))
    mitte(1730, 'Live-Werte & Vorhersage', font(42), (230, 240, 255))
    mitte(1790, 'wetter-badkoenig.de', font(58, True))
    im.save(path, quality=90)


def abend(now):
    """Abendlauf (19 Uhr): Text und Bild für den Ausblick auf morgen/übermorgen (freitags Wochenende)
    -> fb/abend.jpg + fb/abend.json (Text ist die Beschreibung des Abendvideos) sowie die Abend-Story fb/abendstory.jpg."""
    if '--nur-abends' in sys.argv:
        if now.hour < 19:
            print('Noch vor 19 Uhr Ortszeit (%s) – übersprungen.' % now.strftime('%H:%M')); return
        try:
            alt = dt.datetime.fromisoformat(json.load(open(os.path.join(OUT, 'abend.json'), encoding='utf-8'))['erstellt']).astimezone(TZ)
            if alt.date() == now.date() and alt.hour >= 19: print('Abendbeitrag heute schon erstellt – übersprungen.'); return
        except Exception:
            pass
    days, warn = demo() if DEMO else load()
    if not DEMO: treffer_merken(days, now); nacht_check_push()   # 17.12.2026: Nacht-Check meldet große Korrekturen
    if not DEMO: nacht_merken(days, now)   # 17.12.2026: für die Nachtbilanz des Wächters um 7:45
    wochenende = days[0]['datum'].weekday() == 4   # Freitag
    paar = days[1:3]
    labels = ('SAMSTAG', 'SONNTAG') if wochenende else ('MORGEN', 'ÜBERMORGEN')
    kopf = 'Wochenendwetter' if wochenende else 'Ausblick auf %s, %d. %s' % (TAGE[paar[0]['datum'].weekday()], paar[0]['datum'].day, MONATE[paar[0]['datum'].month - 1])
    os.makedirs(OUT, exist_ok=True)
    # abend.jpg (Abendbeitrag-Bild) seit 15.11.2026 nicht mehr gebaut – der Text bleibt die Beschreibung des Abendvideos
    txt = text_abend(paar, wochenende, warn, days[3:6])
    open(os.path.join(OUT, 'abend.txt'), 'w', encoding='utf-8').write(txt)
    json.dump({'erstellt': now.isoformat(timespec='minutes'), 'text': txt}, open(os.path.join(OUT, 'abend.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    try:   # Abend-Story für Instagram: das Wetter von morgen
        story(days, warn, os.path.join(OUT, 'abendstory.jpg'), abends=True)
        json.dump({'erstellt': now.isoformat(timespec='minutes'), 'datum': days[0]['datum'].isoformat()},
                  open(os.path.join(OUT, 'abendstory.json'), 'w', encoding='utf-8'))
    except Exception as e: print('Abend-Story nicht erstellt:', e)
    if not DEMO:   # 02.12.2026: frische Daten fürs Abendvideo – Max spricht dieselbe Nacht wie die Abend-Story
        try:
            json.dump({'erstellt': now.isoformat(timespec='minutes'), 'warn': warn, 'warn_stufe': WARN_STUFE, 'warn_info': WARN_INFO,
                       'tage': [dict(d, datum=d['datum'].isoformat()) for d in days], 'orte': orte_einzeln(days)},
                      open(os.path.join(OUT, 'daten.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        except Exception as e: print('Abend-Daten nicht geschrieben:', e)
    print(txt)


def main():
    now = dt.datetime.now(TZ)
    if '--reserve' in sys.argv: return reserve_auffrischen()
    if '--abend' in sys.argv: return abend(now)
    if '--nur-um-6' in sys.argv:
        if now.hour < 6:
            print('Noch vor 6 Uhr Ortszeit (%s) – übersprungen.' % now.strftime('%H:%M')); return
        try:
            alt = dt.datetime.fromisoformat(json.load(open(os.path.join(OUT, 'post.json'), encoding='utf-8'))['erstellt']).astimezone(TZ)
            if alt.date() == now.date() and alt.hour >= 6:   # nachts (z. B. durch Änderungen) erstellte Beiträge zählen nicht
                print('Heute schon erstellt – übersprungen.'); return
        except Exception:
            pass
    days, warn = demo() if DEMO else load()
    os.makedirs(OUT, exist_ok=True)
    if '--nur-stories' in sys.argv:   # 19.11.2026: Knopf „Story-Bilder neu erstellen (ohne Posten)“ in der Zentrale
        for name, f in (('story', lambda p: story(days, warn, p)), ('abendstory', lambda p: story(days, warn, p, abends=True)),
                        ('mittagstory', lambda p: mittag_story(days, p))):
            try:
                f(os.path.join(OUT, name + '.jpg'))
                json.dump({'erstellt': now.isoformat(timespec='minutes'), 'datum': days[1 if name == 'abendstory' else 0]['datum'].isoformat()},
                          open(os.path.join(OUT, name + '.json'), 'w', encoding='utf-8'))
                print('Neu erstellt:', name)
            except Exception as e: print('%s nicht erstellt:' % name, e)
        return
    if not DEMO: treffer_merken(days, now)
    # post.jpg (Tagesbild) seit 15.11.2026 nicht mehr gebaut – post.txt/post.json bleiben (Beschreibung des Morgenvideos)
    try:
        story(days, warn, os.path.join(OUT, 'story.jpg'))
        json.dump({'erstellt': now.isoformat(timespec='minutes'), 'datum': days[0]['datum'].isoformat()}, open(os.path.join(OUT, 'story.json'), 'w', encoding='utf-8'))
    except Exception as e: print('Story nicht erstellt:', e)
    txt = text(days, warn)
    open(os.path.join(OUT, 'post.txt'), 'w', encoding='utf-8').write(txt)
    json.dump({'erstellt': now.isoformat(timespec='minutes'), 'warn': warn, 'warn_stufe': WARN_STUFE, 'warn_info': WARN_INFO, 'tage': [dict(d, datum=d['datum'].isoformat()) for d in days],
               'orte': {} if DEMO else orte_einzeln(days)},
              open(os.path.join(OUT, 'daten.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    json.dump({'erstellt': now.isoformat(timespec='minutes'), 'text': txt}, open(os.path.join(OUT, 'post.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    if '--mittag' in sys.argv:   # Mittagsbeitrag: Reliefkarte des Kreises mit dem Rest des Tages
        try:
            rest, live = mittagskarte(days, warn, os.path.join(OUT, 'mittag.jpg'))
            mtxt = text_mittag(days, rest, live, warn)
            open(os.path.join(OUT, 'mittag.txt'), 'w', encoding='utf-8').write(mtxt)
            json.dump({'erstellt': now.isoformat(timespec='minutes'), 'datum': days[0]['datum'].isoformat(), 'text': mtxt},
                      open(os.path.join(OUT, 'mittag.json'), 'w', encoding='utf-8'), ensure_ascii=False)
            print(mtxt)
            try:   # Mittags-Story (Hochformat) für Facebook + Instagram
                try: mittag_story(days, os.path.join(OUT, 'mittagstory.jpg'))   # „Jetzt im Odenwald“ (15.11.2026)
                except Exception as e:
                    print('Story „Jetzt im Odenwald“ nicht möglich, nehme die Karte:', e)
                    mittagstory(os.path.join(OUT, 'mittag.jpg'), os.path.join(OUT, 'mittagstory.jpg'))
                json.dump({'erstellt': now.isoformat(timespec='minutes'), 'datum': days[0]['datum'].isoformat()},
                          open(os.path.join(OUT, 'mittagstory.json'), 'w', encoding='utf-8'))
            except Exception as e: print('Mittags-Story nicht erstellt:', e)
        except Exception as e:
            print('Mittagskarte nicht erstellt:', e)
    print(txt)


if __name__ == '__main__':
    main()
