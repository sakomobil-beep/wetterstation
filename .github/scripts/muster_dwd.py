#!/usr/bin/env python3
"""08.12.2026 (Kingman): Muster der automatischen DWD-Warnbilder je Stufe 2–4 (Bildbeitrag + Story) für die Zentrale
(⚡ Sondermeldungen › „So sehen DWD-Warnungen aus“). Erfundene Warnungen, gebaut mit demselben Programm wie die echten (uw_story).
Stufe 1 wird nicht gepostet. Ergebnis: data/muster/dwd-stufe{2,3,4}-post.jpg / -story.jpg + data/muster/dwd.json."""
import os, sys, json, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
import uw_story as U

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
ZIEL = os.path.join(ROOT, 'data', 'muster')
MUSTER = {
    2: ('Amtliche WARNUNG vor STURMBÖEN', dict(von='2026-12-08T14:00:00+01:00', bis='2026-12-08T22:00:00+01:00', gebiet='',
        text='Es treten Sturmböen mit Geschwindigkeiten um 70 km/h (20 m/s, 38 kn, Bft 8) aus südwestlicher Richtung auf. In exponierten Lagen muss mit Sturmböen bis 85 km/h gerechnet werden.', rat='')),
    3: ('Amtliche UNWETTERWARNUNG vor GLATTEIS', dict(von='2026-12-09T05:00:00+01:00', bis='2026-12-09T12:00:00+01:00', gebiet='',
        text='Es tritt verbreitet Glatteis durch gefrierenden Regen auf. Es besteht eine erhebliche Gefahr durch Glatteis.', rat='')),
    4: ('Amtliche WARNUNG vor EXTREMEN ORKANBÖEN', dict(von='2026-12-08T16:00:00+01:00', bis='2026-12-09T02:00:00+01:00', gebiet='',
        text='Es treten verbreitet extreme Orkanböen mit Geschwindigkeiten um 140 km/h aus westlicher Richtung auf. Es besteht Lebensgefahr durch umstürzende Bäume und herabstürzende Gegenstände.', rat='')),
}


def main():
    os.makedirs(ZIEL, exist_ok=True); heute = dt.date(2026, 12, 8); out = []
    for st, (w, i) in MUSTER.items():
        sp = os.path.join(ZIEL, 'dwd-stufe%d-story.jpg' % st); pp = os.path.join(ZIEL, 'dwd-stufe%d-post.jpg' % st)
        U.bauen([w], {w: i}, st, heute, sp); U.feed(sp, pp, st)
        out.append(dict(stufe=st, titel={2: 'Stufe 2 – markantes Wetter', 3: 'Stufe 3 – Unwetter', 4: 'Stufe 4 – extremes Unwetter'}[st],
                        post=os.path.basename(pp), story=os.path.basename(sp), text=U.text([w], {w: i}, st, heute)))
    json.dump(out, open(os.path.join(ZIEL, 'dwd.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('DWD-Muster gebaut:', [m['stufe'] for m in out])


if __name__ == '__main__':
    main()
