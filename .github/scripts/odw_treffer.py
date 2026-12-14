"""Trefferquote Odenwald – Messwerte (02.12.2026, Kingman: „wie genau war die Vorhersage im Odenwald?“, Täler und Höhen getrennt).

Für jeden abgeschlossenen Tag, für den Max eine Odenwald-Vorhersage gemacht hat (fb/treffer-odenwald.json), wird aus der
Messwert-Datenbank der Odenwald-Stationen (data/odenwald-archiv/JJJJ-MM.json, Format {station: {zeit: [t, rh, w, g, r]}}) berechnet:
  • Täler: Höchst- und Tiefstwert der Tal-Stationen im Mittel (Breuberg, Höchst, Bad König, Michelstadt, Brombachtal, Reichelsheim)
  • Höhen: dasselbe für Mossautal und Oberzent
  • Niederschlag: Tagessumme im Mittel der Stationen und die höchste Einzelsumme
  • Böen: stärkste gemessene Böe (km/h)
Eine Station zählt nur, wenn sie an dem Tag in mind. 18 verschiedenen Stunden gemeldet hat.
Ergebnis -> data/odenwald-ist.json. Läuft stündlich im Ablauf „DWD-Warnung (schnell)“ (nicht in den Postzeit-Schutzfenstern).
"""
import datetime as dt, json, os
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Berlin')
BASIS = os.path.join(os.path.dirname(__file__), '..', '..')
VOR = os.path.join(BASIS, 'fb', 'treffer-odenwald.json')
IST = os.path.join(BASIS, 'data', 'odenwald-ist.json')
ARCHIV = os.path.join(BASIS, 'data', 'odenwald-archiv')
TAELER = ['Breuberg', 'Höchst i. Odw.', 'Bad König', 'Michelstadt', 'Brombachtal', 'Reichelsheim']
HOEHEN = ['Mossautal', 'Oberzent']


def lade(p, leer):
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return leer


def tag_werte(A, station, tag):
    W = [(z, v) for z, v in (A.get(station) or {}).items() if z.startswith(tag) and v and v[0] is not None]
    if len({z[11:13] for z, _ in W}) < 18: return None
    t = [v[0] for _, v in W]
    r = [v[4] for _, v in W if len(v) > 4 and v[4] is not None]
    g = [v[3] for _, v in W if len(v) > 3 and v[3] is not None]
    return {'tmax': max(t), 'tmin': min(t), 'regen': max(r) if r else None, 'boe': max(g) if g else None}


def mittel(L, k):
    x = [w[k] for w in L if w and w.get(k) is not None]
    return round(sum(x) / len(x), 1) if x else None


def main():
    heute = dt.datetime.now(TZ).date()
    V, I = lade(VOR, {}), lade(IST, {})
    neu = 0
    for tag in sorted(V):
        if tag >= heute.isoformat() or (tag in I and I[tag].get('fertig')): continue
        A = lade(os.path.join(ARCHIV, tag[:7] + '.json'), {})
        tal = {s: tag_werte(A, s, tag) for s in TAELER}
        hoch = {s: tag_werte(A, s, tag) for s in HOEHEN}
        T = [w for w in tal.values() if w]; H = [w for w in hoch.values() if w]
        if not T: continue
        alle = T + H
        regen = [w['regen'] for w in alle if w.get('regen') is not None]
        boe = [w['boe'] for w in alle if w.get('boe') is not None]
        I[tag] = {'tal_max': mittel(T, 'tmax'), 'tal_min': mittel(T, 'tmin'), 'hoch_max': mittel(H, 'tmax'), 'hoch_min': mittel(H, 'tmin'),
                  'regen': round(sum(regen) / len(regen), 1) if regen else None, 'regen_max': round(max(regen), 1) if regen else None,
                  'boe': round(max(boe)) if boe else None,
                  'tal_stationen': [s for s, w in tal.items() if w], 'hoch_stationen': [s for s, w in hoch.items() if w],
                  'fertig': tag < (heute - dt.timedelta(days=1)).isoformat() or dt.datetime.now(TZ).hour >= 3}
        neu += 1
    if neu:
        grenze = (heute - dt.timedelta(days=90)).isoformat()
        json.dump({k: I[k] for k in sorted(I) if k >= grenze}, open(IST, 'w', encoding='utf-8'), ensure_ascii=False)
        print('Odenwald-Messwerte für die Trefferquote:', neu, 'Tag(e)')
    else: print('Odenwald-Trefferquote: nichts Neues.')


if __name__ == '__main__':
    main()
