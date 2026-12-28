"""Postzeit-Schutzfenster (01.12.2026, Kingman): 10 Min. vor bis 15 Min. nach jeder Postzeit.
Gleiche Regel wie im Control Center (WC). Exit-Code 0 = gerade Schutzfenster, 1 = frei.
Wird von Abläufen genutzt, die sonst ins Repo speichern würden – Speichern während einer Postzeit
kann das Veröffentlichen der Website abbrechen (so fiel am 01.12.2026 die Mittagskarte aus)."""
import datetime as dt, sys
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Berlin')


def postzeiten(tag):
    wd = tag.isoweekday() % 7   # 0 = Sonntag wie in JavaScript
    L = [(7, 0, 'Morgenvideo'), (12, 0, 'Mittags-Story')]   # 08.12.2026: auch Sa/So 7 Uhr
    if 1 <= wd <= 5: L.append((15, 0, 'Wetterwissen'))
    L.append((19, 0, 'Abendvideo'))   # 08.12.2026: auch sonntags 19 Uhr (Wochenausblick gestrichen)
    if wd == 0: L.append((20, 30, 'Wochenprognose'))   # 13.12.2026: Bildpost sonntags 20:30 Uhr
    if tag.day == 1: L.append((21, 7, 'Monatsrückblick'))
    if tag.month == 12 and tag.day == 30: L.append((18, 0, 'Jahresrückblick'))
    return [(dt.datetime.combine(tag, dt.time(h, m), TZ), n) for h, m, n in L]


def fenster(jetzt=None):
    jetzt = jetzt or dt.datetime.now(TZ)
    for t, n in postzeiten(jetzt.date()):
        if t - dt.timedelta(minutes=10) <= jetzt < t + dt.timedelta(minutes=15): return n, t
    return None


if __name__ == '__main__':
    f = fenster()
    if f: print('Schutzfenster: %s um %s Uhr' % (f[0], f[1].strftime('%H:%M'))); sys.exit(0)
    sys.exit(1)
