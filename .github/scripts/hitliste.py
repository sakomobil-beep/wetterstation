#!/usr/bin/env python3
"""Hitliste des Tages (30.11.2026, Kingmans Wunsch – Idee 3 von nordhessenwetter.de):
wärmster, kältester, nassester und windigster Ort im Odenwald – aus den eigenen Stationen in „Aktuell Odenwald“
(data/odenwald-archiv/JJJJ-MM.json, je Messung [Temperatur, Feuchte, Wind, Böe, Regen seit Mitternacht]).

Genutzt von:  wetter_video.py  -> Max' Satz im Morgenvideo („Kältester Ort heute Nacht war …“)
              glaette_karte.py -> data/hitliste.json für die Website (Testseite test-glaette.html)"""
import json, os, datetime as dt
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Berlin')
ARCHIV = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data', 'odenwald-archiv')
KURZ = {'Höchst i. Odw.': 'Höchst', 'Höchst i.Odw.': 'Höchst'}
MIN_WERTE = 8   # so viele Messungen braucht ein Ort im Zeitraum, sonst zählt er nicht (Ausfälle, Ersatzstationen)


def _lade(monate):
    A = {}
    for m in monate:
        try:
            for ort, v in json.load(open(os.path.join(ARCHIV, m + '.json'), encoding='utf-8')).items():
                A.setdefault(ort, {}).update(v)
        except Exception: pass
    return A


def _werte(von, bis):
    """{ort: [(zeit, [t, rh, w, g, r]), …]} im Zeitraum [von, bis) – Ortszeit, naive ISO-Zeiten wie im Archiv."""
    monate = sorted({von.strftime('%Y-%m'), bis.strftime('%Y-%m')})
    a, b = von.strftime('%Y-%m-%dT%H:%M'), bis.strftime('%Y-%m-%dT%H:%M')
    R = {}
    for ort, v in _lade(monate).items():
        h = [(t, x) for t, x in sorted(v.items()) if a <= t < b and x and x[0] is not None]
        if len(h) >= MIN_WERTE: R[ort] = h
    return R


def kurz(ort): return KURZ.get(ort, ort)


def nacht(jetzt=None):
    """Kältester Ort der vergangenen Nacht (Vortag 18 Uhr bis heute 9 Uhr bzw. bis jetzt). -> (Ort, Wert) oder None."""
    jetzt = jetzt or dt.datetime.now(TZ)
    heute = jetzt.date()
    von = dt.datetime.combine(heute - dt.timedelta(days=1), dt.time(18))
    bis = min(dt.datetime.combine(heute, dt.time(9)), jetzt.replace(tzinfo=None))
    W = _werte(von, bis)
    if len(W) < 4: return None
    m = {o: min(x[0] for _, x in h) for o, h in W.items()}
    o = min(m, key=m.get)
    return kurz(o), round(m[o], 1)


def tag(jetzt=None):
    """Hitliste des laufenden Tages (0 Uhr bis jetzt): je Kategorie Ort + Wert, dazu alle Orte."""
    jetzt = jetzt or dt.datetime.now(TZ)
    von = dt.datetime.combine(jetzt.date(), dt.time(0))
    W = _werte(von, jetzt.replace(tzinfo=None) + dt.timedelta(minutes=1))
    if len(W) < 4: return None
    O = {}
    for o, h in W.items():
        O[kurz(o)] = dict(tmax=round(max(x[0] for _, x in h), 1), tmin=round(min(x[0] for _, x in h), 1),
                          regen=round(max((x[4] or 0) for _, x in h), 1), boe=round(max((x[3] or 0) for _, x in h), 1))
    best = lambda k, f: (lambda o: dict(ort=o, wert=O[o][k]))(f(O, key=lambda x: O[x][k]))
    n = nacht(jetzt)
    return dict(stand=jetzt.isoformat(timespec='minutes'), datum=jetzt.date().isoformat(), stationen=len(O),
                waermster=best('tmax', max), kaeltester=best('tmin', min), nassester=best('regen', max), windigster=best('boe', max),
                nacht=dict(ort=n[0], wert=n[1]) if n else None, orte=O)


def max_satz(rnd, jetzt=None):
    """Satz für Max im Morgenvideo (30.11.2026): „Kältester Ort heute Nacht war Oberzent mit minus 0,9 Grad.“"""
    try:
        n = nacht(jetzt)
        if not n: return ''
        w = ('%.1f' % n[1]).replace('.', ',').replace('-', 'minus ')
        if w in ('0,0', 'minus 0,0'): w = '0'
        return rnd.choice(['Kältester Ort heute Nacht war %s mit %s Grad.', 'Am kältesten war es heute Nacht in %s, mit %s Grad.',
                           'Die kälteste Ecke heute Nacht: %s mit %s Grad.']) % (n[0], w)
    except Exception as e:
        print('Hitliste nicht möglich:', e); return ''


if __name__ == '__main__':
    import random
    print(json.dumps(tag(), ensure_ascii=False, indent=1)[:900])
    print(max_satz(random.Random(1)))
