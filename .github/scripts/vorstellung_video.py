#!/usr/bin/env python3
"""Vorstellungsvideo „Max stellt sich vor“ (29.11.2026, Kingmans Wunsch) – kurzer Spotlight-Clip (ca. 70 s, Hochformat 720×1280)
zum Posten in anderen Kanälen. Aufbau nach üblichen Kurzvideo-Regeln: starker Einstieg in den ersten Sekunden, ein Angebot pro Karte,
große Schrift (auch ohne Ton verständlich), am Ende genau ein klarer Aufruf: Folgen.
Kulisse: Max im Wissenszimmer, auf dem Bildschirm laufen die Karten. Ausgabe: fb/vorstellung.mp4 + fb/vorstellung.json – kein Autopost."""
import os, sys, json, math, tempfile, subprocess, datetime as dt
import numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wetter_video as V
import wissen_video as WV
from wetter_video import F, sprich, dauer, pegel, moderator, FPS, W, H, FB

TEILE = [
    ('hook', 'Wollt ihr wissen, wie das Wetter bei euch im Odenwald wirklich wird? Dann bleibt kurz dran! Das Wetter für den ganzen Odenwald, von Michelstadt bis Beerfelden, von Erbach bis Breuberg!',
     ('Wetter aus dem Odenwald', 'Hallo, ich bin Max!', 'euer Wettersprecher aus Bad König', (110, 30, 50))),
    ('wer', 'Ich bin Max, euer Wettersprecher aus Bad König. Wir haben eine eigene Wetterstation, und die misst rund um die Uhr, wie das Wetter bei uns wirklich ist.',
     ('Unsere eigene Station', 'Bad König', 'Wetter für den ganzen Odenwald', (25, 70, 120))),
    ('morgen', 'Jeden Morgen um sieben, am Wochenende um acht, gibt es von mir das Wettervideo für den ganzen Tag.',
     ('Jeden Morgen', 'Wettervideo', 'Mo–Fr 7 Uhr · Sa/So 8 Uhr', (180, 110, 20))),
    ('stories', 'Über den Tag gibt es kurze Stories: morgens, mittags und abends.',
     ('Über den Tag', 'Stories', 'morgens · mittags · abends', (120, 50, 120))),
    ('mittag', 'Mittags um zwölf kommt die Wetterkarte für den Nachmittag.',
     ('Mittags', 'Wetterkarte', '12 Uhr · der Nachmittag', (40, 110, 70))),
    ('wissen', 'Montag bis Freitag um fünfzehn Uhr erkläre ich euch in Wetterwissen, wie das Wetter funktioniert.',
     ('Nachmittags', 'Wetterwissen', 'Mo–Fr 15 Uhr', (30, 70, 120))),
    ('abend', 'Am Abend um neunzehn Uhr kommt das Abendvideo mit dem Wetter für morgen. Und sonntags um zwanzig Uhr der Blick auf die ganze Woche.',
     ('Abends', 'Abendvideo', 'Mo–Sa 19 Uhr · So 20 Uhr Wochenausblick', (35, 40, 90))),
    ('warn', 'Und wenn es ungemütlich wird, warne ich euch sofort, rund um die Uhr, mit den Warnungen vom Deutschen Wetterdienst.',
     ('Rund um die Uhr', 'Unwetter-Warnung', 'sofort, mit DWD-Warnungen', (150, 30, 30))),
    ('liste', 'Alles kostenlos, alles aus dem Odenwald, und alle Live-Werte findet ihr auf wetter badkoenig punkt de.',
     None),
    ('folgen', 'Also: Folgt uns auf Facebook, Instagram und Threads, dann habt ihr immer das aktuelle Wetter. Ich bin Max, bis bald!',
     ('Jetzt folgen!', 'immer aktuelles Wetter', 'Facebook · Instagram · Threads', (110, 30, 50))),
]
LISTE = ['Morgenvideo', 'Stories über den Tag', 'Mittagskarte', 'Wetterwissen', 'Abendvideo & Wochenausblick', 'Unwetter-Warnungen']


def untertitel(text, zt_rel, dauer_):
    """Mitlaufende Untertitel (viele schauen ohne Ton): Satzstück passend zum Sprechfortschritt."""
    w_ = text.split(); stk = [' '.join(w_[k:k + 5]) for k in range(0, len(w_), 5)]
    s = stk[min(len(stk) - 1, int(len(stk) * max(0, zt_rel) / max(0.1, dauer_)))]
    im = Image.new('RGBA', (W, 110), (0, 0, 0, 0)); d = ImageDraw.Draw(im); f = F(27)
    bw = d.textlength(s, font=f) + 40
    d.rounded_rectangle([(W - bw) / 2, 20, (W + bw) / 2, 90], radius=16, fill=(0, 0, 0, 170))
    d.text((W / 2, 55), s, font=f, fill='white', anchor='mm')
    return im


def main():
    heute = dt.date.today()
    if not V.pulli_zeit(heute): WV.anziehen('hemd_hellblau')
    else: V.PULLI[0] = V.PULLI_NAMEN[heute.toordinal() % len(V.PULLI_NAMEN)]
    tmp = tempfile.mkdtemp(); echt = True; dat = []
    tempo = {'hook': V.TEMPO['intro'], 'folgen': V.TEMPO['outro']}
    for n, (art, txt, karte) in enumerate(TEILE):
        p = os.path.join(tmp, 'a%d.mp3' % n)
        echt = sprich(txt, p, tempo.get(art, V.TEMPO['wissen'])) and echt
        q = os.path.join(tmp, 'p%d.wav' % n)
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', p, '-af', 'apad=pad_dur=0.3', '-ar', '24000', '-ac', '1', q], check=True)
        dat.append(dict(art=art, text=txt, karte=karte, wav=q, dauer=dauer(q)))
    liste = os.path.join(tmp, 'l.txt'); open(liste, 'w').write(''.join("file '%s'\n" % t['wav'] for t in dat))
    ton = os.path.join(tmp, 'ton.wav'); subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', liste, ton], check=True)
    gesamt = dauer(ton) + 1.0; N = int(gesamt * FPS)
    lv = pegel(ton, N) if echt else np.zeros(N)
    if os.path.exists(WV.MUSIK):
        mix = os.path.join(tmp, 'mix.wav')
        fk = ('[0:a]aformat=sample_rates=44100:channel_layouts=stereo,apad,atrim=0:%.2f[v];[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.03,afade=t=out:st=%.2f:d=1.5,atrim=0:%.2f[m];[v][m]amix=inputs=2:duration=first:normalize=0' % (gesamt, max(0, gesamt - 1.5), gesamt))
        try: subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', ton, '-stream_loop', '-1', '-i', WV.MUSIK, '-filter_complex', fk, mix], check=True); ton = mix
        except Exception as e: print('Musik übersprungen:', e)
    t0 = 0
    for t in dat: t['start'] = t0; t0 += t['dauer']
    bg = WV.bg_wissen(); bw, bh = bg.size; cw = int(min(bw, bh * W / H)); x0 = (bw - cw) // 2; sc = W / cw
    basis = bg.crop((x0, 0, x0 + cw, int(cw * H / W))).resize((W, H)).convert('RGBA')
    tx0, ty0, tx1, ty1 = WV.TV; rx, ry, rw, rh = int((tx0 - x0) * sc), int(ty0 * sc), int((tx1 - tx0) * sc), int((ty1 - ty0) * sc)
    desk = WV.desk_wissen(); dd = ImageDraw.Draw(desk)   # Tischschild „Wetterwissen“ überdecken
    dd.rectangle([150, 1025, 570, 1075], fill=(78, 52, 36, 255)); dd.text((W / 2, 1050), 'WETTER-BADKOENIG.DE', font=F(30), fill=(225, 190, 130), anchor='mm')
    KOPF = WV.kopf('MAX STELLT SICH VOR')
    MODS = {}; ziel = os.path.join(FB, 'vorstellung.mp4')
    ff = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % (W, H), '-r', str(FPS), '-i', '-',
                           '-i', ton, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k',
                           '-shortest', '-movflags', '+faststart', ziel], stdin=subprocess.PIPE)
    for i in range(N):
        zt = i / FPS
        akt = max([t for t in dat if t['start'] <= zt] or dat[:1], key=lambda t: t['start']); tl = zt - akt['start']
        fr = basis.copy()
        if akt['karte']: o, m, u, c = akt['karte']; sz = WV.grosskarte(o, m, u, c, zt)
        else: sz = WV.listenkarte('Das gibt’s bei uns', LISTE, 1 + int(len(LISTE) * min(1, tl / max(0.5, akt['dauer'] * 0.8))))
        sz = sz.resize((rw, rh))
        ein = min(1, tl / 0.35)   # kurzer Einblender bei jeder neuen Karte
        if ein < 1: sz = Image.blend(Image.new('RGBA', sz.size, (24, 36, 48, 255)), sz, ein)
        fr.alpha_composite(sz, (rx, ry))
        lev = lv[i] if i < len(lv) else 0
        mund = 0 if lev < 0.15 else 1 if lev < 0.45 else 2 if lev < 0.8 else 3
        blink = 1 if (i % 97) < 3 else 0
        zeig = 3 if akt['art'] in ('hook', 'folgen') and tl < 1.8 else 1 if tl < 1.2 else 0
        key = (mund, blink, zeig)
        if key not in MODS: MODS[key] = moderator(mund, blink, zeig, 0, studio=True)
        mm = MODS[key]; bob = int(2 * math.sin(zt * 2.2))
        fr.alpha_composite(mm, (10, V.STUDIO_TISCH - int(mm.height * 0.70) + bob))
        fr.alpha_composite(desk)
        fr.alpha_composite(KOPF, (0, 30))
        fr.alpha_composite(untertitel(akt['text'], tl, akt['dauer']), (0, H - 150))
        ff.stdin.write(fr.convert('RGB').tobytes())
    ff.stdin.close(); ff.wait()
    beitrag = '\n'.join(['👋 Darf ich vorstellen: Max – euer Wettersprecher aus Bad König!', '',
                         'Mit unserer eigenen Wetterstation gibt’s jeden Tag das Wetter für den ganzen Odenwald – von Michelstadt bis Beerfelden, von Erbach bis Breuberg:',
                         '🌅 Morgenvideo – Mo–Fr 7 Uhr, Sa/So 8 Uhr', '📱 Stories – morgens, mittags, abends', '🗺️ Mittagskarte – 12 Uhr',
                         '💡 Wetterwissen – Mo–Fr 15 Uhr', '🌙 Abendvideo – Mo–Sa 19 Uhr · Wochenausblick So 20 Uhr', '⚠️ Unwetter-Warnungen – rund um die Uhr', '',
                         '👉 Folgt uns auf Facebook, Instagram und Threads – dann habt ihr immer das aktuelle Wetter!',
                         '🌦️ Live-Werte: https://wetter-badkoenig.de', '', '#Odenwald #BadKönig #Wetter #Wetterstation #MaxErklärt'])
    json.dump(dict(erstellt=dt.datetime.now().astimezone().isoformat(timespec='minutes'), titel='Max stellt sich vor', dauer=round(gesamt, 1),
                   stimme=echt, autopost=False, skript=' '.join(t['text'] for t in dat), beitrag=beitrag),
              open(os.path.join(FB, 'vorstellung.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('Vorstellungsvideo fertig (%.0f s)' % gesamt)


if __name__ == '__main__':
    main()
