#!/usr/bin/env python3
"""22.12.2026 (Kingman): Weihnachtsgruß der Wetterstation – kurzes Video mit Max aus dem Weihnachtsstudio (ca. 20 s).
Ausgabe: fb/weihnachtsgruss.mp4 + fb/weihnachtsgruss.json. KEIN Autopost – gepostet wird nur von Hand nach Kingmans Freigabe.
Der Wettersatz für Heiligabend kommt aus der gemeinsamen Vorhersage (fb/daten.json), wenn der 24.12. darin steht."""
import os, sys, json, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.argv.append('--abend')   # Studio-Kulisse wie im Abendvideo
import wetter_video as V

TAG = dt.date(2026, 12, 24)


def wettersatz():
    try:
        d = json.load(open(os.path.join(V.FB, 'daten.json'), encoding='utf-8'))
        t = next(x for x in d['tage'] if str(x.get('datum'))[:10] == TAG.isoformat())
        st = (t.get('nied') or {}).get('stufe') or ''
        lo, hi = round(t.get('frost_min', t['tmin'])), round(t['tmax'])
        w = ('mit etwas Regen' if st == 'regen' else 'mit ein paar Schauern' if st in ('schauer', 'vereinzelt') else 'und meist trocken')
        return 'Weiß wird es bei uns im Odenwald dieses Jahr leider nicht: Heiligabend bleibt mild, bei %d bis %d Grad %s.' % (lo, hi, w)
    except Exception as e:
        print('Wettersatz ohne Daten:', e)
        return 'Weiß wird es bei uns im Odenwald dieses Jahr leider nicht, dafür bleibt es mild.'


def main():
    ws = wettersatz()
    rot, gruen = (190, 40, 45), (30, 120, 70)
    karte = V.tafel_text('FROHE WEIHNACHTEN', ['wünscht euch die', 'Private Wetterstation', 'Bad König'], rot)
    seg = [dict(art='intro', bg='studio', tafel_img=karte, text='Ei gude, ihr Lieben! Heute mal ganz ohne Wetterkarte: Die Private Wetterstation Bad König und ich, euer Max, wünschen euch von Herzen frohe Weihnachten!'),
           dict(art='wissen', bg='studio', tafel_img=V.tafel_text('HEILIGABEND', [ws.split(': ', 1)[-1].replace('Heiligabend bleibt mild, bei', 'Mild,').rstrip('.') + '.', 'Grüne Weihnachten!'], gruen),
                text=ws + ' Aber gemütlich wird es drinnen ja sowieso.'),
           dict(art='outro', bg='studio', tafel_img=V.tafel_text('DANKE!', ['Schön, dass ihr', 'jeden Tag dabei seid.', 'Frohe Weihnachten', 'aus Bad König!'], rot),
                text='Danke, dass ihr jeden Tag dabei seid! Habt ein schönes Fest mit euren Liebsten – und bleibt gesund. Frohe Weihnachten aus Bad König!')]
    ziel = os.path.join(V.FB, 'weihnachtsgruss.mp4')
    V.baue(seg, TAG, ziel, None, titel='Frohe Weihnachten')
    beitrag = '\n'.join(['🎄 Frohe Weihnachten aus Bad König! 🎄', '',
                         'Die Private Wetterstation Bad König und Max wünschen euch und euren Familien ein wunderschönes Weihnachtsfest, gemütliche Feiertage und ganz viel Gesundheit. ✨',
                         '', 'Danke, dass ihr jeden Tag dabei seid – ihr seid die Besten! ❤️', '',
                         '🌦️ Das Wetter gibt es natürlich auch an den Feiertagen: https://wetter-badkoenig.de', '',
                         '#FroheWeihnachten #BadKönig #Odenwald #Wetterstation #Weihnachten'])
    json.dump(dict(erstellt=dt.datetime.now().astimezone().isoformat(timespec='minutes'), titel='Frohe Weihnachten von der Wetterstation Bad König',
                   autopost=False, skript=' '.join(s['text'] for s in seg), beitrag=beitrag),
              open(os.path.join(V.FB, 'weihnachtsgruss.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('Weihnachtsgruß fertig:', ' '.join(s['text'] for s in seg))


if __name__ == '__main__':
    main()
